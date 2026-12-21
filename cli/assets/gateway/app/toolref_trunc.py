"""toolref_trunc: Low tool-reference density, 50+ tokens.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_TOOLREF_TRUNC=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-toolref-trunc.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "toolref_trunc"
PARAMS = k.params(50, max_density=(0.5, 0.0, 1000.0), min_age=(2, 0, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.mark_when(blocks, cfg, lambda b, m, c: m.tooldens < c.get("max_density"), "truncate",
                       lambda b, m: "tooldens=%.2f tokens=%d" % (m.tooldens, b.tokens))


_L = ca.AdviceLayer(LAYER, score, PARAMS, pairs=False)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
