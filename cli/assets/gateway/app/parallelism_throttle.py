"""Layer: adaptive parallelism throttling by remaining session budget (spec section 6), as ADVICE.

WHAT THE SPEC ASKED FOR
-----------------------
As the session's remaining token budget falls, lower the maximum number of concurrent model or
tool calls, never below one, advisory to the existing parallelism controls, overridable, every
change logged.

WHAT IS TRUE IN THIS REPO (observed 2026-12-21; docs/infra-savings/2026-12-21-parallelism-throttle.md)
  1. The only concurrency control in the gateway is `decompose.CONCURRENCY = 4` (an
     `asyncio.Semaphore` in `run_decomposition`), and `decompose` is not wired to any route.
  2. The harness's own parallel tool calls run in the HARNESS. The provider's docs leave how a
     batch of `tool_use` blocks is executed to the client, so a proxy cannot cap that width. The
     one request field that limits parallel calls (`tool_choice.disable_parallel_tool_use`) is
     binary, and the docs list changing it as a Messages-cache invalidation, so this layer never
     writes it.
  3. No per-session token budget source exists on `dev`. `quota` (rate-limit headroom) and
     `allocate` (session budget) are other threads' work and have landed nothing. So the budget
     is an ARGUMENT, with an optional user-set total or remaining from an env var or a header.
     This module keeps no token ledger (that would be a second budget tracker).

WHAT SHIPS
----------
  `throttle(remaining, total, base, floor=1, override=None)`  a pure function, always an int >= 1.
  `advise(...)`                    the same decision with its inputs resolved and named.
  `InFlight`                       an in-memory, bounded, per-session count of the gateway's own
                                   in-flight upstream calls: the one concurrency fact a proxy can see.
  `pre_forward` / `post_usage`     the observer pair, in the shape of `prefetch`: in `shadow` and
                                   `on` it records "this call arrived as call N of a session whose
                                   advised width was M" and NEVER delays, drops or edits anything.
  `advised_concurrency(base, ...)` for a controller (the `decompose` semaphore): the base in `off`
                                   and `shadow` (shadow records "would have throttled to N"), the
                                   advice in `on`.

ADVISORY MEANS ADVISORY
-----------------------
Nothing here sleeps, queues, rejects, rewrites a body or a header, or calls a provider; a test
pins that this file imports no HTTP client and no `time.sleep`. `on` differs from `shadow` in one
place only: `advised_concurrency` returns the advice instead of the base. An unknown budget never
throttles. A fault anywhere returns the base (or 1 when the base itself is unusable) and is counted.

KILL SWITCH: CHEAPER_LAYER_PARALLELISM_THROTTLE = off | shadow | on (default off),
CHEAPER_LAYERS_DISABLE=1, header x-cheaper-layers-off: parallelism_throttle|all.
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk

LAYER = "parallelism_throttle"

DEFAULT_BASE = 4                  # decompose.CONCURRENCY, the only controller; a test pins the equality
MIN_WIDTH = 1                     # the spec's floor: concurrency never drops below one
HIGH_WATER = 0.5                  # remaining fraction at or above which the base is left alone. A
                                  # JUDGMENT, not a measurement: nothing here says 0.5 is right.

BUDGET_HEADER = "x-cheaper-budget-tokens"          # the user's TOTAL token budget for the session
REMAINING_HEADER = "x-cheaper-budget-remaining"    # the user's REMAINING token budget
WIDTH_HEADER = "x-cheaper-parallelism"             # an explicit advised width: wins over any budget
BUDGET_ENV = "CHEAPER_SESSION_BUDGET_TOKENS"       # the same total, set once for the process
BASE_ENV = "CHEAPER_PARALLELISM_BASE"              # the base width the advice is a fraction of

STALE_S = 900.0                   # an in-flight entry older than this is a leak, not a call
MAX_SESSIONS = 512                # sessions tracked at once (oldest evicted)
MAX_PER_SESSION = 64              # in-flight entries kept per session (oldest dropped)


# ------------------------------------------------------------------------------------ inputs

def _as_int(v: Any) -> Optional[int]:
    """An int from an int, a finite float or a plain digit string; None for anything else.
    A bool is not a number here (True would read as 1)."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v
    if isinstance(v, float):
        return int(v) if math.isfinite(v) else None
    if isinstance(v, str):
        s = v.strip()
        if s.isascii() and s.isdigit():
            return int(s)
    return None


def _usable_base(base: Any) -> int:
    b = _as_int(base)
    return b if b is not None and b >= MIN_WIDTH else MIN_WIDTH


def base_width(base: Any = None, env: Optional[Mapping[str, str]] = None) -> int:
    """The base width: the argument, else CHEAPER_PARALLELISM_BASE, else DEFAULT_BASE. Never raises."""
    try:
        b = _as_int(base)
        if b is None or b < MIN_WIDTH:
            b = _as_int((os.environ if env is None else env).get(BASE_ENV))
        if b is not None and b >= MIN_WIDTH:
            return b
    except Exception:
        pass
    return DEFAULT_BASE


# ------------------------------------------------------------------------------ the function

def throttle(remaining: Any, total: Any, base: Any, floor: Any = MIN_WIDTH, override: Any = None,
             *, high: float = HIGH_WATER) -> int:
    """The advised maximum concurrency. Pure, deterministic, always an int >= 1.

    * `override` (an int >= 1) wins over everything and is returned as given.
    * An unknown or unusable budget (None, a bool, a string that is not digits, `total` <= 0)
      never throttles: it returns `base`. So does any internal fault.
    * With a usable budget, `frac = clamp(remaining / total, 0, 1)`. At or above `high` the
      answer is `base`; below it the width falls in proportion, `ceil(base * frac / high)`, and
      so is non-increasing as `frac` falls. It never exceeds `base` and never goes below
      `max(1, min(floor, base))`.
    * An unusable `base` has nothing to return, so the only promise left is the minimum, 1.
    """
    b = _usable_base(base)
    try:
        o = _as_int(override)
        if o is not None and o >= MIN_WIDTH:
            return o
        r, t = _as_int(remaining), _as_int(total)
        if r is None or t is None or t <= 0:
            return b
        h = high if isinstance(high, float) and 0.0 < high <= 1.0 else HIGH_WATER
        frac = min(1.0, max(0.0, r / t))
        if frac >= h:
            return b
        f = _as_int(floor)
        f = MIN_WIDTH if f is None or f < MIN_WIDTH else f
        # round() first: b * frac / h can land one ulp above an integer and ceil would then jump a step.
        return max(min(f, b), min(b, math.ceil(round(b * frac / h, 9))))
    except Exception:
        return b


@dataclass(frozen=True)
class Budget:
    remaining: int
    total: int
    remaining_from: str            # "arg" | "header" | "total_minus_spent"
    total_from: str                # "arg" | "header" | "env"


@dataclass(frozen=True)
class Advice:
    width: int
    base: int
    frac: Optional[float]          # None when the budget is unknown
    budget: Optional[Budget]
    overridden: bool

    @property
    def lowered(self) -> bool:
        return self.width < self.base


def user_total(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> tuple:
    """(total, source): the user's session budget from the header, else the env var; (None, None)
    when neither is a positive integer."""
    env = os.environ if env is None else env
    for src, raw in (("header", lk.header(headers, BUDGET_HEADER)), ("env", env.get(BUDGET_ENV))):
        n = _as_int(raw)
        if n is not None and n > 0:
            return n, src
    return None, None


def resolve_budget(*, remaining: Any = None, total: Any = None, spent: Any = None,
                   headers: Any = None, env: Optional[Mapping[str, str]] = None) -> Optional[Budget]:
    """Where the numbers came from, in this order: an argument (a real budget source such as the
    `quota` or `allocate` layers, once they land), then the user's header or env var, and for
    `remaining` last, `total - spent`. None when either number is unknown: unknown is not full."""
    t, t_src = _as_int(total), "arg"
    if t is None or t <= 0:
        t, t_src = user_total(headers, env)
    if t is None:
        return None
    r, r_src = _as_int(remaining), "arg"
    if r is None:
        r, r_src = _as_int(lk.header(headers, REMAINING_HEADER)), "header"
    if r is None:
        s = _as_int(spent)
        r, r_src = (t - s, "total_minus_spent") if s is not None and s >= 0 else (None, None)
    if r is None:
        return None
    return Budget(max(0, r), t, r_src, t_src)


def advise(*, base: Any = None, remaining: Any = None, total: Any = None, spent: Any = None,
           headers: Any = None, env: Optional[Mapping[str, str]] = None, floor: Any = MIN_WIDTH,
           override: Any = None, high: float = HIGH_WATER) -> Advice:
    """`throttle` with its inputs resolved: the header override, the user budget, the base."""
    b = base_width(base, env)
    ov = _as_int(override)
    if ov is None or ov < MIN_WIDTH:
        ov = _as_int(lk.header(headers, WIDTH_HEADER))
    bud = resolve_budget(remaining=remaining, total=total, spent=spent, headers=headers, env=env)
    if ov is not None and ov >= MIN_WIDTH:
        return Advice(ov, b, None if bud is None else bud.remaining / bud.total, bud, True)
    if bud is None:
        return Advice(b, b, None, None, False)
    w = throttle(bud.remaining, bud.total, b, floor, None, high=high)
    return Advice(w, b, min(1.0, bud.remaining / bud.total), bud, False)


# --------------------------------------------------------------------------- the observer

class InFlight:
    """The gateway's own in-flight upstream calls, per session. In memory, bounded, thread-safe.

    `enter` returns (count INCLUDING this call, token); `leave(token)` is idempotent. The
    gateway fires `on_complete` exactly once when `_forward` returns, but a call that raises
    before that (a connect error) or is answered by the Meta fallback never fires it, so an
    entry older than `stale_s` is dropped at the next `enter` instead of pinning the count up
    forever. A session with nothing in flight is deleted. Session "" is every client that does
    not send `x-session-id` (today, all of them), counted together as one anonymous bucket."""

    def __init__(self, *, stale_s: float = STALE_S, max_sessions: int = MAX_SESSIONS,
                 max_per_session: int = MAX_PER_SESSION,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.stale_s, self.max_sessions, self.max_per_session = stale_s, max_sessions, max_per_session
        self._clock = clock
        self._live: "OrderedDict[str, OrderedDict[int, float]]" = OrderedDict()
        self._peak: "OrderedDict[str, int]" = OrderedDict()
        self._seq = 0
        self._lock = threading.Lock()
        self.entered = 0
        self.stale_dropped = 0
        self.overflow_dropped = 0
        self.sessions_evicted = 0

    def enter(self, session: str) -> tuple:
        with self._lock:
            now = self._clock()
            calls = self._live.get(session)
            if calls is None:
                calls = self._live[session] = OrderedDict()
                while len(self._live) > self.max_sessions:
                    self._live.popitem(last=False)
                    self.sessions_evicted += 1
            else:
                self._live.move_to_end(session)
                for k in [k for k, t0 in calls.items() if now - t0 > self.stale_s]:
                    del calls[k]
                    self.stale_dropped += 1
            while len(calls) >= self.max_per_session:
                calls.popitem(last=False)
                self.overflow_dropped += 1
            self._seq += 1
            calls[self._seq] = now
            self.entered += 1
            n = len(calls)
            if n > self._peak.get(session, 0):
                self._peak[session] = n
            if session in self._peak:
                self._peak.move_to_end(session)
            while len(self._peak) > self.max_sessions:
                self._peak.popitem(last=False)
            return n, (session, self._seq)

    def leave(self, token: Any) -> None:
        try:
            session, seq = token
        except Exception:
            return
        with self._lock:
            calls = self._live.get(session)
            if calls is None:
                return
            calls.pop(seq, None)
            if not calls:
                del self._live[session]

    def count(self, session: str) -> int:
        with self._lock:
            return len(self._live.get(session, ()))

    def peak(self, session: str) -> int:
        with self._lock:
            return self._peak.get(session, 0)

    def sessions(self) -> int:
        with self._lock:
            return len(self._live)

    def reset(self) -> None:
        with self._lock:
            self._live.clear()
            self._peak.clear()
            self.entered = self.stale_dropped = self.overflow_dropped = self.sessions_evicted = 0


_TRACKER = InFlight()


def tracker() -> InFlight:
    return _TRACKER


@dataclass
class ThrottleCtx:
    mode: str
    session: str
    token: Any
    in_flight: InFlight


def _detail(adv: Advice, n: Optional[int], session: str) -> dict:
    d = {"advised": adv.width, "base": adv.base, "overridden": adv.overridden,
         "session_known": bool(session),
         "remaining_frac": None if adv.frac is None else round(adv.frac, 4),
         "budget_from": None if adv.budget is None else adv.budget.remaining_from}
    if n is not None:
        d["in_flight"] = n
    return d


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                remaining: Any = None, total: Any = None, spent: Any = None, base: Any = None,
                in_flight: Optional[InFlight] = None) -> tuple:
    """Never changes the body. Returns (body, ctx); ctx is None when the layer is off or the
    provider is not Anthropic. Records one event: `observe` (this is the only call in flight),
    `parallel` (more than one, within the advised width) or `would_throttle` (more than the
    advised width: the call a controller would have held back). Nothing is ever held back."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off" or provider != "anthropic":
        return body, None
    tr = in_flight or _TRACKER
    token = None
    with lk.timed() as t:
        try:
            adv = advise(base=base, remaining=remaining, total=total, spent=spent,
                         headers=headers, env=env)
            n, token = tr.enter(session)
            action = "observe" if n <= 1 else ("would_throttle" if n > adv.width else "parallel")
            reason = ("override" if adv.overridden else "budget_unknown" if adv.budget is None
                      else "lowered" if adv.lowered else "held")
            detail = _detail(adv, n, session)
        except Exception as exc:                 # a layer fault must never reach the request
            action, reason, detail = "skip:error", type(exc).__name__, {}
    lk.emit(sink, lk.LayerEvent(LAYER, mode, action, False, session=session, reason=reason,
                                overhead_ms=t.ms, detail=detail))
    return body, (ThrottleCtx(mode, session, token, tr) if token is not None else None)


def post_usage(ctx: Optional[ThrottleCtx], usage: Any = None) -> None:
    """The call is done (`on_complete`): take it out of the in-flight count. Never raises."""
    try:
        if ctx is not None:
            ctx.in_flight.leave(ctx.token)
    except Exception:
        pass


def advised_concurrency(base: Any, *, headers: Any = None, session: str = "", sink: Any = None,
                        env: Optional[Mapping[str, str]] = None, remaining: Any = None,
                        total: Any = None, spent: Any = None, floor: Any = MIN_WIDTH,
                        override: Any = None) -> int:
    """For a controller that owns a real limit (the `decompose` semaphore). `off`: the base,
    untouched and silent. `shadow`: the base, plus an event saying what the width would have
    been. `on`: the advice. Never raises; a fault returns the base."""
    b = base_width(base, env)
    try:
        mode = lk.layer_mode(LAYER, headers, env)
        if mode == "off":
            return b
        with lk.timed() as t:
            adv = advise(base=b, remaining=remaining, total=total, spent=spent, headers=headers,
                         env=env, floor=floor, override=override)
        use = adv.width if mode == "on" else b
        lk.emit(sink, lk.LayerEvent(
            LAYER, mode, "advise", mode == "on" and use != b, session=session,
            reason="override" if adv.overridden else "budget_unknown" if adv.budget is None
            else "lowered" if adv.lowered else "held", overhead_ms=t.ms, detail=_detail(adv, None, session)))
        return use
    except Exception:
        return b
