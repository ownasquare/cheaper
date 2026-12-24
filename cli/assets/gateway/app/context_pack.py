"""Layer 6 of the import-prune set, phase two: `context_pack`, a pure scorer with shadow numbers.

Design record and the provider facts it rests on:
docs/infra-savings/2026-12-21-import-prune-set-context-pack.md. Read its sections 3 to 5 before changing anything here.

WHAT IT IS
----------
A library that looks at a FINISHED Anthropic `messages` array and answers, with no model and no network:

  * which tool exchanges (one `tool_use` plus its `tool_result`) could in principle be shrunk to a one-line marker;
  * which of them must never be touched, and why (`protected`, with the reasons);
  * what each candidate scores on four inputs (recency, user reference, model reference, density);
  * what removing the lowest-scoring ones WOULD have saved, net of the prompt-cache write it would cause.

WHAT IT IS NOT
--------------
  * Not a packer in the spec's sense. The gateway does not assemble context, it cannot reorder an array without
    breaking `tool_use`/`tool_result` order and the cached prefix, and it has no model to write a summary. The only
    operation that keeps the structure intact is replacing a `tool_result`'s `content` with a marker, which is what the
    provider's own `clear_tool_uses` edit does. Messages, thinking, text and `system`/`tools` are never candidates.
  * Not wired. Nothing in `app/` imports this module. There is no `apply`: `shadow_plan` returns a `Plan` and never a
    body. `preview_body` builds a changed COPY for the tests that prove the structure survives; no gateway path calls it.
  * Not a saver. The numbers it reports are what a drop WOULD have netted. `plan_event` carries them in `detail` and
    leaves `est_tokens_avoided` unset, so nothing here can be mistaken for an avoided-tokens figure.

THE MODE IS AN ARGUMENT
-----------------------
`layer_kit.layer_mode` returns "off" for a name that is not in `layer_kit.LAYERS`, and registering a name breaks three
tests that pin that tuple (see the doc, section 5.1). So the caller passes `mode`; anything but "shadow" or "on" returns
None and does no work. "on" behaves exactly like "shadow" because there is no apply.

HONEST NUMBERS
--------------
Tokens are estimated from characters (no tokenizer is available): 4 characters per token for what is removed and 3 for the
tail that must be rewritten, so every net figure is a LOWER BOUND. With no `rates` the dollar fields are None, never a
guess. An unknown cache state is priced as warm, because assuming a free drop would flatter the layer.

Every weight and threshold below is a starting value, not a measured optimum. The `outcome` input is None because no
per-block outcome data exists (the learning store keeps one row per human turn and is off by default).

Never raises: `shadow_plan` returns a `Plan` with `blocked` set on any fault.
"""

from __future__ import annotations

import hashlib
import math
import re
import zlib
from collections import Counter
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional

import cache_prefix as cp
import layer_kit as lk

LAYER = "context_pack"
MODES = ("off", "shadow", "on")

# --- estimator (characters, not tokens): the saving is under-counted, the penalty over-counted -------------------
CHARS_PER_TOKEN_LOW = 4.0
CHARS_PER_TOKEN_HIGH = 3.0
EST_BASIS = "chars/4 for tokens removed, chars/3 for the rewritten tail (a lower bound on the net)"

# --- bounds: the work is linear and capped, so the 200 ms budget holds -------------------------------------------
MAX_TOTAL_CHARS = 8_000_000
MAX_MESSAGES = 20_000
MAX_EXCHANGES = 2_000
KEY_SCAN_CHARS = 2_000          # how much of a result is read for reference keys
ERROR_SCAN_CHARS = 4_000        # how much of a result is read for error and open-item markers
DENSITY_SAMPLE = 4_000          # how much of a result is compressed for the density input
LATER_SCAN_CHARS = 4_000        # how much of one later message is read for tokens
INPUT_STRING_CHARS = 300        # how much of one tool_use input string is read
MAX_KEYS = 24
MAX_TOKENS_PER_MESSAGE = 2_000
MIN_TOKEN_CHARS = 6
COMMON_KEY_SHARE = 0.30         # a key found in more than this share of exchanges says nothing
COMMON_KEY_MIN_EXCHANGES = 5

# --- starting values, NOT measured optima ------------------------------------------------------------------------
DEFAULT_WEIGHTS = {"recency": 0.35, "user_reference": 0.30, "model_reference": 0.20, "density": 0.15}
HALF_LIFE = 8                   # exchanges
KEEP_RECENT = 3                 # the same as the trim layer's conservative keep
MIN_BLOCK_TOKENS = 200
THRESHOLD = 0.35
TTL_SECONDS = cp.TTL_SECONDS    # 300; a 1h cache_control ttl on the request raises it to 3600
TTL_1H_SECONDS = 3600

_THINKING = frozenset({"thinking", "redacted_thinking"})
_TOKEN_RE = re.compile(r"[A-Za-z0-9_./\\-]{6,}")
_SPECIFIC_RE = re.compile(r"[_/\\.0-9]|[a-z][A-Z]")      # a separator, a digit, or a camelCase seam
_SPLIT_RE = re.compile(r"[/\\.\-]")
_PATH_SPLIT_RE = re.compile(r"[/\\]")
# Over-protective on purpose: a false protect costs a missed saving, a false drop costs a re-fetch or a wrong answer.
_ERROR_RE = re.compile(
    r"traceback \(most recent call last\)|\berror:|\bexception\b|\bfatal\b|\bpanic:|segmentation fault"
    r"|exit code [1-9]|exited with [1-9]|command not found|permission denied|\bfailed\b", re.I)
_OPEN_RE = re.compile(r"\bTODO\b|\bFIXME\b|- \[ \]|in_progress|\bpending\b", re.I)
# A case-insensitive alternation over 4,000 characters costs ~0.2 ms; a substring test costs microseconds. The
# precheck runs first and the precise regex only when it hits, so the common (clean) result is cheap.
_ERROR_PRE = ("traceback", "error:", "exception", "fatal", "panic:", "segmentation fault", "exit code",
              "exited with", "command not found", "permission denied", "failed")
_OPEN_PRE = ("todo", "fixme", "- [ ]", "in_progress", "pending")

PROTECTED_REASONS = ("thinking_prefix", "recent", "error", "open_item", "keep_tool",
                     "client_breakpoint", "non_text", "too_small")


# ------------------------------------------------------------------------------------------------ small helpers


def _tok_low(chars: int) -> int:
    return int(max(0, chars) / CHARS_PER_TOKEN_LOW)


def _tok_high(chars: int) -> int:
    return int(math.ceil(max(0, chars) / CHARS_PER_TOKEN_HIGH))


def _chars(obj: Any, depth: int = 0) -> int:
    """Characters of every string value, a bounded walk. Keys are not counted: this is an estimate."""
    if depth > 8:
        return 0
    if isinstance(obj, str):
        return len(obj)
    if isinstance(obj, dict):
        return sum(_chars(v, depth + 1) for v in obj.values())
    if isinstance(obj, list):
        return sum(_chars(v, depth + 1) for v in obj)
    return 0


def _strings(obj: Any, depth: int = 0, budget: Optional[list] = None) -> Iterable[str]:
    """The string leaves of a JSON value, at most 50 of them, each cut to INPUT_STRING_CHARS."""
    if budget is None:
        budget = [50]
    if depth > 3 or budget[0] <= 0:
        return
    if isinstance(obj, str):
        budget[0] -= 1
        yield obj[:INPUT_STRING_CHARS]
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v, depth + 1, budget)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v, depth + 1, budget)


def _result_text(content: Any) -> tuple:
    """`(text, non_text)` of a tool_result's `content`. `non_text` is True when anything but text is in it."""
    if isinstance(content, str):
        return content, False
    if content is None:
        return "", False
    if isinstance(content, list):
        parts, non_text = [], False
        for b in content:
            if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
                parts.append(b["text"])
            else:
                non_text = True
        return "\n".join(parts), non_text
    return "", True


def _error_hit(head: str) -> bool:
    low = head.lower()
    return any(s in low for s in _ERROR_PRE) and _ERROR_RE.search(head) is not None


def _open_hit(head: str) -> bool:
    low = head.lower()
    return any(s in low for s in _OPEN_PRE) and _OPEN_RE.search(head) is not None


def _specific(raw: str) -> bool:
    """A token worth matching on: a path, a dotted or snake_case name, something with a digit, or camelCase.
    A plain lowercase word ("function", "message") is not, so ordinary prose cannot create a reference."""
    return _SPECIFIC_RE.search(raw) is not None


def _keys(text: str, limit: int) -> list:
    out: list = []
    seen: set = set()
    for m in _TOKEN_RE.finditer(text):
        raw = m.group().strip("./\\-")
        if len(raw) < MIN_TOKEN_CHARS or not _specific(raw):
            continue
        low = raw.lower()
        if low in seen:
            continue
        seen.add(low)
        out.append(low)
        if len(out) >= limit:
            break
    return out


def _variants(key: str) -> set:
    """The forms of a key that count as a mention: itself, the file name of a path, and the long parts of a dotted
    or snake_case name. So `src/app/context_pack.py` is mentioned by `context_pack.py` and by `context_pack`."""
    v = {key}
    if "/" in key or "\\" in key:
        v.add(_PATH_SPLIT_RE.split(key)[-1])
    for p in _SPLIT_RE.split(key):
        if len(p) >= MIN_TOKEN_CHARS and ("_" in p or any(c.isdigit() for c in p)):
            v.add(p)
    return {x for x in v if len(x) >= MIN_TOKEN_CHARS}


def _expand(text: str) -> set:
    out: set = set()
    for k in _keys(text[:LATER_SCAN_CHARS], MAX_TOKENS_PER_MESSAGE):
        out |= _variants(k)
    return out


def reference_hits(keys: Iterable[str], later_tokens: set) -> int:
    """How many of `keys` are mentioned in a later text, given that text's expanded token set (`_expand`).

    The primitive `prune` calls lexical overlap with the current request and `relevance_decay` calls "referenced": one
    definition, no model. A key counts once however many forms of it appear."""
    if not later_tokens:
        return 0
    return sum(1 for k in keys if any(v in later_tokens for v in _variants(k)))


def marker_text(tokens_low: int, digest8: str) -> str:
    """What a selected result's content would become: a pure function of the original content, so a block gets the same
    bytes on every request."""
    return f"[cheaper context_pack: result omitted, ~{tokens_low} tokens, sha {digest8}]"


_MARKER_CHARS = len(marker_text(10_000, "0" * 8))


# ------------------------------------------------------------------------------------------------- segmentation


@dataclass(frozen=True)
class Exchange:
    order: int                  # 0 is the oldest exchange
    use_msg: int                # index of the assistant message holding the tool_use
    result_msg: int             # index of the user message holding the tool_result
    result_idx: int             # index of the tool_result block in that message's content
    tool_use_id: str
    tool_name: str
    chars: int                  # characters of the result's text
    non_text: bool
    is_error: bool
    error_hit: bool
    open_hit: bool
    has_cache_control: bool
    zratio: Optional[float]     # compressed over raw size of the first DENSITY_SAMPLE characters
    hits_user: int
    hits_model: int


@dataclass(frozen=True)
class Segmentation:
    exchanges: tuple
    blocked: Optional[str]
    last_thinking_msg: int      # -1 when no message carries a thinking block
    msg_chars: tuple
    total_chars: int


def _blocked(reason: str) -> Segmentation:
    return Segmentation((), reason, -1, (), 0)


def _blocks(content: Any) -> list:
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _text_blocks_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n".join(b["text"] for b in _blocks(content)
                     if b.get("type") == "text" and isinstance(b.get("text"), str))


def _model_tokens(msg: dict) -> set:
    parts = [_text_blocks_text(msg.get("content"))]
    for b in _blocks(msg.get("content")):
        if b.get("type") == "tool_use":
            parts.extend(_strings(b.get("input")))
    return _expand("\n".join(parts))


def segment(body: Any) -> Segmentation:
    """The tool exchanges of `body["messages"]`, or a `blocked` reason. Pure; never raises on odd input.

    Fails closed: a `tool_use` without a matching `tool_result` in the next message, or a `tool_result` with no
    `tool_use` before it, blocks the whole request, so an unmatched pair is never scored, let alone selected."""
    if not isinstance(body, dict):
        return _blocked("not_a_dict")
    msgs = body.get("messages")
    if not isinstance(msgs, list) or not msgs:
        return _blocked("no_messages")
    if len(msgs) > MAX_MESSAGES:
        return _blocked("too_large")
    if any(not isinstance(m, dict) for m in msgs):
        return _blocked("malformed_messages")
    msg_chars = tuple(_chars(m.get("content")) for m in msgs)
    total = sum(msg_chars)
    if total > MAX_TOTAL_CHARS:
        return _blocked("too_large")

    last_thinking = -1
    pending: list = []
    consumed: set = set()
    for i, m in enumerate(msgs):
        blocks = _blocks(m.get("content"))
        if any(b.get("type") in _THINKING for b in blocks):
            last_thinking = i
        role = m.get("role")
        uses = [b for b in blocks if b.get("type") == "tool_use"] if role == "assistant" else []
        results_here = [b for b in blocks if b.get("type") == "tool_result"] if role == "user" else []
        if results_here and i not in consumed:
            return _blocked("malformed_tool_pairs")
        if not uses:
            continue
        ids = [u.get("id") for u in uses]
        if any(not isinstance(x, str) or not x for x in ids) or len(set(ids)) != len(ids):
            return _blocked("malformed_tool_pairs")
        nxt = msgs[i + 1] if i + 1 < len(msgs) else None
        if not isinstance(nxt, dict) or nxt.get("role") != "user":
            return _blocked("malformed_tool_pairs")
        ncontent = nxt.get("content")
        res = [(idx, b) for idx, b in enumerate(ncontent if isinstance(ncontent, list) else [])
               if isinstance(b, dict) and b.get("type") == "tool_result"]
        rids = [b.get("tool_use_id") for _, b in res]
        if len(rids) != len(ids) or set(rids) != set(ids):
            return _blocked("malformed_tool_pairs")
        consumed.add(i + 1)
        by_id = {u["id"]: u for u in uses}
        for idx, b in res:
            u = by_id[b["tool_use_id"]]
            content = b.get("content")
            text, non_text = _result_text(content)
            head = text[:ERROR_SCAN_CHARS]
            sample = text[:DENSITY_SAMPLE].encode("utf-8", "replace")
            zratio = (len(zlib.compress(sample, 1)) / len(sample)) if len(sample) >= 64 else None
            keys: list = []
            for s in _strings(u.get("input")):
                keys.extend(_keys(s, MAX_KEYS))
            keys.extend(_keys(text[:KEY_SCAN_CHARS], MAX_KEYS))
            pending.append({
                "result_msg": i + 1, "result_idx": idx, "use_msg": i, "id": b["tool_use_id"],
                "name": u.get("name") if isinstance(u.get("name"), str) else "",
                "chars": len(text), "non_text": non_text, "is_error": b.get("is_error") is True,
                "error_hit": _error_hit(head), "open_hit": _open_hit(head),
                "cc": "cache_control" in b or (isinstance(content, list) and any(
                    isinstance(x, dict) and "cache_control" in x for x in content)),
                "zratio": zratio, "keys": list(dict.fromkeys(keys))[:MAX_KEYS]})
    if len(pending) > MAX_EXCHANGES:
        return _blocked("too_many_exchanges")
    if not pending:
        return Segmentation((), "no_exchanges", last_thinking, msg_chars, total)

    # A key found in most exchanges (a common path, a shared prefix) says nothing about any one of them.
    n = len(pending)
    if n >= COMMON_KEY_MIN_EXCHANGES:
        df = Counter(k for p in pending for k in set(p["keys"]))
        common = {k for k, c in df.items() if c / n > COMMON_KEY_SHARE}
        if common:
            for p in pending:
                p["keys"] = [k for k in p["keys"] if k not in common]

    # Who mentions an exchange later? Walk the array from the end, keeping the tokens of the messages after it.
    # User-role text counts as the user's, which includes harness text riding in a tool_result message: that only
    # adds hits, which keeps more. The LATEST HUMAN TURN (a user message with text and no tool_result) counts wherever
    # it sits, even before the exchange: the model is still acting on that request. The model's immediate comment on
    # a result is left out of `model_reference`: it quotes the result and says nothing about later need.
    by_result: dict = {}
    for p in pending:
        by_result.setdefault(p["result_msg"], []).append(p)
    u_set: set = set()
    m_set: set = set()
    for i in range(len(msgs) - 1, -1, -1):
        blocks = _blocks(msgs[i].get("content"))
        if msgs[i].get("role") == "user" and _text_blocks_text(msgs[i].get("content")) \
                and not any(b.get("type") == "tool_result" for b in blocks):
            u_set |= _expand(_text_blocks_text(msgs[i].get("content")))
            break
    for i in range(len(msgs) - 1, -1, -1):
        for p in by_result.get(i, ()):
            p["hits_user"] = reference_hits(p["keys"], u_set)
            p["hits_model"] = reference_hits(p["keys"], m_set)
        if msgs[i].get("role") == "user":
            u_set |= _expand(_text_blocks_text(msgs[i].get("content")))
        if i + 1 < len(msgs) and msgs[i + 1].get("role") == "assistant":
            m_set |= _model_tokens(msgs[i + 1])

    exchanges = tuple(
        Exchange(order=o, use_msg=p["use_msg"], result_msg=p["result_msg"], result_idx=p["result_idx"],
                 tool_use_id=p["id"], tool_name=p["name"], chars=p["chars"], non_text=p["non_text"],
                 is_error=p["is_error"], error_hit=p["error_hit"], open_hit=p["open_hit"],
                 has_cache_control=p["cc"], zratio=p["zratio"],
                 hits_user=p["hits_user"], hits_model=p["hits_model"])
        for o, p in enumerate(sorted(pending, key=lambda q: (q["result_msg"], q["result_idx"]))))
    return Segmentation(exchanges, None, last_thinking, msg_chars, total)


# ----------------------------------------------------------------------------------------------------- scoring


@dataclass(frozen=True)
class Scored:
    ex: Exchange
    protected: tuple            # reasons; empty means a candidate
    inputs: dict                # recency, user_reference, model_reference, density, outcome (None)
    score: float
    tokens_low: int             # the result's size, low estimate
    removed_low: int            # what replacing it with the marker would remove, low estimate


def _clean_weights(weights: Optional[Mapping[str, float]]) -> dict:
    w = dict(DEFAULT_WEIGHTS)
    for k, v in (weights or {}).items():
        if k in w and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) and v >= 0:
            w[k] = float(v)
    return w


def score_exchanges(seg: Segmentation, *, keep_recent: int = KEEP_RECENT, keep_tools: Iterable[str] = (),
                    min_block_tokens: int = MIN_BLOCK_TOKENS, weights: Optional[Mapping[str, float]] = None,
                    half_life: float = HALF_LIFE) -> list:
    """One `Scored` per exchange, protected ones included (with their reasons)."""
    w = _clean_weights(weights)
    keep = frozenset(keep_tools)
    n = len(seg.exchanges)
    hl = half_life if half_life and half_life > 0 else HALF_LIFE
    out = []
    for ex in seg.exchanges:
        reasons = []
        if ex.result_msg < seg.last_thinking_msg:
            reasons.append("thinking_prefix")
        if ex.order >= n - max(0, keep_recent):
            reasons.append("recent")
        if ex.is_error or ex.error_hit:
            reasons.append("error")
        if ex.open_hit:
            reasons.append("open_item")
        if ex.tool_name in keep:
            reasons.append("keep_tool")
        if ex.has_cache_control:
            reasons.append("client_breakpoint")
        if ex.non_text:
            reasons.append("non_text")
        tokens_low = _tok_low(ex.chars)
        if tokens_low < min_block_tokens:
            reasons.append("too_small")
        age = n - 1 - ex.order
        inputs = {
            "recency": 0.5 ** (age / hl),
            "user_reference": min(1.0, ex.hits_user / 3.0),
            "model_reference": min(1.0, ex.hits_model / 3.0),
            "density": None if ex.zratio is None else min(1.0, ex.zratio / 0.5),
            "outcome": None,
        }
        num = den = 0.0
        for k, wt in w.items():
            x = inputs.get(k)
            if x is not None and wt > 0:
                num += wt * x
                den += wt
        score = num / den if den else 0.0
        removed = max(0, tokens_low - _tok_low(_MARKER_CHARS))
        out.append(Scored(ex, tuple(reasons), inputs, score, tokens_low, removed))
    return out


def select(scored: list, *, threshold: float = THRESHOLD, must_remove_tokens: Optional[int] = None) -> tuple:
    """`(chosen, shortfall)`. Lowest score first among candidates (larger first on a tie, so fewer drops are needed).

    With `must_remove_tokens` (a request over a stated window): take candidates until that many tokens would go;
    `shortfall` is what the candidates could not cover. Without it: every candidate under `threshold`."""
    cands = sorted((s for s in scored if not s.protected), key=lambda s: (s.score, -s.tokens_low, s.ex.order))
    if must_remove_tokens is not None and must_remove_tokens > 0:
        chosen, got = [], 0
        for s in cands:
            if got >= must_remove_tokens:
                break
            chosen.append(s)
            got += s.removed_low
        return chosen, max(0, must_remove_tokens - got)
    return [s for s in cands if s.score < threshold], 0


# ------------------------------------------------------------------------------------------------ accounting


def _ttl_seconds(obj: Any, depth: int = 0) -> int:
    """3600 when any cache_control on the request asks for the 1-hour lifetime, else the 5-minute default."""
    if depth > 5:
        return TTL_SECONDS
    if isinstance(obj, dict):
        cc = obj.get("cache_control")
        if isinstance(cc, dict) and cc.get("ttl") == "1h":
            return TTL_1H_SECONDS
        for k in ("tools", "system", "messages", "content"):
            if _ttl_seconds(obj.get(k), depth + 1) == TTL_1H_SECONDS:
                return TTL_1H_SECONDS
    elif isinstance(obj, list):
        for x in obj:
            if _ttl_seconds(x, depth + 1) == TTL_1H_SECONDS:
                return TTL_1H_SECONDS
    return TTL_SECONDS


def cache_state(body: Any, gap_seconds: Optional[float], ttl_seconds: Optional[int] = None) -> str:
    """`none` (no cache_control anywhere: there is no prefix to lose), `cold` (the gap since the session's previous call
    is past the lifetime), `warm`, or `unknown` (no gap supplied). The gap is a poor cold signal: of the calls that
    arrive after five minutes, 95% still read the cache (step-one measurement), so `cold` is credited only on a gap."""
    if cp.count_breakpoints(body) == 0:
        return "none"
    if gap_seconds is None:
        return "unknown"
    ttl = ttl_seconds if ttl_seconds else _ttl_seconds(body)
    return "cold" if max(0.0, float(gap_seconds)) > ttl else "warm"


def net_effect(removed_tokens: int, tail_tokens: int, state: str, rates: Optional[Mapping[str, Any]]) -> Optional[dict]:
    """What removing `removed_tokens` would net, in dollars, given the `tail_tokens` that follow the first change.

    `rates` is per million tokens: `{"in", "cacheRead", "cacheWrite"}` (what `pricing.rates_for` returns). None when the
    rates are missing: an unknown price stays unknown. `unknown` is priced as `warm`.

      none          this call saves R*in; so does every later call (no prefix exists to rewrite)
      cold          this call saves R*write (the whole prompt is rewritten anyway); later calls save R*read
      warm/unknown  this call saves R*read and pays T*(write-read) to rewrite the tail; later calls save R*read

    `break_even_calls` is how many LATER calls bring the total to zero (0 when it never goes negative, None when it
    never pays)."""
    try:
        pin, pread, pwrite = (float(rates[k]) / 1e6 for k in ("in", "cacheRead", "cacheWrite"))
    except Exception:
        return None
    r, t = max(0, int(removed_tokens)), max(0, int(tail_tokens))
    st = "warm" if state == "unknown" else state
    if r == 0:
        this_call = later = penalty = 0.0
    elif st == "none":
        this_call, later, penalty = r * pin, r * pin, 0.0
    elif st == "cold":
        this_call, later, penalty = r * pwrite, r * pread, 0.0
    else:
        penalty = t * (pwrite - pread)
        this_call, later = r * pread - penalty, r * pread
    if this_call >= 0:
        be: Optional[int] = 0
    elif later <= 0:
        be = None
    else:
        be = int(math.ceil(-this_call / later - 1e-9))      # float noise must not add a call
    return {
        "state": state, "this_call_usd": this_call, "later_call_usd": later, "tail_penalty_usd": penalty,
        "break_even_calls": be,
        "net_input_equiv_tokens": int(round(this_call / pin)) if pin > 0 else None,
    }


# ------------------------------------------------------------------------------------------------------ plan


@dataclass
class Plan:
    mode: str
    blocked: Optional[str] = None
    exchanges: int = 0
    candidates: int = 0
    protected: dict = field(default_factory=dict)       # reason -> exchanges carrying it
    selected: int = 0
    selected_orders: tuple = ()
    removed_tokens_low: int = 0
    tail_tokens_high: int = 0
    first_change_msg: Optional[int] = None
    cache_state: str = "unknown"
    net: Optional[dict] = None
    fit_shortfall_tokens: int = 0
    score_bins: tuple = (0, 0, 0, 0, 0)                 # candidates by score: [0,.2) [.2,.4) [.4,.6) [.6,.8) [.8,1]
    threshold: float = THRESHOLD
    weights: dict = field(default_factory=dict)
    overhead_ms: Optional[float] = None
    marks: tuple = ()                                   # (result_msg, result_idx, marker): for preview_body only

    def to_dict(self) -> dict:
        """Counts, sizes and reasons only. No text, no hash, no id of the request's content."""
        d = {k: getattr(self, k) for k in (
            "mode", "blocked", "exchanges", "candidates", "protected", "selected", "removed_tokens_low",
            "tail_tokens_high", "first_change_msg", "cache_state", "net", "fit_shortfall_tokens", "threshold",
            "weights", "overhead_ms")}
        d["selected_orders"] = list(self.selected_orders)
        d["score_bins"] = list(self.score_bins)
        d["layer"], d["estimator"] = LAYER, EST_BASIS
        return d


def _bin(score: float) -> int:
    return min(4, max(0, int(score * 5)))


def shadow_plan(body: Any, *, mode: str = "off", rates: Optional[Mapping[str, Any]] = None,
                gap_seconds: Optional[float] = None, ttl_seconds: Optional[int] = None,
                keep_recent: int = KEEP_RECENT, keep_tools: Iterable[str] = (),
                min_block_tokens: int = MIN_BLOCK_TOKENS, threshold: float = THRESHOLD,
                must_remove_tokens: Optional[int] = None, weights: Optional[Mapping[str, float]] = None,
                half_life: float = HALF_LIFE) -> Optional[Plan]:
    """What the layer WOULD do to `body`. None when `mode` is not "shadow" or "on" (nothing is read). Never raises;
    never returns or modifies a body."""
    if mode not in ("shadow", "on"):
        return None
    try:
        with lk.timed() as t:
            plan = _plan(body, mode, rates, gap_seconds, ttl_seconds, keep_recent, keep_tools, min_block_tokens,
                         threshold, must_remove_tokens, weights, half_life)
        plan.overhead_ms = round(t.ms, 3)
        return plan
    except Exception:
        return Plan(mode=mode, blocked="error")


def _plan(body, mode, rates, gap_seconds, ttl_seconds, keep_recent, keep_tools, min_block_tokens, threshold,
          must_remove_tokens, weights, half_life) -> Plan:
    w = _clean_weights(weights)
    seg = segment(body)
    if seg.blocked:
        return Plan(mode=mode, blocked=seg.blocked, weights=w, threshold=threshold)
    scored = score_exchanges(seg, keep_recent=keep_recent, keep_tools=keep_tools, min_block_tokens=min_block_tokens,
                             weights=w, half_life=half_life)
    chosen, shortfall = select(scored, threshold=threshold, must_remove_tokens=must_remove_tokens)
    prot = Counter(r for s in scored for r in s.protected)
    cands = [s for s in scored if not s.protected]
    bins = [0] * 5
    for s in cands:
        bins[_bin(s.score)] += 1
    plan = Plan(mode=mode, exchanges=len(scored), candidates=len(cands), protected=dict(prot), threshold=threshold,
                weights=w, score_bins=tuple(bins), fit_shortfall_tokens=shortfall,
                cache_state=cache_state(body, gap_seconds, ttl_seconds))
    if not chosen:
        plan.net = net_effect(0, 0, plan.cache_state, rates)
        return plan
    chosen.sort(key=lambda s: s.ex.order)
    removed = sum(s.removed_low for s in chosen)
    first = min(s.ex.result_msg for s in chosen)
    tail = max(0, _tok_high(sum(seg.msg_chars[first:])) - removed)
    marks = []
    for s in chosen:
        blk = body["messages"][s.ex.result_msg]["content"][s.ex.result_idx]
        text, _ = _result_text(blk.get("content"))
        digest = hashlib.sha256(text.encode("utf-8", "replace")).hexdigest()[:8]
        marks.append((s.ex.result_msg, s.ex.result_idx, marker_text(s.tokens_low, digest)))
    plan.selected, plan.selected_orders = len(chosen), tuple(s.ex.order for s in chosen)
    plan.removed_tokens_low, plan.tail_tokens_high, plan.first_change_msg = removed, tail, first
    plan.net = net_effect(removed, tail, plan.cache_state, rates)
    plan.marks = tuple(marks)
    return plan


def plan_event(plan: Plan, session: str = "") -> lk.LayerEvent:
    """A `LayerEvent` for a sink. `applied` is False and `est_tokens_avoided` is None by construction: the hypothetical
    numbers live in `detail["shadow"]` so no reader can sum them into an avoided-tokens figure."""
    return lk.LayerEvent(
        layer=LAYER, mode="shadow", action=f"skip:{plan.blocked}" if plan.blocked else "shadow", applied=False,
        session=session, reason=plan.blocked or "", est_tokens_avoided=None, est_basis=None, observed=None,
        overhead_ms=plan.overhead_ms, detail={"shadow": plan.to_dict()})


def preview_body(body: dict, plan: Plan) -> dict:
    """A COPY of `body` with each selected result's content replaced by its marker. For tests that prove the structure
    survives (same messages, roles, ids and order; nothing else touched). No gateway path calls it. `body` is not mutated."""
    msgs = list(body["messages"])
    for rmsg, ridx, marker in plan.marks:
        m = dict(msgs[rmsg])
        content = list(m["content"])
        content[ridx] = {**content[ridx], "content": marker}
        m["content"] = content
        msgs[rmsg] = m
    out = dict(body)
    out["messages"] = msgs
    return out


__all__ = ["LAYER", "Plan", "Exchange", "Segmentation", "Scored", "segment", "score_exchanges", "select",
           "reference_hits", "net_effect", "cache_state", "shadow_plan", "plan_event", "preview_body", "marker_text",
           "PROTECTED_REASONS", "DEFAULT_WEIGHTS"]
