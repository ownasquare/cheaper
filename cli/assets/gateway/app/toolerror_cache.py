"""toolerror_cache: Repeat tool errors of one exception type. Errors are in the keep-set, so this layer only measures how many repeats and tokens a reference to the first error would cover.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_TOOLERROR_CACHE=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-toolerror-cache.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "toolerror_cache"
PARAMS = k.params(30)


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.error_repeats(blocks, cfg)


_L = ca.AdviceLayer(LAYER, score, PARAMS)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
