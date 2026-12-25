"""Per-layer overhead, measured, and a latency budget that is enforced (readiness gaps G15 and G22).

Before this module nothing in the gateway timed a layer. `layer_kit.timed()` and `LayerEvent.overhead_ms`
existed and `apply_more` never used them, so the question "what does turning this layer on cost every
request" had no answer, and a layer that took a second was only ever noticed by a user. Two things here:

  * MEASUREMENT  every catalog layer call (`layer_catalog.call_layer`) and the whole `apply_more` stage are
    timed with `time.perf_counter` and kept per name: how many calls, the mean, the p95 of the last 256,
    the max, and how many went over the budget. `GET /api/v1/layers/timing` reads it. In-process only: it
    resets on restart, like the counters beside it, and the response says so.

  * A BUDGET     a layer call that takes longer than the budget (200 ms, the figure `layer_kit` already
    names as `LATENCY_BUDGET_MS`, overridable with CHEAPER_LAYER_BUDGET_MS) is a strike. Three strikes
    within a minute switch THAT layer off for five minutes: `call_layer` hands the request on untouched,
    the same outcome as the layer being off. It cannot interrupt a layer that is already running (the
    layers are plain synchronous functions and Python cannot stop one), so the damage of a layer that is
    slow is bounded to three slow requests, not removed; running layers off the event loop would, and is
    a patch for the owner of the request handler (docs/reliability, G22).

Fail-open on every path: a fault in this module is swallowed by its callers, never raised into a request.
CHEAPER_LAYER_BREAKER=off measures and never trips.

Imports nothing from the gateway on purpose (`conversation_plan` is only looked up, once something else has it): `layer_catalog` imports it, and `layer_kit` imports
`layer_catalog`, so reaching back for `layer_kit.LATENCY_BUDGET_MS` would be a cycle. The default below is
pinned equal to it by tests/test_layer_timing.py.
"""

from __future__ import annotations

import functools
import os
import sys
import threading
import time
from collections import deque
from typing import Any, Callable, Deque, Dict, Optional

DEFAULT_BUDGET_MS = 200.0
RING = 256                 # samples kept per layer for the p95
STRIKES = 3                # over-budget calls within STRIKE_WINDOW_S that trip a layer
STRIKE_WINDOW_S = 60.0
TRIP_S = 300.0             # how long a tripped layer stays off
TOTAL_NAME = "(apply_more)"
_OFF = ("0", "false", "off", "no", "disable", "disabled")


def budget_ms(env: Optional[Dict[str, str]] = None) -> float:
    raw = (env if env is not None else os.environ).get("CHEAPER_LAYER_BUDGET_MS", "")
    try:
        v = float(raw)
        return v if v > 0 else DEFAULT_BUDGET_MS
    except (TypeError, ValueError):
        return DEFAULT_BUDGET_MS


def breaker_enabled(env: Optional[Dict[str, str]] = None) -> bool:
    raw = (env if env is not None else os.environ).get("CHEAPER_LAYER_BREAKER", "")
    return str(raw).strip().lower() not in _OFF


def _p95(values) -> Optional[float]:
    vals = sorted(float(v) for v in values)
    if not vals:
        return None
    return vals[min(len(vals) - 1, int(round(0.95 * (len(vals) - 1))))]


class _Stat:
    __slots__ = ("n", "total", "max", "over", "trips", "ring", "strikes", "tripped_until")

    def __init__(self) -> None:
        self.n = 0
        self.total = 0.0
        self.max = 0.0
        self.over = 0
        self.trips = 0
        self.ring: Deque[float] = deque(maxlen=RING)
        self.strikes: Deque[float] = deque()
        self.tripped_until = 0.0


def _pinned(feature: str) -> bool:
    """`conversation_plan.pinned`, never imported from here (see `layer_kit._for_conversation`)."""
    pinned = getattr(sys.modules.get("conversation_plan"), "pinned", None)
    try:
        return bool(pinned and pinned(feature))
    except Exception:
        return False


class LayerTiming:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._s: Dict[str, _Stat] = {}

    def allow(self, name: str, feature: Optional[str] = None) -> bool:
        """False while `name` is switched off for having broken the budget, unless the running conversation has the
        feature (`feature`, or `name`) in its plan: stopping it would change earlier text."""
        return self._in_time(name) or _pinned(feature or name)

    def _in_time(self, name: str) -> bool:
        with self._lock:
            st = self._s.get(name)
            if st is None or st.tripped_until <= 0.0:
                return True
            if self._clock() >= st.tripped_until:
                st.tripped_until = 0.0
                st.strikes.clear()
                return True
            return False

    def record(self, name: str, ms: float, env: Optional[Dict[str, str]] = None) -> None:
        budget = budget_ms(env)
        now = self._clock()
        with self._lock:
            st = self._s.get(name)
            if st is None:
                st = self._s[name] = _Stat()
            st.n += 1
            st.total += ms
            if ms > st.max:
                st.max = ms
            st.ring.append(ms)
            if ms <= budget:
                return
            st.over += 1
            if name == TOTAL_NAME or not breaker_enabled(env):
                return                                    # the whole stage is measured, never switched off
            st.strikes.append(now)
            while st.strikes and now - st.strikes[0] > STRIKE_WINDOW_S:
                st.strikes.popleft()
            if len(st.strikes) >= STRIKES:
                st.tripped_until = now + TRIP_S
                st.trips += 1
                st.strikes.clear()

    def snapshot(self, env: Optional[Dict[str, str]] = None) -> dict:
        now = self._clock()
        with self._lock:
            layers = {}
            for name in sorted(self._s):
                st = self._s[name]
                p = _p95(st.ring)
                layers[name] = {
                    "calls": st.n,
                    "mean_ms": round(st.total / st.n, 3) if st.n else None,
                    "p95_ms": round(p, 3) if p is not None else None,
                    "max_ms": round(st.max, 3),
                    "over_budget": st.over,
                    "trips": st.trips,
                    "switched_off_for_s": round(max(st.tripped_until - now, 0.0), 1) if st.tripped_until > 0 else 0.0,
                }
        return {
            "budget_ms": budget_ms(env),
            "breaker": breaker_enabled(env),
            "scope": "this process since start",
            "layers": layers,
        }

    def reset(self) -> None:
        with self._lock:
            self._s.clear()


TIMING = LayerTiming()


def total(name: str = TOTAL_NAME) -> Callable:
    """Decorator: time every call of `fn` under `name`. Looks `TIMING` up at call time, never raises."""
    def deco(fn: Callable) -> Callable:
        @functools.wraps(fn)
        def wrapper(*a: Any, **kw: Any):
            t0 = time.perf_counter()
            try:
                return fn(*a, **kw)
            finally:
                try:
                    TIMING.record(name, (time.perf_counter() - t0) * 1000.0)
                except Exception:
                    pass
        return wrapper
    return deco
