"""Layer: adaptive temperature (fragment-set spec section 3), SHADOW-FIRST and WRITE-GATED.

WHAT THE SPEC ASKED FOR, AND WHAT THE PROVIDER'S DOCS SAY (read 2026-12-21, not recalled)
-----------------------------------------------------------------------------------------
The spec lowers `temperature` by 0.3 for "deterministic" requests so completions come out
shorter. platform.claude.com ("Thinking configuration", section "Sampling parameters") says:

  API version 2026-10-21, all models                 temperature: None  (a 400 even at the default)
  2023-06-01, Claude 4.7 and later, Mythos Preview   temperature: only 1
  2023-06-01, Opus 4.6, Sonnet 4.6, Opus 4.5, Haiku 4.5, WITH thinking     only 1
  2023-06-01, those four, WITHOUT thinking           0 to 1

"Any other value returns a 400 error", and `temperature` with `top_p` is a 400 on every model.
So the only requests a lowered value can legally reach are the four older models, thinking off,
on API version 2023-06-01. Every other model in the catalog is not in that table: unverified, so
this layer treats it as unsupported. The docs describe no link between temperature and output
LENGTH; the lever they name for cost is `effort`. The effect on billed output is therefore
unmeasured, and `tokens_avoided` stays None (never an estimate) until the groups below say more.

WHAT THIS MODULE DOES
---------------------
`plan_temp` classifies and decides; it never raises. `pre_forward` records what the layer WOULD
do. Even in `on` it writes `temperature` only when the caller passes `allow_write=True`, which
nothing does today: a wrong write is a 400 for the caller, and no saving has been shown.
Measurement is the shape `output_budget` uses: provider-reported output tokens per group (`on`
= temperature written, `shadow` = the control) and task class, compared by `compare_groups`.

DEFAULTS RECORDED FOR THE OWNER (docs/infra-savings/2026-12-21-fragment-set-temp-adapt.md)
    caller's own `temperature` always wins; nothing is injected when none was sent but the target
    is the provider default less 0.3 (1.0 - 0.3 = 0.7), never below 0.0; code_fix and code_gen
    are left alone (`CRITICAL`), the same stance as every other layer, and `summarize` says how
    many requests that stance withholds.

NOT IN THE KEY: the prompt-cache invalidation table lists tools, system, tool_choice, images,
speed, thinking and effort. `temperature` is not listed, and the whole page has no mention of it.
That is absence from a page I read, not a measurement on the wire.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Mapping, Optional

import layer_kit as lk
import task_class as tc

LAYER = "temp_adapt"
PROVIDER_DEFAULT = 1.0            # docs: a request that omits `temperature` samples at 1.0
REDUCTION = 0.3                   # spec 3.2
MIN_TEMPERATURE = 0.0             # spec 3.3: never lower than 0.0
ALLOWED_API_VERSION = "2023-06-01"
MIN_GROUP = 30                    # calls per group before a difference is reported

# The four models the docs' sampling table lists as accepting 0..1 without thinking. A dated id
# (claude-haiku-4-5-20251001) matches; anything else, including Sonnet 4.5 and Opus 4.1 which
# the catalog prices but the table does not list, is unverified and therefore unsupported.
_MODEL_OK = re.compile(r"^claude-(opus-4-6|sonnet-4-6|opus-4-5|haiku-4-5)(-\d{8})?$")
# Bound the work, as task_class does: the instruction is almost always at one end of the turn.
_HEAD = 4000
_TAIL = 2000
_SIGNALS = (
    ("json_schema", re.compile(
        r"json[ -]?schema|\"\$schema\"|\b(?:respond|reply|answer|output|return)\b[^.\n]{0,24}\bjson\b",
        re.I)),
    ("exact", re.compile(
        r"\b(?:exact(?:ly)?|verbatim|word[- ]for[- ]word|character[- ]for[- ]character|"
        r"deterministic(?:ally)?)\b", re.I)),
)


def deterministic_signals(body: Any) -> tuple:
    """Which of the spec's three cues the request shows: a code fence, a JSON-schema ask or an
    explicit "exact" word in the last user turn, or a structured `output_config.format`. A report
    of cues, not a verdict. The task class itself comes from `task_class`, shared with `budget`
    and `max_tokens_adapt`; this adds only the cue list, which neither of them has."""
    try:
        text = lk.last_user_text(body)
        if len(text) > _HEAD + _TAIL:
            text = text[:_HEAD] + "\n" + text[-_TAIL:]
        found = ["code_fence"] if "```" in text else []
        found += [name for name, rgx in _SIGNALS if rgx.search(text)]
        oc = body.get("output_config")
        if isinstance(oc, dict) and isinstance(oc.get("format"), dict):
            found.append("output_format")
        return tuple(found)
    except Exception:
        return ()


def target_temperature() -> float:
    """The value the spec would send for a request that sent none: the provider default less
    the reduction, floored at 0.0. There is no "original" to restore on a stateless request."""
    return round(max(MIN_TEMPERATURE, PROVIDER_DEFAULT - REDUCTION), 3)
@dataclass(frozen=True)
class TempPlan:
    apply: bool
    reason: str                       # "ok" or the skip reason
    task_class: str = tc.DEFAULT
    signals: tuple = ()
    target: Optional[float] = None
    class_confidence: float = 0.0
    critical_withheld: bool = False   # deterministic, but held back only by the critical stance


def plan_temp(body: Any, *, provider: str = "anthropic", headers: Any = None,
              allow_critical: bool = False) -> TempPlan:
    """Decide, never write. Every skip names its reason; the order is cheapest check first."""
    if provider != "anthropic":
        return TempPlan(False, "provider")
    if not lk.is_anthropic_messages(body):
        return TempPlan(False, "shape")
    if lk.last_user_index(body) is None:
        return TempPlan(False, "no_user_turn")
    if (lk.header(headers, "anthropic-version") or "").strip() != ALLOWED_API_VERSION:
        return TempPlan(False, "api_version")        # 2026-10-21 and later: a 400 on every model
    if not _MODEL_OK.match(body["model"].strip()):
        return TempPlan(False, "model_unsupported")  # 4.7+ accept only 1; the rest are unverified
    if lk.has_thinking(body):
        return TempPlan(False, "thinking_on")        # with thinking only 1 is accepted
    if "temperature" in body:
        return TempPlan(False, "caller_temperature")  # the caller's own value always wins
    if "top_p" in body:
        return TempPlan(False, "top_p_present")      # both together is a 400 on every model
    signals = deterministic_signals(body)
    cls = tc.classify(body)
    if not signals:
        return TempPlan(False, "not_deterministic", cls.name, (), None, cls.confidence)
    target = target_temperature()
    if cls.name in tc.CRITICAL and not allow_critical:
        return TempPlan(False, "critical_class", cls.name, signals, target, cls.confidence, True)
    return TempPlan(True, "ok", cls.name, signals, target, cls.confidence)


def apply_temp(body: dict, plan: TempPlan) -> dict:
    """A new top-level dict with `temperature` set. `messages`, `system` and `tools` are the same
    objects, so the cached prefix is untouched. The caller's own value is never overwritten."""
    if not plan.apply or plan.target is None or "temperature" in body:
        return body
    out = dict(body)
    out["temperature"] = plan.target
    return out
def mode_for(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """off | shadow | on, fail-closed. Delegates to `layer_kit.layer_mode` once the name is in
    `lk.LAYERS`; until then it applies the same three rules itself (global disable, the
    `x-cheaper-layers-off` header, `CHEAPER_LAYER_TEMP_ADAPT`) and the Features overlay is not read."""
    if LAYER in lk.LAYERS:
        return lk.layer_mode(LAYER, headers, env)
    env = os.environ if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in ("1", "true", "yes", "on"):
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None:
        names = {p.strip().lower() for p in kill.split(",") if p.strip()}
        if names & {"all", "1", "true", "yes", LAYER}:
            return "off"
    raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


@dataclass
class TempCtx:
    mode: str
    plan: TempPlan
    session: str
    applied: bool


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None,
                mode: Optional[str] = None, allow_write: bool = False,
                allow_critical: bool = False) -> tuple:
    """Returns (body, ctx). ctx is None when the layer is off. `temperature` is written only in
    `on` AND with `allow_write=True`; otherwise `on` behaves as `shadow`. Never raises."""
    mode = mode_for(headers, env) if mode is None else mode
    if mode not in ("shadow", "on"):
        return body, None
    with lk.timed() as t:
        try:
            plan = plan_temp(body, provider=provider, headers=headers, allow_critical=allow_critical)
            write = mode == "on" and plan.apply and allow_write
            new_body = apply_temp(body, plan) if write else body
        except Exception as exc:              # a layer fault must never reach the request
            plan = TempPlan(False, "error:" + type(exc).__name__)
            new_body = body
    applied = new_body is not body
    held = plan.apply and mode == "on" and not allow_write
    action = "apply" if applied else ("shadow" if plan.apply else "skip:" + plan.reason)
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason="write_disabled" if held else plan.reason,
        overhead_ms=t.ms,
        detail={"task_class": plan.task_class, "signals": list(plan.signals), "target": plan.target,
                "class_confidence": plan.class_confidence, "critical_withheld": plan.critical_withheld,
                "write_enabled": bool(allow_write)}))
    return new_body, TempCtx(mode, plan, session, applied)
def post_usage(ctx: Optional[TempCtx], usage: Optional[Mapping[str, Any]], *,
               stop_reason: Optional[str] = None, sink: Any = None) -> None:
    """Record the provider-reported output tokens of a call this layer would have changed
    (plan.apply), in `on` and in `shadow`, so the two groups are comparable. No saving is
    computed here: `est_tokens_avoided` stays None, because the counterfactual does not exist."""
    if ctx is None or not ctx.plan.apply:
        return
    out = None
    if isinstance(usage, Mapping):
        v = usage.get("output_tokens")
        out = v if isinstance(v, int) and not isinstance(v, bool) else None
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
        observed={"output_tokens": out, "stop_reason": stop_reason},
        detail={"task_class": ctx.plan.task_class, "target": ctx.plan.target,
                "applied": ctx.applied}))


def compare_groups(events: list, min_group: int = MIN_GROUP) -> dict:
    """Per task class: calls (`n_*`), the sum and the mean of provider-reported output tokens
    for the written (`on`) and unwritten (`shadow`) groups. `delta_mean_out` stays None until
    both groups have `min_group` measured calls. It is a population difference between two
    periods, not a per-request saving, and it is confounded by whatever else changed between them."""
    groups: dict = {}
    for e in events:
        if e.layer != LAYER or e.action != "observe":
            continue
        out = (e.observed or {}).get("output_tokens")
        if not isinstance(out, int) or isinstance(out, bool):
            continue
        g = groups.setdefault(e.detail.get("task_class", tc.DEFAULT), {"on": [], "shadow": []})
        g["on" if e.detail.get("applied") else "shadow"].append(out)
    result = {}
    for cls, g in groups.items():
        on, sh = g["on"], g["shadow"]
        mean_on = sum(on) / len(on) if on else None
        mean_sh = sum(sh) / len(sh) if sh else None
        ok = len(on) >= min_group and len(sh) >= min_group
        result[cls] = {"n_on": len(on), "out_sum_on": sum(on), "n_shadow": len(sh),
                       "out_sum_shadow": sum(sh), "mean_out_on": mean_on, "mean_out_shadow": mean_sh,
                       "delta_mean_out": (mean_on - mean_sh) if ok else None}
    return result


def summarize(events: list, min_group: int = MIN_GROUP) -> dict:
    """The shadow counters: decisions, skip reasons, would-apply by class, how many requests
    the critical-class stance withholds, and the group comparison. Counts only, no text."""
    skips: dict = {}
    would: dict = {}
    withheld = decisions = 0
    for e in events:
        if e.layer != LAYER or e.action == "observe":
            continue
        decisions += 1
        if e.detail.get("critical_withheld"):
            withheld += 1
        if e.action.startswith("skip:"):
            skips[e.action[5:]] = skips.get(e.action[5:], 0) + 1
        else:
            cls = e.detail.get("task_class", tc.DEFAULT)
            would[cls] = would.get(cls, 0) + 1
    return {"decisions": decisions, "would_apply_by_class": would, "skips": skips,
            "critical_withheld": withheld, "compare": compare_groups(events, min_group)}
