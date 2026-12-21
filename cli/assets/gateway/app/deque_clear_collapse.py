"""deque_clear_collapse: repeated deque-clear collapsing (batch 4, containers family).

A thin layer: the whole mechanism is `container_fold.transform_for("deque_clear_collapse")`, run by the shared engine
`code_layer.CodeLayer`. Three or more `.clear()` on a deque built by a literal fold into `d = deque()`; on a proven deque, everything before the last `.clear()` of a run of clear/append/appendleft/extend/rotate is dropped.
Sequences shorter than three statements, and any carrying a comment such as `# keep`, are never touched.
Kill switch: CHEAPER_LAYER_DEQUE_CLEAR_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-deque-clear-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import container_fold as cf

LAYER = "deque_clear_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, cf.transform_for(LAYER), needles=('.clear(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
