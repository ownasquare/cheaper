"""gen_expand: a generator over a small constant source (5 or fewer), sole argument of sum/min/max/any/all/sorted/list/tuple/set/frozenset or str.join, becomes a list literal, only when shorter.

A thin layer: the mechanism is `ee.make_transform(ex.gen_expand_finder)`, run by the shared engine `code_layer.CodeLayer`; the proof
and the guards are described in expr_edit.py and expr_expand.py. Two bounds on cost are added here (p95, see the doc): the
list is written with the call's own parentheses kept, so the engine proves all edits at once, and a block with more than
MAX_GENERATORS generator expressions is left alone.
Kill switch: CHEAPER_LAYER_GEN_EXPAND off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-gen-expand.md.
"""
from __future__ import annotations

import ast

import code_layer as cl
import expr_edit as ee
import expr_expand as ex

LAYER = "gen_expand"
MIN_BLOCK_CHARS = 0
MAX_GENERATORS = 8       # the shared builtin check walks the whole tree once per generator


def _finder(ctx):
    """The shared finder, keeping the call's parentheses when they are also the generator's own: without them the
    first proof fails and the engine re-parses the block once per generator."""
    for c in ex.gen_expand_finder(ctx):
        call = ctx.pm[id(c.target)][0]
        if ctx.span(call)[1] == ctx.span(c.target)[1]:
            c.text = "(" + c.text + ")"
        yield c


_expand = ee.make_transform(_finder)


def _transform(src: str) -> tuple:
    if sum(isinstance(n, ast.GeneratorExp) for n in ast.walk(ast.parse(src))) > MAX_GENERATORS:
        return src, 0, {"too_many_generators": 1}
    return _expand(src)


_layer = cl.CodeLayer(LAYER, _transform, needles=("for ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
