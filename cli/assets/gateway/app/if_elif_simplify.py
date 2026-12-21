"""if_elif_simplify: Constant if/elif chain simplification.

A thin layer: the mechanism is `cb.make_transform(cf.if_elif_rule)`, run by the shared engine `code_layer.CodeLayer`.
In an if/elif/else chain a constant `elif` is decided: a false one is removed (what followed it takes its place), a true one becomes `else:` and the rest of the chain is dropped. A constant head is decided like if_else_simplify. Under 80 tokens (280 chars) skipped.
Kill switch: CHEAPER_LAYER_IF_ELIF_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-if-elif-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_flow as cf

LAYER = "if_elif_simplify"
MIN_BLOCK_CHARS = 280
_layer = cl.CodeLayer(LAYER, cb.make_transform(cf.if_elif_rule), needles=('if ',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
