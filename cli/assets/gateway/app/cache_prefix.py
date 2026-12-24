"""Shared engine for the delta-context and hoisting layers: segment a request, hash it,
and place a `cache_control` breakpoint. Pure; no I/O; no import from router/store/app.

WHAT THE SPEC ASKED FOR, AND WHAT THE WIRE ALLOWS
-------------------------------------------------
Spec section 3 asked to send unchanged context blocks "by reference (hash)" and only the
changed blocks in full. No provider accepts a reference to a block. Prompt caching is a
PREFIX cache: the full bytes go on the wire every call and the provider recognises a
byte-identical prefix up to a `cache_control` breakpoint (platform.claude.com, "Prompt
caching", read 2026-12-21). So the only real lever a proxy has is where the breakpoint
goes, and that is what this engine decides. Nothing here shrinks a request.

PROVIDER FACTS THIS ENGINE RESPECTS (observed in the docs, 2026-12-21)
  * at most 4 breakpoints per request, so the layers add one each and only when the client
    set none (a fifth on a client that already has four is a 400);
  * empty text blocks and thinking / redacted_thinking blocks cannot carry `cache_control`;
  * a prompt shorter than the model's minimum cacheable length is processed without caching
    and without an error (512 / 1,024 / 2,048 / 4,096 tokens by model), so a short prefix is
    skipped rather than marked;
  * `cache_control` is not part of the preserved-thinking prefix check, so adding one does not
    invalidate thinking. Rewriting an earlier message would, so a str is converted to a one-
    block list ONLY when the body holds no thinking block at all.

Digests are 64-bit and include the segment's position, so identical text at two positions
never compares equal (the spec's "sequence number with each hash reference"). The
`cache_control` key itself is excluded from every digest, so marking a block never changes
what the next call compares against.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from array import array
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk

MAX_BREAKPOINTS = 4
TTL_SECONDS = 300                  # the default cache lifetime: a gap beyond it means no read
DELTA_LIMIT = 0.5                  # spec: skip when more than half the context changed
MAX_SESSIONS = 500
CACHE_CONTROL = {"type": "ephemeral"}
_NO_CACHE_TYPES = frozenset({"thinking", "redacted_thinking"})

# (pattern, minimum cacheable tokens), first match wins, most specific first. Source: the
# prompt-caching page's "Cache limitations" table, 2026-12-21. A model not listed gets the
# largest minimum, which can only cause a skip, never a pointless marker.
_MIN_RULES = tuple((re.compile(p), n) for p, n in (
    (r"sonnet-5-5", 512), (r"haiku-5-5", 512), (r"opus-5(?!\d)", 512),
    (r"fable-5", 512), (r"mythos-5", 512),
    (r"sonnet-5(?!\d)", 1024), (r"sonnet-4-6", 1024), (r"opus-4-8", 1024),
    (r"opus-4-1(?!\d)", 1024),
    (r"mythos-preview", 2048), (r"opus-4-7", 2048),
    (r"opus-4-6", 4096), (r"opus-4-5", 4096), (r"haiku-4-5", 4096),
))
DEFAULT_MIN_TOKENS = 4096


def min_cacheable_tokens(model: Any) -> int:
    m = str(model or "").lower()
    for rgx, n in _MIN_RULES:
        if rgx.search(m):
            return n
    return DEFAULT_MIN_TOKENS


@dataclass(frozen=True)
class Segment:
    region: str                 # "head" (tools, system) or "conv" (messages)
    kind: str                   # "tool" | "system" | "message"
    i: int                      # tool / system-block / message index
    j: Optional[int]            # block index inside a list `content`; None for a bare str
    chars: int
    markable: bool              # an existing dict block that may carry cache_control
    convertible: bool           # a non-empty str that could become a one-block list


@dataclass
class Analysis:
    segs: list
    digests: "array"
    head_len: int
    total_chars: int
    client_breakpoints: int
    has_thinking_blocks: bool
    model: str


def _strip(blk: Any) -> Any:
    if isinstance(blk, dict) and "cache_control" in blk:
        return {k: v for k, v in blk.items() if k != "cache_control"}
    return blk


def _digest(pos: int, tag: str, obj: Any) -> tuple[int, int]:
    s = json.dumps([pos, tag, obj], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    h = hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=8).digest()
    return int.from_bytes(h, "big"), len(s)


def _markable(blk: Any) -> bool:
    if not isinstance(blk, dict):
        return False
    t = blk.get("type")
    if t in _NO_CACHE_TYPES:
        return False
    if t == "text":
        txt = blk.get("text")
        return isinstance(txt, str) and bool(txt.strip())
    return True


def _count_cc(obj: Any, depth: int = 0) -> int:
    if depth > 4:
        return 0
    n = 0
    if isinstance(obj, dict):
        if "cache_control" in obj:
            n += 1
        c = obj.get("content")
        if isinstance(c, list):
            n += sum(_count_cc(b, depth + 1) for b in c)
    elif isinstance(obj, list):
        n += sum(_count_cc(b, depth + 1) for b in obj)
    return n


def count_breakpoints(body: dict) -> int:
    """Every cache breakpoint the client already set, including the top-level automatic one."""
    n = 1 if isinstance(body, dict) and body.get("cache_control") else 0
    n += _count_cc(body.get("tools"))
    sysv = body.get("system")
    n += _count_cc(sysv) if isinstance(sysv, list) else 0
    for m in body.get("messages") or []:
        if isinstance(m, dict) and isinstance(m.get("content"), list):
            n += _count_cc(m["content"])
    return n


def has_thinking_blocks(body: dict) -> bool:
    for m in body.get("messages") or []:
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and any(
                isinstance(b, dict) and b.get("type") in _NO_CACHE_TYPES for b in c):
            return True
    return False


def analyze(body: dict) -> Analysis:
    segs: list = []
    digs = array("Q")
    total = 0

    def add(region: str, kind: str, i: int, j: Optional[int], markable: bool,
            convertible: bool, tag: str, obj: Any) -> None:
        nonlocal total
        d, n = _digest(len(digs), tag, obj)
        digs.append(d)
        total += n
        segs.append(Segment(region, kind, i, j, n, markable, convertible))

    tools = body.get("tools")
    if isinstance(tools, list):
        for i, t in enumerate(tools):
            add("head", "tool", i, None, isinstance(t, dict), False, "tool", _strip(t))
    sysv = body.get("system")
    if isinstance(sysv, str):
        add("head", "system", 0, None, False, bool(sysv.strip()), "system", sysv)
    elif isinstance(sysv, list):
        for i, b in enumerate(sysv):
            add("head", "system", i, None, _markable(b), False, "system", _strip(b))
    head_len = len(segs)
    for mi, m in enumerate(body.get("messages") or []):
        if not isinstance(m, dict):
            add("conv", "message", mi, None, False, False, "bad", repr(m)[:200])
            continue
        role, c = m.get("role"), m.get("content")
        tag = "m:" + str(role)
        if isinstance(c, str):
            add("conv", "message", mi, None, False, bool(c.strip()), tag, c)
        elif isinstance(c, list):
            for bj, b in enumerate(c):
                add("conv", "message", mi, bj, _markable(b), False, tag, _strip(b))
        else:
            add("conv", "message", mi, None, False, False, tag, c)
    return Analysis(segs, digs, head_len, total, count_breakpoints(body),
                    has_thinking_blocks(body), str(body.get("model") or ""))


def common_prefix(a: "array", b: "array") -> int:
    n = min(len(a), len(b))
    i = 0
    while i < n and a[i] == b[i]:
        i += 1
    return i


def last_usable_before(an: Analysis, end: int, start: int = 0) -> Optional[int]:
    """Index of the last segment in [start, end) that can carry the breakpoint."""
    allow = not an.has_thinking_blocks
    for k in range(min(end, len(an.segs)) - 1, start - 1, -1):
        s = an.segs[k]
        if s.markable or (allow and s.convertible):
            return k
    return None


def prefix_tokens(an: Analysis, upto_inclusive: int) -> int:
    return lk.est_tokens(sum(s.chars for s in an.segs[:upto_inclusive + 1]))


def mark(body: dict, seg: Segment, allow_convert: bool) -> Optional[dict]:
    """A copy of `body` with one breakpoint on `seg`, or None when it cannot be placed.
    Only the path to the block is copied; every other object is shared with the input."""
    out = dict(body)
    if seg.kind == "tool":
        tools = list(body["tools"])
        t = tools[seg.i]
        if not isinstance(t, dict) or "cache_control" in t:
            return None
        tools[seg.i] = {**t, "cache_control": dict(CACHE_CONTROL)}
        out["tools"] = tools
        return out
    if seg.kind == "system":
        sysv = body["system"]
        if isinstance(sysv, list):
            blocks = list(sysv)
            b = blocks[seg.i]
            if not isinstance(b, dict) or "cache_control" in b:
                return None
            blocks[seg.i] = {**b, "cache_control": dict(CACHE_CONTROL)}
            out["system"] = blocks
            return out
        if isinstance(sysv, str) and allow_convert and sysv.strip():
            out["system"] = [{"type": "text", "text": sysv, "cache_control": dict(CACHE_CONTROL)}]
            return out
        return None
    if seg.kind == "message":
        msgs = list(body["messages"])
        m = msgs[seg.i]
        c = m.get("content") if isinstance(m, dict) else None
        if isinstance(c, list) and seg.j is not None:
            blocks = list(c)
            b = blocks[seg.j]
            if not isinstance(b, dict) or "cache_control" in b:
                return None
            blocks[seg.j] = {**b, "cache_control": dict(CACHE_CONTROL)}
            msgs[seg.i] = {**m, "content": blocks}
        elif isinstance(c, str) and allow_convert and c.strip():
            msgs[seg.i] = {**m, "content": [
                {"type": "text", "text": c, "cache_control": dict(CACHE_CONTROL)}]}
        else:
            return None
        out["messages"] = msgs
        return out
    return None


# ----------------------------------------------------------------------- per-session state


@dataclass
class LayerCounters:
    applied: int = 0
    zero_streak: int = 0
    disabled: bool = False


@dataclass
class SessionState:
    digests: "array"
    head_len: int
    ts: float
    counters: dict = field(default_factory=dict)       # layer name -> LayerCounters


class PrefixTracker:
    """Bounded per-session memory of the previous call. 8 bytes per segment."""

    def __init__(self, max_sessions: int = MAX_SESSIONS) -> None:
        self.max_sessions = max_sessions
        self._s: "OrderedDict[str, SessionState]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, session: str) -> Optional[SessionState]:
        with self._lock:
            st = self._s.get(session)
            if st is not None:
                self._s.move_to_end(session)
            return st

    def commit(self, session: str, an: Analysis, now: float) -> SessionState:
        with self._lock:
            old = self._s.get(session)
            st = SessionState(an.digests, an.head_len, now, old.counters if old else {})
            self._s[session] = st
            self._s.move_to_end(session)
            while len(self._s) > self.max_sessions:
                self._s.popitem(last=False)
            return st

    def counters(self, session: str, layer: str) -> LayerCounters:
        with self._lock:
            st = self._s.get(session)
            if st is None:
                return LayerCounters()
            return st.counters.setdefault(layer, LayerCounters())

    def __len__(self) -> int:
        return len(self._s)


STANDARD_RATIOS = (0.1, 1.25, 2.0)     # read, 5-minute write, 1-hour write, over the base input price


def cache_ratios(model: Any) -> tuple[float, float, float]:
    """(read, 5-minute write, 1-hour write) price of `model` over its base input price, from the
    price catalog. No model, no catalog row or any fault: the standard multipliers."""
    if not isinstance(model, str) or not model:
        return STANDARD_RATIOS
    try:
        import pricing                 # lazy: it loads the catalog, and this engine stays import-light
        r = pricing.rates_for(pricing.resolve_model(model))
        ratios = (r["cacheRead"] / r["in"], r["cacheWrite"] / r["in"], r["cacheWrite1h"] / r["in"])
        return ratios if ratios[0] > 0 else STANDARD_RATIOS
    except Exception:
        return STANDARD_RATIOS


def record_usage(tracker: PrefixTracker, layer: str, session: str, applied: bool,
                 usage: Any, *, model: Any = None) -> tuple[Optional[dict], Optional[int]]:
    """Fold one response's provider-reported cache usage into the session counters.

    Returns (observed, est_net_tokens_avoided). The estimate is net of the write premium,
    in fresh-input-token equivalents, at the served model's catalog ratios (an unknown
    model: read 0.1x, 5-minute write 1.25x, 1-hour write 2x), and is only produced for a call this layer marked.
    A layer that marks two calls in a row and reads nothing is losing money (it pays the
    write premium for no reads), so after two such calls it turns itself off for the session.
    """
    if not isinstance(usage, Mapping):
        return None, None

    def num(k: str) -> Optional[int]:
        v = usage.get(k)
        return v if isinstance(v, int) and not isinstance(v, bool) else None

    observed = {"cache_read": num("cache_read"), "cache_create_5m": num("cache_create_5m"),
                "cache_create_1h": num("cache_create_1h"), "input_tokens": num("input_tokens")}
    est = None
    if applied:
        c = tracker.counters(session, layer)
        c.applied += 1
        rd = observed["cache_read"]
        if c.applied >= 2 and rd is not None:
            c.zero_streak = c.zero_streak + 1 if rd == 0 else 0
            if c.zero_streak >= 2:
                c.disabled = True
        if rd is not None:
            read, write_5m, write_1h = cache_ratios(model)
            est = int(round((1 - read) * rd
                            - (write_5m - 1) * (observed["cache_create_5m"] or 0)
                            - (write_1h - 1) * (observed["cache_create_1h"] or 0)))
    return observed, est


EST_BASIS = ("net of write premium: (1-read)*cache_read - (write_5m-1)*cache_create_5m - "
             "(write_1h-1)*cache_create_1h, fresh-input-token equivalents at the served model's price-catalog "
             "ratios (unknown model: 0.1x/1.25x/2x); "
             "attributable because the client set no breakpoint of its own")


@dataclass
class CacheCtx:
    layer: "CacheLayer"
    mode: str
    applied: bool
    session: str
    reason: str
    model: Optional[str] = None        # the served model, for its cache price ratios


class CacheLayer:
    """Common skeleton for a breakpoint layer. A subclass sets LAYER and implements
    `decide(an, client_breakpoints, prev, session, now) -> dict` returning at least
    `reason` ("ok" or a skip reason) and, when ok, `boundary` (a segment index)."""

    LAYER = ""

    def __init__(self, tracker: Optional[PrefixTracker] = None) -> None:
        self.tracker = tracker or PrefixTracker()

    def decide(self, an: Analysis, cb: int, prev: Optional[SessionState],
               session: str, now: float) -> dict:
        raise NotImplementedError

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None,
                    session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                    now: Optional[float] = None, analysis: Optional[Analysis] = None,
                    client_breakpoints: Optional[int] = None) -> tuple[Any, Optional[CacheCtx]]:
        mode = lk.layer_mode(self.LAYER, headers, env)
        if mode == "off":
            return body, None
        now = time.time() if now is None else now
        new_body, info = body, {"reason": "ineligible"}
        with lk.timed() as t:
            try:
                if provider != "anthropic":
                    info = {"reason": "provider"}
                elif not lk.is_anthropic_messages(body):
                    info = {"reason": "shape"}
                elif not session:
                    info = {"reason": "no_session"}
                else:
                    an = analysis or analyze(body)
                    cb = an.client_breakpoints if client_breakpoints is None else client_breakpoints
                    prev = self.tracker.get(session)      # snapshot BEFORE this call is committed
                    info = self.decide(an, cb, prev, session, now)
                    if info["reason"] == "ok" and mode == "on":
                        marked = mark(body, an.segs[info["boundary"]], not an.has_thinking_blocks)
                        if marked is None:
                            info = {**info, "reason": "not_markable"}
                        else:
                            new_body = marked
                    self.tracker.commit(session, an, now)
            except Exception as exc:                      # a layer fault never reaches the request
                info, new_body = {"reason": "error:" + type(exc).__name__}, body
        applied = new_body is not body
        would = info["reason"] == "ok"
        action = "apply" if applied else ("shadow" if (would and mode == "shadow")
                                          else "skip:" + info["reason"])
        detail = {k: v for k, v in info.items() if k not in ("reason", "boundary")}
        lk.emit(sink, lk.LayerEvent(self.LAYER, mode, action, applied, session=session,
                                    reason=info["reason"], overhead_ms=t.ms, detail=detail))
        return new_body, CacheCtx(self, mode, applied, session, info["reason"],
                                  body.get("model") if isinstance(body, dict) else None)

    def post_usage(self, ctx: Optional[CacheCtx], usage: Any, *, sink: Any = None) -> None:
        """Record provider-reported cache usage for a call this layer marked, or would have
        marked in shadow mode (the shadow group is the control)."""
        if ctx is None or ctx.reason != "ok":
            return
        observed, est = record_usage(self.tracker, self.LAYER, ctx.session, ctx.applied, usage,
                                     model=ctx.model)
        if observed is None:
            return
        lk.emit(sink, lk.LayerEvent(
            self.LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
            observed=observed, est_tokens_avoided=est, est_basis=EST_BASIS if est is not None else None,
            detail={"marked": ctx.applied}))


def run_cache_layers(body: dict, layers: list, **kw: Any) -> tuple[dict, list]:
    """Run several cache layers (hoist, then delta) against ONE analysis of the original
    body and ONE count of the client's own breakpoints, so each sees the same picture and
    the pair adds at most two markers."""
    an = analyze(body)
    ctxs = []
    for layer in layers:
        body, ctx = layer.pre_forward(body, analysis=an,
                                      client_breakpoints=an.client_breakpoints, **kw)
        ctxs.append(ctx)
    return body, ctxs
