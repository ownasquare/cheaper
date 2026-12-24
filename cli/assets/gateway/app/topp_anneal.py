"""topp_anneal: Once a conversation has more than 6 user turns (counted from the request body) it records moving top_p by -0.01 per further turn, never past 0.6.

Docs: docs/infra-savings/2026-12-21-topp-anneal.md. Engine, write gate and events: sampling_plan.py.
Shadow-first: it records what it WOULD do; see the doc for what, if anything, it can write.

The 0.6 floor is absolute: an env override may raise it or slow the step, but cannot lower the floor or
turn the step upward (see `_guarded`).
"""

from __future__ import annotations

import os
from typing import Any, Mapping, Optional

import layer_kit as lk
import sampling_plan as sp

LAYER = "topp_anneal"
FLOOR = 0.6
SPEC = sp.Spec(LAYER, "top_p", "anneal", step=-0.01, bound=FLOOR, baseline=1.0, baseline_source='assumed engine default (Hugging Face / OpenAI-style 1.0 or 0.0); the Messages API documents none',
               turns=6, hist_kind="", min_rate=0, writable=True)
_L = sp.PlanLayer(SPEC)
mode_for = _L.mode_for


def _guarded(env: Mapping[str, str]) -> Mapping[str, str]:
    """`env` with any override that could take top_p under 0.6 neutralised: a FLOOR below it is raised
    to it, and a positive STEP (which the engine would anneal upward from a low BASELINE) is dropped."""
    fix: dict = {}
    for key, bad, repl in (("CHEAPER_TOPP_ANNEAL_FLOOR", lambda v: not v >= FLOOR, str(FLOOR)),
                           ("CHEAPER_TOPP_ANNEAL_STEP", lambda v: v > 0, "")):
        try:
            if bad(float(str(env.get(key, "")).strip())):
                fix[key] = repl           # "" reads as unset: the engine uses the owner's default
        except ValueError:
            pass                          # unset or a typo: the engine already uses the default
    return dict(env, **fix) if fix else env


def plan(request: Any, env: Optional[Mapping[str, str]] = None, *, allow_critical: bool = False,
         history_provider: Any = None) -> sp.Plan:
    return _L.plan(request, _guarded(os.environ if env is None else env), allow_critical=allow_critical,
                   history_provider=history_provider)


# Explicit keywords: layer_catalog.call_layer passes a module only what its signature names.
def pre_forward(body: Any, *, provider: str = "anthropic", headers: Any = None, session: str = "",
                sink: Any = None, env: Optional[Mapping[str, str]] = None, model: Optional[str] = None,
                mode: Optional[str] = None, allow_write: bool = False, allow_critical: bool = False,
                history_provider: Any = None) -> tuple:
    return _L.pre_forward(body, provider=provider, headers=headers, session=session, sink=sink,
                          env=_guarded(lk._default_env() if env is None else env), model=model, mode=mode,
                          allow_write=allow_write, allow_critical=allow_critical,
                          history_provider=history_provider)


post_usage = _L.post_usage
retry_body = _L.retry_body
summarize = _L.summarize
