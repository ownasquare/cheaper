"""`early_exit`: cost-based loop exit, as a SHADOW-ONLY advisory library. It wires nothing.

WHAT IT DECIDES, AND WHO CAN READ IT
------------------------------------
The agent loop lives in the CLIENT. The gateway sees one request at a time: the history so
far, ending in the results of the tools the client just ran. It cannot stop a loop, and it
must not answer "here is the best result so far" itself: that would be a model response the
model never gave. The only thing it can produce is ADVICE, "the last two steps were low value
for their cost, a client could stop here", and today nothing reads advice. So in every mode
the body is returned as the very same object, nothing is cancelled or answered, and `shadow`
and `on` behave alike (`on` is counted as `early_exit.on_is_shadow`). What shadow does is
MEASURE: it records the advice, then adds up what the loop spent after it (`loop_end`).

BOUNDARY WITH THE OTHERS (docs/infra-savings/2026-12-21-layers-c-early-exit.md)
  ShadowSentinel (layers.py)  watches ONE streamed answer for a closing fence; this decides
                              BETWEEN requests of a loop. A stream containing a tool_use is
                              skipped there, which is exactly this layer's traffic.
  depth_limit                 reads the same loop signals but sets a depth CEILING from
                              progress. This one applies a two-in-a-row rule against cost.
  validate, race, multi_probe act inside one request or replace it; none has landed.

THE DEFINITIONS (heuristics, none validated on real tool results)
  turn      messages after the last HUMAN user message: one with no `tool_result` block.
  round     an assistant message with a `tool_use` plus the user message holding its results.
  novel     the estimated tokens (characters // 4) of a round's results whose digest was not
            seen earlier in the turn. A repeated result brings nothing; a result is never kept,
            only an 8-byte `blake2b` digest, so the same input gives the same answer anywhere.
  open      the count of non-completed items in the latest `TodoWrite` call, if any.
  LOW       a round is judged only when EVERY tool in it is read-only (READ_ONLY_TOOLS): a write,
            an edit or a shell command can be the productive step whatever one line it returns.
            Such a round is low-value when its novel tokens are under max(floor, ratio * the
            step's cost) AND the open count did not fall. An explicit completion phrase in the
            assistant words also makes it low, unless something is still open or the result was
            an error.
  cost      input-equivalent tokens of the step's request, from provider-reported usage only
            (`post_usage`): input + 0.1 read + 1.25 write(5m) + 2 write(1h) + 5 output. The
            ratios are list-price defaults and are not read from the catalog.
  advise    two consecutive LOW rounds. A step whose cost is not known yet is judged on the
            floor alone.

NEVER RAISES, NO TEXT STORED
  A fault returns the caller's body and bumps `early_exit.error`. State is in memory only and
  bounded: 500 turns, 256 digests and 64 costs a turn, 2,000 messages scanned. Events and
  counters hold counts, sizes, ratios and a class name, never text. Skipped, with a reason: a
  non-Anthropic body, no session id, no human turn, an over-long turn, the marker
  `x-cheaper-full-completion` (the caller wants the loop run to its end), and a turn whose
  opening text classifies as correctness-critical (`code_fix`, `code_gen`) unless
  `skip_critical=False`.
"""

from __future__ import annotations

import hashlib
import re
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk
import layers
import task_class as tc

LAYER = "early_exit"
# A round is judged only when EVERY tool in it is one of these. A write, an edit or a shell command can be
# the productive step even when its result is one short line ("ok"), so it is never called low.
READ_ONLY_TOOLS = frozenset({"Read", "Grep", "Glob", "LS", "NotebookRead", "WebFetch", "WebSearch", "TodoWrite"})
FULL_COMPLETION_HEADER = "x-cheaper-full-completion"   # new: no existing marker means "run to the end"
FLOOR_TOKENS = 100            # a round that adds fewer novel tokens than this is low: a starting value
VALUE_RATIO = 0.002           # ... or fewer than this share of its own cost: a starting value
ADVISE_AFTER = 2              # consecutive LOW rounds: the spec's two
MAX_SESSIONS = 500             # turns kept, across every session
MAX_DIGESTS = 256             # per turn
MAX_COSTS = 64                # per turn
MAX_SCAN_MESSAGES = 2000
CHARS_PER_TOKEN = 4           # an ESTIMATE, as in the shadow sentinel
BASIS_ADVICE = "mean_step_cost_input_equiv"
BASIS_AFTER = "observed_cost_after_advice"
WEIGHTS = {"cache_read": 0.1, "cache_create_5m": 1.25, "cache_create_1h": 2.0, "output_tokens": 5.0}

COUNTERS = layers.Counters()
LATENCY_MS: deque = deque(maxlen=512)

_DONE = tuple(re.compile(p, re.I) for p in (
    r"\ball\s+(?:\w+\s+){0,3}(?:tests?|checks?)\s+(?:\w+\s+){0,2}(?:pass(?:ed|es|ing)?|green)\b",
    r"\b(?:is|are)\s+(?:now\s+)?(?:complete|completed|done|finished|fixed|resolved)\b",
    r"\bnothing\s+(?:left|else|more)\s+to\s+(?:do|fix|change)\b",
))


def _digest(text: str) -> str:
    return hashlib.blake2b(text.encode("utf-8", "replace"), digest_size=8).hexdigest()


def _tokens(chars: int) -> int:
    return max(0, chars) // CHARS_PER_TOKEN


def _int(v: Any) -> int:
    return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0


def step_cost(usage: Mapping) -> Optional[int]:
    """Input-equivalent tokens of one request, from provider-reported usage; None when it was
    not reported (an estimate is not a cost). Counts only."""
    if not isinstance(usage, Mapping) or usage.get("usage_source") != "body":
        return None
    if usage.get("status") not in (None, 200):
        return None
    total = _int(usage.get("input_tokens"))
    for key, w in WEIGHTS.items():
        total += w * _int(usage.get(key))
    return int(total) if total > 0 else None


def _done_phrase(text: str) -> bool:
    text = text[:4000] + " " + text[-2000:] if len(text) > 6000 else text
    return any(r.search(text) for r in _DONE)


# ----------------------------------------------------------------------------- reading a body


@dataclass(frozen=True)
class RawRound:
    results: tuple              # ((digest, est tokens, is_error), ...), one per tool_result
    open_items: Optional[int]   # non-completed items in a TodoWrite call of this round, else None
    done: bool                  # a completion phrase in the assistant words of this round
    read_only: bool = False     # every tool_use of the round is in READ_ONLY_TOOLS


def _blocks(msg: Any, kind: str) -> list:
    c = msg.get("content") if isinstance(msg, dict) else None
    return [b for b in c if isinstance(b, dict) and b.get("type") == kind] if isinstance(c, list) else []


def _is_human(msg: Any) -> bool:
    """A user message that is not carrying tool results and has some text."""
    if not isinstance(msg, dict) or msg.get("role") != "user":
        return False
    c = msg.get("content")
    if isinstance(c, str):
        return bool(c.strip())
    return isinstance(c, list) and not _blocks(msg, "tool_result") and bool(lk.content_text(c).strip())


def _find_human(msgs: list) -> Optional[int]:
    for i in range(len(msgs) - 1, max(-1, len(msgs) - 1 - MAX_SCAN_MESSAGES), -1):
        if _is_human(msgs[i]):
            return i
    return None


def _open_items(assistant: dict) -> Optional[int]:
    found = None
    for b in _blocks(assistant, "tool_use"):
        todos = (b.get("input") or {}).get("todos") if b.get("name") == "TodoWrite" else None
        if isinstance(todos, list):
            found = sum(1 for t in todos if not (isinstance(t, dict) and t.get("status") == "completed"))
    return found


def _raw_round(assistant: dict, user: dict) -> RawRound:
    res = []
    for b in _blocks(user, "tool_result"):
        text = lk.content_text(b.get("content"))
        res.append((_digest(text), _tokens(len(text)), bool(b.get("is_error"))))
    names = [b.get("name") for b in _blocks(assistant, "tool_use")]
    return RawRound(tuple(res), _open_items(assistant), _done_phrase(lk.content_text(assistant.get("content"))),
                    bool(names) and all(n in READ_ONLY_TOOLS for n in names))


def _rounds(msgs: list, human: int, skip: int) -> tuple:
    """(rounds in the turn, RawRound for every round from index `skip` on). Earlier rounds are
    counted and not read again: they were digested on an earlier request."""
    out, total, i = [], 0, human + 1
    while i + 1 < len(msgs):
        a, u = msgs[i], msgs[i + 1]
        if (isinstance(a, dict) and a.get("role") == "assistant" and _blocks(a, "tool_use")
                and isinstance(u, dict) and u.get("role") == "user" and _blocks(u, "tool_result")):
            if total >= skip:
                out.append(_raw_round(a, u))
            total += 1
            i += 2
        else:
            i += 1
    return total, out


# ----------------------------------------------------------------------------- one turn's state


class _Loop:
    """Counts, digests and sizes of ONE turn of one session. No text, bounded."""

    __slots__ = ("key", "cls", "rounds", "seen", "costs", "open_prev", "low_streak",
                 "last_novel", "advised_at", "after_steps", "after_cost", "after_priced", "ended")

    def __init__(self, key: str, cls: str) -> None:
        self.key, self.cls = key, cls
        self.rounds = 0                         # rounds already digested
        self.seen: "OrderedDict[str, None]" = OrderedDict()
        self.costs: "OrderedDict[int, int]" = OrderedDict()     # request depth -> cost
        self.open_prev: Optional[int] = None
        self.low_streak = 0
        self.last_novel: Optional[int] = None
        self.advised_at: Optional[int] = None
        self.after_steps = 0                    # responses seen from the advising request on
        self.after_cost = 0                     # their provider-reported cost, input-equivalent
        self.after_priced = 0                   # how many of those steps had a reported cost
        self.ended = False                      # its end record was written

    def judge(self, raw: RawRound, cost: Optional[int], floor: int, ratio: float) -> bool:
        """True when this round was low-value. Updates the digests, open count and streak."""
        once = {d: t for d, t, _ in raw.results}
        novel = sum(t for d, t in once.items() if d not in self.seen)
        for d in once:
            self.seen[d] = None
            self.seen.move_to_end(d)
        while len(self.seen) > MAX_DIGESTS:
            self.seen.popitem(last=False)
        open_now = raw.open_items if raw.open_items is not None else self.open_prev
        fell = raw.open_items is not None and self.open_prev is not None and raw.open_items < self.open_prev
        if raw.open_items is not None:
            self.open_prev = raw.open_items
        low = raw.read_only and novel < max(floor, ratio * cost if cost else 0) and not fell
        if raw.done and raw.read_only and not open_now and not any(e for _, _, e in raw.results):
            low = True                          # "all done", nothing open, no error: confirmation only
        self.last_novel = novel
        self.low_streak = self.low_streak + 1 if low else 0
        return low

    def mean_cost(self) -> Optional[int]:
        return int(sum(self.costs.values()) / len(self.costs)) if self.costs else None


@dataclass(frozen=True)
class ExitCtx:
    mode: str
    session: str
    key: str
    depth: int          # complete rounds in the request: the request's own step is depth + 1


class EarlyExit:
    def __init__(self, floor: int = FLOOR_TOKENS, ratio: float = VALUE_RATIO,
                 skip_critical: bool = True, max_sessions: int = MAX_SESSIONS) -> None:
        self.floor, self.ratio, self.skip_critical = floor, ratio, skip_critical
        self.max_sessions = max_sessions
        self._loops: "OrderedDict[tuple, _Loop]" = OrderedDict()    # (session, turn key) -> turn
        self._cur: "OrderedDict[str, str]" = OrderedDict()          # session -> its latest turn key
        self._lock = threading.Lock()

    def _end(self, session: str, loop: Optional[_Loop], mode: str, sink: Any) -> None:
        """When a turn that was advised ends, record what it spent after the advice."""
        if loop is None or loop.advised_at is None or loop.ended:
            return
        loop.ended = True
        COUNTERS.bump("early_exit.loop_end")
        lk.emit(sink, lk.LayerEvent(
            LAYER, mode, "loop_end", False, session=session, reason="advised_turn_ended",
            est_tokens_avoided=loop.after_cost if loop.after_priced else None,
            est_basis=BASIS_AFTER if loop.after_priced else None,
            detail={"advised_at": loop.advised_at, "rounds": loop.rounds, "steps_after": loop.after_steps,
                    "steps_after_priced": loop.after_priced, "class": loop.cls}))

    def _open(self, session: str, key: str, text: str, mode: str, sink: Any) -> _Loop:
        """The turn for (session, key), or a new one. State is keyed by BOTH, so two loops that share
        a session id (a sub-agent beside its parent, if they do share one) keep their own counts and
        never reset each other. When a session starts a new turn, the previous turn's end record is
        written, once; a loop that was parallel and keeps going is not lost, only reported early."""
        with self._lock:
            loop = self._loops.get((session, key))
            if loop is not None:
                self._loops.move_to_end((session, key))
                self._cur[session] = key
                self._cur.move_to_end(session)
                return loop
            prev = self._cur.get(session)
            old = self._loops.get((session, prev)) if prev is not None else None
            loop = self._loops[(session, key)] = _Loop(key, tc.classify_text(text).name)
            self._cur[session] = key
            self._cur.move_to_end(session)
            while len(self._loops) > self.max_sessions:
                _, gone = self._loops.popitem(last=False)
                if gone.advised_at is not None and not gone.ended:
                    COUNTERS.bump("early_exit.evicted_advised")
            while len(self._cur) > self.max_sessions:
                self._cur.popitem(last=False)
        self._end(session, old, mode, sink)
        return loop

    def current(self, session: str) -> Optional[_Loop]:
        """The session's latest turn, or None. Read-only; for tests and a reader."""
        with self._lock:
            key = self._cur.get(session)
            return self._loops.get((session, key)) if key is not None else None

    def _assess(self, mode: str, body: Any, provider: str, headers: Any, session: str, sink: Any):
        """(action, reason, detail, est tokens, est basis, ctx). Reads the body; never changes it."""
        if provider != "anthropic" or not lk.is_anthropic_messages(body):
            return "skip", "not_anthropic_messages", {}, None, None, None
        if not session:
            return "skip", "no_session", {}, None, None, None
        marker = str(lk.header(headers, FULL_COMPLETION_HEADER) or "").strip().lower()
        if marker in ("1", "true", "yes", "on"):
            return "skip", "full_completion", {}, None, None, None
        msgs = body["messages"]
        human = _find_human(msgs)
        if human is None:
            return "skip", "no_human_turn_in_range", {}, None, None, None
        text = lk.content_text(msgs[human].get("content"))
        loop = self._open(session, "%d:%s" % (human, _digest(text)), text, mode, sink)
        if self.skip_critical and loop.cls in tc.CRITICAL:
            return "skip", "critical_class", {"class": loop.cls}, None, None, None
        total, raws = _rounds(msgs, human, loop.rounds)
        if total < loop.rounds:                    # the client compacted the turn: start it again
            with self._lock:
                self._loops.pop((session, loop.key), None)
            loop = self._open(session, "%d:%s" % (human, _digest(text)), text, mode, sink)
            total, raws = _rounds(msgs, human, 0)
        for n, raw in enumerate(raws, start=loop.rounds + 1):
            loop.judge(raw, loop.costs.get(n - 1), self.floor, self.ratio)   # step n-1's request made round n
        loop.rounds = total
        detail = {"depth": total, "low_streak": loop.low_streak, "last_novel_tokens": loop.last_novel,
                  "open_items": loop.open_prev, "class": loop.cls, "costs_known": len(loop.costs)}
        ctx = ExitCtx(mode, session, loop.key, total)
        if loop.advised_at is not None:
            detail.update(advised_at=loop.advised_at, steps_after=loop.after_steps)
            return "after_advice", "loop_continued_after_advice", detail, None, None, ctx
        if loop.low_streak >= ADVISE_AFTER:
            loop.advised_at = total
            est = loop.mean_cost()
            return "would_exit", "two_low_value_steps", detail, est, BASIS_ADVICE if est else None, ctx
        return "continue", "below_two_low_steps", detail, None, None, ctx

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None,
                    session: str = "", sink: Any = None,
                    env: Optional[Mapping[str, str]] = None, mode: Optional[str] = None) -> tuple:
        """Never changes the body: returns the caller's own object. `(body, ctx)`; ctx is None
        when the layer is off or the request was skipped. `mode` is for a caller that has
        already decided (a direct test, before the layer's name is in `layer_kit.LAYERS`); the
        wiring passes None, and then the env, `CHEAPER_LAYERS_DISABLE` and the per-request
        `x-cheaper-layers-off` header decide."""
        try:
            mode = lk.layer_mode(LAYER, headers, env) if mode is None else (
                mode if mode in lk.MODES else "off")
        except Exception:
            COUNTERS.bump("early_exit.error")
            return body, None
        if mode == "off":
            return body, None
        if mode == "on":
            COUNTERS.bump("early_exit.on_is_shadow")
        with lk.timed() as t:
            try:
                action, reason, detail, est, basis, ctx = self._assess(
                    mode, body, provider, headers, session, sink)
            except Exception as exc:                 # a layer fault must never reach the request
                COUNTERS.bump("early_exit.error")
                action, reason, detail, est, basis, ctx = "skip", "error:" + type(exc).__name__, {}, None, None, None
        LATENCY_MS.append(t.ms)
        name = "skip:" + reason if action == "skip" else action
        COUNTERS.bump("early_exit." + (name if action != "skip" else "skip." + reason))
        lk.emit(sink, lk.LayerEvent(LAYER, mode, name, False, session=session, reason=reason,
                                    est_tokens_avoided=est, est_basis=basis, overhead_ms=t.ms,
                                    detail=detail))
        return body, ctx

    def post_usage(self, ctx: Optional[ExitCtx], usage: Any) -> None:
        """Record the provider-reported cost of the request `pre_forward` saw. Never raises."""
        try:
            if ctx is None:
                return
            cost = step_cost(usage)
            if cost is None:
                COUNTERS.bump("early_exit.usage_unreported")        # unknown stays unknown
                return
            with self._lock:
                loop = self._loops.get((ctx.session, ctx.key))
                if loop is None:
                    COUNTERS.bump("early_exit.usage_for_ended_turn")
                    return
                loop.costs[ctx.depth] = cost
                while len(loop.costs) > MAX_COSTS:
                    loop.costs.popitem(last=False)
                if loop.advised_at is not None and ctx.depth >= loop.advised_at:
                    loop.after_steps += 1
                    loop.after_cost += cost
                    loop.after_priced += 1
        except Exception:
            COUNTERS.bump("early_exit.error")

    def finish(self, session: str, sink: Any = None, mode: str = "shadow") -> None:
        """End every turn of a session explicitly (a caller that knows the loop is over)."""
        with self._lock:
            gone = [self._loops.pop(k) for k in [k for k in self._loops if k[0] == session]]
            self._cur.pop(session, None)
        for loop in gone:
            self._end(session, loop, mode, sink)


# ----------------------------------------------------------------------------- module surface


def shadow_row(ev: "lk.LayerEvent", *, model: Optional[str] = None,
               request_id: Optional[str] = None) -> dict:
    """Keyword arguments for `Metrics.record_layer_event` for a `would_exit` or `loop_end` event.

    `tokens_avoided` is 0 ALWAYS. `record_layer_event` values `dollars_avoided` from `model`,
    `tokens_avoided` and `token_class` when it writes the row, so any positive figure here would
    be priced as a saving. The estimate travels in `detail`; a reader that wants dollars values
    `est_tokens_avoided` at the model's input rate (token_class `in_tok`) itself and calls the
    result an estimate. This mirrors `terminate_shadow`.
    """
    return dict(tokens_avoided=0, tokens_spent=0, model=model, token_class="in_tok",
                request_id=request_id, session=ev.session, basis="shadow_estimate",
                detail={**ev.detail, "action": ev.action, "est_tokens_avoided": ev.est_tokens_avoided,
                        "est_basis": ev.est_basis})


def latency_p95() -> Optional[float]:
    return lk.p95(LATENCY_MS)


_DEFAULT: Optional[EarlyExit] = None


def default() -> EarlyExit:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = EarlyExit()
    return _DEFAULT


def pre_forward(body: Any, **kw: Any) -> tuple:
    return default().pre_forward(body, **kw)


def post_usage(ctx: Optional[ExitCtx], usage: Any) -> None:
    default().post_usage(ctx, usage)
