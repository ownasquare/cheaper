"""dict_norm: remove duplicate literal keys from a large dict display, keeping Python's own result.

Spec (dict-norm set, section 1): dedupe dictionary literal keys (keep the last) and sort the rest; dictionaries under 6
keys are skipped. SORTING IS NOT SHIPPED: a permutation has the same characters (no saving) and it changes the iteration
order of the dict, which a program can observe.

DEDUPLICATION IS NOT "DROP THE EARLIER ENTRY". Python keeps a key at the position of its FIRST insertion and gives it the
LAST value: `{"a": 1, "b": 2, "a": 3}` is `{"a": 3, "b": 2}` in that order. Deleting the earlier entry would move "a" last.
The sound rewrite therefore puts the last value at the first entry's position and deletes the later entries.

Applied to a display of 6 or more entries only when every duplicated key is the same constant (str, int, bytes or None,
equal by `ast.dump`), every value of a duplicated key is a plain constant literal (so no evaluation is reordered or
dropped), there is no `**` entry, and the span holds no comment. The new dict is parsed and compared with the expected
tree. Keys that are equal at run time but spelled differently (`1`, `1.0`, `True`) are not matched: left alone.
"""
from __future__ import annotations

import ast

import text_edit as te

MIN_KEYS = 6


def _lit(n) -> bool:
    if isinstance(n, ast.Constant):
        return True
    return isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)) and isinstance(n.operand, ast.Constant)


def _key_ok(n) -> bool:
    return isinstance(n, ast.Constant) and (n.value is None or type(n.value) in (str, int, bytes))


def _plan(d: ast.Dict, data: bytes, starts: list):
    """`[(lo, hi, bytes)]` for one display or None when it does not qualify."""
    if len(d.keys) < MIN_KEYS or any(k is None for k in d.keys):
        return None
    groups: dict = {}
    for i, k in enumerate(d.keys):
        if _key_ok(k):
            groups.setdefault(ast.dump(k), []).append(i)
    dup = [ix for ix in groups.values() if len(ix) > 1]
    if not dup or any(not _lit(d.values[i]) for ix in dup for i in ix):
        return None
    edits, gone = [], set()
    for ix in dup:
        first, last = ix[0], ix[-1]
        fv, lv = d.values[first], d.values[last]
        edits.append((*te.span(starts, fv), data[slice(*te.span(starts, lv))]))
        gone.update(ix[1:])
    for i in sorted(gone):
        prev = d.values[i - 1]
        lo, hi = te.span(starts, prev)[1], te.span(starts, d.values[i])[1]
        edits.append((lo, hi, b""))
    if any(b"#" in data[a:b] for a, b, _ in edits):
        return None
    return edits


def transform(src: str) -> tuple:
    tree = ast.parse(src)
    data = src.encode("utf-8")
    starts = te.line_starts(data)
    skipped, edits, expect = {}, [], {}
    for d in ast.walk(tree):
        if not isinstance(d, ast.Dict):
            continue
        plan = _plan(d, data, starts)
        if plan is None:
            continue
        edits += plan
        seen: dict = {}
        last = {}
        for i, k in enumerate(d.keys):
            if _key_ok(k):
                last[ast.dump(k)] = i
        keys, vals = [], []
        for i, k in enumerate(d.keys):
            dk = ast.dump(k) if _key_ok(k) else None
            if dk is not None and dk in seen:
                continue
            if dk is not None:
                seen[dk] = True
            keys.append(k)
            vals.append(d.values[last[dk]] if dk is not None else d.values[i])
        expect[id(d)] = ast.dump(ast.Dict(keys=keys, values=vals))
    if not edits:
        return src, 0, skipped
    out, n = te.apply_edits(data, edits, skipped)
    new = out.decode("utf-8")
    got = sorted(ast.dump(d) for d in ast.walk(ast.parse(new)) if isinstance(d, ast.Dict))
    old = sorted(expect.get(id(d), ast.dump(d)) for d in ast.walk(tree) if isinstance(d, ast.Dict))
    if got != old:
        return src, 0, {"verify_failed": 1}
    return new, n, skipped


# ---- the layer: one CodeLayer over `transform`, registered by its catalog row (see layer_catalog.py) ----
import code_layer as cl  # noqa: E402

LAYER = "dict_norm"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, transform, needles=('{',), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
