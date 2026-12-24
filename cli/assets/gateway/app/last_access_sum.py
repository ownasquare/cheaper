"""last_access_sum: A block not referenced for 4+ turns is a summary candidate.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_LAST_ACCESS_SUM=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-last-access-sum.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "last_access_sum"
PARAMS = k.params(40, min_age=(4, 1, 1000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.mark_when(blocks, cfg, lambda b, m, c: True, "summarize",
                       lambda b, m: "age=%d tokens=%d" % (b.age, b.tokens))


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
