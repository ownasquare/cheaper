"""split_collapse: fold an indexed chain of three or more `.split(...)` calls on a string literal into one literal.

Spec (split set, section 1): chains of `split` calls rewritten as one split literal when pure; chains under three are
skipped. `str.split` returns a LIST, so `s.split(a).split(b)` is an AttributeError and there is no chain of bare calls to
fold. The only chain that runs is the indexed one, `s.split(a)[i].split(b)[j].split(c)[k]`, and that is what is folded:

  receiver  a plain str literal
  each link `.split()`, `.split(sep)` or `.split(sep, maxsplit)` with literal arguments (str or None; maxsplit an int),
            followed by a literal int index
  result    evaluated with Python's own `str.split` and list indexing, replaced by `repr(result)` only when shorter.

A chain whose evaluation would raise (an index out of range, an empty separator) is left alone: the program raises, and
folding would hide it. A chain on a receiver that is not a literal cannot be evaluated and is only COUNTED
(`skipped: not_literal`), never rewritten: this layer is measure-only for those. Chains of fewer than three links are
skipped. Each edit is re-parsed and compared with the literal it should be.
"""
from __future__ import annotations

import ast

import text_edit as te

MIN_LINKS = 3


def _arg(n):
    if isinstance(n, ast.Constant) and (n.value is None or type(n.value) in (str, int)):
        return True, n.value
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.USub) and isinstance(n.operand, ast.Constant) \
            and type(n.operand.value) is int:
        return True, -n.operand.value
    return False, None


def _link(n):
    """`(inner, args, index)` when `n` is `inner.split(args)[index]` with literal args and index, else None."""
    if not (isinstance(n, ast.Subscript) and isinstance(n.value, ast.Call)):
        return None
    c = n.value
    ok, idx = _arg(n.slice)
    if not (ok and type(idx) is int and isinstance(c.func, ast.Attribute) and c.func.attr == "split"
            and not c.keywords and len(c.args) <= 2):
        return None
    vals = []
    for a in c.args:
        ok, v = _arg(a)
        if not ok:
            return None
        vals.append(v)
    if (vals and vals[0] is not None and type(vals[0]) is not str) or (len(vals) == 2 and type(vals[1]) is not int):
        return None
    return c.func.value, vals, idx


def _chain(n):
    links = []
    while True:
        lk = _link(n)
        if lk is None:
            break
        links.append(lk)
        n = lk[0]
    return n, list(reversed(links))


def transform(src: str) -> tuple:
    tree = ast.parse(src)
    data = src.encode("utf-8")
    starts = te.line_starts(data)
    skipped, edits, inner_ids = {}, [], set()
    for n in ast.walk(tree):
        if id(n) in inner_ids or _link(n) is None:
            continue
        root, links = _chain(n)
        x = n
        for _ in links:
            inner_ids.add(id(x))
            x = _link(x)[0]
        if len(links) < MIN_LINKS:
            skipped["short_chain"] = skipped.get("short_chain", 0) + 1
            continue
        if not (isinstance(root, ast.Constant) and type(root.value) is str):
            skipped["not_literal"] = skipped.get("not_literal", 0) + 1
            continue
        try:
            v = root.value
            for _inner, args, idx in links:
                v = v.split(*args)[idx]
        except (ValueError, IndexError):
            skipped["would_raise"] = skipped.get("would_raise", 0) + 1
            continue
        lo, hi = te.span(starts, n)
        new = repr(v).encode("utf-8")
        if len(new) >= hi - lo or b"#" in data[lo:hi]:
            skipped["no_gain"] = skipped.get("no_gain", 0) + 1
        elif ast.dump(ast.parse(new.decode("utf-8"), mode="eval").body) != ast.dump(ast.Constant(value=v)):
            skipped["verify_failed"] = skipped.get("verify_failed", 0) + 1
        else:
            edits.append((lo, hi, new))
    if not edits:
        return src, 0, skipped
    out, k = te.apply_edits(data, edits, skipped)
    return out.decode("utf-8"), k, skipped


# ---- the layer: one CodeLayer over `transform`, registered by its catalog row (see layer_catalog.py) ----
import code_layer as cl  # noqa: E402

LAYER = "split_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, transform, needles=('.split',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
