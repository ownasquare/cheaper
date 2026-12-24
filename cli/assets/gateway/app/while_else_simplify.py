"""while_else_simplify: a constant-condition while-else is reduced to its sound form.

A thin layer: the mechanism is `cb.make_transform(cr.while_rule)`, run by the shared engine `code_layer.CodeLayer`.
`while <false>` becomes its else; `while <true>` loses its else only when no `break` targets the loop.
Kill switch: CHEAPER_LAYER_WHILE_ELSE_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-while-else-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "while_else_simplify"
MIN_BLOCK_CHARS = 245
_layer = cl.CodeLayer(LAYER, cb.make_transform(cr.while_rule), needles=("while ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
