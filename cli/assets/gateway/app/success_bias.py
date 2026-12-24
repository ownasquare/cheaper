"""Layer: success-rate-driven model preference (spec section 6), as a PURE ADVISORY library.

WHAT THE SPEC ASKED FOR, AND WHAT SURVIVED
------------------------------------------
The spec: track rolling success per (task class, model); when a cheaper model stays within 3 %
of a dearer one for 50 consecutive observations, raise the cheaper model's preference score.
Four premises fail on the code as it is (docs/infra-savings/<date>-success-bias-feasibility.md):

  * There is no preference score. `router.decide` picks a CONTENT tier from a regex cascade and
    then caps it (requested model, floor, dollar ceiling). The only thing a bias can do is lower
    that content tier by one step on a request the cascade did NOT mark auto-escalate. The
    consumer is therefore one optional argument to `decide` (`bias_tier`, keyword-only, default
    None), not a score table. The /v1/messages handler reaches it through `seam` below.
  * There is no outcome label. The only candidate is the retry-rate proxy in `learning_store`
    (`sim_next`), which is unvalidated and has no data on any machine. Success here is read from
    that store and from nothing else, and only once an operator supplies a threshold
    (`CHEAPER_SUCCESS_BIAS_TAU`) that the phase B gate validated. Without it the layer is inert.
  * "Within 3 % for 50 observations" is below the noise. At 50 per arm the 95 % interval on a
    difference of two success rates near 0.9 is about +-12 points. `scripts/success_bias_sim.py`
    prices the literal rule; the rule shipped here is a non-inferiority bound that needs far more.
  * Observational rates are confounded: the cascade sends easy requests to the cheap tier, so
    "cheap succeeds as often as dear" is expected even when the cheap tier is worse on the same
    work. Only a RANDOMIZED comparison can say. Rows without an `arm` label are never read.

HOW IT LEARNS
-------------
A fraction `f` of eligible requests (the cascade chose tier E, one step down is allowed, the
class is not critical) is served tier C, chosen by a hash of (conversation, cell) so every hop and
turn of a conversation lands in the same arm. The label `bias:<C model>><E model>` or
`ctrl:<C model>><E model>` is written to the store's existing `arm` column. `f` starts at
`explore` and moves with evidence, capped at `cap` so a control arm always remains: without it a
divergence could never be seen and the decay guardrail would be decoration.

The state is a pure function of the labelled rows (`replay`): look every `window` cheaper-arm
observations, one-sided Newcombe-Wilson bound on (p_C - p_E), pass -> bias up one step, proven
worse than the margin -> bias to zero, otherwise decay. It can be rebuilt from the store at any
time and nothing else persists. Every change is returned as a `Change` for the ledger.

WHAT IT NEVER DOES
------------------
Never touches a request in `off`; never reads `shadow` rows as evidence; never applies to an
auto-escalate classification, a critical or default task class, a passthrough, a triage verdict,
or a request that bypassed routing; never raises (every fault is counted and the unbiased
decision is served). `decide` stays the final decision maker and keeps every ceiling and floor.
"""

from __future__ import annotations

import hashlib
import math
import os
import sqlite3
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Mapping, Optional

import layer_kit as lk
import task_class as tc

LAYER = "success_bias"
ENV_TAU = "CHEAPER_SUCCESS_BIAS_TAU"
TIER_ORDER = ("haiku", "sonnet", "opus")
BASIS_EST = "gross_price_delta"            # layer_events.basis; est_basis names the arithmetic
EST_BASIS_TEXT = "same provider-reported usage priced at the base model's list price, cache not netted"


@dataclass(frozen=True)
class Params:
    margin: float = 0.03        # the owner's 3 %: how much worse the cheap tier may be
    window: int = 50            # the owner's 50: a look happens every `window` cheap-arm outcomes
    z: float = 2.576            # one-sided normal quantile per look (99.5 %); scripts/success_bias_sim.py
    min_n: int = 50             # outcomes per arm before a look can say anything
    horizon: int = 2000         # trailing outcomes per arm a look may use (old evidence ages out)
    step: float = 0.10          # bias gained per passing look
    decay: float = 0.05         # bias lost per inconclusive look
    cap: float = 0.50           # largest share of eligible traffic ever moved; the rest stay control
    explore: float = 0.05       # share moved before any evidence (the design's 5 % downward arm)
    stale_days: float = 14.0    # no passing look this recently -> bias counts as zero
    tau: Optional[float] = None  # a `sim_next` at or above this is a re-ask; None = proxy unvalidated


def params_from_env(env: Optional[Mapping[str, str]] = None, base: Optional[Params] = None) -> Params:
    """`tau` is the only operator input, and an invalid one means NO tau (fail closed)."""
    env = os.environ if env is None else env
    p = base or Params()
    raw = str(env.get(ENV_TAU, "")).strip()
    try:
        tau = float(raw) if raw else None
    except ValueError:
        tau = None
    if tau is not None and not (0.0 < tau <= 1.0):
        tau = None
    return Params(**{**p.__dict__, "tau": tau})


# --------------------------------------------------------------------------- statistics

def wilson(k: int, n: int, z: float) -> tuple:
    """Wilson score interval for k successes in n trials."""
    if n <= 0:
        return (0.0, 1.0)
    p = k / n
    z2 = z * z
    den = 1.0 + z2 / n
    centre = (p + z2 / (2.0 * n)) / den
    half = z * math.sqrt(p * (1.0 - p) / n + z2 / (4.0 * n * n)) / den
    return (max(0.0, centre - half), min(1.0, centre + half))


def newcombe_diff(k1: int, n1: int, k2: int, n2: int, z: float) -> tuple:
    """(difference, lower, upper) for p1 - p2, Newcombe's hybrid-score interval (method 10)."""
    if n1 <= 0 or n2 <= 0:
        return (0.0, -1.0, 1.0)
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = wilson(k1, n1, z)
    l2, u2 = wilson(k2, n2, z)
    d = p1 - p2
    return (d, d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2),
            d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2))


def spec_trigger(cheap: Iterable[int], dear: Iterable[int], *, window: int = 50,
                 margin: float = 0.03, consecutive: int = 50, two_sided: bool = False) -> Optional[int]:
    """The owner's rule, taken literally, for the simulation only (nothing here calls it).

    Paired streams of 0/1 outcomes. After each step t >= window the rolling `window`-step success
    rates are compared; the condition is `p_cheap >= p_dear - margin` (`two_sided`: |difference|
    <= margin). The rule fires at the first step where it has held `consecutive` steps in a row.
    Returns that step (1-based) or None."""
    c, d = list(cheap), list(dear)
    n = min(len(c), len(d))
    sc = sd = run = 0
    for t in range(n):
        sc += c[t]
        sd += d[t]
        if t >= window:
            sc -= c[t - window]
            sd -= d[t - window]
        if t + 1 < window:
            continue
        diff = (sc - sd) / window
        ok = abs(diff) <= margin if two_sided else diff >= -margin - 1e-12
        run = run + 1 if ok else 0
        if run >= consecutive:
            return t + 1
    return None


# ------------------------------------------------------------------------------ arms

def arm_label(kind: str, cheap_model: str, base_model: str) -> str:
    return f"{kind}:{cheap_model}>{base_model}"


def parse_arm(label: Any) -> Optional[tuple]:
    """(kind, cheap_model, base_model) or None. Anything that is not exactly ours is None, so a
    label another writer puts in the `arm` column is never read as evidence."""
    if not isinstance(label, str) or ":" not in label or ">" not in label:
        return None
    kind, rest = label.split(":", 1)
    cheap, base = rest.split(">", 1)
    if kind not in ("bias", "ctrl") or not cheap or not base or ">" in base or ":" in cheap:
        return None
    return kind, cheap, base


def unit(conv: str, cell: str) -> float:
    """A stable uniform draw in [0, 1) for (conversation, cell). The same conversation always
    lands in the same arm for a cell, so a tool loop never flips models mid-turn and a
    conversation contributes one independent unit, not one per hop."""
    h = hashlib.blake2b(f"sb|{conv}|{cell}".encode(), digest_size=8).digest()
    return int.from_bytes(h, "big") / float(1 << 64)


# ------------------------------------------------------------------------ observations

CellKey = tuple          # (family, task_class, cheap_model, base_model)


@dataclass(frozen=True)
class Obs:
    id: int
    ts: float
    conv: str
    key: CellKey
    kind: str            # "bias" (served the cheap model) | "ctrl" (served the base model)
    success: bool


def outcome(sim_next: Any, status: Any, tau: Optional[float]) -> Optional[bool]:
    """The success label, from the retry-rate store's own fields and nothing else.

    False: the upstream answered non-2xx, or the next human turn was a near-duplicate
    (`sim_next >= tau`). True: a next turn exists and was dissimilar. None: censored (no next
    turn yet) or no validated `tau`. Silence is never success (design section 4)."""
    if tau is None:
        return None
    try:
        s = int(status) if status is not None else None
    except (TypeError, ValueError):
        s = None
    if s is not None and not (200 <= s < 300):
        return False
    try:
        v = float(sim_next) if sim_next is not None else None
    except (TypeError, ValueError):
        return None
    if v is None or v != v:
        return None
    return v < tau


def to_obs(row: Mapping, tau: Optional[float]) -> Optional[Obs]:
    """One `turns` row -> an observation, or None when it is not usable evidence: no arm label of
    ours, no validated tau, no label yet, or the row's served model is not the arm's model (a
    fallback or an override served something else, so the label does not describe the row)."""
    a = parse_arm(row.get("arm"))
    if a is None:
        return None
    kind, cheap, base = a
    served = row.get("model")
    if served is not None and served != (cheap if kind == "bias" else base):
        return None
    ok = outcome(row.get("sim_next"), row.get("status"), tau)
    if ok is None:
        return None
    try:
        return Obs(int(row.get("id") or 0), float(row["ts"]), str(row.get("conv") or ""),
                   (str(row.get("family") or ""), str(row.get("task_class") or ""), cheap, base),
                   kind, ok)
    except (KeyError, TypeError, ValueError):
        return None


def dedupe(obs: Iterable[Obs]) -> list:
    """The first labelled turn per (conversation, cell, arm). Turns of one conversation share
    its arm and are not independent; counting each would shrink every interval below the truth."""
    seen, out = set(), []
    for o in sorted(obs, key=lambda x: (x.ts, x.id)):
        k = (o.conv, o.key, o.kind)
        if k in seen:
            continue
        seen.add(k)
        out.append(o)
    return out


@dataclass(frozen=True)
class Look:
    ts: float
    n_cheap: int
    n_base: int
    p_cheap: float
    p_base: float
    diff: float
    lower: float
    upper: float
    verdict: str         # pass | diverged | inconclusive | insufficient


@dataclass(frozen=True)
class Change:
    ts: float
    key: CellKey
    old: float
    new: float
    look: Look


@dataclass
class CellState:
    bias: float = 0.0
    last_pass_ts: Optional[float] = None
    looks: int = 0
    n_cheap: int = 0
    n_base: int = 0


def fold_cell(obs: list, key: CellKey, params: Params) -> tuple:
    """(CellState, changes, looks) for one cell, from its time-ordered observations."""
    st, changes, looks = CellState(), [], []
    dq = {"bias": deque(), "ctrl": deque()}
    tot = {"bias": 0, "ctrl": 0}
    k = 0
    for o in obs:
        q = dq[o.kind]
        q.append(1 if o.success else 0)
        tot[o.kind] += q[-1]
        while len(q) > params.horizon:
            tot[o.kind] -= q.popleft()
        if o.kind != "bias":
            continue
        k += 1
        if k % params.window:
            continue
        nb, nc = len(dq["bias"]), len(dq["ctrl"])
        if nb < params.min_n or nc < params.min_n:
            look = Look(o.ts, nb, nc, 0.0, 0.0, 0.0, -1.0, 1.0, "insufficient")
        else:
            d, lo, hi = newcombe_diff(tot["bias"], nb, tot["ctrl"], nc, params.z)
            verdict = ("pass" if lo >= -params.margin
                       else "diverged" if hi < -params.margin else "inconclusive")
            look = Look(o.ts, nb, nc, tot["bias"] / nb, tot["ctrl"] / nc, d, lo, hi, verdict)
        looks.append(look)
        st.looks += 1
        st.n_cheap, st.n_base = nb, nc
        old = st.bias
        if look.verdict == "pass":
            st.bias = min(params.cap, round(old + params.step, 10))
            st.last_pass_ts = o.ts
        elif look.verdict == "diverged":
            st.bias = 0.0
        elif look.verdict == "inconclusive":
            st.bias = max(0.0, round(old - params.decay, 10))
        if st.bias != old:
            changes.append(Change(o.ts, key, old, st.bias, look))
    return st, changes, looks


@dataclass
class State:
    cells: dict = field(default_factory=dict)       # CellKey -> CellState
    changes: list = field(default_factory=list)     # every Change, oldest first
    n_obs: int = 0                                  # usable, de-duplicated observations
    n_rows: int = 0                                 # arm-labelled rows read
    tau: Optional[float] = None
    built_at: float = 0.0
    error: Optional[str] = None

    def effective(self, key: CellKey, now: float, params: Params) -> float:
        """The bias in force NOW: zero when no look passed within `stale_days`, so old success
        cannot keep steering traffic after the evidence stops coming."""
        cs = self.cells.get(key)
        if cs is None or cs.last_pass_ts is None:
            return 0.0
        if now - cs.last_pass_ts > params.stale_days * 86400.0:
            return 0.0
        return min(params.cap, max(0.0, cs.bias))


def replay(rows: Iterable[Mapping], params: Params, now: Optional[float] = None) -> State:
    """The whole state, recomputed from labelled rows. Pure. Without a validated `tau` it is the
    empty state, so an unvalidated proxy cannot move anything."""
    st = State(tau=params.tau, built_at=time.time() if now is None else now)
    rows = list(rows)
    st.n_rows = sum(1 for r in rows if parse_arm(r.get("arm")) is not None)
    if params.tau is None:
        return st
    obs = dedupe(o for o in (to_obs(r, params.tau) for r in rows) if o is not None)
    st.n_obs = len(obs)
    by_key: dict = {}
    for o in obs:
        by_key.setdefault(o.key, []).append(o)
    for key, lst in by_key.items():
        cs, ch, _ = fold_cell(lst, key, params)
        st.cells[key] = cs
        st.changes.extend(ch)
    st.changes.sort(key=lambda c: c.ts)
    return st


# ------------------------------------------------------------------------------- store

STATE_TTL_S = 60.0
MAX_ROWS = 200000
_RETENTION_S = 30 * 86400.0           # the learning store purges at 30 days; nothing older exists
_cache_lock = threading.Lock()
_cache: dict = {}
_emitted: set = set()
COUNTERS: dict = {"requests": 0, "eligible": 0, "applied": 0, "ctrl": 0, "errors": 0}


def load_rows(path: str, now: Optional[float] = None, limit: int = MAX_ROWS) -> list:
    """Arm-labelled rows from the learning store, opened READ-ONLY. [] when the file is absent."""
    if not path or not os.path.exists(path):
        return []
    since = (time.time() if now is None else now) - _RETENTION_S
    uri = "file:" + os.path.abspath(path).replace("?", "%3f").replace("#", "%23") + "?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=1.0)
    try:
        cur = con.execute(
            "SELECT id, ts, conv, family, task_class, model, sim_next, status, arm FROM turns "
            "WHERE ts >= ? AND (arm LIKE 'bias:%' OR arm LIKE 'ctrl:%') ORDER BY ts, id LIMIT ?",
            (since, int(limit)))
        names = [c[0] for c in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]
    finally:
        con.close()


def get_state(path: str, params: Params, *, now: Optional[float] = None,
              ttl: float = STATE_TTL_S) -> State:
    """The replayed state for the store at `path`, rebuilt at most every `ttl` seconds. A store
    that cannot be read yields the previous state if there is one, else the empty state with the
    error named: never an exception, never a guess."""
    t = time.time() if now is None else now
    key = (path, params)
    with _cache_lock:
        ent = _cache.get(key)
        if ent is not None and 0 <= t - ent.built_at < ttl:
            return ent
        try:
            st = replay(load_rows(path, t), params, t)
        except Exception as exc:
            st = ent if ent is not None else State(tau=params.tau, built_at=t)
            st.error = type(exc).__name__
            COUNTERS["errors"] += 1
        _cache[key] = st
        return st


def emit_changes(state: State, record_event: Callable, *, session: str = "") -> int:
    """One ledger row per bias change, once. Idempotent across restarts: the request id names the
    cell and the look, and `layer_events` ignores a repeated (request_id, layer)."""
    n = 0
    for c in state.changes:
        rid = "sb-" + hashlib.blake2b(f"{c.key}|{c.ts}|{c.new}".encode(), digest_size=12).hexdigest()
        if rid in _emitted:
            continue
        _emitted.add(rid)
        try:
            record_event(LAYER, tokens_avoided=0, tokens_spent=0, model=c.key[2], request_id=rid,
                         session=session, basis="bias_change", ts=c.ts,
                         detail={"cell": list(c.key), "old": c.old, "new": c.new,
                                 "verdict": c.look.verdict, "n_cheap": c.look.n_cheap,
                                 "n_base": c.look.n_base, "diff": round(c.look.diff, 4),
                                 "lower": round(c.look.lower, 4), "upper": round(c.look.upper, 4)})
            n += 1
        except Exception:
            COUNTERS["errors"] += 1
    return n


# ------------------------------------------------------------------------------ routing

@dataclass(frozen=True)
class Plan:
    mode: str
    eligible: bool
    applied: bool                   # the request was served the cheap model
    reason: str
    task_class: str = tc.DEFAULT
    kind: Optional[str] = None      # "bias" | "ctrl"; in shadow, what it WOULD have been
    cheap_model: Optional[str] = None
    base_model: Optional[str] = None
    served_model: Optional[str] = None
    fraction: float = 0.0
    bias: float = 0.0
    arm: Optional[str] = None       # the label for the store; None unless this was a real arm
    overhead_ms: float = 0.0


def _skip(mode: str, reason: str, cls: str = tc.DEFAULT) -> Plan:
    COUNTERS["skip:" + reason] = COUNTERS.get("skip:" + reason, 0) + 1
    return Plan(mode, False, False, reason, cls)


def route(body: Any, *, decide_fn: Callable, headers: Any = None, family: str = "anthropic",
          session: str = "", models: Optional[Mapping[str, str]] = None,
          env: Optional[Mapping[str, str]] = None, now: Optional[float] = None,
          params: Optional[Params] = None, record_event: Optional[Callable] = None) -> tuple:
    """(decision, plan). `decide_fn(bias_tier=None)` is the caller's own `decide` call.

    The unbiased decision is ALWAYS computed first and is what is returned whenever this layer is
    off, ineligible, in shadow, or in the control arm, so `decide` stays the decision maker. A
    biased decision is `decide_fn(bias_tier=<one step down>)`: `decide` applies it only before
    its own ceilings and never to an auto-escalate classification. The plan carries the base
    model, which is the counterfactual."""
    base = decide_fn()
    mode = lk.layer_mode(LAYER, headers, env)
    if mode == "off":
        return base, None
    COUNTERS["requests"] += 1
    try:
        with lk.timed() as t:
            served, plan = _route(body, base, decide_fn, mode, family, session, models, env,
                                  time.time() if now is None else now,
                                  params or params_from_env(env), record_event)
        return served, Plan(**{**plan.__dict__, "overhead_ms": t.ms})
    except Exception:
        COUNTERS["errors"] += 1
        return base, None


def seam(body: Any, *, decide_fn: Callable, **kw: Any) -> tuple:
    """(decision, plan): the ONE call the request handler makes, around `route`.

    `decide_fn(bias_tier=None)` is the handler's own `decide` call. The unbiased decision is
    computed once and memoised, so `off` costs exactly the one `decide` call the handler made
    before this seam existed, with exactly the same arguments. A fault anywhere in this layer
    (the mode read included, which `route` does outside its own guard) serves that unbiased
    decision and is counted; only an exception raised by `decide` itself on the unbiased call
    propagates, which is what the handler did without this seam."""
    memo: list = []

    def once(bias_tier: Optional[str] = None):
        if bias_tier is None:
            if not memo:
                memo.append(decide_fn())
            return memo[0]
        return decide_fn(bias_tier=bias_tier)

    try:
        return route(body, decide_fn=once, **kw)
    except Exception:
        if not memo:
            raise
        COUNTERS["errors"] += 1
        return memo[0], None


def _route(body, base, decide_fn, mode, family, session, models, env, now, params, record_event):
    import learning_store as ls
    if family != "anthropic":
        return base, _skip(mode, "family")
    if not lk.is_anthropic_messages(body):
        return base, _skip(mode, "shape")
    if base.tier not in TIER_ORDER or base.tier == TIER_ORDER[0]:
        return base, _skip(mode, "no_step_down")
    # The class is the LATEST HUMAN turn's, exactly as the learning store records it, so a tool
    # loop's hops (whose last message is a tool_result echo) keep the class and the arm of the
    # turn that started them, and the cell key matches the stored rows' `task_class`.
    store = ls.get_store(env)
    facts = ls.turn_facts(body, session=session, salt=store.salt if store else "")
    if facts is None:
        return base, _skip(mode, "no_turn")
    cls = facts.task_class
    if cls in tc.CRITICAL or cls in (tc.DEFAULT, "unknown"):
        return base, _skip(mode, "critical_class" if cls in tc.CRITICAL else "default_class", cls)
    cheap_tier = TIER_ORDER[TIER_ORDER.index(base.tier) - 1]
    cheap_model = (models or {}).get(cheap_tier)
    if not cheap_model or cheap_model == base.model:
        return base, _skip(mode, "no_cheaper_model", cls)
    probe = decide_fn(bias_tier=cheap_tier)
    if probe.tier != cheap_tier or probe.model == base.model:
        return base, _skip(mode, "decide_declined", cls)
    armed = params.tau is not None and store is not None
    bias = 0.0
    if armed:
        state = get_state(ls.db_path(env), params, now=now)
        if record_event is not None:
            emit_changes(state, record_event, session=session)
        bias = state.effective((family, cls, cheap_model, base.model), now, params)
    frac = min(params.cap, max(params.explore, bias))
    cell = f"{family}|{cls}|{cheap_model}>{base.model}"
    kind = "bias" if unit(facts.conv, cell) < frac else "ctrl"
    COUNTERS["eligible"] += 1
    common = dict(mode=mode, eligible=True, task_class=cls, kind=kind, cheap_model=cheap_model,
                  base_model=base.model, fraction=frac, bias=bias)
    if mode == "shadow":
        return base, Plan(applied=False, reason="shadow", served_model=base.model, **common)
    if not armed:
        why = "proxy_not_validated" if params.tau is None else "no_learning_store"
        return base, Plan(applied=False, reason=why, served_model=base.model, **common)
    arm = arm_label(kind, cheap_model, base.model)
    if kind == "bias":
        COUNTERS["applied"] += 1
        return probe, Plan(applied=True, reason="ok", served_model=probe.model, arm=arm, **common)
    COUNTERS["ctrl"] += 1
    return base, Plan(applied=False, reason="control_arm", served_model=base.model, arm=arm, **common)


# --------------------------------------------------------------------------- the ledger

def price_delta(usage: Any, served_model: str, base_model: str,
                at: Optional[str] = None) -> Optional[float]:
    """Dollars the same provider-reported usage would have cost on `base_model` minus on
    `served_model`; None unless the usage is the provider's own and both models are priced.

    It is an ESTIMATE and a gross one: the output the dearer model would have written and the
    prompt-cache state it would have had are unknowable, so neither is netted."""
    if not isinstance(usage, Mapping) or usage.get("usage_source") != "body":
        return None
    try:
        from pricing import cost_of_model
        kw = dict(in_tok=int(usage["input_tokens"]), out_tok=int(usage["output_tokens"]),
                  cache_read=int(usage.get("cache_read") or 0),
                  cache_create_5m=int(usage.get("cache_create_5m") or 0),
                  cache_create_1h=int(usage.get("cache_create_1h") or 0), at=at)
        a, b = cost_of_model(base_model, **kw), cost_of_model(served_model, **kw)
    except Exception:
        return None
    return None if a is None or b is None else a - b


def post_usage(plan: Optional[Plan], usage: Any, *, record_event: Callable,
               session: str = "") -> None:
    """One ledger row per eligible request, written when the response is done. Never raises.

    `tokens_avoided` is 0 BY DESIGN: this layer sends the same tokens at a cheaper rate, it does
    not remove any, so there is no token saving to claim. The dollar figure lives in `detail`,
    labelled an estimate, until the ledger can store a caller-valued dollar amount.

    ATTRIBUTION, STATED PLAINLY: unlike every other layer, this one changes the MODEL, so the
    routing ledger (`decisions`) already prices the downshift as a routing saving (served model
    against requested model). `layer_events` is a separate table, but the dollars in `detail` are
    a SUBSET of the routing figure, never an addition to it: the row says so with
    `in_routing_savings`. Summing the two would count the same dollars twice."""
    if plan is None or not plan.eligible:
        return
    try:
        u = usage if isinstance(usage, Mapping) else {}
        detail = {"task_class": plan.task_class, "kind": plan.kind, "applied": plan.applied,
                  "reason": plan.reason, "cheap_model": plan.cheap_model,
                  "counterfactual_model": plan.base_model, "bias": plan.bias,
                  "fraction": round(plan.fraction, 4), "arm": plan.arm,
                  "overhead_ms": round(plan.overhead_ms, 3), "status": u.get("status")}
        if plan.mode == "shadow":
            detail["hypothetical"] = True
        if plan.applied and plan.served_model and plan.base_model:
            est = price_delta(u, plan.served_model, plan.base_model)
            detail["est_dollars_avoided"] = None if est is None else round(est, 8)
            detail["in_routing_savings"] = True
            if est is not None:
                detail["est_basis"] = EST_BASIS_TEXT
        basis = BASIS_EST if plan.applied else ("shadow" if plan.mode == "shadow" else "control")
        record_event(LAYER, tokens_avoided=0, tokens_spent=0, model=plan.served_model,
                     request_id=u.get("request_id"), session=session, basis=basis, detail=detail)
    except Exception:
        COUNTERS["errors"] += 1
