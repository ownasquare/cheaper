"""unusedfield_drop: Tool-result fields never referenced afterwards. Reads the JSON keys and value sizes of a tool result (no value text is recorded) and only top-level fields of an object.

ADVISORY: records what it would mark (counts, sizes, estimated tokens) and never edits the request.
Every threshold is a PLACEHOLDER (the owner gave none). Kill switch CHEAPER_LAYER_UNUSEDFIELD_DROP=off|shadow|on, default off.
Docs: docs/infra-savings/2026-12-21-unusedfield-drop.md. Engine, keep-set, events: context_advice.py. Metrics and rule
helpers shared by the Batch 4 context family: b4_context.py.
"""

from __future__ import annotations

import b4_context as k
import context_advice as ca

LAYER = "unusedfield_drop"
PARAMS = k.params(20, field_min_tokens=(20, 1, 100000))


def score(blocks: list, cfg: ca.Config) -> ca.Advice:
    return k.field_rule(blocks, cfg)


_L = ca.AdviceLayer(LAYER, score, PARAMS, pairs=False)
advise = _L.advise
pre_forward = _L.pre_forward
post_usage = _L.post_usage
