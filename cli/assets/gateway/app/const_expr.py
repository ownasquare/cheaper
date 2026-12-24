"""const_expr: Repeated constant-expression references.

The engine is `repeat_pydetect.UniqueRepeatLayer` (python blocks of the whole request, in order) and the candidate detector
is `repeat_pydetect.const_expr`. This module adds one rule of its own: a copy is left in full when the name its reference
would quote ("same value as NAME above") was bound above it to anything but that same expression. Nothing is evaluated.
Kill switch: CHEAPER_LAYER_CONST_EXPR off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-const-expr.md.
"""
from __future__ import annotations

import ast

import repeat_hoist as rh
import repeat_pydetect as _eng
import text_edit as te

LAYER = "const_expr"
MIN_BLOCK_CHARS = 0
MAX_REQUEST_CHARS = 80_000     # python-block characters read per request (latency bound, measured in the doc)
_BOUND = "bound"      # key tag of a binding row: it only marks a name as ambiguous and is never counted or rewritten


def _bound_name(n) -> str:
    if isinstance(n, ast.Name):
        return n.id if isinstance(n.ctx, (ast.Store, ast.Del)) else ""
    if isinstance(n, ast.arg):
        return n.arg
    if isinstance(n, ast.alias):
        return n.asname or n.name.split(".")[0]
    if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        return n.name or ""
    return (n.rest or "") if isinstance(n, ast.MatchMapping) else ""


def _detect(tree, data, starts):
    cands = _eng.const_expr(tree, data, starts)
    spans = {(c.start, c.end) for c in cands}
    named = set()     # targets of `NAME = <candidate>`: the candidate itself already carries that label and pattern
    first: dict = {}  # name -> earliest span that binds it; one row per name is enough to order it against a copy
    for n in ast.walk(tree):   # breadth-first, so an assignment is always seen before its target
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            targets = n.targets if isinstance(n, ast.Assign) else [n.target]
            if len(targets) == 1 and n.value is not None and te.span(starts, n.value) in spans:
                named.add(id(targets[0]))
            continue
        name = _bound_name(n)
        if name and id(n) not in named:
            sp = te.span(starts, n)
            if name not in first or sp < first[name]:
                first[name] = sp
    return cands + [rh.Cand((_BOUND, k), lo, hi, k) for k, (lo, hi) in first.items()]


class _ConstExprLayer(_eng.UniqueRepeatLayer):
    def _plan(self, codes):
        """Read only the leading blocks that fit MAX_REQUEST_CHARS. The cut depends only on earlier text, so a block is
        rewritten the same way on every later turn, and the work (and the latency added) stays bounded."""
        total = k = 0
        while k < len(codes) and total + len(codes[k]) <= MAX_REQUEST_CHARS:
            total += len(codes[k])
            k += 1
        if k == len(codes):
            return super()._plan(codes)
        new, edits, removed, skipped = super()._plan(codes[:k])
        return new + (None,) * (len(codes) - k), edits, removed, {**skipped, "request_budget": len(codes) - k}

    def _detect(self, tree, data, starts):
        return [c for c in super()._detect(tree, data, starts) if c.key[0] != _BOUND]


# no `needles` prefilter: a text holding only `NAME = 5` has no operator but still makes NAME ambiguous
_layer = _ConstExprLayer(LAYER, _detect, threshold=3)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
