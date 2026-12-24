"""topp_anneal: the owner's 0.6 floor is absolute, the turn threshold is configurable, and the long/short
case from the spec. The engine's shared behaviour is in test_sampling_plan_layers.py.
Docs: docs/infra-savings/2026-12-21-topp-anneal.md."""

import pytest

import layer_catalog
import layer_kit as lk
import topp_anneal as t

H = {"anthropic-version": "2023-06-01"}


def body(turns, **extra):
    msgs = []
    for i in range(turns):
        msgs.append({"role": "user", "content": "Tell me about the weather, part %d." % i})
        msgs.append({"role": "assistant", "content": "Sunny."})
    return dict({"model": "claude-sonnet-4-6", "max_tokens": 100, "messages": msgs[:-1]}, **extra)


def env(mode="shadow", **kw):
    e = {"CHEAPER_LAYER_TOPP_ANNEAL": mode}
    e.update({"CHEAPER_TOPP_ANNEAL_" + k: str(v) for k, v in kw.items()})
    return e


def test_long_session_is_annealed_and_short_is_not():
    assert t.plan(body(9), env()).would_set == pytest.approx(0.97)
    short = t.plan(body(6), env())
    assert short.would_set is None and short.reason == "below_threshold"


def test_turn_threshold_is_configurable():
    assert t.plan(body(3), env(TURNS=2)).would_set == pytest.approx(0.99)
    assert t.plan(body(9), env(TURNS=20)).reason == "below_threshold"


@pytest.mark.parametrize("floor", ["0.3", "0", "-1", "-inf"])
def test_env_cannot_lower_the_floor(floor):
    assert t.plan(body(120), env(FLOOR=floor)).would_set == pytest.approx(0.6)


def test_env_may_raise_the_floor():
    assert t.plan(body(120), env(FLOOR=0.8)).would_set == pytest.approx(0.8)


def test_upward_step_from_a_low_baseline_writes_nothing():
    b = body(20)
    sink = lk.MemorySink()
    out, ctx = t.pre_forward(b, env=env("on", STEP=0.01, BASELINE=0.3), headers=H, sink=sink, allow_write=True)
    assert out is b and ctx.plan.would_set is None and ctx.plan.reason == "at_bound"


def test_the_written_value_respects_the_floor_and_the_original_is_kept():
    b = body(120)
    out, ctx = t.pre_forward(b, env=env("on", FLOOR=0.1), headers=H, allow_write=True)
    assert out["top_p"] == pytest.approx(0.6) and "top_p" not in b
    assert t.retry_body(ctx) is b


def test_floor_holds_when_the_gateway_passes_no_env(monkeypatch):
    for k, v in env("on", FLOOR=0.1).items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(lk, "_default_env", lambda: __import__("os").environ)
    out, ctx = t.pre_forward(body(120), headers=H, allow_write=True)
    assert out["top_p"] == pytest.approx(0.6)


def test_the_gateway_stage_still_passes_provider():
    sink = lk.MemorySink()
    layer_catalog.call_layer(t, body(9), provider="openai", headers=H, env=env(), sink=sink)
    assert sink.events[0].reason == "provider"
