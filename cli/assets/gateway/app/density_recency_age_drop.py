"""density_recency_age_drop: Low density-recency product times high age.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_DENSITY_RECENCY_AGE_DROP=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-density-recency-age-drop.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "density_recency_age_drop"
PARAMS = k.params(100, max_score=(0.05, 0.0, 1.0), min_age=(4, 0, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.mark_when(blocks, cfg, lambda b, m, c: m.info * m.recency < c.get("max_score"), "drop",
                       lambda b, m: "score=%.3f age=%d" % (m.info * m.recency, b.age))


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
