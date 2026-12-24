"""expr_stmt: statement-run rewrites for incr_collapse and tuple_expand, proved like every other edit here.

A rule gets a `const_branch.Site` and returns `(count, text)` (replace `count` consecutive statements starting at the site
by `text`), a short skip reason, or None. The edit replaces exactly the span from the first statement's start to the last
statement's end; the text between the statements may hold only whitespace and `;` (a comment or continuation skips the
run). The result is re-parsed and its `ast.dump` must equal the dump of the original tree with the same statements
swapped for the parsed replacement; any difference leaves the code alone (`verify_failed`).

incr_collapse: THREE or more consecutive `n += <int>` / `n -= <int>` on one Name collapse to one statement, but ONLY
when the statement right before the run is `n = <int literal>`: then `n` is an exact int and integer addition is
associative. For an unknown `n` (a float rounds differently, an object's `__iadd__` may run code) it is NOT sound, so
it never fires there.

tuple_expand: `a, b, c = 1, 2, 3` (up to 4 constant elements, plain Name targets) becomes `a=1;b=2;c=3`. The right side
is a pure constant, so sequential assignment cannot read a name an earlier one set.
"""

from __future__ import annotations

import ast
import re
from typing import Callable, Optional

import const_branch as cb
import const_eval as ce
import expr_edit as ee
import expr_util as ut

MIN_RUN = 3                                       # spec: under three increments is skipped
MAX_TUPLE = 4                                     # spec: default threshold, larger is skipped
_GAP = re.compile(r"[ \t\r\n;]*\Z")


def _attempt(cur: str, lines: list, tree: ast.Module, site, count: int, text: str) -> str:
    stmts = site.lst[site.idx:site.idx + count]
    offs = cb._offsets(lines)
    a = offs[stmts[0].lineno - 1] + cb.char_col(lines[stmts[0].lineno - 1], stmts[0].col_offset)
    last = stmts[-1]
    b = offs[last.end_lineno - 1] + cb.char_col(lines[last.end_lineno - 1], last.end_col_offset)
    for x, y in zip(stmts, stmts[1:]):
        gap = cur[offs[x.end_lineno - 1] + cb.char_col(lines[x.end_lineno - 1], x.end_col_offset):
                  offs[y.lineno - 1] + cb.char_col(lines[y.lineno - 1], y.col_offset)]
        if not _GAP.match(gap):
            raise cb.Skip("gap")
    if "#" in cur[a:b] or len(text) >= b - a:
        raise cb.Skip("comment" if "#" in cur[a:b] else "no_gain")
    new = cur[:a] + text + cur[b:]
    repl = ast.parse(text).body
    old = site.lst[site.idx:site.idx + count]
    site.lst[site.idx:site.idx + count] = repl
    try:
        want = ast.dump(tree)
    finally:
        site.lst[site.idx:site.idx + len(repl)] = old
    try:
        got = ast.dump(ast.parse(new))
    except (SyntaxError, ValueError):
        raise cb.Skip("verify_failed")
    if got != want:
        raise cb.Skip("verify_failed")
    return new


def make_transform(rule: Callable) -> Callable:
    def transform(src: str) -> tuple:
        cur, edits, skipped = src, 0, {}
        for _ in range(ee.MAX_EDITS):
            tree, lines = ast.parse(cur), cb.split_lines(cur)
            skipped, hit = {}, None
            for site in cb.iter_sites(tree, lines):
                try:
                    r = rule(site)
                    if isinstance(r, str):
                        ee._count(skipped, r)
                    elif r is not None:
                        hit = _attempt(cur, lines, tree, site, *r)
                        break
                except cb.Skip as e:
                    ee._count(skipped, str(e))
            if hit is None:
                break
            cur, edits = hit, edits + 1
        return cur, edits, skipped
    return transform


def _int_value(node: ast.AST) -> Optional[int]:
    v = ce.evaluate(node)
    return v if type(v) is int else None


def _step(st: ast.AST, name: str) -> Optional[int]:
    """The signed int a statement `name += k` / `name -= k` adds, else None."""
    if (isinstance(st, ast.AugAssign) and isinstance(st.target, ast.Name) and st.target.id == name
            and isinstance(st.op, (ast.Add, ast.Sub))):
        k = _int_value(st.value)
        if k is not None:
            return k if isinstance(st.op, ast.Add) else -k
    return None


def incr_rule(site):
    lst, i = site.lst, site.idx
    st = lst[i]
    if not (isinstance(st, ast.AugAssign) and isinstance(st.target, ast.Name)) or i == 0:
        return None
    name, prev = st.target.id, lst[i - 1]
    if _step(st, name) is None or _step(prev, name) is not None:
        return None
    if not (isinstance(prev, ast.Assign) and len(prev.targets) == 1 and isinstance(prev.targets[0], ast.Name)
            and prev.targets[0].id == name and _int_value(prev.value) is not None):
        return "int_unproven"
    run = 1
    while i + run < len(lst) and _step(lst[i + run], name) is not None:
        run += 1
    if run < MIN_RUN:
        return "short_run"
    total = sum(_step(x, name) for x in lst[i:i + run])
    if total == 0:
        return "zero_sum"
    return run, "%s %s= %d" % (name, "+" if total > 0 else "-", abs(total))


def tuple_rule(site):
    st = site.lst[site.idx]
    if not (isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], (ast.Tuple, ast.List))):
        return None
    names, v = st.targets[0].elts, st.value
    if not all(isinstance(x, ast.Name) for x in names) or len(names) < 2:
        return "target_shape"
    if len(names) > MAX_TUPLE:
        return "larger"
    vals = ([ce.evaluate(e) for e in v.elts] if isinstance(v, (ast.Tuple, ast.List))
            else list(v.value) if isinstance(v, ast.Constant) and type(v.value) is str else None)
    if vals is None or len(vals) != len(names) or any(x is ce.UNKNOWN for x in vals):
        return None
    texts = [ut.lit(x) for x in vals]
    if any(t is None for t in texts):
        return None
    return 1, ";".join("%s=%s" % (n.id, t) for n, t in zip(names, texts))
