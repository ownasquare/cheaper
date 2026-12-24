"""slice_simplify: drop default slice bounds that provably select the same items.

Spec (set-norm set, section 6): rewrite slices to the shortest form selecting the same items. Two classes, kept apart
because only the first is true for EVERY receiver:

  SAME SLICE OBJECT (any receiver). `x[None:5]`, `x[1:None]`, `x[::None]`, `x[None:None]`: a bound written as the
    literal None is exactly the bound omitted, so `x[:5]`, `x[1:]`, `x[:]` build the identical `slice(...)`. Sound
    whatever `x.__getitem__` is.
  SAME ITEMS (builtin sequence only). `x[0:]`, `x[::1]`, `x[a:b:1]` and `x[:len(x)]` build a DIFFERENT slice object, so
    they are equal only for list, tuple, str and bytes. They are applied only when the receiver is provably one: a
    list/tuple/str/bytes display, or a name bound exactly once in the whole block, by a plain `name = <display or list
    comprehension>` in the same scope as the subscript. `0` as lower bound is dropped only when the step is absent or a
    positive literal (with a negative step `x[0::-1]` is not `x[::-1]`); `len(x)` as upper bound only for the same plain
    name, with `len` never rebound in the block and a positive or absent step.

Only a plain single-line `x[lo:hi:step]` (not a tuple of slices) is edited; each edit is re-parsed and compared with the
expected Slice node. Under 30 tokens (105 chars) the block is skipped by the engine.
"""
from __future__ import annotations

import ast

import text_edit as te

_SEQ = (ast.List, ast.Tuple, ast.ListComp)


def _is_none(n) -> bool:
    return isinstance(n, ast.Constant) and n.value is None


def _int(n):
    return n.value if isinstance(n, ast.Constant) and type(n.value) is int else None


def _scope(n, par):
    while id(n) in par:
        n = par[id(n)]
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            return n
    return None


def _seq_names(tree, par, bound) -> dict:
    """name -> scope node, for a name bound exactly once, by one plain assignment of a builtin sequence."""
    out = {}
    for n in ast.walk(tree):
        if (isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                and bound.get(n.targets[0].id) == 1
                and (isinstance(n.value, _SEQ) or (isinstance(n.value, ast.Constant)
                                                    and type(n.value.value) in (str, bytes)))):
            sc = _scope(n, par)
            if sc is not None and not isinstance(sc, ast.ClassDef):
                out[n.targets[0].id] = sc
    return out


def _builtin(recv, sub, names, par) -> bool:
    if isinstance(recv, _SEQ) or (isinstance(recv, ast.Constant) and type(recv.value) in (str, bytes)):
        return True
    return isinstance(recv, ast.Name) and recv.id in names and _scope(sub, par) is names[recv.id]


def _plan(sub: ast.Subscript, builtin: bool, len_free: bool):
    s = sub.slice
    lo, hi, st = s.lower, s.upper, s.step
    drop = {"lower": _is_none(lo), "upper": _is_none(hi), "step": _is_none(st)}
    if builtin:
        step_ok = st is None or _is_none(st) or (_int(st) is not None and _int(st) > 0)
        if lo is not None and _int(lo) == 0 and step_ok:
            drop["lower"] = True
        if st is not None and _int(st) == 1:
            drop["step"] = True
        if (len_free and hi is not None and (st is None or _is_none(st) or _int(st) == 1 or (_int(st) or 0) > 0)
                and isinstance(sub.value, ast.Name) and isinstance(hi, ast.Call) and isinstance(hi.func, ast.Name)
                and hi.func.id == "len" and not hi.keywords and len(hi.args) == 1
                and isinstance(hi.args[0], ast.Name) and hi.args[0].id == sub.value.id):
            drop["upper"] = True
    return drop


def transform(src: str) -> tuple:
    tree = ast.parse(src)
    data = src.encode("utf-8")
    starts = te.line_starts(data)
    par = te.parents(tree)
    bound = te.bound_names(tree)
    names = _seq_names(tree, par, bound)
    skipped, edits = {}, []
    for sub in ast.walk(tree):
        if not (isinstance(sub, ast.Subscript) and isinstance(sub.slice, ast.Slice)):
            continue
        s = sub.slice
        drop = _plan(sub, _builtin(sub.value, sub, names, par), "len" not in bound)
        want = {k: v for k, v in drop.items()}
        parts = {"lower": s.lower, "upper": s.upper, "step": s.step}
        if not any(want[k] and parts[k] is not None for k in want):
            continue
        lo_, hi_ = te.span(starts, s)
        if s.lineno != s.end_lineno:
            skipped["multiline"] = skipped.get("multiline", 0) + 1
            continue
        txt = {k: ("" if want[k] or parts[k] is None else data[slice(*te.span(starts, parts[k]))].decode("utf-8"))
               for k in parts}
        new = txt["lower"] + ":" + txt["upper"] + (":" + txt["step"] if txt["step"] else "")
        if len(new.encode("utf-8")) >= hi_ - lo_ or b"#" in data[lo_:hi_]:
            skipped["no_gain"] = skipped.get("no_gain", 0) + 1
            continue
        try:
            got = ast.parse("_[" + new + "]", mode="eval").body.slice
            exp = ast.Slice(lower=None if want["lower"] else s.lower, upper=None if want["upper"] else s.upper,
                            step=None if want["step"] else s.step)
            ok = isinstance(got, ast.Slice) and ast.dump(got) == ast.dump(exp)
        except SyntaxError:
            ok = False
        if not ok:
            skipped["verify_failed"] = skipped.get("verify_failed", 0) + 1
            continue
        edits.append((lo_, hi_, new.encode("utf-8")))
    if not edits:
        return src, 0, skipped
    out, n = te.apply_edits(data, edits, skipped)
    return out.decode("utf-8"), n, skipped


# ---- the layer: one CodeLayer over `transform`, registered by its catalog row (see layer_catalog.py) ----
import code_layer as cl  # noqa: E402

LAYER = "slice_simplify"
MIN_BLOCK_CHARS = 105
_layer = cl.CodeLayer(LAYER, transform, needles=('[',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
