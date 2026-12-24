"""expr_util: small pure helpers shared by the expression-folding rules (values to source text, constant evaluation
with bound names, "is this builtin name really the builtin").

`lit(v)` is the source text of a pure value (str, int, float, bool, None, or a tuple of them) ONLY when that text
round-trips through `ast.literal_eval` to the same type and the same repr; anything else (nan, inf, objects) is None,
so a rewrite can never emit text that evaluates to a different value.
`evaluate_with(node, env)` evaluates a pure expression after substituting constants for names; const_eval does the
evaluation, so it inherits every bound and every refusal (no calls, no attributes, nothing that raises).
"""

from __future__ import annotations

import ast
import copy
from typing import Any

import const_eval as ce
import const_scope as cs


def lit(v: Any) -> Any:
    try:
        t = repr(v)
        r = ast.literal_eval(t)
    except Exception:
        return None
    return t if type(r) is type(v) and repr(r) == t else None


def mk(v: Any) -> ast.AST:
    if isinstance(v, tuple):
        return ast.Tuple(elts=[mk(e) for e in v], ctx=ast.Load())
    return ast.Constant(value=v)


class _Sub(ast.NodeTransformer):
    def __init__(self, env: dict) -> None:
        self.env = env

    def visit_Name(self, n: ast.Name) -> ast.AST:
        if isinstance(n.ctx, ast.Load) and n.id in self.env:
            return mk(self.env[n.id])
        return n


def evaluate_with(node: ast.AST, env: dict) -> Any:
    """The constant value of `node` with `env` names replaced, or const_eval.UNKNOWN. Never raises."""
    try:
        return ce.evaluate(_Sub(env).visit(copy.deepcopy(node)))
    except Exception:
        return ce.UNKNOWN


def bound_count(tree: ast.AST, name: str) -> int:
    """How many times `name` is bound anywhere in the block (assignment, def, import, argument, ...)."""
    n = sum(1 for x in ast.walk(tree) if name in cs._binds_here(x))
    n += sum(1 for x in ast.walk(tree) if isinstance(x, ast.arg) and x.arg == name)
    return n + sum(1 for x in ast.walk(tree) if isinstance(x, (ast.Global, ast.Nonlocal)) and name in x.names)


def is_builtin(tree: ast.AST, name: str) -> bool:
    """A use of `name` means the builtin only when nothing in the block binds that name. `from x import *` can bind
    any name, so after one nothing is provably the builtin."""
    if any(isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names) for n in ast.walk(tree)):
        return False
    return bound_count(tree, name) == 0
