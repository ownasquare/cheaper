"""Layer `block_merge` (multi-line set, spec section 5), PHASE TWO: a MEASUREMENT-ONLY library.

It records what shortening a repeated opening between ADJACENT text blocks of one message would save. It never changes a
request: `shadow` and `on` both return the caller's own body object (`on` is clamped to `shadow`, and the event says so).
Nothing in `app/` calls it. Feasibility, premises and the owner decisions:
docs/infra-savings/2026-12-21-multiline-set-block-merge.md.

THE UNIT, AND WHY IT IS LOCAL
  Two or more consecutive plain `text` blocks in ONE message whose texts start with the same lines. The shortened form
  (`render_run`) keeps the first block whole and opens every later block with a one-line label
  ("[The first 12 lines are the same as in the first similar text above.]") followed by its own remaining lines. No block
  is removed, merged or reordered, so no `tool_use` / `tool_result` pairing, block count or `cache_control` position moves.
  The decision reads ONE message's blocks and nothing else, so it is a pure function of that message's content: a client
  that resends its history gets the same decision for the same message on every turn (prefix-stable by construction,
  no session state, no activation index). A bounded in-memory memo only saves time; it keeps counts, never text.

WHERE A PLAN CAN BE CLAIMED (zones)
  `user_text` only. Counted and never claimed: `assistant_text` (the model's own signed turns), `system` (the cached
  head), `tool_result_inner` (text the model copies into its next tool call) and `tool_result_pair` (adjacent
  `tool_result` blocks: each needs its own `tool_use_id`, so they are never merged with each other).
  A block with any key beyond `type`, `text` and `cache_control` (for example `citations`) ends a run.
  `cache_control` is IGNORED by the decision and stays on its block: clients move that marker every turn, so a rule that
  reacted to it would flip the output on the next request.

STANDS DOWN (reported as `blocked_by`, nothing is claimed): a thinking or redacted_thinking block anywhere in the history,
or thinking requested. Models with preserved thinking fail a prefix check when an earlier message changes after a thinking
block was produced, and a gateway rewrite that is not applied identically on every later request (a restart, a rules
change, the kill switch) is exactly that change.

NUMBERS ARE ESTIMATES (there is no tokenizer in the tree). Saved text is credited at 4.5 chars/token (HIGH for prose and
code, so fewer tokens are credited; NOT high for a long run of one character such as a rule or padding, which can tokenise
to far fewer tokens, so such text can be over-credited), the label is charged at 3.0 chars/token (LOW, so more are charged),
per later block. The prefix is
cut at the last line break, a run must net >= 40 tokens after labels (spec 5.3), a net loss is never reported as saving.
`layer_kit.est_tokens` (3.5, deliberately high) is NOT used for savings.

KILL SWITCHES: CHEAPER_LAYER_BLOCK_MERGE = off | shadow | on (default off), CHEAPER_LAYERS_DISABLE=1,
x-cheaper-layers-off: block_merge|all. NEVER RAISES: a fault leaves the body untouched and is counted.
Events carry counts, sizes and reason names only; no prompt text is stored, logged or hashed into an event.
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import threading
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import layer_kit as lk

LAYER = "block_merge"
BASIS = "est_cpt4.5_label3.0_fixed"
SAVE_CPT = 4.5                      # chars per token credited as saved (HIGH: fewer tokens credited)
LABEL_CPT = 3.0                     # chars per token charged for the label (LOW: more tokens charged)
MIN_NET_TOKENS = 40                 # spec 5.3: skip a merge that saves under 40 tokens
MAX_COMPARE_CHARS = 64_000          # only this much of a block is compared: bounds latency, can only under-count
MEMO_CAP = 2048
MEMO_MAX_RUNS = 64                  # a sequence with more runs than this is recomputed, never kept (bounds an entry)
_SALT = os.urandom(16)

ZONES = ("user_text", "assistant_text", "system", "tool_result_inner", "tool_result_pair")
CLAIMABLE = ("user_text",)
_PLAIN_KEYS = frozenset({"type", "text", "cache_control"})
_THINKING = frozenset({"thinking", "redacted_thinking"})

LABEL_RE = re.compile(r"\A\[The first (?:(\d+) lines are|line is) the same as in the first similar text above\.\]\n")


def label(lines: int) -> str:
    """The one-line reference that opens every later block of a run. Unambiguous without counting: the lines it names
    are the opening of the first similar text above, which is shown whole."""
    if lines == 1:
        return "[The first line is the same as in the first similar text above.]"
    return "[The first %d lines are the same as in the first similar text above.]" % lines


LABEL_TOK = int(math.ceil((len(label(999)) + 1) / LABEL_CPT))      # +1: the newline after the label; derived, not chosen
MIN_PAIR_CHARS = int(math.ceil((LABEL_TOK + 1) * SAVE_CPT))        # a shared opening shorter than this cannot beat its label


def _p_tokens(chars: int) -> int:
    return int(chars / SAVE_CPT)


def _net(blocks: int, prefix_chars: int) -> int:
    return (blocks - 1) * (_p_tokens(prefix_chars) - LABEL_TOK)


def _cpl(a: str, b: str) -> int:
    """Length of the common prefix of two strings, by bisection over slice equality (C speed, no per-char loop)."""
    n = min(len(a), len(b))
    if n == 0 or a[0] != b[0]:
        return 0
    if a[:n] == b[:n]:
        return n
    lo, hi = 1, n                    # a[:lo] == b[:lo] and a[:hi] != b[:hi]
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if a[:mid] == b[:mid]:
            lo = mid
        else:
            hi = mid
    return lo


def _cut_lines(text: str, upto: int) -> int:
    """Largest p <= upto with p == 0 or text[p-1] == newline: the shared opening is whole lines only."""
    q = text.rfind("\n", 0, upto)
    return q + 1 if q >= 0 else 0


def _form_runs(texts: list) -> tuple:
    """Left to right over ONE maximal sequence of comparable blocks. Returns (runs, pairs, identical, below, noline) where
    runs is [(start, blocks, prefix_chars)]. Greedy and causal: a run grows while its net does not fall."""
    runs: list = []
    pairs = identical = below = noline = 0
    counted = -1                                         # the last adjacent pair already counted: each pair counts once
    i, total = 0, len(texts)
    while i < total - 1:
        a, b = texts[i], texts[i + 1]
        c = _cpl(a, b)
        p = _cut_lines(a, c)
        if i > counted:
            pairs += 1
            counted = i
            if c == len(a) == len(b) and c < MAX_COMPARE_CHARS:      # a truncated pair is not known to be identical
                identical += 1
            if c - p >= MIN_PAIR_CHARS:
                noline += 1                              # shared characters after the last shared line break are unusable
        if p < MIN_PAIR_CHARS:
            i += 1
            continue
        n, net = 2, _net(2, p)
        while i + n < total:
            p2 = _cut_lines(a, _cpl(a[:p], texts[i + n]))
            if i + n - 1 > counted:                      # block i+n shares with the first block, so pair (i+n-1, i+n) was seen
                pairs += 1
                counted = i + n - 1
            if p2 < MIN_PAIR_CHARS or _net(n + 1, p2) < net:
                break
            n, p, net = n + 1, p2, _net(n + 1, p2)
        if net >= MIN_NET_TOKENS:
            runs.append((i, n, p))
            i += n
        else:
            below += 1
            i += 1
    return runs, pairs, identical, below, noline


class _Memo:
    """Bounded in-memory LRU: digest of a block sequence -> the small tuple `_form_runs` returned. It holds numbers only."""

    def __init__(self, cap: int = MEMO_CAP) -> None:
        self.cap = cap
        self._d: "OrderedDict[bytes, tuple]" = OrderedDict()
        self._lock = threading.Lock()
        self.hits = 0

    def runs(self, texts: list) -> tuple:
        h = hashlib.blake2b(digest_size=12, key=_SALT)    # keyed with a per-process random value: a key is no dictionary hash
        for t in texts:
            h.update(len(t).to_bytes(8, "big"))
            h.update(t.encode("utf-8", "surrogatepass"))
        key = h.digest()
        with self._lock:
            hit = self._d.get(key)
            if hit is not None:
                self._d.move_to_end(key)
                self.hits += 1
                return hit
        res = _form_runs(texts)
        if len(res[0]) <= MEMO_MAX_RUNS:                  # the cap counts entries, so one entry must stay small
            with self._lock:
                self._d[key] = res
                while len(self._d) > self.cap:
                    self._d.popitem(last=False)
        return res

    def __len__(self) -> int:
        return len(self._d)


_MEMO = _Memo()


def _plain_text(b: Any) -> Optional[str]:
    """The text of a block that may take part in a run, else None (which ends the run)."""
    if not isinstance(b, dict) or b.get("type") != "text" or not set(b) <= _PLAIN_KEYS:
        return None
    t = b.get("text")
    if not isinstance(t, str) or not t.strip() or LABEL_RE.match(t):
        return None
    return t[:MAX_COMPARE_CHARS]


def _result_text(b: Any) -> Optional[str]:
    """The flattened text of a `tool_result` block made only of text, else None. Used to COUNT adjacent results."""
    if not isinstance(b, dict) or b.get("type") != "tool_result":
        return None
    c = b.get("content")
    if isinstance(c, str):
        return c[:MAX_COMPARE_CHARS] if c.strip() else None
    if isinstance(c, list):
        parts = [_plain_text(x) for x in c]
        if parts and all(p is not None for p in parts):
            return "".join(parts)[:MAX_COMPARE_CHARS]
    return None


def _chars(b: Any) -> int:
    """Text characters of one block (text and tool_result text only; a `tool_use` input is not counted)."""
    if isinstance(b, dict):
        if b.get("type") == "text" and isinstance(b.get("text"), str):
            return len(b["text"])
        if b.get("type") == "tool_result":
            c = b.get("content")
            if isinstance(c, str):
                return len(c)
            if isinstance(c, list):
                return sum(len(x["text"]) for x in c if isinstance(x, dict) and isinstance(x.get("text"), str))
    return 0


@dataclass(frozen=True)
class Run:
    """One planned run. Sizes only: it carries no text of the prefix."""
    zone: str
    msg: int                    # message index (-1 for `system`)
    start: int                  # block index of the first block of the run inside its list
    blocks: int
    prefix_chars: int
    prefix_lines: int
    gross_tokens: int
    label_tokens: int

    @property
    def net_tokens(self) -> int:
        return self.gross_tokens - self.label_tokens


@dataclass
class ZoneStat:
    pairs: int = 0              # adjacent pairs examined, each once: a test that expects 0 runs must also expect > 0 here
    identical: int = 0
    below_floor: int = 0
    no_line_boundary: int = 0
    runs: int = 0
    gross: int = 0
    label: int = 0

    @property
    def net(self) -> int:
        return self.gross - self.label


@dataclass
class Plan:
    zones: dict = field(default_factory=dict)
    runs: tuple = ()
    blocked_by: tuple = ()
    messages: int = 0
    blocks: int = 0
    would_net_tokens: int = 0           # the claimable zone's net, whether or not something blocks it
    exposure_tokens: Optional[int] = None

    @property
    def est_net_tokens(self) -> int:
        return 0 if self.blocked_by else self.would_net_tokens

    def detail(self) -> dict:
        d = {"messages": self.messages, "blocks": self.blocks, "blocked_by": list(self.blocked_by),
             "would_net_tokens": self.would_net_tokens, "min_net_tokens": MIN_NET_TOKENS, "label_tokens": LABEL_TOK,
             "zones": {z: {"pairs": s.pairs, "runs": s.runs, "net": s.net, "identical": s.identical,
                           "below_floor": s.below_floor, "no_line_boundary": s.no_line_boundary}
                       for z, s in self.zones.items()}}
        if self.exposure_tokens is not None:
            d["exposure_tokens"] = self.exposure_tokens      # one-time cache miss if switched on mid-session: est_tokens
        return d


def _sequences(blocks: list, fn: Callable) -> list:
    """[(start, texts)] for each maximal sequence of two or more consecutive comparable blocks."""
    out: list = []
    cur: list = []
    start = 0
    for i, b in enumerate(blocks):
        t = fn(b)
        if t is None:
            if len(cur) >= 2:
                out.append((start, cur))
            cur = []
        else:
            if not cur:
                start = i
            cur.append(t)
    if len(cur) >= 2:
        out.append((start, cur))
    return out


def _scan(zones: dict, runs: list, zone: str, msg: int, blocks: list, fn: Callable) -> None:
    st = zones[zone]
    for start, texts in _sequences(blocks, fn):
        found, pairs, identical, below, noline = _MEMO.runs(texts)
        st.pairs += pairs
        st.identical += identical
        st.below_floor += below
        st.no_line_boundary += noline
        for s, n, p in found:
            r = Run(zone, msg, start + s, n, p, texts[s][:p].count("\n"), (n - 1) * _p_tokens(p), (n - 1) * LABEL_TOK)
            runs.append(r)
            st.runs += 1
            st.gross += r.gross_tokens
            st.label += r.label_tokens


def plan_body(body: dict) -> Plan:
    """What the layer WOULD shorten in `body`. Pure: reads the body, builds numbers, returns them. May raise on a
    malformed body; `pre_forward` is the caller that never does."""
    zones = {z: ZoneStat() for z in ZONES}
    runs: list = []
    msg_chars: list = []
    nblocks = 0
    thinking = False
    sysv = body.get("system")
    if isinstance(sysv, list):
        _scan(zones, runs, "system", -1, sysv, _plain_text)
    msgs = body.get("messages") or []
    for mi, m in enumerate(msgs):
        content = m.get("content") if isinstance(m, dict) else None
        if not isinstance(content, list):
            msg_chars.append(len(content) if isinstance(content, str) else 0)
            continue
        role = m.get("role")
        nblocks += len(content)
        msg_chars.append(sum(_chars(b) for b in content))
        thinking = thinking or any(isinstance(b, dict) and b.get("type") in _THINKING for b in content)
        if role == "user":
            _scan(zones, runs, "user_text", mi, content, _plain_text)
            _scan(zones, runs, "tool_result_pair", mi, content, _result_text)
            for b in content:
                if isinstance(b, dict) and b.get("type") == "tool_result" and isinstance(b.get("content"), list):
                    _scan(zones, runs, "tool_result_inner", mi, b["content"], _plain_text)
        elif role == "assistant":
            _scan(zones, runs, "assistant_text", mi, content, _plain_text)
    blocked = (["thinking_in_history"] if thinking else []) + (["thinking_requested"] if lk.has_thinking(body) else [])
    claim = [r for r in runs if r.zone in CLAIMABLE]
    exposure = lk.est_tokens(sum(msg_chars[min(r.msg for r in claim):])) if claim else None
    return Plan(zones, tuple(runs), tuple(blocked), len(msgs), nblocks, sum(r.net_tokens for r in claim), exposure)


def _first_lines(text: str, n: int) -> str:
    pos = 0
    for _ in range(n):
        q = text.find("\n", pos)
        if q < 0:
            raise ValueError("the first block has fewer lines than the label names")
        pos = q + 1
    return text[:pos]


def render_run(texts: list, prefix_chars: int) -> list:
    """The proposed shortened form of one run. A sizing and testing aid: nothing calls it on a request."""
    lab = label(texts[0][:prefix_chars].count("\n"))
    return [texts[0]] + [lab + "\n" + t[prefix_chars:] for t in texts[1:]]


def expand_run(rendered: list) -> list:
    """The inverse of `render_run`, from the rendered blocks alone. It proves the form loses nothing; it says nothing
    about whether a model reads the label correctly (that needs a model: see the doc)."""
    first, out = rendered[0], [rendered[0]]
    for r in rendered[1:]:
        m = LABEL_RE.match(r)
        if m is None:
            raise ValueError("not a rendered block")
        out.append(_first_lines(first, int(m.group(1) or 1)) + r[m.end():])
    return out


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Any = None, mode: Optional[str] = None) -> tuple:
    """Record what `block_merge` would do with `body` and return `(body, plan)`. The body is ALWAYS the caller's own
    object: `shadow` records, `on` is clamped to `shadow`, `off` does nothing. `mode=None` reads the kill switches
    (env, CHEAPER_LAYERS_DISABLE, x-cheaper-layers-off) through `layer_kit.layer_mode`."""
    try:
        m = lk.layer_mode(LAYER, headers, env) if mode is None else (mode if mode in lk.MODES else "off")
        if m == "off":
            return body, None
        plan, reason = None, ""
        with lk.timed() as t:
            try:
                if provider != "anthropic":
                    reason = "provider"
                elif not lk.is_anthropic_messages(body):
                    reason = "shape"
                else:
                    plan = plan_body(body)
            except Exception as exc:                          # a fault never reaches the request
                plan, reason = None, "error:" + type(exc).__name__
        claim = plan is not None and any(r.zone in CLAIMABLE for r in plan.runs)
        if plan is not None:
            reason = plan.blocked_by[0] if plan.blocked_by else ("ok" if claim else "no_run")
        detail = plan.detail() if plan is not None else {}
        if m == "on":
            detail["clamped"] = "on is measured as shadow: this layer never rewrites a request"
        est = plan.est_net_tokens if plan is not None and plan.est_net_tokens > 0 else None
        lk.emit(sink, lk.LayerEvent(
            LAYER, m, "shadow" if reason == "ok" else "skip:" + reason, False, session=session, reason=reason,
            est_tokens_avoided=est, est_basis=BASIS if est is not None else None, overhead_ms=t.ms, detail=detail))
        return body, plan
    except Exception:
        return body, None
