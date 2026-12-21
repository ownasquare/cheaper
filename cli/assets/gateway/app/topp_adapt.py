"""Layer: adaptive top-p (multi-line spec section 3), SHADOW-ONLY and WRITE-GATED.

The spec lowers `top_p` by 0.15 (never below 0.5) for "deterministic" requests. The provider's docs
(platform.claude.com, "Thinking configuration", section "Sampling parameters"; read 2026-12-21) allow that
write in one corner only: Opus 4.6, Sonnet 4.6, Opus 4.5 or Haiku 4.5, thinking off, API version
2023-06-01, no `temperature` in the request. Everywhere else it is a 400 or pinned (4.7 and later: only
0.99; API 2026-10-21: removed; with thinking: 0.95 to 1; with `temperature`: a 400). The gateway's own tier
models resolve to the 5.5 family, outside that corner. Nothing in the docs ties `top_p` to output length.
So this module PLANS and RECORDS; it writes `top_p` only when a caller passes `allow_write=True`, which
nothing does. Findings, boundary and the owner decision: docs/infra-savings/2026-12-21-multiline-set-topp-adapt.md.

The deterministic-request classifier is `deterministic_cues`, a small pure function written once from the
fragment spec's own cues (section 3.2). The planner takes it as a parameter so `temp_adapt`'s function
can replace it without a test changing. Not registered in `layer_kit.LAYERS` and not called by `apply_more`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import task_class as tc

LAYER = "topp_adapt"
PROVIDER_DEFAULT = 0.99      # release notes: the default moved from 0.999 to 0.99 (snippet; page not opened)
REDUCTION = 0.15             # spec 3.2
MIN_TOP_P = 0.5              # spec 3.3
ALLOWED_API_VERSION = "2023-06-01"
# The four models the docs' sampling table lists as taking 0..1 without thinking. A dated id matches;
# every other model (Sonnet 4.5, the 4.7+ line, the 5.x line, a non-Claude name) is unsupported.
_MODEL_OK = re.compile(r"^claude-(opus-4-6|sonnet-4-6|opus-4-5|haiku-4-5)(-\d{8})?$")
_HEAD, _TAIL = 4000, 2000    # bound the text read, as task_class does
_CUES = (
    ("json_schema", re.compile(
        r"json[ -]?schema|\"\$schema\"|\b(?:respond|reply|answer|output|return)\b[^.\n]{0,24}\bjson\b", re.I)),
    ("exact", re.compile(
        r"\b(?:exact(?:ly)?|verbatim|word[- ]for[- ]word|character[- ]for[- ]character|"
        r"deterministic(?:ally)?)\b", re.I)),
)


def deterministic_cues(body: Any) -> tuple:
    """The cues a request shows: a code fence, a JSON-schema ask or an explicit "exact" word in the last
    user turn, or a structured `output_config.format`. A report of cues, never a verdict. Never raises."""
    try:
        text = lk.last_user_text(body)
        if len(text) > _HEAD + _TAIL:
            text = text[:_HEAD] + "\n" + text[-_TAIL:]
        found = ["code_fence"] if "```" in text else []
        found += [name for name, rgx in _CUES if rgx.search(text)]
        oc = body.get("output_config")
        if isinstance(oc, dict) and isinstance(oc.get("format"), dict):
            found.append("output_format")
        return tuple(found)
    except Exception:
        return ()


def target_top_p() -> float:
    """The value the spec would send when the caller sent none: default less the reduction, floored."""
    return round(max(MIN_TOP_P, PROVIDER_DEFAULT - REDUCTION), 3)


@dataclass(frozen=True)
class ToppPlan:
    apply: bool
    reason: str                       # "ok" or the stand-down reason
    task_class: str = tc.DEFAULT
    cues: tuple = ()
    target: Optional[float] = None
    critical_withheld: bool = False   # deterministic, held back only by the critical-class stance


def plan_topp(body: Any, *, provider: str = "anthropic", headers: Any = None,
              cues_fn: Callable[[Any], tuple] = deterministic_cues, temperature_planned: bool = False,
              allow_critical: bool = False) -> ToppPlan:
    """Decide, never write. Every stand-down names its reason; cheapest check first.
    `temperature_planned` is True when a temperature stage has claimed this request: both fields
    together are a 400 on every model, so at most one sampling field may be written."""
    if provider != "anthropic":
        return ToppPlan(False, "provider")
    if not lk.is_anthropic_messages(body):
        return ToppPlan(False, "shape")
    if lk.last_user_index(body) is None:
        return ToppPlan(False, "no_user_turn")
    if (lk.header(headers, "anthropic-version") or "").strip() != ALLOWED_API_VERSION:
        return ToppPlan(False, "api_version")         # 2026-10-21 and later: a 400 on every model
    if not _MODEL_OK.match(body["model"].strip()):
        return ToppPlan(False, "model_unsupported")   # 4.7+ take only 0.99; the 5.x line takes none
    if lk.has_thinking(body):
        return ToppPlan(False, "thinking_on")         # band 0.95 to 1: the target would be a 400
    if "top_p" in body:
        return ToppPlan(False, "caller_top_p")        # the caller's value wins, null included
    if "temperature" in body:
        return ToppPlan(False, "caller_temperature")  # both together is a 400
    if temperature_planned:
        return ToppPlan(False, "temperature_planned")
    cues = tuple(cues_fn(body))
    cls = tc.classify(body)
    if not cues:
        return ToppPlan(False, "not_deterministic", cls.name)
    if cls.name in tc.CRITICAL and not allow_critical:
        return ToppPlan(False, "critical_class", cls.name, cues, target_top_p(), True)
    return ToppPlan(True, "ok", cls.name, cues, target_top_p())


def apply_topp(body: dict, plan: ToppPlan) -> dict:
    """A new top-level dict with `top_p` set; `messages`, `system` and `tools` stay the same objects, so a
    cached prefix is untouched. A caller's `top_p` is never overwritten, and none is added beside a
    `temperature`."""
    if not plan.apply or plan.target is None or "top_p" in body or "temperature" in body:
        return body
    out = dict(body)
    out["top_p"] = plan.target
    return out


def mode_for(headers: Any = None, env: Optional[Mapping[str, str]] = None) -> str:
    """off | shadow | on, fail-closed. Delegates to `layer_kit.layer_mode` once the name is registered;
    until then it applies the same three rules itself: the global disable, the `x-cheaper-layers-off`
    header (this name or `all`) and `CHEAPER_LAYER_TOPP_ADAPT`."""
    if LAYER in lk.LAYERS:
        return lk.layer_mode(LAYER, headers, env)
    env = lk._default_env() if env is None else env
    if str(env.get(lk.ENV_DISABLE_ALL, "")).strip().lower() in ("1", "true", "yes", "on"):
        return "off"
    kill = lk.header(headers, lk.KILL_HEADER)
    if kill is not None and {p.strip().lower() for p in kill.split(",")} & {"all", "1", "true", "yes", LAYER}:
        return "off"
    raw = str(env.get(lk.ENV_PREFIX + LAYER.upper(), "off")).strip().lower()
    return raw if raw in lk.MODES else "off"


@dataclass
class ToppCtx:
    mode: str
    plan: ToppPlan
    session: str
    applied: bool


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, mode: Optional[str] = None,
                allow_write: bool = False, allow_critical: bool = False, temperature_planned: bool = False,
                cues_fn: Callable[[Any], tuple] = deterministic_cues) -> tuple:
    """Returns (body, ctx); ctx is None when the layer is off. `top_p` is written only in `on` AND with
    `allow_write=True`; otherwise `on` behaves as `shadow` and the body is the caller's own object."""
    mode = mode_for(headers, env) if mode is None else mode
    if mode not in ("shadow", "on"):
        return body, None
    with lk.timed() as t:
        try:
            plan = plan_topp(body, provider=provider, headers=headers, cues_fn=cues_fn,
                             temperature_planned=temperature_planned, allow_critical=allow_critical)
            new_body = apply_topp(body, plan) if (mode == "on" and plan.apply and allow_write) else body
        except Exception as exc:                # a layer fault must never reach the request
            plan, new_body = ToppPlan(False, "error:" + type(exc).__name__), body
    applied = new_body is not body
    action = "apply" if applied else ("shadow" if plan.apply else "skip:" + plan.reason)
    reason = "write_disabled" if (plan.apply and mode == "on" and not applied) else plan.reason
    lk.emit(sink, lk.LayerEvent(
        LAYER, mode, action, applied, session=session, reason=reason, overhead_ms=t.ms,
        detail={"task_class": plan.task_class, "cues": list(plan.cues), "target": plan.target,
                "critical_withheld": plan.critical_withheld, "write_enabled": bool(allow_write)}))
    return new_body, ToppCtx(mode, plan, session, applied)


def post_usage(ctx: Optional[ToppCtx], usage: Optional[Mapping[str, Any]], *,
               stop_reason: Optional[str] = None, sink: Any = None) -> None:
    """Record the provider-reported output tokens of a call this layer WOULD have changed. No saving is
    computed: `est_tokens_avoided` stays None, because the counterfactual does not exist."""
    if ctx is None or not ctx.plan.apply:
        return
    out = usage.get("output_tokens") if isinstance(usage, Mapping) else None
    out = out if isinstance(out, int) and not isinstance(out, bool) else None
    lk.emit(sink, lk.LayerEvent(
        LAYER, ctx.mode, "observe", ctx.applied, session=ctx.session, reason="usage",
        observed={"output_tokens": out, "stop_reason": stop_reason},
        detail={"task_class": ctx.plan.task_class, "target": ctx.plan.target, "applied": ctx.applied}))


def summarize(events: list) -> dict:
    """The census: decisions, stand-down reasons, would-apply by class, what the critical stance withholds,
    and observed output tokens per arm (`on` stays empty while nothing writes). Counts and sums only."""
    skips: dict = {}
    would: dict = {}
    arms = {"on": {"n": 0, "out_sum": 0}, "shadow": {"n": 0, "out_sum": 0}}
    withheld = decisions = 0
    for e in events:
        if e.layer != LAYER:
            continue
        if e.action == "observe":
            out = (e.observed or {}).get("output_tokens")
            if isinstance(out, int) and not isinstance(out, bool):
                a = arms["on" if e.detail.get("applied") else "shadow"]
                a["n"] += 1
                a["out_sum"] += out
            continue
        decisions += 1
        withheld += 1 if e.detail.get("critical_withheld") else 0
        if e.action.startswith("skip:"):
            skips[e.action[5:]] = skips.get(e.action[5:], 0) + 1
        else:
            cls = e.detail.get("task_class", tc.DEFAULT)
            would[cls] = would.get(cls, 0) + 1
    return {"decisions": decisions, "would_apply_by_class": would, "skips": skips,
            "critical_withheld": withheld, "observed_by_arm": arms}
