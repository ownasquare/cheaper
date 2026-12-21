"""Layer: Python set-literal deduplication (spec section 1, "set_norm"), shadow first, off by default.

WHAT THE SPEC ASKED FOR, AND WHAT SHIPS
---------------------------------------
The spec asks for set literals to be deduplicated AND sorted. Only the first half can save a token.
A permutation of the same elements has the same characters, the same separators and (to the accuracy of
any estimate the gateway can make) the same token count, so sorting removes nothing. It is not shipped:
it also reorders the element evaluation of `{f(), g()}` and can change the iteration order of colliding
hashes, so it is a behaviour risk bought for no saving. Only duplicates are removed.

SCOPE (v1)
----------
Python `ast.Set` only: not a dict, not `set(...)`, not `{x for ...}`, not a JavaScript `new Set([...])`.
Sets of fewer than MIN_ELEMENTS elements are left alone (spec 1.3). Two elements are the same only when
`ast.dump` of the two nodes is equal, never when the values are equal: `1`, `1.0` and `True` are one
element at runtime but three different pieces of text, and the model reads text.

A duplicate is removed only when it is provably safe:
  const   an immutable literal (a number, string, bytes, None, `...`, a signed literal, a tuple of those).
          Removable wherever it sits, because a literal has no effect to repeat.
  ref     a plain name or a dotted attribute chain. Removable only when EVERY element of the set is a
          literal or a ref, so no call can run between two lookups and rebind the name.
  other   a call, a subscript, a comprehension, an f-string, a starred element: never removed.

EDITS ARE EXACT-SPAN TEXT REPLACEMENTS ON THE ORIGINAL TEXT. `ast` supplies positions only; the source is
never re-rendered (`ast.unparse` would drop comments and move every token). A duplicate is cut out together
with the separator in front of it. A set with a comment, a parenthesised element or a line continuation
in the gaps is skipped whole. Every edited set is re-parsed and its `ast.dump` is compared with the dump of
the original set minus the removed elements; a mismatch, or any fault, returns the caller's text untouched.

WHERE IT LOOKS
--------------
User `text` blocks and `system` text, inside a ```python fence or when the whole block parses as Python.
NEVER a `tool_result`: the model copies `old_string` from what it was shown, and a file read that no longer
matches the file on disk makes a later exact-match edit fail. See the step-zero doc for the measurement.

HONEST NUMBERS
--------------
There is no tokenizer in the gateway. Tokens are estimated as characters over 3.5 and the event says so.
"The original stays in the local cache" has no wire path (the model cannot ask a proxy for anything): the
only copy kept is a bounded in-memory memo of the result, which makes the output a pure function of the
block's content so the provider's cached prefix does not move between turns. Counts, hashes and sizes only
leave this module; no prompt text is recorded.
"""

from __future__ import annotations

import ast
import hashlib
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "set_norm"
MIN_ELEMENTS = 5                   # spec 1.3: sets under this size are left alone
MAX_SOURCE_CHARS = 60_000          # a larger block is skipped: a PER-BLOCK bound, so the decision stays pure
MAX_SETS = 400                     # per source; more is a data file, not code
MEMO_MAX = 512                     # entries
MEMO_CHARS = 4_000_000             # characters of rewritten text held across all entries
CHARS_PER_TOKEN = 3.5
BASIS = "chars_over_3.5_no_tokenizer"

_NEWLINE = re.compile(rb"\r\n|\r|\n")
_SEP = re.compile(rb"\A[ \t\r\n\f]*,[ \t\r\n\f]*\Z")        # the gap in front of a removable duplicate
_UNARY = (ast.USub, ast.UAdd, ast.Invert, ast.Not)


def est_tokens_saved(chars: int) -> int:
    """An ESTIMATE (chars / 3.5, no tokenizer). Never recorded as a measurement."""
    return int(max(0, chars) / CHARS_PER_TOKEN)


def _root_is_name(node: ast.AST) -> bool:
    while isinstance(node, ast.Attribute):
        node = node.value
    return isinstance(node, ast.Name)


def elt_class(node: ast.AST) -> Optional[str]:
    """'const', 'ref' or None (never removed). See the module docstring."""
    if isinstance(node, ast.Constant):
        return "const"
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, _UNARY):
        return "const" if elt_class(node.operand) == "const" else None
    if isinstance(node, ast.Name):
        return "ref"
    if isinstance(node, ast.Attribute):
        return "ref" if _root_is_name(node) else None
    if isinstance(node, ast.Tuple) and isinstance(node.ctx, ast.Load):
        kinds = [elt_class(e) for e in node.elts]
        if any(k is None for k in kinds):
            return None
        return "ref" if "ref" in kinds else "const"
    return None


@dataclass
class SetInfo:
    """What one `ast.Set` holds. `dups` are indexes of removable duplicates; `skip` says why a set that
    holds removable duplicates was still left alone ('' when it is editable)."""
    lineno: int
    n: int
    dups: tuple = ()
    dups_const: int = 0
    dups_ref: int = 0
    dups_other: int = 0              # identical elements that are never removed (calls, f-strings, ...)
    key: str = ""                    # a hash of the whole literal's AST, so a census counts a literal once
    bytes: int = 0                   # size of the whole literal in the source (UTF-8 bytes)
    skip: str = ""
    edits: tuple = ()                # (start, end) byte offsets in the original, one per removed duplicate


@dataclass
class Result:
    text: str
    changed: bool
    sets_seen: int = 0               # every ast.Set in the source
    sets_eligible: int = 0           # with at least MIN_ELEMENTS elements
    sets_with_dup: int = 0           # eligible and holding a removable duplicate
    sets_edited: int = 0             # edited and verified
    dups_removed: int = 0
    chars_removed: int = 0
    blocks: int = 0                  # sources parsed (a fence, or a whole text block)
    skipped: dict = field(default_factory=dict)

    @property
    def est_tokens(self) -> int:
        return est_tokens_saved(self.chars_removed)


def _starts(data: bytes) -> list:
    out = [0]
    for m in _NEWLINE.finditer(data):
        out.append(m.end())
    return out


def _off(starts: list, line: int, col: int) -> int:
    return starts[line - 1] + col                 # `ast` columns are UTF-8 byte offsets


def _cut(data: bytes, lo: int, hi: int, edits) -> bytes:
    buf = bytearray(data[lo:hi])
    for a, b in sorted(edits, reverse=True):
        del buf[a - lo:b - lo]
    return bytes(buf)


def _inspect(node: ast.Set, data: bytes, starts: list, min_elements: int) -> SetInfo:
    elts = node.elts
    info = SetInfo(lineno=getattr(node, "lineno", 0), n=len(elts),
                   key=hashlib.sha1(ast.dump(node).encode("utf-8", "replace")).hexdigest()[:16])
    try:
        info.bytes = (_off(starts, node.end_lineno, node.end_col_offset)
                      - _off(starts, node.lineno, node.col_offset))
    except (AttributeError, TypeError, IndexError):
        pass
    classes = [elt_class(e) for e in elts]
    all_pure = all(c is not None for c in classes)
    first, dups = {}, []
    for i, e in enumerate(elts):
        key = ast.dump(e)
        if key not in first:
            first[key] = i
        elif classes[i] == "const" or (classes[i] == "ref" and all_pure):
            dups.append(i)
            if classes[i] == "const":
                info.dups_const += 1
            else:
                info.dups_ref += 1
        else:
            info.dups_other += 1
    info.dups = tuple(dups)
    if not dups or len(elts) < min_elements:
        return info
    try:
        spans = [(_off(starts, e.lineno, e.col_offset), _off(starts, e.end_lineno, e.end_col_offset))
                 for e in elts]
        s0 = _off(starts, node.lineno, node.col_offset)
        s1 = _off(starts, node.end_lineno, node.end_col_offset)
    except (AttributeError, TypeError, IndexError):
        info.skip = "no_span"
        return info
    if any(spans[j - 1][1] > spans[j][0] for j in range(1, len(spans))):
        info.skip = "span_order"
        return info
    gaps = [data[s0:spans[0][0]], data[spans[-1][1]:s1]]
    gaps += [data[spans[j - 1][1]:spans[j][0]] for j in range(1, len(spans))]
    if any(b"#" in g for g in gaps):
        info.skip = "comment"                     # a comment would move onto another element's line
        return info
    if any(not _SEP.match(data[spans[i - 1][1]:spans[i][0]]) for i in dups):
        info.skip = "gap"                         # a paren, a continuation or anything but ", "
        return info
    edits = tuple((spans[i - 1][1], spans[i][1]) for i in dups)
    drop = set(dups)
    try:
        got = ast.dump(ast.parse(_cut(data, s0, s1, edits).decode("utf-8"), mode="eval").body)
        want = ast.dump(ast.Set(elts=[e for i, e in enumerate(elts) if i not in drop]))
    except Exception:
        info.skip = "verify_failed"
        return info
    if got != want:
        info.skip = "verify_failed"
        return info
    info.edits = edits
    return info


def inspect_source(src: str, min_elements: int = MIN_ELEMENTS) -> list:
    """Every `ast.Set` in `src` as a SetInfo. Raises on a parse or encoding fault (callers that must
    not raise use `dedupe_source`). Nothing is changed. This is the measurement function."""
    data = src.encode("utf-8")
    tree = ast.parse(src)
    starts = _starts(data)
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.Set)]
    if len(nodes) > MAX_SETS:
        raise ValueError("too_many_sets")
    return [_inspect(n, data, starts, min_elements) for n in nodes]


def dedupe_source(src: str, min_elements: int = MIN_ELEMENTS) -> Result:
    """`src` with the removable duplicates of every eligible set literal cut out, or `src` itself.
    Never raises: a parse failure, an oversize block or any internal fault returns the caller's text."""
    res = Result(src if isinstance(src, str) else "", False)
    try:
        if not isinstance(src, str) or len(src) > MAX_SOURCE_CHARS or "{" not in src:
            return res
        data = src.encode("utf-8")
        infos = inspect_source(src, min_elements)
    except (SyntaxError, ValueError, RecursionError, MemoryError, UnicodeError):
        res.skipped["parse"] = 1
        return res
    except Exception:
        res.skipped["error"] = 1
        return res
    try:
        res.sets_seen = len(infos)
        res.sets_eligible = sum(1 for i in infos if i.n >= min_elements)
        edits = []
        for i in infos:
            if i.n < min_elements or not i.dups:
                continue
            res.sets_with_dup += 1
            if i.skip:
                res.skipped[i.skip] = res.skipped.get(i.skip, 0) + 1
            else:
                edits.extend(i.edits)
                res.sets_edited += 1
                res.dups_removed += len(i.edits)
        edits.sort()
        if not edits or any(edits[k - 1][1] > edits[k][0] for k in range(1, len(edits))):
            return _unchanged(res, src, bool(edits) and "overlap")
        new = _cut(data, 0, len(data), edits).decode("utf-8")
        ast.parse(new)                            # the whole block must still be Python
        res.text, res.changed = new, True
        res.chars_removed = len(src) - len(new)
        return res
    except Exception:
        return _unchanged(res, src, "error")


def _unchanged(res: Result, src: str, why) -> Result:
    if why:
        res.skipped[why] = res.skipped.get(why, 0) + 1
    res.text, res.changed = src, False
    res.sets_edited = res.dups_removed = res.chars_removed = 0
    return res


_FENCE = re.compile(
    r"^(?P<open>[ \t]{0,3}(?P<fence>`{3,}|~{3,})[ \t]*(?P<lang>[A-Za-z0-9_+.#-]*)[^\n]*\n)"
    r"(?P<code>.*?)"
    r"^[ \t]{0,3}(?P=fence)[`~]*[ \t]*$", re.S | re.M)
_PY_LANGS = frozenset(("python", "py", "python3", "py3"))
LITERAL_HEADER = "x-cheaper-literal"      # proposed by sibling surveys; no landed code reads it yet
_COUNTS = ("sets_seen", "sets_eligible", "sets_with_dup", "sets_edited", "dups_removed",
           "chars_removed", "blocks")

_memo: "OrderedDict[tuple, Result]" = OrderedDict()
_memo_chars = 0
_memo_lock = threading.Lock()


def _merge(dst: Result, src: Result) -> None:
    for f in _COUNTS:
        setattr(dst, f, getattr(dst, f) + getattr(src, f))
    for k, v in src.skipped.items():
        dst.skipped[k] = dst.skipped.get(k, 0) + v


def _clone(res: Result, text: str) -> Result:
    out = Result(text, res.changed)
    for f in _COUNTS:
        setattr(out, f, getattr(res, f))
    out.skipped = dict(res.skipped)
    return out


def clear_memo() -> None:
    """Empty the memo (tests, and a measurement that must start cold)."""
    global _memo_chars
    with _memo_lock:
        _memo.clear()
        _memo_chars = 0


def _memo_get(key: tuple) -> Optional[Result]:
    with _memo_lock:
        hit = _memo.get(key)
        if hit is not None:
            _memo.move_to_end(key)
        return hit


def _memo_put(key: tuple, res: Result) -> None:
    """Bounded by entries and by characters held, so a long session cannot grow it without limit."""
    global _memo_chars
    with _memo_lock:
        if key in _memo:
            return
        _memo[key] = res
        _memo_chars += len(res.text)
        while _memo and (len(_memo) > MEMO_MAX or _memo_chars > MEMO_CHARS):
            _, old = _memo.popitem(last=False)
            _memo_chars -= len(old.text)


def _scan_text(text: str, min_elements: int) -> Result:
    res = Result(text, False)
    repl = []
    fences = [m for m in _FENCE.finditer(text) if m.group("lang").lower() in _PY_LANGS]
    if fences:
        sources = [(m.start("code"), m.end("code"), m.group("code")) for m in fences]
    elif "```" not in text and "~~~" not in text:
        sources = [(0, len(text), text)]          # no fence at all: the whole block may be code
    else:
        sources = []
    for a, b, code in sources:
        r = dedupe_source(code, min_elements)
        res.blocks += 1
        _merge(res, r)
        if r.changed:
            repl.append((a, b, r.text))
    if repl:
        out, pos = [], 0
        for a, b, t in repl:
            out += [text[pos:a], t]
            pos = b
        out.append(text[pos:])
        res.text, res.changed = "".join(out), True
    return res


def process_text(text: Any, min_elements: int = MIN_ELEMENTS) -> Result:
    """Deduplicate the set literals in the Python fences of `text` (or in `text` itself when it holds no
    fence at all). A PURE function of (text, min_elements): no clock, no position, no budget, so the same
    block gives the same output on every turn and the provider's cached prefix does not move. Memoized by
    content hash. Never raises; on any fault the caller's text comes back."""
    if not isinstance(text, str):
        return Result("", False)
    try:
        if "{" not in text or text.count(",") < min_elements - 1:
            return Result(text, False)            # cannot hold a set of that size: skip the hash too
        key = (hashlib.sha1(text.encode("utf-8", "replace")).hexdigest(), min_elements)
        hit = _memo_get(key)
        if hit is None:
            res = _scan_text(text, min_elements)
            _memo_put(key, _clone(res, res.text if res.changed else ""))
            return res
        return _clone(hit, hit.text if hit.changed else text)
    except Exception:
        return Result(text, False, skipped={"error": 1})


def process_body(body: Any, min_elements: int = MIN_ELEMENTS) -> tuple:
    """`(body, aggregate)`. The body is the caller's own object unless something changed; a changed body
    shares every untouched message, tool and block with the original. Only `text` blocks of `system` and of
    USER messages are read. A `tool_result`, an assistant turn, an image or a thinking block never is."""
    agg = Result("", False)
    if not isinstance(body, dict):
        return body, agg

    def one(text: Any) -> Optional[str]:
        r = process_text(text, min_elements)
        _merge(agg, r)
        return r.text if r.changed else None

    def blocks(seq: list) -> Optional[list]:
        out, hit = [], False
        for b in seq:
            new = one(b.get("text")) if isinstance(b, dict) and b.get("type") == "text" else None
            out.append({**b, "text": new} if new is not None else b)
            hit = hit or new is not None
        return out if hit else None

    def field(v: Any) -> Any:
        if isinstance(v, str):
            return one(v)
        return blocks(v) if isinstance(v, list) else None

    new_system = field(body.get("system"))
    msgs, new_msgs = body.get("messages"), None
    for i, m in enumerate(msgs if isinstance(msgs, list) else []):
        if isinstance(m, dict) and m.get("role") == "user":
            new_c = field(m.get("content"))
            if new_c is not None:
                new_msgs = new_msgs if new_msgs is not None else list(msgs)
                new_msgs[i] = {**m, "content": new_c}
    if new_system is None and new_msgs is None:
        return body, agg
    out = dict(body)
    if new_system is not None:
        out["system"] = new_system
    if new_msgs is not None:
        out["messages"] = new_msgs
    agg.changed = True
    return out, agg


@dataclass
class SetNormCtx:
    mode: str
    applied: bool
    result: Result


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None,
                session: str = "", sink: Any = None,
                env: Optional[Mapping[str, str]] = None) -> tuple:
    """`(body, ctx)`, the same shape as `output_budget.pre_forward`, so wiring is one small stage.

    ctx is None when the layer is off: nothing was read, nothing recorded, one env lookup of cost.
    `shadow` records what `on` would have removed and returns the caller's own body. `on` returns a body
    whose user and system text blocks have the duplicates cut out. A fault of any kind returns the
    caller's body and is counted as `skip:error`. No prompt text leaves this function: the event holds
    counts, sizes and an estimate with its basis."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    agg, new_body, reason = Result("", False), body, "none"
    with lk.timed() as t:
        try:
            if provider != "anthropic" or not lk.is_anthropic_messages(body):
                reason = "provider_or_shape"
            elif lk.header(headers, LITERAL_HEADER) is not None:
                reason = "literal"                # the caller asked for full fidelity
            else:
                new_body, agg = process_body(body)
                reason = "ok" if agg.changed else "none"
        except Exception:
            new_body, agg, reason = body, Result("", False), "error"
    applied = mode == "on" and new_body is not body
    out = new_body if applied else body
    would = agg.changed
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, "apply" if applied else ("shadow" if would else "skip:" + reason), applied,
        session=session, reason=reason,
        est_tokens_avoided=agg.est_tokens if would else None, est_basis=BASIS if would else None,
        overhead_ms=t.ms,
        detail={"blocks": agg.blocks, "sets_seen": agg.sets_seen, "sets_eligible": agg.sets_eligible,
                "sets_with_dup": agg.sets_with_dup, "sets_edited": agg.sets_edited,
                "dups_removed": agg.dups_removed, "chars_removed": agg.chars_removed,
                "skipped": dict(agg.skipped)}))
    return out, SetNormCtx(mode, applied, agg)
