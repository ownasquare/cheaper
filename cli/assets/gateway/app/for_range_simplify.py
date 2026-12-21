"""for_range_simplify: Constant range loop unrolling, up to 6.

A thin layer: the mechanism is `cf.make_unroll_transform(6, ("range",))`, run by the shared engine `code_layer.CodeLayer`.
`for i in range(<int literals>)` of at most 6 iterations is replaced by its body repeated once per value, only when the result is shorter. The spec gives no floor; 50 tokens (175 chars) chosen.
Kill switch: CHEAPER_LAYER_FOR_RANGE_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-for-range-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_flow as cf

LAYER = "for_range_simplify"
MIN_BLOCK_CHARS = 175
_layer = cl.CodeLayer(LAYER, cf.make_unroll_transform(6, ("range",)), needles=('range(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
