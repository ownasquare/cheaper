"""expr_rules_b: the finders of fmt_simplify, format_collapse and fstring_simplify.

The value is computed by Python's own formatting inside expr_fmt (which refuses anything not pure, bounded and machine
independent) and written as a string literal with `expr_util.lit`; expr_edit proves the text edit. A format call is only
folded on a LITERAL receiver: `name.format(...)` could be any object's method.
"""

from __future__ import annotations

import ast
from typing import Any, Optional, Tuple

import expr_fmt as ef
import expr_util as ut
from expr_edit import Cand

MIN_CHAIN = 3                                   # spec: chains under three are skipped


def _is_str(n: ast.AST) -> bool:
    return isinstance(n, ast.Constant) and type(n.value) is str


def _fmt_call(n: ast.AST) -> bool:
    return (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "format")


def _pct(n: ast.AST) -> bool:
    return isinstance(n, ast.BinOp) and isinstance(n.op, ast.Mod)


def _fold(n: ast.AST, deep: bool) -> Tuple[Optional[str], int]:
    """`(value, links)` of a literal str, or a `.format(...)` / `% x` chain over one; `(None, 0)` when any link is
    not pure. With `deep` False only a single link directly on a literal is considered."""
    if _is_str(n):
        return n.value, 0
    if _fmt_call(n):
        base, k = _fold(n.func.value, deep) if deep or _is_str(n.func.value) else (None, 0)
        out = None if base is None else ef.fold_format(base, n)
    elif _pct(n):
        base, k = _fold(n.left, deep) if deep or _is_str(n.left) else (None, 0)
        out = None if base is None else ef.fold_percent(base, n.right)
    else:
        return None, 0
    return (out, k + 1) if out is not None else (None, 0)


def _yield(ctx, deep: bool, minimum: int):
    for n in ast.walk(ctx.tree):
        if ctx.in_fstring(n) or not (_fmt_call(n) or _pct(n)):
            continue
        v, links = _fold(n, deep)
        if v is not None and links >= minimum:
            t = ut.lit(v)
            if t is not None:
                yield Cand(n, t)


def fmt_simplify_finder(ctx):
    """One `"...".format(consts)` or `"..." % consts` on a literal template, folded to the literal it produces."""
    return _yield(ctx, False, 1)


def format_collapse_finder(ctx):
    """A chain of THREE or more `.format(...)` / `%` links over a literal template, folded to one literal."""
    return _yield(ctx, True, MIN_CHAIN)


def fstring_finder(ctx):
    """An f-string whose every interpolation is a pure constant becomes a plain string literal."""
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.JoinedStr) and not ctx.in_fstring(n):
            v = ef.fold_fstring(n)
            t = None if v is None else ut.lit(v)
            if t is not None:
                yield Cand(n, t)
