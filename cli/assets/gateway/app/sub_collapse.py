"""sub_collapse: Repeated constant-subscript collapsing.

A thin layer over `local_bind.transform("sub")` (engine doc: 2026-12-21-local-bind-engine.md). Threshold: three repeats in one
straight-line run of one function; first copy wrapped in a walrus, later copies the short name; guarded otherwise measure-only.
The guards, including those for in-place changes, `.get`, `inplace=`, `assert` and annotations, are the engine's.
Kill switch: CHEAPER_LAYER_SUB_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE.
Doc: docs/infra-savings/2026-12-21-sub-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import local_bind as lb

LAYER = "sub_collapse"
MIN_BLOCK_CHARS = 0
_transform = lb.transform("sub")
_layer = cl.CodeLayer(LAYER, _transform, needles=("def ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
