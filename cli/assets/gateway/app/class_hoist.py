"""class_hoist: Repeated class attribute hoisting (spec class-hoist 1, intern/repeat set, section B).

The mechanism is `repeat_hoist.RepeatLayer` with its own `class_attrs(False)` detector, which reads the python
blocks of the whole request in order. It adds three guards to the shared one, because a later copy is replaced by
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
_BLOCKS = (ast.stmt, ast.excepthandler) + ((ast.match_case,) if hasattr(ast, "match_case") else ())
_, _THRESHOLD, _MEASURE_ONLY, _NEEDLES = rd.SPECS[LAYER]


def _names(node) -> tuple:
    """`(ids, stored, odd)` from one walk: every Name id, the ids it binds, and whether anything in it can only be
    read inside its own class (`__class__`, a private `__x`, a zero-argument `super()`)."""
    ids, stored, odd = set(), set(), False
    for n in ast.walk(node):
        if isinstance(n, ast.Name):
            ids.add(n.id)
            if isinstance(n.ctx, ast.Store):
                stored.add(n.id)
            odd = odd or n.id == "__class__" or rd._mangled(n.id)
        elif isinstance(n, ast.Attribute):
            odd = odd or rd._mangled(n.attr)
        elif isinstance(n, ast.Call):
            odd = odd or (isinstance(n.func, ast.Name) and n.func.id == "super" and not n.args)
    return ids, stored, odd


def _has_comment(segment: bytes) -> bool:
    if b"#" not in segment:
        return False                                  # the common case: nothing to tokenize
    try:
        toks = tokenize.tokenize(io.BytesIO(b"(" + segment + b")").readline)
        return any(t.type == tokenize.COMMENT for t in toks)
    except (tokenize.TokenError, SyntaxError, ValueError):
        return True                                   # unreadable: keep it whole


def _class_cands(cls, label_path: str, data, starts, out: list) -> None:
    """The `class_attrs(False)` candidates of one class body, with the guards applied."""
    seen = [None if isinstance(st, _SCOPES) else _names(st) for st in cls.body]
    times: dict = {}
    bound = []
    for st, names in zip(cls.body, seen):
        if names is None:
            own = {st.name}
        elif isinstance(st, (ast.Import, ast.ImportFrom)):
            own = {a.asname or a.name.split(".")[0] for a in st.names}
        else:
            own = names[1]
        bound.append(own)
        for name in own:
            times[name] = times.get(name, 0) + 1
    for st, names, own in zip(cls.body, seen, bound):
        if not isinstance(st, (ast.Assign, ast.AnnAssign)) or st.value is None:
            continue
        t = st.targets[0] if isinstance(st, ast.Assign) else st.target
        if not isinstance(t, ast.Name) or rd._is_static_attr(st):
            continue
        ids, _, odd = _names(st.value)
        local = odd or cls.name in ids or any(times.get(n, 0) > (1 if n in own else 0) for n in ids)
        # masking the class name needs a deep copy: only pay for it when the statement names the class
        key = rd.dump(st, cls.name) if cls.name in names[0] else ast.dump(st)
        lo, hi = te.span(starts, st.value)
        skip = "class_local" if local else ("comment" if _has_comment(data[lo:hi]) else "")
        out.append(rh.Cand(("a", key), lo, hi, label_path + t.id,
                           lambda ref: "...  # same value as %s above" % ref, skip=skip))


def detect(tree, data, starts):
    """Class attributes, labelled by full class path, with `skip` set on any copy the comment cannot honestly name."""
    out: list = []
    todo = [(tree, "")]
    while todo:
        node, path = todo.pop()
        for child in ast.iter_child_nodes(node):
            if not isinstance(child, _BLOCKS):
                continue                              # a class is a statement: expressions are never entered
            inner = path + child.name + "." if isinstance(child, _SCOPES) else path
            if isinstance(child, ast.ClassDef):
                _class_cands(child, inner, data, starts, out)
            todo.append((child, inner))
    return out


_layer = rh.RepeatLayer(LAYER, detect, threshold=_THRESHOLD, measure_only=_MEASURE_ONLY, needles=_NEEDLES,
                        version="3")

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
