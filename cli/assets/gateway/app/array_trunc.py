"""array_trunc: shorten a tool result that is ONE JSON array to its first and last elements.

WHAT THIS MODULE IS, AND IS NOT
-------------------------------
A pure library with no caller. It imports only `layer_kit`, touches no `decide` path and no handler,
and ships off: `mode_for()` is `off` until an operator sets `CHEAPER_LAYER_ARRAY_TRUNC`, and even `on`
admits no tool until `CHEAPER_ARRAY_TRUNC_TOOLS` names one (default-deny). Wiring is its own small PR.

WHAT IT DOES
------------
A `tool_result` whose WHOLE text parses as a JSON array of at least `min_elements` elements keeps its
first `keep_head` and last `keep_tail` elements, byte for byte, and one string element between them says
how many were omitted: `"... 94 of 100 items omitted ..."`. The output is still valid JSON and keeps the
input's own separators, so an exact-match copy of a kept element still matches. An object that holds an
array, a fragment, anything that does not parse, an error result and any result with a non-text block are
left alone: one result, one rewriter (`field_prune` owns objects, `nonllm_compress` owns line text).

THE GATE IS SAVED CHARACTERS, NOT A COUNT (spec 1.2 says 12 elements, which drops only 6)
With a marker of M characters and a mean element of e characters the saving is (n - 6) e - M, so an array
of small numbers saves nothing. A result is rewritten only when the saving is at least `min_saved_chars`
and at least four times the marker. Sizes are characters; the token figure is chars / 4, a LOW estimate for
JSON (basis `chars_div_4_low`), because a saving claim must err low (layer_kit.est_tokens errs high and is
for size gates only).

WHY IT IS A PURE FUNCTION, AND WHAT IT STILL CANNOT PROMISE
-----------------------------------------------------------
The harness resends the whole transcript on every call with the ORIGINAL bytes. The provider's prefix check
fails a request whose earlier message changed after the model produced a thinking block, so a rewrite is
safe only if block i's output depends on block i's bytes, the configuration and the blocks BEFORE it, and on
nothing that differs between call N and N+1. That holds here: the memo is keyed by a content hash and the
configuration digest and stores integers, never text. What a pure function cannot stop, and the wiring
must: the layer going off to on in a live session, a change of `Config` (see `config_digest`), and the
per-request `x-cheaper-layers-off` header on alternate calls. Each re-sends results the provider already
saw in full as shortened ones. Pin the mode and the digest per session and fail closed on a change.
Standing down because a thinking block appeared in the history is also such a flip, so this module does
not; `thinking_in_history` is only counted.

THE ORIGINAL IS NOT KEPT. The spec's "local cache" has no wire path (the gateway runs no tool loop), so
nothing here can give the model the omitted elements back. Nothing is written to disk.

DEFAULT-DENY BY TOOL. The tool name is read from the `tool_use` block with the same id in an EARLIER
assistant turn of the same body (an async tool's result can sit several turns later, so every earlier turn
is searched; a later turn is never read). An id with no earlier `tool_use` is denied.
"""

from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import re
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk

LAYER = "array_trunc"
VERSION = "1"                      # bump on ANY change to the bytes produced: it is a prefix flip
ENV_TOOLS = "CHEAPER_ARRAY_TRUNC_TOOLS"
LITERAL_HEADER = "x-cheaper-literal"
BASIS = "chars_div_4_low"
MARKER = "... {omitted} of {total} items omitted ..."
CHARS_PER_TOKEN_LOW = 4
MEMO_MAX = 512
MAX_SEP = 64                       # a separator longer than this is odd formatting: leave the result alone
MAX_TOOL_PATTERNS = 32

_WS = re.compile(r"[ \t\n\r]*")


@dataclass(frozen=True)
class Config:
    min_elements: int = 12         # spec 1.2 default; a floor on the count, not the rule
    keep_head: int = 3
    keep_tail: int = 3
    min_saved_chars: int = 4000    # about 1,000 tokens at the low estimate; section 5 of the doc
    max_text_chars: int = 4_000_000  # bounds the parse (p95): 1.16 MB parsed cold in 4 ms; larger is left alone
    tools: tuple = ()              # allowlist: exact names or fnmatch globs; empty denies everything

    def digest(self) -> str:
        """A stable digest of everything that decides the bytes produced, for per-session pinning."""
        raw = json.dumps([VERSION, MARKER, self.min_elements, self.keep_head, self.keep_tail,
                          self.min_saved_chars, self.max_text_chars, sorted(self.tools)])
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


DEFAULT = Config()


def config_from_env(env: Optional[Mapping[str, str]] = None, base: Config = DEFAULT) -> Config:
    """`base` with the tool allowlist read from `CHEAPER_ARRAY_TRUNC_TOOLS` (comma separated). A pattern
    that would match every name (only `*` and `?`) is dropped: a wildcard is a denylist in disguise."""
    env = os.environ if env is None else env
    pats = []
    for p in str(env.get(ENV_TOOLS, "")).split(","):
        p = p.strip()
        if p and len(p) <= 128 and p.strip("*?"):
            pats.append(p)
    return Config(base.min_elements, base.keep_head, base.keep_tail, base.min_saved_chars,
                  base.max_text_chars, tuple(pats[:MAX_TOOL_PATTERNS]))


def mode_for(req_headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """'off', 'shadow' or 'on'. Fail-closed; `off` until the layer name is in `layer_kit.LAYERS`."""
    return lk.layer_mode(LAYER, req_headers, env)


def tool_allowed(name: Any, patterns: tuple) -> bool:
    return isinstance(name, str) and any(fnmatch.fnmatchcase(name, p) for p in patterns)


def literal_marks(req_headers: Any = None) -> tuple:
    """`(all_literal, tool_names)` from `x-cheaper-literal`: `all` (or 1, true, yes) keeps every result of
    this request whole; otherwise a comma list of exact tool names whose results stay whole. This is the
    spec's "content marked as needing full fidelity". No sibling had landed such a marker when this was
    written, so this layer proposes it. Like the kill header it is a PER-REQUEST switch, so changing it
    between calls of one session is a prefix flip: the caller must keep it the same for a session."""
    raw = lk.header(req_headers, LITERAL_HEADER)
    if raw is None:
        return False, frozenset()
    parts = {p.strip() for p in raw.split(",") if p.strip()}
    if {p.lower() for p in parts} & {"all", "1", "true", "yes"}:
        return True, frozenset()
    return False, frozenset(parts)


# ------------------------------------------------------------------- the pure function


def scan_array(text: str, head: int, tail: int) -> Optional[tuple]:
    """`(total, first_spans, last_spans)` when the WHOLE text is one JSON array, else None: the element
    count and the `(start, end)` of the first `head` and the last `tail` elements. Only those are kept, so
    memory is bounded however many elements there are. `raw_decode` finds the boundaries, so a bracket or
    comma inside a string or a nested value cannot miscount, and the kept elements are sliced from the
    original text rather than re-serialised."""
    n = len(text)
    dec = json.JSONDecoder()
    i = _WS.match(text, 0).end()
    if i >= n or text[i] != "[":
        return None
    i = _WS.match(text, i + 1).end()
    if i < n and text[i] == "]":
        return (0, [], []) if _WS.match(text, i + 1).end() == n else None
    first, last, total = [], deque(maxlen=max(1, tail)), 0
    try:
        while True:
            _, end = dec.raw_decode(text, i)
            if total < head:
                first.append((i, end))
            last.append((i, end))
            total += 1
            j = _WS.match(text, end).end()
            if j >= n:
                return None
            if text[j] == ",":
                i = _WS.match(text, j + 1).end()
            elif text[j] == "]":
                return (total, first, list(last)) if _WS.match(text, j + 1).end() == n else None
            else:
                return None
    except (ValueError, RecursionError):
        return None


def element_spans(text: str) -> Optional[list]:
    """Every element's `(start, end)`, or None unless the whole text is one JSON array (tests, tools)."""
    scan = scan_array(text, 1 << 60, 1)
    return None if scan is None else scan[1]


@dataclass(frozen=True)
class Result:
    text: Any                      # what to send; the input itself when `changed` is False
    changed: bool
    reason: str                    # 'truncated' or 'skip:<why>'
    total: int = 0                 # elements in the array (0 when it was not read)
    omitted: int = 0
    chars_before: int = 0
    chars_after: int = 0
    memo_hit: bool = False


_MEMO: "OrderedDict[tuple, Any]" = OrderedDict()   # (sha256, config digest) -> plan; integers, never text
_MEMO_LOCK = threading.Lock()


def clear_memo() -> None:
    with _MEMO_LOCK:
        _MEMO.clear()


def memo_size() -> int:
    with _MEMO_LOCK:
        return len(_MEMO)


def _marker_json(omitted: int, total: int) -> str:
    return json.dumps(MARKER.format(omitted=omitted, total=total))


def _plan(text: str, cfg: Config) -> Any:
    """A tuple `(total, head_end, sep, tail_start)` to cut by, or a reason string."""
    h, t = max(1, cfg.keep_head), max(1, cfg.keep_tail)
    scan = scan_array(text, h + 1, t)
    if scan is None:
        return "bad_json"
    total, first, last = scan
    if total < max(cfg.min_elements, h + t + 2):
        return "too_few"
    head_end, tail_start = first[h - 1][1], last[0][0]
    sep = text[head_end:first[h][0]]
    if len(sep) > MAX_SEP:
        return "odd_whitespace"
    marker = len(_marker_json(total - h - t, total))
    saved = (tail_start - head_end) - (2 * len(sep) + marker)
    if saved < max(cfg.min_saved_chars, 4 * marker):
        return "no_saving"
    return (total, head_end, sep, tail_start)


def truncate_array_text(text: Any, cfg: Optional[Config] = None) -> Result:
    """Pure: the same text and config give the same bytes, in any order, in any process."""
    cfg = cfg or DEFAULT
    if not isinstance(text, str):
        return Result(text, False, "skip:not_text")
    n = len(text)
    if n < cfg.min_saved_chars:
        return Result(text, False, "skip:below_floor", chars_before=n, chars_after=n)
    if n > cfg.max_text_chars:
        return Result(text, False, "skip:too_big", chars_before=n, chars_after=n)
    first = _WS.match(text, 0).end()
    if text[first:first + 1] != "[":
        return Result(text, False, "skip:not_array", chars_before=n, chars_after=n)
    key = (hashlib.sha256(text.encode("utf-8", "surrogatepass")).hexdigest(), cfg.digest())
    with _MEMO_LOCK:
        plan = _MEMO.get(key)
        if plan is not None:
            _MEMO.move_to_end(key)
    hit = plan is not None
    if plan is None:
        plan = _plan(text, cfg)
        with _MEMO_LOCK:
            _MEMO[key] = plan
            while len(_MEMO) > MEMO_MAX:
                _MEMO.popitem(last=False)
    if isinstance(plan, str):
        return Result(text, False, "skip:" + plan, chars_before=n, chars_after=n, memo_hit=hit)
    total, head_end, sep, tail_start = plan
    omitted = total - max(1, cfg.keep_head) - max(1, cfg.keep_tail)
    out = text[:head_end] + sep + _marker_json(omitted, total) + sep + text[tail_start:]
    return Result(out, True, "truncated", total, omitted, n, len(out), hit)


# ----------------------------------------------------------------- the request body


def new_summary() -> dict:
    """Counts and sizes only. No text, no tool input, no result content is ever put in here."""
    return {"seen": 0, "candidates": 0, "would_apply": 0, "applied": 0, "chars_before": 0,
            "chars_after": 0, "omitted": 0, "skips": {}, "tools": [], "memo_hits": 0,
            "thinking_in_history": False, "error": False}


def _skip(s: dict, why: str) -> None:
    s["skips"][why] = s["skips"].get(why, 0) + 1
    return None


def _result_block(b: dict, name: Optional[str], mode: str, cfg: Config, s: dict,
                  literal: frozenset = frozenset()) -> Optional[dict]:
    """The replacement for one `tool_result` block, or None to leave it alone."""
    s["seen"] += 1
    if name is not None and name in literal:
        return _skip(s, "literal")
    if b.get("is_error"):
        return _skip(s, "is_error")
    c = b.get("content")
    if isinstance(c, str):
        pieces = [c]
    elif isinstance(c, list) and c and all(isinstance(x, dict) and x.get("type") == "text"
                                           and isinstance(x.get("text"), str) for x in c):
        pieces = [x["text"] for x in c]
    else:
        return _skip(s, "not_text")
    allowed = tool_allowed(name, cfg.tools)
    if mode == "on" and not allowed:
        return _skip(s, "denied_tool" if name else "unknown_tool")   # nothing to apply: do not parse
    results = [truncate_array_text(p, cfg) for p in pieces]
    s["memo_hits"] += sum(1 for r in results if r.memo_hit)
    for r in results:
        if not r.changed:
            _skip(s, r.reason.replace("skip:", "", 1))
    won = [r for r in results if r.changed]
    if not won:
        return None
    saved = sum(r.chars_before - r.chars_after for r in won)
    s["candidates"] += 1
    if len(s["tools"]) < 8:
        s["tools"].append({"tool": name[:64] if name else None, "allowed": allowed,
                           "total": max(r.total for r in won), "saved_chars": saved})
    if not allowed:
        return _skip(s, "denied_tool" if name else "unknown_tool")
    s["would_apply"] += 1
    s["chars_before"] += sum(r.chars_before for r in won)
    s["chars_after"] += sum(r.chars_after for r in won)
    s["omitted"] += sum(r.omitted for r in won)
    if mode != "on":
        return None
    s["applied"] += 1
    if isinstance(c, str):
        return {**b, "content": results[0].text}
    return {**b, "content": [{**x, "text": r.text} if r.changed else x for x, r in zip(c, results)]}


def _walk(body: dict, mode: str, cfg: Config, s: dict, literal: frozenset = frozenset()) -> dict:
    """Copy-on-write over the messages in order. A tool name is read only from EARLIER assistant turns, so
    block i never depends on a later block: the output for a prefix is the same however long the rest is."""
    msgs = body["messages"]
    names: dict = {}
    out = None
    for i, msg in enumerate(msgs):
        content = msg.get("content") if isinstance(msg, dict) else None
        if not isinstance(content, list):
            continue
        if msg.get("role") == "assistant":
            for b in content:
                if not isinstance(b, dict):
                    continue
                if b.get("type") == "tool_use" and isinstance(b.get("id"), str) \
                        and isinstance(b.get("name"), str):
                    names[b["id"]] = b["name"]
                elif b.get("type") in ("thinking", "redacted_thinking"):
                    s["thinking_in_history"] = True
        elif msg.get("role") == "user":
            new = None
            for k, b in enumerate(content):
                if not (isinstance(b, dict) and b.get("type") == "tool_result"):
                    continue
                tid = b.get("tool_use_id")
                nb = _result_block(b, names.get(tid) if isinstance(tid, str) else None, mode, cfg, s, literal)
                if nb is not None:
                    new = list(content) if new is None else new
                    new[k] = nb
            if new is not None:
                out = list(msgs) if out is None else out
                out[i] = {**msg, "content": new}
    return body if out is None else {**body, "messages": out}


def rewrite_body(body: Any, *, mode: str, cfg: Optional[Config] = None, sink: Any = None,
                 session: str = "", env: Optional[Mapping[str, str]] = None,
                 req_headers: Any = None) -> tuple:
    """`(body, summary)`. The caller's own `body` unless `mode` is 'on' and a block was shortened;
    'shadow' computes everything, records it and changes nothing. Never raises."""
    s = new_summary()
    try:
        if mode not in ("shadow", "on") or not lk.is_anthropic_messages(body):
            return body, s
        lit_all, lit_names = literal_marks(req_headers)
        if lit_all:
            s["skips"]["literal"] = 1
            return body, s
        cfg = cfg or config_from_env(env)
        with lk.timed() as tm:
            out = _walk(body, mode, cfg, s, lit_names)
        if s["candidates"] or s["applied"]:
            applied = s["applied"] > 0
            action = "apply" if applied else "shadow"
            est = s["chars_before"] - s["chars_after"]
            lk.emit(sink, lk.LayerEvent(
                layer=LAYER, mode=mode, action=action, applied=applied, session=session,
                est_tokens_avoided=(est // CHARS_PER_TOKEN_LOW if s["would_apply"] else None),
                est_basis=(BASIS if s["would_apply"] else None), overhead_ms=tm.ms,
                detail={**s, "config": cfg.digest(), "gross_of_cache_effects": True}))
        return out, s
    except Exception:
        s["error"] = True
        return body, s
