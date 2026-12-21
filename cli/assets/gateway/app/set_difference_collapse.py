"""set_difference_collapse: repeated set-difference merging (batch 4, containers family).

A thin layer: the whole mechanism is `container_fold.transform_for("set_difference_collapse")`, run by the shared engine
`code_layer.CodeLayer`. Three or more `s.difference_update(..)`, `s -= {..}`, `s = s - {..}` or `s = s.difference(..)` fold into the final literal, or into one operation removing the union of the operands.
Sequences shorter than three statements, and any carrying a comment such as `# keep`, are never touched.
Kill switch: CHEAPER_LAYER_SET_DIFFERENCE_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-set-difference-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import container_fold as cf

LAYER = "set_difference_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, cf.transform_for(LAYER), needles=('.difference', '-=', ' - '), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
