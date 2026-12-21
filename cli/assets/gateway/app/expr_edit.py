"""expr_edit: proved exact-span expression edits, the shared mechanism of the expression-folding layers.

A rule (see expr_rules_*.py) is a `finder(ctx)` that yields `Cand(target_node, replacement_text)` pairs. This module
turns them into an edit of the ORIGINAL TEXT and PROVES it before keeping it:

  * the target's exact source span is replaced (bare, else parenthesised); `ast` supplies positions only and the
    source is never re-rendered with `ast.unparse`;
  * the edited block is re-parsed and its `ast.dump` must equal the dump of the original tree with the SAME swap made
    in the tree (the expected tree). Any difference, SyntaxError or fault leaves the code alone (`verify_failed`);
  * a candidate must be strictly shorter, may not hold a `#` (a comment would be lost), may not sit inside an f-string
    (positions there are unreliable before Python 3.12) and may not sit on a line marked `# keep|exact|symbolic|
    explicit|literal` (the spec's "marked as needing the original form").

The expected-tree compare proves the TEXT says what the finder meant; that the finder's value equals the original's
value is the finder's own obligation (a pure-constant evaluation by Python itself, see const_eval.py), stated in each
rule. Pure: the output depends only on the text. One call folds nested opportunities in passes (at most MAX_EDITS).
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from typing import Callable, Optional

import const_branch as cb

MAX_EDITS = 40
_MARK = re.compile(r"#.*\b(keep|exact|symbolic|explicit|literal)\b", re.I)


@dataclass
class Cand:
    target: ast.AST
    text: str
    check: Optional[Callable] = None        # check(parsed replacement node) -> bool, for structural rewrites


class Ctx:
    def __init__(self, src: str) -> None:
        self.src, self.tree = src, ast.parse(src)
        self.lines = cb.split_lines(src)
        self.offs = cb._offsets(self.lines)
        self.pm = cb.parent_map(self.tree)
        self.fs = {id(x) for j in ast.walk(self.tree) if isinstance(j, ast.JoinedStr)
                   for x in ast.walk(j) if x is not j}

    def span(self, node: ast.AST) -> tuple:
        return cb.span(self.lines, self.offs, node)

    def text(self, node: ast.AST) -> str:
        a, b = self.span(node)
        return self.src[a:b]

    def in_fstring(self, node: ast.AST) -> bool:
        return id(node) in self.fs

    def marked(self, node: ast.AST) -> bool:
        return any(_MARK.search(self.lines[i - 1]) for i in range(node.lineno, node.end_lineno + 1))


def _count(skipped: dict, why: str) -> None:
    skipped[why] = skipped.get(why, 0) + 1


def _expect(tree: ast.AST, pm: dict, items: list) -> str:
    """The dump of `tree` with every target swapped for its replacement node (the tree is restored)."""
    undo = []
    try:
        for target, repl in items:
            parent, name, i = pm[id(target)]
            if i is None:
                undo.append((parent, name, None, getattr(parent, name)))
                setattr(parent, name, repl)
            else:
                lst = getattr(parent, name)
                undo.append((parent, name, i, lst[i]))
                lst[i] = repl
        return ast.dump(tree)
    finally:
        for parent, name, i, old in reversed(undo):
            if i is None:
                setattr(parent, name, old)
            else:
                getattr(parent, name)[i] = old


def _proved(ctx: Ctx, picks: list) -> Optional[str]:
    """The edited text for `[(cand, text)]` when its re-parse equals the expected tree, else None."""
    items, spans = [], []
    for c, t in picks:
        try:
            node = ast.parse(t, mode="eval").body
        except (SyntaxError, ValueError, RecursionError):
            return None
        if c.check is not None and not c.check(node):
            return None
        items.append((c.target, node))
        spans.append((*ctx.span(c.target), t))
    out, pos = [], 0
    for a, b, t in sorted(spans):
        out += [ctx.src[pos:a], t]
        pos = b
    new = "".join(out + [ctx.src[pos:]])
    try:
        return new if ast.dump(ast.parse(new)) == _expect(ctx.tree, ctx.pm, items) else None
    except (SyntaxError, ValueError, RecursionError):
        return None


def _filter(ctx: Ctx, cands, skipped: dict) -> list:
    out = []
    for c in cands:
        a, b = ctx.span(c.target)
        if ctx.in_fstring(c.target):
            _count(skipped, "fstring")
        elif "#" in ctx.src[a:b]:
            _count(skipped, "comment")
        elif ctx.marked(c.target):
            _count(skipped, "marked")
        elif len(c.text) >= b - a:
            _count(skipped, "no_gain")
        else:
            out.append((a, -b, c))
    out.sort(key=lambda x: (x[0], x[1]))
    return [c for _, _, c in out]


def _greedy(ctx: Ctx, cands: list) -> list:
    out, end = [], -1
    for c in cands:
        a, b = ctx.span(c.target)
        if a >= end:
            out.append(c)
            end = b
    return out


def _prove(ctx: Ctx, cands: list, skipped: dict) -> Optional[tuple]:
    """`(new_text, edits)` for the largest provable set, or None. All outermost first, else one at a time."""
    top = _greedy(ctx, cands)
    new = _proved(ctx, [(c, c.text) for c in top])
    if new is not None:
        return new, len(top)
    ok, end = [], -1
    for c in cands:
        a, b = ctx.span(c.target)
        if a < end:
            continue
        for t in (c.text, "(" + c.text + ")"):
            if len(t) < b - a and _proved(ctx, [(c, t)]) is not None:
                ok.append((c, t))
                end = b
                break
        else:
            _count(skipped, "verify_failed")
    if not ok:
        return None
    new = _proved(ctx, ok)
    if new is not None:
        return new, len(ok)
    new = _proved(ctx, ok[:1])
    return (new, 1) if new is not None else None


def make_transform(finder: Callable) -> Callable:
    """`finder(ctx) -> iterator of Cand` becomes the engine transform `src -> (new, edits, skipped)`."""
    def transform(src: str) -> tuple:
        cur, edits, skipped = src, 0, {}
        for _ in range(MAX_EDITS):
            ctx, skipped = Ctx(cur), {}
            cands = _filter(ctx, finder(ctx), skipped)
            hit = _prove(ctx, cands, skipped) if cands else None
            if hit is None:
                break
            cur, edits = hit[0], edits + hit[1]
        return cur, edits, skipped
    return transform
