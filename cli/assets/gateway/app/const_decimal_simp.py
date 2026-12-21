"""const_decimal_simp: Decimal literal whitespace.

A thin layer: the mechanism is `cfold.make_transform(cfold.f_decimal)`, run by the shared engine `code_layer.CodeLayer`.
`Decimal(" +1.50 ")` becomes `Decimal("1.50")`: only surrounding whitespace and a leading plus are dropped. `Decimal("1.50")` is NOT `Decimal("1.5")` (a different exponent), so no digit is ever touched. Under 15 tokens (53 chars) skipped.
Kill switch: CHEAPER_LAYER_CONST_DECIMAL_SIMP off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-const-decimal-simp.md.
"""
from __future__ import annotations

import code_layer as cl
import ctor_fold as cfold

LAYER = "const_decimal_simp"
MIN_BLOCK_CHARS = 53
_layer = cl.CodeLayer(LAYER, cfold.make_transform(cfold.f_decimal), needles=('Decimal(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
