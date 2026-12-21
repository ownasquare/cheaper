"""Layer 4, predictive tool-call elision (`elide`): the SHADOW MEASUREMENT.

READ THIS FIRST: WHAT THIS IS AND IS NOT
----------------------------------------
The gateway does not run tools. The harness does, after the model's `tool_use` arrives, so the
gateway can neither skip a call nor rewrite a `tool_use` without corrupting the turn. Real elision
is a harness-side hook (docs/infra-savings/2026-12-21-elide-step-zero.md, section 6, phase two).
What is here is the part the gateway CAN do: watch the request history and measure how often a
tool call that a predictor would have called "elidable" came back with the same result, and how
often it came back different. That second number is the false-elision rate, per tool, and it is the
one the spec's 5 % auto-disable needs.

It changes nothing: `observe` returns a completion callback and never a body. It stores no text:
the state is salted digests, sizes and counters, in memory, per process. It never raises. It is off
unless `CHEAPER_LAYER_ELIDE` is `shadow` (or `on`, which at the gateway is the same thing: there is
nothing more a gateway can do, see the doc).

WHAT THE GATEWAY SEES (observed, step-zero doc section 2)
---------------------------------------------------------
Every request re-sends the whole history, so one request body holds, for each earlier call, the
assistant `tool_use` (name, id, full input) AND the user `tool_result` (joined by `tool_use_id`).
So this module reads the REQUEST side only: no stream parsing, no `_forward` hunk. Because every
request replays every earlier pair, each `tool_use_id` is processed once per conversation; a second
sighting is counted as a replay and changes nothing.

THE PREDICTOR (and why it is deliberately conservative)
-------------------------------------------------------
A call is a CANDIDATE when ALL of these hold: its tool is on `READ_ONLY_ALLOWLIST`; the same
(tool, input) was seen earlier in the same conversation with a non-error result; and NO call that is
not on the allowlist (a shell, an edit, a write, an agent, an MCP tool) has run since. The last rule
is a per-conversation epoch that any such call bumps. The gateway cannot see which file a shell
changed, so any other tool invalidates everything before it. A call issued in the same message as
such a tool is skipped, never stored: it may have run before or after the change.

The outcome of a candidate is read from the result that came back: the same digest is a CORRECT
prediction, a different digest is a MISS. A miss is what the spec calls a false elision, measured
without eliding anything. It is stricter than "the model asked again", because a stale result that
is silently believed never makes the model ask again.

SIGNALS THE GATEWAY DOES NOT HAVE: file mtime, on-disk content, an edit the user made outside the
session. They show up only as a MISS. That is the point of measuring.

THE 5 % TRIP
------------
Per tool, once `MIN_SAMPLE` candidates have resolved, a miss rate above `MAX_MISS_RATE` latches the
tool as TRIPPED until the process restarts (there is no automatic reset: a latch that clears itself is
not a stop). A tripped tool is no longer counted as `would_elide`. Observation continues, so the
rate stays visible.

NO TOKENS ARE SAVED BY THIS (premise check, step-zero doc section 3)
-------------------------------------------------------------------
Skipping a call and injecting a result of the same size saves no tokens: the `tool_use` output is
already billed and the next request must still carry a `tool_result`. Tokens are saved only if a
shorter pointer replaces the result. So a shadow row stores `tokens_avoided = 0`, exactly like the
`terminate_shadow` precedent, and the hypothetical `hyp_tokens_if_pointer` (result size minus a fixed
pointer size, counted for CORRECT predictions only) lives in `detail`. Nothing here is ever added to a
routing saving or to a layer total.

Never edits `router.py`, `decide`, `fingerprints_*`, effort code, `app.py` or `store.py`.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import threading
from collections import OrderedDict, deque
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import layers

LAYER = "elide"
BASIS = "shadow_estimate"

# Inferred, NOT read from traffic: the event store holds no tool names (step-zero doc, section 5).
# The Claude Code tools that read the filesystem and write nothing. Everything else is out, on
# purpose: Bash, Edit, Write, NotebookEdit, Task, WebFetch, WebSearch, TodoWrite and every MCP tool.
READ_ONLY_ALLOWLIST = frozenset({"Read", "Glob", "Grep"})

POINTER_TOKENS = 24            # an ESTIMATE of a one-line "unchanged since <id>" pointer
MAX_MISS_RATE = 0.05           # the spec's 5 %
MIN_SAMPLE = 20                # resolved candidates before the rate may trip a tool
MAX_CONVS = 256                # bounded memory: the least recently used conversation is dropped
MAX_FINGERPRINTS = 2048        # per conversation
MAX_SEEN_IDS = 8192            # per conversation
MAX_TOOL_NAMES = 64            # distinct tool names counted; the rest fold into "(other)"
MAX_NAME_CHARS = 64
OPENER_CHARS = 1000
LATENCY_WINDOW = 512

COUNTERS = layers.Counters()

_NAME_OK = re.compile(r"[^A-Za-z0-9_.:\-]")
_WS = re.compile(r"\s+")


# ------------------------------------------------------------------------------ pure helpers


def _digest(salt: bytes, *parts: str) -> str:
    """A short salted digest. The salt is per process and never stored, so a digest cannot be
    compared across restarts or against anything outside this process."""
    m = hashlib.blake2b(digest_size=8, key=salt[:64])
    for p in parts:
        m.update(p.encode("utf-8", "replace"))
        m.update(b"\x1f")
    return m.hexdigest()


def _strip_cache_control(obj: Any) -> Any:
    """`cache_control` markers move between turns on the same content, so they are not part of it."""
    if isinstance(obj, dict):
        return {k: _strip_cache_control(v) for k, v in obj.items() if k != "cache_control"}
    if isinstance(obj, list):
        return [_strip_cache_control(v) for v in obj]
    return obj


def _canon(obj: Any) -> Optional[str]:
    """A canonical string for a JSON value, or None when it cannot be made. Never raises."""
    try:
        return json.dumps(_strip_cache_control(obj), sort_keys=True, separators=(",", ":"),
                          ensure_ascii=False, default=str)
    except Exception:
        return None


def safe_name(name: Any) -> str:
    """A tool name that is safe to keep as a counter key: bounded, plain characters, never text."""
    s = _NAME_OK.sub("_", str(name))[:MAX_NAME_CHARS]
    return s or "_"


def result_facts(content: Any) -> Optional[tuple]:
    """`(canonical_text, est_tokens)` for a `tool_result` body, or None when it cannot be read.

    A string and a list of only text blocks that say the same thing compare equal. Image and other
    blocks are part of the canonical form but add no tokens (their size is not known here)."""
    if isinstance(content, str):
        return content, lk.est_tokens(len(content))
    if isinstance(content, list):
        texts, all_text = [], True
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                texts.append(b["text"])
            else:
                all_text = False
        if all_text:
            joined = "\n".join(texts)
            return joined, lk.est_tokens(len(joined))
        canon = _canon(content)
        return None if canon is None else (canon, lk.est_tokens(len("\n".join(texts))))
    canon = _canon(content)
    return None if canon is None else (canon, 0)


def _is_tool_echo(msg: Any) -> bool:
    c = msg.get("content") if isinstance(msg, dict) else None
    return isinstance(c, list) and bool(c) and all(
        isinstance(b, dict) and b.get("type") == "tool_result" for b in c)


def opener_text(msgs: list) -> str:
    """The first human message's text, whitespace-collapsed and bounded. '' when there is none."""
    for m in msgs:
        if isinstance(m, dict) and m.get("role") == "user" and not _is_tool_echo(m):
            t = _WS.sub(" ", lk.content_text(m.get("content"))).strip()
            if t:
                return t[:OPENER_CHARS]
    return ""


# ------------------------------------------------------------------------------ the store


class _Conv:
    """One conversation's state: digests and an epoch, never text."""
    __slots__ = ("seen", "fp", "epoch", "keyed_by")

    def __init__(self, keyed_by: str) -> None:
        self.seen: OrderedDict = OrderedDict()   # digest of a tool_use_id -> None (replay guard)
        self.fp: OrderedDict = OrderedDict()     # (tool, input digest) -> (result digest, tokens, epoch, human turn)
        self.epoch = 0                           # bumped by every call that is not on the allowlist
        self.keyed_by = keyed_by                 # "session" or "opener" (how the conversation was named)


_STAT_KEYS = ("pairs", "errors", "unreadable", "same_turn_mutator", "first", "stale_same",
              "stale_changed", "strict_same", "strict_changed", "would_elide", "suppressed",
              "hyp_tokens_if_pointer", "miss_tokens", "intra_same", "intra_changed",
              "cross_same", "cross_changed")


def _new_stat() -> dict:
    return {k: 0 for k in _STAT_KEYS}


class ElisionStore:
    """The whole shadow state for one gateway process. Thread-safe; bounded; text-free."""

    def __init__(self, salt: Optional[bytes] = None) -> None:
        self.salt = salt if salt is not None else secrets.token_bytes(16)
        self._lock = threading.Lock()
        self.convs: OrderedDict = OrderedDict()
        self.stats: dict = {n: _new_stat() for n in sorted(READ_ONLY_ALLOWLIST)}
        self.other: dict = {}                    # non-allowlisted tool name -> calls seen
        self.tripped: set = set()
        self.latency_ms: deque = deque(maxlen=LATENCY_WINDOW)

    def conversation_key(self, body: Any, session: str = "") -> Optional[tuple]:
        """`(key, keyed_by)` or None. Salted digest of the session id and the first human message,
        the way `learning_store.turn_facts` names a conversation. With no session id two
        conversations that open with the same words collide; `keyed_by` says which case this is."""
        msgs = body.get("messages") if isinstance(body, dict) else None
        if not isinstance(msgs, list):
            return None
        opener = opener_text(msgs)
        if not opener:
            return None
        sess = str(session or "")
        return _digest(self.salt, "conv", sess, opener), ("session" if sess else "opener")

    def _conv(self, key: str, keyed_by: str) -> _Conv:
        conv = self.convs.get(key)
        if conv is not None:
            self.convs.move_to_end(key)
            return conv
        conv = self.convs[key] = _Conv(keyed_by)
        COUNTERS.bump("elide.conv_new." + keyed_by)
        while len(self.convs) > MAX_CONVS:
            self.convs.popitem(last=False)
            COUNTERS.bump("elide.conv_evicted")
        return conv

    @staticmethod
    def _remember(od: OrderedDict, key: Any, cap: int) -> None:
        od[key] = None
        while len(od) > cap:
            od.popitem(last=False)

    def observe_body(self, body: Any, *, session: str = "") -> Optional[dict]:
        """Process every NEW tool pair in `body`; return this request's counts, or None.

        Idempotent over replays: a `tool_use_id` seen before is skipped. Never raises."""
        try:
            named = self.conversation_key(body, session)
            if named is None:
                COUNTERS.bump("elide.skip_no_conversation")
                return None
            key, keyed_by = named
            with self._lock:
                return self._scan(self._conv(key, keyed_by), body["messages"], keyed_by)
        except Exception:
            COUNTERS.bump("elide.error")
            return None

    def _bump(self, req: dict, tool: str, field: str, n: int = 1) -> None:
        self.stats[tool][field] += n
        row = req.setdefault(tool, {})
        row[field] = row.get(field, 0) + n

    def _scan(self, conv: _Conv, msgs: list, keyed_by: str) -> Optional[dict]:
        uses: dict = {}                       # tool_use_id -> (name, input object, eligible)
        req: dict = {}
        other_n = new_pairs = human = 0
        for m in msgs:
            if not isinstance(m, dict):
                continue
            content = m.get("content")
            if m.get("role") == "assistant" and isinstance(content, list):
                blocks = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_use"
                          and isinstance(b.get("id"), str)]
                has_other = any(str(b.get("name")) not in READ_ONLY_ALLOWLIST for b in blocks)
                for b in blocks:
                    name = str(b.get("name"))
                    allowed = name in READ_ONLY_ALLOWLIST
                    uses[b["id"]] = (name, b.get("input"), allowed and not has_other)
                    if allowed:
                        continue
                    d = _digest(self.salt, "use", b["id"])
                    if d in conv.seen:
                        continue
                    self._remember(conv.seen, d, MAX_SEEN_IDS)
                    conv.epoch += 1          # whatever that call did, every older fingerprint is stale
                    other_n += 1
                    n = safe_name(name)
                    if n not in self.other and len(self.other) >= MAX_TOOL_NAMES:
                        n = "(other)"
                    self.other[n] = self.other.get(n, 0) + 1
            elif m.get("role") == "user":
                if not _is_tool_echo(m):
                    human += 1
                if not isinstance(content, list):
                    continue
                for b in content:
                    if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                        continue
                    use = uses.get(b.get("tool_use_id"))
                    if use is None:
                        COUNTERS.bump("elide.unpaired")
                        continue
                    if use[0] not in READ_ONLY_ALLOWLIST:
                        continue
                    d = _digest(self.salt, "res", str(b.get("tool_use_id")))
                    if d in conv.seen:
                        COUNTERS.bump("elide.replay")
                        continue
                    self._remember(conv.seen, d, MAX_SEEN_IDS)
                    new_pairs += 1
                    self._pair(conv, req, use, b, human)
        if not new_pairs and not other_n:
            return None
        return {"keyed": keyed_by, "new_pairs": new_pairs, "other_calls": other_n, "per_tool": req}

    def _pair(self, conv: _Conv, req: dict, use: tuple, block: dict, human: int) -> None:
        name, inp, eligible = use
        self._bump(req, name, "pairs")
        canon = _canon(inp)
        ik = None if canon is None else (name, _digest(self.salt, "in", name, canon))
        if block.get("is_error"):
            self._bump(req, name, "errors")
            if ik:
                conv.fp.pop(ik, None)            # an error is never a prediction, and it voids the last one
            return
        facts = result_facts(block.get("content"))
        if ik is None or facts is None:
            self._bump(req, name, "unreadable")
            return
        if not eligible:
            self._bump(req, name, "same_turn_mutator")
            conv.fp.pop(ik, None)                # ran beside a call that may have changed it: unknowable
            return
        rh, tokens = _digest(self.salt, "result", facts[0]), facts[1]
        prior = conv.fp.get(ik)
        if prior is None:
            self._bump(req, name, "first")
        elif prior[2] != conv.epoch:
            self._bump(req, name, "stale_same" if prior[0] == rh else "stale_changed")
        else:
            same = prior[0] == rh
            candidate = name not in self.tripped          # decided BEFORE the outcome is known
            self._bump(req, name, "strict_same" if same else "strict_changed")
            self._bump(req, name, ("intra_" if prior[3] == human else "cross_")
                       + ("same" if same else "changed"))
            if not candidate:
                self._bump(req, name, "suppressed")
            else:
                self._bump(req, name, "would_elide")
                if same:
                    self._bump(req, name, "hyp_tokens_if_pointer", max(0, tokens - POINTER_TOKENS))
                else:
                    self._bump(req, name, "miss_tokens", tokens)
            self._maybe_trip(name)
        conv.fp[ik] = (rh, tokens, conv.epoch, human)
        conv.fp.move_to_end(ik)
        while len(conv.fp) > MAX_FINGERPRINTS:
            conv.fp.popitem(last=False)

    def _maybe_trip(self, name: str) -> None:
        s = self.stats[name]
        resolved = s["strict_same"] + s["strict_changed"]
        if name not in self.tripped and resolved >= MIN_SAMPLE \
                and s["strict_changed"] / resolved > MAX_MISS_RATE:
            self.tripped.add(name)               # a latch: only a restart (or reset()) clears it
            COUNTERS.bump("elide.tripped." + name)

    def miss_rate(self, tool: str) -> Optional[float]:
        """Misses over resolved candidates for one tool, or None while nothing has resolved."""
        with self._lock:
            s = self.stats.get(tool)
            if not s:
                return None
            resolved = s["strict_same"] + s["strict_changed"]
            return None if resolved == 0 else s["strict_changed"] / resolved

    def predict(self, key: str, tool: str, tool_input: Any) -> dict:
        """What a live elider would decide for this call, WITHOUT changing any state. The same
        rules the shadow scan applies; a harness hook would port them."""
        with self._lock:
            if tool not in READ_ONLY_ALLOWLIST:
                return {"candidate": False, "reason": "not_allowlisted"}
            if tool in self.tripped:
                return {"candidate": False, "reason": "tripped"}
            conv, canon = self.convs.get(key), _canon(tool_input)
            if conv is None or canon is None:
                return {"candidate": False, "reason": "no_prior"}
            prior = conv.fp.get((tool, _digest(self.salt, "in", tool, canon)))
            if prior is None:
                return {"candidate": False, "reason": "no_prior"}
            if prior[2] != conv.epoch:
                return {"candidate": False, "reason": "stale_epoch"}
            return {"candidate": True, "reason": "candidate", "est_tokens": prior[1],
                    "hyp_tokens_if_pointer": max(0, prior[1] - POINTER_TOKENS)}

    def note_latency(self, ms: float) -> None:
        self.latency_ms.append(float(ms))

    def snapshot(self) -> dict:
        """Counts only, safe to serve: per-tool outcomes and rates, trips, other tool names seen."""
        with self._lock:
            tools = {}
            for n, s in self.stats.items():
                resolved = s["strict_same"] + s["strict_changed"]
                tools[n] = dict(s, resolved=resolved, tripped=n in self.tripped,
                                miss_rate=None if resolved == 0 else s["strict_changed"] / resolved)
            return {"tools": tools, "tripped": sorted(self.tripped),
                    "other_calls": dict(self.other), "conversations": len(self.convs),
                    "latency_p95_ms": lk.p95(self.latency_ms), "latency_samples": len(self.latency_ms),
                    "latency_budget_ms": lk.LATENCY_BUDGET_MS,
                    "scope": "this process since start; digests and counts only"}

    def reset(self) -> None:
        """Forget everything, trips included. For tests; nothing in the gateway calls it."""
        with self._lock:
            self.convs.clear()
            self.other.clear()
            self.tripped.clear()
            self.latency_ms.clear()
            self.stats = {n: _new_stat() for n in sorted(READ_ONLY_ALLOWLIST)}


STORE = ElisionStore()

# ------------------------------------------------------------------------------ the seam


def _noop(_usage: Any = None) -> None:
    return None


def _row_detail(obs: dict) -> dict:
    """The compact, text-free `detail` of one shadow row. `record_layer_event` keeps 2000
    characters, so only non-zero counters of the allowlisted tools go in."""
    return {"v": 1, "keyed": obs["keyed"], "new_pairs": obs["new_pairs"],
            "other_calls": obs["other_calls"], "pointer_tokens": POINTER_TOKENS,
            "asked_again": None,     # not observable in shadow: nothing is elided, so nothing is re-asked
            "per_tool": {t: {k: v for k, v in s.items() if v} for t, s in obs["per_tool"].items()}}


def observe(body: Any, headers: Any = None, *, req_headers: Any = None, session: str = "",
            model: str = "", record_event: Optional[Callable] = None, family: str = "anthropic",
            env: Optional[Mapping[str, str]] = None, store: Optional[ElisionStore] = None) -> Callable:
    """The one entry point a handler would call. Returns `on_complete(usage)`; NEVER a body.

    Off (the default), a non-Anthropic family or a non-dict body: returns a no-op and does no work.
    Otherwise reads the request history, updates the in-memory fingerprints and, when the provider
    answers, records ONE `layer_events` row with `tokens_avoided = 0`. `headers` is accepted only so
    the call looks like the other seams; it is never read or changed. Never raises."""
    try:
        if family != "anthropic" or not isinstance(body, dict):
            return _noop
        if lk.layer_mode(LAYER, req_headers, env) == "off":
            return _noop
        st = store if store is not None else STORE
        with lk.timed() as t:
            obs = st.observe_body(body, session=session)
        st.note_latency(t.ms)
        if t.ms > lk.LATENCY_BUDGET_MS:
            COUNTERS.bump("elide.over_latency_budget")
    except Exception:
        COUNTERS.bump("elide.error")
        return _noop
    if obs is None or not obs["new_pairs"]:
        return _noop
    COUNTERS.bump("elide.observed")

    def on_complete(usage: Any = None) -> None:
        try:
            u = usage if isinstance(usage, Mapping) else {}
            if u.get("status") not in (None, 200) or record_event is None:
                COUNTERS.bump("elide.not_recorded")
                return
            # tokens_avoided is 0 ON PURPOSE: nothing was avoided, every call ran. The hypothetical
            # figures live in `detail`, so a shadow row can never add a token or a dollar to a total.
            record_event(LAYER, tokens_avoided=0, model=model, request_id=u.get("request_id"),
                         session=session, basis=BASIS, detail=_row_detail(obs))
            COUNTERS.bump("elide.recorded")
        except Exception:
            COUNTERS.bump("elide.record_error")
    return on_complete

def summarize_details(details: Any) -> dict:
    """Per-tool totals from the `detail` objects of `elide` rows (the reader side; pure).

    The miss rate, and whether it would trip the 5 % rule, are recomputed from the summed counts,
    so they hold across the restarts that the in-memory latch does not survive. A detail that is
    not a mapping is counted as unreadable, never as a zero."""
    tools: dict = {}
    out = {"rows": 0, "unreadable": 0, "tools": tools}
    for d in details:
        out["rows"] += 1
        per = d.get("per_tool") if isinstance(d, Mapping) else None
        if not isinstance(per, Mapping):
            out["unreadable"] += 1
            continue
        for tool, s in per.items():
            if not isinstance(s, Mapping):
                continue
            agg = tools.setdefault(str(tool), _new_stat())
            for k in _STAT_KEYS:
                v = s.get(k)
                if isinstance(v, int) and not isinstance(v, bool) and v > 0:
                    agg[k] += v
    for agg in tools.values():
        resolved = agg["strict_same"] + agg["strict_changed"]
        agg["resolved"] = resolved
        agg["miss_rate"] = None if resolved == 0 else agg["strict_changed"] / resolved
        agg["would_trip"] = bool(resolved >= MIN_SAMPLE
                                 and agg["strict_changed"] / resolved > MAX_MISS_RATE)
    return out

