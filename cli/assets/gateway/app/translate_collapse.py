"""translate_collapse: A chain of three or more `.translate(table)` calls on a str literal, each table a dict literal or `str.maketrans(<literals>)`, is folded to one literal.

A thin layer: the mechanism is `str_fold` (batch-4 strings engine), run by the shared engine `code_layer.CodeLayer`.
Fewer than three links or calls are never touched (spec 1.3). Kill switch: CHEAPER_LAYER_TRANSLATE_COLLAPSE off | shadow | on
(default off), the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE.
Doc: docs/infra-savings/2026-12-21-translate-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import str_fold as sf

LAYER = "translate_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, sf.make_chain_transform("translate", sf.translate_steps(False)), needles=('.translate',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
