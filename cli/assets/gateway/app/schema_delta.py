"""Layer `schema_delta` (spec section 6): a list of similar JSON objects states its keys once.

WHAT THE SPEC ASKED FOR, AND WHAT SHIPS
---------------------------------------
Spec: on later turns send only a schema delta plus "a short reference to the prior schema".
A reference is only worth sending if the model can follow it, and the model sees nothing the
request does not carry (the gateway cannot answer a question), so a pointer to a schema held
only here is a pointer to nothing. v1 therefore does the part that needs no reference: in
ONE block, a JSON array of N objects with the same keys is rewritten as `{"columns": [...],
"rows": [[...], ...]}`. The first row's schema is stated once; later rows send values only.
Every cell is a byte-slice of the original text, so values are never touched; a row whose
keys differ stays a whole object in `rows` (the "full form"); if more than 30 % of rows
differ from the first, the array is left alone (spec's 30 % rule, applied to rows).

The cross-block case (a later block with the same keys as an earlier block in the SAME
request) is only COUNTED, in shadow, because a values-only form makes the model align
positions with keys that sit thousands of tokens earlier. See
docs/infra-savings/2026-12-21-dead-branch-set-schema-delta.md.

SCOPE (the model quotes tool output back, user text it mostly does not)
    CHEAPER_SCHEMA_DELTA_SCOPE   text (default) | tool_result | both
`shadow` always evaluates both scopes and reports them apart, plus a quote-back probe.

PREFIX STABILITY (what can lose money). The client re-sends its original history every turn.
The rewrite of a block is a pure function of that block's own text and this file's constants,
so turn N+1 reproduces turn N byte for byte with no state at all; the memo only saves CPU.
One-time costs: switching the layer on or off mid-session, or changing a constant, is one
cache miss from the first rewritten block on. Nothing here depends on the task class or on
which turn is newest, because either would flip an old block between calls.

SAFETY. Parse with `json` only; duplicate keys, NaN/Infinity, invalid or oversized JSON, a
block that already contains the keys "columns" and "rows", or a failed round-trip proof
(every rewritten array is expanded again and compared with the original) leave the block
unchanged. Never raises. No prompt text is stored: counts, digests and short key/value
fragments for the shadow probe live in memory only.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "schema_delta"
EST_BASIS = "key_chars_removed_div_4"
ENV_SCOPE = "CHEAPER_SCHEMA_DELTA_SCOPE"
SCOPES = ("text", "tool_result", "both")
DEFAULT_SCOPE = "text"

MIN_BLOCK_CHARS = 1200            # below this a block cannot hold a table worth the wrapper
MAX_BLOCK_CHARS = 200_000         # a deterministic size bound, never a time bound
MIN_ROWS, MIN_COLS = 3, 2
CONFORM_FLOOR = 0.70              # spec: skip when more than 30 % changed
SCHEMA_CHANGE_LIMIT = 0.30
MIN_SAVED_KEY_CHARS = 400         # about 100 tokens of key text, net of header and wrapper
MAX_DEPTH = 4
CHARS_PER_TOKEN = 4.0             # high on purpose: an estimate of savings must under-claim
WRAPPER_CHARS = len('{"columns":[],"rows":[]}')
MAX_REQUEST_CHARS = 2_000_000     # total JSON-candidate chars examined per request, in document order: a size bound, never a time bound
LITERAL_HEADER = "x-cheaper-literal"   # a caller asks for full fidelity; the layer stands down for that request
MEMO_MAX_ENTRIES, MEMO_MAX_CHARS = 512, 4_000_000
MAX_SHAPES, MAX_PROBES, PROBE_WINDOW = 64, 16, 200_000
CONFIG_TAG = f"v1:{MIN_ROWS}:{MIN_COLS}:{CONFORM_FLOOR}:{MIN_SAVED_KEY_CHARS}:{MAX_DEPTH}"


# ------------------------------------------------------------------ JSON span scanner
# Values are located, never decoded into text we emit: `raw_decode` finds where each value
# ends and the original characters between those positions are copied as they are.


class _Bail(Exception):
    """A reason one block is left alone. Never escapes this module."""


def _no_dups(pairs):
    if len({k for k, _ in pairs}) != len(pairs):
        raise _Bail("dup_key")        # json would keep the last one: that is a value change
    return True


def _reject_constant(_name):
    raise _Bail("constant")           # NaN / Infinity are not JSON


_DEC = json.JSONDecoder(object_pairs_hook=_no_dups, parse_constant=_reject_constant)
_WS = " \t\n\r"
_STRIP = re.compile(r"\s+")
_FENCE = re.compile(r"```json[ \t]*\r?\n(.*?)```", re.S | re.I)


def _skip(s: str, i: int) -> int:
    n = len(s)
    while i < n and s[i] in _WS:
        i += 1
    return i


def _end(s: str, i: int) -> int:
    return _DEC.raw_decode(s, i)[1]


def _elements(s: str, a: int):
    """Spans of the elements of the array that opens at s[a]; and the index after its `]`."""
    out, j = [], _skip(s, a + 1)
    if s[j] == "]":
        return out, j + 1
    while True:
        e = _end(s, j)
        out.append((j, e))
        j = _skip(s, e)
        if s[j] == ",":
            j = _skip(s, j + 1)
            continue
        return out, j + 1


def _cells(s: str, a: int):
    """(decoded keys, key source texts, value spans, index after `}`) of the object at s[a]."""
    keys, srcs, vals, j = [], [], [], _skip(s, a + 1)
    if s[j] == "}":
        return (), [], [], j + 1
    while True:
        k, e = _DEC.raw_decode(s, j)
        keys.append(k)
        srcs.append(s[j:e])
        j = _skip(s, _skip(s, e) + 1)         # past the colon
        e = _end(s, j)
        vals.append((j, e))
        j = _skip(s, e)
        if s[j] == ",":
            j = _skip(s, j + 1)
            continue
        return tuple(keys), srcs, vals, j + 1


# ------------------------------------------------------------------ the table form


@dataclass(frozen=True)
class _Table:
    text: str
    rows: int
    key_chars_removed: int       # net of the one header and the wrapper; whitespace not claimed
    frags: tuple                 # short key:value texts the shadow probe looks for later
    shape: str = ""              # digest of the header text: two tables with one shape share their keys
    header_chars: int = 0        # length of that header text


def _conforms(conforming: int, total: int) -> bool:
    """The spec's 30 % rule on rows: the array is a table only when at least 70 % of its rows have the
    first row's keys, in the first row's order. Integer arithmetic: no float edge at exactly 70 %."""
    return conforming * 10 >= 7 * total


def _try_table(s: str, elems: list) -> Optional[_Table]:
    """The table text for an array of >= MIN_ROWS objects that mostly share the first row's keys."""
    if len(elems) < MIN_ROWS:
        return None
    parsed = []
    for x, _y in elems:
        if s[x] != "{":
            return None
        parsed.append(_cells(s, x))
    keys0, srcs0 = parsed[0][0], parsed[0][1]
    if len(keys0) < MIN_COLS:
        return None
    conforming = sum(1 for p in parsed if p[0] == keys0)
    if not _conforms(conforming, len(parsed)):
        return None
    header = ",".join(srcs0)
    removed = conforming * sum(len(k) + 1 for k in srcs0) - len(header) - WRAPPER_CHARS
    rows, frags, seen, used = [], [], set(), 0
    for (x, y), p in zip(elems, parsed):
        if p[0] != keys0:
            rows.append(s[x:y])                       # the full form, verbatim
            continue
        rows.append("[" + ",".join(s[a:b] for a, b in p[2]) + "]")
        if used < 3:
            used += 1
            for src, (a, b) in zip(srcs0[:4], p[2][:4]):
                f = _STRIP.sub("", src + ":" + s[a:b])
                if 12 <= len(f) <= 80 and f not in seen:
                    seen.add(f)
                    frags.append(f)
    text = '{"columns":[' + header + '],"rows":[' + ",".join(rows) + "]}"
    return _Table(text, len(elems), removed, tuple(frags), hashlib.sha1(header.encode("utf-8", "replace")).hexdigest()[:16], len(header))


def _walk(s: str, a: int, depth: int, edits: list, tabs: list) -> int:
    """Find tables under the value at s[a]; returns the index after that value."""
    c = s[a]
    if c == "[":
        elems, end = _elements(s, a)
        t = _try_table(s, elems)
        if t is not None:
            if t.key_chars_removed >= MIN_SAVED_KEY_CHARS:
                edits.append((a, end, t.text))
                tabs.append(t)
            return end
        inner = elems
    elif c == "{":
        _k, _s, inner, end = _cells(s, a)
    else:
        return _end(s, a)
    if depth < MAX_DEPTH:
        for x, _y in inner:
            if s[x] in "[{":
                _walk(s, x, depth + 1, edits, tabs)
    return end


# ------------------------------------------------------------------ one JSON region: parse, rewrite, prove


def _strict_value(r: str):
    """`(value, has_columns_and_rows)` for a JSON text, or a `_Bail`/ValueError.

    Rejects duplicate keys and NaN/Infinity anywhere, and notes whether any object already has both
    the keys "columns" and "rows" (that block is left alone: the rewritten form would be ambiguous)."""
    seen = []

    def hook(pairs):
        keys = [k for k, _ in pairs]
        if len(set(keys)) != len(keys):
            raise _Bail("dup_key")
        if "columns" in keys and "rows" in keys:
            seen.append(1)
        return dict(pairs)

    dec = json.JSONDecoder(object_pairs_hook=hook, parse_constant=_reject_constant)
    return dec.decode(r), bool(seen)


def _expand(table: Any) -> list:
    """The array of objects a `{"columns": [...], "rows": [...]}` value stands for."""
    cols, rows = table["columns"], table["rows"]
    out = []
    for row in rows:
        if isinstance(row, list):
            if len(row) != len(cols):
                raise _Bail("row_width")
            out.append(dict(zip(cols, row)))
        elif isinstance(row, dict):
            out.append(row)               # the full form
        else:
            raise _Bail("row_kind")
    return out


def _canon(v: Any) -> str:
    """A type-strict text of a parsed value (1, 1.0 and true differ), for the round-trip comparison."""
    return json.dumps(v, ensure_ascii=True, separators=(",", ":"))


def _prove(original: str, rewritten: str) -> bool:
    """The round-trip proof: expanding the rewritten array gives exactly the original parsed array."""
    try:
        return _canon(json.loads(original)) == _canon(_expand(json.loads(rewritten)))
    except Exception:
        return False


_MEMO: "OrderedDict[str, tuple]" = OrderedDict()
_MEMO_CHARS = [0]
_LOCK = threading.Lock()


def clear_memo() -> None:
    with _LOCK:
        _MEMO.clear()
        _MEMO_CHARS[0] = 0


def _memo_get(key: str):
    with _LOCK:
        hit = _MEMO.get(key)
        if hit is not None:
            _MEMO.move_to_end(key)
        return hit


def _memo_put(key: str, val: tuple) -> None:
    with _LOCK:
        if key in _MEMO:
            return
        _MEMO[key] = val
        _MEMO_CHARS[0] += len(val[0] or "")
        while _MEMO and (len(_MEMO) > MEMO_MAX_ENTRIES or _MEMO_CHARS[0] > MEMO_MAX_CHARS):
            _, old = _MEMO.popitem(last=False)
            _MEMO_CHARS[0] -= len(old[0] or "")


def _compute_region(r: str) -> tuple:
    """`(new_text or None, tables, reason)`. A pure function of `r` and this file's constants. Never raises."""
    if len(r) < MIN_BLOCK_CHARS:
        return None, (), "short_block"
    if len(r) > MAX_BLOCK_CHARS:
        return None, (), "size"
    try:
        _val, has_cr = _strict_value(r)
        if has_cr:
            return None, (), "has_columns_rows"
        i = _skip(r, 0)
        if i >= len(r) or r[i] not in "[{":
            return None, (), "not_container"
        edits: list = []
        tabs: list = []
        _walk(r, i, 0, edits, tabs)
        if not edits:
            return None, (), "no_table"
        parts, pos = [], 0
        for a, b, t in edits:
            if not _prove(r[a:b], t):                 # the mandatory proof: one failure leaves the whole block alone
                return None, (), "proof_failed"
            parts += [r[pos:a], t]
            pos = b
        parts.append(r[pos:])
        new = "".join(parts)
        if len(new) >= len(r):
            return None, (), "no_gain"
        json.loads(new)                               # the whole block must still be JSON
        return new, tuple(tabs), "ok"
    except _Bail as e:
        return None, (), str(e) or "bail"
    except (ValueError, RecursionError, MemoryError, IndexError, KeyError, TypeError):
        return None, (), "invalid_json"
    except Exception:
        return None, (), "error"


def _region(r: str) -> tuple:
    key = hashlib.sha1(r.encode("utf-8", "replace")).hexdigest() + CONFIG_TAG
    hit = _memo_get(key)
    if hit is not None:
        return hit
    val = _compute_region(r)
    _memo_put(key, val)
    return val


@dataclass
class Result:
    text: str
    changed: bool = False
    regions: int = 0
    tables: tuple = ()
    key_chars: int = 0            # estimated key characters removed (net of header and wrapper)
    chars_removed: int = 0        # exact length difference of the rewritten text
    skipped: dict = field(default_factory=dict)


def _regions(text: str) -> list:
    """Spans of the JSON candidates in a block: the whole block when it is JSON-shaped, else its ```json fences."""
    i = _skip(text, 0)
    if i < len(text) and text[i] in "[{":
        return [(0, len(text))]
    return [(m.start(1), m.end(1)) for m in _FENCE.finditer(text)]


def rewrite_text(text: Any) -> Result:
    """Rewrite the similar-object arrays of ONE text block. A pure function of `text`. Never raises."""
    if not isinstance(text, str):
        return Result("")
    res = Result(text)
    try:
        if len(text) < MIN_BLOCK_CHARS:
            res.skipped["short_block"] = 1
            return res
        spans = _regions(text)
        if not spans:
            res.skipped["no_json"] = 1
            return res
        parts, pos, tabs = [], 0, []
        for a, b in spans:
            res.regions += 1
            new, t, why = _region(text[a:b])
            if new is None:
                res.skipped[why] = res.skipped.get(why, 0) + 1
                continue
            parts += [text[pos:a], new]
            pos = b
            tabs.extend(t)
        if not tabs:
            return res
        parts.append(text[pos:])
        res.text = "".join(parts)
        res.changed = True
        res.tables = tuple(tabs)
        res.key_chars = sum(t.key_chars_removed for t in tabs)
        res.chars_removed = len(text) - len(res.text)
        return res
    except Exception:
        return Result(text, skipped={"error": 1})


# ------------------------------------------------------------------ the request walk


def _scope_choice(env: Optional[Mapping[str, str]]) -> str:
    try:
        raw = str((env if env is not None else lk._default_env()).get(ENV_SCOPE, DEFAULT_SCOPE)).strip().lower()
    except Exception:
        raw = DEFAULT_SCOPE
    return raw if raw in SCOPES else DEFAULT_SCOPE


@dataclass
class _Scope:
    blocks: int = 0
    changed_blocks: int = 0
    tables: int = 0
    rows: int = 0
    key_chars: int = 0
    chars_removed: int = 0
    skipped: dict = field(default_factory=dict)
    tabs: list = field(default_factory=list)

    def summary(self) -> dict:
        return {"blocks": self.blocks, "changed_blocks": self.changed_blocks, "tables": self.tables,
                "rows": self.rows, "key_chars": self.key_chars, "chars_removed": self.chars_removed,
                "est_tokens": int(self.key_chars / CHARS_PER_TOKEN), "skipped": dict(self.skipped)}


class _Walker:
    def __init__(self, scopes) -> None:
        self.scopes = {s: _Scope() for s in scopes}
        self.examined = 0
        self.shape_blocks: Counter = Counter()
        self.shape_chars: dict = {}

    def text(self, scope: str, txt: Any) -> Optional[str]:
        sc = self.scopes.get(scope)
        if sc is None or not isinstance(txt, str):
            return None
        sc.blocks += 1
        if len(txt) >= MIN_BLOCK_CHARS:
            self.examined += len(txt)
            if self.examined > MAX_REQUEST_CHARS:
                sc.skipped["budget"] = sc.skipped.get("budget", 0) + 1
                return None
        r = rewrite_text(txt)
        for k, v in r.skipped.items():
            sc.skipped[k] = sc.skipped.get(k, 0) + v
        if not r.changed:
            return None
        sc.changed_blocks += 1
        sc.tables += len(r.tables)
        sc.rows += sum(t.rows for t in r.tables)
        sc.key_chars += r.key_chars
        sc.chars_removed += r.chars_removed
        sc.tabs.extend(r.tables)
        for shape in {t.shape for t in r.tables}:
            if len(self.shape_chars) < MAX_SHAPES or shape in self.shape_chars:
                self.shape_blocks[shape] += 1
                self.shape_chars.setdefault(shape, next(t.header_chars for t in r.tables if t.shape == shape))
        return r.text

    def field(self, v: Any, tool: bool) -> Any:
        """The new value of a `system` or message `content` field, or None when nothing changed."""
        if isinstance(v, str):
            return self.text("text", v)
        if not isinstance(v, list):
            return None
        out, hit = [], False
        for b in v:
            new = None
            if isinstance(b, dict):
                t = b.get("type")
                if t == "text":
                    new = self.text("text", b.get("text"))
                    if new is not None:
                        b = {**b, "text": new}
                elif t == "tool_result" and tool:
                    c = b.get("content")
                    if isinstance(c, str):
                        new = self.text("tool_result", c)
                    elif isinstance(c, list):
                        sub, subhit = [], False
                        for sb in c:
                            n2 = self.text("tool_result", sb.get("text")) \
                                if isinstance(sb, dict) and sb.get("type") == "text" else None
                            sub.append({**sb, "text": n2} if n2 is not None else sb)
                            subhit = subhit or n2 is not None
                        new = sub if subhit else None
                    if new is not None:
                        b = {**b, "content": new}
            out.append(b)
            hit = hit or new is not None
        return out if hit else None

    def body(self, body: dict) -> dict:
        new_system = self.field(body.get("system"), tool=False)
        msgs, new_msgs = body.get("messages"), None
        for i, m in enumerate(msgs if isinstance(msgs, list) else []):
            if isinstance(m, dict) and m.get("role") == "user":
                nc = self.field(m.get("content"), tool=True)
                if nc is not None:
                    new_msgs = new_msgs if new_msgs is not None else list(msgs)
                    new_msgs[i] = {**m, "content": nc}
        if new_system is None and new_msgs is None:
            return body
        out = dict(body)
        if new_system is not None:
            out["system"] = new_system
        if new_msgs is not None:
            out["messages"] = new_msgs
        return out


def _assistant_window(body: dict) -> str:
    """Whitespace-free text of the last PROBE_WINDOW characters the assistant wrote in this request."""
    parts = []
    for m in body.get("messages") or []:
        if isinstance(m, dict) and m.get("role") == "assistant":
            parts.append(lk.content_text(m.get("content")))
    return _STRIP.sub("", "\n".join(parts))[-PROBE_WINDOW:]


@dataclass
class SchemaCtx:
    mode: str
    applied: bool
    scope: str
    tables: int
    est_tokens: int


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                model: Optional[str] = None) -> tuple:
    """`(body, ctx)`, the same shape as every other layer. ctx is None when the layer is off.

    `shadow` evaluates BOTH scopes, reports them apart, counts the cross-block repeat case and a quote-back
    probe, and returns the caller's body. `on` rewrites only the scope CHEAPER_SCHEMA_DELTA_SCOPE names."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return body, None
    chosen = _scope_choice(env)
    want = ("text", "tool_result") if chosen == "both" else (chosen,)
    new_body, reason, walker = body, "none", None
    with lk.timed() as t:
        try:
            if provider != "anthropic" or not lk.is_anthropic_messages(body):
                reason = "provider_or_shape"
            elif lk.header(headers, LITERAL_HEADER) is not None:
                reason = "literal"
            else:
                walker = _Walker(("text", "tool_result") if mode == "shadow" else want)
                new_body = walker.body(body)
                reason = "ok" if new_body is not body else "none"
        except Exception:
            new_body, reason, walker = body, "error", None
    chosen_scopes = [walker.scopes[s] for s in want if walker is not None and s in walker.scopes]
    key_chars = sum(s.key_chars for s in chosen_scopes)
    tables = sum(s.tables for s in chosen_scopes)
    removed = sum(s.chars_removed for s in chosen_scopes)
    # `on` rewrote only the chosen scopes, so `new_body is not body` means exactly those changed.
    would = key_chars > 0 and tables > 0
    if reason == "ok" and not would:
        reason = "none"                    # the other scope changed (shadow evaluates both); the chosen one did not
    applied = mode == "on" and new_body is not body
    est = int(key_chars / CHARS_PER_TOKEN) if would else None
    detail: dict = {"scope": chosen, "edits": tables, "chars_removed": removed}
    if walker is not None:
        for name, sc in walker.scopes.items():
            detail[name] = sc.summary()
        if mode == "shadow":
            try:
                reps = sum(c - 1 for c in walker.shape_blocks.values() if c > 1)
                rep_chars = sum((c - 1) * walker.shape_chars.get(sh, 0)
                                for sh, c in walker.shape_blocks.items() if c > 1)
                frags, seen = [], set()
                for sc in walker.scopes.values():
                    for tb in sc.tabs:
                        for f in tb.frags:
                            if f not in seen and len(frags) < MAX_PROBES:
                                seen.add(f)
                                frags.append(f)
                win = _assistant_window(body) if frags else ""
                detail.update({"cross_block_repeats": reps, "cross_block_key_chars": rep_chars,
                               "quote_probes": len(frags), "quote_hits": sum(1 for f in frags if f in win)})
            except Exception:
                detail["probe_error"] = 1
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, "apply" if applied else ("shadow" if would and mode == "shadow" else "skip:" + reason),
        applied, session=session, reason=reason,
        est_tokens_avoided=est if (applied or mode == "shadow") else None,
        est_basis=EST_BASIS if (est and (applied or mode == "shadow")) else None,
        overhead_ms=t.ms, detail=detail))
    return (new_body if applied else body), SchemaCtx(mode, applied, chosen, tables, est or 0)


def post_usage(ctx: Any, usage: Any, *, sink: Any = None) -> None:
    """Nothing to settle: a text rewrite has no provider-observed counterpart; its saving stays an estimate."""
    return None
