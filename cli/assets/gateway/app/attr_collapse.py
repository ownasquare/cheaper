"""attr_collapse: Repeated attribute-access collapsing.

A thin layer over `local_bind.transform("attr")` (engine doc: 2026-12-21-local-bind-engine.md). Threshold: three repeats in one
straight-line run of one function; first copy wrapped in a walrus, later copies the short name; guarded otherwise measure-only.
Kill switch: CHEAPER_LAYER_ATTR_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE.
Doc: docs/infra-savings/2026-12-21-attr-collapse.md.
"""
from __future__ import annotations

import code_layer as cl
import local_bind as lb

LAYER = "attr_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, lb.transform("attr"), needles=("def ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
