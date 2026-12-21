"""paren_reduce: remove parentheses that do not change the program.

Spec (array-trunc set, section 6): "parse expressions and remove parentheses that do not change evaluation order under
standard precedence". The proof is the parser's, not a precedence table: a pair of grouping parentheses is removed ONLY
when the re-parsed text has an `ast.dump` identical to the original block's. An identical tree is an identical program,
so `(a + b) * c` keeps its pair (the tree differs) while `x = (a * b) + c` loses it (the tree is the same).

Candidates are found with `tokenize`: a `(` whose previous token is not a name, a number, a string or a closing bracket
(so calls, subscripts and `def f(...)` are never candidates; keywords such as `return`, `in`, `not`, `if` are fine).
All candidates are removed at once and the result is proved; when it fails the set is bisected, so a single bad pair
costs a few re-parses, capped at MAX_TRIES. A space is kept where deleting a parenthesis would glue two words together
(`return(x)` becomes `return x`); a pair that would need a space on BOTH sides saves nothing and is skipped. A pair that
holds a comment, or sits on a line marked `# keep|exact|symbolic|explicit|literal`, is left alone ("marked as needing
explicit parentheses"). Pure: the output depends only on the text.
Kill switch: CHEAPER_LAYER_PAREN_REDUCE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-paren-reduce.md.
"""
from __future__ import annotations

import ast
import io
import keyword
import re
import tokenize

import code_layer as cl

LAYER = "paren_reduce"
MIN_BLOCK_CHARS = 210                       # spec: 60 tokens, at 3.5 characters each
MAX_TRIES = 64
_MARK = re.compile(r"#.*\b(keep|exact|symbolic|explicit|literal)\b", re.I)
_SKIP = (tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.COMMENT)
_FS = tuple(getattr(tokenize, n) for n in ("FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END") if hasattr(tokenize, n))
_GLUE = re.compile(r"[A-Za-z0-9_'\"]")


def _line_starts(src: str) -> list:
    out, pos = [], 0
    for ln in re.findall(r"[^\n]*\n|[^\n]+", src):
        out.append(pos)
        pos += len(ln)
    return out


def _pairs(src: str) -> list:
    """`(pairs, comments)`: `(open_offset, close_offset, open_row, close_row)` of every grouping-parenthesis
    candidate, and `(offset, row, text)` of every comment."""
    starts = _line_starts(src)
    toks = [t for t in tokenize.generate_tokens(io.StringIO(src).readline) if t.type != tokenize.ENDMARKER]
    off = lambda p: starts[p[0] - 1] + p[1]
    stack, pairs, prev, depth_fs, comments = [], [], None, 0, []
    for t in toks:
        if _FS and t.type == _FS[0]:
            depth_fs += 1
        elif _FS and t.type == _FS[2]:
            depth_fs -= 1
        if t.type == tokenize.COMMENT:
            comments.append((off(t.start), t.start[0], t.string))
        if t.type == tokenize.OP and t.string in "([{" and t.string:
            grouping = (t.string == "(" and not depth_fs and (prev is None or not (
                (prev.type == tokenize.NAME and not keyword.iskeyword(prev.string)) or prev.type in (tokenize.NUMBER, tokenize.STRING)
                or prev.string in (")", "]", "}", "..."))))
            stack.append((t, grouping))
        elif t.type == tokenize.OP and t.string in ")]}" and stack:
            o, grouping = stack.pop()
            if grouping and t.string == ")":
                pairs.append((off(o.start), off(t.start), o.start[0], t.start[0]))
        if t.type not in _SKIP:
            prev = t
    return pairs, comments


def _clean(src: str, pairs: list, comments: list) -> list:
    """Candidates that hold no comment, sit on no marked line and would not need a space on both sides."""
    lines = src.split("\n")
    out = []
    for o, c, r1, r2 in pairs:
        if any(o < off < c for off, _, _ in comments):
            continue
        if any(_MARK.search(lines[r - 1]) for r in range(r1, r2 + 1)):
            continue
        glue_l = o > 0 and _GLUE.match(src[o - 1]) is not None
        glue_r = c + 1 < len(src) and _GLUE.match(src[c + 1]) is not None
        if not (glue_l and glue_r):
            out.append((o, c, " " if glue_l else "", " " if glue_r else ""))
    return out


def _apply(src: str, group: list) -> str:
    edits = []
    for o, c, sl, sr in group:
        edits += [(o, sl), (c, sr)]
    out, pos = [], 0
    for at, rep in sorted(edits):
        out += [src[pos:at], rep]
        pos = at + 1
    return "".join(out + [src[pos:]])


def transform(src: str) -> tuple:
    try:
        pairs, comments = _pairs(src)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        raise ValueError("tokenize")
    cands = _clean(src, pairs, comments)
    skipped = {"marked_or_comment": len(pairs) - len(cands)} if len(pairs) > len(cands) else {}
    if not cands:
        return src, 0, skipped
    want, accepted, tries = ast.dump(ast.parse(src)), [], [0]

    def ok(group: list) -> bool:
        try:
            return ast.dump(ast.parse(_apply(src, group))) == want
        except (SyntaxError, ValueError, RecursionError):
            return False

    def solve(group: list) -> None:
        if not group or tries[0] >= MAX_TRIES:
            return
        tries[0] += 1
        if ok(accepted + group):
            accepted.extend(group)
        elif len(group) > 1:
            solve(group[:len(group) // 2])
            solve(group[len(group) // 2:])
        else:
            skipped["verify_failed"] = skipped.get("verify_failed", 0) + 1

    solve(cands)
    return (_apply(src, accepted), len(accepted), skipped) if accepted else (src, 0, skipped)


_layer = cl.CodeLayer(LAYER, transform, needles=("(",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
