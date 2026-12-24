"""eta_adapt against the owner's join-collapse spec, section 3 (and the kill switch of section 8).

Docs: docs/infra-savings/2026-12-21-eta-adapt.md, "Conformance to the owner's spec (2026-12-24)".
"""

import json

import pytest

import eta_adapt
import layer_catalog as lc
import layer_kit as lk

H = {"anthropic-version": "2023-06-01"}
SECRET = "SENTINEL-PROMPT-TEXT-12345"
DET = "Return exactly valid JSON. " + SECRET
OPEN = "Write a short poem about autumn."


def body(text=DET, **kw):
    b = {"model": "claude-haiku-4-5", "max_tokens": 512,
         "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


def env(mode="shadow", baseline="0.3", **extra):
    e = {"CHEAPER_LAYER_ETA_ADAPT": mode}
    if baseline is not None:
        e["CHEAPER_ETA_ADAPT_BASELINE"] = baseline
    e.update({"CHEAPER_ETA_ADAPT_" + k: v for k, v in extra.items()})
    return e


def run(b, e, headers=H, **kw):
    sink = lk.MemorySink()
    out, ctx = eta_adapt.pre_forward(b, env=e, headers=headers, sink=sink, **kw)
    return out, ctx, sink


def test_deterministic_is_reduced_and_open_ended_is_not():
    det = eta_adapt.plan(body(), env())
    assert (det.apply, det.current, det.would_set) == (True, 0.3, 0.25)
    other = eta_adapt.plan(body(OPEN), env())
    assert (other.apply, other.would_set, other.reason) == (False, None, "not_deterministic")


@pytest.mark.parametrize("floor", ["0", "-1", "0.001", "-inf"])
def test_no_floor_override_lowers_below_001(floor):
    assert eta_adapt.plan(body(), env(baseline="0.03", FLOOR=floor)).would_set == 0.01
    below = eta_adapt.plan(body(), env(baseline="0.005", FLOOR=floor))
    assert (below.apply, below.would_set, below.reason) == (False, None, "at_bound")
    _, ctx, sink = run(body(), env(baseline="0.03", FLOOR=floor))
    assert ctx.plan.would_set == 0.01
    assert sink.events[0].detail["bound"] == 0.01


def test_a_floor_override_above_001_is_kept():
    assert eta_adapt.plan(body(), env(baseline="0.12", FLOOR="0.1")).would_set == 0.1


def test_the_floor_holds_on_the_gateway_call_path():
    sink = lk.MemorySink()
    _, ctx = lc.call_layer(eta_adapt, body(), provider="anthropic", headers=H, sink=sink,
                           env=env(baseline="0.03", FLOOR="0"), model="claude-haiku-4-5",
                           record_event=lambda *a, **k: None, session="s")
    assert ctx.plan.would_set == 0.01
    assert [e.action for e in sink.events] == ["shadow"]


def test_no_baseline_is_never_assumed():
    out, ctx, sink = run(body(), env(baseline=None))
    assert (ctx.plan.apply, ctx.plan.would_set) == (False, None)
    assert [e.action for e in sink.events] == ["skip:no_baseline"]
    assert "eta_cutoff" not in out


def test_the_callers_own_value_wins():
    b = body(eta_cutoff=0.2)
    out, ctx, _ = run(b, env("on"), allow_write=True)
    assert ctx.plan.reason == "client_value" and out is b and out["eta_cutoff"] == 0.2


@pytest.mark.parametrize("allow_write,blocked", [(False, "write_disabled"), (True, "no_api_field")])
def test_the_field_is_never_written_and_the_decision_is_logged(allow_write, blocked):
    b = body()
    out, _, sink = run(b, env("on"), allow_write=allow_write)
    assert out is b and "eta_cutoff" not in out
    (ev,) = sink.events
    assert (ev.action, ev.applied, ev.detail["would_set"]) == ("shadow", False, 0.25)
    assert ev.detail["write_blocked"] == blocked
    assert ev.est_tokens_avoided is None
    assert SECRET not in json.dumps(ev.detail, default=str)


@pytest.mark.parametrize("e,headers", [
    (env("off"), H),
    (env("shadow"), dict(H, **{"x-cheaper-layers-off": "eta_adapt"})),
    (dict(env("shadow"), CHEAPER_LAYERS_DISABLE="1"), H),
])
def test_kill_switches(e, headers):
    b = body()
    out, ctx, sink = run(b, e, headers=headers)
    assert out is b and ctx is None and not sink.events
