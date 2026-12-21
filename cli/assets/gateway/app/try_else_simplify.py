"""try_else_simplify: Constant try/except/else simplification.

A thin layer: the mechanism is `cb.make_transform(cf.try_else_rule)`, run by the shared engine `code_layer.CodeLayer`.
A try whose body is only constant no-raise statements never reaches a handler, so the else always runs: the statement becomes the body followed by the else block. Under 70 tokens (245 chars) skipped.
Kill switch: CHEAPER_LAYER_TRY_ELSE_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-try-else-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_flow as cf

LAYER = "try_else_simplify"
MIN_BLOCK_CHARS = 245
_layer = cl.CodeLayer(LAYER, cb.make_transform(cf.try_else_rule), needles=('try',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
