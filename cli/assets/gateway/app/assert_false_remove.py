"""assert_false_remove: Constant assert audit, measure only.

A thin layer: the mechanism is `cf.assert_transform (measure only)`, run by the shared engine `code_layer.CodeLayer`.
MEASURE ONLY. `assert False` raises AssertionError, so it is NOT dead code and no rewrite keeps the program's meaning; the layer rewrites nothing and counts constant-false asserts (`measured_assert_false`) and constant-true asserts (`measured_assert_true`) in the event detail. Under 50 tokens (175 chars) skipped.
Kill switch: CHEAPER_LAYER_ASSERT_FALSE_REMOVE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-assert-false-remove.md.
"""
from __future__ import annotations

import code_layer as cl
import const_flow as cf

LAYER = "assert_false_remove"
MIN_BLOCK_CHARS = 175
_layer = cl.CodeLayer(LAYER, cf.assert_transform, needles=('assert',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
