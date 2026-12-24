"""class_hoist: Repeated class attribute hoisting (spec class-hoist 1, intern/repeat set, section B).

A thin layer: the mechanism is `repeat_detect.build("class_hoist")`, a `repeat_hoist.RepeatLayer` that reads the python blocks
of the whole request in order. Threshold: 4. Kill switch: CHEAPER_LAYER_CLASS_HOIST off | shadow | on (default off),
the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-class-hoist.md.
"""
from __future__ import annotations

import repeat_detect as rd

LAYER = "class_hoist"
MIN_BLOCK_CHARS = 0
_layer = rd.build(LAYER)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
