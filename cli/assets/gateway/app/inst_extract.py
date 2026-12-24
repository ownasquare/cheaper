"""inst_extract: Repeated instance-method extraction (spec lstrip 2, intern/repeat set, section B).

A thin layer: the mechanism is `repeat_detect.build("inst_extract")`, a `repeat_hoist.RepeatLayer` that reads the python blocks
of the whole request in order. Threshold: 3 (the first three copies stay in full). The detector here keeps the shared
pattern key but masks in place instead of deep-copying each method, and only the first MAX_REQUEST_CHARS characters of
python are read, in request order, so the added latency stays under the spec's 200 ms. Kill switch: CHEAPER_LAYER_INST_EXTRACT off | shadow | on (default off),
the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-inst-extract.md.
"""
from __future__ import annotations

import ast

import code_layer as cl
import repeat_detect as rd
import repeat_hoist as rh

LAYER = "inst_extract"
MIN_BLOCK_CHARS = 0
MAX_REQUEST_CHARS = 200_000   # python read per request; blocks past it are sent in full (spec section 8, 200 ms)


def _key(fn, cls_name: str, recv: str) -> str:
    """`rd.dump(fn, cls_name, recv)` without the deep copy: mask the names in place, dump, put them back."""
    undo = []
    try:
        for n in ast.walk(fn):
            attr = "id" if isinstance(n, ast.Name) else "arg" if isinstance(n, ast.arg) else ""
            if not attr:
                continue
            old = getattr(n, attr)
            new = "__CLS__" if attr == "id" and old == cls_name else "__RECV__" if recv and old == recv else None
            if new:
                undo.append((n, attr, old))
                setattr(n, attr, new)
        return ast.dump(fn)
    finally:
        for n, attr, old in undo:
            setattr(n, attr, old)


def _detect(tree, data, starts) -> list:
    out = []
    for cls in ast.walk(tree):
        if not isinstance(cls, ast.ClassDef):
            continue
        for fn in cls.body:
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and rd.method_kind(fn) == "instance":
                c = rd._fn_cand(fn, ("m", _key(fn, cls.name, rd._recv(fn))), "%s.%s" % (cls.name, fn.name),
                                data, starts)
                if c is not None:
                    out.append(c)
    return out


class _BudgetedLayer(rh.RepeatLayer):
    """A RepeatLayer that reads blocks in order until MAX_REQUEST_CHARS. The cut depends only on earlier blocks, so a
    later turn never changes the bytes of an earlier one."""

    def _plan(self, codes: list) -> tuple:
        used, cut = 0, len(codes)
        for i, c in enumerate(codes):
            if len(c) <= cl.MAX_SOURCE_CHARS:      # an oversize block is skipped unread by the engine
                used += len(c)
                if used > MAX_REQUEST_CHARS:
                    cut = i
                    break
        if cut == len(codes):
            return super()._plan(codes)
        new, edits, removed, skipped = super()._plan(codes[:cut])
        return new + (None,) * (len(codes) - cut), edits, removed, {**skipped, "budget": len(codes) - cut}


_layer = _BudgetedLayer(LAYER, _detect, threshold=3, needles=("def ",))

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
