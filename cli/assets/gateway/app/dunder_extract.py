"""dunder_extract: Repeated any dunder no named layer owns extraction (batch 4, family dunders).

A thin layer: the mechanism is `repeat_detect.build("dunder_extract")`, a `repeat_hoist.RepeatLayer` that reads the python blocks
of the whole request in order. Any dunder method that none of the 23 named dunder layers owns (`__aenter__`, `__contains__`, `__mul__`, ...). Threshold: 3. Kill switch: CHEAPER_LAYER_DUNDER_EXTRACT off | shadow | on (default off),
the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-dunder-extract.md.
"""
from __future__ import annotations

import repeat_detect as rd

LAYER = "dunder_extract"
MIN_BLOCK_CHARS = 0
_layer = rd.build(LAYER)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
