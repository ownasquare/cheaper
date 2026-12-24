"""while_const_simplify: Constant false while removal.

A thin layer: the mechanism is `cb.make_transform(cf.while_const_rule)`, run by the shared engine `code_layer.CodeLayer`.
`while <false constant>:` never runs its body: the statement is removed, or becomes its else block when it has one. Under 50 tokens (175 chars) skipped.
Kill switch: CHEAPER_LAYER_WHILE_CONST_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-while-const-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_flow as cf

LAYER = "while_const_simplify"
MIN_BLOCK_CHARS = 175
_layer = cl.CodeLayer(LAYER, cb.make_transform(cf.while_const_rule), needles=('while ',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
