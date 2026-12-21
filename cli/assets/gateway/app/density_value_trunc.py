"""density_value_trunc: Low information density (repeated words) times low recent value (no reference in the last 3 turns).

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_DENSITY_VALUE_TRUNC=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-density-value-trunc.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "density_value_trunc"
PARAMS = k.params(60, max_info=(0.5, 0.0, 1.0), max_value=(0.2, 0.0, 1.0), min_age=(2, 0, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.mark_when(blocks, cfg, lambda b, m, c: m.info < c.get("max_info") and m.recent / k.RECENT_WINDOW < c.get("max_value"),
                       "truncate", lambda b, m: "info=%.2f recent=%d" % (m.info, m.recent))


_L = ca.AdviceLayer(LAYER, score, PARAMS, pairs=False)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
