"""dependency_reorder: Dependency strength is the summed identifier and rare-word overlap of the later blocks that reference a block: the blocks others build on come first.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_DEPENDENCY_REORDER=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-dependency-reorder.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "dependency_reorder"
PARAMS = k.params(40, min_moved=(2, 1, 400))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.reorder_by(blocks, cfg, lambda b, m: float(m.dep), "dep")


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
