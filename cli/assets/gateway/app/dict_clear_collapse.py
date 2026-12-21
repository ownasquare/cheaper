"""dict_clear_collapse: local repeated dict-clear collapsing (spec clear set, section 1).

A thin layer: the whole mechanism is `seq_fold.make_transform("clear", "dict", dead=True)`, run by the shared engine
`code_layer.CodeLayer`. Sequences shorter than three statements, and any carrying a comment such as `# keep`, are
never touched. Kill switch: CHEAPER_LAYER_DICT_CLEAR_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-dict-clear-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import seq_fold as sf

LAYER = "dict_clear_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, sf.make_transform("clear", "dict", dead=True), needles=(".clear(",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
