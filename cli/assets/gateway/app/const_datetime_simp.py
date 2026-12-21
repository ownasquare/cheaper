"""const_datetime_simp: datetime trailing-zero dropping.

A thin layer: the mechanism is `cfold.make_transform(cfold.f_datetime)`, run by the shared engine `code_layer.CodeLayer`.
`datetime(2020, 1, 2, 0, 0, 0)` becomes `datetime(2020, 1, 2)`: trailing positional arguments equal to their defaults (hour, minute, second, microsecond 0; tzinfo None) are dropped. Under 15 tokens (53 chars) skipped.
Kill switch: CHEAPER_LAYER_CONST_DATETIME_SIMP off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-const-datetime-simp.md.
"""
from __future__ import annotations

import code_layer as cl
import ctor_fold as cfold

LAYER = "const_datetime_simp"
MIN_BLOCK_CHARS = 53
_layer = cl.CodeLayer(LAYER, cfold.make_transform(cfold.f_datetime), needles=('datetime(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
