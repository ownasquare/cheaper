"""tuple_unpack_elide: Equal-constant tuple unpacking elision.

A thin layer: the mechanism is `cfold.make_transform(cfold.f_unpack)`, run by the shared engine `code_layer.CodeLayer`.
`a, b, c = 1, 1, 1` becomes `a = b = c = 1` when the targets are plain names and every value is the same immutable literal. Under 20 tokens (70 chars) skipped.
Kill switch: CHEAPER_LAYER_TUPLE_UNPACK_ELIDE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-tuple-unpack-elide.md.
"""
from __future__ import annotations

import code_layer as cl
import ctor_fold as cfold

LAYER = "tuple_unpack_elide"
MIN_BLOCK_CHARS = 70
_layer = cl.CodeLayer(LAYER, cfold.make_transform(cfold.f_unpack), needles=('=',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
