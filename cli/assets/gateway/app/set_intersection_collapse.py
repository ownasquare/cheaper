"""set_intersection_collapse: repeated set-intersection merging (batch 4, containers family).

A thin layer: the whole mechanism is `container_fold.transform_for("set_intersection_collapse")`, run by the shared engine
`code_layer.CodeLayer`. Three or more `s.intersection_update(..)`, `s &= {..}`, `s = s & {..}` or `s = s.intersection(..)` fold into the final literal, or into one operation with the intersection of the operands.
Sequences shorter than three statements, and any carrying a comment such as `# keep`, are never touched.
Kill switch: CHEAPER_LAYER_SET_INTERSECTION_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-set-intersection-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import container_fold as cf

LAYER = "set_intersection_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, cf.transform_for(LAYER), needles=('.intersection', '&=', ' & '), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
