"""sampling_plan: no environment override takes a planner under the owner's floor."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import sampling_plan as sp  # noqa: E402

FLOOR_SPEC = sp.Spec("zz_floor", "top_k", "anneal", step=-5.0, bound=10.0, baseline=40.0, turns=6, writable=True)
CAP_SPEC = sp.Spec("zz_cap", "frequency_penalty", "anneal", step=0.03, bound=1.0, baseline=0.0, turns=6)


def _plan(spec, turns=60, **env):
    body = {"model": "claude-haiku-4-5", "messages": [{"role": "user", "content": "turn %d" % i} for i in range(turns)]}
    prefix = "CHEAPER_%s_" % spec.layer.upper()
    return sp.plan_for(spec, sp.facts_of(body), {prefix + k: str(v) for k, v in env.items()})


@pytest.mark.parametrize("floor", ["0", "-1", "9.9"])
def test_a_floor_override_cannot_lower_the_owner_floor(floor):
    p = _plan(FLOOR_SPEC, FLOOR=floor)
    assert p.would_set == 10.0 and p.detail["bound"] == 10.0


def test_a_floor_override_may_raise_the_floor():
    assert _plan(FLOOR_SPEC, FLOOR=25).would_set == 25.0


def test_an_upward_step_cannot_write_under_the_floor():
    p = _plan(FLOOR_SPEC, turns=7, STEP=1, BASELINE=2)
    assert p.would_set is None and p.reason == "at_bound"


def test_an_opposite_step_is_ignored_and_a_same_sign_step_is_used():
    assert _plan(FLOOR_SPEC, turns=7, STEP=5).would_set == 35.0
    assert _plan(FLOOR_SPEC, turns=7, STEP=-2).would_set == 38.0
    assert _plan(CAP_SPEC, turns=7, STEP=-0.5).would_set == pytest.approx(0.03)


def test_a_cap_override_is_unchanged():
    assert _plan(CAP_SPEC, CAP=0.5).would_set == 0.5
