"""Layer: predictive model switch (fragment set, layer 6, spec section 6), as a PURE ADVISORY library.

WHAT THE SPEC ASKED FOR, AND WHAT SURVIVED
------------------------------------------
The spec: when the projected cost of the next turn on the current model exceeds a configurable multiple of
the cost on a cheaper model that has previously succeeded on the same task class, select the cheaper model
for the rest of the session. docs/infra-savings/2026-12-21-fragment-set-model-switch.md checks each premise:

  * Each model has its own prompt cache, so the switch turn WRITES the whole conversation into the new
    model's cache. The honest comparison is the current model's cache READ rate against the target's cache
    WRITE rate for that one turn, then read against read. This module prices exactly that, through
    `pricing.rates_for`, so the long-context sheet (haiku-5-5 over 100,000 tokens reprices the WHOLE call)
    is the catalog's, not an assumption.
  * The spec's trigger direction is wrong for the main pair: penalty and context saving both scale with the
    context, so the break-even in turns does not fall as context grows, and the output saving does not scale
    at all. The recommendation is therefore a break-even in turns, and a switch needs a caller-supplied
    horizon; with none it says "no_horizon" and never invents a yes.
  * There is no outcome data (no learning.db, an unvalidated proxy). Evidence is an INJECTED callable
    returning True (previously succeeded, no recorded failure), False (a recorded failure) or None (unknown).
    A recorded failure is one or more labelled turns for that (class, model) cell for which the
    `success_bias` outcome rule returned False; unknown is never success. Every real cell is None today, so
    today this layer recommends nothing. It builds no score and reads no store.
  * `decide()` is stateless and prices on a cache-blind basket, so there is no "current model for the rest of
    the session" here. This module advises about the NEXT request of a keyed conversation and applies nothing.

WHAT IT NEVER DOES
------------------
Never changes a request, never imports the router, never raises on the request path (`shadow` counts a fault
and returns None), never recommends without a session key, mid tool loop, on a correctness-critical or
unclassified task class, on an unpriced model, or without positive evidence. Advice only: `applied` is False.
Mode comes from the caller (`resolve_mode`): CHEAPER_LAYER_MODEL_SWITCH off|shadow|on, CHEAPER_LAYERS_DISABLE,
x-cheaper-layers-off. `on` returns the same advice for a consumer; this module still changes nothing.
"""

from __future__ import annotations

import os
import threading
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import pricing
import task_class as tc

LAYER = "model_switch"
TTL_5M_S = 300.0
TTL_1H_S = 3600.0
MAX_TURNS = 400                 # break-even search bound; longer means "never" for any real session
DEFAULT_MULTIPLE = 1.5
_EPS = 1e-12                    # dollars: an exact break-even tie is not a saving, and float round-off must not say so
ELIGIBLE_CLASSES = (tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW)   # layers leave code_fix, code_gen, default alone
BASIS = "list_price_delta"
BASIS_TEXT = ("provider-reported usage of the last call, cache-correct: the switch turn re-writes the context "
              "at the target's cache-write rate; later turns read at its read rate; catalog list prices")

Evidence = Callable[[str, str], Optional[bool]]     # (task class, model) -> True / False / None
RatesFn = Callable[[str, float], Optional[dict]]    # (model, call input tokens) -> per-million rates or None
STATS = {"faults": 0}
_LOCK = threading.Lock()


def catalog_rates(model_id: str, input_tokens: float) -> Optional[dict]:
    """The catalog's effective per-million rates for one call of this size, or None when unpriced."""
    try:
        entry = pricing.resolve_model(model_id)
        return pricing.rates_for(entry, input_tokens=input_tokens) if entry else None
    except Exception:
        return None


@dataclass(frozen=True)
class Shape:
    """One turn's provider-reported token counts. `ctx` was read from the cache, `new5` and `new1` were
    written to it (5-minute and 1-hour), `fresh` was uncached input, `out` includes thinking."""
    ctx: float
    new5: float
    new1: float
    fresh: float
    out: float

    @property
    def total_in(self) -> float:
        return self.ctx + self.new5 + self.new1 + self.fresh


def _num(v: Any) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return 0.0
    return f if f == f and f >= 0 else 0.0


def shape_from_usage(usage: Any) -> Optional[Shape]:
    """A Shape from an Anthropic `usage` object, or None when it carries no input at all."""
    if not isinstance(usage, Mapping):
        return None
    cc = usage.get("cache_creation")
    if isinstance(cc, Mapping):
        n5, n1 = _num(cc.get("ephemeral_5m_input_tokens")), _num(cc.get("ephemeral_1h_input_tokens"))
    else:
        n5, n1 = _num(usage.get("cache_creation_input_tokens")), 0.0
    s = Shape(_num(usage.get("cache_read_input_tokens")), n5, n1, _num(usage.get("input_tokens")),
              _num(usage.get("output_tokens")))
    return s if s.total_in > 0 else None


def turn_cost(model: str, s: Shape, rates_fn: RatesFn = catalog_rates, *, rewrite: bool = False,
              out_mult: float = 1.0) -> Optional[float]:
    """Dollars for one call of shape `s` on `model`. `rewrite` bills the cache-read tokens as 5-minute writes:
    the first turn on a model whose cache for this conversation is empty."""
    r = rates_fn(model, s.total_in)
    if r is None:
        return None
    w = s.ctx if rewrite else 0.0
    return ((s.fresh * r["in"]) + ((s.ctx - w) * r["cacheRead"]) + ((s.new5 + w) * r["cacheWrite"])
            + (s.new1 * r["cacheWrite1h"]) + (s.out * out_mult * r["out"])) / 1e6


def next_shape(prev: Shape, growth: Optional[float] = None) -> Shape:
    """The shape of the next call if the conversation goes on as the last call did: what the last call
    wrote is now cached, and it writes `growth` new tokens (default: what the last call wrote)."""
    wrote = prev.new5 + prev.new1
    g = wrote if growth is None else max(0.0, float(growth))
    return Shape(prev.ctx + wrote, g, 0.0, prev.fresh, prev.out)


def advance(s: Shape, turns: int, growth: float) -> Shape:
    """The shape `turns` calls after `s` when each call adds `growth` written tokens."""
    return Shape(s.ctx + turns * growth, growth, 0.0, s.fresh, s.out)


@dataclass(frozen=True)
class Economics:
    """The cache-correct price of switching `current` to `target` for the next turn on."""
    current: str
    target: str
    cold: bool                       # the gap exceeded the cache TTL: the current cache is already gone
    context_tokens: float            # tokens the next call would carry (read or re-written)
    switch_penalty_usd: float        # extra cost of the switch turn against staying (negative: it pays at once)
    steady_saving_usd: Optional[float]   # saving of one later warm turn
    break_even_turns: Optional[int]  # first turn count with a positive cumulative saving, None if never
    horizon_turns: Optional[int]     # the caller's expected remaining turns, if any
    net_usd: Optional[float]         # cumulative saving at the horizon (negative: a loss)
    ratio: Optional[float]           # cost staying over cost switching at the horizon, penalty included
    cache_blind_ratio: Optional[float]   # the spec's trigger as written: list in/out rates, no cache term
    crosses_long_context: bool       # either model's call changes price sheet within the horizon
    reasoning_dropped: Optional[bool]    # the target cannot read the current model's thinking blocks


# Provider table "Which model switches keep the reasoning" (preserved-thinking page, read 2026-12-21):
# the models whose thinking blocks each model reads. A fact about the provider, so it can drift; an id not in
# the table yields None (unknown), never a guess.
_READS = {    # key: the model moved TO; value: the models whose blocks it reads
    "claude-fable-5-2": {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-sonnet-5-5",
                         "claude-haiku-5-5"},
    "claude-fable-5-1": {"claude-fable-5-1", "claude-opus-5-5"},
    "claude-opus-5-5": {"claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"},
    "claude-sonnet-5-5": {"claude-sonnet-5-5", "claude-haiku-5-5"},
    "claude-haiku-5-5": {"claude-haiku-5-5"},
}
_KNOWN = frozenset(_READS)


def _canon(model_id: Any) -> str:
    try:
        entry = pricing.resolve_model(model_id)
        return str(entry["id"]) if entry else ""
    except Exception:
        return ""


def reasoning_readable(frm: str, to: str) -> Optional[bool]:
    """Whether `to` reads the thinking blocks `frm` produced (True), drops them (False) or the pair is not in
    the table (None). A dropped block is not billed and causes no error: the answer just loses that reasoning."""
    f, t = _canon(frm), _canon(to)
    if f in _KNOWN and t in _KNOWN:
        return f in _READS[t]
    return None


def cache_blind_ratio(model_a: str, model_b: str, s: Shape, rates_fn: RatesFn = catalog_rates) -> Optional[float]:
    """The spec's trigger as written, and what `router._unit_cost` also does: the same turn at list input and
    output rates with no cache term. It does not depend on how much of the input is cached."""
    ra, rb = rates_fn(model_a, s.total_in), rates_fn(model_b, s.total_in)
    if ra is None or rb is None:
        return None
    cb = s.total_in * rb["in"] + s.out * rb["out"]
    return None if cb <= 0 else (s.total_in * ra["in"] + s.out * ra["out"]) / cb


def ttl_for(prev: Shape) -> float:
    """The cache lifetime the last call's writes carry: 1 hour only when it wrote nothing at 5 minutes."""
    return TTL_1H_S if prev.new1 > 0 and prev.new5 == 0 else TTL_5M_S


def analyse(current: str, target: str, usage: Any, *, gap_s: Optional[float] = None,
            horizon: Optional[int] = None, growth: Optional[float] = None, out_mult: float = 1.0,
            rates_fn: RatesFn = catalog_rates) -> Optional[Economics]:
    """Price switching `current` to `target` from the NEXT call on, given the last call's usage (a Shape or an
    Anthropic usage mapping). None when either model is unpriced or the usage carries no input."""
    prev = usage if isinstance(usage, Shape) else shape_from_usage(usage)
    if prev is None:
        return None
    cold = gap_s is not None and gap_s > ttl_for(prev)
    nxt = next_shape(prev, growth)
    bound = max(MAX_TURNS, int(horizon or 0))
    acc = cur_tot = tgt_tot = 0.0
    penalty = steady = None
    be = net = ratio = None
    for t in range(bound):
        sh = nxt if t == 0 else advance(nxt, t, nxt.new5)
        c = turn_cost(current, sh, rates_fn, rewrite=cold and t == 0)
        g = turn_cost(target, sh, rates_fn, rewrite=t == 0, out_mult=out_mult)
        if c is None or g is None:
            return None
        acc, cur_tot, tgt_tot = acc + c - g, cur_tot + c, tgt_tot + g
        if t == 0:
            penalty = g - c
        elif t == 1:
            steady = c - g
        if be is None and acc > _EPS:
            be = t + 1
        if horizon is not None and t + 1 == horizon:
            net, ratio = acc, (cur_tot / tgt_tot if tgt_tot > 0 else None)
        if be is not None and (horizon is None or t + 1 >= horizon):
            break
    far = advance(nxt, max(0, (horizon or 30) - 1), nxt.new5)
    sheets = {(m, rates_fn(m, s.total_in)["in"]) for m in (current, target) for s in (nxt, far)}
    return Economics(current, target, cold, nxt.total_in, penalty, steady, be, horizon, net, ratio,
                     cache_blind_ratio(current, target, prev, rates_fn), len(sheets) > 2,
                     None if reasoning_readable(current, target) is None else not reasoning_readable(current, target))


@dataclass
class Recommendation:
    """Advice about the NEXT request of one keyed conversation. `applied` is always False: nothing here
    changes a request, a model or a router decision."""
    action: str                        # "switch" or "stay"
    reason: str                        # "switch", or "skip:<why>"
    target: Optional[str] = None
    economics: Optional[Economics] = None
    candidates: list = field(default_factory=list)
    applied: bool = False

    def detail(self) -> dict:
        """Ids, counts and dollars only: never prompt text, a header or a session id."""
        def r6(v):
            return round(v, 6) if isinstance(v, float) else v
        d = {"action": self.action, "target": self.target, "basis": BASIS, "est_basis": BASIS_TEXT,
             "candidates": [{k: r6(v) for k, v in row.items()} for row in self.candidates]}
        if self.economics is not None:
            d["economics"] = {k: r6(v) for k, v in asdict(self.economics).items()}
        return d


def default_targets(current: str) -> list:
    """Models one or two tiers below `current` in its own family, nearest first, from the catalog's own
    tier to model answer (`pricing.representative_for`), never hand-picked ids."""
    fam, tier = pricing.detect_family(current), pricing.model_tier(current)
    if not fam or tier not in pricing.TIERS:
        return []
    out = []
    for t in pricing.TIERS[:pricing.rank(tier)][::-1]:
        rep = pricing.representative_for(fam, t)
        if rep and _canon(rep) and _canon(rep) != _canon(current):
            out.append(rep)
    return out


def _evidence(fn: Optional[Evidence], cls: str, model: str) -> Optional[bool]:
    """The injected evidence, accepted only as a real bool. A fault, a missing callable and any other value
    are None (unknown), and unknown never recommends a switch."""
    if fn is None:
        return None
    try:
        v = fn(cls, model)
    except Exception:
        return None
    return v if isinstance(v, bool) else None


def recommend(*, current_model: str, usage: Any, gap_s: Optional[float] = None, task_class: str = tc.DEFAULT,
              session_key: str = "", expected_turns: Optional[int] = None, evidence: Optional[Evidence] = None,
              mid_tool_loop: bool = False, targets: Optional[list] = None, multiple: float = DEFAULT_MULTIPLE,
              min_net_usd: float = 0.0, out_mult: float = 1.0, growth: Optional[float] = None,
              rates_fn: RatesFn = catalog_rates) -> Recommendation:
    """Whether to advise a cheaper model for the rest of this conversation. Inputs are numbers and ids: the
    last call's provider-reported usage, the seconds since it, the task class, a session key, the model, and
    the caller's expected remaining turns. A switch needs ALL of: a session key, a turn that is not mid tool
    loop, an eligible task class, positive evidence for that (class, target), a stated horizon, and a
    cache-correct cost over that horizon, switch penalty included, with staying cost / switching cost at
    least `multiple` and a net saving above `min_net_usd`."""
    def stay(why: str, **kw) -> Recommendation:
        return Recommendation("stay", "skip:" + why, **kw)

    if not session_key:
        return stay("no_session_key")
    if mid_tool_loop:
        return stay("mid_tool_loop")
    if task_class in tc.CRITICAL:
        return stay("critical_class")
    if task_class not in ELIGIBLE_CLASSES:
        return stay("unclassified_class")
    if not _canon(current_model):
        return stay("unpriced_model")
    cands = [t for t in (default_targets(current_model) if targets is None else list(targets))
             if _canon(t) and _canon(t) != _canon(current_model)]
    if not cands:
        return stay("no_cheaper_target")
    horizon = expected_turns if isinstance(expected_turns, int) and expected_turns >= 1 else None
    rows, first, best = [], None, None
    for tgt in cands:
        eco = analyse(current_model, tgt, usage, gap_s=gap_s, horizon=horizon, growth=growth,
                      out_mult=out_mult, rates_fn=rates_fn)
        ev = _evidence(evidence, task_class, tgt)
        rows.append({"target": tgt, "priced": eco is not None, "evidence": ev,
                     "break_even_turns": None if eco is None else eco.break_even_turns,
                     "net_usd": None if eco is None else eco.net_usd,
                     "ratio": None if eco is None else eco.ratio})
        if eco is None:
            continue
        first = first or (tgt, eco)
        if (ev is True and eco.net_usd is not None and eco.ratio is not None and eco.ratio >= multiple
                and eco.net_usd > min_net_usd and (best is None or eco.net_usd > best[1].net_usd)):
            best = (tgt, eco)
    if best is not None:
        return Recommendation("switch", "switch", best[0], best[1], rows)
    evs = [r["evidence"] for r in rows if r["priced"]]
    if not evs:
        return stay("bad_usage_or_unpriced_target", candidates=rows)
    if True not in evs:
        return stay("recorded_failure" if False in evs else "no_evidence", target=first[0], economics=first[1],
                    candidates=rows)
    return stay("no_horizon" if horizon is None else "not_worth_it", target=first[0], economics=first[1],
                candidates=rows)


def resolve_mode(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """off, shadow or on for this layer, fail-closed, the same rules as `layer_kit.layer_mode`. It reads the
    layer_kit names for the switches instead of calling `layer_mode`, because `model_switch` is not in
    `layer_kit.LAYERS` until the registration commit; the two agree once it is (tested)."""
    if LAYER in lk.LAYERS:
        return lk.layer_mode(LAYER, headers, env)
    if env is None:
        try:
            import features
            env = features.effective_env()
        except Exception:
            env = os.environ
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in ("1", "true", "yes", "on"):
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


def shadow(*, mode: str, sink: Any = None, session: str = "", **kw) -> Optional[Recommendation]:
    """Compute one recommendation and RECORD it. `off` computes nothing. `shadow` and `on` both only record:
    this module changes nothing, so `on` is the same advice handed to a consumer. Never raises; a fault is
    counted in `STATS["faults"]` and returns None, so the caller serves its own request unchanged."""
    if mode not in ("shadow", "on"):
        return None
    try:
        with lk.timed() as timer:
            rec = recommend(session_key=kw.pop("session_key", session), **kw)
        action = ("recommend:" + str(rec.target)) if rec.action == "switch" else rec.reason
        lk.emit(sink, lk.LayerEvent(layer=LAYER, mode=mode, action=action, applied=False, session=session,
                                    reason=rec.reason, est_tokens_avoided=None, est_basis=None, observed=None,
                                    overhead_ms=timer.ms, detail=rec.detail()))
        return rec
    except Exception:
        with _LOCK:
            STATS["faults"] += 1
        return None
