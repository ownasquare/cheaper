"""static_extract: Repeated module-level function extraction (spec join 2, intern/repeat set, section B).

A thin layer: the mechanism is `repeat_detect.build("static_extract")`, a `repeat_hoist.RepeatLayer` that reads the python blocks
of the whole request in order. Threshold: 3. Kill switch: CHEAPER_LAYER_STATIC_EXTRACT off | shadow | on (default off),
the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-static-extract.md.

Join-collapse spec section 2 names this module for a STATIC METHOD repeated across classes. That behaviour is
`staticmethod_extract` (one definition, one layer); this module reads module-level functions only.
Known limit: the pointer names the function only, so after a same-named function with another body it is ambiguous.
"""
from __future__ import annotations

import repeat_detect as rd

LAYER = "static_extract"
MIN_BLOCK_CHARS = 0
_layer = rd.build(LAYER)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
