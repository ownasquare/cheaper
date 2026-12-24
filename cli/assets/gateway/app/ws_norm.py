"""ws_norm: collapse blank-line runs and strip trailing blanks outside strings.

A thin layer: the mechanism is `text_norm.ws_transform`, run by the shared engine `code_layer.CodeLayer`. Python-tagged fences
ONLY (the safe default: a `#` or a blank line means different things in other languages). See text_norm.py for the proof.
Kill switch: CHEAPER_LAYER_WS_NORM off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-ws-norm.md.
"""
from __future__ import annotations

import code_layer as cl
import text_norm as tn

LAYER = "ws_norm"
MIN_BLOCK_CHARS = 175
_layer = cl.CodeLayer(LAYER, tn.ws_transform, needles=('\n\n', ' \n', '\t\n', ' \r', '\t\r'), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
