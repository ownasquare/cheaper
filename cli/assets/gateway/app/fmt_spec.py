"""fmt_spec: Repeated format-spec measurement (measure-only).

A thin layer: the mechanism is `repeat_pydetect.build("fmt_spec")`, a RepeatLayer that reads the python blocks of the whole request in order
(engine doc: 2026-12-21-repeat-pydetect-engine.md). Kill switch: CHEAPER_LAYER_FMT_SPEC off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-fmt-spec.md.
"""
from __future__ import annotations

import repeat_pydetect as _eng

LAYER = "fmt_spec"
MIN_BLOCK_CHARS = 0
_layer = _eng.build(LAYER)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
