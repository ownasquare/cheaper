"""ternary_to_if: a statement-position ternary becomes if/elif/else only when that text is shorter.

A thin layer: the mechanism is `cb.make_transform(cr.make_ternary_to_if_rule())`, run by the shared engine `code_layer.CodeLayer`.
It practically never is shorter, so it counts `not_shorter` candidates and rewrites nothing.
Kill switch: CHEAPER_LAYER_TERNARY_TO_IF off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-ternary-to-if.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "ternary_to_if"
MIN_BLOCK_CHARS = 140
_layer = cl.CodeLayer(LAYER, cb.make_transform(cr.make_ternary_to_if_rule()), needles=(" if ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
