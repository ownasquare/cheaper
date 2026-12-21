"""Layer: adaptive max_tokens, built as a SHADOW ESTIMATOR. It never writes `max_tokens`.

WHAT THE SPEC ASKED FOR (docs/infra-savings/2026-12-21-constprop-set-spec.md section 2)
    Keep a rolling percentile of completion lengths per task class and, for a known class,
    set `max_tokens` to the 90th percentile plus a small buffer.

WHY THE CAP IS NOT BUILT (the evidence is in docs/infra-savings/2026-12-21-constprop-set-max-tokens-adapt.md)
    * A finished turn already stops by itself and is billed for the tokens it generated, not
      for the cap. A cap therefore saves exactly the tail it cuts off, token for token, and a
      cut-off tail is a truncated answer. By construction a p90 cap truncates about one turn in
      ten. The saving and the harm are the same tokens.
    * The provider says so (platform.claude.com, "Set budgets and output caps", re-read
      2026-12-21): `max_tokens` "caps a single response, invisibly to the model, so lowering it
      does not make the model economize. The turns that needed the room are discarded and still
      billed." Its own table: at a 16,384 cap one model lost 85 % of its attempts and solved
      20.3 % of tasks against 77.4 % at 64,000.
    * `output_budget.py` (shipped `budget`) reached the same result and sends a length HINT
      instead. A request is also fixed once it is sent, so nothing can be adjusted mid-flight.
    * `max_tokens` includes thinking, so a request with `thinking` is never judged here.
    * The ledger cannot price an avoided OUTPUT token today: `Metrics.record_layer_event` values
      any `token_class` other than `cache_read` at the INPUT rate, so this layer writes no
      `layer_events` row at all.

WHAT IS BUILT
    1. `Estimator`: a pure rolling-percentile estimator per task class. p90 of the last WINDOW
       completions, plus BUFFER, never below FLOOR (64). A class with fewer than MIN_SAMPLES
       observations, `default`, or a name that is not a task class returns None (keep the
       client's own value).
    2. A shadow tally of the HARM RATE: for every judged turn, would the estimator's cap have
       bound? How many turns, how many output tokens did they spend (all of it discarded if the
       turn is redone), and how many tokens a cap could have cut (the saving ceiling, which is
       the truncated content). Counters only; no text is kept; nothing is written to disk.
    3. Nothing else. `pre_forward` returns the caller's own body object in every mode. `on`
       means `shadow`. `would_set` shows the number a cap would carry and never raises a
       client's own lower value.

THE ESTIMATOR IS VALID ONLY WHILE NOTHING IS CAPPED. A cap makes later observations
right-censored at the cap, so a layer that learns from its own capped output ratchets
(p90 of censored data sits at the cap, the buffer lifts it, the next round cuts again). Any
future write would need a permanent uncapped control group, as `budget` keeps with `shadow`.

SWITCHES (spec section 8: a kill switch, per request or per session)
    CHEAPER_LAYER_MAX_TOKENS_ADAPT   off | shadow | on   default off; `on` behaves as `shadow`
    CHEAPER_LAYERS_DISABLE           1                   forces every layer off
    x-cheaper-layers-off             all | max_tokens_adapt[,<name>]   per request, wins over env
The name is not in `layer_kit.LAYERS` yet (that edit breaks three pinned tests and is the
wiring PR's tiny last commit, survey section 3), so `layer_mode` below reads the same three
switches itself and `test_max_tokens_adapt.py` pins it equal to `layer_kit.layer_mode`.
"""

from __future__ import annotations

import math
import threading
from collections import deque
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk
import layers
import task_class as tc

LAYER = "max_tokens_adapt"
ENV_NAME = lk.ENV_PREFIX + LAYER.upper()
PERCENTILE = 90
BUFFER_PCT = 20            # added to the percentile, in percent (integer math: no float drift)
FLOOR = 64                 # spec 2.3: never lower than this
WINDOW = 500               # most recent completions kept per class
MIN_SAMPLES = 30           # fewer than this and the class is "unknown"

# Counters of this module (not `more_layers.COUNTERS`, whose exact-count tests stay untouched).
COUNTERS = layers.Counters()


# --------------------------------------------------------------------------- the mode switch

def layer_mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """`off`, `shadow` or `on`. Same rules as `layer_kit.layer_mode`: fail-closed, the global
    kill switch and the per-request header win over the environment, a typo is `off`."""
    env = lk._default_env() if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in lk._TRUTHY:
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(ENV_NAME, "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


# ------------------------------------------------------------------------------- estimator

def _is_count(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 0


class Estimator:
    """Rolling per-class percentile of completion lengths. Thread-safe. In memory only."""

    def __init__(self, window: int = WINDOW, min_samples: int = MIN_SAMPLES,
                 percentile: int = PERCENTILE, buffer_pct: int = BUFFER_PCT,
                 floor: int = FLOOR) -> None:
        self.window, self.min_samples = int(window), int(min_samples)
        self.percentile, self.buffer_pct, self.floor = int(percentile), int(buffer_pct), int(floor)
        self._d: dict = {}
        self._lock = threading.Lock()

    def observe(self, cls: str, out_tokens: Any) -> bool:
        """Record one completion length. False (and nothing stored) for a name that is not a
        task class or a length that is not a non-negative int, so bad input cannot grow memory."""
        if cls not in tc.CLASSES or not _is_count(out_tokens):
            return False
        with self._lock:
            self._d.setdefault(cls, deque(maxlen=self.window)).append(int(out_tokens))
        return True

    def samples(self, cls: str) -> int:
        with self._lock:
            return len(self._d.get(cls, ()))

    def _p(self, cls: str) -> Optional[int]:
        with self._lock:
            vals = sorted(self._d.get(cls, ()))
        if len(vals) < self.min_samples:
            return None
        rank = max(1, -(-self.percentile * len(vals) // 100))      # nearest rank, ceil
        return vals[rank - 1]

    def percentile_value(self, cls: str) -> Optional[int]:
        """The raw percentile, before the buffer and the floor. None while the class is unknown."""
        return self._p(cls)

    def estimate(self, cls: str) -> Optional[int]:
        """The cap this class would get: percentile plus buffer, never below the floor. None for
        an unknown class (too few samples, `default`, or not a task class)."""
        p = self._p(cls)
        if p is None:
            return None
        return max(self.floor, -(-p * (100 + self.buffer_pct) // 100))


DEFAULT = Estimator()


def would_set(cap: Optional[int], client_max_tokens: Optional[int]) -> Optional[int]:
    """The `max_tokens` a cap would carry, or None when it would change nothing. A client's own
    lower (or equal) value is never raised. Never applied anywhere: shadow only."""
    if cap is None:
        return None
    if client_max_tokens is not None and client_max_tokens <= cap:
        return None
    return cap


# ------------------------------------------------------------------------------------ plan

@dataclass(frozen=True)
class Plan:
    reason: str                       # "ok" or the skip reason
    task_class: str = tc.DEFAULT
    cap: Optional[int] = None         # the would-be cap that could bind; None when none could
    client_max_tokens: Optional[int] = None
    judge: bool = False               # a would-be cap exists and is below the client's own
    learn: bool = False               # this completion feeds the estimator
    class_confidence: float = 0.0


def _client_cap(body: dict) -> Optional[int]:
    v = body.get("max_tokens")
    return v if isinstance(v, int) and not isinstance(v, bool) else None


def plan(body: Any, *, provider: str = "anthropic",
         estimator: Optional[Estimator] = None) -> Plan:
    est = estimator or DEFAULT
    if provider != "anthropic":
        return Plan("provider")
    if not lk.is_anthropic_messages(body):
        return Plan("shape")
    if lk.has_tools(body):
        return Plan("has_tools")                  # every agent call: a step in a loop
    if lk.has_thinking(body):
        return Plan("has_thinking")               # max_tokens includes thinking
    if lk.last_user_has_tool_result(body):
        return Plan("tool_result_turn")
    if lk.last_user_index(body) is None:
        return Plan("no_user_turn")
    cls = tc.classify(body)
    cmt = _client_cap(body)
    if cls.name in tc.CRITICAL:
        return Plan("critical_class", cls.name, None, cmt, class_confidence=cls.confidence)
    if cls.name not in tc.CLASSES:
        return Plan("class_default", cls.name, None, cmt, class_confidence=cls.confidence)
    cap = est.estimate(cls.name)
    if cap is None:
        return Plan("warmup", cls.name, None, cmt, learn=True, class_confidence=cls.confidence)
    if would_set(cap, cmt) is None:
        return Plan("client_cap_lower", cls.name, cap, cmt, learn=True,
                    class_confidence=cls.confidence)
    return Plan("ok", cls.name, cap, cmt, judge=True, learn=True,
                class_confidence=cls.confidence)


@dataclass
class Ctx:
    mode: str
    plan: Plan
    session: str
    estimator: Estimator


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None,
                session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                estimator: Optional[Estimator] = None) -> tuple:
    """Returns `(body, ctx)`. `body` is ALWAYS the caller's own object: this layer reads, it
    never writes. ctx is None when the layer is off (one env read, nothing else)."""
    mode = layer_mode(headers, env)
    if mode == "off":
        return body, None
    est = estimator or DEFAULT
    with lk.timed() as t:
        try:
            p = plan(body, provider=provider, estimator=est)
        except Exception as exc:                  # a layer fault must never reach the request
            p = Plan("error:" + type(exc).__name__)
            COUNTERS.bump("error")
    COUNTERS.bump("plan." + p.reason)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, "shadow" if p.judge else "skip:" + p.reason, False, session=session,
        reason=p.reason, overhead_ms=t.ms,
        detail={"task_class": p.task_class, "cap": p.cap, "client_max_tokens": p.client_max_tokens,
                "class_confidence": p.class_confidence, "on_is_shadow": mode == "on"}))
    return body, Ctx(mode, p, session, est)


def post_usage(ctx: Optional[Ctx], usage: Optional[Mapping[str, Any]], *,
               stop_reason: Optional[str] = None, sink: Any = None) -> None:
    """Judge one finished call against the cap it WOULD have had, then learn from it. A call is
    judged against an estimate that has not seen it. Counters only; no ledger row (see the
    module docstring)."""
    if ctx is None or not (ctx.plan.judge or ctx.plan.learn):
        return
    out = usage.get("output_tokens") if isinstance(usage, Mapping) else None
    if not _is_count(out):
        COUNTERS.bump("usage_unreported")
        return
    p, cls = ctx.plan, ctx.plan.task_class
    COUNTERS.bump("stop_reason." + (str(stop_reason)[:40] if stop_reason else "unknown"))
    censored = p.client_max_tokens is not None and out >= p.client_max_tokens
    if censored:
        COUNTERS.bump("client_cap_reached." + cls)     # the client's OWN cap already bit
    capped = False
    if p.judge and p.cap is not None:
        capped = out > p.cap
        COUNTERS.bump("judged." + cls)
        COUNTERS.bump("out_sum." + cls, out)
        if capped:
            COUNTERS.bump("would_cap." + cls)
            COUNTERS.bump("capped_out_sum." + cls, out)     # tokens the harmed turns spent
            COUNTERS.bump("cut_sum." + cls, out - p.cap)    # the saving ceiling = the cut tail
            COUNTERS.bump("cap_sum." + cls, p.cap)          # what a redo would have wasted
    if p.learn and censored:
        COUNTERS.bump("censored_not_learned." + cls)   # a length cut by the client's cap is a lower bound
    elif p.learn and ctx.estimator.observe(cls, out):
        COUNTERS.bump("learned." + cls)
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", False, session=ctx.session, reason="usage",
        observed={"output_tokens": out, "stop_reason": stop_reason},
        detail={"task_class": cls, "cap": p.cap, "would_cap": capped}))


# ---------------------------------------------------------------------------------- report

def _ratio(n: int, d: int) -> Optional[float]:
    return None if not d else round(n / d, 4)


def report(snapshot: Optional[Mapping[str, int]] = None) -> dict:
    """The harm beside the saving, per class, from the counters. Tokens and rates only.

    saving_ceiling_tokens   every token a cap could have avoided: the truncated tails
    harm_turns / harm_rate  turns the cap would have cut, and their share of judged turns
    net_if_redone_tokens    what the same turns net if each cut turn is run again uncapped:
                            minus the sum of their caps, always negative
    A saving is claimed NOWHERE: nothing is changed, so nothing is avoided."""
    snap = dict(COUNTERS.snapshot() if snapshot is None else snapshot)

    def g(k: str, c: str) -> int:
        return int(snap.get(f"{k}.{c}", 0))

    classes = sorted({k.split(".", 1)[1] for k in snap if k.startswith("judged.")})
    per = {}
    for c in classes:
        j, w, o = g("judged", c), g("would_cap", c), g("out_sum", c)
        per[c] = {
            "judged": j, "harm_turns": w, "harm_rate": _ratio(w, j),
            "output_tokens_judged": o,
            "tokens_spent_on_harmed_turns": g("capped_out_sum", c),
            "saving_ceiling_tokens": g("cut_sum", c),
            "saving_ceiling_share_of_output": _ratio(g("cut_sum", c), o),
            "net_if_redone_tokens": -g("cap_sum", c),
        }
    plans = {k[5:]: v for k, v in snap.items() if k.startswith("plan.")}
    total = sum(plans.values())
    return {
        "per_class": per,
        "reach": {"plans": plans, "total": total,
                  "judged_share": _ratio(sum(v["judged"] for v in per.values()), total),
                  "default_class_share": _ratio(plans.get("class_default", 0), total),
                  "has_tools_share": _ratio(plans.get("has_tools", 0), total)},
        "client_cap_reached": {k.split(".", 1)[1]: v for k, v in snap.items()
                               if k.startswith("client_cap_reached.")},
        "stop_reason": {k.split(".", 1)[1]: v for k, v in snap.items()
                        if k.startswith("stop_reason.")},
        "usage_unreported": int(snap.get("usage_unreported", 0)),
    }
