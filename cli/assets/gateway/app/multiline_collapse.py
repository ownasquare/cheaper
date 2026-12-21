"""multiline_collapse: a multi-line or implicitly concatenated str literal becomes one single-line literal of the SAME value.

Spec (multi-line set, section 1): string literals whose internal newlines are only whitespace, rewritten as single-line
strings. Two source shapes qualify, and both are proved by VALUE, never by shape:

  * implicit concatenation across lines: `("abc "\n "def")` has the value 'abc def'; the line breaks between the pieces
    are not in the value, so the single literal 'abc def' is the same string and shorter.
  * a triple-quoted literal whose newlines are part of the value is rewritten with `\n` escapes (`repr`) and kept only
    when that text is shorter, which is only so for a few lines.

A rewrite is applied only when `ast.literal_eval` of the new text equals the old value with the same type, no comment sits
between the pieces, the result is shorter, and the literal is not a docstring, an f-string part or bytes. Everything else
(a literal whose escaped form is longer, a docstring, any f-string) is left alone. The enclosing parentheses are not removed.
"""
from __future__ import annotations

import ast
import io
import tokenize

import text_edit as te


def _has_comment(seg: str) -> bool:
    try:
        return any(t.type == tokenize.COMMENT for t in tokenize.generate_tokens(io.StringIO("(" + seg + ")").readline))
    except Exception:
        return True


def transform(src: str) -> tuple:
    tree = ast.parse(src)
    data = src.encode("utf-8")
    starts = te.line_starts(data)
    skip: set = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.JoinedStr):
            skip.update(id(x) for x in ast.walk(n))
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            b = n.body
            if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant):
                skip.add(id(b[0].value))
    skipped: dict = {}
    edits = []
    for n in ast.walk(tree):
        if not (isinstance(n, ast.Constant) and type(n.value) is str) or id(n) in skip:
            continue
        lo, hi = te.span(starts, n)
        seg = data[lo:hi].decode("utf-8")
        new = repr(n.value)
        if len(new) >= len(seg):
            continue
        if _has_comment(seg):
            skipped["comment_between"] = skipped.get("comment_between", 0) + 1
            continue
        try:
            ok = ast.literal_eval(new) == n.value and type(ast.literal_eval(new)) is str
        except Exception:
            ok = False
        if not ok:
            skipped["verify_failed"] = skipped.get("verify_failed", 0) + 1
            continue
        edits.append((lo, hi, new.encode("utf-8")))
    if not edits:
        return src, 0, skipped
    out, n_edits = te.apply_edits(data, edits, skipped)
    new_src = out.decode("utf-8")
    if ast.dump(ast.parse(new_src)) != ast.dump(tree):
        return src, 0, {"verify_failed": 1}
    return new_src, n_edits, skipped


# ---- the layer: one CodeLayer over `transform`, registered by its catalog row (see layer_catalog.py) ----
import code_layer as cl  # noqa: E402

LAYER = "multiline_collapse"
MIN_BLOCK_CHARS = 0
_layer = cl.CodeLayer(LAYER, transform, needles=('"', "'"), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
