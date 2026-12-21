"""Layer: session-level token-budget allocator (layer name `allocate`), as ADVICE.

WHAT THE SPEC ASKED FOR, AND WHAT THIS IS
-----------------------------------------
The spec (docs/infra-savings/2026-12-21-unique-layers-spec.md, section 5) asks for a per-turn
token ceiling that tightens as a session's budget depletes, passed to the output-budget and
pruning layers as a dynamic limit. This module is the arithmetic and the per-session state, and
nothing else. It never edits a request. The shipped budget layer is a length HINT (the provider
bills a turn that `max_tokens` discards, see output_budget.py), so a ceiling is advice that layer
can read: `budgets_with_ceiling` lowers one class target and `output_budget.pre_forward(...,
budgets=...)` already accepts it, so that module needs no edit.

THE ARITHMETIC (every number has a named basis)
-----------------------------------------------
The budget is DOLLARS (catalog prices, priced rows only); the ceiling is OUTPUT TOKENS. The bridge
is the session's own observed prices:

    remaining_turns  = max(MIN_REMAINING_TURNS, ceil(turns_so_far * REMAIN_FACTOR))
                       "a session that has run n turns will run about n more": from the session's
                       own history, the only source the spec allows ("lindy_turns")
    allowance_usd    = (budget - spent) / remaining_turns             dollars per remaining turn
    output_allowance = allowance_usd - mean non-output dollars per turn (an exponentially
                       weighted mean, so a context that grew is seen)
    ceiling          = output_allowance / (this session's dollars per output token)

In an agent session the non-output share dominates (cache reads and writes are the large majority
of priced spend on the real event store), so `output_allowance` is often <= 0 and the ceiling sits
on its floor: that is the honest answer, `basis="input_dominates"`, not a hidden failure.

THE FLOOR (spec: "never below a minimum viable size for the task class")
-------------------------------------------------------------------------
task_class.py names the classes and carries no sizes. The sizes come from output_budgets.json, the
budget layer's own per-class targets T. The floor is `ceil(FLOOR_FRACTION * T)` with FLOOR_FRACTION
= 0.61, which is 1 minus the 39 % output-token cut the provider measured for "ask for shorter
answers": below that there is no measurement that a shorter answer is still a full answer. A floor
equal to T would make the ceiling unable to change the hint; with this floor the band [0.61 T, T]
is all this layer can ever add to the budget layer, and is the ceiling on its value.
Correctness-critical classes and any class the budget layer does not hint get NO output ceiling
(`tokens=None`); they still get the dollar allowance, which a pruning layer can read.

WHAT IT WILL NOT DO (each is a basis on the Ceiling)
----------------------------------------------------
no session id (`no_session`: an empty id would pool every chat into one budget, the same stand-down
as cache_prefix), no budget (`no_budget`), the user turned it off (`disabled`), fewer than
MIN_TURNS turns seen (`warmup`), a class that must not be shortened (`critical_class`,
`class_not_hinted`), no output history to price a token (`no_output_history`). Any fault is
`error` and no ceiling. Never raises.

WHERE A BUDGET COMES FROM, AND HOW TO TURN IT OFF
-------------------------------------------------
    x-cheaper-session-budget: <usd> | off     per request, read from `req_headers` (the upstream
                                               set has every x-cheaper-* stripped)
    CHEAPER_SESSION_BUDGET_USD=<usd> | off    process default
    neither: a DERIVED default, the p90 of the previous sessions' total spend (needs 5, looks at
    20), kept in this process only. `off` always wins; an unparseable value is ignored.

PRIVACY
-------
State is counts and sums: turns, dollars, output tokens, one float mean. No prompt text, no
response text, no path, no hash of either. The derived history is a list of dollar totals.

LIMITS, STATED
--------------
Spend is what THIS process observed for the session since it first saw it, so a gateway restart
or a request the layer never saw makes the ceiling looser, never tighter. The layer is a pure
library: nothing in app.py or more_layers.py calls it yet (see the layer doc for the stage patch).
"""

from __future__ import annotations

import math
import os
import threading
import time
from collections import OrderedDict, deque
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import output_budget as ob
import task_class as tc

LAYER = "allocate"
ENV_BUDGET = "CHEAPER_SESSION_BUDGET_USD"
HEADER_BUDGET = "x-cheaper-session-budget"

FLOOR_FRACTION = 0.61          # 1 - 0.39, the provider-measured output-token cut for "be concise"
MIN_TURNS = 3                  # turns the session must show before a ceiling is computed
MIN_REMAINING_TURNS = 5        # never plan for fewer remaining turns than this
REMAIN_FACTOR = 1.0            # remaining turns ~ turns so far ("lindy_turns")
EWMA_ALPHA = 0.3               # weight of the newest turn in the mean non-output dollars
CEILING_CAP = 64_000           # the provider's own suggested output cap for agentic work
MIN_BUDGET_USD = 0.01
MAX_BUDGET_USD = 100_000.0
MAX_SESSIONS = 500             # same bound as cache_prefix.MAX_SESSIONS
IDLE_S = 1800.0                # a session unseen this long is finished; its total joins the history
DERIVE_WINDOW = 20             # previous sessions the derived default looks at
DERIVE_MIN = 5                 # fewer than this and there is no derived default
DERIVE_PCT = 90

_OFF_WORDS = frozenset({"off", "0", "none", "false", "no", "disabled", "disable"})


# --------------------------------------------------------------------------- the setting


@dataclass(frozen=True)
class BudgetSetting:
    kind: str                  # "unset" | "off" | "usd"
    usd: Optional[float] = None
    source: str = "none"       # "header" | "env" | "none"


def resolve_budget(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> BudgetSetting:
    """The user's budget for one request. The header beats the environment; `off` (or 0, none,
    false) turns the layer off for that request; an unparseable or out-of-range value is ignored,
    not obeyed (the same rule as output_budget's override), so the next source is tried."""
    env = os.environ if env is None else env
    for source, raw in (("header", lk.header(headers, HEADER_BUDGET)),
                        ("env", env.get(ENV_BUDGET))):
        if raw is None:
            continue
        s = str(raw).strip().lower()
        if not s:
            continue
        if s in _OFF_WORDS:
            return BudgetSetting("off", None, source)
        try:
            v = float(s)
        except ValueError:
            continue
        if v != v or not (MIN_BUDGET_USD <= v <= MAX_BUDGET_USD):
            continue
        return BudgetSetting("usd", v, source)
    return BudgetSetting("unset", None, "none")


# ----------------------------------------------------------------------- per-session state


def _finite(v: Any) -> Optional[float]:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    f = float(v)
    return f if math.isfinite(f) else None


@dataclass
class SessionState:
    """Counts and sums only. Nothing here can hold text."""
    turns: int = 0
    spent_usd: float = 0.0             # priced dollars this process saw for the session
    out_usd: float = 0.0               # of which output
    out_tokens: int = 0
    non_out_ewma_usd: float = 0.0      # weighted mean of per-turn non-output dollars
    unpriced: int = 0                  # turns with no usable usage or price: counted, not guessed
    budget_usd: Optional[float] = None
    budget_source: str = "none"        # "none" | "user" | "derived"
    disabled: bool = False
    last_seen: float = 0.0

    def record_turn(self, non_out_usd: Any, out_usd: Any, out_tokens: Any) -> bool:
        """Fold one priced call in. A negative, missing or non-finite figure counts the turn as
        unpriced and changes nothing else."""
        a, b, n = _finite(non_out_usd), _finite(out_usd), _finite(out_tokens)
        if a is None or b is None or n is None or a < 0 or b < 0 or n < 0:
            self.unpriced += 1
            return False
        self.non_out_ewma_usd = a if self.turns == 0 else (
            EWMA_ALPHA * a + (1.0 - EWMA_ALPHA) * self.non_out_ewma_usd)
        self.turns += 1
        self.spent_usd += a + b
        self.out_usd += b
        self.out_tokens += int(n)
        return True


# --------------------------------------------------------------------------- the ceiling


@dataclass(frozen=True)
class Ceiling:
    tokens: Optional[int]                   # per-turn OUTPUT ceiling; None = no advice
    basis: str                              # why: see the module docstring
    floor_applied: bool                     # the computed figure was raised to the class floor
    allowance_usd: Optional[float] = None   # per-turn dollars, for a pruning layer to read later
    remaining_turns: Optional[int] = None   # the planning horizon behind it
    task_class: str = tc.DEFAULT


def class_floors(budgets: Optional[Mapping[str, int]] = None,
                 hint_classes: Optional[tuple] = None) -> dict:
    """{class: minimum viable output tokens} for the classes the budget layer may hint.
    ceil(FLOOR_FRACTION * the class's own target), never under the budget layer's MIN_TARGET."""
    if budgets is None or hint_classes is None:
        b, h = ob.load_budgets()
        budgets = b if budgets is None else budgets
        hint_classes = h if hint_classes is None else hint_classes
    out = {}
    for cls in hint_classes:
        t = budgets.get(cls)
        if cls in tc.CRITICAL or cls not in tc.CLASSES or isinstance(t, bool) \
                or not isinstance(t, int):
            continue
        out[cls] = max(ob.MIN_TARGET, int(math.ceil(FLOOR_FRACTION * t)))
    return out


def _ceiling(state: Optional[SessionState], cls: str, floors: Optional[Mapping[str, int]]) -> Ceiling:
    if state is None:
        return Ceiling(None, "no_session", False, task_class=cls)
    if state.disabled:
        return Ceiling(None, "disabled", False, task_class=cls)
    if state.budget_usd is None:
        return Ceiling(None, "no_budget", False, task_class=cls)
    if state.turns < MIN_TURNS:
        return Ceiling(None, "warmup", False, task_class=cls)
    remaining = state.budget_usd - state.spent_usd
    turns_left = max(MIN_REMAINING_TURNS, int(math.ceil(state.turns * REMAIN_FACTOR)))
    allowance = max(0.0, remaining) / turns_left
    shown = round(allowance, 6)
    floors = class_floors() if floors is None else floors
    floor = floors.get(cls)
    if floor is None:
        basis = "critical_class" if cls in tc.CRITICAL else "class_not_hinted"
        return Ceiling(None, basis, False, shown, turns_left, cls)
    if state.out_tokens <= 0 or state.out_usd <= 0:
        return Ceiling(None, "no_output_history", False, shown, turns_left, cls)
    if remaining <= 0:
        return Ceiling(floor, "budget_exhausted", True, shown, turns_left, cls)
    out_allowance = allowance - state.non_out_ewma_usd
    if out_allowance <= 0:
        return Ceiling(floor, "input_dominates", True, shown, turns_left, cls)
    # + 1e-9 so a figure that is an exact integer in decimal cannot fall to the one below on float noise
    raw = min(CEILING_CAP, int(out_allowance / (state.out_usd / state.out_tokens) + 1e-9))
    if raw < floor:
        return Ceiling(floor, "floor", True, shown, turns_left, cls)
    return Ceiling(raw, "paced", False, shown, turns_left, cls)


def ceiling_for(state: Optional[SessionState], task_class: str = tc.DEFAULT,
                floors: Optional[Mapping[str, int]] = None) -> Ceiling:
    """The per-turn output ceiling for one session at one moment. Pure and mode-free: the layer
    switch lives in `plan_allocation`. For a fixed history it never rises as `spent_usd` rises,
    and it is never below the class floor. Never raises."""
    try:
        return _ceiling(state, task_class, floors)
    except Exception:
        return Ceiling(None, "error", False, task_class=task_class)


def budgets_with_ceiling(budgets: Mapping[str, int], task_class: str,
                         ceiling: Optional[Ceiling]) -> dict:
    """A copy of the budget layer's per-class targets with one class lowered to the ceiling. It
    can only lower a target (min), never raise it, and never below MIN_TARGET. This is the whole
    interface to the shipped budget layer: pass the result as `budgets=` to
    `output_budget.pre_forward`."""
    out = dict(budgets)
    if ceiling is None or ceiling.tokens is None or task_class not in out:
        return out
    out[task_class] = max(ob.MIN_TARGET, min(int(out[task_class]), int(ceiling.tokens)))
    return out


# ------------------------------------------------------------------------ derived default


def derive_budget(prior_spends) -> Optional[float]:
    """The budget a session with none set would get: the DERIVE_PCT-th percentile of the previous
    DERIVE_WINDOW sessions' total spend, or None below DERIVE_MIN of them. By construction about
    a tenth of sessions exceed it; the layer doc says what that does and does not mean."""
    vals = [v for v in (_finite(x) for x in prior_spends) if v is not None and v > 0]
    vals = sorted(vals[-DERIVE_WINDOW:])
    if len(vals) < DERIVE_MIN:
        return None
    return vals[max(0, min(len(vals) - 1, math.ceil(DERIVE_PCT / 100.0 * len(vals)) - 1))]


class SessionBook:
    """Bounded, thread-safe memory of live sessions, plus the totals of finished ones."""

    def __init__(self, max_sessions: int = MAX_SESSIONS, idle_s: float = IDLE_S,
                 clock: Callable[[], float] = time.time) -> None:
        self.max_sessions, self.idle_s, self.clock = max_sessions, idle_s, clock
        self._s: "OrderedDict[str, SessionState]" = OrderedDict()
        self.history: deque = deque(maxlen=DERIVE_WINDOW)     # finished sessions' dollar totals
        self._lock = threading.Lock()

    def _finish(self, st: SessionState) -> None:
        if st.spent_usd > 0:
            self.history.append(st.spent_usd)

    def _sweep(self, now: float) -> None:
        while self._s:
            sid, st = next(iter(self._s.items()))
            if now - st.last_seen <= self.idle_s:
                break
            del self._s[sid]
            self._finish(st)

    def state_for(self, session: str, setting: BudgetSetting,
                  now: Optional[float] = None) -> Optional[SessionState]:
        """The live state for a session, with this request's budget setting applied. None for an
        empty session id: that would pool unrelated chats into one budget."""
        if not session:
            return None
        with self._lock:
            now = self.clock() if now is None else now
            self._sweep(now)
            st = self._s.get(session)
            if st is None:
                st = self._s[session] = SessionState()
                while len(self._s) > self.max_sessions:
                    self._finish(self._s.popitem(last=False)[1])
            self._s.move_to_end(session)
            st.last_seen = now
            if setting.kind == "off":
                st.disabled, st.budget_usd, st.budget_source = True, None, "none"
            elif setting.kind == "usd":
                st.disabled, st.budget_usd, st.budget_source = False, setting.usd, "user"
            else:
                st.disabled = False
                if st.budget_source == "user":
                    st.budget_usd, st.budget_source = None, "none"
                if st.budget_usd is None:
                    d = derive_budget(self.history)
                    if d is not None:
                        st.budget_usd, st.budget_source = d, "derived"
            return st

    def observe(self, session: str, non_out_usd: Any, out_usd: Any, out_tokens: Any) -> bool:
        if not session:
            return False
        with self._lock:
            st = self._s.get(session)
            return False if st is None else st.record_turn(non_out_usd, out_usd, out_tokens)

    def count_unpriced(self, session: str) -> None:
        with self._lock:
            st = self._s.get(session)
            if st is not None:
                st.unpriced += 1


BOOK = SessionBook()


# ----------------------------------------------------------------------------- pricing


def usage_dollars(usage: Any, model: Optional[str],
                  price: Optional[Callable[..., Optional[float]]] = None) -> Optional[tuple]:
    """(non_output_usd, output_usd, output_tokens) for one provider-reported call, or None when
    the row is not priceable: estimated or missing usage, a non-2xx status, an unknown model.
    Output and the rest are priced by two calls of the catalog's own function; the long-context
    tier depends on input tokens only, so the split is exact."""
    if not isinstance(usage, Mapping) or not model:
        return None
    if usage.get("usage_source") != "body" or usage.get("status") not in (None, 200):
        return None
    out = usage.get("output_tokens")
    if isinstance(out, bool) or not isinstance(out, int) or out < 0:
        return None
    if price is None:
        import pricing
        price = pricing.cost_of_model
    ins = {k: usage.get(k) or 0 for k in ("input_tokens", "cache_read", "cache_create_5m",
                                          "cache_create_1h")}
    base = price(model, in_tok=ins["input_tokens"], cache_read=ins["cache_read"],
                 cache_create_5m=ins["cache_create_5m"], cache_create_1h=ins["cache_create_1h"])
    with_out = price(model, in_tok=ins["input_tokens"], out_tok=out, cache_read=ins["cache_read"],
                     cache_create_5m=ins["cache_create_5m"], cache_create_1h=ins["cache_create_1h"])
    if base is None or with_out is None:
        return None
    return float(base), max(0.0, float(with_out) - float(base)), out


# ------------------------------------------------------------------------------ the stage


@dataclass
class AllocCtx:
    mode: str
    session: str
    ceiling: Ceiling
    advised: bool          # True only when the ceiling was handed on (mode `on` and a number)


def _detail(c: Ceiling, st: Optional[SessionState]) -> dict:
    d = {"task_class": c.task_class, "ceiling_tokens": c.tokens, "basis": c.basis,
         "floor_applied": c.floor_applied, "allowance_usd": c.allowance_usd,
         "remaining_turns": c.remaining_turns}
    if st is not None:
        d.update({"turns": st.turns, "budget_usd": st.budget_usd, "budget_source": st.budget_source,
                  "spent_usd": round(st.spent_usd, 6), "unpriced": st.unpriced})
    return d


def plan_allocation(body: Any, *, headers: Any = None, session: str = "", sink: Any = None,
                    env: Optional[Mapping[str, str]] = None, book: Optional[SessionBook] = None,
                    floors: Optional[Mapping[str, int]] = None,
                    now: Optional[float] = None) -> tuple:
    """Returns `(advice, ctx)`. `advice` is the Ceiling to hand to the budget layer, and is None
    in `shadow` (which decides and records but changes nothing downstream) and whenever there is
    no number. `ctx` is None when the layer is off: nothing was read, nothing recorded.

    Never edits `body`. `headers` must be the ORIGINAL request headers: `_fwd_headers` strips
    every x-cheaper-* before the upstream set exists."""
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return None, None
    book = BOOK if book is None else book
    with lk.timed() as t:
        st = None
        try:
            if not lk.is_anthropic_messages(body):
                ceiling = Ceiling(None, "shape", False)
            else:
                cls = tc.classify(body).name
                st = book.state_for(session, resolve_budget(headers, env), now)
                ceiling = ceiling_for(st, cls, floors)
        except Exception:
            ceiling = Ceiling(None, "error", False)
    advised = mode == "on" and ceiling.tokens is not None
    action = "advise" if advised else ("shadow" if ceiling.tokens is not None
                                       else "skip:" + ceiling.basis)
    lk.emit(sink, lk.LayerEvent(LAYER, mode, action, False, session=session, reason=ceiling.basis,
                                overhead_ms=t.ms, detail=_detail(ceiling, st)))
    return (ceiling if advised else None), AllocCtx(mode, session, ceiling, advised)


def post_usage(ctx: Optional[AllocCtx], usage: Any, model: Optional[str], *, sink: Any = None,
               book: Optional[SessionBook] = None,
               price: Optional[Callable[..., Optional[float]]] = None) -> None:
    """Fold a finished call into the session, in `shadow` as well as `on` (the shadow state is
    the control), and record the provider-reported output tokens beside the ceiling that was in
    force. No saving is computed: the counterfactual does not exist, and any saving belongs to
    the layer that consumed the advice."""
    if ctx is None or not ctx.session:
        return
    book = BOOK if book is None else book
    try:
        priced = usage_dollars(usage, model, price)
        if priced is None:
            book.count_unpriced(ctx.session)
            return
        book.observe(ctx.session, *priced)
        out, tok = priced[2], ctx.ceiling.tokens
        lk.emit(sink, lk.LayerEvent(
            LAYER, ctx.mode, "observe", False, session=ctx.session, reason="usage",
            observed={"output_tokens": out},
            detail={"task_class": ctx.ceiling.task_class, "ceiling_tokens": tok,
                    "advised": ctx.advised, "over_ceiling_tokens": (
                        None if tok is None else max(0, out - tok))}))
    except Exception:
        return
