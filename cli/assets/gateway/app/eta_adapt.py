"""eta_adapt: For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from 'temp_adapt.deterministic_signals') it records lowering eta_cutoff by 0.05 to no lower than 0.01. Open-ended requests keep the original value.

Docs: docs/infra-savings/2026-12-21-eta-adapt.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.
"""

from __future__ import annotations

import os

import layer_kit as lk
import sampling_plan as sp

LAYER = "eta_adapt"
MIN_ETA_CUTOFF = 0.01    # the owner's guardrail: CHEAPER_ETA_ADAPT_FLOOR may raise it, never lower it
_FLOOR_KEY = "CHEAPER_ETA_ADAPT_FLOOR"
SPEC = sp.Spec(LAYER, "eta_cutoff", "det", step=-0.05, bound=0.01, baseline=None, baseline_source='',
               turns=0, hist_kind="", min_rate=0, writable=True)


def _floored(env):
    """`env`, with a floor override under MIN_ETA_CUTOFF raised back to it. A non-number is left for the
    engine, which already falls back to the spec's floor."""
    try:
        low = float(str(env.get(_FLOOR_KEY)).strip()) < MIN_ETA_CUTOFF
    except ValueError:
        return env
    return {**env, _FLOOR_KEY: str(MIN_ETA_CUTOFF)} if low else env


class _EtaLayer(sp.PlanLayer):
    """The signatures repeat the engine's on purpose: `layer_catalog.call_layer` reads them to decide
    which keywords to pass."""

    def plan(self, request, env=None, *, allow_critical=False, history_provider=None):
        return super().plan(request, _floored(os.environ if env is None else env),
                            allow_critical=allow_critical, history_provider=history_provider)

    def pre_forward(self, body, *, provider="anthropic", headers=None, session="", sink=None, env=None,
                    model=None, mode=None, allow_write=False, allow_critical=False, history_provider=None):
        mode = self.mode_for(headers, env) if mode is None else mode
        if mode in ("shadow", "on"):
            env = _floored(lk._default_env() if env is None else env)
        return super().pre_forward(body, provider=provider, headers=headers, session=session, sink=sink,
                                   env=env, model=model, mode=mode, allow_write=allow_write,
                                   allow_critical=allow_critical, history_provider=history_provider)


_L = _EtaLayer(SPEC)
mode_for = _L.mode_for
plan = _L.plan
pre_forward = _L.pre_forward
post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
