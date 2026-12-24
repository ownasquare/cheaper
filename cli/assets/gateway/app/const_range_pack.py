"""const_range_pack: Range default packing.

A thin layer: the mechanism is `cfold.make_transform(cfold.f_range)`, run by the shared engine `code_layer.CodeLayer`.
`range(a, b, 1)` becomes `range(a, b)` and `range(0, n)` becomes `range(n)`; the defaults are 0 and 1. Under 15 tokens (53 chars) skipped.
Kill switch: CHEAPER_LAYER_CONST_RANGE_PACK off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-const-range-pack.md.
"""
from __future__ import annotations

import code_layer as cl
import ctor_fold as cfold

LAYER = "const_range_pack"
MIN_BLOCK_CHARS = 53
_layer = cl.CodeLayer(LAYER, cfold.make_transform(cfold.f_range), needles=('range(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
