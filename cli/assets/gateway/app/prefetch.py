"""Layer: speculative pre-fetching (spec section 1), as a predictor with a refusing guard.

WHAT THE SPEC ASKED FOR
-----------------------
Predict the next request type from the session's recent types; above a confidence
threshold, fire a cheap speculative call and store the result in the semantic cache so
the real next request is served from it.

WHY IT CANNOT FIRE (all observed in this repo, 2026-12-21; see
docs/infra-savings/2026-12-21-six-more-layers-feasibility.md)
  1. There is no managed key. The gateway forwards the caller's own credential
     (`_FWD_EXACT` in app.py) and has no key of its own. The spec's guardrail forbids a
     speculative call on a paid key and says to fall back to a no-op when none exists,
     so today every plan is a no-op by the spec's own rule.
  2. There is no semantic cache to store the result in. It is phase 3 of the sibling
     plan, default off, not built.
  3. A predicted request TYPE is not a request. Whatever is stored for "a summarize call
     is likely" cannot match the content of an unseen prompt, so it cannot hit.
  4. The spec's data source, "the per-request log", has no request type: `decisions`
     stores tier, model and reason. The predictor counts its own classifications
     (task_class.py) instead.

WHAT SHIPS
----------
A bigram predictor, a rolling hit/miss tracker with the spec's auto-disable (miss rate
over 70 % across a full window of 50 predictions), a per-session sunk-cost budget, and a
`plan` that returns `fire` only when every guard passes, including a managed key. This
module never performs a call: it imports no HTTP client, and a test pins that. In
`shadow` mode it scores its own predictions against what actually arrived next, which
answers the only question that matters before building the rest: how predictable is
this traffic?

CREDENTIALS
-----------
`pre_forward` reads the request headers for exactly one thing, the kill header. It never
stores, returns or emits a header value, and the managed-key setting is read for presence
only. A test feeds a secret in both places and searches every emitted object for it.
"""

from __future__ import annotations

import os
import threading
from collections import OrderedDict, defaultdict, deque
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk
import task_class as tc

LAYER = "prefetch"
THRESHOLD = 0.6                       # spec: PREFETCH_THRESHOLD
MIN_SUPPORT = 5                       # a bigram seen once has confidence 1.0; require evidence
WINDOW = 50                           # spec: rolling window of 50 predictions
MISS_LIMIT = 0.70                     # spec: disable above 70 % misses
SESSION_SUNK_CAP = 2000               # tokens of speculative spend allowed per session
SPECULATIVE_TIER = "haiku"            # spec: the cheapest model in the class
SPECULATIVE_MAX_OUTPUT = 64           # spec: short max-output cap
MAX_SESSIONS = 2000
MANAGED_KEY_ENV = "CHEAPER_PREFETCH_MANAGED_KEY"      # presence only, value never read out


@dataclass(frozen=True)
class Prediction:
    next_class: str
    confidence: float
    support: int


class TransitionModel:
    """Bigram (or trigram with order=2) frequency counts over task classes.

    Counts are global across sessions; each session keeps only its last `order` classes.
    `default` (nothing matched) is ignored on both sides: it carries no information.
    """

    def __init__(self, order: int = 1, max_sessions: int = MAX_SESSIONS) -> None:
        if order not in (1, 2):
            raise ValueError("order must be 1 or 2")
        self.order = order
        self.max_sessions = max_sessions
        self._counts: dict = defaultdict(lambda: defaultdict(int))
        self._hist: "OrderedDict[str, deque]" = OrderedDict()
        self._lock = threading.Lock()

    def observe(self, session: str, cls: str) -> None:
        if cls not in tc.CLASSES:
            return
        with self._lock:
            h = self._hist.get(session)
            if h is None:
                h = deque(maxlen=self.order)
                self._hist[session] = h
                while len(self._hist) > self.max_sessions:
                    self._hist.popitem(last=False)
            else:
                self._hist.move_to_end(session)
            if len(h) == self.order:
                self._counts[tuple(h)][cls] += 1
            h.append(cls)

    def predict(self, session: str, min_support: int = MIN_SUPPORT) -> Optional[Prediction]:
        with self._lock:
            h = self._hist.get(session)
            if h is None or len(h) < self.order:
                return None
            nxt = self._counts.get(tuple(h))
            if not nxt:
                return None
            support = sum(nxt.values())
            if support < min_support:
                return None
            best = max(sorted(nxt), key=lambda k: nxt[k])
            return Prediction(best, nxt[best] / support, support)


class PrefetchTracker:
    """Rolling hit/miss window with the spec's auto-disable, plus per-session sunk cost.

    Disabling LATCHES: once tripped it stays tripped until `reset()`. A layer that flips
    itself back on by itself because the window rolled over would defeat the guardrail.
    """

    def __init__(self, window: int = WINDOW, miss_limit: float = MISS_LIMIT) -> None:
        self.window = window
        self.miss_limit = miss_limit
        self._results: deque = deque(maxlen=window)
        self.disabled = False
        self.sunk_unknown = 0
        self._sunk: "OrderedDict[str, int]" = OrderedDict()
        self._lock = threading.Lock()

    def record(self, hit: bool, session: str = "", spent_tokens: Optional[int] = None) -> None:
        with self._lock:
            self._results.append(bool(hit))
            if isinstance(spent_tokens, int) and not isinstance(spent_tokens, bool):
                self._sunk[session] = self._sunk.get(session, 0) + max(0, spent_tokens)
                self._sunk.move_to_end(session)
                while len(self._sunk) > MAX_SESSIONS:
                    self._sunk.popitem(last=False)
            else:
                self.sunk_unknown += 1
            if len(self._results) == self.window and self.miss_rate_unlocked() > self.miss_limit:
                self.disabled = True

    def miss_rate_unlocked(self) -> float:
        n = len(self._results)
        return (n - sum(self._results)) / n if n else 0.0

    @property
    def n(self) -> int:
        return len(self._results)

    @property
    def miss_rate(self) -> Optional[float]:
        with self._lock:
            return self.miss_rate_unlocked() if self._results else None

    def sunk_tokens(self, session: str) -> int:
        with self._lock:
            return self._sunk.get(session, 0)

    def reset(self) -> None:
        with self._lock:
            self._results.clear()
            self._sunk.clear()
            self.sunk_unknown = 0
            self.disabled = False


@dataclass(frozen=True)
class PrefetchPlan:
    action: str                       # "noop" | "fire"
    reason: str
    predicted: Optional[str] = None
    confidence: Optional[float] = None
    support: Optional[int] = None
    tier: Optional[str] = None
    max_output_tokens: Optional[int] = None


def managed_key_present(env: Optional[Mapping[str, str]] = None) -> bool:
    env = os.environ if env is None else env
    return bool(str(env.get(MANAGED_KEY_ENV, "")).strip())


@dataclass
class PrefetchCtx:
    mode: str
    plan: PrefetchPlan
    session: str
    actual_class: str


class Prefetcher:
    def __init__(self, model: Optional[TransitionModel] = None,
                 tracker: Optional[PrefetchTracker] = None,
                 threshold: float = THRESHOLD, min_support: int = MIN_SUPPORT) -> None:
        self.model = model or TransitionModel()
        self.tracker = tracker or PrefetchTracker()
        self.threshold = threshold
        self.min_support = min_support
        self._pending: "OrderedDict[str, Prediction]" = OrderedDict()
        self._lock = threading.Lock()

    def _plan(self, mode: str, session: str, pred: Optional[Prediction],
              env: Optional[Mapping[str, str]]) -> PrefetchPlan:
        if pred is None:
            return PrefetchPlan("noop", "no_prediction")
        base = dict(predicted=pred.next_class, confidence=pred.confidence, support=pred.support)
        if pred.confidence < self.threshold:
            return PrefetchPlan("noop", "below_threshold", **base)
        if pred.next_class in tc.CRITICAL:
            return PrefetchPlan("noop", "critical_class", **base)
        if self.tracker.disabled:
            return PrefetchPlan("noop", "auto_disabled", **base)
        if self.tracker.sunk_tokens(session) >= SESSION_SUNK_CAP:
            return PrefetchPlan("noop", "session_budget", **base)
        if mode != "on":
            return PrefetchPlan("noop", "shadow", **base)
        if not managed_key_present(env):
            return PrefetchPlan("noop", "no_managed_key", **base)
        return PrefetchPlan("fire", "ok", tier=SPECULATIVE_TIER,
                            max_output_tokens=SPECULATIVE_MAX_OUTPUT, **base)

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None,
                    session: str = "", sink: Any = None,
                    env: Optional[Mapping[str, str]] = None) -> tuple[Any, Optional[PrefetchCtx]]:
        """Never changes the body. Returns (body, ctx); ctx is None when the layer is off."""
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off":
            return body, None
        with lk.timed() as t:
            try:
                if provider != "anthropic" or not lk.is_anthropic_messages(body) or not session:
                    plan, actual = PrefetchPlan("noop", "ineligible"), tc.DEFAULT
                else:
                    actual = tc.classify(body).name
                    if actual in tc.CLASSES:
                        with self._lock:
                            outstanding = self._pending.pop(session, None)
                        if outstanding is not None:
                            self.tracker.record(outstanding.next_class == actual, session)
                        self.model.observe(session, actual)
                        pred = self.model.predict(session, self.min_support)
                        if pred is not None and pred.confidence >= self.threshold:
                            with self._lock:
                                self._pending[session] = pred
                                self._pending.move_to_end(session)
                                while len(self._pending) > MAX_SESSIONS:
                                    self._pending.popitem(last=False)
                        plan = self._plan(mode, session, pred, env)
                    else:
                        plan = PrefetchPlan("noop", "class_default")
            except Exception as exc:         # a layer fault must never reach the request
                plan, actual = PrefetchPlan("noop", "error:" + type(exc).__name__), tc.DEFAULT
        lk.emit(sink, lk.LayerEvent(
            LAYER, mode, plan.action if plan.action == "fire" else "noop", False,
            session=session, reason=plan.reason, overhead_ms=t.ms,
            detail={"actual": actual, "predicted": plan.predicted,
                    "confidence": plan.confidence, "support": plan.support,
                    "tracker_n": self.tracker.n, "tracker_disabled": self.tracker.disabled}))
        return body, PrefetchCtx(mode, plan, session, actual)


_DEFAULT: Optional[Prefetcher] = None


def default() -> Prefetcher:
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Prefetcher()
    return _DEFAULT


def pre_forward(body: Any, **kw: Any) -> tuple[Any, Optional[PrefetchCtx]]:
    return default().pre_forward(body, **kw)
