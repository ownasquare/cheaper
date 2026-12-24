"""Adaptive context relevance decay: an ADVISORY scorer (spec section 2 of the AST-diff set).

Each bulky context item (a tool result, an assistant text block) loses importance with the turns since
it was last referenced; the score maps to keep, compress or digest. This module scores. It never edits a
request and is NOT an `apply_more` stage; a consumer (the `prune` sibling, a compression layer) decides
what to do with a candidate. Design, definitions and the net arithmetic: docs/infra-savings/
2026-12-21-relevance-decay-step-zero.md.

PREFIX STABILITY (the hard part). A decision that changes between turns moves the provider's cached
prefix. So a decision is a pure function of the history UP TO A CHECKPOINT STEP, and the checkpoint moves
only on a cold call (gap past the cache lifetime); every other call replays the same decisions. A decision
is also never taken on a session's first call (the cache state is unknown, so it counts as warm).

Local only, no model, no network, no new dependency. Never raises (a fault returns an empty plan and is
counted by the caller). Logs and ledger rows hold counts, sizes and hashes, never prompt text.
Kill switches: CHEAPER_LAYER_RELEVANCE_DECAY=off|shadow|on (default off), CHEAPER_LAYERS_DISABLE=1,
header x-cheaper-layers-off. Header x-cheaper-literal keeps every item.
"""

from __future__ import annotations

import hashlib
import math
import re
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk

LAYER = "relevance_decay"
BASIS = "decay_net_estimate"
KEEP, COMPRESS, DIGEST = 0, 1, 2
LEVEL_NAME = ("keep", "compress", "digest")
LITERAL_HEADER = "x-cheaper-literal"
_TRUE = ("1", "true", "yes", "on")


def _num(env: Mapping[str, str], key: str, default: float, lo: float, hi: float) -> float:
    try:
        v = float(str(env.get(key, "")).strip())
    except ValueError:
        return default
    return v if math.isfinite(v) and lo <= v <= hi else default


@dataclass(frozen=True)
class DecayConfig:
    fn: str = "exp"                  # exp | linear
    half_life: float = 12.0          # rounds (exp)
    horizon: float = 36.0            # rounds until score 0 (linear)
    compress_below: float = 0.5
    digest_below: float = 0.25
    keep_last_rounds: int = 6        # referenced this recently: never decays
    min_item_tokens: int = 200
    min_gain_tokens: int = 50
    min_gain_share: float = 0.2
    ref_threshold: float = 1.0       # shared anchor weight that counts as a reference
    max_messages: int = 1500
    max_chars: int = 2_000_000
    max_anchors: int = 24
    scan_chars: int = 20_000         # per block, anchors are read from this much text
    budget_ms: float = 150.0         # abort (a no-op) past this; the layer budget is 200 ms
    cold_gap_s: float = 3600.0       # cache lifetime assumed until usage shows no 1-hour write
    allow_warm: bool = False         # a warm checkpoint almost never pays (step zero, section 5)
    warm_horizon_calls: int = 20
    head_lines: int = 12
    tail_lines: int = 6
    digest_chars: int = 500

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "DecayConfig":
        """Fail closed: an unreadable or out-of-range value keeps the default."""
        import os
        env = os.environ if env is None else env
        d = cls()
        fn = str(env.get("CHEAPER_DECAY_FN", d.fn)).strip().lower()
        cb = _num(env, "CHEAPER_DECAY_COMPRESS_BELOW", d.compress_below, 0.01, 1.0)
        db = _num(env, "CHEAPER_DECAY_DIGEST_BELOW", d.digest_below, 0.0, 1.0)
        return cls(fn=fn if fn in ("exp", "linear") else d.fn,
                   half_life=_num(env, "CHEAPER_DECAY_HALF_LIFE", d.half_life, 1.0, 1000.0),
                   horizon=_num(env, "CHEAPER_DECAY_HORIZON", d.horizon, 2.0, 5000.0),
                   compress_below=cb, digest_below=min(db, cb),
                   keep_last_rounds=int(_num(env, "CHEAPER_DECAY_KEEP_LAST", d.keep_last_rounds, 1, 500)),
                   allow_warm=str(env.get("CHEAPER_DECAY_ALLOW_WARM", "")).strip().lower() in _TRUE)


# ------------------------------------------------------------- anchors (no model, no network)

_PATH = re.compile(r"(?<![\w.~/-])[\w.~-]*(?:/[\w.~-]+)+")     # start of a token only: linear, not quadratic
_FILE = re.compile(r"\b[\w-]+\.(?:py|js|ts|tsx|jsx|json|md|toml|ya?ml|sh|html|css|go|rs|java|rb|cpp|sql|txt|lock|cfg|ini)\b")
_IDENT = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]{4,}\b")
_INNER_CAP = re.compile(r"[a-z0-9][A-Z]")
_MARKERS = re.compile(
    r"\?\s*(?:$|\n)|\b(?:TODO|FIXME|XXX|HACK|decide|decision|open question|option [A-Z0-9]|trade-?off|"
    r"blocked|unresolved|need to confirm|waiting on)\b", re.I | re.M)


def anchors(text: str, cap: int = 0, scan: int = 20_000) -> dict:
    """Distinctive names in `text` with a weight: paths (and their file name) and code-like identifiers.
    A reference is shared anchor weight, so no model is needed to say "this still talks about that"."""
    out: dict = {}
    t = text[:scan]
    for m in _PATH.findall(t):
        if len(m) >= 5 and any(c.isalpha() for c in m):
            out[m] = 1.0
            base = m.rsplit("/", 1)[-1]
            if "." in base and len(base) >= 3:
                out[base] = 1.0
    for m in _FILE.findall(t):
        out[m] = 1.0
    for m in sorted(set(_IDENT.findall(t))):
        if m in out or (m.islower() and m.isalpha()):     # plain words are never anchors
            continue
        shaped = "_" in m.strip("_") or _INNER_CAP.search(m) or (
            any(c.isdigit() for c in m) and any(c.isalpha() for c in m))
        if shaped:
            out[m] = 1.0 if len(m) >= 10 else 0.5
    if cap and len(out) > cap:
        out = dict(sorted(out.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))[:cap])
    return out


def content_hash(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=6).hexdigest()


def decay_score(age: int, cfg: DecayConfig) -> float:
    """Importance after `age` rounds without a reference: 1.0 now, falling to 0."""
    if age <= 0:
        return 1.0
    if cfg.fn == "linear":
        return max(0.0, 1.0 - age / cfg.horizon)
    return 0.5 ** (age / cfg.half_life)


def level_for(score: float, cfg: DecayConfig) -> int:
    return DIGEST if score < cfg.digest_below else (COMPRESS if score < cfg.compress_below else KEEP)


# ------------------------------------------------------------------------ the block model


@dataclass
class _Blk:
    mi: int                 # message index
    bj: int                 # block index (0 for a bare string content)
    role: str
    kind: str               # user_text | assistant_text | tool_use | tool_result | thinking | binary
    text: str
    step: int
    exempt: str = ""        # a reason, when the TYPE alone keeps it
    ident: str = ""         # tool_use id, or the tool_use_id a result answers
    err: bool = False


def _steps(msgs: list) -> tuple:
    """`step(i)`: assistant messages before message i, plus one when i is itself an assistant."""
    out, a = [], 0
    for m in msgs:
        if isinstance(m, dict) and m.get("role") == "assistant":
            a += 1
        out.append(a)
    return out, a


def _result_text(content: Any) -> tuple:
    if isinstance(content, str):
        return content, False
    if not isinstance(content, list):
        return "", content is not None
    parts, other = [], False
    for b in content:
        if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str):
            parts.append(b["text"])
        else:
            other = True
    return "\n".join(parts), other


def _input_text(inp: Any, limit: int = 8000) -> str:
    """The strings inside a tool_use input, for anchors only."""
    out, stack, n = [], [inp], 0
    while stack and n < limit:
        v = stack.pop()
        if isinstance(v, str):
            out.append(v)
            n += len(v)
        elif isinstance(v, dict):
            stack.extend(v.values())
        elif isinstance(v, list):
            stack.extend(v)
    return "\n".join(out)


def _blocks(msgs: list, steps: list, n: int) -> list:
    out: list = []
    for mi in range(n):
        m = msgs[mi]
        if not isinstance(m, dict):
            continue
        role, c = m.get("role"), m.get("content")
        if isinstance(c, str):
            kind = "user_text" if role == "user" else "assistant_text"
            out.append(_Blk(mi, 0, role, kind, c, steps[mi]))
            continue
        if not isinstance(c, list):
            continue
        for bj, b in enumerate(c):
            if not isinstance(b, dict):
                continue
            t = b.get("type")
            if t == "text":
                kind = "user_text" if role == "user" else "assistant_text"
                blk = _Blk(mi, bj, role, kind, b["text"] if isinstance(b.get("text"), str) else "", steps[mi])
            elif t == "tool_result":
                txt, other = _result_text(b.get("content"))
                blk = _Blk(mi, bj, role, "tool_result", txt, steps[mi],
                           exempt="binary" if other else "", ident=str(b.get("tool_use_id") or ""),
                           err=bool(b.get("is_error")))
            elif t == "tool_use":
                blk = _Blk(mi, bj, role, "tool_use", _input_text(b.get("input")), steps[mi],
                           ident=str(b.get("id") or ""))
            elif t in ("thinking", "redacted_thinking"):
                blk = _Blk(mi, bj, role, "thinking", "", steps[mi], exempt="thinking")
            else:
                blk = _Blk(mi, bj, role, "binary", "", steps[mi], exempt="binary")
            if "cache_control" in b and not blk.exempt:
                blk.exempt = "client_breakpoint"
            out.append(blk)
    return out


# ------------------------------------------------------------ replacements (deterministic, no model)


def _cap(an: dict, cap: int) -> dict:
    if not cap or len(an) <= cap:
        return an
    return dict(sorted(an.items(), key=lambda kv: (-kv[1], -len(kv[0]), kv[0]))[:cap])


def compress_text(text: str, cfg: DecayConfig) -> str:
    """Head and tail kept, the middle marked as elided. Unchanged when there is nothing to cut."""
    lines = text.split("\n")
    h, t = cfg.head_lines, cfg.tail_lines
    if len(lines) > h + t + 2:
        mid = "[... %d lines elided by relevance decay; re-run the tool to see them ...]" % (len(lines) - h - t)
        return "\n".join(lines[:h] + [mid] + lines[-t:])
    if len(text) > 1000:
        return text[:600] + "\n[... %d chars elided by relevance decay ...]\n" % (len(text) - 900) + text[-300:]
    return text


def digest_text(kind: str, text: str, an: dict, cfg: DecayConfig) -> str:
    """One bracketed line: sizes, up to six names, the first and last non-empty line."""
    nz = [ln.strip() for ln in text.split("\n") if ln.strip()]
    names = ", ".join(a for a, _ in sorted(an.items(), key=lambda kv: (-kv[1], kv[0]))[:6])
    first = nz[0][:80] if nz else ""
    last = nz[-1][:80] if len(nz) > 1 else ""
    s = "[digest of an earlier %s: %d lines, %d chars; names: %s; first: %s; last: %s]" % (
        kind.replace("_", " "), text.count("\n") + 1, len(text), names, first, last)
    return s[:cfg.digest_chars]


def replacement(kind: str, text: str, level: int, cfg: DecayConfig, an: Optional[dict] = None) -> str:
    if level == COMPRESS:
        return compress_text(text, cfg)
    if level == DIGEST:
        return digest_text(kind, text, an if an is not None else anchors(text, cfg.max_anchors, cfg.scan_chars), cfg)
    return text


def _gain_ok(orig: int, repl: int, cfg: DecayConfig) -> bool:
    return orig - repl >= max(cfg.min_gain_tokens, cfg.min_gain_share * orig)


# ----------------------------------------------------------------------------- the plan


@dataclass(frozen=True)
class ItemDecision:
    key: str                 # "<message>.<block>"
    msg: int
    blk: int
    kind: str
    step: int                # the round it was born in
    last_ref: int            # the round it was last referenced in (>= step)
    age: int
    score: float
    level: int
    reason: str              # "decay" when level > 0, else why it stays
    tokens: int
    repl_tokens: int
    h: str                   # content hash, checked before any replay

    @property
    def action(self) -> str:
        return LEVEL_NAME[self.level]


@dataclass(frozen=True)
class DecayPlan:
    items: tuple = ()
    as_of_step: int = 0
    now_step: int = 0
    counts: dict = field(default_factory=dict)
    delta_tokens: int = 0     # tokens the applied levels remove from the wire
    first_msg: int = -1       # first message holding a changed item
    plan_hash: str = ""
    aborted: str = ""

    @property
    def levels(self) -> dict:
        return {i.key: i.level for i in self.items if i.level}


def _reason(b: _Blk, cfg: DecayConfig, literal: bool, answered: set, first_user: int) -> str:
    """Why this block is exempt, or "" when it is a decay candidate. First match wins."""
    if literal:
        return "literal"
    if b.exempt:
        return b.exempt
    if b.kind == "user_text":
        return "first_user" if b.mi == first_user else "user_text"
    if b.kind == "tool_use":
        return "tool_use" if b.ident in answered else "open_tool_use"
    if b.kind == "tool_result" and b.err:
        return "error_result"
    if b.kind == "assistant_text" and _MARKERS.search(b.text[:cfg.scan_chars]):
        return "open_marker"
    if lk.est_tokens(len(b.text)) < cfg.min_item_tokens:
        return "too_small"
    return ""


def _references(blocks: list, cfg: DecayConfig) -> tuple:
    """Per-block anchors, and an index anchor -> messages that mention it as the model or the user (never
    as a tool result: a tool returns what was asked for, which says nothing about need)."""
    full: dict = {}
    index: dict = {}
    for k, b in enumerate(blocks):
        if not b.text or b.kind == "thinking":
            continue
        an = anchors(b.text, 0, cfg.scan_chars)
        full[k] = an
        if b.kind in ("assistant_text", "tool_use", "user_text"):
            for a in an:
                lst = index.setdefault(a, [])
                if not lst or lst[-1] != b.mi:
                    lst.append(b.mi)
    return full, index


def _last_reference(b: _Blk, own: dict, index: dict, steps: list, cfg: DecayConfig) -> int:
    acc: dict = {}
    for a, w in own.items():
        for j in index.get(a, ()):
            if j > b.mi:
                acc[j] = acc.get(j, 0.0) + w
    return max([b.step] + [steps[j] for j, s in acc.items() if s >= cfg.ref_threshold])


def _level(b: _Blk, own: dict, tok: int, age: int, cfg: DecayConfig) -> tuple:
    """(level, replacement tokens, score, reason) for a candidate that is past the recent window."""
    score = decay_score(age, cfg)
    want = level_for(score, cfg)
    if not want:
        return KEEP, tok, score, "kept"
    for lv in ((DIGEST, COMPRESS) if want == DIGEST else (COMPRESS,)):
        rt = lk.est_tokens(len(replacement(b.kind, b.text, lv, cfg, own)))   # own: the text's own anchors
        if _gain_ok(tok, rt, cfg):
            return lv, rt, score, "decay"
    return KEEP, tok, score, "no_gain"


def _prepare(body: Any, cfg: DecayConfig, as_of_step: Optional[int]) -> tuple:
    """(messages, steps, total, as-of step, blocks) for the history up to the checkpoint."""
    msgs = body["messages"]
    steps, total = _steps(msgs)
    c = total if as_of_step is None else max(0, min(int(as_of_step), total))
    n = sum(1 for s in steps if s <= c)
    return msgs, steps, total, c, _blocks(msgs, steps, n), n


def _item(b: _Blk, last: int, age: int, score: float, level: int, why: str, tok: int, rtok: int) -> ItemDecision:
    return ItemDecision("%d.%d" % (b.mi, b.bj), b.mi, b.bj, b.kind, b.step, last, age, score, level, why,
                        tok, rtok, content_hash(b.text))


def _plan(body: Any, cfg: DecayConfig, as_of_step: Optional[int], literal: bool, t0: float) -> DecayPlan:
    if not lk.is_anthropic_messages(body):
        return DecayPlan(aborted="shape")
    if len(body["messages"]) > cfg.max_messages:
        return DecayPlan(aborted="too_many_messages")
    msgs, steps, total, c, blocks, n = _prepare(body, cfg, as_of_step)
    if sum(len(b.text) for b in blocks) > cfg.max_chars:
        return DecayPlan(as_of_step=c, now_step=total, aborted="too_large")
    answered = {b.ident for b in blocks if b.kind == "tool_result" and b.ident}
    first_user = next((i for i in range(n) if isinstance(msgs[i], dict) and msgs[i].get("role") == "user"), -1)
    full, index = _references(blocks, cfg)
    by_use = {b.ident: full.get(k, {}) for k, b in enumerate(blocks) if b.kind == "tool_use" and b.ident}
    items, counts = [], {}
    for k, b in enumerate(blocks):
        if k % 64 == 63 and (time.perf_counter() - t0) * 1000.0 > cfg.budget_ms:
            return DecayPlan(as_of_step=c, now_step=total, aborted="timeout")
        tok, why, own, an_text = lk.est_tokens(len(b.text)), _reason(b, cfg, literal, answered, first_user), {}, {}
        if not why:
            an_text = _cap(full.get(k, {}), cfg.max_anchors)
            own = dict(an_text)
            for a, w in (by_use.get(b.ident, {}) if b.kind == "tool_result" else {}).items():
                own[a] = max(w, own.get(a, 0.0))
            own = _cap(own, cfg.max_anchors)
            why = "" if own else "unanchored"
        last, age, score, level, rtok = b.step, 0, 1.0, KEEP, tok
        if not why:
            last = _last_reference(b, own, index, steps, cfg)
            age = c - last
            if age < cfg.keep_last_rounds:
                why = "recent"
            else:
                level, rtok, score, why = _level(b, an_text, tok, age, cfg)
        counts[why] = counts.get(why, 0) + 1
        if level:
            counts[LEVEL_NAME[level]] = counts.get(LEVEL_NAME[level], 0) + 1
        items.append(_item(b, last, age, score, level, why, tok, rtok))
    if (time.perf_counter() - t0) * 1000.0 > cfg.budget_ms:
        return DecayPlan(as_of_step=c, now_step=total, aborted="timeout")
    changed = [i for i in items if i.level]
    sig = ("%d|" % c) + "|".join("%s:%d:%s" % (i.key, i.level, i.h) for i in changed)
    return DecayPlan(tuple(items), c, total, counts, sum(i.tokens - i.repl_tokens for i in changed),
                     min((i.msg for i in changed), default=-1),
                     hashlib.blake2b(sig.encode(), digest_size=6).hexdigest())


def plan_decay(body: Any, cfg: Optional[DecayConfig] = None, *, as_of_step: Optional[int] = None,
               literal: bool = False) -> DecayPlan:
    """Score every block of a Messages body as of round `as_of_step` (default: now). Pure and
    deterministic; reads only the body; never raises (a fault is an empty plan with `aborted` set)."""
    try:
        with lk.gc_paused():   # a full collection of the process heap alone can use up budget_ms
            return _plan(body, cfg or DecayConfig(), as_of_step, bool(literal), time.perf_counter())
    except Exception as exc:
        return DecayPlan(aborted="error:" + type(exc).__name__)


def to_scores(plan: DecayPlan) -> dict:
    """The adapter for a consumer: key -> importance in [0, 1]. A keep-set item is 1.0 whatever its age."""
    return {i.key: (i.score if i.reason in ("decay", "kept", "no_gain") else 1.0) for i in plan.items}


# ------------------------------------------------------------ cache awareness: when a decision may move


@dataclass
class _State:
    commit_step: int = 0         # the checkpoint the replayed decisions are as of (0: none)
    last_ts: float = 0.0
    ttl_s: float = 3600.0
    seen_1h: bool = False
    last_reason: str = ""
    zero_streak: int = 0
    disabled: bool = False


class DecayMemo:
    """Bounded per-session memory: one checkpoint step and a clock. No text, no decisions: the decisions
    are recomputed from the history, so they cannot go stale and a restart costs one cold start."""

    def __init__(self, max_sessions: int = 200) -> None:
        self.max_sessions = max_sessions
        self._s: "OrderedDict[str, _State]" = OrderedDict()
        self._lock = threading.Lock()

    def get(self, session: str) -> Optional[_State]:
        with self._lock:
            st = self._s.get(session)
            if st is not None:
                self._s.move_to_end(session)
            return st

    def put(self, session: str, st: _State) -> None:
        with self._lock:
            self._s[session] = st
            self._s.move_to_end(session)
            while len(self._s) > self.max_sessions:
                self._s.popitem(last=False)

    def note_usage(self, session: str, usage: Any) -> None:
        """Fold one response's provider-reported usage in: learn the cache lifetime, and switch the session
        off after two replays that wrote the cache instead of reading it (the prefix moved)."""
        st = self.get(session)
        if st is None or not isinstance(usage, Mapping):
            return

        def num(k: str) -> int:
            v = usage.get(k)
            return v if isinstance(v, int) and not isinstance(v, bool) else 0
        w1, w5 = num("cache_create_1h"), num("cache_create_5m")
        if w1 > 0:
            st.seen_1h, st.ttl_s = True, 3600.0
        elif w5 > 0 and not st.seen_1h:
            st.ttl_s = 300.0
        if st.last_reason == "replay":
            st.zero_streak = st.zero_streak + 1 if (num("cache_read") == 0 and w1 + w5 > 0) else 0
            if st.zero_streak >= 2:
                st.disabled = True

    def __len__(self) -> int:
        return len(self._s)


MEMO = DecayMemo()


@dataclass
class DecayDecision:
    reason: str
    mode: str = ""
    session: str = ""
    cold: bool = False
    commit_step: int = 0
    now_step: int = 0
    plan: Optional[DecayPlan] = None
    levels: dict = field(default_factory=dict)   # item key -> level that applies to THIS request
    delta_tokens: int = 0                        # tokens those levels remove from the wire
    equiv: float = 0.0                           # fresh-input-token equivalents saved; negative = a loss
    warm_net: Optional[float] = None
    warm_breakeven: Optional[int] = None         # replays a warm checkpoint needs to pay for itself
    act: bool = False                            # mode "on" and something to do: a consumer may apply
    cfg: Optional[DecayConfig] = None


def _tokens_from(body: dict, first: int) -> int:
    msgs = body["messages"]
    steps, _ = _steps(msgs)
    return lk.est_tokens(sum(len(b.text) for b in _blocks(msgs, steps, len(msgs)) if b.mi >= first))


def _price(d: DecayDecision, body: dict, cfg: DecayConfig, st: _State, c: int) -> None:
    """Fill the net arithmetic of step zero, section 5, and move the checkpoint when it pays."""
    plan, big_d = d.plan, d.plan.delta_tokens
    import cache_prefix as cp                       # lazy: only a priced decision needs the catalog
    # cache read / 5-minute write of the served model, in fresh-input-token equivalents
    READ_EQ, WRITE_EQ = cp.cache_ratios(body.get("model"))[:2]
    if d.reason == "cold_checkpoint":
        d.equiv, d.levels, st.commit_step = WRITE_EQ * big_d, plan.levels, c
    elif d.reason == "replay":
        d.equiv, d.levels = READ_EQ * big_d, plan.levels
    else:                                           # a warm checkpoint moves the cached prefix
        t = _tokens_from(body, plan.first_msg) if big_d else 0
        net = READ_EQ * t - WRITE_EQ * (t - big_d) if big_d else 0.0
        d.warm_net = net
        d.warm_breakeven = (0 if net >= 0 else math.ceil(-net / (READ_EQ * big_d))) if big_d else None
        if big_d and d.warm_breakeven is not None and d.warm_breakeven <= cfg.warm_horizon_calls:
            d.equiv, d.levels, st.commit_step = net, plan.levels, c
        else:
            d.reason = "warm_no_gain"
    d.delta_tokens = big_d if d.levels else 0


def decide(body: Any, *, session: str, memo: Optional[DecayMemo] = None, cfg: Optional[DecayConfig] = None,
           now: Optional[float] = None, literal: bool = False) -> DecayDecision:
    """Which levels apply to THIS request, given what the cache is doing. Only a cold call moves the
    checkpoint; a warm call replays it; a session's first call decides nothing."""
    cfg, memo = cfg or DecayConfig(), (MEMO if memo is None else memo)   # an empty memo is falsy
    now = time.time() if now is None else float(now)
    if not lk.is_anthropic_messages(body):
        return DecayDecision("shape", cfg=cfg)
    if not session:
        return DecayDecision("no_session", cfg=cfg)
    total = _steps(body["messages"])[1]
    st = memo.get(session)
    if st is None:
        memo.put(session, _State(last_ts=now, ttl_s=cfg.cold_gap_s, last_reason="first_sight"))
        return DecayDecision("first_sight", session=session, now_step=total, cfg=cfg)
    gap, st.last_ts = now - st.last_ts, now
    if st.disabled:
        st.last_reason = "self_disabled"
        return DecayDecision("self_disabled", session=session, now_step=total, cfg=cfg)
    if total < st.commit_step:
        st.commit_step = 0                                  # the client compacted its history
    cold = gap > st.ttl_s
    if cold:
        c, reason = total, "cold_checkpoint"
    elif st.commit_step > 0:
        c, reason = st.commit_step, "replay"
    elif cfg.allow_warm:
        c, reason = total, "warm_checkpoint"
    else:
        st.last_reason = "warm_hold"
        return DecayDecision("warm_hold", session=session, now_step=total, cfg=cfg)
    plan = plan_decay(body, cfg, as_of_step=c, literal=literal)
    st.last_reason = reason
    d = DecayDecision(reason, session=session, cold=cold, commit_step=c, now_step=total, plan=plan, cfg=cfg)
    if plan.aborted:
        d.reason, st.last_reason, st.commit_step = "abort:" + plan.aborted, "aborted", 0
        return d
    _price(d, body, cfg, st, c)
    return d


# ------------------------------------------------------------- the entry a gateway would call


def _detail(d: DecayDecision) -> dict:
    """Counts, sizes and hashes only: never an item's text."""
    p = d.plan
    return {"reason": d.reason, "now_step": d.now_step, "commit_step": d.commit_step, "cold": d.cold,
            "items": len(p.items) if p else 0, "counts": dict(p.counts) if p else {},
            "applied_items": len(d.levels), "delta_tokens": d.delta_tokens, "equiv": round(d.equiv),
            "warm_breakeven": d.warm_breakeven, "plan_hash": p.plan_hash if p else ""}


def observe(body: Any, *, session: str, headers: Any = None, env: Optional[Mapping[str, str]] = None,
            sink: Any = None, memo: Optional[DecayMemo] = None, cfg: Optional[DecayConfig] = None,
            now: Optional[float] = None) -> Optional[DecayDecision]:
    """Mode switch, timer, event. `off` returns None before any analysis. `shadow` and `on` compute the
    same decision; only `on` sets `act`, which tells a consumer it may apply `levels`. The body is never
    touched, and a fault returns None with the event counted."""
    try:
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off":
            return None
        literal = str(lk.header(headers, LITERAL_HEADER) or "").strip().lower() in _TRUE
    except Exception:
        return None
    d, err = None, ""
    with lk.timed() as t:
        try:
            d = decide(body, session=session, memo=memo, cfg=cfg or DecayConfig.from_env(env), now=now,
                       literal=literal)
            d.mode, d.act = mode, (mode == "on" and bool(d.levels))
        except Exception as exc:
            err = type(exc).__name__
    if d is None:
        action, reason, detail = "skip:error", "error:" + err, {}
    else:
        action = ("advise" if mode == "on" else "shadow") if d.levels else "skip:" + d.reason
        reason, detail = d.reason, _detail(d)
    lk.emit(sink, lk.LayerEvent(LAYER, mode, action, False, session=session, reason=reason,
                                overhead_ms=t.ms, detail=detail))
    return d


def observe_usage(session: str, usage: Any, memo: Optional[DecayMemo] = None) -> None:
    """Feed a response's usage back: it teaches the cache lifetime and trips the replay self-disable."""
    try:
        (MEMO if memo is None else memo).note_usage(session, usage)
    except Exception:
        pass


def record_outcome(d: Optional[DecayDecision], usage: Any, *, record_event: Callable, model: str,
                   session: str, request_id: Optional[str] = None, applied: bool = False) -> bool:
    """One ledger row, only when a consumer says it applied the levels and the provider reported usage.
    The figure is an ESTIMATE in fresh-input-token equivalents (basis `decay_net_estimate`); a net loss
    goes in `tokens_spent`, never as a negative or as 0 avoided. True = a row was written."""
    try:
        if not applied or d is None or not d.act:
            return False
        u = usage if isinstance(usage, Mapping) else {}
        if u.get("status") not in (None, 200) or u.get("usage_source") != "body":
            return False
        eq = int(round(d.equiv))
        record_event(LAYER, tokens_avoided=max(eq, 0), tokens_spent=max(-eq, 0), model=model,
                     token_class="in_tok", request_id=request_id if request_id is not None else u.get("request_id"),
                     session=session, basis=BASIS, detail=_detail(d))
        return True
    except Exception:
        return False


def reference_apply(body: Any, d: Optional[DecayDecision]) -> Any:
    """A copy-on-write reference applier for consumers and tests; the gateway never calls it and this
    module never calls it on a request. Returns the SAME object when nothing applies. An item whose
    content no longer matches its recorded hash is skipped, so a stale decision never edits new text."""
    try:
        if d is None or not d.levels or d.plan is None:
            return body
        cfg = d.cfg or DecayConfig()
        msgs = list(body["messages"])
        changed = False
        for it in d.plan.items:
            if d.levels.get(it.key, KEEP) == KEEP:
                continue
            m = msgs[it.msg]
            c = m.get("content")
            if isinstance(c, str):
                if content_hash(c) != it.h:
                    continue
                msgs[it.msg], changed = {**m, "content": replacement(it.kind, c, it.level, cfg)}, True
            elif isinstance(c, list) and isinstance(c[it.blk], dict):
                b = c[it.blk]
                text = b.get("text") if it.kind == "assistant_text" else _result_text(b.get("content"))[0]
                if not isinstance(text, str) or content_hash(text) != it.h:
                    continue
                new = replacement(it.kind, text, it.level, cfg)
                blocks = list(c)
                blocks[it.blk] = {**b, "text": new} if it.kind == "assistant_text" else {**b, "content": new}
                msgs[it.msg], changed = {**m, "content": blocks}, True
        return {**body, "messages": msgs} if changed else body
    except Exception:
        return body
