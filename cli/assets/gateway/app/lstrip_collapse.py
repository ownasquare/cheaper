"""lstrip_collapse: local repeated string-lstrip collapsing (spec lstrip set, section 1).

A thin layer: the whole mechanism is `chain_fold.make_transform("lstrip")`, run by the shared engine `code_layer.CodeLayer`. Chains shorter than three links are never touched (spec 1.3).
Kill switch: CHEAPER_LAYER_LSTRIP_COLLAPSE off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-lstrip-collapse.md.
"""
from __future__ import annotations

import ast
import io
import threading
import tokenize

import chain_fold as cf
import code_layer as cl

LAYER = "lstrip_collapse"
MIN_BLOCK_CHARS = 0
# Spec section 8 (p95 added under 200 ms): the most text holding `.lstrip` that ONE request may have scanned. Counted
# in request order, so a turn's earlier blocks always get the same decision and the provider's cached prefix holds.
MAX_REQUEST_CHARS = 100_000
_fold = cf.make_transform("lstrip")


def _comments(src: str) -> list:
    return sorted(t.string for t in tokenize.generate_tokens(io.StringIO(src).readline) if t.type == tokenize.COMMENT)


def _fstrings(src: str) -> list:
    return sorted(ast.dump(n) for n in ast.walk(ast.parse(src)) if isinstance(n, ast.JoinedStr))


def _transform(src: str) -> tuple:
    """The shared chain fold, refused for the whole block when it would lose a comment (a folded literal chain can
    span lines) or edit an f-string (`f"{x=}"` prints its own source, and a new quote may not parse before 3.12)."""
    new, edits, skipped = _fold(src)
    if edits:
        if "#" in src and _comments(src) != _comments(new):
            return src, 0, {**skipped, "comment": 1}
        before = _fstrings(src)
        if before and before != _fstrings(new):
            return src, 0, {**skipped, "fstring": 1}
    return new, edits, skipped


class _Layer(cl.CodeLayer):
    """The shared engine plus the per-request scan budget. A direct `process_text` call has no request, so no budget."""

    _request = threading.local()

    def process_body(self, body):
        self._request.used = 0
        try:
            return super().process_body(body)
        finally:
            self._request.used = None

    def process_text(self, text):
        used = getattr(self._request, "used", None)
        if used is not None and isinstance(text, str) and ".lstrip" in text:
            if used + len(text) > MAX_REQUEST_CHARS:
                return cl.Result(text, False, skipped={"request_budget": 1})
            self._request.used = used + len(text)
        return super().process_text(text)


_layer = _Layer(LAYER, _transform, needles=(".lstrip",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
