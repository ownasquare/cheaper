"""text_norm: the token-based mechanism behind ws_norm and comment_strip.

Both layers are NOT tied to `ast` rewriting: they work on the LINES of a python-tagged fence, using `tokenize` to know
which lines are inside a string literal (never touched) and where each comment really is (never a regex, so a `#` inside
a string is never read as a comment). Both return `(new_src, edits, skipped)` like every CodeLayer transform.

SCOPE: python-tagged fences only, the same fence reader as every other code layer. Other fenced languages and prose are
left alone: a `#` is a comment in python and a heading, a color or a shell word elsewhere, so reading every language
would need a per-language lexer and is not shipped. This is the safe default and it is stated in both docs.

PROOF: after the edit the block is parsed and `ast.dump` of the result must equal `ast.dump` of the input, so a rewrite
that changed any string, name or structure is refused (skipped: `verify_failed`). A block with the marker
`# literal` or `# exact` anywhere is skipped whole (ws_norm); comment_strip keeps any comment holding keep or essential.
"""
from __future__ import annotations

import ast
import io
import re
import tokenize

import text_edit as te

_LITERAL = re.compile(r"#[^\n]*\b(literal|exact)\b", re.I)
_KEEP = re.compile(r"\b(keep|essential)\b|^#!|coding[:=]|type:|noqa|pragma|fmt:|pylint|pyright|mypy|ruff|isort", re.I)
_FSTART = getattr(tokenize, "FSTRING_START", None)
_FEND = getattr(tokenize, "FSTRING_END", None)


def _string_lines(src: str) -> set:
    """1-based line numbers whose line break lies INSIDE a string literal (their trailing text is string content)."""
    inside, stack = set(), []
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type == tokenize.STRING and t.end[0] > t.start[0]:
            inside.update(range(t.start[0], t.end[0]))
        elif _FSTART is not None and t.type == _FSTART:
            stack.append(t.start[0])
        elif _FEND is not None and t.type == _FEND and stack:
            inside.update(range(stack.pop(), t.end[0]))
    return inside


def _same_tree(a: str, b: str) -> bool:
    return ast.dump(ast.parse(a)) == ast.dump(ast.parse(b))


def ws_transform(src: str) -> tuple:
    """Collapse runs of blank lines to one and strip trailing blanks, outside string literals."""
    skipped: dict = {}
    if _LITERAL.search(src):
        return src, 0, {"marked_literal": 1}
    inside = _string_lines(src)
    out, edits, prev_blank = [], 0, False
    all_lines = src.split("\n")
    for i, line in enumerate(all_lines, 1):
        if i in inside:
            out.append(line)
            prev_blank = False
            continue
        cr = "\r" if line.endswith("\r") else ""
        body = line[:-1] if cr else line
        clean = body.rstrip(" \t") + cr
        blank = not body.strip()
        if blank and prev_blank and i != len(all_lines):
            edits += 1
            continue
        if clean != line:
            edits += 1
        out.append(clean)
        prev_blank = blank
    new = "\n".join(out)
    if new != src and not _same_tree(src, new):
        return src, 0, {"verify_failed": 1}
    return new, edits, skipped


def comment_transform(src: str) -> tuple:
    """Remove python `#` comments found by `tokenize`; keep one holding keep, essential, a shebang or a tool pragma."""
    skipped: dict = {}
    lines = src.split("\n")
    drop, trim, kept = set(), {}, 0
    for t in tokenize.generate_tokens(io.StringIO(src).readline):
        if t.type != tokenize.COMMENT:
            continue
        if _KEEP.search(t.string):
            kept += 1
            continue
        row, col = t.start
        line = lines[row - 1]
        if not line[:col].strip():
            drop.add(row)                                   # a whole-line comment: the line goes
        else:
            trim[row] = line[:col].rstrip(" \t") + line[t.end[1]:]
    if kept:
        skipped["kept_marker"] = kept
    if not drop and not trim:
        return src, 0, skipped
    out = [trim.get(i, ln) for i, ln in enumerate(lines, 1) if i not in drop]
    new = "\n".join(out)
    if not _same_tree(src, new):
        return src, 0, {"verify_failed": 1}
    return new, len(drop) + len(trim), skipped
