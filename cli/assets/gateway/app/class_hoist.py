"""class_hoist: Repeated class attribute hoisting (spec class-hoist 1, intern/repeat set, section B).

The mechanism is `repeat_hoist.RepeatLayer` with the `class_attrs` detector of `repeat_detect`, which reads the python
blocks of the whole request in order. This module adds three guards to that detector, because a later copy is replaced by
"same value as <label> above" and that sentence has to be true and readable:

  class_local  the value reads a name its own class body binds, names its own class, `__class__`, a private `__x` or a
               zero-argument `super()`: the same text means another value in another class, so it is left in full.
  comment      the value holds a comment, which the rewrite would delete (`ast.dump` does not see comments).
  label        a nested class is labelled by its full path (`Book.Meta.ordering`), so two `Meta`s stay apart.

Threshold: 4. Kill switch: CHEAPER_LAYER_CLASS_HOIST off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-class-hoist.md.
"""
from __future__ import annotations

import ast
import io
import tokenize

import repeat_detect as rd
import repeat_hoist as rh
import text_edit as te

LAYER = "class_hoist"
MIN_BLOCK_CHARS = 0
_SCOPES = (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
_base_detect, _THRESHOLD, _MEASURE_ONLY, _NEEDLES = rd.SPECS[LAYER]


def _bound(st) -> set:
    """Every name `st` can bind in the class body that holds it (a nested def or class gives only its own name)."""
    if isinstance(st, _SCOPES):
        return {st.name}
    if isinstance(st, (ast.Import, ast.ImportFrom)):
        return {a.asname or a.name.split(".")[0] for a in st.names}
    return {n.id for n in ast.walk(st) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}


def _class_local(value, cls_name: str, others: set) -> bool:
    for n in ast.walk(value):
        if isinstance(n, ast.Name) and (n.id in others or n.id in (cls_name, "__class__") or rd._mangled(n.id)):
            return True
        if isinstance(n, ast.Attribute) and rd._mangled(n.attr):
            return True
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "super" and not n.args:
            return True
    return False


def _has_comment(segment: bytes) -> bool:
    if b"#" not in segment:
        return False                                  # the common case: nothing to tokenize
    try:
        toks = tokenize.tokenize(io.BytesIO(b"(" + segment + b")").readline)
        return any(t.type == tokenize.COMMENT for t in toks)
    except (tokenize.TokenError, SyntaxError, ValueError):
        return True                                   # unreadable: keep it whole


def _facts(tree, starts) -> dict:
    """`(start, end)` of an assigned value -> `(label, class_local)` for every class-body assignment."""
    out: dict = {}

    def go(node, path: str) -> None:
        for child in ast.iter_child_nodes(node):
            inner = path + child.name + "." if isinstance(child, _SCOPES) else path
            if isinstance(child, ast.ClassDef):
                bound = [_bound(st) for st in child.body]
                times: dict = {}
                for names in bound:
                    for name in names:
                        times[name] = times.get(name, 0) + 1
                for st, own in zip(child.body, bound):
                    if not isinstance(st, (ast.Assign, ast.AnnAssign)) or st.value is None:
                        continue
                    t = st.targets[0] if isinstance(st, ast.Assign) else st.target
                    if isinstance(t, ast.Name):
                        read = {n.id for n in ast.walk(st.value) if isinstance(n, ast.Name)}
                        others = {n for n in read if times.get(n, 0) > (1 if n in own else 0)}
                        out[te.span(starts, st.value)] = (inner + t.id, _class_local(st.value, child.name, others))
            go(child, inner)
    go(tree, "")
    return out


def detect(tree, data, starts):
    """The `class_attrs` candidates with a full-path label, and `skip` set on any copy the comment cannot honestly name."""
    cands = _base_detect(tree, data, starts)
    if not cands:
        return cands
    facts = _facts(tree, starts)
    for c in cands:
        c.label, local = facts.get((c.start, c.end), (c.label, True))
        if local:
            c.skip = "class_local"
        elif _has_comment(data[c.start:c.end]):
            c.skip = "comment"
    return cands


_layer = rh.RepeatLayer(LAYER, detect, threshold=_THRESHOLD, measure_only=_MEASURE_ONLY, needles=_NEEDLES,
                        version="2")

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
