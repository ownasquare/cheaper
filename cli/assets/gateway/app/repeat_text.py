"""repeat_text: the request-level PROSE engine of template_specialize, boilerplate_extract, entity_coref, url_short and
synonym_compress.

It is the sibling of `repeat_hoist` (which reads python-fenced blocks): same request walk (system text, then USER text; never a
`tool_result`, an assistant turn or a thinking block), same pure and memoized contract, but it reads PROSE: every character
outside fenced code blocks (backtick or tilde fences, an unclosed fence runs to the end), outside inline code spans and outside
indented code lines (four spaces or a tab). A rewrite function never sees, and never edits, code.

SESSION-LEVEL: the texts of the request are one ordered list. The first copy of anything always stays in full and a later copy
depends only on EARLIER text, so earlier bytes never change between turns and the provider's cached prefix stays stable. The
output is a pure function of the ordered list (no clock, position or budget), memoized by a hash of the whole list.

WIRE FORM: a later copy is replaced only by a form the model can resolve from text it still sees in the same request: a
back-reference that quotes the first occurrence (`[same as "Check that every ..." above]`) or a recognisable shortened form of a
name that appears in full above (`.../LoginForm.tsx`). A reference quotes a prefix that no other earlier item shares.

A rewrite function has the shape `rewrite(texts) -> (edits_per_text, skipped)` where `edits_per_text[i]` is a list of
`(start, end, replacement)` character spans of text i; the engine applies them and counts them. A layer with no sound form is
MEASURE-ONLY: it counts in `skipped["measured_repeat"]` and returns no edits.
"""
from __future__ import annotations

import hashlib
import re
import threading
from collections import OrderedDict
from typing import Any

import code_layer as cl
import repeat_hoist as rh

_FENCE_LINE = re.compile(r"^[ \t]{0,3}(`{3,}|~{3,})")
_INDENTED = re.compile(r"^(?: {4}|\t)")
_INLINE = re.compile(r"(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
MAX_TEXT_CHARS = 400_000          # a longer text is skipped whole (a PER-TEXT bound keeps the decision pure)


def prose_spans(text: str) -> list:
    """`[(a, b)]` character ranges of `text` that are prose: outside fences, inline code and indented code lines."""
    runs, start, fence, pos = [], 0, None, 0
    for line in text.splitlines(keepends=True):
        s, e = pos, pos + len(line)
        pos = e
        m = _FENCE_LINE.match(line)
        if fence is not None:
            if m and m.group(1)[0] == fence[0] and len(m.group(1)) >= fence[1] and not line[m.end():].strip(" \t`~\r\n"):
                fence, start = None, e
            continue
        if m:
            if s > start:
                runs.append((start, s))
            fence = (m.group(1)[0], len(m.group(1)))
        elif _INDENTED.match(line) and line.strip():
            if s > start:
                runs.append((start, s))
            start = e
    if fence is None and start < len(text):
        runs.append((start, len(text)))
    out = []
    for a, b in runs:
        cur = a
        for m in _INLINE.finditer(text, a, b):
            if m.start() > cur:
                out.append((cur, m.start()))
            cur = m.end()
        if cur < b:
            out.append((cur, b))
    return out


def whole_lines(text: str, segs: list) -> list:
    """`[(start, end)]` of every WHOLE line (newline excluded, `\\r` trimmed) that lies inside one prose segment."""
    out = []
    for a, b in segs:
        s = a
        if a > 0 and text[a - 1] != "\n":                  # the segment starts mid-line (after inline code): partial line
            nl = text.find("\n", a, b)
            if nl < 0:
                continue
            s = nl + 1
        while s < b:
            nl = text.find("\n", s, b)
            if nl < 0:
                if b == len(text):
                    out.append((s, b))
                break
            out.append((s, nl - 1 if nl > s and text[nl - 1] == "\r" else nl))
            s = nl + 1
    return out


def paragraphs(text: str, segs: list) -> list:
    """`[(start, end)]` of every paragraph (consecutive non-blank whole lines) inside prose."""
    out, cur, prev_end = [], None, -2
    for s, e in whole_lines(text, segs):
        if not text[s:e].strip():
            if cur:
                out.append(cur)
            cur, prev_end = None, e
            continue
        if cur and s <= prev_end + 2:
            cur = (cur[0], e)
        else:
            if cur:
                out.append(cur)
            cur = (s, e)
        prev_end = e
    if cur:
        out.append(cur)
    return out


def norm(s: str) -> str:
    return " ".join(s.split())


def unique_head(s: str, others, lo: int = 24, hi: int = 64):
    """The shortest prefix of `s` (between `lo` and `hi` chars) that no OTHER string starts with, or None."""
    for n in range(min(lo, len(s)), min(hi, len(s)) + 1):
        h = s[:n]
        if not any(o != s and o.startswith(h) for o in others):
            return h
    return None


def apply_spans(text: str, edits: list) -> str:
    parts, pos = [], 0
    for a, b, rep in sorted(edits):
        if a < pos:
            continue
        parts += [text[pos:a], rep]
        pos = b
    parts.append(text[pos:])
    return "".join(parts)


class TextLayer(rh.RepeatLayer):
    """A RepeatLayer whose rewrite reads the PROSE of every text of the request, in order. It exposes the CodeLayer surface
    (pre_forward, process_text, process_body, post_usage, clear_memo); `transform_source` is not meaningful for prose."""

    def __init__(self, name: str, rewrite, *, needles: tuple = (), version: str = "1") -> None:
        self.rewrite = rewrite
        super().__init__(name, None, needles=needles, version=version)
        self._lock2 = threading.Lock()

    def transform_source(self, src: Any):
        return cl.Result(src if isinstance(src, str) else "", False)

    def _prose_plan(self, texts: list) -> tuple:
        """`(new_texts, edits, removed, skipped)` memoized by a hash of the whole ordered text list."""
        key = hashlib.sha1("\x00".join(texts).encode("utf-8", "replace")).hexdigest() + self.version
        with self._lock:
            hit = self._plans.get(key)
            if hit is not None:
                self._plans.move_to_end(key)
                return hit
        skipped: dict = {}
        sized = [t if len(t) <= MAX_TEXT_CHARS else "" for t in texts]
        if any(len(t) > MAX_TEXT_CHARS for t in texts):
            skipped["size"] = sum(1 for t in texts if len(t) > MAX_TEXT_CHARS)
        edits_per, sk = self.rewrite(sized)
        for k, v in sk.items():
            skipped[k] = skipped.get(k, 0) + v
        new, n = [], 0
        for t, ed in zip(texts, edits_per):
            if ed and len(t) <= MAX_TEXT_CHARS:
                nt = apply_spans(t, ed)
                if len(nt) < len(t):
                    new.append(nt)
                    n += len(ed)
                    continue
                skipped["no_gain"] = skipped.get("no_gain", 0) + 1
            new.append(None)
        removed = sum(len(o) - len(x) for o, x in zip(texts, new) if x is not None)
        plan = (tuple(new), n, removed, dict(skipped))
        held = sum(len(x) for x in new if x is not None)
        with self._lock:
            if key not in self._plans:
                self._plans[key] = plan
                self._plan_chars += held
                while self._plans and (len(self._plans) > cl.MEMO_MAX or self._plan_chars > cl.MEMO_CHARS):
                    _, old = self._plans.popitem(last=False)
                    self._plan_chars -= sum(len(x) for x in old[0] if x is not None)
        return plan

    def _texts(self, texts: list) -> tuple:
        agg = cl.Result("", False)
        news: list = [None] * len(texts)
        agg.blocks = len(texts)
        if self.needles and not any(n in t for t in texts for n in self.needles):
            return news, agg
        new, edits, removed, skipped = self._prose_plan(list(texts))
        agg.skipped, agg.edits, agg.chars_removed = dict(skipped), edits, removed
        for i, x in enumerate(new):
            news[i] = x
        agg.changed = any(x is not None for x in new)
        if agg.changed:
            agg.text = "changed"
        return news, agg
