"""try_simplify: a try-except whose body cannot raise keeps only the body.

A thin layer: the mechanism is `cb.make_transform(cr.try_rule)`, run by the shared engine `code_layer.CodeLayer`.
A body that is only pass, constant expressions and constant-to-name assignments; any else/finally leaves it alone.
Kill switch: CHEAPER_LAYER_TRY_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-try-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "try_simplify"
MIN_BLOCK_CHARS = 210
_layer = cl.CodeLayer(LAYER, cb.make_transform(cr.try_rule), needles=("try",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
