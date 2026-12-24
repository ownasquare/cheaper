"""incr_collapse: three or more consecutive `n += <int>` after `n = <int literal>` become one `n += <sum>`.

A thin layer: the mechanism is `es.make_transform(es.incr_rule)`, run by the shared engine `code_layer.CodeLayer`; the proof
and the guards are described in expr_stmt.py.
Kill switch: CHEAPER_LAYER_INCR_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-incr-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import expr_stmt as es

LAYER = "incr_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, es.make_transform(es.incr_rule), needles=("+=", "-="), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
