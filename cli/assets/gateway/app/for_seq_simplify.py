"""for_seq_simplify: Constant sequence loop unrolling, up to 5.

A thin layer: the mechanism is `cf.make_unroll_transform(5, ("tuple", "list"))`, run by the shared engine `code_layer.CodeLayer`.
`for x in (<=5 constants)` (a tuple or list literal of constants) is replaced by its body repeated once per item with `x` replaced by the item's own text, only when shorter. The spec gives no floor; 50 tokens (175 chars) chosen.
Kill switch: CHEAPER_LAYER_FOR_SEQ_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-for-seq-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_flow as cf

LAYER = "for_seq_simplify"
MIN_BLOCK_CHARS = 175
_layer = cl.CodeLayer(LAYER, cf.make_unroll_transform(5, ("tuple", "list")), needles=('for ',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
