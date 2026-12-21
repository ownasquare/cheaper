"""getattribute_extract: Repeated `__getattribute__` method extraction (batch 4, family dunders).

A thin layer: the mechanism is `repeat_detect.build("getattribute_extract")`, a `repeat_hoist.RepeatLayer` that reads the python blocks
of the whole request in order. Only a method named `__getattribute__`; every other dunder is left to magic_extract or dunder_extract. Threshold: 3. Kill switch: CHEAPER_LAYER_GETATTRIBUTE_EXTRACT off | shadow | on (default off),
the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-getattribute-extract.md.
"""
from __future__ import annotations

import repeat_detect as rd

LAYER = "getattribute_extract"
MIN_BLOCK_CHARS = 0
_layer = rd.build(LAYER)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
