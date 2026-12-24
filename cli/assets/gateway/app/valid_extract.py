"""valid_extract: Repeated validation guard extraction (spec class-hoist 2, intern/repeat set, section B).

A thin layer on `repeat_hoist.RepeatLayer` with `repeat_detect.guards`, reading the python blocks of the whole request in
order. Threshold: 3. A later copy whose raise arguments hold a comment is counted and sent in full, because the rewrite
would delete that text. Kill switch: CHEAPER_LAYER_VALID_EXTRACT off | shadow | on (default off), the
x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-valid-extract.md.
"""
from __future__ import annotations

import io
import tokenize

import repeat_detect as rd
import repeat_hoist as rh

LAYER = "valid_extract"
MIN_BLOCK_CHARS = 0


def _has_comment(args: bytes) -> bool:
    """True when the `(...)` argument text holds a comment (a `#` inside a string is not one)."""
    if b"#" not in args:
        return False
    try:
        src = io.StringIO("f" + args.decode("utf-8", "replace"))
        return any(t.type == tokenize.COMMENT for t in tokenize.generate_tokens(src.readline))
    except (tokenize.TokenError, SyntaxError):
        return True                                    # unsure: keep the copy in full


def _guards(tree, data, starts):
    cands = rd.guards(tree, data, starts)
    for c in cands:
        if _has_comment(data[c.start:c.end]):
            c.render = None                            # still counted, never rewritten
    return cands


_layer = rh.RepeatLayer(LAYER, _guards, threshold=rh.THRESHOLD, needles=("raise",), version="2")

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
