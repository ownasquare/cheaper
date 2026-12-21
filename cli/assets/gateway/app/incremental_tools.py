"""Layer: incremental tool-result injection (second wave, layer 4), as a pure library.

THE SPEC'S DESIGN AND WHAT THE REPO CAN TRULY SUPPORT
-----------------------------------------------------
The spec: intercept a tool result above a size threshold, inject a short manifest instead, let
the model ask for a range with a lightweight follow-up tool call, send only that slice, keep the
full result in a local cache. Skip results under 2k tokens and tools marked atomic. A subset-miss
(the model asks for the whole result after the manifest) counts against the feature, and above a
10 % miss rate the feature disables itself for that tool.

Three facts decide what ships (each is read from the code; the doc gives file and line):

1. THE HARNESS RUNS TOOLS, THE GATEWAY NEVER DOES. A `tool_result` reaches the gateway only as a
   block in the NEXT request, after the tool has run. A slice request therefore has to be a tool
   the harness defines and runs, or the gateway has to answer a `tool_use` itself: intercept the
   streamed response, run the slice locally, and make a second upstream call (the stream is a raw
   pass-through today, `app.py` `upstream.aiter_raw()`). That is new infrastructure and it is
   PHASE TWO. This module does not build a tool the harness will never run.

2. THE HARNESS RESENDS THE ORIGINAL RESULT EVERY TURN. A manifest is only a saving if the same
   manifest is sent on every later turn; one turn with the full text turns the provider's cached
   prefix into a miss from that block on. So every decision here is a pure function of the block
   plus a per-session ledger, recorded at first appearance and NEVER changed afterwards.

3. WHAT SURVIVES WITHOUT NEW INFRASTRUCTURE is the harness-native route: the manifest names the
   harness's own range-capable tool (Read with offset and limit, Grep run again narrower), the
   model calls it, and the harness answers. That needs only the request rewrite below. It is
   limited to tools that are safe to run again (the route table, `ROUTES`), so shell output, MCP
   tools and anything unknown are never condensed.

WHAT IS HERE
------------
  size gate, atomic skip   `Config`, `DEFAULT_ATOMIC`, the order of checks in `_decide_first`
  manifest per shape       `classify_shape`, `build_manifest` (numbered read, search hits, paths,
                           JSON, lines)
  slice extractor          `extract_slice` (lines, chars, json_path, grep). It has NO CALLER until
                           the phase-two loop exists; it is tested and pure.
  local result cache       `ResultCache`: memory only, keyed by a content fingerprint
  sticky decision ledger   `Ledger`, per session, bounded
  follow-up detection      a full re-fetch of a condensed source is a MISS, a narrowed fetch is a
                           slice, both are pinned (never condensed again)
  health                   `Health`: per-tool miss rate, auto-disable above the limit
  the request transform    `pre_forward`, `post_usage`, `apply_request` (the seam's shape)

SAFETY RULES THE TESTS PIN
--------------------------
* Off by default. `shadow` runs the whole decision and never changes the request. A fault
  returns the caller's own body.
* The model can always get the full text: a result fetched after a manifest (same source) is
  PINNED, never condensed again, so a manifest can not loop.
* Errors, non-text blocks, atomic tools, unknown tools and anything under the threshold pass
  through untouched.
* A session adopts `on` only if it started under `on`, and only if the gateway saw its whole
  history. Any history result the ledger never decided exempts the session for good. The reason
  is prefix stability and the provider's preserved-thinking prefix check; the price is that a
  gateway restart mid-session ends the layer for that session (one prefix rewrite, then stable).
* Any request that asks for thinking, or carries a thinking block in its history, is left alone
  (`thinking_requested`, `thinking_blocks`), as `importance_prune` does: a ledger lost to a restart
  would change an earlier message after a thinking block was produced, which the provider's
  preserved-thinking prefix check rejects on some models. How much traffic that excludes is
  unmeasured; shadow mode counts it.
* Nothing is written to disk and nothing leaves the process. Events carry counts, sizes and short
  fingerprints, never text.

KILL SWITCH: CHEAPER_LAYER_INCREMENTAL_TOOLS=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
`x-cheaper-layers-off: incremental_tools|all`. `mode()` applies `layer_kit`'s rules without needing
the name in `layer_kit.LAYERS`. Registering it there also needs two pinned tests and a
`features.py` row to change; that is its own change (see the doc).

NUMBERS ARE ESTIMATES. Tokens are characters over four (`Config.chars_per_token`), an under-count
on purpose so fewer results qualify. First-appearance and re-sent avoided tokens are reported
separately (they bill differently); a follow-up turn is reported as spent.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk

LAYER = "incremental_tools"
LAYER_RESENT = "incremental_tools_resent"      # a second ledger row: (request_id, layer) is unique

ENV_MIN_TOKENS = "CHEAPER_INCREMENTAL_TOOLS_MIN_TOKENS"
ENV_ATOMIC = "CHEAPER_INCREMENTAL_TOOLS_ATOMIC"
ENV_ONLY = "CHEAPER_INCREMENTAL_TOOLS_ONLY"
ENV_MISS_LIMIT = "CHEAPER_INCREMENTAL_TOOLS_MISS_LIMIT"
ENV_MIN_SAMPLES = "CHEAPER_INCREMENTAL_TOOLS_MIN_SAMPLES"

MIN_TOKENS = 2000               # spec: skip results under 2k tokens
MISS_LIMIT = 0.10               # spec: above 10 % the feature disables itself for that tool
MIN_SAMPLES = 20                # fewer manifests than this is too few to judge a rate
HEALTH_WINDOW = 100             # the last N manifests per tool are the sample
MAX_RESULT_CHARS = 4_000_000    # a larger result is passed through, not cached
MAX_SCAN_LINES = 20_000         # a manifest looks at no more lines than this
MANIFEST_MAX_CHARS = 1600
CACHE_MAX_BYTES = 64 * 1024 * 1024
CACHE_MAX_ENTRIES = 256
MAX_SESSIONS = 256
MAX_ENTRIES_PER_SESSION = 20_000
SLICE_MAX_TOKENS = 4000

# Tools whose result the model must see whole: they act, decide or report. Extend with
# CHEAPER_INCREMENTAL_TOOLS_ATOMIC. Atomic wins over every other rule.
DEFAULT_ATOMIC = frozenset({
    "Edit", "Write", "MultiEdit", "NotebookEdit", "TodoWrite", "Task", "Agent",
    "ExitPlanMode", "AskUserQuestion", "Skill", "SlashCommand",
})


@dataclass(frozen=True)
class Route:
    """How the HARNESS can serve a narrower answer for a tool: the input fields that name the
    source, and the ones that narrow it. The field names are the Claude Code tool schemas as
    documented; they are UNVERIFIED against a live harness, and live here so a fix is one line."""
    key_fields: tuple
    range_fields: tuple
    kind: str


ROUTES = {
    "Read": Route(("file_path",), ("offset", "limit"), "read"),
    "Grep": Route(("pattern",), ("path", "glob", "type", "head_limit"), "grep"),
}


@dataclass(frozen=True)
class Config:
    min_tokens: int = MIN_TOKENS
    chars_per_token: float = 4.0
    atomic: frozenset = DEFAULT_ATOMIC
    only: Optional[frozenset] = None            # None: every tool in ROUTES
    miss_limit: float = MISS_LIMIT
    min_samples: int = MIN_SAMPLES
    window: int = HEALTH_WINDOW


def _num(raw, default, cast, lo, hi):
    try:
        v = cast(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return v if lo <= v <= hi else default


def config_from_env(env: Optional[Mapping[str, str]] = None) -> Config:
    """Read the knobs. A bad value falls back to the default, never raises."""
    env = lk._default_env() if env is None else env
    atomic = set(DEFAULT_ATOMIC)
    for n in str(env.get(ENV_ATOMIC, "")).split(","):
        n = n.strip()
        if 0 < len(n) <= 128:
            atomic.add(n)
    only = None
    raw_only = str(env.get(ENV_ONLY, "")).strip()
    if raw_only:
        only = frozenset(n.strip() for n in raw_only.split(",") if n.strip())
    return Config(
        min_tokens=_num(env.get(ENV_MIN_TOKENS), MIN_TOKENS, int, 1, 10_000_000),
        atomic=frozenset(atomic), only=only,
        miss_limit=_num(env.get(ENV_MISS_LIMIT), MISS_LIMIT, float, 0.0, 1.0),
        min_samples=_num(env.get(ENV_MIN_SAMPLES), MIN_SAMPLES, int, 1, 100_000),
    )


def _mode_for(layer: str, headers: Any, env: Mapping[str, str]) -> str:
    """`layer_kit.layer_mode` without the membership test, so this layer works before its name is
    registered in `layer_kit.LAYERS`. Same order, same fail-closed rule; a test pins the parity."""
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", layer}:
            return "off"
    raw = str(env.get(lk.ENV_PREFIX + layer.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


def mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    return _mode_for(LAYER, headers, lk._default_env() if env is None else env)


def tokens_of(chars: int, chars_per_token: float = 4.0) -> int:
    """A coarse ESTIMATE of tokens: characters over four. Used for the size gate (an under-count
    qualifies fewer results, the safe direction here) and for the avoided-token figures."""
    return 0 if chars <= 0 else int(chars / chars_per_token) + 1


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest()


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# -------------------------------------------------------------------------- shapes and manifests

_NUMBERED = re.compile(r"^\s*(\d+)[\u2192\t](.*)$")
_HIT = re.compile(r"^([^\s:][^:\n]*):(\d+)[:-]")
_OUTLINE = re.compile(
    r"^\s*(?:(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:def|class|function|func|fn|interface|struct|enum)\s+\w+"
    r"|#{1,4}\s+\S)")


def classify_shape(text: str) -> str:
    """One of read_numbered, search_hits, paths, json, lines, text. Looks at a bounded head."""
    head = [ln for ln in text[:20000].split("\n") if ln.strip()][:50]
    if not head:
        return "text"
    if sum(1 for ln in head if _NUMBERED.match(ln)) >= 0.8 * len(head):
        return "read_numbered"
    if text.lstrip()[:1] in ("{", "[") and len(text) <= 1_000_000:
        try:
            json.loads(text)
            return "json"
        except ValueError:
            pass
    if sum(1 for ln in head if _HIT.match(ln)) >= 0.7 * len(head):
        return "search_hits"
    if len(head) >= 3 and all((" " not in ln and ("/" in ln or "." in ln)) for ln in head):
        return "paths"
    return "lines" if "\n" in text.strip() else "text"


def _clip(s: str, n: int) -> str:
    s = s.strip()
    return s if len(s) <= n else s[: n - 1] + "\u2026"


def _json_summary(text: str) -> str:
    v = json.loads(text)
    if isinstance(v, dict):
        parts = []
        for k in list(v)[:15]:
            x = v[k]
            t = ("array[%d]" % len(x)) if isinstance(x, list) else (
                "object{%d}" % len(x) if isinstance(x, dict) else type(x).__name__)
            parts.append("%s:%s" % (_clip(str(k), 30), t))
        more = " (+%d more keys)" % (len(v) - 15) if len(v) > 15 else ""
        return "JSON object, %d keys: %s%s" % (len(v), ", ".join(parts), more)
    if isinstance(v, list):
        kinds = sorted({type(x).__name__ for x in v[:200]})
        return "JSON array, %d items of %s" % (len(v), "/".join(kinds) or "nothing")
    return "JSON value"


def _outline(lines: list) -> str:
    out = []
    for ln in lines:
        m = _NUMBERED.match(ln)
        body, num = (m.group(2), m.group(1)) if m else (ln, None)
        if _OUTLINE.match(body):
            out.append(("L%s " % num if num else "") + _clip(body, 60))
            if len(out) >= 12:
                break
    return " | ".join(out)


def _hint(route: "Route", first: Optional[int], last: Optional[int]) -> str:
    if route.kind == "read":
        span = ("The numbers shown are the file's own line numbers (%d to %d). " % (first, last)) if first and last else ""
        return ("%sTo see part of it, call Read on that same path with offset and limit (for example "
                "offset=%d, limit=200). Calling Read again with no limit returns the full text, and "
                "that result is not condensed again." % (span, first or 1))
    return ("To see more, run Grep again with a narrower pattern, path, glob or head_limit. Running "
            "the same Grep again returns every hit, and that result is not condensed again.")


def build_manifest(text: str, *, tool: str, route: "Route", source: str, fp: str,
                   chars_per_token: float = 4.0) -> str:
    """The short stand-in for a result. Deterministic: the same text, tool and source always give
    the same string, which is what keeps the provider's cached prefix stable. Bounded in size."""
    shape = classify_shape(text)
    lines = text.split("\n")
    scan = lines[:MAX_SCAN_LINES]
    head = "[cheaper: %s result condensed, fp=%s, %d lines, ~%d tokens, full text withheld to save context]" % (
        tool, fp[:12], len(lines), tokens_of(len(text), chars_per_token))
    first = last = None
    if shape == "read_numbered":
        nums = [int(m.group(1)) for m in (_NUMBERED.match(ln) for ln in scan) if m]
        first = nums[0] if nums else None
        tail = next((m for m in (_NUMBERED.match(ln) for ln in reversed(lines)) if m), None)
        last = int(tail.group(1)) if tail else None
        body = "Source: %s%s. Outline: %s" % (
            source, " (lines %d-%d)" % (first, last) if first and last else "", _outline(scan) or "none found")
    elif shape == "json":
        try:
            body = "Source: %s. %s" % (source, _json_summary(text))
        except ValueError:
            body = "Source: %s." % source
    elif shape == "search_hits":
        per_file: Counter = Counter()
        for ln in scan:
            m = _HIT.match(ln)
            if m:
                per_file[m.group(1)] += 1
        top = ", ".join("%s (%d)" % (_clip(f, 50), c) for f, c in sorted(
            per_file.items(), key=lambda kv: (-kv[1], kv[0]))[:8])
        body = "Source: %s. %d%s matches in %d files. Most: %s" % (
            source, sum(per_file.values()), "+" if len(lines) > MAX_SCAN_LINES else "", len(per_file), top)
    elif shape == "paths":
        body = "Source: %s. %d paths. First: %s" % (source, len(lines), ", ".join(_clip(ln, 60) for ln in lines[:8]))
    else:
        tail_line = next((ln for ln in reversed(lines) if ln.strip()), "")
        body = "Source: %s. First line: %s. Last line: %s" % (source, _clip(lines[0], 80), _clip(tail_line, 80))
    out = head + "\n" + body + "\n" + _hint(route, first, last)
    return out if len(out) <= MANIFEST_MAX_CHARS else out[: MANIFEST_MAX_CHARS - 1] + "\u2026"


# ------------------------------------------------------------------------------ slice extractor


@dataclass(frozen=True)
class Slice:
    ok: bool
    text: str = ""
    reason: str = ""
    tokens_est: int = 0
    truncated: bool = False


_JSON_PATH = r"(?:[\w\-]+|\[\d+\])(?:\.[\w\-]+|\[\d+\])*"


def _json_pick(text: str, path: str):
    """The value at `path` (keys and indexes), or a refusal reason."""
    try:
        cur = json.loads(text)
    except ValueError:
        return None, "not_json"
    for part in re.findall(r"[\w\-]+|\[\d+\]", path):
        if part.startswith("["):
            i = int(part[1:-1])
            if not isinstance(cur, list) or i >= len(cur):
                return None, "path_missing"
            cur = cur[i]
        else:
            if not isinstance(cur, dict) or part not in cur:
                return None, "path_missing"
            cur = cur[part]
    return cur, ""


def extract_slice(text: str, spec: Any, *, max_tokens: int = SLICE_MAX_TOKENS,
                  chars_per_token: float = 4.0) -> Slice:
    """Serve one slice of a cached result. `spec` holds exactly one of:
        {"lines": [start, end]}            1-based, inclusive; the file's own line numbers when the
                                           text is a numbered read, otherwise positions
        {"chars": [offset, length]}        0-based
        {"json_path": "a.b[0].c"}          keys and indexes only
        {"grep": "literal", "context": n}  lines containing the literal, n lines either side
    Strict and bounded: wrong types, negative or reversed ranges and unknown keys are refused with
    a reason. The output is cut at `max_tokens` and says so. Never raises; reads no file."""
    try:
        if not isinstance(spec, Mapping) or not isinstance(text, str):
            return Slice(False, reason="bad_spec")
        keys = [k for k in spec if k != "context"]
        if len(keys) != 1 or keys[0] not in ("lines", "chars", "json_path", "grep"):
            return Slice(False, reason="bad_spec")
        k, v = keys[0], spec[keys[0]]
        if "context" in spec and k != "grep":
            return Slice(False, reason="bad_spec")
        cap = max(1, int(max_tokens * chars_per_token))
        if k in ("lines", "chars"):
            if not (isinstance(v, (list, tuple)) and len(v) == 2 and all(_is_int(x) for x in v)):
                return Slice(False, reason="bad_spec")
            a, b = v
            if k == "lines":
                if a < 1 or b < a:
                    return Slice(False, reason="bad_range")
                ls = text.split("\n")
                if ls and _NUMBERED.match(ls[0]):
                    out = "\n".join(ln for ln in ls if (m := _NUMBERED.match(ln)) and a <= int(m.group(1)) <= b)
                else:
                    out = "\n".join(ls[a - 1: b])
            else:
                if a < 0 or b < 1:
                    return Slice(False, reason="bad_range")
                out = text[a: a + b]
        elif k == "json_path":
            path = v.replace("$.", "", 1) if isinstance(v, str) else ""
            if not re.fullmatch(_JSON_PATH, path):
                return Slice(False, reason="bad_spec")
            cur, why = _json_pick(text, path)
            if why:
                return Slice(False, reason=why)
            out = json.dumps(cur, indent=1, sort_keys=True)
        else:
            ctx = spec.get("context", 0)
            if not isinstance(v, str) or not v or not _is_int(ctx) or not 0 <= ctx <= 20:
                return Slice(False, reason="bad_spec")
            ls = text.split("\n")
            hits = [i for i, ln in enumerate(ls) if v in ln][:200]
            if not hits:
                return Slice(False, reason="no_match")
            keep = sorted({j for i in hits for j in range(max(0, i - ctx), min(len(ls), i + ctx + 1))})
            out = "\n".join(ls[j] for j in keep)
        trunc = len(out) > cap
        if trunc:
            out = out[:cap]
        return Slice(True, out, "ok", tokens_of(len(out), chars_per_token), trunc)
    except Exception:
        return Slice(False, reason="error")


# --------------------------------------------------------------------------------- local cache


class ResultCache:
    """Full tool results, in this process's memory only, keyed by a content fingerprint. LRU,
    bounded in bytes and entries. It has no disk path and no network path by construction (a test
    reads this module's source for both). The same text from two sessions is one entry."""

    def __init__(self, max_bytes: int = CACHE_MAX_BYTES, max_entries: int = CACHE_MAX_ENTRIES) -> None:
        self.max_bytes, self.max_entries = max_bytes, max_entries
        self._d: "OrderedDict[str, str]" = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()
        self.evictions = 0

    def put(self, fp: str, text: str) -> bool:
        n = len(text)
        if n > self.max_bytes:
            return False
        with self._lock:
            old = self._d.pop(fp, None)
            if old is not None:
                self._bytes -= len(old)
            self._d[fp] = text
            self._bytes += n
            while self._d and (self._bytes > self.max_bytes or len(self._d) > self.max_entries):
                _, ev = self._d.popitem(last=False)
                self._bytes -= len(ev)
                self.evictions += 1
        return True

    def get(self, fp: str) -> Optional[str]:
        with self._lock:
            t = self._d.get(fp)
            if t is not None:
                self._d.move_to_end(fp)
            return t

    def stats(self) -> dict:
        with self._lock:
            return {"entries": len(self._d), "bytes": self._bytes, "evictions": self.evictions}


def serve_slice(cache: ResultCache, fp: str, spec: Any, **kw: Any) -> Slice:
    """What the phase-two loop would call. Cached text in, one bounded slice out."""
    text = cache.get(fp)
    return Slice(False, reason="cache_miss") if text is None else extract_slice(text, spec, **kw)


# -------------------------------------------------------------------------------------- health


class _Outcome:
    __slots__ = ("miss", "slice")

    def __init__(self) -> None:
        self.miss = False
        self.slice = False


class Health:
    """Per-tool follow-up record over the last `window` manifests that were really sent.

    miss rate = manifests whose source was fetched in full again / manifests in the window. A
    manifest nobody asked about counts as not a miss (the model did not need more), so the rate is
    a lower bound while manifests are still young. Above `miss_limit`, with at least `min_samples`
    manifests, the tool is disabled and stays disabled until `reset`. A narrowed fetch (a slice) is
    tracked but is not a miss. `shadow` counts what a session in shadow mode did, for the control
    group; it never disables anything."""

    def __init__(self) -> None:
        self._win: dict = {}
        self.disabled: dict = {}
        self._shadow: dict = {}
        self._lock = threading.Lock()

    def register(self, tool: str, cfg: Config) -> _Outcome:
        o = _Outcome()
        with self._lock:
            self._win.setdefault(tool, deque(maxlen=cfg.window)).append(o)
        return o

    def _counts(self, tool: str) -> tuple:
        w = self._win.get(tool) or ()
        return len(w), sum(1 for o in w if o.miss), sum(1 for o in w if o.slice)

    def note_miss(self, tool: str, o: _Outcome, cfg: Config) -> bool:
        """Record a full re-fetch; True when this call is the one that disabled the tool."""
        with self._lock:
            o.miss = True
            n, m, _ = self._counts(tool)
            if tool not in self.disabled and n >= cfg.min_samples and m / n > cfg.miss_limit:
                self.disabled[tool] = {"miss_rate": round(m / n, 4), "n": n, "at": time.time()}
                return True
        return False

    def note_slice(self, o: _Outcome) -> None:
        with self._lock:
            o.slice = True

    def note_shadow(self, tool: str, kind: str) -> None:
        with self._lock:
            self._shadow.setdefault(tool, Counter())[kind] += 1

    def allowed(self, tool: str) -> bool:
        with self._lock:
            return tool not in self.disabled

    def reset(self, tool: Optional[str] = None) -> None:
        with self._lock:
            for d in (self._win, self.disabled, self._shadow):
                if tool is None:
                    d.clear()
                else:
                    d.pop(tool, None)

    def snapshot(self) -> dict:
        with self._lock:
            out = {}
            for t in sorted(set(self._win) | set(self._shadow) | set(self.disabled)):
                n, m, s = self._counts(t)
                out[t] = {"manifests": n, "misses": m, "slices": s,
                          "miss_rate": round(m / n, 4) if n else None,
                          "disabled": self.disabled.get(t), "shadow": dict(self._shadow.get(t, {}))}
            return out


# ---------------------------------------------------------------------------- ledger and state


@dataclass
class Entry:
    tid: str
    tool: str
    fp: str
    quick: tuple
    chars: int
    est_tokens: int
    manifested: bool
    reason: str
    manifest: str = ""
    manifest_tokens: int = 0
    outcome: Optional[_Outcome] = None
    first_req: int = 0
    sent_manifest: Optional[bool] = None       # what the last outgoing request carried for it


@dataclass
class Ledger:
    started_mode: str
    exempt: str = ""                            # non-empty: this session is never touched
    requests: int = 0
    entries: dict = field(default_factory=dict)
    sources: dict = field(default_factory=dict)  # source key -> (fp, original input, Entry)


class State:
    def __init__(self, cache: Optional[ResultCache] = None, health: Optional[Health] = None) -> None:
        self.cache = cache or ResultCache()
        self.health = health or Health()
        self.ledgers: "OrderedDict[str, Ledger]" = OrderedDict()
        self.lock = threading.Lock()
        self.plan_lock = threading.RLock()
        self.counters: Counter = Counter()

    def ledger(self, session: str, started_mode: str) -> tuple:
        """(ledger, created). The least recently used session is dropped past MAX_SESSIONS."""
        with self.lock:
            led = self.ledgers.get(session)
            created = led is None
            if created:
                led = Ledger(started_mode)
                self.ledgers[session] = led
                while len(self.ledgers) > MAX_SESSIONS:
                    self.ledgers.popitem(last=False)
            else:
                self.ledgers.move_to_end(session)
            return led, created

    def bump(self, key: str, n: int = 1) -> None:
        with self.lock:
            self.counters[key] += n

    def snapshot(self) -> dict:
        with self.lock:
            counters = dict(self.counters)
        return {"counters": counters, "health": self.health.snapshot(), "cache": self.cache.stats()}


_STATE: Optional[State] = None


def default_state() -> State:
    global _STATE
    if _STATE is None:
        _STATE = State()
    return _STATE


# -------------------------------------------------------------------------------- request readers


def _quick(text: str) -> tuple:
    """A cheap identity for a result seen again: length plus both ends. The full hash is paid once."""
    return (len(text), text[:64], text[-64:])


def _thinking_in_history(messages: list) -> bool:
    for m in messages:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking")
                                       for b in c):
            return True
    return False


def _tool_uses(messages: list) -> dict:
    out = {}
    for m in messages:
        c = m.get("content") if isinstance(m, dict) and m.get("role") == "assistant" else None
        if isinstance(c, list):
            for b in c:
                if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                    out[b["id"]] = (b.get("name") if isinstance(b.get("name"), str) else "", b.get("input"))
    return out


def _result_text(block: dict) -> tuple:
    """(text, why-not). Text only: a str, or a list made only of text blocks."""
    c = block.get("content")
    if isinstance(c, str):
        return c, ""
    if isinstance(c, list):
        parts = []
        for b in c:
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                parts.append(b["text"])
            else:
                return "", "non_text"
        return "\n".join(parts), ""
    return "", "no_content"


def _source_of(route: Route, inp: Any) -> Optional[tuple]:
    if not isinstance(inp, dict):
        return None
    vals = tuple(inp.get(f) for f in route.key_fields)
    if not all(isinstance(v, str) and v for v in vals):
        return None
    return (route.kind,) + vals


def _label(route: Route, source: tuple) -> str:
    return ("Read of %s" if route.kind == "read" else "Grep for %s") % _clip(" ".join(source[1:]), 120)


def _narrowed(route: Route, inp: Any, orig: Any) -> bool:
    if not isinstance(inp, dict):
        return False
    o = orig if isinstance(orig, dict) else {}
    return any(inp.get(f) not in (None, "") and inp.get(f) != o.get(f) for f in route.range_fields)


@dataclass
class Plan:
    mode: str
    effective: str = "off"                          # `on` only for a session that started under `on`
    applied: bool = False
    skip: str = ""
    note: str = ""
    swaps: list = field(default_factory=list)       # (message index, block index, new block)
    first: list = field(default_factory=list)       # Entries condensed for the first time now
    resent: list = field(default_factory=list)      # Entries condensed earlier, present again
    misses: list = field(default_factory=list)
    slices: list = field(default_factory=list)
    reasons: Counter = field(default_factory=Counter)
    flips: int = 0
    disabled_tools: list = field(default_factory=list)
    overhead_ms: float = 0.0


# -------------------------------------------------------------------------------- the decision


def _decide_first(led: Ledger, st: State, cfg: Config, tid: str, text: str, tool: str, inp: Any,
                  on: bool, present: set, plan: Plan, req_no: int) -> Entry:
    """The one decision for a result, made the first time it appears. Cheapest checks first."""
    route = ROUTES.get(tool)
    est = tokens_of(len(text), cfg.chars_per_token)
    fp = ""

    def no(reason: str) -> Entry:
        return Entry(tid, tool, fp, _quick(text), len(text), est, False, reason, first_req=req_no)

    if est < cfg.min_tokens:
        return no("under_threshold")
    if tool in cfg.atomic:
        return no("atomic")
    if route is None or (cfg.only is not None and tool not in cfg.only):
        return no("no_route")
    source = _source_of(route, inp)
    if source is None:
        return no("no_route_input")
    if len(text) > MAX_RESULT_CHARS:
        return no("too_large")
    fp = fingerprint(text)
    prior = led.sources.get(source)
    if prior is not None:
        # The model is fetching a source it was shown condensed. Pin it: the full answer is never
        # condensed again, whatever its size. Then say what kind of follow-up it was.
        pfp, porig, pentry = prior
        narrowed = _narrowed(route, inp, porig) and fp != pfp
        if not on:
            st.health.note_shadow(tool, "narrowed_fetch" if narrowed else "repeat_fetch")
        elif pentry.outcome is not None and pentry.tid in present:
            if narrowed:
                st.health.note_slice(pentry.outcome)
                plan.slices.append(pentry)
            else:
                if st.health.note_miss(tool, pentry.outcome, cfg):
                    plan.disabled_tools.append(tool)
                plan.misses.append(pentry)
        return no("follow_up")
    if not st.health.allowed(tool):
        return no("tool_disabled")
    manifest = build_manifest(text, tool=tool, route=route, source=_label(route, source), fp=fp,
                              chars_per_token=cfg.chars_per_token)
    e = Entry(tid, tool, fp, _quick(text), len(text), est, True, "condensed", manifest,
              tokens_of(len(manifest), cfg.chars_per_token), None, req_no)
    if on:
        e.outcome = st.health.register(tool, cfg)
        st.cache.put(fp, text)
    led.sources[source] = (fp, dict(inp) if isinstance(inp, dict) else {}, e)
    return e


def _stand_down(plan: Plan, led: Ledger, why: str) -> Plan:
    led.exempt = why
    plan.skip = "exempt:" + why
    plan.swaps, plan.first, plan.resent, plan.applied = [], [], [], False
    return plan


def plan_request(body: Any, *, session: str, md: str, state: State, cfg: Config) -> Plan:
    """One request at a time touches the ledgers. The gateway runs this on its event loop, so the
    lock costs nothing there, and it keeps any other caller from deciding one result twice."""
    with state.plan_lock:
        return _plan_request(body, session=session, md=md, state=state, cfg=cfg)


def _plan_request(body: Any, *, session: str, md: str, state: State, cfg: Config) -> Plan:
    """Decide what this request would do. Mutates only the ledger and the health record. Never raises."""
    plan = Plan(mode=md)
    try:
        if not lk.is_anthropic_messages(body):
            plan.skip = "shape"
            return plan
        if not session:
            plan.skip = "no_session"
            return plan
        if isinstance(body.get("context_management"), dict):
            plan.skip = "context_management"        # clearing and condensing are not stacked
            return plan
        if lk.has_thinking(body):
            plan.skip = "thinking_requested"        # the provider's preserved-thinking prefix check
            return plan
        msgs = body["messages"]
        if _thinking_in_history(msgs):
            plan.skip = "thinking_blocks"           # a ledger lost to a restart would change a prefix
            return plan                             # after a thinking block: a 400 on some models
        uses = _tool_uses(msgs)
        last_user = lk.last_user_index(body)
        present = {b.get("tool_use_id") for m in msgs if isinstance(m, dict) and isinstance(m.get("content"), list)
                   for b in m["content"] if isinstance(b, dict) and b.get("type") == "tool_result"}
        led, created = state.ledger(session, md)
        led.requests += 1
        req_no = led.requests
        if created and present:
            led.exempt = "session_predates_layer"
        if led.exempt:
            plan.skip = "exempt:" + led.exempt
            return plan
        on = md == "on" and led.started_mode == "on"
        plan.effective = "on" if on else "shadow"
        if md == "on" and not on:
            plan.note = "session_started_in_shadow"   # a session adopts `on` only at its start
        for mi, m in enumerate(msgs):
            c = m.get("content") if isinstance(m, dict) and m.get("role") == "user" else None
            if not isinstance(c, list):
                continue
            for bi, b in enumerate(c):
                if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                    continue
                tid = b.get("tool_use_id")
                if not isinstance(tid, str) or not tid:
                    plan.reasons["no_tool_use_id"] += 1
                    continue
                e = led.entries.get(tid)
                text, why = _result_text(b)
                if e is None:
                    if mi != last_user:
                        return _stand_down(plan, led, "history_not_seen")   # a result never decided here
                    if len(led.entries) >= MAX_ENTRIES_PER_SESSION:
                        return _stand_down(plan, led, "ledger_full")
                    if b.get("is_error") or why or tid not in uses or not uses[tid][0]:
                        why = "error_result" if b.get("is_error") else why or "no_tool_use"
                        e = Entry(tid, "", "", _quick(text), len(text), 0, False, why, first_req=req_no)
                    else:
                        name, inp = uses[tid]
                        e = _decide_first(led, state, cfg, tid, text, name, inp, on, present, plan, req_no)
                    led.entries[tid] = e
                    plan.reasons[e.reason] += 1
                    if e.manifested:
                        plan.first.append(e)
                elif e.manifested:
                    if why or _quick(text) != e.quick:
                        return _stand_down(plan, led, "result_changed")      # same id, new text
                    plan.resent.append(e)
                if not e.manifested:
                    continue
                if on:
                    nb = dict(b)
                    nb["content"] = e.manifest if isinstance(b.get("content"), str) else [
                        {"type": "text", "text": e.manifest}]
                    plan.swaps.append((mi, bi, nb))
                    if e.sent_manifest is False:
                        plan.flips += 1
                    e.sent_manifest = True
                else:
                    if e.sent_manifest:
                        plan.flips += 1                  # it went out condensed before and goes out whole now
                    e.sent_manifest = False
        plan.applied = on and bool(plan.swaps)
        return plan
    except Exception:
        state.bump("error")
        plan.skip = "error"
        plan.swaps, plan.applied = [], False
        return plan


def _build_body(body: dict, swaps: list) -> dict:
    """A copy of `body` with the swapped blocks. Only the path to each changed message is copied."""
    out = dict(body)
    msgs = list(body["messages"])
    by_msg: dict = {}
    for mi, bi, nb in swaps:
        by_msg.setdefault(mi, []).append((bi, nb))
    for mi, items in by_msg.items():
        m = dict(msgs[mi])
        c = list(m["content"])
        for bi, nb in items:
            c[bi] = nb
        m["content"] = c
        msgs[mi] = m
    out["messages"] = msgs
    return out


# ------------------------------------------------------------------------------------ the seam


@dataclass
class Ctx:
    plan: Plan
    session: str
    mode: str
    state: State


def _emit_plan(sink: Any, st: State, md: str, session: str, plan: Plan, t_ms: float) -> bool:
    """Counters and events for one planned request. True when the layer has anything to report."""
    for r, n in plan.reasons.items():
        st.bump("reason." + r, n)
    for e in plan.misses:
        st.bump("miss")
        lk.emit(sink, lk.LayerEvent(LAYER, md, "miss", False, session=session,
                                    reason="full_refetch_after_manifest",
                                    detail={"tool": e.tool, "fp": e.fp[:12]}))
    for e in plan.slices:
        st.bump("slice")
        lk.emit(sink, lk.LayerEvent(LAYER, md, "slice", False, session=session,
                                    detail={"tool": e.tool, "fp": e.fp[:12]}))
    for tool in plan.disabled_tools:
        st.bump("auto_disable")
        lk.emit(sink, lk.LayerEvent(LAYER, md, "disable", False, session=session,
                                    reason="miss_rate_over_limit",
                                    detail={"tool": tool, "health": st.health.snapshot().get(tool)}))
    if plan.flips:
        st.bump("prefix_flip", plan.flips)
    if not (plan.first or plan.resent or plan.misses or plan.slices):
        why = plan.skip or "nothing_eligible"
        st.bump("request.skip:" + why.split(":")[0])
        lk.emit(sink, lk.LayerEvent(LAYER, md, "skip:" + why, False, session=session, reason=why,
                                    overhead_ms=t_ms, detail={"skipped": dict(plan.reasons)}))
        return False
    st.bump("request." + ("apply" if plan.applied else "shadow"))
    first = sum(max(0, e.est_tokens - e.manifest_tokens) for e in plan.first)
    resent = sum(max(0, e.est_tokens - e.manifest_tokens) for e in plan.resent)
    lk.emit(sink, lk.LayerEvent(
        LAYER, md, "apply" if plan.applied else "shadow", plan.applied, session=session,
        reason=plan.note or "condensed",
        est_tokens_avoided=first if plan.first else None,
        est_basis="chars_over_4_first_appearance" if plan.first else None, overhead_ms=t_ms,
        detail={"first": len(plan.first), "resent": len(plan.resent), "flips": plan.flips,
                "resent_tokens_est": resent, "skipped": dict(plan.reasons)}))
    return True


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                state: Optional[State] = None, cfg: Optional[Config] = None) -> tuple:
    """Returns `(body, ctx)`. `body` is the caller's own object unless `on` changed it. `ctx` is
    None when the layer did nothing and needs no completion. Never raises."""
    try:
        env_ = lk._default_env() if env is None else env
        md = _mode_for(LAYER, headers, env_)
        if md == "off" or provider != "anthropic":
            return body, None
        st = state or default_state()
        with lk.timed() as t:
            plan = plan_request(body, session=session, md=md, state=st, cfg=cfg or config_from_env(env_))
            new_body = _build_body(body, plan.swaps) if plan.applied else body
        plan.overhead_ms = t.ms
        if not _emit_plan(sink, st, md, session, plan, t.ms):
            return body, None
        return new_body, Ctx(plan, session, md, st)
    except Exception:
        return body, None


_USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read", "cache_create_5m", "cache_create_1h")


def post_usage(ctx: Optional[Ctx], usage: Any, *, record_event: Optional[Callable] = None,
               model: str = "") -> None:
    """After the provider answers. One ledger row for the first-appearance saving (and for the cost
    of a follow-up turn), one for the re-sent saving. Unreported usage writes nothing: unknown stays
    unknown. When nothing was applied the rows carry 0 avoided and the hypothetical figures in
    `detail`, so a shadow row can never add a dollar."""
    if ctx is None or record_event is None:
        return
    try:
        u = usage if isinstance(usage, Mapping) else {}
        if u.get("status") not in (None, 200) or u.get("usage_source") != "body":
            ctx.state.bump("usage_unreported")
            return
        p = ctx.plan
        applied = p.applied
        first = sum(max(0, e.est_tokens - e.manifest_tokens) for e in p.first)
        resent = sum(max(0, e.est_tokens - e.manifest_tokens) for e in p.resent)
        followups = len(p.misses) + len(p.slices)
        total_in = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_read", "cache_create_5m",
                                                    "cache_create_1h"))
        spent = total_in if followups and applied else 0     # the extra turn: its whole prompt is billed
        rid = u.get("request_id")
        if p.first or followups:
            detail = {"mode": ctx.mode, "first": len(p.first), "misses": len(p.misses),
                      "slices": len(p.slices), "flips": p.flips,
                      "observed": {k: u.get(k) for k in _USAGE_KEYS}}
            if not applied:
                detail["hypothetical_tokens"] = first
            record_event(LAYER, tokens_avoided=first if applied else 0, tokens_spent=spent, model=model,
                         token_class="in_tok", request_id=rid, session=ctx.session,
                         basis="first_appearance_est" if applied else "shadow_estimate", detail=detail)
        if p.resent:
            detail = {"mode": ctx.mode, "blocks": len(p.resent)}
            if not applied:
                detail["hypothetical_tokens"] = resent
            record_event(LAYER_RESENT, tokens_avoided=resent if applied else 0, model=model,
                         token_class="cache_read", request_id=rid, session=ctx.session,
                         basis="resent_est" if applied else "shadow_estimate", detail=detail)
        ctx.state.bump("recorded")
    except Exception:
        ctx.state.bump("record_error")


def _noop(_usage: Any) -> None:
    return None


def apply_request(body: Any, headers: Any, *, req_headers: Any, session: str, model: str,
                  record_event: Callable, family: str = "anthropic",
                  env: Optional[Mapping[str, str]] = None, state: Optional[State] = None) -> tuple:
    """The seam's shape (`more_layers.apply_more`): `(body, headers, on_complete)`, the caller's own
    objects when nothing applied. `headers` is returned unchanged: this layer never edits headers.
    Pass the ORIGINAL request headers as `req_headers`; `_fwd_headers` strips `x-cheaper-*`."""
    if family != "anthropic" or not isinstance(body, dict):
        return body, headers, _noop
    new_body, ctx = pre_forward(body, headers=req_headers, session=session, env=env, state=state)
    if ctx is None:
        return body, headers, _noop

    def on_complete(usage: Any) -> None:
        post_usage(ctx, usage, record_event=record_event, model=model)
    return new_body, headers, on_complete
