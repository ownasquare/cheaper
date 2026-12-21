"""match_const_simplify: a match over a constant subject keeps the first matching case, `|` of literals included.

A thin layer: the mechanism is `cb.make_transform(cr.match_const_rule)`, run by the shared engine `code_layer.CodeLayer`.
Same implementation as match_simplify, plus `case 1 | 2:` patterns.
Kill switch: CHEAPER_LAYER_MATCH_CONST_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-match-const-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "match_const_simplify"
MIN_BLOCK_CHARS = 280
_layer = cl.CodeLayer(LAYER, cb.make_transform(cr.match_const_rule), needles=("match ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
