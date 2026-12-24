"""entity_coref: Entity coreference after a full mention.

A thin layer: the mechanism is `repeat_prose.build("entity_coref")`, a TextLayer (engine `repeat_text.py`, doc 2026-12-21-repeat-text-engine.md)
that reads the PROSE of the system and USER text of the whole request in order, never fenced code, inline code or a tool_result.
Kill switch: CHEAPER_LAYER_ENTITY_COREF off | shadow | on (default off), the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE.
Doc: docs/infra-savings/2026-12-21-entity-coref.md.
"""
from __future__ import annotations

import repeat_prose as _rp

LAYER = "entity_coref"
MIN_BLOCK_CHARS = 0
_layer = _rp.build(LAYER)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
