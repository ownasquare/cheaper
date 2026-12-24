"""center_collapse: local repeated string-center collapsing (spec center set, section 1).

A thin layer: the whole mechanism is `chain_fold.make_transform("center")`, run by the shared engine `code_layer.CodeLayer`. Chains shorter than three links are never touched (spec 1.3).
Kill switch: CHEAPER_LAYER_CENTER_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-center-collapse.md.
"""
from __future__ import annotations

import chain_fold as cf
import code_layer as cl

LAYER = "center_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, cf.make_transform("center"), needles=(".center",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
