"""const_uuid_simp: UUID literal normalising.

A thin layer: the mechanism is `cfold.make_transform(cfold.f_uuid)`, run by the shared engine `code_layer.CodeLayer`.
`UUID("urn:uuid:..")`, `UUID("{..}")` and `UUID(hex="..")` become `UUID("..")`. Under 15 tokens (53 chars) skipped.
Kill switch: CHEAPER_LAYER_CONST_UUID_SIMP off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-const-uuid-simp.md.
"""
from __future__ import annotations

import code_layer as cl
import ctor_fold as cfold

LAYER = "const_uuid_simp"
MIN_BLOCK_CHARS = 53
_layer = cl.CodeLayer(LAYER, cfold.make_transform(cfold.f_uuid), needles=('UUID(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
