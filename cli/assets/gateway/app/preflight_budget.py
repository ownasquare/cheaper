"""preflight_budget: estimate the whole request before it is sent; over the soft threshold, record how many of
the lowest-priority blocks it would drop to get under it.

The estimate is chars / 3.5 over every text, tool_use and tool_result block plus the tool schema (an image or
a document block is not counted). The soft threshold is `longContext.over` for the model in
model_prices.json (it carries no context window; that is the input size above which the long-context rate
applies) or CHEAPER_PREFLIGHT_BUDGET_SOFT_TOKENS; an unknown model records `skip:unknown_model`. Priority is
lowest for the block with the fewest references, then the oldest, then the densest. The keep-set (required,
directive, error, open item, current turn, cache_control, open tool exchanges) is never marked, so the plan
may fall short of the threshold; `still_over` says so.
ADVISORY: records what it would drop; never edits the request.
CALIBRATION: `post_usage` pairs the estimate with the provider's prompt tokens (input, cache read and both
cache writes) and emits integer sums by model family and ratio bucket, never text. A request with an image
or a document is left out, because the estimate skips those.
Docs: docs/infra-savings/2026-12-21-preflight-budget.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

from typing import Any, Callable, Mapping, Optional

import context_advice as ca
import layer_kit as lk

LAYER = "preflight_budget"
FAMILIES = ("opus", "sonnet", "haiku", "fable")     # a closed set, so no client string becomes a counter key
BUCKETS = ((50, "lt50"), (80, "50_80"), (95, "80_95"), (105, "95_105"), (125, "105_125"))  # estimate/actual, %
_CACHE_KEYS = ("cache_read", "cache_create_5m", "cache_create_1h")
PARAMS = {
    "soft_tokens": (0, 0, 10_000_000),       # 0 = read it from model_prices.json by model
    "min_tokens": (20, 1, 100000),
}


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    limit = int(cfg.get("soft_tokens")) or ca.soft_limit(cfg.model, cfg.prices)
    if not limit:
        return ca.Advice(skip="unknown_model", detail={"estimated_tokens": cfg.request_tokens})
    est = cfg.request_tokens
    held = sum(b.tokens for b in blocks if b.protected)
    base = {"estimated_tokens": est, "soft_limit": limit, "protected_tokens": held}
    if est <= limit:
        return ca.Advice(skip="under_threshold", detail=base)
    need, freed, out = est - limit, 0, []
    for b in sorted(ca.candidates(blocks, cfg), key=lambda b: (b.ref_count, -b.age, -b.density, b.index)):
        if freed >= need:
            break
        out.append((b.index, "drop", "refs=%d age=%d density=%.1f" % (b.ref_count, b.age, b.density)))
        freed += b.tokens
    return ca.Advice(out, freed, "", dict(base, over_by=need, still_over=freed < need,
                                         shortfall=max(0, need - freed)))


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise


def _has_media(value: Any) -> bool:
    """True for an image or document block, also one nested in a tool result."""
    if isinstance(value, list):
        return any(_has_media(v) for v in value)
    if not isinstance(value, Mapping):
        return False
    return value.get("type") in ("image", "document") or _has_media(value.get("content"))


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, model: Optional[str] = None,
                history_provider: Optional[Callable] = None,
                prices: Optional[Mapping[str, int]] = None) -> tuple:
    """`AdviceLayer.pre_forward`, plus the two facts calibration needs on the ctx: family and media."""
    out, ctx = _L.pre_forward(body, provider=provider, headers=headers, session=session, sink=sink, env=env,
                              model=model, history_provider=history_provider, prices=prices)
    if ctx is not None and ctx.advice.detail.get("estimated_tokens"):
        name = str(model or body.get("model", "")).lower()
        ctx.family = next((f for f in FAMILIES if f in name), "other")
        ctx.media = _has_media(body.get("messages")) or _has_media(body.get("system"))
    return out, ctx


def _count(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


def post_usage(ctx: Any, usage: Any, *, sink: Any = None) -> None:
    """One `observe` event with integer sums. Unknown stays unknown: a skipped or media request, a failed
    call, usage the provider did not report or a count that is not an integer records nothing. An absent
    cache count is 0. Never raises."""
    try:
        if getattr(ctx, "media", True) or not isinstance(usage, Mapping):
            return
        if usage.get("status") not in (None, 200) or usage.get("usage_source") not in (None, "body"):
            return
        fresh = usage.get("input_tokens")
        cached = [0 if usage.get(k) is None else usage.get(k) for k in _CACHE_KEYS]
        if not _count(fresh) or not all(_count(v) for v in cached):
            return
        actual, est, fam = fresh + sum(cached), ctx.advice.detail["estimated_tokens"], ctx.family
        if not actual:
            return
        pct = est * 100 // actual
        bucket = next((name for below, name in BUCKETS if pct < below), "ge125")
        lk.emit(sink, lk.LayerEvent(
            LAYER, ctx.mode, "observe", False, reason="calibration",
            detail={"sums": {fam + ".n": 1, fam + ".est": est, fam + ".actual": actual,
                             "%s.ratio_%s" % (fam, bucket): 1}}))
    except Exception:
        return
