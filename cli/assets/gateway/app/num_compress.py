"""num_compress: an int or float literal becomes the shortest text of the identical value and type.

A thin layer: the mechanism is `ee.make_transform(ra.num_compress_finder)`, run by the shared engine `code_layer.CodeLayer`; the proof
and the guards are described in expr_edit.py and expr_rules_a.py.
Kill switch: CHEAPER_LAYER_NUM_COMPRESS off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-num-compress.md.
"""
from __future__ import annotations

import code_layer as cl
import expr_edit as ee
import expr_rules_a as ra

LAYER = "num_compress"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, ee.make_transform(ra.num_compress_finder), needles=("0", "1", "2", "3", "4", "5", "6", "7", "8", "9"), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
