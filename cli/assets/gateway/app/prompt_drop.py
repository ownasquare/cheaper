"""Layer: predictive system-prompt segment dropping (list-expand set, layer 5, PHASE TWO, kill switch `prompt_drop`).

WHAT THE SPEC ASKED FOR, AND WHAT THE REPO CAN SUPPORT
------------------------------------------------------
The spec: track which system-prompt segments were relevant to recent requests of a task class, drop the ones with
zero relevance in the last N turns, keep the full prompt for a retry, never drop a segment marked required. Phase two,
because it needs relevance tracking across turns. Evidence and a verdict per premise:
docs/infra-savings/2026-12-21-list-expand-set-prompt-drop.md. In short:

  1. The gateway does not author `system`; the harness does. A system prompt has no segment delimiter and no
     "required" marker exists on the wire. The honest units are the blocks the client sent; inside a block a
     markdown heading is a guess. So EVERYTHING is required unless a caller declares a segment droppable.
  2. `system` is the head of the cached prefix. A drop that changes between requests rewrites the cache and, once a
     thinking block exists, fails the provider's prefix check. The only form that is legal and can pay is a drop
     that is a pure function of the ORIGINAL system, decided on the first call and replayed unchanged.
  3. Relevance has no usage signal: the gateway sees counts, never the reply. Vocabulary overlap says a segment was
     MENTIONED, not NEEDED. A prohibition or a protocol is zero-relevance until the moment it matters, which is
     exactly the segment this rule would drop first.
  4. "The full prompt remains available for retry" is true by construction (the client re-sends the whole system on
     every request) and inert: nothing in the gateway observes the failure that would trigger a retry.

WHAT THIS MODULE IS
-------------------
A pure shadow library. Nothing in `app/` imports it, it changes no request, and every result is a report:

  segment_system  the blocks of `system`, optionally split at markdown headings and top-level XML tags into a
                  LOSSLESS partition. Digest = sha256 of the text, the key `template_select`'s head slot uses.
  Tracker         bounded, in memory, per session: a window of relevance scores per (task class, segment); across
                  sessions: how often a segment was ever relevant in a session that lived long enough to show it,
                  and how often a session that began in a shortenable class later hit a critical one.
  net-cost maths  pure functions in base-input-token equivalents: what a head `d` tokens shorter saves over a
                  session, what a mid-session switch costs, the call at which a switch pays back.
  shadow()        one request in, a `Plan` out: which declared segments WOULD be dropped, why not, and the net.

NOT DONE, ON PURPOSE: no `LAYERS` entry, no `features.py` row, no `apply_more` stage, no `app.py` hook. With no
declared droppable segment (the only state any client can produce today) every plan is `none`. `proposal_text` and
`registry_entry` turn evidence into a DRAFT variant for the human approval `template_select`'s registry already
requires; this module never serves one.

KILL SWITCHES: CHEAPER_LAYER_PROMPT_DROP=off|shadow|on (default off; `on` behaves as `shadow`),
CHEAPER_LAYERS_DISABLE=1, `x-cheaper-layers-off: prompt_drop|all`, `x-cheaper-literal` (proposed, whole request).

PRIVACY. Nothing is written to disk. The tracker keeps 12-hex digests, class names and small integers. The segment
memo keeps each segment's distinctive words (in memory, bounded, per process); no request body is retained.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass, field
from typing import Any, Mapping, Optional

import cache_prefix as cp
import layer_kit as lk
import layers
import task_class as tc

LAYER = "prompt_drop"
DROPPABLE_HEADER = "x-cheaper-droppable"   # proposed: comma-separated segment digests (12 hex), per request
LITERAL_HEADER = "x-cheaper-literal"       # proposed: the whole request is left alone
_TRUTHY = ("1", "true", "yes", "on")

WINDOW = 6                    # spec: "the last N turns"; a turn is one request (a tool-result request counts)
MATURE_TURNS = 6              # a session counts toward cross-session evidence after this many requests
MAX_SESSIONS = 500            # LRU bound on sessions held
MAX_KEYS = 64                 # (class, segment) windows kept per session
MAX_AGG = 4096                # cross-session (class, segment) entries kept
MIN_SEGMENT_CHARS = 800       # a smaller section is merged into the one before it
TERM_MIN_LEN = 5              # shortest word that counts as vocabulary
DF_MAX = 2                    # a word found in more than this many segments of one prompt is not distinctive
MAX_TERMS = 24                # distinctive words kept per segment
MIN_HITS = 1                  # shared distinctive words that make a segment "relevant" to a turn
MAX_REL_RATE = 0.02           # a pin needs the upper bound of its relevance rate under this
WILSON_Z = 1.645              # one-sided 95%
CHARS_PER_TOKEN_SAVING = 4.0  # a saving is counted at 4 chars a token (fewer tokens than the kit's 3.5)
READ_MULT = 0.1               # cache read, in base input tokens (docs: 0.1, with per-model exceptions)
WRITE_MULT = 1.25             # 5-minute cache write
MEDIAN_SESSION_CALLS = 203    # step-one median session length (relayed)
MEDIAN_PROMPT_TOKENS = 256_116  # step-one median prompt size (relayed)

OFF, SHADOW, ON = "off", "shadow", "on"
COUNTERS = layers.Counters()


def mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """off | shadow | on. `layer_kit.layer_mode` once this layer is in `LAYERS`, and the same rules in the same
    order before that (registering it is a separate patch). Fail-closed: anything unknown is off."""
    if LAYER in lk.LAYERS:
        return lk.layer_mode(LAYER, headers, env)
    env = lk._default_env() if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in _TRUTHY:
        return OFF
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return OFF
    raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), OFF)).strip().lower()
    return raw if raw in lk.MODES else OFF


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ----------------------------------------------------------------------------- segmentation

_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_HEADING = re.compile(r"^#{1,3}[ \t]+\S")
_TAG_OPEN = re.compile(r"^<([A-Za-z][\w.:-]*)(?:[ \t][^<>\n]*)?>[ \t]*$")
_TAG_CLOSE = re.compile(r"^</([A-Za-z][\w.:-]*)>[ \t]*$")
_WORD = re.compile(r"[A-Za-z]{%d,}" % TERM_MIN_LEN)
_MEMO_MAX = 32
_MEMO: "OrderedDict[tuple, tuple]" = OrderedDict()
_MEMO_LOCK = threading.Lock()


@dataclass(frozen=True)
class Segment:
    digest: str                     # sha256 of this segment's text (the registry key for a whole block)
    block: int                      # index of the `system` block it came from
    start: int                      # char offsets inside that block: text[start:end]
    end: int
    kind: str                       # "block" (the whole block) or "section"
    cached: bool                    # the block carries the client's own cache_control anchor
    block_sha: str                  # sha256 of the whole block
    terms: frozenset = field(default=frozenset(), compare=False, repr=False)

    @property
    def d12(self) -> str:
        return self.digest[:12]

    @property
    def chars(self) -> int:
        return self.end - self.start

    @property
    def saving_tokens(self) -> int:
        """Tokens a drop is credited with: chars / 4, fewer than the kit's 3.5 (a saving is never over-counted)."""
        return int(self.chars / CHARS_PER_TOKEN_SAVING)


def _split_offsets(text: str) -> list:
    """Offsets where a section may start: ATX headings (levels 1-3) and top-level XML tags, never inside a
    fenced code block or inside an open tag. Always starts with 0."""
    offs = [0]
    fence = None
    depth = 0
    pos = 0
    for line in text.split("\n"):
        bare = line.rstrip("\r")
        m = _FENCE.match(bare)
        if m:
            fence = m.group(1) if fence is None else (None if m.group(1) == fence else fence)
        elif fence is None:
            if _TAG_CLOSE.match(bare):
                depth = max(0, depth - 1)
            elif _TAG_OPEN.match(bare):
                if depth == 0 and pos > 0:
                    offs.append(pos)
                depth += 1
            elif depth == 0 and pos > 0 and _HEADING.match(bare):
                offs.append(pos)
        pos += len(line) + 1
    return offs


def _bounds(text: str, min_chars: int) -> list:
    """A lossless partition of `text`: consecutive (start, end) pairs. A piece closes at the first section start
    that is at least `min_chars` after it began, so a short section runs on into the one after it, and a short
    tail is merged into the piece before it. Every piece is at least `min_chars` long unless the text is shorter."""
    cuts = [0]
    for o in _split_offsets(text)[1:]:
        if o - cuts[-1] >= min_chars:
            cuts.append(o)
    if len(cuts) > 1 and len(text) - cuts[-1] < min_chars:
        cuts.pop()
    edge = cuts + [len(text)]
    return list(zip(edge[:-1], edge[1:]))


def _vocab(text: str) -> set:
    return {w.lower() for w in _WORD.findall(text)}


def _text_blocks(system: Any) -> list:
    """(index, text, cached) for each non-empty text block of a `system` value (a str or a block list)."""
    if isinstance(system, str):
        return [(0, system, False)] if system.strip() else []
    out = []
    if isinstance(system, list):
        for i, b in enumerate(system):
            if (isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
                    and b["text"].strip()):
                out.append((i, b["text"], "cache_control" in b))
    return out


def segment_system(system: Any, *, split: bool = True, min_chars: int = MIN_SEGMENT_CHARS) -> tuple:
    """The segments of `system`: one per text block, or, with `split`, one per section of each block. The
    pieces of a block concatenate back to it exactly. Deterministic and memoised on the blocks' digests, so a
    session's repeated `system` costs one hash per block. Never raises: a bad value is an empty tuple."""
    try:
        blocks = _text_blocks(system)
        keyed = tuple((i, sha256_text(t), c) for i, t, c in blocks)
        key = (keyed, bool(split), int(min_chars))
        with _MEMO_LOCK:
            hit = _MEMO.get(key)
            if hit is not None:
                _MEMO.move_to_end(key)
                return hit
        raw = []                                        # (block, start, end, text, cached, block_sha, kind)
        for (i, text, cached), (_, bsha, _c) in zip(blocks, keyed):
            spans = _bounds(text, min_chars) if split else [(0, len(text))]
            for a, b in spans:
                raw.append((i, a, b, text[a:b], cached, bsha, "block" if (a, b) == (0, len(text)) else "section"))
        vocabs = [_vocab(r[3]) for r in raw]
        df: dict = {}
        for v in vocabs:
            for w in v:
                df[w] = df.get(w, 0) + 1
        segs = []
        for r, v in zip(raw, vocabs):
            pick = sorted((w for w in v if df[w] <= DF_MAX), key=lambda w: (-len(w), w))[:MAX_TERMS]
            segs.append(Segment(sha256_text(r[3]), r[0], r[1], r[2], r[6], r[4], r[5], frozenset(pick)))
        out = tuple(segs)
        with _MEMO_LOCK:
            _MEMO[key] = out
            while len(_MEMO) > _MEMO_MAX:
                _MEMO.popitem(last=False)
        return out
    except Exception:
        COUNTERS.bump("prompt_drop.segment_error")
        return ()


# ----------------------------------------------------------------------------- relevance of a turn

_TURN_HALF = 4000


def _clip(text: str) -> str:
    return text if len(text) <= 2 * _TURN_HALF else text[:_TURN_HALF] + "\n" + text[-_TURN_HALF:]


def _assistant_text(content: Any) -> str:
    """What the model did last: its text and the name and arguments of each tool call. Never a tool result."""
    if isinstance(content, str):
        return content
    out = []
    for b in content if isinstance(content, list) else ():
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text" and isinstance(b.get("text"), str):
            out.append(b["text"])
        elif b.get("type") == "tool_use":
            out.append(str(b.get("name") or ""))
            out.append(_clip(str(b.get("input") or "")))
    return "\n".join(out)


def turn_text(body: Any) -> str:
    """The words a segment is compared with: the last user message's text, and the last assistant message's text
    and tool calls. Tool results, thinking and images contribute nothing (a tool result echoes files, not intent)."""
    msgs = body.get("messages") if isinstance(body, dict) else None
    if not isinstance(msgs, list):
        return ""
    user = asst = None
    for m in reversed(msgs):
        if not isinstance(m, dict):
            continue
        if user is None and m.get("role") == "user":
            user = lk.content_text(m.get("content"))
        elif asst is None and m.get("role") == "assistant":
            asst = _assistant_text(m.get("content"))
        if user is not None and asst is not None:
            break
    return _clip(user or "") + "\n" + _clip(asst or "")


def turn_terms(body: Any) -> frozenset:
    return frozenset(_vocab(turn_text(body)))


def relevance(seg: Segment, terms: frozenset) -> int:
    """How many of the segment's distinctive words the turn uses. A score of this kind says the segment was
    MENTIONED; it cannot say it was needed."""
    return len(seg.terms & terms)


def classify(body: Any) -> str:
    """The task class of the last user turn (`task_class`): never a verdict, and `default` for a tool-result turn."""
    return tc.classify_text(lk.last_user_text(body) if isinstance(body, dict) else "").name


# ----------------------------------------------------------------------------- net cost
# Units: base input tokens (a fresh input token is 1). `read` and `write` are the provider's multipliers; `d` is the
# number of head tokens a drop removes; `prefix_tokens` is the whole cached prefix BEFORE the drop.


def wilson_upper(k: int, n: int, z: float = WILSON_Z) -> float:
    """One-sided upper bound of a proportion k/n. 1.0 when n is 0: no sessions is no evidence."""
    if n <= 0:
        return 1.0
    p = min(1.0, max(0.0, k / n))
    z2 = z * z
    centre = p + z2 / (2 * n)
    spread = z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n))
    return min(1.0, (centre + spread) / (1 + z2 / n))


def min_sessions_for(max_rate: float = MAX_REL_RATE, z: float = WILSON_Z) -> int:
    """The fewest sessions, none of them relevant, whose upper bound is at most `max_rate`: n >= z^2 (1/rate - 1)."""
    if not 0 < max_rate < 1:
        raise ValueError("max_rate must be between 0 and 1")
    return int(math.ceil(z * z * (1.0 / max_rate - 1.0)))


def session_gain(d: float, calls: int, *, read: float = READ_MULT, write: float = WRITE_MULT) -> float:
    """What a head `d` tokens shorter from the FIRST call saves over `calls` requests: the one write it does not
    make plus a read it does not make on every later call. A floor: each cache expiry adds d * (write - read)."""
    if d <= 0 or calls <= 0:
        return 0.0
    return d * (write + (calls - 1) * read)


def switch_penalty(prefix_tokens: float, *, read: float = READ_MULT, write: float = WRITE_MULT) -> float:
    """What changing the head at a call whose whole prefix was cached costs: the prefix is written, not read."""
    return max(0.0, prefix_tokens) * (write - read)


def switch_breakeven_calls(prefix_tokens: float, d: float, *, read: float = READ_MULT,
                           write: float = WRITE_MULT) -> Optional[int]:
    """Calls that must follow a mid-session drop of `d` tokens for it to repay its rewrite: the new, shorter prefix
    (prefix - d) is written, and each later call then saves d reads. None when nothing is saved."""
    if d <= 0 or read <= 0:
        return None
    return int(math.ceil(max(0.0, prefix_tokens - d) * (write - read) / (d * read) - 1e-9))


def flip_net(d: float, prefix_tokens: float, restore_call: int, *, read: float = READ_MULT,
             write: float = WRITE_MULT) -> float:
    """Net of a pin of `d` tokens, in place from call 1, that is undone at call `restore_call` (>= 2) because a
    dropped segment was needed: the saving on calls 1 .. restore_call-1, minus the rewrite of the full prefix."""
    k = max(2, int(restore_call))
    return d * (write + (k - 2) * read) - prefix_tokens * (write - read)


def flip_breakeven_call(d: float, prefix_tokens: float, *, read: float = READ_MULT,
                        write: float = WRITE_MULT) -> Optional[int]:
    """The earliest call at which a pin can be undone and still net zero or better; None when nothing is saved."""
    if d <= 0 or read <= 0:
        return None
    k = 2 + (prefix_tokens * (write - read) / d - write) / read
    return max(2, int(math.ceil(k - 1e-9)))


def max_flip_probability(d: float, prefix_tokens: float, calls: int, restore_call: int, *,
                         read: float = READ_MULT, write: float = WRITE_MULT) -> float:
    """The chance a pin may be undone at `restore_call` before its expected net falls below zero:
    (1 - p) * gain + p * flip_net >= 0, so p <= gain / (gain - flip_net)."""
    g = session_gain(d, calls, read=read, write=write)
    f = flip_net(d, prefix_tokens, restore_call, read=read, write=write)
    if g <= 0:
        return 0.0
    if f >= 0:
        return 1.0
    return g / (g - f)


# ----------------------------------------------------------------------------- the tracker

ELIGIBLE = (tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW)    # the classes a layer may shorten for (task_class)


class _Sess:
    __slots__ = ("first", "early", "turns", "mature", "keys", "ever", "win", "flipped", "last_cls")

    def __init__(self, first: str, early: bool) -> None:
        self.first, self.early = first, early
        self.turns = 0
        self.mature = False
        self.keys: set = set()          # segment digests tracked (bounded)
        self.ever: set = set()          # digests relevant to at least one turn
        self.win: dict = {}             # (class, digest) -> deque of scores
        self.flipped = False            # a critical class followed a start in another class
        self.last_cls = tc.DEFAULT


class Tracker:
    """In-memory and bounded; digests, class names and small integers only."""

    def __init__(self, *, max_sessions: int = MAX_SESSIONS, window: int = WINDOW,
                 mature_turns: int = MATURE_TURNS) -> None:
        self.max_sessions, self.window, self.mature_turns = max_sessions, window, mature_turns
        self._s: "OrderedDict[str, _Sess]" = OrderedDict()
        self._agg: "OrderedDict[tuple, list]" = OrderedDict()   # (first class, digest) -> [mature, relevant]
        self._cls: dict = {}                                    # first class -> [started, mature, flipped]
        self._lock = threading.RLock()

    def __len__(self) -> int:
        return len(self._s)

    def effective_class(self, session: str, cls: str, has_text: bool) -> str:
        """A tool-result turn has no user text and classifies as `default`; it keeps the class of the last
        human turn of its session. A human turn that matches nothing stays `default`."""
        if has_text or not session:
            return cls
        with self._lock:
            st = self._s.get(session)
            return st.last_cls if st is not None else cls

    def _bump(self, first: str, d12: str, n: int, rel: int) -> None:
        key = (first, d12)
        row = self._agg.get(key)
        if row is None:
            row = self._agg[key] = [0, 0]
            while len(self._agg) > MAX_AGG:
                self._agg.popitem(last=False)
        else:
            self._agg.move_to_end(key)
        row[0] += n
        row[1] += rel

    def observe(self, session: str, cls: str, segments: tuple, terms: frozenset, *,
                early: bool = False) -> dict:
        """Record one request: each segment's score against this turn. Returns {digest12: score}. `early` says
        the session was first seen at its start, so it may feed the cross-session counts."""
        scores = {s.d12: relevance(s, terms) for s in segments}
        if not session:
            return scores
        with self._lock:
            st = self._s.get(session)
            if st is None:
                st = self._s[session] = _Sess(cls, early)
                if early:
                    self._cls.setdefault(cls, [0, 0, 0])[0] += 1
                while len(self._s) > self.max_sessions:
                    self._s.popitem(last=False)
            self._s.move_to_end(session)
            st.turns += 1
            if cls != tc.DEFAULT:
                st.last_cls = cls
            for d, sc in scores.items():
                if d not in st.keys:
                    if len(st.keys) >= MAX_KEYS:
                        continue
                    st.keys.add(d)
                dq = st.win.get((cls, d))
                if dq is None and len(st.win) < MAX_KEYS:
                    dq = st.win[(cls, d)] = deque(maxlen=self.window)
                if dq is not None:
                    dq.append(sc)
                if sc >= MIN_HITS and d not in st.ever:
                    st.ever.add(d)
                    if st.mature and st.early:
                        self._bump(st.first, d, 0, 1)
            if cls in tc.CRITICAL and st.first not in tc.CRITICAL and not st.flipped:
                st.flipped = True
                if st.mature and st.early:
                    self._cls[st.first][2] += 1
            if not st.mature and st.turns >= self.mature_turns:
                st.mature = True
                if st.early:
                    c = self._cls.setdefault(st.first, [0, 0, 0])
                    c[1] += 1
                    c[2] += 1 if st.flipped else 0
                    for d in st.keys:
                        self._bump(st.first, d, 1, 1 if d in st.ever else 0)
        return scores

    def zero_relevance(self, session: str, cls: str, d12: str) -> Optional[bool]:
        """True when the segment scored below MIN_HITS on each of the last `window` requests of this class in this
        session; None until that many have been seen (unknown stays unknown)."""
        with self._lock:
            st = self._s.get(session)
            dq = st.win.get((cls, d12)) if st is not None else None
            if dq is None or len(dq) < self.window:
                return None
            return all(x < MIN_HITS for x in dq)

    def evidence(self, first_class: str, d12: str) -> tuple:
        """(sessions that began in `first_class`, lived MATURE_TURNS requests and contained the segment,
        how many of those found it relevant at least once)."""
        with self._lock:
            row = self._agg.get((first_class, d12))
            return (row[0], row[1]) if row else (0, 0)

    def flip_stats(self, first_class: str) -> tuple:
        """(mature sessions that began in `first_class`, how many of them later hit a critical class)."""
        with self._lock:
            c = self._cls.get(first_class)
            return (c[1], c[2]) if c else (0, 0)

    def first_class(self, session: str) -> Optional[str]:
        with self._lock:
            st = self._s.get(session)
            return st.first if st is not None else None

    def turns(self, session: str) -> int:
        with self._lock:
            st = self._s.get(session)
            return st.turns if st is not None else 0

    def forget(self, session: str) -> None:
        with self._lock:
            self._s.pop(session, None)

    def report(self) -> dict:
        with self._lock:
            return {"sessions": len(self._s), "evidence_keys": len(self._agg),
                    "classes": {k: {"started": v[0], "mature": v[1], "flipped": v[2]}
                                for k, v in self._cls.items()}}


TRACKER = Tracker()


# ----------------------------------------------------------------------------- the plan

_D12 = re.compile(r"^[0-9a-f]{12}$")


@dataclass(frozen=True)
class Candidate:
    d12: str
    saving_tokens: int
    sessions: int                    # mature sessions that began in this class and held the segment
    relevant: int                    # of those, how many found it relevant at least once
    upper: float                     # Wilson upper bound of relevant / sessions
    zero_window: Optional[bool]      # zero relevance on the last `window` requests of this class; None = unknown


@dataclass(frozen=True)
class Plan:
    """What the layer WOULD do. `ceiling_tokens` is the saving of the segments that pass every guard, before any
    cache effect; `gain_tokens` and `penalty_tokens` are in base-input-token equivalents (see the net-cost maths)."""
    mode: str
    verdict: str          # off | skip:<why> | none | held | pin_candidate | blocked_prefix_check |
    #                       switch_pays_within_horizon | switch_over_horizon | error
    cls: str = ""
    first_call: bool = False
    segments: int = 0
    declared: int = 0
    candidates: tuple = ()
    ceiling_tokens: int = 0
    gain_tokens: float = 0.0
    penalty_tokens: float = 0.0
    breakeven_calls: Optional[int] = None
    flip_mature: int = 0
    flip_hit: int = 0


def declared_digests(headers: Any = None, droppable: Any = None) -> frozenset:
    """The segments a caller declared droppable: digests (a full sha256 is cut to 12 hex) from the argument and from
    `x-cheaper-droppable`. Anything that is not hex is ignored. Nothing is droppable unless named here."""
    out = set()
    raw = lk.header(headers, DROPPABLE_HEADER) or ""
    for item in list(droppable or ()) + raw.split(","):
        d = str(item).strip().lower()[:12]
        if _D12.match(d):
            out.add(d)
    return frozenset(out)


def proposal_text(block_text: str, drop: Any, *, min_chars: int = MIN_SEGMENT_CHARS) -> Optional[str]:
    """`block_text` without the sections whose digests (12 hex) are in `drop`, or None when nothing would be
    dropped, everything would, or the result is not shorter. A whole-block drop is not expressible: the variant
    text a `template_select` registry accepts must be non-empty."""
    gone = {str(d).strip().lower()[:12] for d in drop}
    spans = _bounds(block_text, min_chars)
    kept = [block_text[a:b] for a, b in spans if sha256_text(block_text[a:b])[:12] not in gone]
    out = "".join(kept)
    if len(kept) == len(spans) or not out.strip() or len(out) >= len(block_text):
        return None
    return out


def registry_entry(block_text: str, variant_text: str, *, rung: str = "short") -> dict:
    """A DRAFT `system` entry for `template_select`'s registry: unapproved (`approved_by` empty), so it is never
    served until a person writes their name in it."""
    return {"full_sha256": sha256_text(block_text),
            "variants": {rung: {"text": variant_text, "approved_by": ""}}}


def report() -> dict:
    """Counts only: what the module saw and what it would have done."""
    return {"counters": COUNTERS.snapshot(), "tracker": TRACKER.report()}


def _prefix_tokens(body: dict) -> int:
    return lk.est_tokens(len(json.dumps(body, separators=(",", ":"), ensure_ascii=False, default=str)))


def _done(plan: Plan) -> Plan:
    COUNTERS.bump("prompt_drop.verdict." + plan.verdict)
    return plan


def _judge(md, segs, pick, cls, first_call, body, tr, session, horizon, prefix_tokens, read, write) -> Plan:
    """The decision, read from the tracker as it stood BEFORE this request was recorded."""
    base = dict(mode=md, cls=cls, first_call=first_call, segments=len(segs), declared=len(pick))
    if not pick:
        return Plan(verdict="none", **base)
    if cls not in ELIGIBLE:
        return Plan(verdict="skip:class", **base)
    first = tr.first_class(session) or cls
    flip_n, flip_k = tr.flip_stats(first)
    base.update(flip_mature=flip_n, flip_hit=flip_k)
    cands = []
    for s in pick:
        if s.cached:                          # the client's own cache anchor is required
            continue
        n, rel = tr.evidence(first, s.d12)
        cands.append(Candidate(s.d12, s.saving_tokens, n, rel, wilson_upper(rel, n),
                               tr.zero_relevance(session, cls, s.d12)))
    if not cands:
        return Plan(verdict="skip:cached", **base)
    cands = tuple(cands)
    if first_call:
        ok = [c for c in cands if c.upper <= MAX_REL_RATE]
        if not ok:
            return Plan(verdict="held", candidates=cands, **base)
        d = sum(c.saving_tokens for c in ok)
        return Plan(verdict="pin_candidate", candidates=cands, ceiling_tokens=d,
                    gain_tokens=session_gain(d, horizon, read=read, write=write), **base)
    if cp.has_thinking_blocks(body):          # a change now fails the provider's prefix check
        return Plan(verdict="blocked_prefix_check", candidates=cands, **base)
    ok = [c for c in cands if c.zero_window is True]
    if not ok:
        return Plan(verdict="held", candidates=cands, **base)
    d = sum(c.saving_tokens for c in ok)
    big_p = prefix_tokens if prefix_tokens is not None else _prefix_tokens(body)
    remaining = max(0, horizon - tr.turns(session))      # calls from this one on
    be = switch_breakeven_calls(big_p, d, read=read, write=write)
    pays = be is not None and remaining >= be
    return Plan(verdict="switch_pays_within_horizon" if pays else "switch_over_horizon", candidates=cands,
                ceiling_tokens=d, gain_tokens=d * read * remaining,
                penalty_tokens=switch_penalty(big_p - d, read=read, write=write), breakeven_calls=be, **base)


def shadow(body: Any, headers: Any = None, env: Optional[Mapping[str, str]] = None, *, session: str = "",
           tracker: Optional[Tracker] = None, droppable: Any = None, split: bool = True,
           min_chars: int = MIN_SEGMENT_CHARS, horizon: int = MEDIAN_SESSION_CALLS,
           prefix_tokens: Optional[float] = None, read: float = READ_MULT, write: float = WRITE_MULT) -> Plan:
    """One request in, a `Plan` out. Never changes `body`, returns nothing to apply and never raises. `on` is the
    same as `shadow`. The tracker records the request after it has been judged, in both modes."""
    md = mode(headers, env)
    if md == OFF:
        return Plan(OFF, "off")
    try:
        tr = TRACKER if tracker is None else tracker       # an EMPTY tracker is falsy: test for None, not truth
        COUNTERS.bump("prompt_drop.seen")
        if not (isinstance(body, dict) and isinstance(body.get("messages"), list) and "system" in body):
            return _done(Plan(md, "skip:not_messages"))
        if str(lk.header(headers, LITERAL_HEADER) or "").strip().lower() in _TRUTHY:
            return _done(Plan(md, "skip:literal"))
        if not session:
            return _done(Plan(md, "skip:no_session"))
        segs = segment_system(body["system"], split=split, min_chars=min_chars)
        if not segs:
            return _done(Plan(md, "skip:no_system"))
        text = lk.last_user_text(body)
        cls = tr.effective_class(session, tc.classify_text(text).name, bool(text.strip()))
        first_call = len(body["messages"]) == 1
        declared = declared_digests(headers, droppable)
        pick = [s for s in segs if s.d12 in declared]
        plan = _judge(md, segs, pick, cls, first_call, body, tr, session, horizon, prefix_tokens, read, write)
        tr.observe(session, cls, segs, turn_terms(body), early=first_call)
        return _done(plan)
    except Exception:
        COUNTERS.bump("prompt_drop.error")
        return Plan(md, "error")
