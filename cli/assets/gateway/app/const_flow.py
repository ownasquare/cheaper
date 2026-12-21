"""const_flow: decision rules for the batch-4 constant control-flow layers (the first twelve live in const_rules.py).

Each rule takes a `const_branch.Site` and returns a Plan, a short skip reason, or None; `const_branch.attempt` then proves
every Plan (dead-region scope check, exact-span edit, expected-tree compare). New here: a `# keep` comment on any line of the
statement leaves it alone, and `text` plans that splice several statement groups. Existing layers are not touched.

Also here: `make_unroll_transform` (loop_unroll with a kind filter), `assert_transform` (measure only), and `shadowed`
(is a builtin name rebound anywhere in the block). Docs: docs/infra-savings/2026-12-21-batch4-constants-family.md.
"""

from __future__ import annotations

import ast
import copy
import re

import const_branch as cb
import const_eval as ce
import const_rules as cr

KEEP = re.compile(r"#\s*keep\b", re.I)


def kept(s, node=None) -> bool:
    n = node or s.node
    return any(KEEP.search(x) for x in s.lines[n.lineno - 1:n.end_lineno])


def keep_guard(rule):
    def guarded(s):
        plan = rule(s)
        return "keep" if plan is not None and not isinstance(plan, str) and kept(s) else plan
    return guarded


def hits(node, kind) -> bool:
    """True when a `kind` (Break or Continue) inside `node` would act on THE LOOP WE ARE ASKING ABOUT."""
    if isinstance(node, kind):
        return True
    if isinstance(node, cr._DEFS):
        return False
    if isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
        return any(hits(c, kind) for c in node.orelse)
    return any(hits(c, kind) for c in ast.iter_child_nodes(node))


def shadowed(tree, name: str) -> bool:
    """True when `name` is rebound, imported, a parameter, declared global or star-imported anywhere in the block."""
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id == name and not isinstance(n.ctx, ast.Load):
            return True
        if isinstance(n, ast.alias) and (n.asname or n.name.split(".")[0]) in (name, "*"):
            return True
        if getattr(n, "name", None) == name or getattr(n, "arg", None) == name:
            return True
        if isinstance(n, (ast.Global, ast.Nonlocal)) and name in n.names:
            return True
    return False


def dedent_group(L: list, stmt: ast.AST, grp: list, p: str) -> list:
    """The lines of one statement group (its leading comments included) moved to indentation `p`; multi-line string
    continuation lines are never touched. Same rule as const_branch._build_inline, for plans that splice two groups."""
    f = cb.first_line(grp[0])
    q = cb.indent_of(L[f - 1])
    if not getattr(grp[0], "decorator_list", None) and cb.char_col(L[f - 1], grp[0].col_offset) != len(q):
        raise cb.Skip("inline_body")
    a, b = cb._region_start(L, f), grp[-1].end_lineno
    if a <= stmt.lineno or not q:
        raise cb.Skip("inline_body")
    prot = cb._protected(grp)
    return [L[i - 1] if i in prot or not L[i - 1].startswith(q) else p + L[i - 1][len(q):] for i in range(a, b + 1)]


# ---------------------------------------------------------------- if / elif chain
def _chain(n, s) -> list:
    out, p = [], n
    while len(p.orelse) == 1 and s.is_elif(p.orelse[0]):
        out.append((p, p.orelse[0]))
        p = p.orelse[0]
    return out


def _elif_plan(s, n, k: int, e, t: bool):
    L = s.lines
    if t:                                           # elif <true>: B ...  ->  else: B
        hdr = L[e.lineno - 1]
        if e.test.end_lineno != e.lineno or e.body[0].lineno <= e.lineno or "#" in hdr or not hdr.rstrip().endswith(":"):
            return "elif_header"
        eol = "\r\n" if hdr.endswith("\r\n") else "\n"
        mid = [cb.indent_of(hdr) + "else:" + eol] + L[e.lineno:e.body[-1].end_lineno]
        after, new_orelse, dead = e.end_lineno, list(e.body), [e.test] + list(e.orelse)
    else:                                           # elif <false>: B  ->  removed; what followed it takes its place
        mid, after = [], e.body[-1].end_lineno
        new_orelse, dead = list(e.orelse), [e.test] + list(e.body)
    text = L[n.lineno - 1:e.lineno - 1] + mid + L[after:n.end_lineno]
    cp = copy.deepcopy(n)
    q = cp
    for _ in range(k):
        q = q.orelse[0]
    q.orelse = new_orelse
    return s.plan("text", text=text, taken=[cp], dead=dead)


def _if_elif(s):
    n = s.node
    if not isinstance(n, ast.If) or s.is_elif(n):
        return None
    if ce.truthiness(n.test) is not None:
        return cr.if_rule(s)                        # a constant head decides the whole chain
    for k, (p, e) in enumerate(_chain(n, s)):
        t = ce.truthiness(e.test)
        if t is not None:
            return _elif_plan(s, n, k, e, t)
    return None


def _if_const(s):
    n = s.node
    return cr.if_rule(s) if isinstance(n, ast.If) and not n.orelse else None


if_elif_rule = keep_guard(_if_elif)
if_const_rule = keep_guard(_if_const)


# ---------------------------------------------------------------- while
def _while_const(s):
    """`while <false>:` never runs its body: with an else the else runs once, without one the statement is nothing."""
    n = s.node
    if not isinstance(n, ast.While) or ce.truthiness(n.test) is not False:
        return None
    if n.orelse:
        return s.plan("inline", taken=n.orelse, dead=list(n.body))
    return s.plan("delete", dead=[n])


def _while_true(s):
    """`while True:` whose body ends in ONE unconditional break and has no other break or continue for this loop runs
    its body exactly once. Any other `while True` is only counted (`measure_only`)."""
    n = s.node
    if not isinstance(n, ast.While) or ce.truthiness(n.test) is not True:
        return None
    rest = n.body[:-1]
    if not isinstance(n.body[-1], ast.Break) or any(hits(c, ast.Break) or hits(c, ast.Continue) for c in rest):
        return "measure_only"
    if not rest:
        return s.plan("delete", dead=[n])
    return s.plan("inline", taken=rest, dead=list(n.orelse))


# ---------------------------------------------------------------- try / except / else
def _try_else(s):
    """A body that cannot raise never reaches a handler, so the else always runs right after it: body then else."""
    n = s.node
    if not isinstance(n, ast.Try) or not n.handlers or not n.orelse or n.finalbody:
        return None
    if not all(cr._safe_stmt(b) for b in n.body):
        return "may_raise"
    if not all(cr._type_ok(h.type) for h in n.handlers):
        return "handler_type"
    p = cb.indent_of(s.lines[n.lineno - 1])
    out = dedent_group(s.lines, n, n.body, p) + dedent_group(s.lines, n, n.orelse, p)
    return s.plan("text", text=out, taken=list(n.body) + list(n.orelse), dead=list(n.handlers))


# ---------------------------------------------------------------- for / else over a constant sequence
def _simple(e) -> bool:
    if isinstance(e, ast.Constant):
        return True
    return (isinstance(e, ast.UnaryOp) and isinstance(e.op, (ast.USub, ast.UAdd)) and isinstance(e.operand, ast.Constant)
            and type(e.operand.value) in (int, float))


def _nonempty_const(it, tree) -> bool:
    if isinstance(it, (ast.Tuple, ast.List)):
        return bool(it.elts) and all(_simple(e) for e in it.elts)
    if isinstance(it, ast.Constant):
        return type(it.value) is str and bool(it.value)
    if (isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range" and not it.keywords
            and 1 <= len(it.args) <= 3 and not shadowed(tree, "range")):
        vals = [a.value if isinstance(a, ast.Constant) and type(a.value) is int else None for a in it.args]
        if None in vals or (len(vals) == 3 and vals[2] == 0):
            return False
        try:
            return len(range(*vals)) > 0
        except OverflowError:
            return False
    return False


def _for_else_const(s):
    """A loop over a non-empty constant sequence with no break always finishes, so its else always runs: the else
    block moves to after the loop. (An empty literal is for_else_simplify's case and is handled the same way.)"""
    n = s.node
    if not isinstance(n, ast.For) or not n.orelse:
        return None
    if cr._empty_literal(n.iter):
        return cr.for_rule(s)
    if not _nonempty_const(n.iter, s.tree):
        return None
    if any(hits(c, ast.Break) for c in n.body):
        return "has_break"
    L = s.lines
    head = L[n.lineno - 1:n.body[-1].end_lineno]
    tail = dedent_group(L, n, n.orelse, cb.indent_of(L[n.lineno - 1]))
    loop = copy.copy(n)
    loop.orelse = []
    return s.plan("text", text=head + tail, taken=[loop] + list(n.orelse), dead=[])


while_const_rule = keep_guard(_while_const)
while_true_rule = keep_guard(_while_true)
try_else_rule = keep_guard(_try_else)
for_else_const_rule = keep_guard(_for_else_const)


# ---------------------------------------------------------------- unrolling (loop_unroll with a kind filter) and measure-only
def _keep_in_loop(src: str) -> bool:
    marks = {i for i, x in enumerate(src.split("\n"), 1) if KEEP.search(x)}
    return bool(marks) and any(isinstance(n, ast.For) and any(n.lineno <= k <= n.end_lineno for k in marks)
                               for n in ast.walk(ast.parse(src)))


def make_unroll_transform(max_iter: int, kinds: tuple):
    """`src -> (new, edits, skipped)` over loop_unroll.unroll, limited to loops over `kinds` ("range", "tuple", "list")
    of at most `max_iter` items. loop_unroll keeps its own soundness rules and rewrites a loop only when it is shorter."""
    import loop_unroll as lu
    allowed = frozenset(kinds)

    def transform(src: str) -> tuple:
        r = lu.unroll(src, max_iter=max_iter, kinds=allowed)
        if r.applied and _keep_in_loop(src):
            return src, 0, {"keep": 1}              # a `# keep` inside any loop of the block leaves the block alone
        sk: dict = {}
        for lp in r.loops:
            if lp.skip and lp.skip != "kind_filtered":
                sk[lp.skip] = sk.get(lp.skip, 0) + 1
        for flag in ("parse_fail", "unsafe_text", "verify_fail", "fault"):
            if getattr(r, flag):
                sk[flag] = 1
        return r.text, r.applied, sk
    return transform


def assert_transform(src: str) -> tuple:
    """MEASURE ONLY. `assert False` raises AssertionError: it is not dead code, so no rewrite keeps the program's
    meaning. It is counted (`measured_assert_false`; constant-true asserts as `measured_assert_true`) and nothing changes."""
    f = t = 0
    for x in ast.walk(ast.parse(src)):
        if isinstance(x, ast.Assert):
            v = ce.truthiness(x.test)
            f, t = f + (v is False), t + (v is True)
    sk = {}
    if f:
        sk["measured_assert_false"] = f
    if t:
        sk["measured_assert_true"] = t
    return src, 0, sk
