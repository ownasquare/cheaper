"""Layer: dynamic tool-schema subsetting (spec section 2). SHADOW-ONLY in this version.

WHAT THE SPEC ASKED FOR, AND WHAT THE PROVIDER'S CACHE ALLOWS
--------------------------------------------------------------
The spec asked to send only the top-k tool schemas of a request, keep the full set registered for
the session, and re-send the full set when the model asks for a missing tool. Three facts make
that unsafe as written (the provider pages are read in docs/infra-savings/2026-12-20-tool-subset-
feasibility.md):

  * `tools` is the FIRST block of the cached prefix. "Modifying tool definitions" invalidates the
    entire cache (tools, system, messages), and on a model with preserved thinking a changed
    `tools` array can also turn the next request into a 400. A subset that changes between turns
    therefore costs a full cache rewrite, and cache reads are most of the input spend.
  * The gateway cannot see a model "ask" for a tool it was not sent: the model can only call the
    tools it received. Dropping a tool has no sound capability-loss signal (the model silently
    works around it). The only sound signal is narrow: a `tool_use` of a name that was not sent.
  * The provider already has the cache-safe mechanism: tools stay in `tools` with `defer_loading`
    and are loaded through a tool-search tool, so the prefix never moves. That is a different,
    larger change (the gateway would inject a server tool, the client must round-trip its blocks,
    a deferred tool cannot carry `cache_control`). It is the phase-two route, not this module.

So this module does NOT remove a tool from a request. In `shadow` (and in `on`, which is treated as
`shadow` here) it decides, for every request, which tools it WOULD keep, records what that would
have been worth NET of the cache break a change of the set causes, and returns the caller's own
body unchanged. Its counters are the instrument that answers the questions the ledger cannot: how
big the tool schemas really are, how often a session's tool set changes, whether the client already
defers tools, and how often a tool the scorer would have dropped is then used (a would-be miss).

THE DECISION (pure, deterministic, reproducible after a restart)
----------------------------------------------------------------
  base   = top-k candidates by score against the FIRST user message (the one text that is the same
           on every turn, because the client re-sends its history) + the static relevance map.
           No overlap at all means no basis: nothing is dropped.
  keep   = base + the static always-on tools + `x-cheaper-always-tools` + every tool named by a
           `tool_use` anywhere in history (the docs do not say whether a history tool_use needs its
           tool defined; keeping it is the safe reading) + every tool named by a `tool_reference`
           (the docs give a 400 when one is missing) + the `tool_choice` tool.
  never a candidate: anything that is not a plain custom tool (a dated `type`, a toolset, an MCP
           toolset), any tool already `defer_loading` (the client defers it; nothing to save), any
           tool carrying `cache_control` (it is the cache breakpoint), and any entry it cannot parse.
  The kept tools stay in the client's own order. A client that already defers tools or carries a
  tool-search tool is skipped (`client_defers`). Without a session id the layer skips: nothing can
  be sticky without one.

THE ACCOUNTING (survey rule 2: net of the cache break)
------------------------------------------------------
Dropped tokens are valued at the CALL'S OWN class, not as fresh input: nearly all of them would be
cache reads at 0.1x. When the kept set differs from the one the previous request of the same
(session, tools-digest) would have sent, that turn is a break: every cached token of the call
would be rewritten at the write rate, so the turn is charged (write - read) x cache_read tokens and
claims no saving. Tokens are estimated at 4 characters each, a deliberately LOW count (so the
saving is understated, never overstated); a figure the gateway did not measure is not recorded.

NO PROMPT TEXT, NO TOOL NAME IS STORED. Events and counters hold counts, sizes and 64-bit hashes.
A fault leaves the request untouched and is counted.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk

LAYER = "tool_subset"
RELEVANCE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tool_relevance.json")
ALWAYS_HEADER = "x-cheaper-always-tools"
ENV_K = "CHEAPER_TOOL_SUBSET_K"
ENV_MIN_DROP = "CHEAPER_TOOL_SUBSET_MIN_DROP"

DEFAULT_K = 4
K_MIN, K_MAX = 1, 12
DEFAULT_MIN_DROP_TOKENS = 1000
MAX_ALWAYS_NAMES = 64
MAX_NAME_CHARS = 128
MAX_REQUEST_CHARS = 4000       # of the first user message that is scored
MAX_DESC_CHARS = 240           # of a tool description that is scored
MAX_BLOCKS = 20000             # blocks read from a history, as a work bound
MAX_SESSIONS = 500
MAX_DIGESTS_PER_SESSION = 64
CHARS_PER_TOKEN = 4.0          # a LOW estimate on purpose: the saving is understated
NAME_WEIGHT, DESC_WEIGHT, MAP_WEIGHT = 3.0, 1.0, 4.0

EST_BASIS = ("shadow estimate in fresh-input-token equivalents (read 0.1x, 5-minute write 1.25x, "
             "1-hour write 2x), dropped tokens at 4 chars each; a change of the kept set is "
             "charged (write - read) x cache_read tokens and claims no saving that turn")

_STOP = frozenset("the a an and or of to in on for with is are be this that it as at by from "
                  "please can you could would i me my we our your do does did not no yes".split())
_WORD = re.compile(r"[a-z0-9]{2,}")
_CAMEL = re.compile(r"([a-z0-9])([A-Z])")


# ------------------------------------------------------------------------ the data file

_rel_cache: dict = {"key": None, "value": None}


def load_relevance(path: Optional[str] = None) -> tuple:
    """(always-on names, lowercase tool name -> frozenset of keywords) from the JSON map. Never
    raises: any problem with the file yields no always-on names and no keywords (the scorer then
    has only the name and description overlap). Cached by (path, mtime): one stat per call."""
    path = path or RELEVANCE_FILE
    try:
        key = (path, os.stat(path).st_mtime_ns)
    except OSError:
        return frozenset(), {}
    if _rel_cache["key"] == key:
        return _rel_cache["value"]
    always: frozenset = frozenset()
    kws: dict = {}
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        if isinstance(doc, dict):
            a = doc.get("always")
            if isinstance(a, list):
                always = frozenset(x.strip().lower() for x in a
                                   if isinstance(x, str) and x.strip())
            k = doc.get("keywords")
            if isinstance(k, dict):
                for name, words in k.items():
                    if isinstance(name, str) and isinstance(words, list):
                        kws[name.strip().lower()] = frozenset(
                            w.lower() for w in words if isinstance(w, str) and w.strip())
    except Exception:
        always, kws = frozenset(), {}
    _rel_cache["key"], _rel_cache["value"] = key, (always, kws)
    return always, kws


# ------------------------------------------------------------------------ body readers


def _words(text: Any) -> list:
    if not isinstance(text, str):
        return []
    text = _CAMEL.sub(r"\1 \2", text).lower().replace("_", " ").replace("-", " ")
    return [w for w in _WORD.findall(text) if w not in _STOP]


def _blake(s: str) -> str:
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=8).hexdigest()


def _tool_json(t: Any) -> str:
    try:
        if isinstance(t, dict) and "cache_control" in t:
            t = {k: v for k, v in t.items() if k != "cache_control"}
        return json.dumps(t, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    except Exception:
        return repr(t)[:2000]


def tools_digest(tools: Any) -> str:
    """A 64-bit digest of the whole `tools` array as the client sent it (`cache_control`
    excluded, as it is for every other digest in the gateway). A new digest is a prefix the
    client itself made cold."""
    if not isinstance(tools, list):
        return ""
    return _blake("\x1f".join(_tool_json(t) for t in tools))


def _name(t: Any) -> Optional[str]:
    if isinstance(t, dict):
        n = t.get("name")
        if isinstance(n, str) and n and len(n) <= MAX_NAME_CHARS:
            return n
    return None


def is_candidate(t: Any) -> bool:
    """A plain custom tool the layer may consider dropping. Everything else is kept as is:
    a dated `type` (a provider tool), a toolset, an MCP toolset, a tool the client already
    defers, a tool that carries the cache breakpoint, and anything without a usable name."""
    if not isinstance(t, dict) or _name(t) is None:
        return False
    if t.get("type") not in (None, "custom"):
        return False
    if t.get("defer_loading") or "cache_control" in t:
        return False
    return True


def _client_defers(tools: list) -> bool:
    for t in tools:
        if isinstance(t, dict):
            ty = t.get("type")
            if t.get("defer_loading") or (isinstance(ty, str) and ty.startswith("tool_search_tool")):
                return True
    return False


def _walk_blocks(obj: Any, out_use: set, out_ref: set, budget: list, depth: int = 0) -> None:
    if budget[0] <= 0 or depth > 6:
        return
    if isinstance(obj, list):
        for x in obj:
            _walk_blocks(x, out_use, out_ref, budget, depth + 1)
    elif isinstance(obj, dict):
        budget[0] -= 1
        ty = obj.get("type")
        if ty == "tool_use" and isinstance(obj.get("name"), str):
            out_use.add(obj["name"])
        elif ty == "tool_reference" and isinstance(obj.get("tool_name"), str):
            out_ref.add(obj["tool_name"])
        for key in ("content", "tool_references"):
            v = obj.get(key)
            if isinstance(v, (list, dict)):
                _walk_blocks(v, out_use, out_ref, budget, depth + 1)


def history_names(messages: Any) -> tuple:
    """(names of every `tool_use`, names of every `tool_reference`) anywhere in `messages`."""
    used: set = set()
    refs: set = set()
    if not isinstance(messages, list):
        return used, refs
    budget = [MAX_BLOCKS]
    for m in messages:
        if isinstance(m, dict) and isinstance(m.get("content"), list):
            _walk_blocks(m["content"], used, refs, budget)
    return used, refs


def first_user_text(messages: Any) -> str:
    """Text of the first user turn that has any, capped. It is re-sent unchanged on every turn,
    which is why the base subset is derived from it and from nothing that varies by turn."""
    if not isinstance(messages, list):
        return ""
    for m in messages:
        if isinstance(m, dict) and m.get("role") == "user":
            txt = lk.content_text(m.get("content"))
            if txt.strip():
                return txt[:MAX_REQUEST_CHARS]
    return ""


def forced_tool(tool_choice: Any) -> Optional[str]:
    if isinstance(tool_choice, dict) and tool_choice.get("type") == "tool":
        n = tool_choice.get("name")
        if isinstance(n, str) and n:
            return n
    return None


def always_header(headers: Any) -> set:
    raw = lk.header(headers, ALWAYS_HEADER)
    if not raw:
        return set()
    names: list = []
    for p in raw.split(","):
        p = p.strip()
        if p and len(p) <= MAX_NAME_CHARS and p not in names:
            names.append(p)
    return set(names[:MAX_ALWAYS_NAMES])


def est_tokens_of(t: Any) -> int:
    return int(len(_tool_json(t)) / CHARS_PER_TOKEN)


# ------------------------------------------------------------------------ the scorer


def score_tool(request_words: frozenset, tool: dict, keywords: Mapping) -> float:
    """Keyword overlap of the request with a tool's name (weight 3), the start of its description
    (weight 1) and the static relevance map (weight 4 per hit). Pure; 0.0 means no basis."""
    name = _name(tool) or ""
    s = NAME_WEIGHT * len(request_words.intersection(_words(name)))
    desc = tool.get("description")
    if isinstance(desc, str):
        s += DESC_WEIGHT * len(request_words.intersection(_words(desc[:MAX_DESC_CHARS])))
    s += MAP_WEIGHT * len(request_words.intersection(keywords.get(name.lower(), ())))
    return s


def derive_base(tools: list, text: str, k: int, keywords: Mapping,
                skip: frozenset = frozenset()) -> frozenset:
    """The top-k candidate names by score against `text`; ties go to the client's own order.
    Only tools with a positive score qualify: with no overlap the base is empty and the caller
    drops nothing. `skip` (lowercase) names the always-on tools: they are kept anyway, so they
    must not use up one of the k slots."""
    rw = frozenset(_words(text))
    if not rw:
        return frozenset()
    scored = []
    for i, t in enumerate(tools):
        if is_candidate(t) and _name(t).lower() not in skip:
            sc = score_tool(rw, t, keywords)
            if sc > 0:
                scored.append((-sc, i, _name(t)))
    scored.sort()
    return frozenset(n for _s, _i, n in scored[:k])


# ------------------------------------------------------------------------ the registry


@dataclass
class Entry:
    base: frozenset
    keep: frozenset
    keep_digest: str
    ts: float
    sent: str = ""               # what the layer would have SENT: the kept digest, or "full"


class Registry:
    """Bounded memory of the last decision per (session, tools digest). It is a measurement aid
    and a pin for a compacted conversation, not the source of the decision: a lost entry is
    re-derived from the first user message and gives the same base."""

    def __init__(self, max_entries: int = MAX_SESSIONS) -> None:
        self.max_entries = max_entries
        self._e: "OrderedDict[tuple, Entry]" = OrderedDict()
        self._digests: "OrderedDict[str, set]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: tuple) -> Optional[Entry]:
        with self._lock:
            e = self._e.get(key)
            if e is not None:
                self._e.move_to_end(key)
            return e

    def put(self, key: tuple, entry: Entry) -> None:
        with self._lock:
            self._e[key] = entry
            self._e.move_to_end(key)
            while len(self._e) > self.max_entries:
                self._e.popitem(last=False)

    def note_digest(self, session: str, digest: str) -> tuple:
        """(session_is_new, digest_is_new_for_this_session)."""
        with self._lock:
            seen = self._digests.get(session)
            new_session = seen is None
            if seen is None:
                seen = self._digests[session] = set()
            self._digests.move_to_end(session)
            new_digest = digest not in seen
            if new_digest and len(seen) < MAX_DIGESTS_PER_SESSION:
                seen.add(digest)
            while len(self._digests) > self.max_entries:
                self._digests.popitem(last=False)
            return new_session, new_digest

    def __len__(self) -> int:
        return len(self._e)


REGISTRY = Registry()


# ------------------------------------------------------------------------ the decision


@dataclass(frozen=True)
class Decision:
    reason: str                              # "ok" or the skip reason
    n_tools: int = 0
    n_custom: int = 0
    n_candidates: int = 0
    n_deferred: int = 0
    has_search_tool: bool = False
    tools_tokens_est: int = 0                # of the candidates (the part that could be dropped)
    kept: tuple = ()                         # names kept, in the client's own order
    dropped: tuple = ()                      # names that would be dropped, in the client's order
    drop_tokens_est: int = 0
    full_digest: str = ""
    keep_digest: str = ""
    changed: bool = False                    # the kept set differs from the previous request's
    miss_reasons: tuple = ()                 # why a name outside the base was newly needed
    new_session: Optional[bool] = None       # None: not known (no session id)
    new_digest: Optional[bool] = None


def _int_env(env: Mapping, name: str, default: int, lo: int, hi: int) -> int:
    try:
        v = int(str(env.get(name, "")).strip())
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def decide(body: Any, headers: Any, *, session: str, env: Mapping, registry: Registry,
           now: float, relevance: Optional[tuple] = None) -> tuple:
    """(Decision, Entry to store or None). Reads the registry; the caller commits the entry."""
    if not lk.is_anthropic_messages(body):
        return Decision("shape"), None
    tools = body.get("tools")
    if not isinstance(tools, list) or not tools:
        return Decision("no_tools"), None
    cand = [t for t in tools if is_candidate(t)]
    shape = dict(
        n_tools=len(tools),
        n_custom=sum(1 for t in tools if isinstance(t, dict) and t.get("type") in (None, "custom")),
        n_candidates=len(cand),
        n_deferred=sum(1 for t in tools if isinstance(t, dict) and t.get("defer_loading")),
        has_search_tool=any(isinstance(t, dict) and isinstance(t.get("type"), str)
                            and t["type"].startswith("tool_search_tool") for t in tools),
        tools_tokens_est=sum(est_tokens_of(t) for t in cand),
        full_digest=tools_digest(tools))
    if not session:
        return Decision("no_session", **shape), None
    new_session, new_digest = registry.note_digest(session, shape["full_digest"])
    shape.update(new_session=new_session, new_digest=new_digest)
    if _client_defers(tools):
        return Decision("client_defers", **shape), None
    if not cand:
        return Decision("no_candidates", **shape), None

    always_static, keywords = relevance if relevance is not None else load_relevance()
    k = _int_env(env, ENV_K, DEFAULT_K, K_MIN, K_MAX)
    min_drop = _int_env(env, ENV_MIN_DROP, DEFAULT_MIN_DROP_TOKENS, 0, 10_000_000)
    prev = registry.get((session, shape["full_digest"]))
    base = prev.base if prev is not None else derive_base(
        tools, first_user_text(body.get("messages")), k, keywords, frozenset(always_static))

    used, refs = history_names(body.get("messages"))
    forced = forced_tool(body.get("tool_choice"))
    from_header = always_header(headers)
    cand_names = [_name(t) for t in cand]
    static_keep = {n for n in cand_names if n.lower() in always_static}

    keep_names = set(base) | from_header | used | refs | static_keep
    if forced:
        keep_names.add(forced)
    kept = tuple(n for n in cand_names if n in keep_names)
    dropped = tuple(n for n in cand_names if n not in keep_names)
    keep_digest = _blake("\x1f".join(kept))

    # A would-be miss: a candidate the base did not choose that the conversation then needed,
    # newly so on this request. It is what the shadow run measures in place of a capability-loss
    # signal the gateway cannot see.
    needed: dict = {}
    for n in used:
        needed[n] = "history_use"
    for n in refs:
        needed.setdefault(n, "reference")
    if forced:
        needed.setdefault(forced, "tool_choice")
    cand_set = set(cand_names)
    miss = [r for n, r in needed.items()
            if n in cand_set and n not in base and n not in static_keep
            and n not in from_header and (prev is None or n not in prev.keep)]

    dropped_set = set(dropped)
    drop_tok = sum(est_tokens_of(t) for t in cand if _name(t) in dropped_set)
    if not base:
        reason, dropped, drop_tok = "no_signal", (), 0
    elif not dropped:
        reason = "nothing_to_drop"
    elif drop_tok < min_drop:
        reason = "below_min_drop"
    else:
        reason = "ok"
    # What the layer would have SENT: the kept subset only when it would act, else the client's own
    # full set. A turn on which that differs from the previous turn's is a break, whichever way
    # (a widening, a fall below the floor, or a subset starting mid-conversation).
    sent = keep_digest if reason == "ok" else "full"
    changed = prev is not None and prev.sent != sent
    entry = Entry(frozenset(base), frozenset(keep_names), keep_digest, now, sent)
    common = dict(shape, kept=kept, keep_digest=keep_digest, changed=changed,
                  miss_reasons=tuple(sorted(miss)))
    return Decision(reason, dropped=dropped, drop_tokens_est=drop_tok, **common), entry


# ------------------------------------------------------------------------ the accounting


def _usage_ints(usage: Mapping) -> Optional[tuple]:
    def num(k: str) -> Optional[int]:
        v = usage.get(k)
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None

    cr, inn = num("cache_read"), num("input_tokens")
    if cr is None or inn is None:
        return None
    return cr, num("cache_create_5m") or 0, num("cache_create_1h") or 0, inn


def net_estimate(drop_tokens: int, changed: bool, usage: Mapping) -> Optional[dict]:
    """Shadow estimate for ONE response, in fresh-input-token equivalents, or None when the
    provider did not report the cache split. See EST_BASIS."""
    u = _usage_ints(usage)
    if u is None:
        return None
    cr, c5, c1, inn = u
    w = 2.0 if c1 > c5 else 1.25
    if changed:
        gross, loss = 0.0, (w - 0.1) * cr
    elif cr > 0:
        gross, loss = 0.1 * min(drop_tokens, cr), 0.0
    elif c5 + c1 > 0:
        gross, loss = w * min(drop_tokens, c5 + c1), 0.0
    else:
        gross, loss = 1.0 * min(drop_tokens, inn), 0.0
    return {"gross": int(round(gross)), "loss": int(round(loss)),
            "net": int(round(gross - loss)), "input_total": cr + c5 + c1 + inn}


# ------------------------------------------------------------------------ the seam


@dataclass
class ToolSubsetCtx:
    mode: str
    decision: Decision
    session: str


def count(ev: "lk.LayerEvent", bump: Callable) -> None:
    """Fold an event's `detail['counters']` into a counter set (`more_layers.COUNTERS.bump`)."""
    try:
        for name, n in (ev.detail.get("counters") or {}).items():
            if isinstance(n, int) and not isinstance(n, bool) and n:
                bump(f"{ev.layer}.{name}", n)
    except Exception:
        pass


def _counters(d: Decision) -> dict:
    c = {"requests": 1, "tools_sum": d.n_tools, "candidates_sum": d.n_candidates,
         "deferred_sum": d.n_deferred, "tools_tokens_est_sum": d.tools_tokens_est}
    if d.has_search_tool:
        c["search_tool_requests"] = 1
    if d.new_digest is True:
        c["digest_new"] = 1
    elif d.new_digest is False:
        c["digest_repeat"] = 1
    if d.new_session:
        c["sessions_seen"] = 1
    if d.reason == "ok":
        c["would_drop_tokens_est_sum"] = d.drop_tokens_est
        c["would_keep_sum"] = len(d.kept)
        c["would_drop_sum"] = len(d.dropped)
    if d.changed:
        c["changed"] = 1
    if d.miss_reasons:
        c["miss"] = 1
        for r in d.miss_reasons:
            c[f"miss.{r}"] = c.get(f"miss.{r}", 0) + 1
    return c


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping] = None, now: Optional[float] = None,
                registry: Optional[Registry] = None, relevance: Optional[tuple] = None) -> tuple:
    """Returns `(body, ctx)`. The body is ALWAYS the caller's own object: this version only
    observes. `ctx` is None when the layer is off."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    env = env if env is not None else os.environ
    now = time.time() if now is None else now
    registry = REGISTRY if registry is None else registry
    d = Decision("ineligible")
    with lk.timed() as t:
        try:
            if provider != "anthropic":
                d = Decision("provider")
            else:
                d, entry = decide(body, headers, session=session, env=env, registry=registry,
                                  now=now, relevance=relevance)
                if entry is not None:
                    registry.put((session, d.full_digest), entry)
        except Exception as exc:                       # a layer fault never reaches the request
            d = Decision("error:" + type(exc).__name__)
    counters = _counters(d) if d.n_tools else {}
    if mode == "on":
        counters["on_ignored"] = 1
    action = "shadow" if d.reason == "ok" else "skip:" + d.reason
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, False, session=session, reason=d.reason, overhead_ms=t.ms,
        detail={"counters": counters, "n_tools": d.n_tools, "n_candidates": d.n_candidates,
                "would_drop_tokens_est": d.drop_tokens_est, "changed": d.changed,
                "miss": list(d.miss_reasons), "digest": d.full_digest,
                "on_requested": mode == "on"}))
    return body, ToolSubsetCtx(mode, d, session)


def post_usage(ctx: Optional[ToolSubsetCtx], usage: Any, *, sink: Any = None) -> None:
    """Fold the provider-reported usage of a response into the shadow estimate."""
    if ctx is None or not isinstance(usage, Mapping) or not ctx.decision.n_tools:
        return
    d = ctx.decision
    counters: dict = {}
    u = _usage_ints(usage)
    if u is not None:
        # The measured share of input that the candidate schemas are: the same requests on both
        # sides of the ratio, so it is a real fraction and not a mix of populations.
        counters["input_tokens_with_usage_sum"] = sum(u)
        counters["tools_tokens_est_with_usage_sum"] = d.tools_tokens_est
        counters["usage_requests"] = 1
    est = net_estimate(d.drop_tokens_est, d.changed, usage) if (d.reason == "ok" or d.changed) else None
    if est is not None:
        counters["shadow_gross_est_sum"] = est["gross"]
        counters["shadow_loss_est_sum"] = est["loss"]
        counters["shadow_net_pos_est_sum"] = max(est["net"], 0)
        counters["shadow_net_neg_est_sum"] = max(-est["net"], 0)
        if d.changed:
            counters["shadow_breaks"] = 1
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", False, session=ctx.session, reason="usage",
        est_basis=EST_BASIS if est is not None else None,
        observed={k: usage.get(k) for k in ("input_tokens", "cache_read", "cache_create_5m",
                                            "cache_create_1h")},
        detail={"counters": counters, "est": est}))
