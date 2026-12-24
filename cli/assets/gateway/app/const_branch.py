"""const_branch: the exact-span edit machinery behind the constant-condition layer family.

A rule (see const_rules.py) looks at one statement or expression and, when a pure constant (const_eval) decides it,
returns a `Plan`. This module turns a Plan into an edit of the ORIGINAL TEXT and PROVES it before keeping it:

  * `inline`   replace a compound statement by ONE of its blocks (the taken branch), dedented to the statement's own
               indentation. Comment and blank lines inside that block travel with it; the header, the other
               branches and their comments are removed. Lines inside a multi-line string are never touched.
  * `elif`     `if <false>: A  elif c: B ...` becomes `if c: B ...` (the dead head and its block are cut).
  * `clause`   remove a trailing `else:` / `finally:` clause (the rest of the statement is untouched).
  * `delete`   remove a statement that can do nothing (becomes `pass` if it was the only statement of its block).
  * `span`     replace an expression's exact source span (ternary flattening).

PROOF OBLIGATIONS, in order. (1) The dropped nodes pass const_scope.dead_region_ok. (2) The edit is built from the
original lines, never from `ast.unparse`. (3) The edited text is re-parsed, and its tree must equal (`same_tree`, what `ast.dump` compares)
the original tree with the SAME change made to the tree (the expected tree); any difference, any SyntaxError, any
fault leaves the statement alone and is counted as a skip. (4) The loop re-parses the whole block after every edit,
so nested constructs are handled one level at a time and the result is always Python. Anything unprovable stays.

Pure: the output depends only on the text. Comments in a DROPPED branch are lost with it; comments inside the TAKEN
branch are kept. A one-line body (`if 1: x = 1`) is left alone (`inline_body`): the edit machinery is line based.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import const_scope as cs

MAX_EDITS = 40
_LINES = re.compile(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+")
_CLAUSE = {"orelse": re.compile(r"[ \t]*else[ \t]*:"), "finalbody": re.compile(r"[ \t]*finally[ \t]*:")}
_SCOPE_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


class Skip(Exception):
    """A candidate that must stay as it is; the message is the counted reason."""


def split_lines(src: str) -> list:
    return _LINES.findall(src)


def char_col(line: str, byte_col: int) -> int:
    """ast columns are UTF-8 byte offsets; text columns are characters."""
    return len(line.encode("utf-8")[:byte_col].decode("utf-8", "ignore"))


def indent_of(line: str) -> str:
    return line[:len(line) - len(line.lstrip(" \t\f"))]


def first_line(stmt: ast.AST) -> int:
    decos = getattr(stmt, "decorator_list", None) or []
    return min([stmt.lineno] + [d.lineno for d in decos])


@dataclass
class Plan:
    kind: str                       # inline | elif | clause | delete | text
    stmt: ast.AST
    lst: list                       # the statement list that holds stmt
    idx: int
    owner: ast.AST                  # the node that owns that list (Module, def, if, ...)
    scopes: list                    # enclosing scope nodes, outermost first (Module first)
    taken: list = field(default_factory=list)   # inline / elif: the statements that replace stmt
    dead: list = field(default_factory=list)    # nodes dropped
    attr: str = ""                  # clause: "orelse" | "finalbody"
    prev_end: int = 0               # clause: last line of whatever precedes the clause
    text: list = field(default_factory=list)    # text: the replacement lines (taken holds the expected nodes)


@dataclass
class Site:
    node: ast.AST
    lst: list
    idx: int
    owner: ast.AST
    scopes: list
    lines: list
    tree: ast.Module

    def is_elif(self, n: ast.AST) -> bool:
        if not isinstance(n, ast.If) or not self.lines:
            return False
        line = self.lines[n.lineno - 1]
        return line[char_col(line, n.col_offset):].startswith("elif")

    def plan(self, kind: str, **kw) -> Plan:
        return Plan(kind, self.node, self.lst, self.idx, self.owner, self.scopes, **kw)


def iter_sites(tree: ast.Module, lines: list):
    """Every statement, outer first, in source order, with its list, owner and scopes."""
    def rec(lst, scopes, owner):
        for i, n in enumerate(lst):
            yield Site(n, lst, i, owner, scopes, lines, tree)
            sc = scopes + [n] if isinstance(n, _SCOPE_NODES) else scopes
            for attr in ("body", "orelse", "finalbody"):
                v = getattr(n, attr, None)
                if isinstance(v, list) and v and isinstance(v[0], ast.stmt):
                    yield from rec(v, sc, n)
            for h in getattr(n, "handlers", None) or []:
                yield from rec(h.body, sc, h)
            for c in getattr(n, "cases", None) or []:
                yield from rec(c.body, sc, c)
    yield from rec(tree.body, [tree], tree)


def _protected(nodes: list) -> dict:
    """Lines that continue a multi-line string: re-indenting them would change the string's value."""
    out: dict = {}
    for root in nodes:
        for n in ast.walk(root):
            if isinstance(n, (ast.Constant, ast.JoinedStr)) and (n.end_lineno or 0) > n.lineno:
                if isinstance(n, ast.JoinedStr) or isinstance(n.value, (str, bytes)):
                    for ln in range(n.lineno + 1, n.end_lineno + 1):
                        out[ln] = True
    return out


def _region_start(lines: list, first: int) -> int:
    """First line of a block: the comment and blank lines directly above its first statement belong to it."""
    ln = first - 1
    while ln >= 1:
        s = lines[ln - 1].strip()
        if s == "" or s.startswith("#"):
            ln -= 1
        else:
            break
    return ln + 1


def _build_inline(plan: Plan, lines: list) -> list:
    stmt, taken = plan.stmt, plan.taken
    s_line = lines[stmt.lineno - 1]
    p = indent_of(s_line)
    if char_col(s_line, stmt.col_offset) != len(p):
        raise Skip("inline_stmt")
    f = first_line(taken[0])
    q = indent_of(lines[f - 1])
    if not getattr(taken[0], "decorator_list", None) and char_col(lines[f - 1], taken[0].col_offset) != len(q):
        raise Skip("inline_body")                 # `if 1: x = 1` : a body on the header line
    a, b = _region_start(lines, f), taken[-1].end_lineno
    if a <= stmt.lineno or not q:
        raise Skip("inline_body")
    prot = _protected(taken)
    out = []
    for ln in range(a, b + 1):
        t = lines[ln - 1]
        out.append(t if ln in prot or not t.startswith(q) else p + t[len(q):])
    return lines[:stmt.lineno - 1] + out + lines[stmt.end_lineno:]


def _build_elif(plan: Plan, lines: list) -> list:
    stmt, el = plan.stmt, plan.taken[0]
    ln = lines[el.lineno - 1]
    c = char_col(ln, el.col_offset)
    if not ln[c:].startswith("elif") or el.lineno <= stmt.lineno:
        raise Skip("elif_shape")
    return lines[:stmt.lineno - 1] + [ln[:c] + "if" + ln[c + 4:]] + lines[el.lineno:]


def _build_clause(plan: Plan, lines: list) -> list:
    first = getattr(plan.stmt, plan.attr)[0]
    rx = _CLAUSE[plan.attr]
    for ln in range(plan.prev_end + 1, first_line(first) + 1):
        if rx.match(lines[ln - 1]):
            return lines[:ln - 1] + lines[plan.stmt.end_lineno:]
    raise Skip("clause_not_found")


def _sole(plan: Plan) -> bool:
    return len(plan.lst) == 1 and not isinstance(plan.owner, ast.Module)


def _build_delete(plan: Plan, lines: list) -> list:
    stmt = plan.stmt
    ln = lines[stmt.lineno - 1]
    p = indent_of(ln)
    if char_col(ln, stmt.col_offset) != len(p):
        raise Skip("inline_stmt")
    eol = "\r\n" if lines[stmt.end_lineno - 1].endswith("\r\n") else "\n"
    return lines[:stmt.lineno - 1] + ([p + "pass" + eol] if _sole(plan) else []) + lines[stmt.end_lineno:]


def _build_text(plan: Plan, lines: list) -> list:
    stmt = plan.stmt
    ln = lines[stmt.lineno - 1]
    if char_col(ln, stmt.col_offset) != len(indent_of(ln)):
        raise Skip("inline_stmt")
    return lines[:stmt.lineno - 1] + plan.text + lines[stmt.end_lineno:]


_BUILD = {"text": _build_text, "inline": _build_inline, "elif": _build_elif, "clause": _build_clause, "delete": _build_delete}


def _splice(lst: list, i: int, repl: list) -> Callable:
    old, n = lst[i:i + 1], len(repl)
    lst[i:i + 1] = repl

    def undo() -> None:
        lst[i:i + n] = old
    return undo


def _mutate(plan: Plan) -> Callable:
    """Make the same change to the TREE that the text edit makes to the text; returns the undo."""
    if plan.kind in ("inline", "elif", "text"):
        return _splice(plan.lst, plan.idx, plan.taken)
    if plan.kind == "delete":
        return _splice(plan.lst, plan.idx, [ast.Pass()] if _sole(plan) else [])
    old = getattr(plan.stmt, plan.attr)
    setattr(plan.stmt, plan.attr, [])

    def undo() -> None:
        setattr(plan.stmt, plan.attr, old)
    return undo


def same_tree(a: Any, b: Any) -> bool:
    """`ast.dump(a) == ast.dump(b)` without building either string, which was most of the cost of the proof.
    Positions are ignored; a constant's type counts (1, 1.0 and True differ, as do 0.0 and -0.0)."""
    stack = [(a, b)]
    while stack:
        x, y = stack.pop()
        kind = type(x)
        if kind is not type(y):
            return False
        if isinstance(x, ast.AST):
            for name in x._fields:
                stack.append((getattr(x, name, None), getattr(y, name, None)))
        elif kind is list or kind is tuple:
            if len(x) != len(y):
                return False
            stack.extend(zip(x, y))
        elif kind is str or kind is int:
            if x != y:
                return False
        elif repr(x) != repr(y):
            return False
    return True


def attempt(plan: Plan, lines: list, tree: ast.Module, proof: Optional[list] = None) -> str:
    """The edited text for one plan, proved, or a Skip with the reason. `proof` receives the edited text's tree."""
    why = cs.dead_region_ok(plan.dead, plan.scopes)
    if why:
        raise Skip(why)
    new = "".join(_BUILD[plan.kind](plan, lines))
    try:
        got = ast.parse(new)
    except (SyntaxError, ValueError):
        raise Skip("verify_failed")
    undo = _mutate(plan)
    try:
        same = same_tree(got, tree)
    finally:
        undo()
    if not same:
        raise Skip("verify_failed")
    if proof is not None:
        proof.append(got)
    return new


def _count(skipped: dict, reason: str) -> None:
    skipped[reason] = skipped.get(reason, 0) + 1


def make_transform(rule: Callable) -> Callable:
    """`rule(site) -> Plan | reason str | None` becomes the engine transform `src -> (new, edits, skipped)`.

    A rule with a `batch_node` attribute (the statement type it rewrites) takes the batched path below; it gives the
    same result as this one-edit-per-parse loop."""
    def transform(src: str, tree: Optional[ast.Module] = None) -> tuple:
        """`tree`, when the caller already parsed `src`, is used (and edited) instead of parsing it again."""
        cur, edits, skipped = src, 0, {}
        for _ in range(MAX_EDITS + 1):
            tree, lines = tree or ast.parse(cur), split_lines(cur)
            skipped, hit, proof = {}, None, []
            for site in iter_sites(tree, lines):
                try:
                    plan = rule(site)
                    if plan is None:
                        continue
                    if isinstance(plan, str):
                        _count(skipped, plan)
                        continue
                    hit = attempt(plan, lines, tree, proof)
                    break
                except Skip as e:
                    _count(skipped, str(e))
                except (SyntaxError, ValueError, RecursionError):
                    raise
                except Exception:
                    _count(skipped, "error")
            if hit is None or edits >= MAX_EDITS:
                break
            cur, edits, tree = hit, edits + 1, proof[0]      # the proof already parsed this text
        return cur, edits, skipped
    node_type = getattr(rule, "batch_node", None)
    return transform if node_type is None else _batched(rule, node_type, transform)


def _batched(rule: Callable, node_type: type, one_at_a_time: Callable) -> Callable:
    """Several edits per parse, proved together, for a rule whose answer for a statement reads only that statement.
    `dead_region_ok` is the one test that reads other code, and it runs on the tree as already edited.

    A pass ends early, so the next parse rescans from the top as the one-edit loop does, when the edited statement
    held another candidate (it must be handled before later siblings), or when an earlier candidate was refused for
    `scope_effect` (removing code can unblock it). If the combined proof fails, the whole block is redone one edit at
    a time."""
    def transform(src: str, tree: Optional[ast.Module] = None) -> tuple:
        """`tree`, when the caller already parsed `src`, is used (and edited) instead of parsing it again."""
        cur, edits, skipped, proven = src, 0, {}, tree
        for _ in range(MAX_EDITS + 1):
            tree, lines = proven or ast.parse(cur), split_lines(cur)     # the proof already parsed this text
            skipped, pieces, blocked = {}, [], False
            room = MAX_EDITS - edits
            for site in list(iter_sites(tree, lines)):
                try:
                    plan = rule(site)
                    if plan is None:
                        continue
                    if isinstance(plan, str):
                        _count(skipped, plan)
                        continue
                    if not room:                  # at the cap: only find where the one-edit loop would stop
                        attempt(plan, lines, tree)
                        break
                    if plan.kind not in ("inline", "delete"):
                        return one_at_a_time(src)
                    stmt = plan.stmt
                    plan.idx = next(i for i, n in enumerate(plan.lst) if n is stmt)     # earlier edits moved it
                    why = cs.dead_region_ok(plan.dead, plan.scopes)
                    if why:
                        raise Skip(why)
                    nested = any(n is not stmt and isinstance(n, node_type) for n in ast.walk(stmt))
                    out = _BUILD[plan.kind](plan, lines)
                    tail = len(lines) - stmt.end_lineno
                    pieces.append((stmt.lineno - 1, stmt.end_lineno, out[stmt.lineno - 1:len(out) - tail]))
                    _mutate(plan)
                    if nested or blocked or len(pieces) == room:
                        break
                except Skip as e:
                    _count(skipped, str(e))
                    blocked = blocked or str(e) == "scope_effect"
                except (SyntaxError, ValueError, RecursionError):
                    raise
                except Exception:
                    _count(skipped, "error")
                    blocked = True
            if not pieces:
                break
            for a, b, repl in reversed(pieces):
                lines[a:b] = repl
            new = "".join(lines)
            try:
                proven = ast.parse(new)
            except (SyntaxError, ValueError):
                proven = None
            if proven is None or not same_tree(proven, tree):
                return one_at_a_time(src)
            cur, edits = new, edits + len(pieces)
        return cur, edits, skipped
    return transform


def parent_map(tree: ast.AST) -> dict:
    pm: dict = {}
    for p in ast.walk(tree):
        for name, val in ast.iter_fields(p):
            if isinstance(val, list):
                for i, c in enumerate(val):
                    if isinstance(c, ast.AST):
                        pm[id(c)] = (p, name, i)
            elif isinstance(val, ast.AST):
                pm[id(val)] = (p, name, None)
    return pm


def _offsets(lines: list) -> list:
    out, acc = [], 0
    for ln in lines:
        out.append(acc)
        acc += len(ln)
    return out


def span(lines: list, offs: list, node: ast.AST) -> tuple:
    a = offs[node.lineno - 1] + char_col(lines[node.lineno - 1], node.col_offset)
    b = offs[node.end_lineno - 1] + char_col(lines[node.end_lineno - 1], node.end_col_offset)
    return a, b


def span_edit(cur: str, lines: list, tree: ast.AST, pm: dict, target: ast.AST, repl: ast.AST) -> str:
    """Replace `target`'s source span by `repl`'s own text (bare, else parenthesised), proved against the tree."""
    offs = _offsets(lines)
    (a, b), (c, d) = span(lines, offs, target), span(lines, offs, repl)
    parent, name, i = pm[id(target)]
    old = getattr(parent, name)
    if i is None:
        setattr(parent, name, repl)
    else:
        old[i] = repl
    try:
        want = ast.dump(tree)
    finally:
        if i is None:
            setattr(parent, name, old)
        else:
            old[i] = target
    seg = cur[c:d]
    for text in (seg, "(" + seg + ")"):
        new = cur[:a] + text + cur[b:]
        try:
            if ast.dump(ast.parse(new)) == want:
                return new
        except (SyntaxError, ValueError):
            pass
    raise Skip("verify_failed")


def make_expr_transform(finder: Callable) -> Callable:
    """`finder(tree) -> iterator of (target, replacement)` expression pairs; one edit per pass, proved."""
    def transform(src: str) -> tuple:
        cur, edits, skipped = src, 0, {}
        for _ in range(MAX_EDITS + 1):
            tree, lines = ast.parse(cur), split_lines(cur)
            pm, skipped, hit = parent_map(tree), {}, None
            for target, repl in finder(tree):
                try:
                    hit = span_edit(cur, lines, tree, pm, target, repl)
                    break
                except Skip as e:
                    _count(skipped, str(e))
                except (SyntaxError, ValueError, RecursionError):
                    raise
                except Exception:
                    _count(skipped, "error")
            if hit is None or edits >= MAX_EDITS:
                break
            cur, edits = hit, edits + 1
        return cur, edits, skipped
    return transform
