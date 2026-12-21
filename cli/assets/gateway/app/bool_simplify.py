"""bool_simplify: a pure-constant boolean sub-expression becomes its value, and a leading constant operand of and/or is resolved.

A thin layer: the mechanism is `ee.make_transform(ra.bool_simplify_finder)`, run by the shared engine `code_layer.CodeLayer`; the proof
and the guards are described in expr_edit.py and expr_rules_a.py.
Kill switch: CHEAPER_LAYER_BOOL_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-bool-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import expr_edit as ee
import expr_rules_a as ra

LAYER = "bool_simplify"
MIN_BLOCK_CHARS = 280                       # spec: 80 tokens, at 3.5 characters each
_layer = cl.CodeLayer(LAYER, ee.make_transform(ra.bool_simplify_finder), needles=(" and ", " or ", " not ", "<", ">", "==", "!=", " in ", " is ", " if "), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
