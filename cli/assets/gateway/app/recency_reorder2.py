"""recency_reorder2: A near-duplicate of recency_reorder (last-access recency first). It differs only in the tie-break: blocks last referenced in the same turn are ordered by how many later blocks referred to them, instead of by request order.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_RECENCY_REORDER2=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-recency-reorder2.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "recency_reorder2"
PARAMS = k.params(40, min_moved=(2, 1, 400))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.reorder_by(blocks, cfg, lambda b, m: b.last_ref_turn + min(m.refs, 9) / 10.0, "last")


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
