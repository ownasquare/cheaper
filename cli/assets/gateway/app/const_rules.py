"""const_rules: the decision half of the constant-condition layers (what to rewrite, and when to refuse).

Each statement rule takes a `const_branch.Site` and returns a Plan, a short skip reason, or None (not a candidate).
Every Plan is then proved by const_branch.attempt (dead-region scope check, exact-span edit, expected-tree compare).
A construct is a candidate only when const_eval proves the deciding expression is a PURE CONSTANT.

Soundness notes, per construct, are in docs/infra-savings/2026-12-21-const-branch-engine.md.
"""

from __future__ import annotations

import ast
from typing import Optional

import const_eval as ce

_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)


def _is(n, *kinds) -> bool:
    return isinstance(n, kinds)


# ---------------------------------------------------------------- 1. if / else
def if_rule(s):
    n = s.node
    if not _is(n, ast.If) or s.is_elif(n):
        return None
    t = ce.truthiness(n.test)
    if t is None:
        return None
    if t:
        return s.plan("inline", taken=n.body, dead=list(n.orelse))
    if not n.orelse:
        return s.plan("delete", dead=[n])
    if len(n.orelse) == 1 and s.is_elif(n.orelse[0]):
        return s.plan("elif", taken=n.orelse, dead=list(n.body))
    return s.plan("inline", taken=n.orelse, dead=list(n.body))


# ---------------------------------------------------------------- 2. while / else
def _breaks(node: ast.AST) -> bool:
    """True when a `break` inside `node` would end THE LOOP WE ARE ASKING ABOUT."""
    if _is(node, ast.Break):
        return True
    if _is(node, *_DEFS):
        return False
    if _is(node, ast.For, ast.AsyncFor, ast.While):
        return any(_breaks(c) for c in node.orelse)       # a break in an inner loop's body ends the INNER loop
    return any(_breaks(c) for c in ast.iter_child_nodes(node))


def while_rule(s):
    n = s.node
    if not _is(n, ast.While) or not n.orelse:
        return None
    t = ce.truthiness(n.test)
    if t is None:
        return None
    if not t:
        return s.plan("inline", taken=n.orelse, dead=list(n.body))
    if any(_breaks(c) for c in n.body):
        return "has_break"                                 # the else can run only if the loop ends without a break
    return s.plan("clause", attr="orelse", prev_end=n.body[-1].end_lineno, dead=list(n.orelse))


# ---------------------------------------------------------------- 3. for / else
def _empty_literal(node: ast.AST) -> bool:
    if _is(node, ast.List, ast.Tuple) and not node.elts:
        return True
    if _is(node, ast.Dict) and not node.keys:
        return True
    v = ce.evaluate(node)
    return v is not ce.UNKNOWN and ((isinstance(v, tuple) and not v) or (isinstance(v, str) and not v))


def for_rule(s):
    n = s.node
    if not _is(n, ast.For) or not n.orelse or not _empty_literal(n.iter):
        return None
    return s.plan("inline", taken=n.orelse, dead=[n.target] + list(n.body))


# ---------------------------------------------------------------- 4. try / except
def _safe_stmt(st: ast.AST) -> bool:
    """A statement that provably cannot raise: pass, a constant expression, a constant bound to plain names."""
    if _is(st, ast.Pass):
        return True
    if _is(st, ast.Expr):
        return ce.is_known(st.value)
    if _is(st, ast.Assign):
        return all(_is(t, ast.Name) for t in st.targets) and ce.is_known(st.value)
    return False


def _type_ok(t: Optional[ast.AST]) -> bool:
    """A handler type is only evaluated when something is raised, which a no-raise body never does."""
    if t is None or _is(t, ast.Constant, ast.Name):
        return True
    if _is(t, ast.Attribute):
        return _type_ok(t.value)
    return _is(t, ast.Tuple) and all(_type_ok(e) for e in t.elts)


def try_rule(s):
    n = s.node
    if not _is(n, ast.Try) or not n.handlers:
        return None
    if n.orelse or n.finalbody:
        return "has_else_finally"
    if not all(_safe_stmt(b) for b in n.body):
        return "may_raise"
    if not all(_type_ok(h.type) for h in n.handlers):
        return "handler_type"
    return s.plan("inline", taken=n.body, dead=list(n.handlers))


# ---------------------------------------------------------------- 5. try / finally
def _pure_stmt(st: ast.AST) -> bool:
    return _is(st, ast.Pass) or (_is(st, ast.Expr) and ce.is_known(st.value))


def finally_rule(s):
    """`finally: pass` (or only constant expressions) runs nothing, so it changes nothing whatever B does, even
    when B returns, breaks or continues: the finally is dropped. Without handlers the try itself goes too."""
    n = s.node
    if not _is(n, ast.Try) or not n.finalbody or not all(_pure_stmt(x) for x in n.finalbody):
        return None
    if not n.handlers and not n.orelse:
        return s.plan("inline", taken=n.body, dead=list(n.finalbody))
    ends = [n.body[-1].end_lineno] + [h.end_lineno for h in n.handlers] + [x.end_lineno for x in n.orelse[-1:]]
    return s.plan("clause", attr="finalbody", prev_end=max(ends), dead=list(n.finalbody))


# ---------------------------------------------------------------- 6 and 7. match
_MATCH = getattr(ast, "Match", None)


def _literal(pat: ast.AST):
    if _is(pat, ast.MatchValue):
        v = ce.evaluate(pat.value)
        return None if v is ce.UNKNOWN else ("val", v)
    if _is(pat, ast.MatchSingleton):
        return ("single", pat.value)
    if _is(pat, ast.MatchAs) and pat.pattern is None and pat.name is None:
        return ("wild", None)
    return None


def _hit(lit: tuple, subject) -> bool:
    kind, v = lit
    return True if kind == "wild" else (subject is v if kind == "single" else bool(subject == v))


def _pattern_hit(pat: ast.AST, subject, allow_or: bool):
    """True, False, or None when the pattern is not a literal form this layer accepts."""
    lit = _literal(pat)
    if lit is not None:
        return _hit(lit, subject)
    if allow_or and _is(pat, ast.MatchOr):
        lits = [_literal(p) for p in pat.patterns]
        if any(x is None for x in lits):
            return None
        return any(_hit(x, subject) for x in lits)
    return None


def make_match_rule(allow_or: bool):
    """ONE implementation for both layers. match_simplify takes single literal (and `_`) patterns;
    match_const_simplify also takes an `|` of literals."""
    def rule(s):
        n = s.node
        if _MATCH is None or not _is(n, _MATCH):
            return None
        subject = ce.evaluate(n.subject)
        if subject is ce.UNKNOWN:
            return None
        for c in n.cases:
            hit = _pattern_hit(c.pattern, subject, allow_or)
            if hit is None:
                return "unsupported_pattern"
            if not hit:
                continue                                   # a pattern that fails never evaluates its guard
            if c.guard is not None:
                g = ce.truthiness(c.guard)
                if g is None:
                    return "guard"
                if not g:
                    continue
            return s.plan("inline", taken=c.body, dead=[x for x in n.cases if x is not c])
        return s.plan("delete", dead=[n])                  # every case was a literal and none matched
    rule.batch_node = _MATCH                               # reads only this statement: const_branch may batch edits
    return rule


match_rule = make_match_rule(False)
match_const_rule = make_match_rule(True)


# ---------------------------------------------------------------- 8 and 9. nullcontext
def _count_binding(tree: ast.AST, name: str) -> int:
    import const_scope as cs
    n = sum(1 for x in ast.walk(tree) if name in cs._binds_here(x))
    return n + sum(1 for x in ast.walk(tree) if _is(x, ast.arg) and x.arg == name)


def _nullctx_forms(tree: ast.Module) -> tuple:
    """(bare, attr): `from contextlib import nullcontext` / `import contextlib` at module level and the name bound
    exactly once in the whole block (so it cannot be a user's own `nullcontext`)."""
    bare = attr = False
    for st in tree.body:
        if _is(st, ast.ImportFrom) and st.module == "contextlib" and st.level == 0:
            bare = bare or any(a.name == "nullcontext" and a.asname is None for a in st.names)
        if _is(st, ast.Import):
            attr = attr or any(a.name == "contextlib" and a.asname is None for a in st.names)
    return (bare and _count_binding(tree, "nullcontext") == 1, attr and _count_binding(tree, "contextlib") == 1)


def _is_null_call(e: ast.AST, forms: tuple) -> bool:
    if not _is(e, ast.Call) or e.args or e.keywords:
        return False
    f = e.func
    if _is(f, ast.Name):
        return f.id == "nullcontext" and forms[0]
    return (_is(f, ast.Attribute) and f.attr == "nullcontext" and _is(f.value, ast.Name)
            and f.value.id == "contextlib" and forms[1])


def _null_with(w: ast.AST, tree: ast.Module):
    """None when `w` is not a bare `with nullcontext():`, 'unproven' when it is but the name is unproven, else True."""
    if not _is(w, ast.With) or len(w.items) != 1 or w.items[0].optional_vars is not None:
        return None
    e = w.items[0].context_expr
    if not (_is(e, ast.Call) and not e.args and not e.keywords):
        return None
    f = e.func
    named = (_is(f, ast.Name) and f.id == "nullcontext") or (_is(f, ast.Attribute) and f.attr == "nullcontext")
    if not named:
        return None
    return True if _is_null_call(e, _nullctx_forms(tree)) else "unproven"


def with_rule(s):
    r = _null_with(s.node, s.tree)
    if r is None:
        return None
    return "unproven_name" if r == "unproven" else s.plan("inline", taken=s.node.body, dead=[])


def _may_be_rebound(tree: ast.AST) -> bool:
    """True when `nullcontext` could be replaced without a name binding the proof counts: a `from x import *`
    (other than contextlib's own) or a store/delete of some `.nullcontext` attribute."""
    for x in ast.walk(tree):
        if _is(x, ast.ImportFrom) and x.module != "contextlib" and any(a.name == "*" for a in x.names):
            return True
        if _is(x, ast.Attribute) and x.attr == "nullcontext" and _is(x.ctx, ast.Store, ast.Del):
            return True
    return False


def with_else_rule(s):
    """`if <const>:` whose taken branch is exactly one `with nullcontext():`: both layers' ideas in one edit."""
    n = s.node
    if not _is(n, ast.If) or s.is_elif(n):
        return None
    t = ce.truthiness(n.test)
    if t is None:
        return None
    taken, dead = (n.body, n.orelse) if t else (n.orelse, n.body)
    if len(taken) != 1 or s.is_elif(taken[0]):
        return None
    r = _null_with(taken[0], s.tree)
    if r is None:
        return None
    if r == "unproven" or _may_be_rebound(s.tree):
        return "unproven_name"
    return s.plan("inline", taken=taken[0].body, dead=list(dead))


# ---------------------------------------------------------------- 10. ternary with a constant condition
def ternary_pairs(tree: ast.AST):
    """(IfExp, the branch it always evaluates) for every conditional expression with a pure-constant test."""
    inside = {id(x): True for j in ast.walk(tree) if _is(j, ast.JoinedStr) for x in ast.walk(j)}
    for n in ast.walk(tree):
        if _is(n, ast.IfExp) and id(n) not in inside:
            t = ce.truthiness(n.test)
            if t is not None:
                yield n, (n.body if t else n.orelse)


# ---------------------------------------------------------------- 11. ternary to if statement
def make_ternary_to_if_rule(require_shorter: bool = True):
    """`name = a if c else b` / `return a if c else b` as an if/elif/else statement, only when the text is shorter.
    It practically never is (the target is written twice and a block needs indentation), so the rule counts the
    candidates as `not_shorter` and rewrites nothing; `require_shorter=False` exists so tests can prove the
    rewrite itself is correct."""
    def rule(s):
        import const_branch as cb
        n = s.node
        if _is(n, ast.Assign) and len(n.targets) == 1 and _is(n.targets[0], ast.Name) and _is(n.value, ast.IfExp):
            def mk(v):
                return ast.Assign(targets=[n.targets[0]], value=v, type_comment=None)
        elif _is(n, ast.Return) and _is(n.value, ast.IfExp):
            def mk(v):
                return ast.Return(value=v)
        else:
            return None
        if ce.truthiness(n.value.test) is not None:
            return None                                    # a constant test belongs to ternary_flat
        raw = s.lines[n.lineno - 1:n.end_lineno]
        if any("#" in x for x in raw):
            return "comment"
        offs, src = cb._offsets(s.lines), "".join(s.lines)

        def seg(x):
            a, b = cb.span(s.lines, offs, x)
            return src[a:b]
        head = seg(n.targets[0]) + " = " if _is(n, ast.Assign) else "return "
        p = cb.indent_of(raw[0])
        ind, eol = p + ("\t" if "\t" in p else "    "), ("\r\n" if raw[-1].endswith("\r\n") else "\n")
        chain, cur = [], n.value
        while _is(cur, ast.IfExp):
            chain.append((cur.test, cur.body))
            cur = cur.orelse
        out, node = [], [mk(cur)]
        for i, (t, b) in enumerate(chain):
            out += [p + ("if " if i == 0 else "elif ") + seg(t) + ":" + eol, ind + head + seg(b) + eol]
        out += [p + "else:" + eol, ind + head + seg(cur) + eol]
        for t, b in reversed(chain):
            node = [ast.If(test=t, body=[mk(b)], orelse=node)]
        if require_shorter and sum(map(len, out)) >= sum(map(len, raw)):
            return "not_shorter"
        return s.plan("text", text=out, taken=node, dead=[])
    return rule


# ---------------------------------------------------------------- 12. await of a constant (measure only)
def await_transform(src: str) -> tuple:
    """`await <constant>` raises TypeError (a str, int, tuple... is not awaitable), so no rewrite preserves the
    program: it is only COUNTED, in the `measured_await_const` entry of the event's skipped counts."""
    n = sum(1 for x in ast.walk(ast.parse(src)) if _is(x, ast.Await) and ce.is_known(x.value))
    return src, 0, ({"measured_await_const": n} if n else {})
