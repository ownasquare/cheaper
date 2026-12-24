"""if_else_simplify: a constant-condition if-else keeps only the taken branch.

A thin layer: the mechanism is `cb.make_transform(cr.if_rule)`, run by the shared engine `code_layer.CodeLayer`.
The condition must be a pure constant (const_eval); a one-line body is left alone.
Kill switch: CHEAPER_LAYER_IF_ELSE_SIMPLIFY off | shadow | on (default off), the x-cheaper-layers-off header and
CHEAPER_LAYERS_DISABLE. Doc: docs/infra-savings/2026-12-21-if-else-simplify.md.

The block floor is 210 characters, 60 tokens at code_layer's chars/3.5 estimate, applied to each fenced block. The
original of every rewritten block is kept in a bounded in-memory store (never disk, never logged), read with
`original(rewritten)`; the client's own history still holds it too.

The transform re-parses the block after every edit, so its cost grows with length times the number of constant `if`s.
A block over WORK_MAX (that product) is left whole, counted `work_bound`: a fixed rule, no clock, so the same block
always gets the same answer. A whole request has REQUEST_WORK_MAX of the same product, spent in request order, so a
later turn never changes what earlier blocks got. Only python fences are charged, and a text whose fences hold no `if`
that looks constant is not parsed at all.
"""
from __future__ import annotations

import ast
import hashlib
import re
import threading
from collections import OrderedDict
from typing import Any, Optional

import code_layer as cl
import const_branch as cb
import const_eval as ce
import const_rules as cr

LAYER = "if_else_simplify"
MIN_BLOCK_CHARS = 210
WORK_MAX = 200_000                        # block characters x (constant `if`s + 1)
REQUEST_WORK_MAX = 220_000                # the same product, summed over one request's text blocks
# A line starting `if` with a literal-looking condition. A constant it misses is only left unchanged.
_CANDIDATE = re.compile(r"""^[ \t]*if(?:[ \t]*[\d"'(\[{+~-]|[ \t]+(?:True|False|None|not[ \t]+(?:True|False|None|[\d"'(]))\b)""",
                        re.M)
ORIGINALS_MAX = 128                       # entries
ORIGINALS_CHARS = 2_000_000               # characters of originals held across all entries


_rewrite = cb.make_transform(cr.if_rule)


def _bounded(src: str) -> tuple:
    tree = ast.parse(src)
    n = sum(1 for x in ast.walk(tree) if isinstance(x, ast.If) and ce.truthiness(x.test) is not None)
    if n and len(src) * (n + 1) > WORK_MAX:
        return src, 0, {"work_bound": 1}
    return _rewrite(src, tree)                 # the transform takes the parse just made


def _cost(text: str) -> tuple:
    """`(work, candidates)` for the python fences of `text`; prose and other fences are never parsed, so cost nothing."""
    cost = found = 0
    for m in cl._FENCE.finditer(text):
        code = m.group("code")
        if m.group("lang").lower() not in cl.PY_LANGS or len(code) > cl.MAX_SOURCE_CHARS:
            continue
        n = len(_CANDIDATE.findall(code))
        if not n:
            continue
        found += n
        if len(code) >= MIN_BLOCK_CHARS:
            work = len(code) * (1 + min(n, cb.MAX_EDITS))
            cost += work if work <= WORK_MAX else len(code)      # over the block bound: one parse only
    return cost, found


def _key(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()


class _KeepsOriginals(cl.CodeLayer):
    """CodeLayer that also remembers the block it rewrote, keyed by the hash of the rewrite."""

    _request = threading.local()

    def process_body(self, body: Any) -> tuple:
        self._request.used = 0
        try:
            return super().process_body(body)
        finally:
            self._request.used = None

    def process_text(self, text: Any) -> cl.Result:
        """Refused before the memo, so a budget refusal is never cached under the block's text."""
        if isinstance(text, str):
            cost, found = _cost(text)
            if not found:
                return cl.Result(text, False)
            used = getattr(self._request, "used", None)
            if used is not None:
                if used + cost > REQUEST_WORK_MAX:
                    return cl.Result(text, False, skipped={"request_budget": 1})
                self._request.used = used + cost
        return super().process_text(text)

    def __init__(self, *args: Any, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self._originals: "OrderedDict[str, Optional[str]]" = OrderedDict()
        self._originals_chars = 0
        self._originals_lock = threading.Lock()

    def transform_source(self, src: Any) -> cl.Result:
        res = super().transform_source(src)
        if res.changed:
            self._keep(res.text, src)
        return res

    def _keep(self, rewritten: str, src: str) -> None:
        key = _key(rewritten)
        with self._originals_lock:
            if key in self._originals:
                old = self._originals.pop(key)
                self._originals_chars -= len(old or "")
                if old != src:
                    src = None            # two blocks share this rewrite: answer neither
            self._originals[key] = src
            self._originals_chars += len(src or "")
            while self._originals and (len(self._originals) > ORIGINALS_MAX
                                       or self._originals_chars > ORIGINALS_CHARS):
                _, gone = self._originals.popitem(last=False)
                self._originals_chars -= len(gone or "")

    def original(self, rewritten: str) -> Optional[str]:
        """The block that was rewritten to this text, or None when unknown or when two blocks share it."""
        with self._originals_lock:
            return self._originals.get(_key(rewritten))

    def clear_memo(self) -> None:
        super().clear_memo()
        with self._originals_lock:
            self._originals.clear()
            self._originals_chars = 0


_layer = _KeepsOriginals(LAYER, _bounded, needles=("if ",), min_block_chars=MIN_BLOCK_CHARS)

transform_source = _layer.transform_source
process_text = _layer.process_text
process_body = _layer.process_body
pre_forward = _layer.pre_forward
post_usage = _layer.post_usage
clear_memo = _layer.clear_memo
original = _layer.original
