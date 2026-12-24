"""density_sum: a block whose density-to-recent-reference-rate ratio is over a threshold is marked for an
earlier summary.

ratio = density / max(reference rate, rate_floor), where the rate is references per turn since the block was
written (from the reference detector). A dense block nobody refers to scores high; a dense block that is
referenced every turn does not.
ADVISORY: records what it would mark; never edits the request.
Docs: docs/infra-savings/2026-12-21-density-sum.md. Engine, keep-set, events: context_advice.py.
"""

from __future__ import annotations

import context_advice as ca

LAYER = "density_sum"
PARAMS = {                                   # every default is a PLACEHOLDER
    "min_ratio": (12.0, 1.0, 100000.0),
    "rate_floor": (0.25, 0.01, 10.0),        # references per turn below which the rate counts as this floor
    "min_age": (1, 0, 1000),
    "summary_keep": (0.25, 0.0, 1.0),
}


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    out, saved = [], 0
    for b in ca.candidates(blocks, cfg):
        rate = b.ref_count / max(1, cfg.current_turn - b.turn)
        ratio = b.density / max(rate, cfg.get("rate_floor"))
        if ratio >= cfg.get("min_ratio") and b.age >= cfg.get("min_age"):
            out.append((b.index, "summarize", "density=%.1f rate=%.2f ratio=%.1f" % (b.density, rate, ratio)))
            saved += ca.est_saved(b, "summarize", cfg.get("summary_keep"))
    return ca.Advice(out, saved)


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
