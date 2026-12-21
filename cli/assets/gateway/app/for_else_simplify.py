"""for_else_simplify: a for-else over a literal empty iterable becomes its else block.

A thin layer: the mechanism is `cb.make_transform(cr.for_rule)`, run by the shared engine `code_layer.CodeLayer`.
Only a literal empty iterable `()`, `[]`, `''`, `{}`; the body is dead and the else always runs.
Kill switch: CHEAPER_LAYER_FOR_ELSE_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-for-else-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "for_else_simplify"
MIN_BLOCK_CHARS = 245
_layer = cl.CodeLayer(LAYER, cb.make_transform(cr.for_rule), needles=("for ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
