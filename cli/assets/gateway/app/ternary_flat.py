"""ternary_flat: a conditional expression with a constant condition becomes its taken branch.

A thin layer: the mechanism is `cb.make_expr_transform(cr.ternary_pairs)`, run by the shared engine `code_layer.CodeLayer`.
Parenthesised only when the proved edit needs it.
Kill switch: CHEAPER_LAYER_TERNARY_FLAT off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-ternary-flat.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "ternary_flat"
MIN_BLOCK_CHARS = 140
_layer = cl.CodeLayer(LAYER, cb.make_expr_transform(cr.ternary_pairs), needles=(" if ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
