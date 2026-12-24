"""topa_adapt: For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from 'temp_adapt.deterministic_signals') it records lowering top_a by 0.1 to no lower than 0. Open-ended requests keep the original value.

Docs: docs/infra-savings/2026-12-21-topa-adapt.md. Engine, write gate and events: sampling_plan.py.
Measure-only today: `top_a` has no field on the Messages API, the only traffic this layer runs on, so nothing is sent.
The owner's guardrail ("never below 0.0", "lowered") is enforced here because the shared engine lets the
environment override it: a negative CHEAPER_TOPA_ADAPT_FLOOR reads as 0 and a CHEAPER_TOPA_ADAPT_STEP that
would not lower is ignored.
"""

from __future__ import annotations

from typing import Any, Mapping, Optional

import layer_kit as lk
import sampling_plan as sp

LAYER = "topa_adapt"
SPEC = sp.Spec(LAYER, "top_a", "det", step=-0.1, bound=0.0, baseline=None, baseline_source='',
               turns=0, hist_kind="", min_rate=0, writable=True)
_FLOOR_KEY = "CHEAPER_TOPA_ADAPT_FLOOR"
_STEP_KEY = "CHEAPER_TOPA_ADAPT_STEP"


def _number(raw: Any) -> Optional[float]:
    try:
        return float(str(raw).strip())
    except ValueError:
        return None


def _safe_env(env: Optional[Mapping[str, str]]) -> Mapping[str, str]:
    """The environment with any override that would break the guardrail removed."""
    env = lk._default_env() if env is None else env
    floor, step = _number(env.get(_FLOOR_KEY, "")), _number(env.get(_STEP_KEY, ""))
    bad_floor = floor is not None and floor < 0
    bad_step = step is not None and step >= 0
    if not (bad_floor or bad_step):
        return env
    safe = dict(env)
    if bad_floor:
        safe[_FLOOR_KEY] = "0"
    if bad_step:
        safe.pop(_STEP_KEY)
    return safe


class _TopaLayer(sp.PlanLayer):
    def plan(self, request: Any, env: Optional[Mapping[str, str]] = None, **kw: Any) -> sp.Plan:
        return super().plan(request, _safe_env(env), **kw)

    # Every keyword is named: `layer_catalog.call_layer` drops `provider` and `model` from a bare `**kw`.
    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                    sink: Any = None, env: Optional[Mapping[str, str]] = None, model: Optional[str] = None,
                    mode: Optional[str] = None, allow_write: bool = False, allow_critical: bool = False,
                    history_provider: Any = None) -> tuple:
        return super().pre_forward(body, provider=provider, headers=headers, session=session, sink=sink,
                                   env=_safe_env(env), model=model, mode=mode, allow_write=allow_write,
                                   allow_critical=allow_critical, history_provider=history_provider)


_L = _TopaLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
