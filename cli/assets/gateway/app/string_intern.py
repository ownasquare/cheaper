"""string_intern: a long string literal repeated in one block becomes a module-level constant defined in that block.

Spec (intern set, section 1): identical string literals of 16+ characters inside one block; the first stays intact and
later copies are replaced by a short reference. "Expanded locally before the provider call" has no wire path (the model
cannot ask a proxy to expand anything), so the ONLY sound form is a definition the model can see in the same block:

    _S1 = "the long literal ..."      # inserted at column 0 before the top-level statement holding the first use
    ... _S1 ...                        # every use, first included, becomes the name

Applied only when the block stays valid Python, the text gets shorter after paying for the definition, and a proof holds:
the new tree with each `_Sk` load put back as its literal and the inserted assignments removed must equal the original
tree (`ast.dump`). Never replaced: an f-string part, a docstring, a name in `__all__` / `__slots__`, an annotation, a match
pattern, a literal that is several adjacent tokens, a block that reads its own namespace (globals, locals, vars, dir,
eval, exec, getattr with a computed name) or one that already uses the chosen name. Fewer than 2 uses: left alone.
"""
from __future__ import annotations

import ast
import io
import re
import tokenize

import text_edit as te

MIN_LEN = 16
_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def _skip_ids(tree: ast.AST) -> set:
    skip: set = set()

    def mark(n):
        skip.update(id(x) for x in ast.walk(n))
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            mark(n)
        elif isinstance(n, ast.arg) and n.annotation is not None:
            mark(n.annotation)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.returns is not None:
            mark(n.returns)
        elif isinstance(n, ast.AnnAssign):
            mark(n.annotation)
        elif isinstance(n, ast.match_case):
            mark(n.pattern)
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            b = n.body
            if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant):
                skip.add(id(b[0].value))                       # a docstring
        if isinstance(n, (ast.Assign, ast.AnnAssign, ast.AugAssign)) and n.value is not None:
            tg = n.targets if isinstance(n, ast.Assign) else [n.target]
            if any(isinstance(t, ast.Name) and t.id in ("__all__", "__slots__") for t in tg):
                mark(n.value)
    return skip


def _one_token(seg: str) -> bool:
    try:
        toks = [t for t in tokenize.generate_tokens(io.StringIO("(" + seg + ")").readline)
                if t.type not in (tokenize.NL, tokenize.NEWLINE, tokenize.ENDMARKER, tokenize.OP)]
    except Exception:
        return False
    return len(toks) == 1 and toks[0].type == tokenize.STRING


class _Restore(ast.NodeTransformer):
    """The proof: put every interned name back as its literal and drop the inserted definitions."""

    def __init__(self, table: dict) -> None:
        self.table = table

    def visit_Name(self, n):
        if isinstance(n.ctx, ast.Load) and n.id in self.table:
            return ast.copy_location(ast.Constant(value=self.table[n.id]), n)
        return n

    def visit_Module(self, m):
        m.body = [s for s in m.body if not (isinstance(s, ast.Assign) and len(s.targets) == 1
                                            and isinstance(s.targets[0], ast.Name) and s.targets[0].id in self.table)]
        self.generic_visit(m)
        return m


def _uses(tree: ast.AST, data: bytes, starts: list) -> dict:
    skip, groups = _skip_ids(tree), {}
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Constant) and type(n.value) is str and len(n.value) >= MIN_LEN) or id(n) in skip:
            continue
        lo, hi = te.span(starts, n)
        seg = data[lo:hi].decode("utf-8")
        if not _one_token(seg):
            continue
        try:
            if ast.literal_eval(seg) != n.value:
                continue
        except Exception:
            continue
        groups.setdefault(n.value, []).append((lo, hi, seg, n.lineno))
    return {v: sorted(u) for v, u in groups.items() if len(u) >= 2}


def _anchor(tree: ast.Module, lineno: int, data: bytes, starts: list):
    for st in tree.body:
        first = min([st.lineno] + [d.lineno for d in getattr(st, "decorator_list", [])])
        if first <= lineno <= st.end_lineno:
            ls = starts[first - 1]
            return ls if not data[ls:ls + st.col_offset].strip() and st.col_offset == 0 else None
    return None


def transform(src: str) -> tuple:
    tree = ast.parse(src)
    skipped: dict = {}
    if te.uses_dynamic_names(tree):
        return src, 0, {"dynamic_namespace": 1}
    data = src.encode("utf-8")
    starts = te.line_starts(data)
    taken, table, edits, defs, k = set(_IDENT.findall(src)), {}, [], {}, 0
    groups = _uses(tree, data, starts)
    for value, uses in sorted(groups.items(), key=lambda kv: -sum(u[1] - u[0] for u in kv[1])):
        k += 1
        while "_S%d" % k in taken:
            k += 1
        name = "_S%d" % k
        spent = len(name) * len(uses) + len(name) + 4 + len(uses[0][2].encode("utf-8"))
        if sum(u[1] - u[0] for u in uses) - spent <= 0:
            skipped["no_gain"] = skipped.get("no_gain", 0) + 1
            k -= 1
            continue
        at = _anchor(tree, uses[0][3], data, starts)
        if at is None:
            skipped["placement"] = skipped.get("placement", 0) + 1
            k -= 1
            continue
        table[name] = value
        edits += [(lo, hi, name.encode()) for lo, hi, _, _ in uses]
        defs.setdefault(at, []).append("%s = %s\n" % (name, uses[0][2]))
    edits += [(at, at, "".join(d).encode("utf-8")) for at, d in defs.items()]
    if not table:
        return src, 0, skipped
    new, _ = te.apply_edits(data, edits, skipped)
    new = new.decode("utf-8")
    if ast.dump(_Restore(table).visit(ast.parse(new))) != ast.dump(tree):
        return src, 0, {"verify_failed": 1}
    return new, len(table), skipped


# ---- the layer: one CodeLayer over `transform`, registered by its catalog row (see layer_catalog.py) ----
import code_layer as cl  # noqa: E402

LAYER = "string_intern"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, transform, needles=('"', "'"), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
