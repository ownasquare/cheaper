"""await_simplify: MEASURE ONLY: counts `await <constant>`.

A thin layer: the mechanism is `cr.await_transform`, run by the shared engine `code_layer.CodeLayer`.
`await <constant>` raises TypeError, so no rewrite preserves the program; nothing is rewritten.
Kill switch: CHEAPER_LAYER_AWAIT_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-await-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import const_branch as cb
import const_rules as cr

LAYER = "await_simplify"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, cr.await_transform, needles=("await",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
