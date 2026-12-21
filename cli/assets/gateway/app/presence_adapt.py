"""presence_adapt: an inert, advisory planner for a presence-penalty bump (setnorm batch, layer 3).

Feasibility, evidence and the holdout design: docs/infra-savings/2026-12-21-setnorm-set-presence-adapt.md.
The Anthropic Messages API has no such field, most compat families reject or ignore a changed value, the
provider's own wording points the opposite way from the spec, and no off-topic label exists. So this module
PLANS and COUNTS; it never writes `presence_penalty` unless a caller passes `allow_write=True` (nothing does),
its allow list is EMPTY, and it is neither wired nor registered in `layer_kit.LAYERS`.

  * Default deny: only a (family, served model) pair on `ALLOWED`, with its provider default, qualifies.
  * A caller's own value (any value, null included) is never touched unless `raise_callers_value` is set.
  * Critical classes and the `default` class are left alone; a class qualifies only if the operator's `rates`
    table says so. No rate is invented here.
  * Every write needs a holdout draw, so every treated call has a control with the same eligibility.
  * `tokens_avoided` is never estimated: `compare` returns it only for a proven, two-sided win.
  * Counts and sums only: no prompt text, no key, no hash of text. Never raises.
"""

from __future__ import annotations

import hashlib
import math
import os
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk
import task_class as tc

LAYER = "presence_adapt"
FIELD = "presence_penalty"
STEP = 0.15                   # spec 3.2: the default increase
CAP = 1.0                     # spec 3.3: never raised above this
RATE_THRESHOLD = 0.25         # PLACEHOLDER for "high": no data behind it, the owner's to set
MIN_CLASS_N = 200             # PLACEHOLDER: observations a class rate must rest on
TREAT_PERMILLE = 500          # share of eligible conversations drawn into the treat arm
MIN_GROUP = 1000              # calls per arm before `compare` reports anything
GUARD_MARGIN = 0.02           # tolerated rise in the re-ask rate (two points)
Z_TWO = 1.959964              # two-sided 95%
Z_ONE = 1.644854              # one-sided 95%
# (family, served model) -> that model's provider default for `presence_penalty`. EMPTY on purpose: a
# write is allowed only after a live probe shows the served model accepts a non-default value.
ALLOWED: dict = {}
_TRUTHY = ("1", "true", "yes", "on")


def mode_for(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """'off', 'shadow' or 'on'. A typo, an unknown value or any fault is 'off'. Same switches as layer_kit."""
    try:
        env = os.environ if env is None else env
        if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in _TRUTHY:
            return "off"
        kill = lk.header(headers, lk.KILL_HEADER)
        if kill is not None:
            names = {p.strip().lower() for p in kill.split(",") if p.strip()}
            if names & {"all", "1", "true", "yes", LAYER}:
                return "off"
        raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
        return raw if raw in lk.MODES else "off"
    except Exception:
        return "off"


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _provider_default(allowed: Any, family: Any, model: Any) -> Optional[float]:
    """The allow-listed provider default for this served model, or None (not allowed, or a bad entry)."""
    try:
        v = allowed.get((family, model))
    except Exception:
        return None
    return float(v) if _num(v) and -2.0 <= v <= 2.0 else None


def class_flagged(rates: Any, name: str, *, threshold: float = RATE_THRESHOLD,
                  min_n: int = MIN_CLASS_N) -> bool:
    """True when the operator's table says this class drifts: `rates[name] = (rate, n)`, n and rate high enough."""
    try:
        rate, n = rates[name]
    except Exception:
        return False
    return _num(rate) and _num(n) and 0.0 <= rate <= 1.0 and n >= min_n and rate >= threshold


def arm_for(key: Any, salt: Any = "", treat_permille: int = TREAT_PERMILLE) -> str:
    """'treat' or 'control', a pure function of (salt, key): a conversation keeps its arm for life."""
    h = hashlib.sha256((str(salt) + "|" + str(key)).encode("utf-8", "replace")).digest()
    cut = max(0, min(1000, int(treat_permille))) * 10
    return "treat" if int.from_bytes(h[:8], "big") % 10000 < cut else "control"


@dataclass(frozen=True)
class PresencePlan:
    apply: bool                       # True only for an eligible request drawn into the treat arm
    reason: str
    task_class: str = "default"
    base: Optional[float] = None      # the value the bump starts from (provider default or caller's)
    target: Optional[float] = None
    arm: str = "none"                 # treat | control | unassigned | none
    eligible: bool = False            # passed every stand-down before the holdout draw


def plan_presence(body: Any, *, family: Any, served_model: Any, tier: Any, rates: Any = None,
                  allowed: Any = None, unit_key: Any = None, salt: Any = "",
                  treat_permille: int = TREAT_PERMILLE, raise_callers_value: bool = False) -> PresencePlan:
    """Decide, never write. Every stand-down has its own reason; the holdout draw is the last step."""
    try:
        if not isinstance(body, dict) or not isinstance(body.get("messages"), list):
            return PresencePlan(False, "no_messages")
        if tier is None:
            return PresencePlan(False, "passthrough")
        cls = tc.classify(body).name
        default = _provider_default(ALLOWED if allowed is None else allowed, family, served_model)
        if default is None:
            return PresencePlan(False, "not_allowed", cls)
        base = default
        if FIELD in body:
            v = body[FIELD]
            if not raise_callers_value or not _num(v) or not 0.0 <= v < CAP:
                return PresencePlan(False, "caller_value", cls)
            base = float(v)
        if cls in tc.CRITICAL:
            return PresencePlan(False, "critical_class", cls)
        if cls == tc.DEFAULT:
            return PresencePlan(False, "default_class", cls)
        if not class_flagged(rates or {}, cls):
            return PresencePlan(False, "class_not_flagged", cls)
        target = round(min(base + STEP, CAP), 2)
        if target <= base:
            return PresencePlan(False, "at_cap", cls, base)
        if unit_key is None:
            return PresencePlan(False, "no_holdout_key", cls, base, target, "unassigned", True)
        arm = arm_for(unit_key, salt, treat_permille)
        return PresencePlan(arm == "treat", "treat" if arm == "treat" else "holdout_control",
                            cls, base, target, arm, True)
    except Exception as exc:       # a planner fault must never reach the request
        return PresencePlan(False, "error:" + type(exc).__name__)


def apply_presence(body: Any, plan: PresencePlan) -> Any:
    """A shallow copy with the one field set, or the caller's own object when the plan says no."""
    if not isinstance(body, dict) or not plan.apply or plan.target is None:
        return body
    out = dict(body)
    out[FIELD] = plan.target
    return out


@dataclass
class PresenceCtx:
    mode: str
    plan: PresencePlan
    session: str
    applied: bool


def pre_forward(body: Any, *, family: Any, served_model: Any, tier: Any, headers: Any = None,
                session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                rates: Any = None, allowed: Any = None, unit_key: Any = None, salt: Any = "",
                treat_permille: int = TREAT_PERMILLE, raise_callers_value: bool = False,
                allow_write: bool = False) -> tuple:
    """Returns (body, ctx). ctx is None when off: nothing was read and nothing recorded. The body changes
    only in `on`, when the plan says treat, and when the caller passes `allow_write=True`."""
    mode = mode_for(headers, env)
    if mode == "off":
        return body, None
    with lk.timed() as t:
        try:
            plan = plan_presence(body, family=family, served_model=served_model, tier=tier,
                                 rates=rates, allowed=allowed, unit_key=unit_key, salt=salt,
                                 treat_permille=treat_permille, raise_callers_value=raise_callers_value)
            new_body = apply_presence(body, plan) if (mode == "on" and allow_write) else body
        except Exception as exc:
            plan, new_body = PresencePlan(False, "error:" + type(exc).__name__), body
    applied = new_body is not body
    action = "apply" if applied else ("shadow" if plan.apply else "skip:" + plan.reason)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=plan.reason, overhead_ms=t.ms,
        detail={"task_class": plan.task_class, "arm": plan.arm, "eligible": plan.eligible,
                "base": plan.base, "target": plan.target, "write_enabled": bool(allow_write)}))
    return new_body, PresenceCtx(mode, plan, session, applied)


def post_usage(ctx: Optional[PresenceCtx], usage: Any, *, sink: Any = None) -> None:
    """Record the provider-reported output tokens of every ELIGIBLE, drawn call, in both arms."""
    if ctx is None or not ctx.plan.eligible or ctx.plan.arm not in ("treat", "control"):
        return
    out = usage.get("output_tokens") if isinstance(usage, Mapping) else None
    out = out if isinstance(out, int) and not isinstance(out, bool) and out >= 0 else None
    group = "treat" if ctx.applied else ("control" if ctx.plan.arm == "control" else "shadow_treat")
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
        observed={"output_tokens": out},
        detail={"task_class": ctx.plan.task_class, "arm": ctx.plan.arm, "group": group}))


class CountSink:
    """Bumps a `layers.Counters`-shaped object (`bump(key, n)`): one count per action, and per group and
    class the n, sum and sum of squares of output tokens. Counts only; a fault is swallowed."""

    def __init__(self, counters: Any) -> None:
        self.counters = counters

    def record(self, ev: Any) -> None:
        try:
            if ev.layer != LAYER:
                return
            self.counters.bump(f"{LAYER}.{ev.action}")
            out = (ev.observed or {}).get("output_tokens")
            if ev.action == "observe" and isinstance(out, int) and not isinstance(out, bool) and out >= 0:
                key = f"{ev.detail.get('group')}.{ev.detail.get('task_class', 'default')}"
                self.counters.bump(f"{LAYER}.out_n.{key}")
                self.counters.bump(f"{LAYER}.out_sum.{key}", out)
                self.counters.bump(f"{LAYER}.out_sumsq.{key}", out * out)
        except Exception:
            pass


def _cell(snap: Mapping[str, int], group: str, cls: str) -> tuple:
    k = f"{group}.{cls}"
    return (int(snap.get(f"{LAYER}.out_n.{k}", 0)), int(snap.get(f"{LAYER}.out_sum.{k}", 0)),
            int(snap.get(f"{LAYER}.out_sumsq.{k}", 0)))


def _mean_var(n: int, s: int, q: int) -> tuple:
    mean = s / n
    return mean, max(q / n - mean * mean, 0.0) * n / (n - 1)       # unbiased sample variance


def compare(snap: Mapping[str, int], task_class: str, *, treated: str = "treat", control: str = "control",
            min_n: int = MIN_GROUP, design_effect: float = 1.0, quality_ok: Optional[bool] = None) -> dict:
    """The holdout's decision rule. `tokens_avoided` is the interval's CONSERVATIVE edge times the treated
    calls, and only for a two-sided 95% win with a passed guardrail; a proven rise goes to `tokens_spent`;
    everything else is unknown (None). `treated="shadow_treat"` is the A/A check: it should show no difference."""
    out: dict = {"task_class": task_class, "n_treat": 0, "n_control": 0, "diff": None, "ci_low": None,
                 "ci_high": None, "tokens_avoided": None, "tokens_spent": None, "reason": "error"}
    try:
        (nt, st, qt), (nc, sc, qc) = _cell(snap, treated, task_class), _cell(snap, control, task_class)
        out.update(n_treat=nt, n_control=nc)
        if nt < max(min_n, 2) or nc < max(min_n, 2):
            out["reason"] = "insufficient_n"
            return out
        (mt, vt), (mc, vc) = _mean_var(nt, st, qt), _mean_var(nc, sc, qc)
        se = math.sqrt(max(design_effect, 1.0) * (vt / nt + vc / nc))
        if se <= 0.0:
            out["reason"] = "no_variance"
            return out
        diff = mt - mc
        lo, hi = diff - Z_TWO * se, diff + Z_TWO * se
        out.update(diff=diff, ci_low=lo, ci_high=hi)
        if hi < 0.0:
            out["reason"] = "saving_proven" if quality_ok is True else "guardrail_unproven"
            if quality_ok is True:
                out["tokens_avoided"] = int(math.floor(-hi * nt))
        elif lo > 0.0:
            out["tokens_spent"], out["reason"] = int(math.floor(lo * nt)), "net_loss"
        else:
            out["reason"] = "no_difference_shown"
    except Exception:
        pass
    return out


def harm_upper(k_treat: int, n_treat: int, k_control: int, n_control: int, z: float = Z_ONE) -> Optional[float]:
    """One-sided upper bound of rate(treat) - rate(control) (Wald; fine at the sizes the design asks for).
    None below 100 calls an arm. The guardrail passes when it is under `GUARD_MARGIN`."""
    try:
        if min(n_treat, n_control) < 100 or not (0 <= k_treat <= n_treat and 0 <= k_control <= n_control):
            return None
        pt, pc = k_treat / n_treat, k_control / n_control
        return (pt - pc) + z * math.sqrt(pt * (1 - pt) / n_treat + pc * (1 - pc) / n_control)
    except Exception:
        return None
