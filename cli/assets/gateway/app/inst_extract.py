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


def _key(fn, cls_name: str, recv: str) -> tuple:
    """Equal for two functions exactly when `rd.dump(fn, cls_name, recv)` is equal, without building the string
    (`ast.dump` was most of this layer's time) or touching the tree: the node types and field values in order,
    with the class's own name and the receiver masked."""
    out: list = []
    add = out.append

    def read(n: ast.AST) -> None:
        kind = type(n)
        add(kind)
        masked = "id" if kind is ast.Name else "arg" if kind is ast.arg else ""
        for name in kind._fields:
            v = getattr(n, name, None)
            if type(v) is str:
                if name == masked:
                    v = "__CLS__" if name == "id" and v == cls_name else "__RECV__" if recv and v == recv else v
                add(v)
            elif isinstance(v, ast.AST):
                read(v)
            elif type(v) is list:
                add(len(v))
                for x in v:
                    if isinstance(x, ast.AST):
                        read(x)
                    else:
                        add(x)
            elif v is None:
                add(v)
            else:
                add((type(v), repr(v)))        # 1, 1.0 and True differ, as do 0.0 and -0.0

    read(fn)
    return tuple(out)


def _detect(tree, data, starts) -> list:
    out = []
    for cls in rd.walk(tree):
        if not isinstance(cls, ast.ClassDef):
            continue
        for fn in cls.body:
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and rd.method_kind(fn) == "instance":
                c = rd._fn_cand(fn, ("m", _key(fn, "", rd._recv(fn))), "%s.%s" % (cls.name, fn.name),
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
