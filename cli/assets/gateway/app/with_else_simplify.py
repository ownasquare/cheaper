"""with_else_simplify: an `if <constant>:` whose taken branch is one `with nullcontext():` becomes that body.

A thin layer: the mechanism is `cb.make_transform(cr.with_else_rule)`, run by the shared engine `code_layer.CodeLayer`.
Python has no with-else: this is the sound composition of if_else_simplify and with_simplify in one edit.
Kill switch: CHEAPER_LAYER_WITH_ELSE_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-with-else-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "with_else_simplify"
MIN_BLOCK_CHARS = 210
_layer = cl.CodeLayer(LAYER, cb.make_transform(cr.with_else_rule), needles=("nullcontext",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
