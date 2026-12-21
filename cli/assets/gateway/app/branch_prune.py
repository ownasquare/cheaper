"""Layer: automatic pruning of abandoned read-only tool rounds (layers C, layer 4).

Spec: docs/infra-savings/2026-12-21-layers-c-spec.md section 4. Design record, premise checks
and the result: docs/infra-savings/2026-12-21-layers-c-branch-prune.md. This is the short form.

A "BRANCH" HERE. The gateway sees a flat `messages` list. A ROUND is an assistant message with
`tool_use` blocks plus the user message that answers it. A BRANCH is a run of adjacent droppable
rounds: read-only tools, no error, no text beside the results, no thinking, no client
`cache_control`, outside the last `keep_last_messages` messages, and none of whose anchors
(paths, file names, code-like identifiers) is named by anything the model or user wrote later.
A dropped run becomes one deterministic user-role text block appended to the user message before
it (counts and tool names; no model, no content).

WHY A DROP IS NOT FREE. It changes every byte after it, so the provider's prefix cache misses
from there. So the module (1) DECIDES only at a conservatively cold call: a previous call is
known and the gap exceeds the longest cache lifetime the session used (3,600 s once any request
carried `ttl: "1h"`, else `cache_prefix.TTL_SECONDS`); a first-seen session, an empty session id
and a lost memo all count as warm; and (2) REPLAYS the decision on every later call from a
bounded in-memory memo (index plus content digest), so the output is a pure function of the
client's resent history and the memo. A warm decision needs `allow_warm` and a short break-even;
it is off by default. A digest mismatch drops that decision and costs one prefix rewrite.

NEVER DROPPED. Anything with a thinking block at or after it (a change before a thinking block
invalidates it: provider prefix check), a request that already carries `context_management`,
the header `x-cheaper-literal`, and every protection listed in the doc.

HONEST NUMBERS, PRIVACY. `shadow` runs the same state machine and returns the caller's own body;
it never yields a `tokens_avoided` row (`layer_summary` sums rows regardless of basis). Figures
are `chars / 4`, a low estimate, not a tokenizer count. Nothing derived from a prompt goes to
disk. Dollars are not computed here: `metrics.record_layer_event` values them from `model` and
`token_class`.

No import of `router`, `fingerprints_*`, `store`, `metrics` or `app`. Never raises. No handler
calls this module yet (board hard rule 1): `wired=False` in `features.py`.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import cache_prefix as cp
import layer_kit as lk
import layers

LAYER = "branch_prune"
LITERAL_HEADER = "x-cheaper-literal"      # the full-fidelity marker importance_prune and array_trunc read too
READ_ONLY_TOOLS = frozenset({"Read", "Grep", "Glob", "LS", "NotebookRead", "WebFetch", "WebSearch"})
EST_CHARS_PER_TOKEN = 4.0
LONG_LIFETIME_S = 3600.0
MAX_SESSIONS = 500
MAX_DECISIONS = 64
EST_BASIS = ("chars/4 of the dropped messages minus the marker; not a tokenizer count; a lower bound "
             "(a cold write is valued as fresh input, a replay as a cache read)")

COUNTERS = layers.Counters()


@dataclass(frozen=True)
class Config:
    keep_last_messages: int = 12          # protected tail, in messages
    min_net_tokens: int = 2000            # a run must save this much, net of its marker
    read_only_tools: frozenset = READ_ONLY_TOOLS
    max_assistant_text_chars: int = 0     # assistant text beside tool_use keeps the round (0 = any text)
    allow_warm: bool = False              # also decide at a warm call, if the break-even is short
    warm_max_breakeven_calls: int = 25
    budget_ms: float = 150.0              # past this the layer is a no-op for the request
    max_messages: int = 4000
    max_chars: int = 12_000_000
    max_result_chars: int = 400_000       # one result larger than this keeps its round (oversized)


DEFAULT_CONFIG = Config()


class _OverBudget(Exception):
    pass


def _est_tokens(chars: int) -> int:
    return int(max(0, chars) / EST_CHARS_PER_TOKEN)


# ---------------------------------------------------------------------------- block readers


def _blocks(msg: Any) -> list:
    c = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in c if isinstance(b, dict)] if isinstance(c, list) else []


def _role(msg: Any) -> Optional[str]:
    return msg.get("role") if isinstance(msg, dict) else None


def _result_text(blk: dict) -> Optional[str]:
    """The text of a tool_result, or None when it holds anything but text (an image, a document)."""
    c = blk.get("content")
    if c is None:
        return ""
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        parts = []
        for x in c:
            if isinstance(x, dict) and x.get("type") == "text" and isinstance(x.get("text"), str):
                parts.append(x["text"])
            else:
                return None
        return "\n".join(parts)
    return None


def _has_cache_control(obj: Any, depth: int = 0) -> bool:
    if depth > 4:
        return False
    if isinstance(obj, dict):
        if "cache_control" in obj:
            return True
        return any(_has_cache_control(v, depth + 1) for v in obj.values()
                   if isinstance(v, (dict, list)))
    if isinstance(obj, list):
        return any(_has_cache_control(v, depth + 1) for v in obj)
    return False


def _strip_cc(obj: Any, depth: int = 0) -> Any:
    """A copy without `cache_control`, so a client that moves its breakpoint cannot change a digest."""
    if depth > 6:
        return obj
    if isinstance(obj, dict):
        return {k: _strip_cc(v, depth + 1) for k, v in obj.items() if k != "cache_control"}
    if isinstance(obj, list):
        return [_strip_cc(v, depth + 1) for v in obj]
    return obj


def _digest(messages: list, a: int, b: int) -> str:
    s = json.dumps(_strip_cc(messages[a:b]), sort_keys=True, separators=(",", ":"),
                   ensure_ascii=False, default=str)
    return hashlib.blake2b(s.encode("utf-8", "replace"), digest_size=16).hexdigest()


def _msg_chars(msg: Any) -> int:
    """Characters a message contributes: text, tool_use name and input, tool_result text."""
    if not isinstance(msg, dict):
        return 0
    c = msg.get("content")
    if isinstance(c, str):
        return len(c)
    n = 0
    for b in _blocks(msg):
        t = b.get("type")
        if t == "text":
            n += len(b.get("text") or "")
        elif t == "tool_use":
            n += len(str(b.get("name") or "")) + len(json.dumps(b.get("input"), default=str))
        elif t == "tool_result":
            n += len(_result_text(b) or "")
        else:
            n += len(json.dumps(b, default=str))
    return n


def _lifetime_of(body: dict) -> float:
    """3,600 s when any block asks for a 1-hour cache entry, else the 5-minute default."""
    def walk(o: Any, depth: int = 0) -> bool:
        if depth > 8:
            return False
        if isinstance(o, dict):
            cc = o.get("cache_control")
            if isinstance(cc, dict) and cc.get("ttl") == "1h":
                return True
            return any(walk(v, depth + 1) for v in o.values() if isinstance(v, (dict, list)))
        if isinstance(o, list):
            return any(walk(v, depth + 1) for v in o)
        return False
    top = body.get("cache_control")                 # the top-level (automatic) breakpoint is a dict itself
    seen = (isinstance(top, dict) and top.get("ttl") == "1h") or walk(
        [body.get("tools"), body.get("system"), body.get("messages")])
    return LONG_LIFETIME_S if seen else float(cp.TTL_SECONDS)


# ---------------------------------------------------------------------------------- anchors

# The look-behinds make a match start only at the start of a token. Without them a long unbroken run
# (a minified file, a base64 line) is retried from every character, which is quadratic, and the time
# budget cannot interrupt a regex.
_PATH = re.compile(r"(?<![\w.@~+\-])[\w.@~+\-]+(?:/[\w.@~+\-]+)+")
_FILE = re.compile(r"(?<![\w\-])[\w\-]+\.(?:py|js|jsx|ts|tsx|json|md|go|rs|java|kt|c|h|cc|cpp|rb|sh|yml|"
                   r"yaml|toml|css|html|txt|sql|swift|cs|php|xml|mod|sum|lock|ini|cfg|conf|gradle|scala|"
                   r"lua|vue|svelte|scss|rst|csv|log)\b")
_BARE = re.compile(r"(?<![\w\-/.])(?:Dockerfile|Makefile|Gemfile|Rakefile|Procfile|Jenkinsfile|Vagrantfile)\b")
_IDENT = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{8,}\b")
_ERR_HEAD = re.compile(r"(?i)^\W*(error|traceback|fatal|exception|failed|cannot|permission denied|"
                       r"no such file|not found|tool_use_error)\b")
_OPEN_ITEM = re.compile(r"(?i)\?|\btodo\b|\bfixme\b|\bnext\b|still need|unresolved|\bremaining\b")


def _anchors(text: str) -> set:
    """Paths, file names and code-like identifiers named in `text`. Over-matching only keeps more."""
    if not text:
        return set()
    out: set = set()
    for p in _PATH.findall(text):
        p = p.strip(".,;:+-~@")                      # the dot that ends a sentence is not part of a path
        parts = p.lstrip("./").split("/")
        if len(p) >= 5 and len(parts) >= 2:
            out.add("/".join(parts))
            out.add("/".join(parts[-2:]))            # "src/Foo.cs" names "/repo/src/Foo.cs"
    out.update(_FILE.findall(text))
    out.update(_BARE.findall(text))
    for t in _IDENT.findall(text):
        if "_" in t or any(ch.isdigit() for ch in t) or any(ch.isupper() for ch in t[1:]):
            out.add(t)
    return out


def _strings(obj: Any, depth: int = 0) -> list:
    """The string VALUES of a tool_use input. Never the keys: `file_path` is in every Read, so a key
    counted as an anchor would make every later call "refer to" every earlier one."""
    if depth > 6:
        return []
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        return [s for v in obj.values() for s in _strings(v, depth + 1)]
    if isinstance(obj, list):
        return [s for v in obj for s in _strings(v, depth + 1)]
    return []


def _authored_text(msg: Any) -> str:
    """What the model or the user wrote: text blocks and tool_use inputs, never a tool_result."""
    if not isinstance(msg, dict):
        return ""
    c = msg.get("content")
    if isinstance(c, str):
        return c
    parts = []
    for b in _blocks(msg):
        t = b.get("type")
        if t == "text" and isinstance(b.get("text"), str):
            parts.append(b["text"])
        elif t == "tool_use":
            parts.extend(_strings(b.get("input")))
    return "\n".join(parts)


def _is_error_text(text: str) -> bool:
    return bool(_ERR_HEAD.match(text[:400])) or "Traceback (most recent call last)" in text


# ------------------------------------------------------------------------------------ rounds


@dataclass
class Round:
    start: int                       # index of the assistant message
    end: int                         # one past the answering user message
    names: tuple = ()
    reason: Optional[str] = None     # the first protection that applies; None = droppable so far


def _tool_uses(msg: Any) -> list:
    if _role(msg) != "assistant":
        return []
    return [b for b in _blocks(msg) if b.get("type") == "tool_use"]


def _structure_reason(a: dict, uses: list, u: Any, cfg: Config) -> Optional[str]:
    """The first protection a round trips on its own structure, in the order of the doc's table."""
    if _role(u) != "user" or not isinstance(u.get("content"), list):
        return "unmatched_pair"
    ublocks = _blocks(u)
    if len(ublocks) != len(u["content"]) or len(_blocks(a)) != len(a.get("content") or []):
        return "unmatched_pair"
    results = [b for b in ublocks if b.get("type") == "tool_result"]
    use_ids = [b.get("id") for b in uses]
    res_ids = [b.get("tool_use_id") for b in results]
    if (not all(isinstance(i, str) and i for i in use_ids) or len(set(use_ids)) != len(use_ids)
            or len(res_ids) != len(use_ids) or set(res_ids) != set(use_ids)):
        return "unmatched_pair"
    if any(b.get("name") not in cfg.read_only_tools for b in uses):
        return "not_read_only"
    texts = []
    for r in results:
        if r.get("is_error"):
            return "error"
        texts.append(_result_text(r))
    if any(t is not None and _is_error_text(t) for t in texts):
        return "error"
    if any(t is not None and len(t) > cfg.max_result_chars for t in texts):
        return "oversized"
    others = [b for b in ublocks if b.get("type") != "tool_result"]
    if others:
        return "directive" if any(b.get("type") == "text" for b in others) else "binary"
    text_chars, open_item = 0, False
    for b in _blocks(a):
        t = b.get("type")
        if t == "tool_use":
            continue
        if t in ("thinking", "redacted_thinking"):
            return "thinking"
        if t != "text":
            return "binary"
        s = b.get("text") or ""
        text_chars += len(s)
        open_item = open_item or bool(_OPEN_ITEM.search(s))
    if text_chars > cfg.max_assistant_text_chars:
        return "narration"
    if open_item:
        return "open_item"
    if any(t is None for t in texts):
        return "binary"
    if _has_cache_control(a.get("content")) or _has_cache_control(u.get("content")):
        return "client_breakpoint"
    return None


def _scan_rounds(messages: list, cfg: Config) -> list:
    out, i, n = [], 0, len(messages)
    while i < n:
        uses = _tool_uses(messages[i])
        if not uses:
            i += 1
            continue
        u = messages[i + 1] if i + 1 < n else None
        reason = _structure_reason(messages[i], uses, u, cfg)
        end = i + 1 if reason == "unmatched_pair" else i + 2
        out.append(Round(i, end, tuple(str(b.get("name")) for b in uses), reason))
        i = end
    return out


def _last_thinking(messages: list) -> int:
    """Index of the last message that carries a thinking block, or -1."""
    for i in range(len(messages) - 1, -1, -1):
        if any(b.get("type") in ("thinking", "redacted_thinking") for b in _blocks(messages[i])):
            return i
    return -1


# ------------------------------------------------------------------------------------- plan


@dataclass(frozen=True)
class Decision:
    start: int            # first dropped message (an assistant message)
    length: int           # dropped messages, always even
    digest: str           # of messages[start - 1 : start + length], cache_control stripped
    marker: str
    dropped_tokens: int
    marker_tokens: int
    rounds: int
    inputs: frozenset     # hashed anchors of the dropped tool_use inputs (the regret count)

    @property
    def net(self) -> int:
        return max(0, self.dropped_tokens - self.marker_tokens)


def _marker(names: list, rounds: int, dropped_tokens: int) -> str:
    counts = Counter(names)
    listed = ", ".join(f"{n} x{c}" for n, c in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))
    approx = int(round(dropped_tokens / 100.0)) * 100
    return (f"[cheaper: omitted {rounds} earlier read-only tool round{'s' if rounds != 1 else ''} "
            f"({listed}); about {approx:,} tokens; nothing written afterwards named them. "
            f"Run a tool again to see them.]")


def _mark_reasons(messages: list, rounds: list, cfg: Config) -> None:
    """Thinking and the protected tail: both depend on where the round sits."""
    last_think, tail = _last_thinking(messages), len(messages) - cfg.keep_last_messages
    for r in rounds:
        if r.reason is None and r.start <= last_think:
            r.reason = "thinking"
        elif r.reason is None and r.end > tail:
            r.reason = "recent"


def _mark_referenced(messages: list, rounds: list, check) -> None:
    """Backward pass: a candidate round is kept when a later KEPT message names one of its anchors.

    Evidence is what the model or user wrote (text, tool_use input), never a later tool_result. A
    round kept this way contributes what the model wrote in it to what earlier rounds are checked
    against, so a chain of reads that ends in an edit is kept whole."""
    cand = {r.end: r for r in rounds if r.reason is None}
    live: set = set()
    j = len(messages) - 1
    while j >= 0:
        r = cand.get(j + 1)
        if r is None:
            live |= _anchors(_authored_text(messages[j]))
            j -= 1
            check()
            continue
        mine = _anchors(_authored_text(messages[r.start]))
        seen = set(mine)
        for b in _blocks(messages[r.end - 1]):
            seen |= _anchors(_result_text(b) or "")
        if seen & live:
            r.reason = "referenced"
            live |= mine
        j = r.start - 1
        check()


def _plan(messages: list, cfg: Config, check, protected: Counter) -> list:
    """Every droppable run in `messages`, as decisions. Each round is counted once, under its first
    protection, or under `dropped`."""
    rounds = _scan_rounds(messages, cfg)
    _mark_reasons(messages, rounds, cfg)
    check()
    _mark_referenced(messages, rounds, check)
    groups, cur = [], []
    for r in rounds:
        if r.reason is not None:
            cur = []
        elif cur and cur[-1].end == r.start:
            cur.append(r)
        else:
            cur = [r]
            groups.append(cur)
    out = []
    for g in groups:
        s, e = g[0].start, g[-1].end
        c = messages[s - 1].get("content") if s >= 1 and _role(messages[s - 1]) == "user" else None
        if not isinstance(c, (str, list)) or not c:
            for r in g:
                r.reason = "unmatched_pair"
            continue
        dropped = _est_tokens(sum(_msg_chars(messages[i]) for i in range(s, e)))
        mk = _marker([nm for r in g for nm in r.names], len(g), dropped)
        mt = _est_tokens(len(mk))
        if dropped - mt < cfg.min_net_tokens:
            for r in g:
                r.reason = "no_gain"
            continue
        inputs = frozenset(hash(a) for r in g for a in _anchors(_authored_text(messages[r.start])))
        out.append(Decision(s, e - s, _digest(messages, s - 1, e), mk, dropped, mt, len(g), inputs))
        check()
    if len(out) > MAX_DECISIONS:
        best = sorted(out, key=lambda d: (-d.net, d.start))[:MAX_DECISIONS]
        out = sorted(best, key=lambda d: d.start)
    for r in rounds:
        if r.reason:
            protected[r.reason] += 1
    dropped = sum(d.rounds for d in out)
    protected["dropped"] = dropped
    capped = sum(1 for r in rounds if r.reason is None) - dropped
    if capped > 0:
        protected["capped"] = capped              # droppable, but past MAX_DECISIONS: kept
    return out


# ------------------------------------------------------------------- memo, replay, validity


@dataclass
class SessionState:
    last_seen: float
    lifetime_s: float
    mode: str
    decisions: list = field(default_factory=list)
    zero_streak: int = 0
    disabled: bool = False


class Memo:
    """Bounded per-session memory: indices, digests and one marker string per decision. Memory only."""

    def __init__(self, max_sessions: int = MAX_SESSIONS) -> None:
        self.max_sessions = max_sessions
        self._s: "OrderedDict[str, SessionState]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, session: str) -> Optional[SessionState]:
        with self._lock:
            st = self._s.get(session)
            if st is not None:
                self._s.move_to_end(session)
            return st

    def put(self, session: str, st: SessionState) -> None:
        with self._lock:
            self._s[session] = st
            self._s.move_to_end(session)
            while len(self._s) > self.max_sessions:
                self._s.popitem(last=False)

    def __len__(self) -> int:
        return len(self._s)


_DEFAULT_MEMO = Memo()


def _verify(messages: list, decisions: list, tail_limit: int) -> tuple:
    """(decisions that still describe this history, how many did not). A decision is kept only when its
    indices exist and end before the protected tail (a client that rewinds must not see the tail
    dropped), the message that takes the marker is a user message after the previous dropped slice, and
    the content digest is unchanged. A thinking block AFTER a decision does not drop it: that thinking
    was produced against the pruned prefix, and un-dropping would invalidate it (provider prefix check)."""
    good, bad, prev_end = [], 0, 0
    for d in sorted(decisions, key=lambda d: d.start):
        ok = (d.start >= 1 and d.start - 1 >= prev_end and d.start + d.length <= tail_limit
              and _role(messages[d.start - 1]) == "user"
              and _digest(messages, d.start - 1, d.start + d.length) == d.digest)
        if ok:
            good.append(d)
            prev_end = d.start + d.length
        else:
            bad += 1
    return good, bad


def _with_marker(msg: dict, marker: str) -> dict:
    """The user message with the marker appended after everything it already holds (text may follow
    tool_result blocks). Only this message is copied."""
    c = msg.get("content")
    blk = {"type": "text", "text": marker}
    new = [{"type": "text", "text": c}, blk] if isinstance(c, str) else list(c) + [blk]
    return {**msg, "content": new}


def _apply(messages: list, decisions: list) -> list:
    out, pos = [], 0
    for d in sorted(decisions, key=lambda d: d.start):
        out.extend(messages[pos:d.start])
        out[-1] = _with_marker(out[-1], d.marker)
        pos = d.start + d.length
    out.extend(messages[pos:])
    return out


def _valid(messages: list) -> bool:
    """Every tool_result answers the tool_use of the message before it, and the reverse; results come
    first in a user message. An assistant message that ends the list may still be waiting."""
    expect: set = set()
    for i, m in enumerate(messages):
        bl = _blocks(m)
        if _role(m) == "assistant":
            if expect:
                return False
            expect = {b.get("id") for b in bl if b.get("type") == "tool_use"}
        elif _role(m) == "user":
            kinds = [b.get("type") for b in bl]
            got = {b.get("tool_use_id") for b in bl if b.get("type") == "tool_result"}
            if got != expect or kinds != sorted(kinds, key=lambda k: k != "tool_result"):
                return False
            expect = set()
        else:
            return False
    return True


def _warm_ok(d: Decision, messages: list, lifetime_s: float, cfg: Config) -> tuple:
    """(accept, tokens that would be rewritten). One-time extra = w*(T-d) - 0.1*T, repaid at 0.1*d a call."""
    tail = _est_tokens(sum(_msg_chars(m) for m in messages[d.start - 1:]))
    if d.net <= 0 or tail <= 0:
        return False, 0
    w = 2.0 if lifetime_s > cp.TTL_SECONDS else 1.25
    extra = w * (tail - d.net) - 0.1 * tail
    if extra <= 0:
        return True, tail - d.net
    return extra / (0.1 * d.net) <= cfg.warm_max_breakeven_calls, tail - d.net


def _regret(messages: list, decisions: list) -> int:
    """Dropped runs whose tool_use input anchors a LATER tool_use input names again: the model re-asked."""
    n = 0
    for d in decisions:
        later = set()
        for i in range(d.start + d.length, len(messages)):
            for b in _tool_uses(messages[i]):
                later |= {hash(a) for a in _anchors("\n".join(_strings(b.get("input"))))}
        n += 1 if d.inputs & later else 0
    return n


# ------------------------------------------------------------------------------- the entry


@dataclass
class Outcome:
    mode: str
    session: str = ""
    key: str = ""                 # the memo key: the session and the digest of the first message
    kind: str = "none"            # none | cold_commit | warm_commit | replay
    reason: str = ""              # "ok" when decisions are in force, else why not
    applied: bool = False         # the returned body differs from the caller's
    would_apply: bool = False     # decisions are in force (also in shadow)
    cold: bool = False
    gap_s: Optional[float] = None
    lifetime_s: float = 0.0
    rounds: int = 0               # rounds inside the dropped runs
    dropped_tokens: int = 0
    marker_tokens: int = 0
    avoided_tokens: int = 0       # what a ledger row would carry, net of the markers
    spent_tokens: int = 0         # a warm decision's one-time rewrite
    token_class: str = ""         # "in_tok" for a cold write avoided, "cache_read" for a replay
    basis: str = ""
    replayed: int = 0
    mismatches: int = 0
    regret_runs: int = 0
    protected: dict = field(default_factory=dict)
    overhead_ms: float = 0.0


def _gate(body: Any, session: str, headers: Any, family: str, cfg: Config) -> str:
    """The first reason the layer must stand down on this request, or ''."""
    if family != "anthropic":
        return "provider"
    if not lk.is_anthropic_messages(body):
        return "shape"
    if not session:
        return "no_session"
    if str(lk.header(headers, LITERAL_HEADER) or "").strip().lower() in ("1", "true", "yes", "on", "all"):
        return "literal"
    if "context_management" in body:
        return "context_management"
    if len(body["messages"]) > cfg.max_messages:
        return "too_large"
    return ""


def _apart(x: Decision, y: Decision) -> bool:
    """Two decisions can coexist when the user message that takes the later marker is a kept message."""
    a, b = (x, y) if x.start <= y.start else (y, x)
    return b.start - 1 >= a.start + a.length


def _key(body: dict, session: str) -> str:
    """A session id names a conversation only roughly (a side call or a sub-agent may share it), so the
    memo is keyed by the id and the digest of the first message."""
    return session + "|" + _digest(body["messages"], 0, 1)


def _touch(memo: Memo, body: Any, session: str, now: float) -> None:
    """A request that reached the provider refreshed its cache entry, whatever this layer did with it."""
    try:
        if len(memo) and session and lk.is_anthropic_messages(body) and body["messages"]:
            st = memo.get(_key(body, session))
            if st is not None:
                st.last_seen = now
    except Exception:
        COUNTERS.bump("record_error")


def _run(body: dict, oc: Outcome, session: str, now: float, cfg: Config, memo: Memo) -> Any:
    """The whole decision. Returns the caller's own `body` unless the mode is `on` and a decision
    stands. `oc` is filled in as it goes. The deadline is enforced only while planning: aborting a
    replay would send one unpruned history between two pruned ones, which is a cache miss for nothing."""
    deadline = time.perf_counter() + cfg.budget_ms / 1000.0

    def check() -> None:
        if time.perf_counter() > deadline:
            raise _OverBudget()

    msgs, life = body["messages"], _lifetime_of(body)
    if not msgs:
        oc.reason = "no_messages"
        return body
    key = oc.key = _key(body, session)
    prev = memo.get(key)
    oc.cold = prev is not None and now - prev.last_seen > prev.lifetime_s
    oc.gap_s = None if prev is None else round(now - prev.last_seen, 1)
    if prev is not None and oc.mode == "on" and prev.mode != "on":
        prev.decisions = []                       # decisions made in shadow were never sent
    st = prev or SessionState(now, life, oc.mode)
    st.last_seen, st.lifetime_s, st.mode = now, max(st.lifetime_s, life), oc.mode
    memo.put(key, st)
    oc.lifetime_s = st.lifetime_s
    if st.disabled or prev is None:
        oc.reason = "session_disabled" if st.disabled else "first_call"
        return body
    if sum(_msg_chars(m) for m in msgs) > cfg.max_chars:
        oc.reason = "too_large"
        return body
    good, oc.mismatches = _verify(msgs, st.decisions, len(msgs) - cfg.keep_last_messages)
    can_plan = not lk.has_thinking(body)                 # a thinking request never gets a NEW decision
    pinned = any(d.start <= _last_thinking(msgs) for d in good)   # thinking follows it: keep replaying
    protected: Counter = Counter()
    planned, added = False, []
    if oc.cold and not pinned:                    # the cache is dead: decide afresh, nothing extra is lost
        decisions = _plan(msgs, cfg, check, protected) if can_plan else []
        planned = can_plan
        oc.kind = "cold_commit" if decisions else "none"
        oc.avoided_tokens = sum(d.net for d in decisions)
        oc.token_class, oc.basis = "in_tok", "cold_write_avoided"
    else:                                         # warm: replay what was decided; maybe add, if it pays
        decisions = list(good)
        oc.replayed = len(good)
        if cfg.allow_warm and can_plan:
            for d in _plan(msgs, cfg, check, protected):
                if not all(_apart(d, e) for e in decisions):
                    continue
                ok, rewrite = _warm_ok(d, msgs, st.lifetime_s, cfg)
                if ok:
                    decisions.append(d)
                    added.append(d)
                    oc.spent_tokens += rewrite
            planned = True
        oc.kind = "warm_commit" if added else ("replay" if good else "none")
        oc.avoided_tokens = sum(d.net for d in good)
        oc.token_class, oc.basis = "cache_read", "replay_read_avoided"
        oc.regret_runs = _regret(msgs, good)
    oc.protected = dict(protected)
    final = sorted(decisions, key=lambda d: d.start)
    if not final:
        st.decisions, oc.kind = [], "none"
        oc.reason = "thinking_enabled" if not can_plan else ("no_candidate" if planned else "warm_no_memo")
        return body
    out_msgs = _apply(msgs, final)
    if not (_valid(msgs) and _valid(out_msgs)):
        st.decisions, oc.kind, oc.reason = [], "none", "invalid_structure"
        return body
    st.decisions = final                          # committed only now: nothing above can abort after this
    oc.rounds = sum(d.rounds for d in final)
    oc.dropped_tokens = sum(d.dropped_tokens for d in final)
    oc.marker_tokens = sum(d.marker_tokens for d in final)
    oc.would_apply, oc.reason = True, "ok"
    if oc.mode != "on":
        return body
    out = dict(body)
    out["messages"] = out_msgs
    oc.applied = True
    return out


def prune_branches(body: Any, *, mode: str, session: str = "", now: Optional[float] = None,
                   cfg: Optional[Config] = None, headers: Any = None, sink: Any = None,
                   memo: Optional[Memo] = None, family: str = "anthropic") -> tuple:
    """`(body, Outcome)`. The body is the caller's own object whenever nothing applies: mode `off` (the
    Outcome is then None), mode `shadow`, any skip, and any fault. Never raises."""
    if mode not in ("shadow", "on"):
        return body, None
    cfg = cfg or DEFAULT_CONFIG
    memo = _DEFAULT_MEMO if memo is None else memo
    now = time.time() if now is None else now
    oc, out = Outcome(mode=mode, session=session or ""), body
    with lk.timed() as t:
        try:
            oc.reason = _gate(body, session, headers, family, cfg)
            if oc.reason:
                _touch(memo, body, session, now)  # the request still reached the provider
            else:
                out = _run(body, oc, session, now, cfg, memo)
        except Exception as exc:                  # includes _OverBudget: a no-op, never a partial edit
            reason = "over_budget" if isinstance(exc, _OverBudget) else "error:" + type(exc).__name__
            out, oc.reason, oc.kind, oc.applied, oc.would_apply = body, reason, "none", False, False
            oc.avoided_tokens = oc.spent_tokens = oc.rounds = oc.replayed = 0     # nothing was done
            oc.dropped_tokens = oc.marker_tokens = 0
    oc.overhead_ms = t.ms
    _account(oc, sink)
    return out, oc


def pre_forward(body: Any, *, headers: Any = None, env: Optional[Mapping[str, str]] = None,
                **kw: Any) -> tuple:
    """The mode comes from `layer_kit.layer_mode`, so the env, the kill-all switch and the per-request
    header all apply. `layer_mode` says `off` until the name is in `layer_kit.LAYERS`."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":                             # still a request that refreshed the provider's cache
        _touch(_DEFAULT_MEMO if kw.get("memo") is None else kw["memo"], body, kw.get("session", ""),
               time.time() if kw.get("now") is None else kw["now"])
        return body, None
    return prune_branches(body, mode=mode, headers=headers, **kw)


def _account(oc: Outcome, sink: Any) -> None:
    try:
        COUNTERS.bump(oc.kind if oc.kind != "none" else "skip." + (oc.reason or "none"))
        if oc.would_apply:
            COUNTERS.bump("would_drop_tokens", max(0, oc.dropped_tokens - oc.marker_tokens))
            COUNTERS.bump("would_drop_rounds", oc.rounds)
        for k, v in oc.protected.items():
            COUNTERS.bump("protected." + k, v)
        for k in ("mismatches", "regret_runs"):
            if getattr(oc, k):
                COUNTERS.bump(k, getattr(oc, k))
        action = "apply" if oc.applied else ("shadow" if oc.would_apply else "skip:" + (oc.reason or "none"))
        keys = ("kind", "cold", "gap_s", "lifetime_s", "rounds", "dropped_tokens", "marker_tokens",
                "avoided_tokens", "spent_tokens", "replayed", "mismatches", "regret_runs")
        detail = {k: getattr(oc, k) for k in keys}
        detail["protected"] = dict(oc.protected)
        claim = oc.applied and oc.avoided_tokens > 0
        lk.emit(sink, lk.LayerEvent(
            LAYER, oc.mode, action, oc.applied, session=oc.session, reason=oc.reason,
            est_tokens_avoided=oc.avoided_tokens if claim else None, est_basis=EST_BASIS if claim else None,
            overhead_ms=oc.overhead_ms, detail=detail))
    except Exception:
        COUNTERS.bump("record_error")


def post_usage(oc: Optional[Outcome], usage: Any, *, memo: Optional[Memo] = None) -> None:
    """Fold one response's cache usage into the session. A replay that should have read a warm prefix and
    read nothing, twice in a row, switches the layer off for the session (as cache_prefix does)."""
    try:
        if oc is None or not oc.applied or oc.kind not in ("replay", "warm_commit"):
            return
        st = (_DEFAULT_MEMO if memo is None else memo).get(oc.key)
        rd = usage.get("cache_read") if isinstance(usage, Mapping) else None
        if st is None or not isinstance(rd, int) or isinstance(rd, bool):
            return
        st.zero_streak = st.zero_streak + 1 if rd == 0 else 0
        if st.zero_streak >= 2 and not st.disabled:
            st.disabled = True
            COUNTERS.bump("session_disabled")
    except Exception:
        COUNTERS.bump("record_error")


def ledger_kwargs(oc: Optional[Outcome], *, model: Any, session: str, request_id: Any) -> Optional[dict]:
    """Arguments for `record_event(LAYER, **kw)`. None unless the request really changed and there is
    something to record: shadow never yields a row, because `layer_summary` sums rows regardless of
    basis. Dollars are valued by the ledger from `model` and `token_class`."""
    if oc is None or not oc.applied or not (oc.avoided_tokens or oc.spent_tokens):
        return None
    return dict(tokens_avoided=oc.avoided_tokens, tokens_spent=oc.spent_tokens, model=model,
                token_class=oc.token_class, request_id=request_id, session=session, basis=oc.basis,
                detail={"kind": oc.kind, "rounds": oc.rounds, "regret_runs": oc.regret_runs,
                        "estimate": "chars/4"})
