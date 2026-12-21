"""Marginal-cost context resizing (layer `resize`): shed old tool output ONLY to climb back under a
model's long-context price cliff, and only when the net saving is positive.

WHY IT LOOKS LIKE THIS (step zero, docs/infra-savings/2026-12-21-resize-step-zero.md)
-----------------------------------------------------------------------------------
* The catalog's `longContext` tier is a CLIFF, not a slope. `pricing.rates_for` reprices every
  rate of a call (input, output, cache read, both cache writes) once the whole prompt is over
  `longContext.over`. Dropping a block that leaves the prompt over `over` saves only the slope,
  and the slope is net NEGATIVE while the prompt cache is warm (the dropped block moves the
  cached prefix; everything after it is written again at 1.25x instead of read at 0.1x). So
  this layer acts only when the drop brings the prompt back under `over`, with room to spare.
* Prompt caching is a prefix cache, and the client re-sends its ORIGINAL history every turn. A
  drop therefore has to be reproduced byte for byte on every later turn: decisions are
  memoized per session, keyed by (position, content digest), and only ever ADD to the memo.
  Tightening with spend adds drops; it never undoes one.
* The prompt size is anchored on the previous call's provider-REPORTED usage, scaled by the
  characters of the request. `layer_kit.est_tokens` over-counts on purpose and, at a cliff,
  an over-count means a pointless drop plus a cache rewrite. No anchor, no action.
* A rewrite of an earlier message fails the provider's preserved-thinking prefix check on the
  models this product routes to (docs/infra-savings/2026-12-21-six-layer-feasibility.md,
  section 4). So a request that asks for thinking or carries a thinking block gets NO NEW drop,
  and neither does one that already carries `context_management` (the shipped trim layer's
  provider-native clearing, which never counts as a change). A memo that already exists keeps
  being re-applied on such a request: the model produced its thinking against the dropped
  history, and un-dropping it later is the very change the provider refuses.

WHAT IS DROPPED, AND WHAT IS NOT
--------------------------------
Only a `tool_result` block is a candidate, and it is REPLACED IN PLACE by a one-line pointer
(never removed, so `tool_use`/`tool_result` pairing and role alternation survive). The wire
has no marker for a "history summary" or a "memory record": a compaction summary is a user
text block, a memory record is a `<system-reminder>` text block, and both are kept. The
conservative keep-set (everything below is never touched):
    system, tools, the first user message, the last RECENT_MESSAGES messages, a result that is
    an error, a result with no matching `tool_use`, a result holding an image or document, a
    block with its own `cache_control`, a block containing the literal `cheaper:keep`, a result
    of a tool named in CHEAPER_RESIZE_KEEP_TOOLS, a result under MIN_BLOCK_CHARS, and every
    request that holds a thinking block.
What this MISSES: a large old result the model still depends on (it is replaced, and the model
may run the tool again, which costs more); an open decision whose evidence is an old result.
Assistant and user text are never dropped, so a decision stated in text is kept. The numbers
below are starting values, not measured optima.

MONEY
-----
`post_usage` compares the call's ACTUAL provider-reported cost (which already includes any cache
write the drop caused) with an estimated counterfactual (the same call with every elided token
put back, billed at the sheet that prompt would have hit). The difference is the net estimate. A
net loss is reported as a loss, never as 0 avoided. `shadow` records what it would have done and
changes nothing; it writes no saving.

Imports: layer_kit, cache_prefix (the cache TTL and the thinking-block check) and pricing (a
read-only catalog). Nothing from router, fingerprints, store, metrics or app.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import cache_prefix as cp
import layer_kit as lk

LAYER = "resize"
POINTER_PREFIX = "[cheaper:resize]"
KEEP_MARKER = "cheaper:keep"
ENV_KEEP_TOOLS = "CHEAPER_RESIZE_KEEP_TOOLS"
EST_BASIS = ("cliff counterfactual: actual provider-reported cost (includes the cache write the drop "
             "caused) vs the same call with the elided tokens put back, billed at the sheet that "
             "prompt would have hit; the elided size is an estimate (chars x the session's measured "
             "tokens per char)")

# Starting values, NOT measured optima. Shadow mode exists to tune them from real traffic.
RECENT_MESSAGES = 12          # the newest messages are never touched
MIN_BLOCK_CHARS = 1500        # a smaller result is not worth the pointer (about 500 tokens)
TRIGGER_MARGIN = 0.03         # act only when the estimate is over `over` by this much
TARGET_FRACTION = 0.90        # shed down to this share of `over`, so the next turns do not re-fire
PRIOR_TOOL_RESULT = 0.30      # value density of a fresh tool result
HALF_LIFE_MESSAGES = 20.0     # the density halves every this many messages of age
THETA_BASE = 0.11             # drop a block whose density is at or under this ...
THETA_PER_PREMIUM = 0.05      # ... plus this per unit of long-context price premium over 1x
THETA_MAX = 0.45
SPEND_SCALE_USD = 5.0         # session spend that doubles the threshold
TOK_PER_CHAR = (0.15, 0.60)   # clamp for the measured ratio
GROWTH_FLOOR = 500            # tokens a call is assumed to add, at least
MAX_HOLD_CALLS = 50
MIN_NET_USD = 0.01            # do not fire for less than a cent
MAX_SESSIONS = 500
MAX_MEMO = 2000
_TOKEN_KEYS = ("input_tokens", "cache_read", "cache_create_5m", "cache_create_1h")


def _i(v: Any) -> Optional[int]:
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


def _dump(obj: Any) -> str:
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False)


def _digest(obj: Any) -> str:
    s = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=6).hexdigest()


def body_chars(body: Any) -> int:
    """The size measure used on BOTH sides of the calibration: the compact JSON length."""
    return len(_dump(body))


def pointer_for(tool: str, chars: int) -> str:
    """The one-line replacement. Deterministic from the block alone, so it is the same bytes on
    every turn (a token count would drift with the calibration and break the cached prefix)."""
    name = (tool or "tool")[:48]
    return f"{POINTER_PREFIX} output of {name} elided ({chars} chars). Re-run the tool if it is needed."


# ----------------------------------------------------------------------- session state


@dataclass
class _Sess:
    anchor_tokens: Optional[int] = None     # provider-reported prompt tokens of the previous call
    anchor_chars: Optional[int] = None      # body_chars of what was SENT on that call
    anchor_ts: float = 0.0
    cf_tokens: Optional[int] = None         # what the previous call's prompt would have been unshrunk
    growth: float = 0.0                     # moving average of tokens added per call
    spend: float = 0.0                      # priced spend this gateway has seen for the session
    memo: dict = field(default_factory=dict)        # "mi:bj:digest" -> (pointer text, original chars)
    fired: int = 0


class ResizeTracker:
    """Bounded in-process per-session memory. A restart or an eviction loses it: the next call
    sends the full history (one cache miss, and one call at the long-context sheet) and the
    layer starts over from `no_anchor`. Nothing here holds prompt text, only digests and counts."""

    def __init__(self, max_sessions: int = MAX_SESSIONS) -> None:
        self.max_sessions = max_sessions
        self._s: "OrderedDict[str, _Sess]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, session: str) -> Optional[_Sess]:
        with self._lock:
            st = self._s.get(session)
            if st is not None:
                self._s.move_to_end(session)
            return st

    def ensure(self, session: str) -> _Sess:
        with self._lock:
            st = self._s.get(session)
            if st is None:
                st = self._s[session] = _Sess()
            self._s.move_to_end(session)
            while len(self._s) > self.max_sessions:
                self._s.popitem(last=False)
            return st

    def __len__(self) -> int:
        return len(self._s)


_TRACKER = ResizeTracker()


# ----------------------------------------------------------------------------- catalog


def _entry_for(model: Any) -> Optional[dict]:
    try:
        import pricing
        return pricing.resolve_model(str(model or ""))
    except Exception:
        return None


def _rates(entry: dict, input_tokens: float) -> Optional[dict]:
    try:
        import pricing
        return pricing.rates_for(entry, input_tokens=input_tokens)
    except Exception:
        return None


def bill(rt: Mapping[str, float], inn: float, cr: float, w5: float, w1: float, out: float) -> float:
    """One call's dollars at one rate sheet, the same five terms `pricing.cost_of_model` uses."""
    return (inn / 1e6 * rt["in"] + cr / 1e6 * rt["cacheRead"] + w5 / 1e6 * rt["cacheWrite"]
            + w1 / 1e6 * rt["cacheWrite1h"] + out / 1e6 * rt["out"])


def theta_for(entry: dict, spend_usd: float) -> float:
    """The per-model value-density threshold, tightened (raised) as session spend rises."""
    lc = entry.get("longContext") or {}
    base_in = entry.get("in") or 0
    premium = (lc.get("in") / base_in) if (base_in and lc.get("in")) else 1.0
    theta0 = min(THETA_MAX, THETA_BASE + THETA_PER_PREMIUM * max(0.0, premium - 1.0))
    return min(THETA_MAX, theta0 * (1.0 + max(0.0, spend_usd) / SPEND_SCALE_USD))


# ------------------------------------------------------------------------------- scan


@dataclass
class Cand:
    mi: int
    bj: int
    key: str
    chars: int
    tool: str
    age: int
    density: float
    chars_before: int = 0       # chars of everything ahead of this block


@dataclass
class Scan:
    cands: list
    kept: dict


def _keep_tools(env: Optional[Mapping[str, str]]) -> frozenset:
    raw = (env if env is not None else os.environ).get(ENV_KEEP_TOOLS, "")
    return frozenset(p.strip() for p in str(raw).split(",") if p.strip())


def _blocks(m: Any) -> list:
    c = m.get("content") if isinstance(m, dict) else None
    return c if isinstance(c, list) else []


def _text_only(content: Any) -> bool:
    if isinstance(content, str):
        return True
    return isinstance(content, list) and all(
        isinstance(b, dict) and b.get("type") == "text" for b in content)


def _has_marker(content: Any) -> bool:
    if isinstance(content, str):
        return KEEP_MARKER in content
    if isinstance(content, list):
        return any(isinstance(b, dict) and KEEP_MARKER in str(b.get("text") or "") for b in content)
    return False


def scan(body: dict, keep_tools: frozenset = frozenset()) -> Scan:
    """Walk the messages once. Returns the droppable candidates and a count per keep reason."""
    msgs = body.get("messages") or []
    n = len(msgs)
    kept: dict = {}

    def keep(reason: str) -> None:
        kept[reason] = kept.get(reason, 0) + 1

    uses: dict = {}                      # tool_use id -> (message index, name)
    for mi, m in enumerate(msgs):
        for b in _blocks(m):
            if isinstance(b, dict) and b.get("type") == "tool_use" and isinstance(b.get("id"), str):
                uses[b["id"]] = (mi, str(b.get("name") or ""))
    cands: list = []
    pos = len(_dump({k: v for k, v in body.items() if k != "messages"}))
    for mi, m in enumerate(msgs):
        mchars = len(_dump(m))
        blocks = _blocks(m)
        if isinstance(m, dict) and m.get("role") == "user" and blocks:
            inner = 0
            for bj, b in enumerate(blocks):
                bchars = len(_dump(b))
                if isinstance(b, dict) and b.get("type") == "tool_result":
                    reason = None
                    tid = b.get("tool_use_id")
                    use = uses.get(tid) if isinstance(tid, str) else None
                    content = b.get("content")
                    if mi == 0:
                        reason = "first_message"
                    elif n - 1 - mi < RECENT_MESSAGES:
                        reason = "recent"
                    elif b.get("is_error"):
                        reason = "error"
                    elif use is None or use[0] >= mi:
                        reason = "unmatched"
                    elif "cache_control" in b:
                        reason = "caller_marked"
                    elif not _text_only(content):
                        reason = "non_text"
                    elif _has_marker(content):
                        reason = "caller_marked"
                    elif use[1] in keep_tools:
                        reason = "keep_tool"
                    elif isinstance(content, str) and content.startswith(POINTER_PREFIX):
                        reason = "already_elided"
                    elif bchars < MIN_BLOCK_CHARS:
                        reason = "small"
                    if reason:
                        keep(reason)
                    else:
                        age = n - 1 - mi
                        cands.append(Cand(mi, bj, f"{mi}:{bj}:{_digest(b)}", bchars, use[1], age,
                                          PRIOR_TOOL_RESULT * 0.5 ** (age / HALF_LIFE_MESSAGES),
                                          pos + inner))
                inner += bchars + 1
        pos += mchars + 1
    return Scan(cands, kept)


# ------------------------------------------------------------------------------ plan


@dataclass
class ResizePlan:
    apply: bool
    reason: str
    drops: tuple = ()                   # Cand rows to ADD to the memo on this call
    chars: int = 0                      # body_chars of the request the plan was made on
    est_total_tokens: int = 0           # this request's estimated prompt tokens (after the memo)
    est_dropped_tokens: int = 0         # tokens this call would elide beyond the memo
    over: int = 0
    est_net_usd: Optional[float] = None
    detail: dict = field(default_factory=dict)


def _ratio(sess: Optional[_Sess]) -> Optional[float]:
    if sess is None or not sess.anchor_tokens or not sess.anchor_chars:
        return None
    return min(max(sess.anchor_tokens / sess.anchor_chars, TOK_PER_CHAR[0]), TOK_PER_CHAR[1])


def plan_resize(body: Any, entry: Optional[dict], sess: Optional[_Sess], *, now: float,
                keep_tools: frozenset = frozenset()) -> ResizePlan:
    """Decide whether this request gets MORE drops than the memo already applied. Pure; never
    raises. `body` is the request AFTER the memo was applied."""
    try:
        lc = (entry or {}).get("longContext")
        if not lc or not isinstance(lc.get("over"), int):
            return ResizePlan(False, "no_tier")
        over = int(lc["over"])
        chars = body_chars(body)
        ratio = _ratio(sess)
        if ratio is None:
            return ResizePlan(False, "no_anchor", chars=chars, over=over)
        t_est = int(chars * ratio)
        if t_est <= over * (1.0 + TRIGGER_MARGIN):
            return ResizePlan(False, "under_threshold", chars=chars, est_total_tokens=t_est, over=over)
        sc = scan(body, keep_tools)
        theta = theta_for(entry, sess.spend)
        eligible = [c for c in sc.cands if c.density <= theta]
        need = t_est - int(over * TARGET_FRACTION)
        eligible.sort(key=lambda c: (c.density, -c.age, c.mi, c.bj))
        picks, got = [], 0
        for c in eligible:
            if got >= need:
                break
            picks.append(c)
            got += int(c.chars * ratio)
        detail = {"kept": sc.kept, "candidates": len(sc.cands), "eligible": len(eligible),
                  "theta": round(theta, 4), "need_tokens": need}
        if got < need:
            return ResizePlan(False, "insufficient", chars=chars, est_total_tokens=t_est, over=over,
                              detail=detail)
        long_rt, base_rt = _rates(entry, t_est), _rates(entry, 0.0)
        if long_rt is None or base_rt is None:
            return ResizePlan(False, "no_rates", chars=chars, est_total_tokens=t_est, over=over,
                              detail=detail)
        first = min(picks, key=lambda c: c.chars_before)
        warm = (now - sess.anchor_ts) < cp.TTL_SECONDS
        # Per call: the cached prompt is read at the long sheet today and at the base sheet after.
        per_call = (t_est * long_rt["cacheRead"] - (t_est - got) * base_rt["cacheRead"]) / 1e6
        suffix = max(0, (t_est - got) - int(first.chars_before * ratio))
        once = (suffix * max(0.0, base_rt["cacheWrite"] - long_rt["cacheRead"]) / 1e6) if warm else 0.0
        growth = max(sess.growth, float(GROWTH_FLOOR))
        holds = int(min(MAX_HOLD_CALLS, max(1, (over - (t_est - got)) // growth)))
        net = holds * per_call - once
        detail.update({"warm": warm, "holds_calls": holds, "per_call_usd": round(per_call, 6),
                       "rewrite_usd": round(once, 6)})
        if net < MIN_NET_USD:
            return ResizePlan(False, "net_negative", chars=chars, est_total_tokens=t_est, over=over,
                              est_net_usd=round(net, 6), detail=detail)
        return ResizePlan(True, "ok", tuple(picks), chars, t_est, got, over, round(net, 6), detail)
    except Exception as exc:                      # a fault never reaches the request
        return ResizePlan(False, "error:" + type(exc).__name__)


# ----------------------------------------------------------------------------- apply


def _replace(body: dict, targets: dict) -> dict:
    """A copy of `body` with the named `tool_result` blocks' content replaced. Only the path to
    each block is copied; every other object is shared with the input, so the caller's own body
    is never mutated and `system` / `tools` stay the same objects."""
    msgs = list(body["messages"])
    by_msg: dict = {}
    for (mi, bj), text in targets.items():
        by_msg.setdefault(mi, {})[bj] = text
    for mi, repl in by_msg.items():
        m = msgs[mi]
        blocks = list(m["content"])
        for bj, text in repl.items():
            blocks[bj] = {**blocks[bj], "content": text}
        msgs[mi] = {**m, "content": blocks}
    out = dict(body)
    out["messages"] = msgs
    return out


def apply_memo(body: dict, sess: _Sess) -> tuple:
    """Re-apply every earlier decision whose block is still there byte for byte. Returns
    (new_body_or_same, hits, stale, elided_chars). A block that moved or changed is left
    alone and counted as stale."""
    if not sess.memo:
        return body, 0, 0, 0
    msgs = body.get("messages") or []
    targets, stale, chars = {}, 0, 0
    for key, (text, orig_chars) in sess.memo.items():
        try:
            mi_s, bj_s, dig = key.split(":", 2)
            mi, bj = int(mi_s), int(bj_s)
            blk = msgs[mi]["content"][bj]
            if isinstance(blk, dict) and blk.get("type") == "tool_result" and _digest(blk) == dig:
                targets[(mi, bj)] = text
                chars += orig_chars
            else:
                stale += 1
        except Exception:
            stale += 1
    if not targets:
        return body, 0, stale, 0
    return _replace(body, targets), len(targets), stale, chars


def thinking_in_play(body: dict) -> bool:
    return lk.has_thinking(body) or cp.has_thinking_blocks(body)


# ------------------------------------------------------------------------ pre_forward


@dataclass
class ResizeCtx:
    mode: str
    applied: bool
    session: str
    plan: ResizePlan
    entry: Optional[dict]
    model: str
    chars_sent: int = 0
    elided_est_tokens: int = 0      # tokens elided in total on this call (memo + new), an estimate
    memo_hits: int = 0
    prev_cf_tokens: Optional[int] = None
    prev_anchor_ts: float = 0.0


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, model: Any = None,
                tracker: Optional[ResizeTracker] = None, now: Optional[float] = None,
                entry: Optional[dict] = None) -> tuple:
    """Returns `(body, ctx)`. `ctx` is None when the layer is off: nothing read, nothing recorded.
    The caller's own body object is returned unchanged in `shadow` and on every skip."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    tracker = _TRACKER if tracker is None else tracker       # `is None`: an empty tracker is falsy
    now = time.time() if now is None else now
    new_body, plan, ent = body, ResizePlan(False, "ineligible"), entry
    memo_hits = stale = elided_chars = 0
    sess = None
    with lk.timed() as t:
        try:
            if provider != "anthropic":
                plan = ResizePlan(False, "provider")
            elif not lk.is_anthropic_messages(body):
                plan = ResizePlan(False, "shape")
            elif not session:
                plan = ResizePlan(False, "no_session")
            else:
                ent = entry if entry is not None else _entry_for(model or body.get("model"))
                sess = tracker.ensure(session)
                cur = body
                if mode == "on":
                    # The memo is re-applied BEFORE any stand-down below. A thinking block produced
                    # after a drop was produced against the DROPPED history, so sending the original
                    # history later is exactly the "earlier message changed" the provider's prefix
                    # check refuses. A stand-down therefore only forbids NEW drops.
                    cur, memo_hits, stale, elided_chars = apply_memo(body, sess)
                if isinstance(body.get("context_management"), dict):
                    plan = ResizePlan(False, "trim_active")
                elif thinking_in_play(body):
                    plan = ResizePlan(False, "thinking")
                else:
                    plan = plan_resize(cur, ent, sess, now=now, keep_tools=_keep_tools(env))
                    if plan.apply and mode == "on":
                        if len(sess.memo) + len(plan.drops) > MAX_MEMO:
                            plan = dataclasses.replace(plan, apply=False, reason="memo_full")
                        else:
                            targets = {}
                            for c in plan.drops:
                                txt = pointer_for(c.tool, c.chars)
                                targets[(c.mi, c.bj)] = txt
                                sess.memo[c.key] = (txt, c.chars)
                                elided_chars += c.chars
                            cur = _replace(cur, targets)
                            sess.fired += 1
                new_body = cur
        except Exception as exc:
            plan, new_body = ResizePlan(False, "error:" + type(exc).__name__), body
            memo_hits = elided_chars = 0
    applied = new_body is not body
    action = "apply" if applied else ("shadow" if (plan.apply and mode == "shadow")
                                      else "skip:" + plan.reason)
    detail = dict(plan.detail)
    detail.update({"memo_hits": memo_hits, "memo_stale": stale, "over": plan.over,
                   "est_total_tokens": plan.est_total_tokens,
                   "est_dropped_tokens": plan.est_dropped_tokens,
                   "est_net_usd": plan.est_net_usd, "dropped_blocks": len(plan.drops)})
    lk.emit(sink, lk.LayerEvent(LAYER, mode, action, applied, session=session, reason=plan.reason,
                                overhead_ms=t.ms, detail=detail))
    ratio = _ratio(sess)
    ctx = ResizeCtx(
        mode, applied, session, plan, ent, str(model or ""),
        chars_sent=(body_chars(new_body) if applied else plan.chars),
        elided_est_tokens=int(elided_chars * ratio) if (applied and ratio) else 0,
        memo_hits=memo_hits,
        prev_cf_tokens=sess.cf_tokens if sess is not None else None,
        prev_anchor_ts=sess.anchor_ts if sess is not None else 0.0)
    return new_body, ctx


# -------------------------------------------------------------------------- post_usage


def post_usage(ctx: Optional[ResizeCtx], usage: Any, *, sink: Any = None,
               tracker: Optional[ResizeTracker] = None, now: Optional[float] = None) -> None:
    """Fold one provider-reported usage into the session (the next call's anchor) and, for a call
    this layer shrank, record the net estimate. Never raises."""
    if ctx is None or not ctx.session or not isinstance(usage, Mapping):
        return
    try:
        tracker = _TRACKER if tracker is None else tracker   # `is None`: an empty tracker is falsy
        now = time.time() if now is None else now
        toks = {k: _i(usage.get(k)) for k in _TOKEN_KEYS}
        out = _i(usage.get("output_tokens"))
        if any(v is None for v in toks.values()):
            return                                    # unknown stays unknown
        t_actual = sum(toks.values())
        sess = tracker.ensure(ctx.session)
        net = None
        if ctx.applied and ctx.entry and ctx.entry.get("longContext") and out is not None:
            net = _net_counterfactual(ctx, toks, out, t_actual, now)
        if sess.anchor_tokens is not None and t_actual >= sess.anchor_tokens:
            g = t_actual - sess.anchor_tokens
            sess.growth = g if sess.growth == 0 else 0.7 * sess.growth + 0.3 * g
        if ctx.chars_sent:
            sess.anchor_tokens, sess.anchor_chars = t_actual, ctx.chars_sent
        sess.anchor_ts = now
        sess.cf_tokens = t_actual + (ctx.elided_est_tokens if ctx.applied else 0)
        if ctx.entry and out is not None:
            rt = _rates(ctx.entry, t_actual)
            if rt is not None:
                sess.spend += bill(rt, toks["input_tokens"], toks["cache_read"],
                                   toks["cache_create_5m"], toks["cache_create_1h"], out)
        if not (ctx.applied or ctx.plan.apply):
            return                                    # a skipped call records state, not an event
        over = ((ctx.entry or {}).get("longContext") or {}).get("over")
        observed = {**toks, "output_tokens": out, "total_input_tokens": t_actual}
        detail = {"over": over, "crossed_back": (t_actual <= over) if isinstance(over, int) else None,
                  "est_total_tokens": ctx.plan.est_total_tokens, "applied": ctx.applied,
                  "elided_est_tokens": ctx.elided_est_tokens if ctx.applied else 0}
        if net is not None:
            detail.update(net)
        est = int(ctx.elided_est_tokens) if (net is not None and net["net_usd"] > 0
                                             and ctx.elided_est_tokens > 0) else None
        lk.emit(sink, lk.LayerEvent(
            LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
            est_tokens_avoided=est, est_basis=EST_BASIS if est is not None else None,
            observed=observed, detail=detail))
    except Exception:
        return


def _net_counterfactual(ctx: ResizeCtx, toks: Mapping[str, int], out: int, t_actual: int,
                        now: float) -> Optional[dict]:
    """Actual cost minus the estimated cost of the same call with the elided tokens put back."""
    entry = ctx.entry
    t_cf = t_actual + ctx.elided_est_tokens
    actual_rt, cf_rt = _rates(entry, t_actual), _rates(entry, t_cf)
    if actual_rt is None or cf_rt is None:
        return None
    actual = bill(actual_rt, toks["input_tokens"], toks["cache_read"], toks["cache_create_5m"],
                  toks["cache_create_1h"], out)
    warm = ctx.prev_cf_tokens is not None and (now - ctx.prev_anchor_ts) < cp.TTL_SECONDS
    fresh = toks["input_tokens"]
    cached = min(ctx.prev_cf_tokens or 0, max(0, t_cf - fresh)) if warm else 0
    write = max(0, t_cf - fresh - cached)
    w5, w1 = (write, 0) if toks["cache_create_5m"] >= toks["cache_create_1h"] else (0, write)
    cf = bill(cf_rt, fresh, cached, w5, w1, out)
    return {"net_usd": round(cf - actual, 6), "actual_usd": round(actual, 6),
            "counterfactual_usd": round(cf, 6), "counterfactual_tokens": t_cf}
