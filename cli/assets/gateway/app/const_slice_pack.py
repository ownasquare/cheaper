"""const_slice_pack: Slice default packing.

A thin layer: the mechanism is `cfold.make_transform(cfold.f_slice)`, run by the shared engine `code_layer.CodeLayer`.
`slice(None, 5, None)` becomes `slice(5)`; a trailing `None` step and a leading `None` start are the defaults. Under 15 tokens (53 chars) skipped.
Kill switch: CHEAPER_LAYER_CONST_SLICE_PACK off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-const-slice-pack.md.
"""
from __future__ import annotations

import code_layer as cl
import ctor_fold as cfold

LAYER = "const_slice_pack"
MIN_BLOCK_CHARS = 53
_layer = cl.CodeLayer(LAYER, cfold.make_transform(cfold.f_slice), needles=('slice(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
