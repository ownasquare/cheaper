"""tool_density_age_drop: Low tool-reference density times high age.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_TOOL_DENSITY_AGE_DROP=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-tool-density-age-drop.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "tool_density_age_drop"
PARAMS = k.params(100, max_density=(0.5, 0.0, 1000.0), min_age=(4, 0, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.mark_when(blocks, cfg, lambda b, m, c: m.tooldens < c.get("max_density"), "drop",
                       lambda b, m: "tooldens=%.2f age=%d" % (m.tooldens, b.age))


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
