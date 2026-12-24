"""fstring_simplify: an f-string whose every interpolation is a pure constant becomes a plain string literal.

A thin layer: the mechanism is `ee.make_transform(rb.fstring_finder)`, run by the shared engine `code_layer.CodeLayer`; the proof
and the guards are described in expr_edit.py and expr_rules_b.py.
Kill switch: CHEAPER_LAYER_FSTRING_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-fstring-simplify.md.
"""
from __future__ import annotations

import code_layer as cl
import expr_edit as ee
import expr_rules_b as rb

LAYER = "fstring_simplify"
MIN_BLOCK_CHARS = 140                       # spec: 40 tokens, at 3.5 characters each
_layer = cl.CodeLayer(LAYER, ee.make_transform(rb.fstring_finder), needles=("f'", 'f"', "F'", 'F"', "fr'", 'fr"', "fR'", 'fR"', "Fr'", 'Fr"', "FR'", 'FR"'), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
