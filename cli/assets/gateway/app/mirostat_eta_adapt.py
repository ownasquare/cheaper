"""mirostat_eta_adapt: For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from 'temp_adapt.deterministic_signals') it records lowering mirostat_eta by 0.1 to no lower than 0.01. Open-ended requests keep the original value.

Docs: docs/infra-savings/2026-12-21-mirostat-eta-adapt.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.

The 0.01 floor is the owner's: `CHEAPER_MIROSTAT_ETA_ADAPT_FLOOR` may raise it, never lower it. The shared
engine also clamps it (since 4be8adb0); this module's own drop of an override under MIN_ETA is a second guard.
"""

from __future__ import annotations

import os
from typing import Any, Callable, Mapping, Optional

import layer_kit as lk
import sampling_plan as sp

LAYER = "mirostat_eta_adapt"
MIN_ETA = 0.01
_FLOOR_KEY = "CHEAPER_MIROSTAT_ETA_ADAPT_FLOOR"
SPEC = sp.Spec(LAYER, "mirostat_eta", "det", step=-0.1, bound=MIN_ETA, baseline=0.1, baseline_source='assumed engine default (llama.cpp); the Messages API documents none',
               turns=0, hist_kind="", min_rate=0, writable=True)


def _floored(env: Mapping[str, str]) -> Mapping[str, str]:
    """`env`, without a FLOOR override under MIN_ETA. The same object in every other case."""
    try:
        if float(str(env.get(_FLOOR_KEY, "")).strip()) < MIN_ETA:
            return {k: v for k, v in env.items() if k != _FLOOR_KEY}
    except (TypeError, ValueError):
        pass
    return env


class _FlooredLayer(sp.PlanLayer):
    # The signatures are spelled out: the gateway's generic stage passes only the keywords it finds in them.
    def plan(self, request: Any, env: Optional[Mapping[str, str]] = None, *, allow_critical: bool = False,
             history_provider: Optional[Callable] = None) -> sp.Plan:
        return super().plan(request, _floored(os.environ if env is None else env),
                            allow_critical=allow_critical, history_provider=history_provider)

    def pre_forward(self, body: Any, *, provider: str = "anthropic", headers: Any = None,
                    session: str = "", sink: Any = None, env: Optional[Mapping[str, str]] = None,
                    model: Optional[str] = None, mode: Optional[str] = None, allow_write: bool = False,
                    allow_critical: bool = False, history_provider: Optional[Callable] = None) -> tuple:
        return super().pre_forward(body, provider=provider, headers=headers, session=session, sink=sink,
                                   env=_floored(lk._default_env() if env is None else env), model=model,
                                   mode=mode, allow_write=allow_write, allow_critical=allow_critical,
                                   history_provider=history_provider)


_L = _FlooredLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
