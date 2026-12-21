"""range_unroll: Constant range bound unrolling, up to 5.

A thin layer: the mechanism is `cf.make_unroll_transform(5, ("range",))`, run by the shared engine `code_layer.CodeLayer`.
`for i in range(<int literals>)` of at most 5 iterations is replaced by its body repeated once per value, only when shorter. Under 30 tokens (105 chars) skipped.
Kill switch: CHEAPER_LAYER_RANGE_UNROLL off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-range-unroll.md.
"""
from __future__ import annotations

import code_layer as cl
import const_flow as cf

LAYER = "range_unroll"
MIN_BLOCK_CHARS = 105
_layer = cl.CodeLayer(LAYER, cf.make_unroll_transform(5, ("range",)), needles=('range(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
