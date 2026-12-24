"""expr_rules_c: the finders of concat_collapse and lambda_simplify.

concat_collapse. `a + b + c` is `(a + b) + c`. Two adjacent str literals may be merged only when everything to their
left is PROVABLY a str, because `x + "a" + "b"` and `x + "ab"` differ for an `x` whose `__add__` / `__radd__` is its own.
Provably str: a str literal, an f-string, or a Name bound exactly once in the block by `name = <str literal>`. So
`"a" + "b" + x` and `s + "a" + "b"` (s bound once to a str literal) fold; `x + "a" + "b"` for an unknown `x` does not.

lambda_simplify. `(lambda a, b=2: a * b + 1)(3)` is evaluated by const_eval with the arguments (and defaults) as
constants; only a body that is entirely a pure constant afterwards is replaced, by its value.
"""

from __future__ import annotations

import ast
from typing import Optional

import const_eval as ce
import expr_util as ut
from expr_edit import Cand

MIN_CHAIN = 3                                   # spec: chains under three are skipped
_TIGHT = (ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.MatMult, ast.Pow)
_WRAP = (ast.Compare, ast.BoolOp, ast.IfExp, ast.Lambda, ast.NamedExpr, ast.Yield, ast.YieldFrom)


def _str_const(n) -> bool:
    return isinstance(n, ast.Constant) and type(n.value) is str


def _str_names(tree: ast.AST) -> set:
    """Names bound exactly once in the block, by `name = <str literal or f-string>`."""
    once = set()
    for n in ast.walk(tree):
        if (isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                and (_str_const(n.value) or isinstance(n.value, ast.JoinedStr))
                and ut.bound_count(tree, n.targets[0].id) == 1):
            once.add(n.targets[0].id)
    return once


def _wrap(ctx, n) -> str:
    t = ctx.text(n)
    bad = isinstance(n, _WRAP) or (isinstance(n, ast.BinOp) and not isinstance(n.op, _TIGHT)) or (
        isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not))
    return "(" + t + ")" if bad else t


def _flatten(n: ast.AST) -> list:
    items = []
    while isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add):
        items.append(n.right)
        n = n.left
    return [n] + items[::-1]


def concat_collapse_finder(ctx):
    names = _str_names(ctx.tree)
    kids = {id(n.left) for n in ast.walk(ctx.tree) if isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add)}
    for n in ast.walk(ctx.tree):
        if not (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Add)) or id(n) in kids or ctx.in_fstring(n):
            continue
        items = _flatten(n)
        if len(items) < MIN_CHAIN:
            continue
        known = lambda x: _str_const(x) or isinstance(x, ast.JoinedStr) or (isinstance(x, ast.Name) and x.id in names)
        m = 0
        while m < len(items) and known(items[m]) and (m == 0 or known(items[m])):
            m += 1
        out, want, i = [], [], 0
        while i < len(items):
            j = i
            while i < m and j < m and _str_const(items[j]):
                j += 1
            if j - i >= 2:
                s = "".join(x.value for x in items[i:j])
                t = ut.lit(s)
                out.append(t)
                want.append(ast.dump(ast.Constant(value=s)))
                i = j
            else:
                out.append(_wrap(ctx, items[i]))
                want.append(ast.dump(items[i]))
                i += 1
        if len(out) < len(items):
            yield Cand(n, " + ".join(out), lambda node, w=want: [ast.dump(x) for x in _flatten(node)] == w)


def _lambda_env(call: ast.Call) -> Optional[dict]:
    lam, a = call.func, call.func.args
    if a.posonlyargs or a.vararg or a.kwonlyargs or a.kwarg or call.keywords:
        return None
    if any(isinstance(x, ast.Starred) for x in call.args) or len(call.args) > len(a.args):
        return None
    given = [ce.evaluate(x) for x in call.args]
    names = [x.arg for x in a.args]
    defaults = dict(zip(names[len(names) - len(a.defaults):], [ce.evaluate(d) for d in a.defaults]))
    env = dict(zip(names, given))
    for nm in names[len(given):]:
        if nm not in defaults:
            return None
        env[nm] = defaults[nm]
    return None if any(v is ce.UNKNOWN for v in env.values()) else env


def lambda_simplify_finder(ctx):
    """An immediately-invoked lambda whose arguments, defaults and body are all pure constants becomes its value."""
    for n in ast.walk(ctx.tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Lambda) and not ctx.in_fstring(n):
            env = _lambda_env(n)
            if env is None:
                continue
            v = ut.evaluate_with(n.func.body, env)
            t = None if v is ce.UNKNOWN else ut.lit(v)
            if t is not None:
                yield Cand(n, t)
