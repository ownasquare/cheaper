"""tuple_expand: a tuple unpacking of up to 4 constants into plain names becomes `a=1;b=2`, only when shorter.

A thin layer: the mechanism is `es.make_transform(es.tuple_rule)`, run by the shared engine `code_layer.CodeLayer`; the proof
and the guards are described in expr_stmt.py.
Kill switch: CHEAPER_LAYER_TUPLE_EXPAND off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-tuple-expand.md.
"""
from __future__ import annotations

import code_layer as cl
import expr_stmt as es

LAYER = "tuple_expand"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, es.make_transform(es.tuple_rule), needles=("=",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
