"""join_collapse: local repeated string-join collapsing (spec join set, section 1).

A thin layer: the fold is `chain_fold.join_transform`, run by the shared engine `code_layer.CodeLayer`. Chains shorter than three links are never touched (spec 1.3).
This module adds three fail-closed guards in front of the shared fold, each leaving the whole block as it was:
  too_large  a join whose value would be longer than the whole block. The length is worked out with integer
             arithmetic BEFORE anything is built: the value grows by the separator length at every level, so a
             1.8 kB block could otherwise allocate 650 MB (measured). Such a fold could never be shorter.
  fstring    a chain of three or more links inside an f-string: `f"{expr=}"` prints the source text, so folding
             it changes what the program prints.
  comment    the fold would drop a comment (`# keep this order` between the list items).
Kill switch: CHEAPER_LAYER_JOIN_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-join-collapse.md.
"""
from __future__ import annotations

import ast
import io
import tokenize
from collections import Counter
from typing import Optional

import chain_fold as cf
import code_layer as cl

LAYER = "join_collapse"
MIN_BLOCK_CHARS = 0


def _shape(n: ast.AST) -> Optional[tuple]:
    """`(length, depth)` of the value `chain_fold` would build for this join, without building it; None for
    anything it would not evaluate. A str-literal separator over a list or tuple of str literals, or over another
    such join (whose characters are then joined)."""
    if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "join"
            and not n.keywords and len(n.args) == 1 and isinstance(n.func.value, ast.Constant)
            and type(n.func.value.value) is str):
        return None
    arg = n.args[0]
    if isinstance(arg, (ast.List, ast.Tuple)):
        if not all(isinstance(e, ast.Constant) and type(e.value) is str for e in arg.elts):
            return None
        chars, items, depth = sum(len(e.value) for e in arg.elts), len(arg.elts), 1
    else:
        inner = _shape(arg)
        if inner is None:
            return None
        chars, items, depth = inner[0], inner[0], inner[1] + 1
    return chars + len(n.func.value.value) * max(items - 1, 0), depth


def _comments(src: str) -> Counter:
    return Counter(t.string for t in tokenize.generate_tokens(io.StringIO(src).readline)
                   if t.type == tokenize.COMMENT)


def join_transform(src: str) -> tuple:
    """`(new_src, edits, skipped)`: the shared fold behind the three guards above."""
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.JoinedStr):
            if any((s := _shape(n)) is not None and s[1] >= cf.MIN_CHAIN for n in ast.walk(node)):
                return src, 0, {"fstring": 1}
        else:
            s = _shape(node)
            if s is not None and s[0] > len(src):
                return src, 0, {"too_large": 1}
    new, edits, skipped = cf.join_transform(src)
    if edits and _comments(src) - _comments(new):
        return src, 0, {**skipped, "comment": 1}
    return new, edits, skipped


_layer = cl.CodeLayer(LAYER, join_transform, needles=(".join",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
