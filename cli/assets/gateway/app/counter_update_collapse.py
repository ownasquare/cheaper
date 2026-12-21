"""counter_update_collapse: repeated counter-update merging (batch 4, containers family).

A thin layer: the whole mechanism is `container_fold.transform_for("counter_update_collapse")`, run by the shared engine
`code_layer.CodeLayer`. Three or more `c.update(<literal>)` on a Counter fold into the final `Counter({...})` literal, or on a proven Counter into one `c.update({...})` with the summed counts, only when shorter.
Sequences shorter than three statements, and any carrying a comment such as `# keep`, are never touched.
Kill switch: CHEAPER_LAYER_COUNTER_UPDATE_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-counter-update-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import container_fold as cf

LAYER = "counter_update_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, cf.transform_for(LAYER), needles=('.update(',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
