"""Shared engine for the local code-text layers: one pure source-to-source transform per layer.

WHAT THIS IS
------------
Many of the token-saving layers do one thing: read the Python in a request's fenced code blocks,
rewrite a construct into a shorter equivalent, and say how many characters that removed. This module
holds everything those layers have in common, so a layer is only its transform:

    transform(src: str) -> (new_src: str, edits: int, skipped: dict)

The engine owns the fence reader (a fence tagged python, py, python3 or py3, never untagged text), the
request walk (system text and USER text blocks only, never a tool_result, an assistant turn or a
thinking block), the memo that makes the output a pure function of the block, the kill switch
(layer_kit.layer_mode), the shadow mode, the event and the overhead timer. It touches no routing
(board hard rule 1) and imports nothing from router, app, store or metrics.

GUARANTEES THAT EVERY LAYER BUILT ON IT INHERITS
------------------------------------------------
* Fail closed: any fault, an oversize block, a transform that grows the text or returns text that is
  not valid Python gives the caller's own text back, counted as a skip.
* Pure: no clock, no position and no budget enters the decision, so the same block gives the same
  output on every turn and the provider's cached prefix does not move. Results are memoized by
  content hash, bounded by entries and by characters held.
* Honest numbers: there is no tokenizer in the gateway, so tokens are estimated as characters over
  3.5 and the event says so. "The original stays in the local cache" has no wire path (the model
  cannot ask a proxy for anything): the only copy kept is the bounded memo of the result. Counts,
  sizes and hashes leave this module; no prompt text is recorded.
* A caller can opt out per request with the header x-cheaper-literal, and per layer with
  CHEAPER_LAYER_<NAME>=off or the x-cheaper-layers-off header.
"""

from __future__ import annotations

import ast
import hashlib
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk

CHARS_PER_TOKEN = 3.5
BASIS = "chars_over_3.5_no_tokenizer"
LITERAL_HEADER = "x-cheaper-literal"      # a caller asks for full fidelity; the engine skips the request
MAX_SOURCE_CHARS = 60_000                 # a larger block is skipped whole: a PER-BLOCK bound keeps the decision pure
MEMO_MAX = 512                            # entries
MEMO_CHARS = 4_000_000                    # characters of rewritten text held across all entries
PY_LANGS = frozenset(("python", "py", "python3", "py3"))
_FENCE = re.compile(
    r"^(?P<open>[ \t]{0,3}(?P<fence>`{3,}|~{3,})[ \t]*(?P<lang>[A-Za-z0-9_+.#-]*)[^\n]*\n)"
    r"(?P<code>.*?)"
    r"^[ \t]{0,3}(?P=fence)[`~]*[ \t]*$", re.S | re.M)


def est_tokens_saved(chars: int) -> int:
    """An ESTIMATE (chars / 3.5, no tokenizer). Never recorded as a measurement."""
    return int(max(0, chars) / CHARS_PER_TOKEN)


@dataclass
class Result:
    text: str
    changed: bool
    edits: int = 0
    chars_removed: int = 0
    blocks: int = 0                       # python-tagged fences parsed
    skipped: dict = field(default_factory=dict)

    @property
    def est_tokens(self) -> int:
        return est_tokens_saved(self.chars_removed)


@dataclass
class CodeCtx:
    mode: str
    applied: bool
    result: Result


def _merge(dst: Result, src: Result) -> None:
    dst.edits += src.edits
    dst.chars_removed += src.chars_removed
    dst.blocks += src.blocks
    for k, v in src.skipped.items():
        dst.skipped[k] = dst.skipped.get(k, 0) + v


class CodeLayer:
    """One layer: `name` (a LAYERS name), a pure `transform`, and the strings a block must contain for the
    transform to be worth running (`needles`, checked before any hashing or parsing)."""

    def __init__(self, name: str, transform: Callable[[str], tuple], *, needles: tuple = (),
                 min_block_chars: int = 0, version: str = "1") -> None:
        self.name = name
        self.transform = transform
        self.needles = tuple(needles)
        self.min_block_chars = int(min_block_chars)   # a block shorter than this is left alone (spec "under N tokens")
        self.version = version
        self._memo: "OrderedDict[str, Result]" = OrderedDict()
        self._memo_chars = 0
        self._lock = threading.Lock()

    def clear_memo(self) -> None:
        with self._lock:
            self._memo.clear()
            self._memo_chars = 0

    def transform_source(self, src: Any) -> Result:
        """Run the transform on ONE block of Python. Never raises; any fault, growth or invalid output
        returns the caller's text. Nothing is memoized here (use process_text)."""
        res = Result(src if isinstance(src, str) else "", False, blocks=1)
        try:
            if not isinstance(src, str) or len(src) > MAX_SOURCE_CHARS:
                res.skipped["size"] = 1
                return res
            if len(src) < self.min_block_chars:
                res.skipped["short_block"] = 1
                return res
            new, edits, skipped = self.transform(src)
            res.skipped = dict(skipped or {})
            if not edits or new == src:
                return res
            if len(new) >= len(src):
                res.skipped["no_gain"] = 1
                return res
            ast.parse(new)                       # the whole block must still be Python
            res.text, res.changed, res.edits = new, True, int(edits)
            res.chars_removed = len(src) - len(new)
            return res
        except (SyntaxError, ValueError, RecursionError, MemoryError, UnicodeError):
            return Result(src if isinstance(src, str) else "", False, blocks=1, skipped={"parse": 1})
        except Exception:
            return Result(src if isinstance(src, str) else "", False, blocks=1, skipped={"error": 1})

    def _scan(self, text: str) -> Result:
        out = Result(text, False)
        repl = []
        for m in _FENCE.finditer(text):
            if m.group("lang").lower() not in PY_LANGS:
                continue                          # text with no python fence is never guessed at
            r = self.transform_source(m.group("code"))
            _merge(out, r)
            if r.changed:
                repl.append((m.start("code"), m.end("code"), r.text))
        if repl:
            parts, pos = [], 0
            for a, b, t in repl:
                parts += [text[pos:a], t]
                pos = b
            parts.append(text[pos:])
            out.text, out.changed = "".join(parts), True
        return out

    def _memo_get(self, key: str) -> Optional[Result]:
        with self._lock:
            hit = self._memo.get(key)
            if hit is not None:
                self._memo.move_to_end(key)
            return hit

    def _memo_put(self, key: str, res: Result) -> None:
        """Bounded by entries and by characters held, so a long session cannot grow it without limit."""
        with self._lock:
            if key in self._memo:
                return
            self._memo[key] = res
            self._memo_chars += len(res.text)
            while self._memo and (len(self._memo) > MEMO_MAX or self._memo_chars > MEMO_CHARS):
                _, old = self._memo.popitem(last=False)
                self._memo_chars -= len(old.text)

    def process_text(self, text: Any) -> Result:
        """Rewrite the python-tagged fences of `text`. A PURE function of the text: the same block gives
        the same output on every turn. Memoized by content hash. Never raises."""
        if not isinstance(text, str):
            return Result("", False)
        try:
            if self.needles and not any(n in text for n in self.needles):
                return Result(text, False)        # cannot hold the construct: skip the hash too
            key = hashlib.sha1(text.encode("utf-8", "replace")).hexdigest() + self.version
            hit = self._memo_get(key)
            if hit is None:
                res = self._scan(text)
                stored = Result(res.text if res.changed else "", res.changed, res.edits,
                                res.chars_removed, res.blocks, dict(res.skipped))
                self._memo_put(key, stored)
                return res
            return Result(hit.text if hit.changed else text, hit.changed, hit.edits,
                          hit.chars_removed, hit.blocks, dict(hit.skipped))
        except Exception:
            return Result(text, False, skipped={"error": 1})

    def process_body(self, body: Any) -> tuple:
        """`(body, aggregate)`. The body is the caller's own object unless something changed; a changed
        body shares every untouched message, tool and block with the original. Only `text` blocks of
        `system` and of USER messages are read."""
        agg = Result("", False)
        if not isinstance(body, dict):
            return body, agg

        def one(text: Any) -> Optional[str]:
            r = self.process_text(text)
            _merge(agg, r)
            return r.text if r.changed else None

        def field_of(v: Any) -> Any:
            if isinstance(v, str):
                return one(v)
            if not isinstance(v, list):
                return None
            out, hit = [], False
            for b in v:
                new = one(b.get("text")) if isinstance(b, dict) and b.get("type") == "text" else None
                out.append({**b, "text": new} if new is not None else b)
                hit = hit or new is not None
            return out if hit else None

        new_system = field_of(body.get("system"))
        msgs, new_msgs = body.get("messages"), None
        for i, m in enumerate(msgs if isinstance(msgs, list) else []):
            if isinstance(m, dict) and m.get("role") == "user":
                new_c = field_of(m.get("content"))
                if new_c is not None:
                    new_msgs = new_msgs if new_msgs is not None else list(msgs)
                    new_msgs[i] = {**m, "content": new_c}
        if new_system is None and new_msgs is None:
            return body, agg
        out_body = dict(body)
        if new_system is not None:
            out_body["system"] = new_system
        if new_msgs is not None:
            out_body["messages"] = new_msgs
        agg.changed = True
        return out_body, agg

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None,
                    session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                    model: Optional[str] = None) -> tuple:
        """`(body, ctx)`, the same shape as every other layer's pre_forward, so wiring is one small stage.

        ctx is None when the layer is off: nothing was read, nothing recorded, one env lookup of cost.
        `shadow` records what `on` would have removed and returns the caller's own body. `on` returns a
        body whose user and system python fences carry the rewrite. A fault of any kind returns the
        caller's body and is counted as `skip:error`."""
        mode = lk.layer_mode(self.name, headers, env)
        if mode == "off":
            return body, None
        agg, new_body, reason = Result("", False), body, "none"
        with lk.timed() as t, lk.gc_paused():
            try:
                if provider != "anthropic" or not lk.is_anthropic_messages(body):
                    reason = "provider_or_shape"
                elif lk.header(headers, LITERAL_HEADER) is not None:
                    reason = "literal"            # the caller asked for full fidelity
                else:
                    new_body, agg = self.process_body(body)
                    reason = "ok" if agg.changed else "none"
            except Exception:
                new_body, agg, reason = body, Result("", False), "error"
        applied = mode == "on" and new_body is not body
        out = new_body if applied else body
        would = agg.changed
        lk.emit(sink, lk.LayerEvent(
            self.name, mode, "apply" if applied else ("shadow" if would else "skip:" + reason), applied,
            session=session, reason=reason,
            est_tokens_avoided=agg.est_tokens if would else None, est_basis=BASIS if would else None,
            overhead_ms=t.ms,
            detail={"blocks": agg.blocks, "edits": agg.edits, "chars_removed": agg.chars_removed,
                    "skipped": dict(agg.skipped)}))
        return out, CodeCtx(mode, applied, agg)

    def post_usage(self, ctx: Any, usage: Any, *, sink: Any = None) -> None:
        """Nothing to settle: a text rewrite has no provider-observed counterpart, so its saving stays an
        estimate with its basis and is never recorded as observed."""
        return None
