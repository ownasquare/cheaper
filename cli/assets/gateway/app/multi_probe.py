"""Layer: multi-provider parallel probe with first-success cancel (spec section 3), as a cost
model and a refusing planner. Phase two: a pure library, wired to nothing.

WHAT THE SPEC ASKED FOR
-----------------------
For probe-eligible task classes, send the same request to two or three of the cheapest configured
providers at once, return the first answer that passes a lightweight quality check, cancel the rest,
and disable the feature if total probe cost exceeds the single-provider baseline by more than 15 %.

WHY THE NUMBERS DECIDE IT (docs/infra-savings/2026-12-21-multi-probe-feasibility.md)
------------------------------------------------------------------------------------
Every leg bills its whole input, and every leg has its own cache, so a probe starts above the
single-provider baseline by the input of each extra leg, plus whatever the losers had generated when
they were cancelled. With equal prices and k legs the overhead is (k-1) * (s + g * (1 - s)), where s is
the input share of the baseline cost and g the fraction of the output a loser had generated. On the
measured harness shape s is above 0.99, so no setting of g gets under 15 %. A probe can therefore never
AVOID a token: this module records `tokens_avoided=0` and puts the extra billed tokens in
`tokens_spent`. With unequal prices a probe can cost less than leg 0 when another leg is cheaper for
this request's shape, but never less than that leg called alone: that is choosing a provider, not probing.
It exists to prove that, to refuse the cases that cannot pay, and to hold the one piece
the spec asks for that is reusable: the rolling cost window with a latched auto-disable.

WHAT IT NEVER DOES
------------------
It imports no HTTP client, no router, no `fingerprints_*`, no store and no `app`: candidates, health
and `usable` are injected, as `fingerprints_meta.select_provider` does, so the module is testable without
a network and cannot reach a credential. It sends nothing and cancels nothing. It never raises into a
caller: a fault returns a refusing plan. It stores no prompt text; an event holds counts and sizes.

UNKNOWN IS WORST CASE, NEVER ZERO
---------------------------------
The gateway cannot see what a cancelled leg generated (`_SseUsageSniffer` reads usage from the last
`message_delta`, which an aborted stream never sends). An unobserved loser output is therefore counted
as `UNKNOWN_LOSER_FRACTION` (the full winner output), so the 15 % guard can trip. A leg with no output
price cannot be priced at all and is excluded from selection rather than guessed at.
"""

from __future__ import annotations

import re
import threading
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Optional, Sequence

import layer_kit as lk
import task_class as tc

LAYER = "multi_probe"
OPT_IN_HEADER = "x-cheaper-probe"            # the same prompt goes to k providers: explicit opt-in only
ELIGIBLE_CLASSES = (tc.EXPLAIN, tc.SUMMARIZE, tc.REVIEW)   # same set as cascade.ELIGIBLE_CLASSES
MIN_CLASS_CONFIDENCE = 0.9                   # one class matched; several matched is 0.6
OVERHEAD_CAP = 0.15                          # spec: auto-disable above 15 % over the single-provider baseline
WINDOW = 20                                  # probes per class before the window can trip
MIN_LEGS, MAX_LEGS = 2, 3
UNKNOWN_LOSER_FRACTION = 1.0                 # a loser nobody observed generated as much as the winner
DEFAULT_EXPECTED_OUTPUT = 1024               # planning figure only, never recorded as a measurement
BASIS = "modelled_probe_overhead"            # <= 40 chars: layer_events.basis
CANCEL_BILLING = ("generated", "full")       # provider bills what a cancelled leg produced, or all of it
_PER = 1_000_000.0


class Counters:
    """Counts of faults and refusals (counts only, never text), so a fault is visible, not just survived."""

    def __init__(self) -> None:
        self._c: dict = {}
        self._lock = threading.Lock()

    def bump(self, name: str, n: int = 1) -> None:
        with self._lock:
            self._c[name] = self._c.get(name, 0) + n

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self._c)

    def reset(self) -> None:
        with self._lock:
            self._c.clear()


COUNTERS = Counters()


@dataclass(frozen=True)
class Leg:
    """One provider's price for the model being probed, USD per 1M tokens. `out_price=None` means the
    quote has no output side: such a leg cannot be ranked or costed and is never selected."""
    provider: str
    in_price: float
    out_price: Optional[float] = None
    cache_read_price: Optional[float] = None


@dataclass(frozen=True)
class Usage:
    """What one call consumed. `cache_read` is input a warm cache served at the cache rate."""
    input_tokens: int = 0
    cache_read: int = 0
    output_tokens: int = 0

    @property
    def total_input(self) -> int:
        return max(0, int(self.input_tokens)) + max(0, int(self.cache_read))


def legs_from_quotes(quotes: Iterable[Any]) -> list:
    """Legs from objects shaped like `fingerprints_meta.ProviderQuote` (provider, input_price,
    output_price, cache_read_price). Duck-typed so this module never imports that file."""
    out = []
    for q in quotes or ():
        try:
            out.append(Leg(str(q.provider), float(q.input_price),
                           None if getattr(q, "output_price", None) is None else float(q.output_price),
                           None if getattr(q, "cache_read_price", None) is None
                           else float(q.cache_read_price)))
        except (AttributeError, TypeError, ValueError):
            COUNTERS.bump("legs.malformed_quote")
            continue
    return out


# ------------------------------------------------------------------------------ cost model


def leg_cost(leg: Leg, usage: Usage, *, out_tokens: Optional[float] = None,
             warm: bool = True) -> Optional[float]:
    """USD for one leg, or None when it has no output price. A WARM leg bills cached input at its cache
    rate when it quotes one; a cold leg bills every input token at the plain input rate (a cache-write
    premium is ignored, which UNDERSTATES what a probe's extra legs really cost)."""
    if leg.out_price is None:
        return None
    out = usage.output_tokens if out_tokens is None else out_tokens
    cached = leg.cache_read_price if (warm and leg.cache_read_price is not None) else leg.in_price
    return (usage.input_tokens * leg.in_price + usage.cache_read * cached
            + out * leg.out_price) / _PER


def _fraction(loser_fraction: Optional[float], cancel_billing: str) -> float:
    if cancel_billing not in CANCEL_BILLING or cancel_billing == "full":
        return 1.0                      # a provider that bills a cancelled call in full, or an unknown mode
    if loser_fraction is None:
        return UNKNOWN_LOSER_FRACTION   # unobserved is worst case, never zero
    return min(1.0, max(0.0, float(loser_fraction)))


@dataclass(frozen=True)
class ProbeCost:
    probe: float            # USD across every leg
    baseline: float         # USD of the single-provider call: leg `baseline`, warm, on the winner's usage
    overhead: float         # probe / baseline - 1
    extra_tokens: int       # tokens billed beyond the single call: (k-1) * (input + g * output)
    winner: int
    loser_fraction: float
    basis: str = BASIS


def probe_cost(legs: Sequence[Leg], usage: Usage, *, winner: int = 0, baseline: int = 0,
               loser_fraction: Optional[float] = None,
               cancel_billing: str = "generated") -> Optional[ProbeCost]:
    """Cost of one probe against the single-provider baseline. The baseline leg is warm (it is the
    provider a plain call would have used); every other leg is cold. The winner bills its whole output,
    each loser `g` of it. None when any leg is unpriced or the inputs are malformed."""
    try:
        k = len(legs)
        if k < 1 or not (0 <= winner < k) or not (0 <= baseline < k):
            return None
        g = _fraction(loser_fraction, cancel_billing)
        base = leg_cost(legs[baseline], usage, warm=True)
        if base is None or base <= 0:
            return None
        total = 0.0
        for i, leg in enumerate(legs):
            out = None if i == winner else usage.output_tokens * g
            c = leg_cost(leg, usage, out_tokens=out, warm=(i == baseline))
            if c is None:
                return None
            total += c
        extra = int(round((k - 1) * (usage.total_input + g * usage.output_tokens)))
        return ProbeCost(total, base, total / base - 1.0, extra, winner, g)
    except Exception:
        COUNTERS.bump("fault.probe_cost")
        return None


def predicted_overhead(legs: Sequence[Leg], usage: Usage, *, loser_fraction: Optional[float] = None,
                       cancel_billing: str = "generated", baseline: int = 0) -> Optional[float]:
    """Worst overhead over every possible winner, so a refusal never depends on which leg is fast."""
    r = overhead_range(legs, usage, loser_fraction=loser_fraction, cancel_billing=cancel_billing,
                       baseline=baseline)
    return None if r is None else r[1]


def overhead_range(legs: Sequence[Leg], usage: Usage, *, loser_fraction: Optional[float] = None,
                   cancel_billing: str = "generated", baseline: int = 0) -> Optional[tuple]:
    """(lowest, highest) overhead over every possible winner at the SAME loser fraction, or None when any
    leg is unpriced. The lowest can be negative: with unequal prices the winner may be cheaper than leg 0
    for this request's shape (a choice of provider, not a saving the probe made)."""
    vals = []
    for w in range(len(legs)):
        pc = probe_cost(legs, usage, winner=w, baseline=baseline, loser_fraction=loser_fraction,
                        cancel_billing=cancel_billing)
        if pc is None:
            return None
        vals.append(pc.overhead)
    return (min(vals), max(vals)) if vals else None


def equal_price_overhead(k: int, input_share: float, loser_fraction: float) -> float:
    """Closed form for k legs at the same price: (k-1) * (s + g * (1 - s)). The lower bound for any
    set of legs where no leg is cheaper than the baseline."""
    s = min(1.0, max(0.0, input_share))
    g = min(1.0, max(0.0, loser_fraction))
    return max(0, int(k) - 1) * (s + g * (1.0 - s))


def hedged_overhead(p_hedge: float, input_share: float, loser_fraction: Optional[float] = None,
                    k: int = 2) -> float:
    """Sequential hedge: later legs go out only when the first has produced nothing by a delay, and
    `p_hedge` is the share of requests that cross it. The one variant that can sit under the cap."""
    g = UNKNOWN_LOSER_FRACTION if loser_fraction is None else loser_fraction
    return min(1.0, max(0.0, p_hedge)) * equal_price_overhead(k, input_share, g)


def break_even_failure_rate(overhead: float, billed_fraction: float) -> Optional[float]:
    """The baseline's failure rate above which a probe's extra cost is repaid. A failed attempt bills
    `billed_fraction` (phi) of a call and is retried, so the single-provider call costs
    c * (1 + phi * f / (1 - f)); a probe at +overhead repays when phi * f / (1 - f) > overhead, i.e.
    f* = x / (1 + x) with x = overhead / phi. None when a failure bills nothing (a 5xx or 429 before any
    output): then no failure rate repays a probe in tokens, only in latency."""
    if overhead <= 0:
        return 0.0
    if billed_fraction <= 0:
        return None
    x = overhead / min(1.0, billed_fraction)
    return x / (1.0 + x)


# ------------------------------------------------------------------------------ quality check

_OK_STOPS = ("end_turn", "stop", "stop_sequence")
_TRUNCATED = ("max_tokens", "length")
_WORD = re.compile(r"\S+")
_REPEAT_SCAN_CHARS = 20000


@dataclass(frozen=True)
class Verdict:
    ok: bool
    reason: str


def _answer(resp: Mapping) -> tuple:
    """(text, stop_reason, has_tool_call) of an Anthropic message or an OpenAI chat completion."""
    content = resp.get("content")
    if isinstance(content, list):
        has_tool = any(isinstance(b, dict) and b.get("type") == "tool_use" for b in content)
        return lk.content_text(content), resp.get("stop_reason"), has_tool
    choices = resp.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], Mapping):
        ch = choices[0]
        msg = ch.get("message")
        msg = msg if isinstance(msg, Mapping) else {}
        text = msg.get("content")
        has_tool = bool(msg.get("tool_calls") or msg.get("function_call"))
        return (text if isinstance(text, str) else ""), ch.get("finish_reason"), has_tool
    return "", None, False


def _repetition(text: str) -> float:
    """1 - distinct/total word trigrams: near 0 for prose, near 1 for a degenerate loop."""
    words = _WORD.findall(text[:_REPEAT_SCAN_CHARS])
    if len(words) < 40:
        return 0.0
    grams = list(zip(words, words[1:], words[2:]))
    return 1.0 - len(set(grams)) / len(grams)


def quality_check(resp: Any, *, min_chars: int = 8, max_repeat: float = 0.65) -> Verdict:
    """The lightweight, model-free check on a COMPLETE answer. It judges that the answer FINISHED (a
    natural stop, not truncated, not an error, not empty, not a repetition loop), never that it is
    correct: nothing here can see correctness. Unknown shapes and faults fail."""
    try:
        if not isinstance(resp, Mapping):
            return Verdict(False, "not_object")
        if resp.get("error") or resp.get("type") == "error":
            return Verdict(False, "error_envelope")
        text, stop, tool = _answer(resp)
        if tool:
            return Verdict(False, "tool_call")
        if stop in _TRUNCATED:
            return Verdict(False, "truncated")
        if stop not in _OK_STOPS:
            return Verdict(False, "no_natural_stop")
        text = text.strip()
        if not text:
            return Verdict(False, "empty")
        if len(text) < min_chars:
            return Verdict(False, "too_short")
        if _repetition(text) > max_repeat:
            return Verdict(False, "repetition")
        return Verdict(True, "ok")
    except Exception:
        COUNTERS.bump("fault.quality_check")
        return Verdict(False, "fault")


def liveness_check(status: Any, first_event: Any) -> Verdict:
    """The only gate a STREAMED probe can apply before byte one is relayed: the leg answered 200 and its
    first event is not an error. It says nothing about the answer, so it makes a probe a latency hedge."""
    try:
        if status != 200:
            return Verdict(False, "status")
        s = first_event.decode("utf-8", "replace") if isinstance(first_event, (bytes, bytearray)) \
            else str(first_event or "")
        low = s.strip()[:200].lower().replace(" ", "")
        if not low:
            return Verdict(False, "empty_event")
        if low.startswith("event:error") or '"type":"error"' in low or low.startswith('{"error"'):
            return Verdict(False, "error_event")
        return Verdict(True, "ok")
    except Exception:
        COUNTERS.bump("fault.liveness_check")
        return Verdict(False, "fault")


# ------------------------------------------------------------------------- leg selection


@dataclass(frozen=True)
class LegSelection:
    legs: tuple
    reason: str                       # ok | too_few_legs | unpriced_legs | fault
    excluded_unpriced: int = 0
    excluded_unusable: int = 0


def select_legs(candidates: Iterable[Any], *, usable: Optional[Callable[[str], bool]] = None,
                healthy: Optional[Callable[[str], bool]] = None, k: int = MAX_LEGS) -> LegSelection:
    """The cheapest `k` (2 or 3) fully priced, usable, healthy legs, cheapest first, so leg 0 is the
    provider a plain call would have used. A leg with no output price is excluded, not guessed at
    (`fingerprints_meta.rank_providers` orders such a quote after every full one for the same reason).
    Fewer than two left means no probe: `unpriced_legs` when the unpriced ones would have made a pair."""
    try:
        items = list(candidates or ())
        legs = [c for c in items if isinstance(c, Leg)] or legs_from_quotes(items)
        keep, unpriced, unusable = [], 0, 0
        for leg in legs:
            if (usable is not None and not usable(leg.provider)) or \
                    (healthy is not None and not healthy(leg.provider)):
                unusable += 1
            elif leg.out_price is None:
                unpriced += 1
            else:
                keep.append(leg)
        keep.sort(key=lambda g: (g.in_price + g.out_price, g.provider))
        chosen = tuple(keep[:max(MIN_LEGS, min(MAX_LEGS, int(k)))])
        if len(chosen) >= MIN_LEGS:
            return LegSelection(chosen, "ok", unpriced, unusable)
        why = "unpriced_legs" if unpriced and len(keep) + unpriced >= MIN_LEGS else "too_few_legs"
        return LegSelection((), why, unpriced, unusable)
    except Exception:
        COUNTERS.bump("fault.select_legs")
        return LegSelection((), "fault")


# ------------------------------------------------------------------------ rolling window


class ProbeState:
    """Per-class cost windows and the latched auto-disable (spec: more than 15 % over the baseline).

    Each probe is recorded as (probe cost, baseline cost); `None` for either means it could not be
    priced. A full window trips when sum(probe) > (1 + cap) * sum(baseline), or when more than half
    of it could not be priced: a guard that cannot measure fails closed, otherwise an unpriceable
    probe would never be able to trip it. Latched until `reset`; nothing re-enables itself."""

    def __init__(self, window: int = WINDOW, cap: float = OVERHEAD_CAP) -> None:
        self.window, self.cap = int(window), float(cap)
        self._w: dict = {}
        self.disabled: dict = {}                  # class -> "overhead" | "blind"
        self._lock = threading.Lock()

    def record(self, cls: str, probe: Optional[float], baseline: Optional[float]) -> None:
        try:
            ok = probe is not None and baseline is not None and baseline > 0 and probe == probe
            entry = (float(probe), float(baseline)) if ok else None
        except Exception:
            COUNTERS.bump("fault.record")
            entry = None               # a cost that cannot be read is an unpriced probe, never a skipped one
        with self._lock:
            w = self._w.setdefault(cls, deque(maxlen=self.window))
            w.append(entry)
            if len(w) < self.window or cls in self.disabled:
                return
            priced = [x for x in w if x is not None]
            if len(priced) * 2 < len(w):
                self.disabled[cls] = "blind"
            elif sum(p for p, _ in priced) > (1.0 + self.cap) * sum(b for _, b in priced):
                self.disabled[cls] = "overhead"

    def is_disabled(self, cls: str) -> bool:
        with self._lock:
            return cls in self.disabled

    def ratio(self, cls: str) -> Optional[float]:
        """probe / baseline over the priced entries in the window, or None."""
        with self._lock:
            priced = [x for x in self._w.get(cls, ()) if x is not None]
            b = sum(y for _, y in priced)
            return sum(x for x, _ in priced) / b if b > 0 else None

    def snapshot(self) -> dict:
        with self._lock:
            return {"disabled": dict(self.disabled),
                    "n": {c: len(w) for c, w in self._w.items()},
                    "unpriced": {c: sum(1 for x in w if x is None) for c, w in self._w.items()}}

    def reset(self, cls: Optional[str] = None) -> None:
        with self._lock:
            if cls is None:
                self._w.clear()
                self.disabled.clear()
            else:
                self._w.pop(cls, None)
                self.disabled.pop(cls, None)


# ------------------------------------------------------------------------------- planner


@dataclass(frozen=True)
class ProbePlan:
    go: bool
    reason: str
    mode: str = "off"
    task_class: str = tc.DEFAULT
    legs: tuple = ()
    predicted_overhead: Optional[float] = None
    opted_in: bool = False

    @property
    def apply(self) -> bool:
        """A caller may fan a request out only when this is True. `shadow` never does."""
        return self.go and self.mode == "on"


def _request_chars(body: Mapping) -> int:
    n = 0
    system = body.get("system")
    n += len(system) if isinstance(system, str) else len(lk.content_text(system))
    for m in body.get("messages") or ():
        if isinstance(m, Mapping):
            n += len(lk.content_text(m.get("content")))
    return n


def expected_usage(body: Mapping, expected_output: Optional[int] = None) -> Usage:
    """A planning figure, never recorded as a measurement: input from the coarse, deliberately high
    `layer_kit.est_tokens`, all of it fresh (cached input would only RAISE a probe's overhead, since the
    extra legs are cold), output the caller's `max_tokens` capped at `DEFAULT_EXPECTED_OUTPUT`."""
    if expected_output is None:
        try:
            expected_output = min(int(body.get("max_tokens") or DEFAULT_EXPECTED_OUTPUT),
                                  DEFAULT_EXPECTED_OUTPUT)
        except (TypeError, ValueError):
            expected_output = DEFAULT_EXPECTED_OUTPUT
    return Usage(input_tokens=lk.est_tokens(_request_chars(body)), output_tokens=max(1, expected_output))


def plan_probe(body: Any, *, headers: Any, candidates: Iterable[Any], state: ProbeState,
               usable: Optional[Callable[[str], bool]] = None,
               healthy: Optional[Callable[[str], bool]] = None,
               env: Optional[Mapping[str, str]] = None, expected_output: Optional[int] = None,
               loser_fraction: Optional[float] = None,
               cancel_billing: str = "generated") -> ProbePlan:
    """Decide whether a request could be probed, and say why not. Every gate fails closed and the order
    is cheap first. `shadow` runs the same gates and reports `opted_in`, so the ceiling can be measured
    on traffic that did not send the opt-in header; only `on` requires it."""
    try:
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off":
            return ProbePlan(False, "off", mode)
        if not (isinstance(body, dict) and isinstance(body.get("messages"), list)):
            return ProbePlan(False, "shape", mode)
        opted = (lk.header(headers, OPT_IN_HEADER) or "").strip().lower() in ("1", "true", "yes")
        if mode == "on" and not opted:
            return ProbePlan(False, "no_opt_in", mode)
        for refuse, why in ((body.get("stream"), "stream"),
                            (lk.has_tools(body) or body.get("tool_choice"), "has_tools"),
                            (lk.has_thinking(body), "thinking"),
                            (lk.last_user_index(body) is None or lk.last_user_has_tool_result(body),
                             "no_plain_user_turn")):
            if refuse:
                return ProbePlan(False, why, mode, opted_in=opted)
        cls = tc.classify(body)
        if cls.name not in ELIGIBLE_CLASSES:
            return ProbePlan(False, "class", mode, cls.name, opted_in=opted)
        if cls.confidence < MIN_CLASS_CONFIDENCE:
            return ProbePlan(False, "class_confidence", mode, cls.name, opted_in=opted)
        if state.is_disabled(cls.name):
            return ProbePlan(False, "class_disabled", mode, cls.name, opted_in=opted)
        sel = select_legs(candidates, usable=usable, healthy=healthy)
        if not sel.legs:
            return ProbePlan(False, sel.reason, mode, cls.name, opted_in=opted)
        pred = predicted_overhead(sel.legs, expected_usage(body, expected_output),
                                  loser_fraction=loser_fraction, cancel_billing=cancel_billing)
        if pred is None:
            return ProbePlan(False, "unpriced", mode, cls.name, sel.legs, opted_in=opted)
        if pred > state.cap:
            return ProbePlan(False, "predicted_overhead", mode, cls.name, sel.legs, pred, opted)
        return ProbePlan(True, "ok", mode, cls.name, sel.legs, pred, opted)
    except Exception:
        COUNTERS.bump("fault.plan_probe")
        return ProbePlan(False, "fault")


# ---------------------------------------------------------------------- shadow and event


@dataclass(frozen=True)
class ShadowEstimate:
    k: int
    overhead_best: float        # the lowest over winners (negative when a cheaper leg wins)
    overhead_worst: float       # the highest over winners
    extra_tokens: int           # tokens billed beyond the single call that was actually made
    task_class: str


def shadow_estimate(plan: ProbePlan, usage: Usage, *, loser_fraction: Optional[float] = None,
                    cancel_billing: str = "generated") -> Optional[ShadowEstimate]:
    """What a probe WOULD have cost against the single call that was really made, given that call's
    provider-reported usage. Modelled, not observed: the gateway never made the extra calls. None when
    the plan has no priced legs. Never changes a request."""
    try:
        if len(plan.legs) < MIN_LEGS:
            return None
        costs = [probe_cost(plan.legs, usage, winner=w, loser_fraction=loser_fraction,
                            cancel_billing=cancel_billing) for w in range(len(plan.legs))]
        if any(c is None for c in costs):
            return None
        return ShadowEstimate(len(plan.legs), min(c.overhead for c in costs), max(c.overhead for c in costs),
                              costs[0].extra_tokens, plan.task_class)
    except Exception:
        COUNTERS.bump("fault.shadow_estimate")
        return None


def event_kwargs(est: ShadowEstimate, *, model: Optional[str], request_id: Optional[str] = None,
                 session: str = "") -> dict:
    """Keyword arguments for `record_event(LAYER, **kw)` (`Metrics.record_layer_event`). A probe never
    avoids a token, so `tokens_avoided` is 0 and the extra billed tokens go in `tokens_spent`; the ledger
    values dollars only for avoided tokens and only for catalogued models, so none is stored. Counts and
    percentages only: no prompt text."""
    return {"tokens_avoided": 0, "tokens_spent": max(0, int(est.extra_tokens)), "calls_avoided": 0,
            "model": model, "token_class": "in_tok", "request_id": request_id, "session": session,
            "basis": BASIS,
            "detail": {"mode": "shadow", "k": est.k, "class": est.task_class,
                       "overhead_best_pct": round(est.overhead_best * 100.0, 1),
                       "overhead_worst_pct": round(est.overhead_worst * 100.0, 1)}}
