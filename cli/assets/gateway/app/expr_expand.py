"""expr_expand: the finders of list_expand, gen_expand and dict_expand (and the source reader tuple_expand shares).

A comprehension over a SMALL constant source whose element expression is a pure constant of the loop variable is
evaluated by const_eval, element by element, and replaced by the literal it builds, ONLY when that text is shorter (the
engine refuses growth, so a comprehension of a call such as `f(x)` or a long element expression never expands).
Thresholds on the source size are the owner's: list 6, generator 5, dict 5 (tuple unpacking 4, see expr_stmt.py).

Sources read: a tuple or list of constants, a str literal (its characters) and `range(<int constants>)` when `range` is
the builtin (nothing in the block binds that name). One `for`, no `async`, one plain Name as the target; `if` filters
must be pure constants of the loop variable too.

gen_expand: a generator is lazy and one-shot, so it is replaced ONLY as the sole argument of a consumer that reads it
exactly once, in order: sum, min, max, any, all, sorted, list, tuple, set, frozenset (when that name is the builtin) and
`"sep".join(...)` on a str literal. The result is the same list the generator would have yielded.
"""

from __future__ import annotations

import ast
from typing import Optional

import const_eval as ce
import expr_util as ut
from expr_edit import Cand

CONSUMERS = ("sum", "min", "max", "any", "all", "sorted", "list", "tuple", "set", "frozenset")


def source_values(ctx, it: ast.AST, limit: int) -> Optional[list]:
    """The constant elements of a small iterable expression, or None."""
    if isinstance(it, (ast.Tuple, ast.List)):
        vals = [ce.evaluate(e) for e in it.elts]
    elif isinstance(it, ast.Constant) and type(it.value) is str:
        vals = list(it.value)
    elif (isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range" and not it.keywords
          and 1 <= len(it.args) <= 3 and ut.is_builtin(ctx.tree, "range")):
        a = [ce.evaluate(x) for x in it.args]
        if any(type(x) is not int for x in a) or (len(a) == 3 and a[2] == 0):
            return None
        r = range(*a)
        vals = list(r) if len(r) <= limit else []
        if not vals and len(r) > limit:
            return None
    else:
        v = ce.evaluate(it)
        vals = list(v) if isinstance(v, tuple) else None
    if vals is None or len(vals) > limit or any(x is ce.UNKNOWN for x in vals):
        return None
    return vals


def _envs(ctx, comp, limit: int) -> Optional[list]:
    """One `{name: value}` per element that passes the filters, or None when anything is not a pure constant."""
    if len(comp.generators) != 1:
        return None
    g = comp.generators[0]
    if g.is_async or not isinstance(g.target, ast.Name):
        return None
    vals = source_values(ctx, g.iter, limit)
    if vals is None:
        return None
    out = []
    for v in vals:
        env = {g.target.id: v}
        keep = True
        for cond in g.ifs:
            t = ut.evaluate_with(cond, env)
            if t is ce.UNKNOWN:
                return None
            keep = keep and bool(t)
        if keep:
            out.append(env)
    return out


def _seq_text(ctx, comp, elt, limit: int) -> Optional[str]:
    envs = _envs(ctx, comp, limit)
    if envs is None:
        return None
    vals = [ut.evaluate_with(elt, e) for e in envs]
    texts = [None if v is ce.UNKNOWN else ut.lit(v) for v in vals]
    return None if any(t is None for t in texts) else "[" + ", ".join(texts) + "]"


def list_expand_finder(ctx, limit: int = 6):
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.ListComp) and not ctx.in_fstring(n):
            t = _seq_text(ctx, n, n.elt, limit)
            if t is not None:
                yield Cand(n, t)


def _consumer(ctx, call: ast.AST, node: ast.AST) -> bool:
    if not (isinstance(call, ast.Call) and call.args == [node] and not call.keywords):
        return False
    f = call.func
    if isinstance(f, ast.Name):
        return f.id in CONSUMERS and ut.is_builtin(ctx.tree, f.id)
    return (isinstance(f, ast.Attribute) and f.attr == "join" and isinstance(f.value, ast.Constant)
            and type(f.value.value) is str)


def gen_expand_finder(ctx, limit: int = 5):
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.GeneratorExp) and not ctx.in_fstring(n):
            parent = ctx.pm.get(id(n), (None,))[0]
            if _consumer(ctx, parent, n):
                t = _seq_text(ctx, n, n.elt, limit)
                if t is not None:
                    yield Cand(n, t)


def dict_expand_finder(ctx, limit: int = 5):
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.DictComp) and not ctx.in_fstring(n):
            envs = _envs(ctx, n, limit)
            if envs is None:
                continue
            out = {}
            try:
                for e in envs:
                    k, v = ut.evaluate_with(n.key, e), ut.evaluate_with(n.value, e)
                    if k is ce.UNKNOWN or v is ce.UNKNOWN:
                        raise ValueError
                    out[k] = v
                items = [(ut.lit(k), ut.lit(v)) for k, v in out.items()]
            except (ValueError, TypeError):
                continue
            if all(a is not None and b is not None for a, b in items):
                yield Cand(n, "{" + ", ".join(a + ": " + b for a, b in items) + "}")
