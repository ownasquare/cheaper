"""gen_expand: a generator over a small constant source (5 or fewer), sole argument of sum/min/max/any/all/sorted/list/tuple/set/frozenset or str.join, becomes a list literal, only when shorter.

A thin layer: the mechanism is `ee.make_transform(ex.gen_expand_finder)`, run by the shared engine `code_layer.CodeLayer`; the proof
and the guards are described in expr_edit.py and expr_expand.py.
Kill switch: CHEAPER_LAYER_GEN_EXPAND off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-gen-expand.md.
"""
from __future__ import annotations

import code_layer as cl
import expr_edit as ee
import expr_expand as ex

LAYER = "gen_expand"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, ee.make_transform(ex.gen_expand_finder), needles=("for ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
