"""cost_drop: Cumulative token cost (tokens x turns the block has been resent) divided by its recent value (references in the last 3 turns).

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_COST_DROP=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-cost-drop.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "cost_drop"
PARAMS = k.params(40, min_cost=(1500.0, 1.0, 1000000000.0), min_age=(2, 0, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.mark_when(blocks, cfg, lambda b, m, c: m.cost / (1 + m.recent) >= c.get("min_cost"), "drop",
                       lambda b, m: "cost=%d recent=%d" % (m.cost, m.recent))


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
