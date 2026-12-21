"""repeat_hoist: the shared engine of the fourteen repeated-definition layers (inst_extract ... lambda_to_def).

SPEC: the same definition or statement pattern is repeated across several classes or blocks and every full copy is
sent. Extract it once and let later occurrences use a short application, ONLY after the pattern appeared at least
THREE times (class_hoist: four). The first occurrences always stay in full.

"SESSION-LEVEL" HERE: the API is stateless, so every request carries the whole conversation. "Session" is the ordered
list of python-fenced blocks in the request's system text and USER text (never a tool_result, assistant or thinking
block). The engine therefore works on the whole ordered block list, not block by block (code_layer.CodeLayer does).

WIRE FORM: the spec says the original stays in a local cache, which has no wire path (the model cannot ask a proxy for
anything). A later copy is replaced only by a form the model can resolve from text it still sees in the SAME request:
the definition body (or call arguments, or attribute value) becomes `...` plus a trailing comment naming the first
occurrence, for example `def __repr__(self): ...  # identical to Point.__repr__ above`. That stays valid Python.

PREFIX STABILITY: a later copy's rewrite depends only on EARLIER text and the first copies are never touched, so the
bytes of earlier messages never change between turns and the provider's cached prefix stays stable. The output is a pure
function of the ordered block list (no clock, position or budget), memoized by a hash of that whole list.

A detector turns one parsed block into `Cand` rows (a pattern key, a byte span, a label, a renderer). The engine owns
the counting, the thresholds, the holes (a candidate inside an already rewritten span is ignored), the end-of-line
guard, the gain check and the per-block proof (the result must parse and be shorter). A layer with no sound wire form is
MEASURE-ONLY: it counts repeats beyond the threshold in `skipped["measured_repeat"]` and rewrites nothing.
"""
from __future__ import annotations

import ast
import hashlib
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Optional

import code_layer as cl
import text_edit as te

THRESHOLD = 3          # occurrences kept in full; the 4th and later may be shortened
MIN_GAIN = 4           # bytes a rewrite must save over the replacement it writes


@dataclass
class Cand:
    """One occurrence of a pattern in one block. `start`/`end` are BYTE offsets of the span a rewrite would replace."""
    key: Any
    start: int
    end: int
    label: str
    render: Optional[Callable[[str], str]] = None     # ref label -> replacement text; None = count only
    eol: bool = True                                  # the rest of the end line must be blank or a comment
    skip: str = ""                                    # non-empty: leave this occurrence intact, count it in skipped[skip]


class _State:
    def __init__(self) -> None:
        self.counts: dict = {}
        self.first: dict = {}
        self.measured = 0


def _eol_ok(data: bytes, end: int) -> bool:
    nl = data.find(b"\n", end)
    rest = data[end:nl if nl >= 0 else len(data)].strip()
    return rest == b"" or rest.startswith(b"#")


def _rewrite_block(src: str, detect, st: _State, threshold: int, measure_only: bool, skipped: dict) -> tuple:
    """`(new_src, edits)` for one block. Counting happens for every candidate, so the state a later block sees is the
    same whether or not this block could be rewritten."""
    tree = ast.parse(src)
    data = src.encode("utf-8")
    starts = te.line_starts(data)
    cands = sorted(detect(tree, data, starts), key=lambda c: (c.start, -c.end))
    edits, hole_end = [], -1
    for c in cands:
        if c.start < hole_end:
            continue                                   # inside a span already rewritten: never counted, never a reference
        if c.skip:                                     # a named layer's honest refusal: left intact, never counted
            skipped[c.skip] = skipped.get(c.skip, 0) + 1
            continue
        n = st.counts.get(c.key, 0) + 1
        st.counts[c.key] = n
        if n == 1:
            st.first[c.key] = c.label
        if n <= threshold:
            continue                                   # the first copies stay byte-identical
        if measure_only or c.render is None:
            st.measured += 1
            continue
        rep = c.render(st.first[c.key]).encode("utf-8")
        if len(rep) + MIN_GAIN > c.end - c.start:
            skipped["no_gain"] = skipped.get("no_gain", 0) + 1
            continue
        if c.eol and not _eol_ok(data, c.end):
            skipped["eol"] = skipped.get("eol", 0) + 1
            continue
        edits.append((c.start, c.end, rep))
        hole_end = c.end
    if not edits:
        return src, 0
    new = te.apply_edits(data, edits, skipped)[0].decode("utf-8")
    if len(new) >= len(src):
        skipped["no_gain"] = skipped.get("no_gain", 0) + 1
        return src, 0
    ast.parse(new)                                     # the whole block must still be Python
    return new, len(edits)


def rewrite_blocks(codes: list, detect, *, threshold: int = THRESHOLD, measure_only: bool = False,
                   min_block_chars: int = 0) -> tuple:
    """`(new_codes, edits, skipped)`: `new_codes[i]` is None when block i is unchanged. A pure function of the ORDERED
    list: block i is rewritten from the counts of blocks 0..i-1 and of itself. Never raises."""
    st, out, total, skipped = _State(), [], 0, {}
    for src in codes:
        try:
            if not isinstance(src, str) or len(src) > cl.MAX_SOURCE_CHARS:
                skipped["size"] = skipped.get("size", 0) + 1
                out.append(None)
                continue
            if len(src) < min_block_chars:
                skipped["short_block"] = skipped.get("short_block", 0) + 1
                out.append(None)
                continue
            new, k = _rewrite_block(src, detect, st, threshold, measure_only, skipped)
            out.append(new if k else None)
            total += k
        except (SyntaxError, ValueError, RecursionError, MemoryError, UnicodeError):
            skipped["parse"] = skipped.get("parse", 0) + 1
            out.append(None)
        except Exception:
            skipped["error"] = skipped.get("error", 0) + 1
            out.append(None)
    if st.measured:
        skipped["measured_repeat"] = st.measured
    return out, total, skipped


class RepeatLayer(cl.CodeLayer):
    """A CodeLayer whose rewrite looks across ALL python blocks of a request, in order. It exposes the same surface as
    CodeLayer (pre_forward, process_text, process_body, transform_source, post_usage, clear_memo)."""

    def __init__(self, name: str, detect, *, threshold: int = THRESHOLD, measure_only: bool = False,
                 needles: tuple = (), min_block_chars: int = 0, version: str = "1") -> None:
        self.detect, self.threshold, self.measure_only = detect, int(threshold), bool(measure_only)
        super().__init__(name, self._single, needles=needles, min_block_chars=min_block_chars, version=version)
        self._plans: "OrderedDict[str, tuple]" = OrderedDict()
        self._plan_chars = 0

    def _single(self, src: str) -> tuple:
        out, k, sk = rewrite_blocks([src], self.detect, threshold=self.threshold, measure_only=self.measure_only)
        return (out[0] if out[0] is not None else src), k, sk

    def clear_memo(self) -> None:
        super().clear_memo()
        with self._lock:
            self._plans.clear()
            self._plan_chars = 0

    def _plan(self, codes: list) -> tuple:
        """`(new_codes, edits, removed, skipped)` memoized by a hash of the whole ordered block list."""
        key = hashlib.sha1("\x00".join(codes).encode("utf-8", "replace")).hexdigest() + self.version
        with self._lock:
            hit = self._plans.get(key)
            if hit is not None:
                self._plans.move_to_end(key)
                return hit
        new, edits, skipped = rewrite_blocks(codes, self.detect, threshold=self.threshold,
                                             measure_only=self.measure_only, min_block_chars=self.min_block_chars)
        removed = sum(len(o) - len(n) for o, n in zip(codes, new) if n is not None)
        plan = (tuple(new), edits, removed, dict(skipped))
        held = sum(len(n) for n in new if n is not None)
        with self._lock:
            if key not in self._plans:
                self._plans[key] = plan
                self._plan_chars += held
                while self._plans and (len(self._plans) > cl.MEMO_MAX or self._plan_chars > cl.MEMO_CHARS):
                    _, old = self._plans.popitem(last=False)
                    self._plan_chars -= sum(len(n) for n in old[0] if n is not None)
        return plan

    def _texts(self, texts: list) -> tuple:
        """`(new_texts, Result)`: `new_texts[i]` is None when text i is unchanged. Texts are in request order."""
        agg = cl.Result("", False)
        spans, codes = [], []
        for ti, t in enumerate(texts):
            if self.needles and not any(n in t for n in self.needles):
                continue                               # cannot hold the construct: nothing to read
            for m in cl._FENCE.finditer(t):
                if m.group("lang").lower() in cl.PY_LANGS:
                    spans.append((ti, m.start("code"), m.end("code")))
                    codes.append(m.group("code"))
        agg.blocks = len(codes)
        news: list = [None] * len(texts)
        if not codes:
            return news, agg
        new, edits, removed, skipped = self._plan(codes)
        agg.skipped, agg.edits, agg.chars_removed = dict(skipped), edits, removed
        by_text: dict = {}
        for (ti, a, b), n in zip(spans, new):
            if n is not None:
                by_text.setdefault(ti, []).append((a, b, n))
        for ti, reps in by_text.items():
            parts, pos = [], 0
            for a, b, n in reps:
                parts += [texts[ti][pos:a], n]
                pos = b
            parts.append(texts[ti][pos:])
            news[ti] = "".join(parts)
        agg.changed = bool(by_text)
        if agg.changed:
            agg.text = "changed"
        return news, agg

    def process_text(self, text: Any) -> cl.Result:
        if not isinstance(text, str):
            return cl.Result("", False)
        try:
            news, agg = self._texts([text])
            if news[0] is None:
                agg.text, agg.changed = text, False
            else:
                agg.text = news[0]
            return agg
        except Exception:
            return cl.Result(text, False, skipped={"error": 1})


    @staticmethod
    def _slots(body: dict) -> list:
        """Every readable text of the request, in order: system first, then USER messages. `(where, i, j, text)`."""
        slots: list = []

        def add(where, i, v):
            if isinstance(v, str):
                slots.append((where, i, None, v))
            elif isinstance(v, list):
                for j, b in enumerate(v):
                    if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                        slots.append((where, i, j, b["text"]))
        add("s", None, body.get("system"))
        msgs = body.get("messages")
        for i, m in enumerate(msgs if isinstance(msgs, list) else []):
            if isinstance(m, dict) and m.get("role") == "user":
                add("m", i, m.get("content"))
        return slots

    def process_body(self, body: Any) -> tuple:
        """`(body, aggregate)`. Like CodeLayer.process_body, but the python blocks of the whole request are rewritten
        as ONE ordered list, so a later copy can point at an earlier one. A changed body shares everything untouched."""
        agg = cl.Result("", False)
        if not isinstance(body, dict):
            return body, agg
        slots = self._slots(body)
        if not slots:
            return body, agg
        news, agg = self._texts([s[3] for s in slots])
        if not agg.changed:
            agg.text = ""
            return body, agg
        agg.text = ""
        sys_ed: dict = {}
        msg_ed: dict = {}
        for (where, i, j, _), n in zip(slots, news):
            if n is not None:
                (sys_ed if where == "s" else msg_ed.setdefault(i, {}))[j] = n
        out = dict(body)

        def patch(orig, ed):
            if isinstance(orig, str):
                return ed[None]
            lst = list(orig)
            for j, t in ed.items():
                lst[j] = {**lst[j], "text": t}
            return lst
        if sys_ed:
            out["system"] = patch(body.get("system"), sys_ed)
        if msg_ed:
            msgs = list(body["messages"])
            for i, ed in msg_ed.items():
                msgs[i] = {**msgs[i], "content": patch(msgs[i]["content"], ed)}
            out["messages"] = msgs
        return out, agg
