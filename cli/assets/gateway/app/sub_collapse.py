"""sub_collapse: Repeated constant-subscript collapsing.

A thin layer over `local_bind.transform("sub")` (engine doc: 2026-12-21-local-bind-engine.md). Threshold: three repeats in one
straight-line run of one function; first copy wrapped in a walrus, later copies the short name; guarded otherwise measure-only.
On top of the engine's guards, this module leaves a whole block unchanged when a rewrite could change a value (`_unsafe`):
an in-place change through another name between the copies, a `.get` on some other object there, or a first copy in an
`assert` (removed by `python -O`) or in an annotation (not evaluated for a local), either of which leaves the name unbound.
Kill switch: CHEAPER_LAYER_SUB_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and CHEAPER_LAYERS_DISABLE.
Doc: docs/infra-savings/2026-12-21-sub-collapse.md.
"""
from __future__ import annotations

import ast
import re

import code_layer as cl
import local_bind as lb
import repeat_detect as rd
import text_edit as te

LAYER = "sub_collapse"
MIN_BLOCK_CHARS = 0
_FN = (ast.FunctionDef, ast.AsyncFunctionDef)
_NAME = re.compile(r"_sc\d+$")
_engine = lb.transform("sub")


def _frozen(v) -> bool:
    """A literal that no augmented assignment can change in place."""
    if isinstance(v, ast.UnaryOp):
        v = v.operand
    if isinstance(v, ast.Tuple):
        return all(_frozen(e) for e in v.elts)
    return isinstance(v, ast.Constant)


def _private(fn, name: str, par) -> bool:
    """True only when `name` cannot be another reference to a container: every binding of it in `fn` is a literal
    or an augmented assignment, and at least one is a literal. A parameter, `alias = data` or a loop target is not."""
    literal = False
    for n in ast.walk(fn):
        if isinstance(n, ast.arg) and n.arg == name:
            return False
        if isinstance(n, ast.alias) and (n.asname or n.name).split(".")[0] == name:
            return False
        if isinstance(n, (ast.ExceptHandler, ast.ClassDef) + _FN) and n is not fn and n.name == name:
            return False
        if isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name == name:
            return False
        if isinstance(n, ast.MatchMapping) and n.rest == name:
            return False
        if not (isinstance(n, ast.Name) and n.id == name and isinstance(n.ctx, (ast.Store, ast.Del))):
            continue
        p = par[id(n)]
        if isinstance(p, ast.AugAssign):
            continue
        if isinstance(p, (ast.Assign, ast.AnnAssign)) and p.value is not None and _frozen(p.value) \
                and (n in p.targets if isinstance(p, ast.Assign) else p.target is n):
            literal = True
            continue
        return False
    return literal


def _unsafe(src: str, new: str) -> bool:
    """Whether any short name the engine introduced could read a stale value or never be bound."""
    old = {n.id for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Name)}
    tree = ast.parse(new)
    par = te.parents(tree)
    for fn in [n for n in ast.walk(tree) if isinstance(n, _FN)]:
        for lst in rd._stmt_lists(fn):
            for i, st in enumerate(lst):
                walruses = [n for n in ast.walk(st) if isinstance(n, ast.NamedExpr)
                            and _NAME.match(n.target.id) and n.target.id not in old]
                if not walruses or not isinstance(st, lb._SIMPLE):
                    continue
                if isinstance(st, ast.Assert):
                    return True
                if isinstance(st, ast.AnnAssign) and any(w in ast.walk(st.annotation) for w in walruses):
                    return True
                for w in walruses:
                    name, holder = w.target.id, ast.dump(w.value.value)
                    last = max([j for j in range(i, len(lst))
                                if any(isinstance(x, ast.Name) and x.id == name for x in ast.walk(lst[j]))])
                    for n in (x for s in lst[i:last + 1] for x in ast.walk(s)):
                        if isinstance(n, ast.AugAssign) and isinstance(n.target, ast.Name) \
                                and not _private(fn, n.target.id, par):
                            return True
                        if isinstance(n, ast.Call):
                            if any(k.arg == "inplace" for k in n.keywords):
                                return True
                            f = n.func
                            if isinstance(f, ast.Attribute) and f.attr == "get" and ast.dump(f.value) != holder:
                                return True
    return False


def _transform(src: str) -> tuple:
    new, edits, skipped = _engine(src)
    if edits and _unsafe(src, new):
        return src, 0, {**skipped, "unsafe_between": edits}
    return new, edits, skipped


_layer = cl.CodeLayer(LAYER, _transform, needles=("def ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
