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
import os
import re
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass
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
REQUEST_BUDGET_MS = lk.LATENCY_BUDGET_MS / 2
MEMO_MAX_ENTRIES, MEMO_MAX_CHARS = 512, 4_000_000
MAX_SHAPES, MAX_PROBES, PROBE_WINDOW = 64, 16, 200_000
CONFIG_TAG = f"v1:{MIN_ROWS}:{MIN_COLS}:{CONFORM_FLOOR}:{MIN_SAVED_KEY_CHARS}:{MAX_DEPTH}"


# ------------------------------------------------------------------ JSON span scanner
# Values are located, never decoded into text we emit: `raw_decode` finds where each value
# ends and the original characters between those positions are copied as they are.


class _Bail(Exception):
    """A reason one block is left alone. Never escapes this module."""


class _Timeout(_Bail):
    pass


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


def _try_table(s: str, elems: list, deadline: float) -> Optional[_Table]:
    """The table text for an array of >= MIN_ROWS objects that mostly share the first row's keys."""
    if len(elems) < MIN_ROWS:
        return None
    parsed = []
    for n, (x, _y) in enumerate(elems):
        if s[x] != "{":
            return None
        if n & 63 == 0 and time.perf_counter() > deadline:
            raise _Timeout("timeout")
        parsed.append(_cells(s, x))
    keys0, srcs0 = parsed[0][0], parsed[0][1]
    if len(keys0) < MIN_COLS:
        return None
    conforming = sum(1 for p in parsed if p[0] == keys0)
    if conforming < CONFORM_FLOOR * len(parsed):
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
    return _Table(text, len(elems), removed, tuple(frags))


def _walk(s: str, a: int, depth: int, edits: list, tabs: list, deadline: float) -> int:
    """Find tables under the value at s[a]; returns the index after that value."""
    c = s[a]
    if c == "[":
        elems, end = _elements(s, a)
        t = _try_table(s, elems, deadline)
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
                _walk(s, x, depth + 1, edits, tabs, deadline)
    return end
