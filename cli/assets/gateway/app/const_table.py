"""const_table: Repeated constant-value references.

A thin layer: the mechanism is `repeat_pydetect.build("const_table")`, a RepeatLayer that reads the python blocks of the whole request in order
(engine doc: 2026-12-21-repeat-pydetect-engine.md). Kill switch: CHEAPER_LAYER_CONST_TABLE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-const-table.md.
"""
from __future__ import annotations

import repeat_pydetect as _eng

LAYER = "const_table"
MIN_BLOCK_CHARS = 0
_layer = _eng.build(LAYER)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
