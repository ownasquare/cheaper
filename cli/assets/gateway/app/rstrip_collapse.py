"""rstrip_collapse: local repeated string-rstrip collapsing (spec rstrip set, section 1).

A thin layer: the fold is `chain_fold.make_transform("rstrip")`, run by the shared engine `code_layer.CodeLayer`.
Chains shorter than three links are never touched (spec 1.3). Links with different arguments are never merged:
`'xabb'.rstrip('a').rstrip('b')` is 'xa' while `.rstrip('ab')` is 'x'.
This module adds fail-closed guards in front of the shared fold, each leaving the whole block as it was:
  keep            a `# keep` comment on a rstrip chain's own lines, or in the comment block directly above its
                  statement, marks that code as needing its original form.
  comment         the fold would drop a comment (a folded literal chain can span lines).
  fstring         the fold would edit an f-string: `f"{x=}"` prints its own source.
  request_budget  one request scans at most MAX_REQUEST_CHARS of text holding `.rstrip`, with at most
                  MAX_REQUEST_CALLS `.rstrip` uses in it (spec section 8; each chain is verified by a parse).
Kill switch: CHEAPER_LAYER_RSTRIP_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-rstrip-collapse.md.
"""
from __future__ import annotations

import ast
import io
import re
import threading
import tokenize

import chain_fold as cf
import code_layer as cl

LAYER = "rstrip_collapse"
MIN_BLOCK_CHARS = 0
# Spec section 8 (p95 added under 200 ms). Counted in request order, so a turn's earlier blocks always get the
# same decision and the provider's cached prefix holds.
MAX_REQUEST_CHARS = 100_000
MAX_REQUEST_CALLS = 1_200
_FSTRING = re.compile(r"""[fF][rR]?['"]""")            # cheap precheck: may over-match, never under-matches
_KEEP = re.compile(r"#\s*keep\b", re.I)
_fold = cf.make_transform("rstrip")


def _comments(src: str) -> list:
    return [(t.start[0], t.string) for t in tokenize.generate_tokens(io.StringIO(src).readline)
            if t.type == tokenize.COMMENT]


def _fstrings(src: str) -> list:
    return sorted(ast.dump(n) for n in ast.walk(ast.parse(src)) if isinstance(n, ast.JoinedStr))


def _marked_keep(src: str, comments: list) -> bool:
    """True when a `# keep` sits on the lines of the statement that calls `.rstrip`, or on the comment lines
    directly above it. When that statement is a compound one, its whole body counts (fail closed)."""
    marked = {line for line, text in comments if _KEEP.search(text)}
    if not marked:
        return False
    innermost: dict = {}
    for stmt in ast.walk(ast.parse(src)):               # breadth first: an inner statement overwrites its parent
        if isinstance(stmt, ast.stmt):
            for node in ast.iter_child_nodes(stmt):
                if not isinstance(node, ast.stmt):
                    for sub in ast.walk(node):
                        if isinstance(sub, ast.Attribute) and sub.attr == "rstrip":
                            innermost[id(sub)] = stmt
    lines = src.splitlines()
    for stmt in {id(s): s for s in innermost.values()}.values():
        above = stmt.lineno - 1
        while above >= 1 and lines[above - 1].lstrip().startswith("#"):
            above -= 1
        if any(above < line <= stmt.end_lineno for line in marked):
            return True
    return False


def _transform(src: str) -> tuple:
    new, edits, skipped = _fold(src)
    if not edits:
        return new, edits, skipped
    if "#" in src:
        before = _comments(src)
        if _marked_keep(src, before):
            return src, 0, {**skipped, "keep": 1}
        if sorted(t for _, t in before) != sorted(t for _, t in _comments(new)):
            return src, 0, {**skipped, "comment": 1}
    strings = _fstrings(src) if _FSTRING.search(src) else []
    if strings and strings != _fstrings(new):
        return src, 0, {**skipped, "fstring": 1}
    return new, edits, skipped


class _Layer(cl.CodeLayer):
    """The shared engine plus the per-request scan budget. A direct `process_text` call has no request, so no
    budget."""

    _request = threading.local()

    def process_body(self, body):
        self._request.used = (0, 0)
        try:
            return super().process_body(body)
        finally:
            self._request.used = None

    def process_text(self, text):
        used = getattr(self._request, "used", None)
        if used is not None and isinstance(text, str) and ".rstrip" in text:
            chars, calls = used[0] + len(text), used[1] + text.count(".rstrip")
            if chars > MAX_REQUEST_CHARS or calls > MAX_REQUEST_CALLS:
                return cl.Result(text, False, skipped={"request_budget": 1})
            self._request.used = (chars, calls)
        return super().process_text(text)


_layer = _Layer(LAYER, _transform, needles=(".rstrip",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
