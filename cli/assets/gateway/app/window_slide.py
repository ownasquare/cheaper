"""window_slide: near capacity, the oldest blocks under a relevance cutoff are marked for dropping or summarizing.

Capacity is the model's soft input threshold (context_advice.soft_limit: `longContext.over` in
model_prices.json, or CHEAPER_WINDOW_SLIDE_SOFT_TOKENS); an unknown model records `skip:unknown_model`.
Relevance of a block is the share of the current human turn's words that it contains. Blocks are taken
oldest first until the request would fall back to `target_frac` of the limit. For a critical task class
(code_fix, code_gen) the cutoff is halved.
ADVISORY: records what it would mark; never edits the request.
Docs: docs/infra-savings/2026-12-21-window-slide.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca
import task_class as tc

LAYER = "window_slide"
PARAMS = {                                   # every default is a PLACEHOLDER (the owner gave none)
    "capacity_frac": (0.8, 0.05, 1.0),       # act only at or above this share of the soft limit
    "target_frac": (0.7, 0.05, 1.0),         # slide until the request is estimated back under this share
    "cutoff": (0.05, 0.0, 1.0),              # relevance below this is a candidate
    "soft_tokens": (0, 0, 10_000_000),       # 0 = read it from model_prices.json by model
    "summary_keep": (0.25, 0.0, 1.0),
}


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    limit = int(cfg.get("soft_tokens")) or ca.soft_limit(cfg.model, cfg.prices)
    if not limit:
        return ca.Advice(skip="unknown_model")
    fill = cfg.request_tokens / limit
    if fill < cfg.get("capacity_frac"):
        return ca.Advice(skip="under_capacity", detail={"fill": round(fill, 3), "soft_limit": limit})
    qw = ca.query_words(blocks)
    if not qw:
        return ca.Advice(skip="no_query", detail={"fill": round(fill, 3)})
    need = cfg.request_tokens - cfg.get("target_frac") * limit
    cut = cfg.get("cutoff") * (0.5 if cfg.task in tc.CRITICAL else 1.0)
    out, freed = [], 0
    for b in ca.candidates(blocks, cfg):             # oldest first: blocks are in request order
        if freed >= need:
            break
        rel = len(b.words & qw) / len(qw)
        if rel < cut:
            act = "drop" if rel == 0 else "summarize"
            out.append((b.index, act, "relevance=%.2f age=%d" % (rel, b.age)))
            freed += ca.est_saved(b, act, cfg.get("summary_keep"))
    return ca.Advice(out, freed, "", {"fill": round(fill, 3), "soft_limit": limit, "need": int(need),
                                      "still_over": freed < need})


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
