"""finally_simplify: a finally block that runs nothing is dropped.

A thin layer: the mechanism is `cb.make_transform(cr.finally_rule)`, run by the shared engine `code_layer.CodeLayer`.
A finally of `pass` or constant expressions changes nothing, whatever the try body does.
Kill switch: CHEAPER_LAYER_FINALLY_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-finally-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "finally_simplify"
MIN_BLOCK_CHARS = 175
_layer = cl.CodeLayer(LAYER, cb.make_transform(cr.finally_rule), needles=("finally",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
