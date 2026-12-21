"""lowtoolref_drop: Low tool-reference rate, 100+ tokens. A block somebody else referred to is left to the summary layers, so a drop needs zero references of any kind.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_LOWTOOLREF_DROP=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-lowtoolref-drop.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "lowtoolref_drop"
PARAMS = k.params(100, max_rate=(0.05, 0.0, 1000.0), min_age=(3, 0, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.mark_when(blocks, cfg, lambda b, m, c: m.toolrate < c.get("max_rate") and b.ref_count == 0, "drop",
                       lambda b, m: "toolrate=%.2f age=%d" % (m.toolrate, b.age))


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
