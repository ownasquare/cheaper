"""for_else_const_simplify: Constant sequence for-else simplification.

A thin layer: the mechanism is `cb.make_transform(cf.for_else_const_rule)`, run by the shared engine `code_layer.CodeLayer`.
A for-else over a NON-EMPTY constant sequence (tuple/list of constants, a non-empty string, a literal non-empty range) whose body has no break always finishes, so its else always runs: the else block moves to after the loop. An empty literal is handled as for_else_simplify does. Under 70 tokens (245 chars) skipped.
Kill switch: CHEAPER_LAYER_FOR_ELSE_CONST_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-for-else-const-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_flow as cf

LAYER = "for_else_const_simplify"
MIN_BLOCK_CHARS = 245
_layer = cl.CodeLayer(LAYER, cb.make_transform(cf.for_else_const_rule), needles=('for ',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
