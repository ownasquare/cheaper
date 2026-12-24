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
Docs: docs/infra-savings/2026-12-21-preflight-budget.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "preflight_budget"
PARAMS = {
    "soft_tokens": (0, 0, 10_000_000),       # 0 = read it from model_prices.json by model
    "min_tokens": (20, 1, 100000),
}


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    limit = int(cfg.get("soft_tokens")) or ca.soft_limit(cfg.model, cfg.prices)
    if not limit:
        return ca.Advice(skip="unknown_model")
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
pre_forward = _L.pre_forward
post_usage = _L.post_usage
