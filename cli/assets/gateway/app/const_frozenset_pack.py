"""const_frozenset_pack: Constant frozenset packing.

A thin layer: the mechanism is `cfold.make_transform(cfold.f_frozenset)`, run by the shared engine `code_layer.CodeLayer`.
`frozenset([])`, `frozenset(())`, `frozenset({})` and `frozenset("")` become `frozenset()`; a literal of pure constants loses its repeated elements. Under 15 tokens (53 chars) skipped.
Kill switch: CHEAPER_LAYER_CONST_FROZENSET_PACK off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-const-frozenset-pack.md.
"""
from __future__ import annotations

import code_layer as cl
import ctor_fold as cfold

LAYER = "const_frozenset_pack"
MIN_BLOCK_CHARS = 53
_layer = cl.CodeLayer(LAYER, cfold.make_transform(cfold.f_frozenset), needles=('frozenset(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
