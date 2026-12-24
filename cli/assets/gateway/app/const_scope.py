"""const_scope: may a region of Python be DELETED without changing what the program means?

Deleting an untaken branch is only sound when the branch had no effect the compiler already counted. Python decides
at COMPILE time which names are local to a function or class, so removing `x = 1` from a dead branch can turn a local
`x` (reading it raises UnboundLocalError) into a global one (reading it may succeed). `yield` in a dead branch makes the
function a generator; `global`, `nonlocal`, `await` and `async for` change how the whole scope compiles.

`dead_region_ok(dead, scopes)` answers "may these nodes be dropped" with None (yes) or a short reason string:
  * a `global`, `nonlocal`, `yield`, `yield from`, `await`, `async for`, `async with` or `import *` anywhere in it: no;
  * module level: every other binding is harmless (a branch that never ran never bound anything), yes;
  * function or class level: every name the region binds must ALSO be bound somewhere else in that scope (then the
    name was local anyway) or not be mentioned anywhere else in it (then nobody can tell), otherwise no.
The first search over-approximates (it walks nested scopes too), the second under-approximates, so an error can only
refuse a rewrite, never allow a wrong one. Pure: no state, no I/O.
"""

from __future__ import annotations

import ast
from typing import Iterable

_HARD = (ast.Global, ast.Nonlocal, ast.Yield, ast.YieldFrom, ast.Await, ast.AsyncFor, ast.AsyncWith)
_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
_OWN_SCOPE = _SCOPES + (ast.Lambda, ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)


def _alias_name(a: ast.alias) -> str:
    return a.asname or a.name.split(".")[0]


def _binds_here(n: ast.AST) -> list:
    """The names ONE node binds in the scope that holds it (not its children)."""
    if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
        return [n.id]
    if isinstance(n, _SCOPES):
        return [n.name]
    if isinstance(n, (ast.Import, ast.ImportFrom)):
        return [_alias_name(a) for a in n.names if a.name != "*"]
    if isinstance(n, ast.ExceptHandler) and n.name:
        return [n.name]
    name = getattr(n, "name", None)                     # MatchAs, MatchStar
    if isinstance(n, (ast.MatchAs, ast.MatchStar)) and isinstance(name, str):
        return [name]
    rest = getattr(n, "rest", None)                     # MatchMapping
    if isinstance(n, ast.MatchMapping) and isinstance(rest, str):
        return [rest]
    return []


def _region_bindings(dead: Iterable) -> dict:
    out: dict = {}
    for root in dead:
        for n in ast.walk(root):
            for nm in _binds_here(n):
                out[nm] = True
    return out


def _has_hard(dead: Iterable) -> bool:
    for root in dead:
        for n in ast.walk(root):
            if isinstance(n, _HARD):
                return True
            if isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names):
                return True
    return False


def _rest_bindings(scope: ast.AST, skip_ids: dict) -> dict:
    out: dict = {}
    args = getattr(scope, "args", None)
    if isinstance(args, ast.arguments):
        for a in args.posonlyargs + args.args + args.kwonlyargs + [args.vararg, args.kwarg]:
            if a is not None:
                out[a.arg] = True

    def visit(n: ast.AST) -> None:
        if id(n) in skip_ids:
            return
        for nm in _binds_here(n):
            out[nm] = True
        if isinstance(n, _OWN_SCOPE):
            return                                      # a nested scope's own names are not this scope's
        for c in ast.iter_child_nodes(n):
            visit(c)

    for stmt in getattr(scope, "body", []) if isinstance(getattr(scope, "body", None), list) else []:
        visit(stmt)
    return out


def _referenced(scope: ast.AST, skip_ids: dict) -> dict:
    """Every name the rest of the scope mentions, nested scopes included (an over-approximation, so it only refuses)."""
    out: dict = {}
    stack = list(getattr(scope, "body", []) if isinstance(getattr(scope, "body", None), list) else [])
    while stack:
        n = stack.pop()
        if id(n) in skip_ids:
            continue
        if isinstance(n, ast.Name):
            out[n.id] = True
        elif isinstance(n, (ast.Global, ast.Nonlocal)):
            for nm in n.names:
                out[nm] = True
        stack.extend(ast.iter_child_nodes(n))
    return out


def dead_region_ok(dead: list, scopes: list):
    """None when the nodes in `dead` may be dropped from the innermost scope in `scopes`, else a reason."""
    if _has_hard(dead):
        return "scope_effect"
    names = _region_bindings(dead)
    if not names:
        return None
    scope = scopes[-1] if scopes else None
    if scope is None or isinstance(scope, ast.Module):
        return None
    skip = {id(n): True for n in dead}
    rest = _rest_bindings(scope, skip)
    lone = [nm for nm in names if nm not in rest]
    if not lone:
        return None
    seen = _referenced(scope, skip)                     # a name bound ONLY here but never mentioned elsewhere is invisible
    return "scope_effect" if any(nm in seen for nm in lone) else None
