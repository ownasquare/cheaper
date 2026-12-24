"""while_true_simplify: Single-pass while True unrolling.

A thin layer: the mechanism is `cb.make_transform(cf.while_true_rule)`, run by the shared engine `code_layer.CodeLayer`.
`while True:` whose body ends in ONE unconditional `break`, with no other break and no continue for this loop, runs its body exactly once: the loop becomes its body (and `while True: break` disappears). Every other `while True` is only counted (`measure_only`). Under 50 tokens (175 chars) skipped.
Kill switch: CHEAPER_LAYER_WHILE_TRUE_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-while-true-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_flow as cf

LAYER = "while_true_simplify"
MIN_BLOCK_CHARS = 175
_layer = cl.CodeLayer(LAYER, cb.make_transform(cf.while_true_rule), needles=('while ',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
