"""temp_anneal: Once a conversation has more than 6 user turns (counted from the request body) it records moving temperature by -0.02 per further turn, never past 0.1.
A configured floor under 0.1 is read as 0.1.

Docs: docs/infra-savings/2026-12-21-temp-anneal.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import os
from collections import ChainMap
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import sampling_plan as sp

LAYER = "temp_anneal"
SPEC = sp.Spec(LAYER, "temperature", "anneal", step=-0.02, bound=0.1, baseline=1.0, baseline_source='docs: a request that omits temperature samples at 1.0',
               turns=6, hist_kind="", min_rate=0, writable=True)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for
MIN_TEMPERATURE = 0.1   # owner spec §3.3: "Temperature is never lowered below 0.1", whatever the env says
_FLOOR_ENV = "CHEAPER_TEMP_ANNEAL_FLOOR"


def _floored(env: Mapping[str, str]) -> Mapping[str, str]:
    """`env` with a configured floor under MIN_TEMPERATURE read as MIN_TEMPERATURE; otherwise `env` itself."""
    try:
        floor = sp._env_num(env, LAYER, "FLOOR", None)
    except Exception:       # not a mapping: the engine's own fault handling takes it
        return env
    if floor is None or floor >= MIN_TEMPERATURE:
        return env
    return ChainMap({_FLOOR_ENV: str(MIN_TEMPERATURE)}, env)


def plan(request: Any, env: Optional[Mapping[str, str]] = None, *, allow_critical: bool = False,
         history_provider: Optional[Callable] = None) -> sp.Plan:
    return _L.plan(request, _floored(os.environ if env is None else env), allow_critical=allow_critical,
                   history_provider=history_provider)


def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, model: Optional[str] = None,
                mode: Optional[str] = None, allow_write: bool = False, allow_critical: bool = False,
                history_provider: Optional[Callable] = None) -> tuple:
    """The engine's `pre_forward` with the floor enforced. The signature is spelled out because
    `layer_catalog.call_layer` passes only the keywords it can see."""
    eff = lk._default_env() if env is None else env
    floored = _floored(eff)
    if floored is not eff:
        env = floored
    return _L.pre_forward(body, provider=provider, headers=headers, session=session, sink=sink, env=env,
                          model=model, mode=mode, allow_write=allow_write, allow_critical=allow_critical,
                          history_provider=history_provider)


post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
