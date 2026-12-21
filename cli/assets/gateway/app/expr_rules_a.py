"""expr_rules_a: the finders of const_fold, bool_simplify and num_compress.

Every value that replaces an expression is computed by const_eval (Python's own operators on validated literals, refusing
anything that could raise) and written with `expr_util.lit`, which proves the text round-trips to the same type and
repr. The edit is then proved by expr_edit (exact span, re-parse, expected-tree compare).
"""

from __future__ import annotations

import ast
from decimal import Decimal

import const_eval as ce
import expr_util as ut
from expr_edit import Cand

_FOLD = (ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp)
_BOOLISH = (ast.BoolOp, ast.Compare)
_PAREN = (ast.BoolOp, ast.IfExp, ast.Lambda, ast.NamedExpr, ast.Yield, ast.YieldFrom)


def const_fold_finder(ctx):
    """Every pure-constant arithmetic, comparison, boolean or conditional expression, replaced by its value."""
    for n in ast.walk(ctx.tree):
        if isinstance(n, _FOLD) and not ctx.in_fstring(n):
            v = ce.evaluate(n)
            t = None if v is ce.UNKNOWN else ut.lit(v)
            if t is not None:
                yield Cand(n, t)


def _is_bool_root(n) -> bool:
    return isinstance(n, _BOOLISH) or (isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not))


def _operand(ctx, n) -> str:
    t = ctx.text(n)
    return "(" + t + ")" if isinstance(n, _PAREN) else t


def bool_simplify_finder(ctx):
    """A constant boolean sub-expression becomes its value. In `a and b` / `a or b` a leading constant operand is
    dropped when it does not decide (`True and x` is exactly `x`, value and evaluation) and the whole expression is
    that operand's value when it does (`0 and x` is `0`, `x` is never evaluated). A TRAILING constant is never
    dropped: `x and True` is not `x`."""
    for n in ast.walk(ctx.tree):
        if ctx.in_fstring(n) or not (_is_bool_root(n) or isinstance(n, ast.IfExp)):
            continue
        v = ce.evaluate(n)
        if v is not ce.UNKNOWN:
            t = ut.lit(v)
            if t is not None:
                yield Cand(n, t)
            continue
        if not isinstance(n, ast.BoolOp):
            continue
        is_and, k = isinstance(n.op, ast.And), 0
        for part in n.values[:-1]:
            pv = ce.evaluate(part)
            if pv is ce.UNKNOWN:
                break
            if (not pv) if is_and else bool(pv):
                t = ut.lit(pv)
                if t is not None:
                    yield Cand(n, t)
                k = 0
                break
            k += 1
        if k:
            rest = [_operand(ctx, x) for x in n.values[k:]]
            yield Cand(n, rest[0] if len(rest) == 1 else (" and " if is_and else " or ").join(rest))


def _float_forms(v: float) -> list:
    d = Decimal(repr(v)).normalize()
    if not v:
        return ["0."]
    sign, digs, exp = d.as_tuple()
    ds = "".join(map(str, digs))
    mant = ds[0] + ("." + ds[1:] if len(ds) > 1 else "")
    out = [mant + "e" + str(exp + len(ds) - 1), ds + "e" + str(exp)]
    r = repr(v)
    out += [r[1:] if r.startswith("0.") else r, r[:-1] if r.endswith(".0") else r]
    return out


def _forms(v) -> list:
    if type(v) is int and v >= 0:
        return [str(v), hex(v)]
    if type(v) is float and v == v and v not in (float("inf"), float("-inf")):
        return _float_forms(v)
    return []


def _same(text: str, v) -> bool:
    try:
        r = ast.literal_eval(text)
    except Exception:
        return False
    return type(r) is type(v) and repr(r) == repr(v)


def num_compress_finder(ctx):
    """An int or float literal rewritten as the shortest text that is the identical value AND type: ints choose
    between decimal and hex, floats between plain, `.5`, `5.` and scientific forms. Strings are never touched (a
    str Constant is not a number), and a line marked `# exact` / `# keep` is left alone by the engine."""
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float) and not ctx.in_fstring(n):
            good = [t for t in _forms(n.value) if _same(t, n.value)]
            if good:
                yield Cand(n, min(good, key=len))
