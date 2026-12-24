"""Owner spec (rstrip set, section 3) acceptance for `topa_adapt`. Docs: docs/infra-savings/2026-12-21-topa-adapt.md."""

from __future__ import annotations

import pytest

import layer_catalog
import layer_kit as lk
import more_layers
import sampling_plan as sp
import topa_adapt

H = {"anthropic-version": "2023-06-01"}
JSON = "Return exactly valid JSON."
POEM = "Write a short poem about autumn."


def body(text=JSON, **kw):
    return dict({"model": "claude-haiku-4-5", "max_tokens": 512,
                 "messages": [{"role": "user", "content": text}]}, **kw)


def env(mode="shadow", **extra):
    e = {"CHEAPER_LAYER_TOPA_ADAPT": mode}
    e.update({"CHEAPER_TOPA_ADAPT_%s" % k: str(v) for k, v in extra.items()})
    return e


def forward(b, e, **kw):
    sink = lk.MemorySink()
    out, ctx = topa_adapt.pre_forward(b, env=e, headers=kw.pop("headers", H), sink=sink, **kw)
    return out, ctx, sink


def test_deterministic_is_lowered_by_0_1_and_open_ended_is_not():
    p = topa_adapt.plan(body(), env(BASELINE=0.3))
    assert p.apply and p.would_set == pytest.approx(0.2)
    p = topa_adapt.plan(body(POEM), env(BASELINE=0.3))
    assert not p.apply and p.would_set is None and p.reason == "not_deterministic"


@pytest.mark.parametrize("cfg", [{"BASELINE": 0.05}, {"BASELINE": 0.05, "FLOOR": -1},
                                 {"BASELINE": 0.05, "STEP": -5, "FLOOR": " -0.5 "}])
def test_never_below_zero_whatever_the_operator_sets(cfg):
    assert topa_adapt.plan(body(), env(**cfg)).would_set == 0.0
    out, ctx, sink = forward(body(), env(**cfg))
    assert sink.events[0].detail["would_set"] == 0.0


@pytest.mark.parametrize("step", [0, 0.1, 5])
def test_a_step_that_would_not_lower_is_ignored(step):
    p = topa_adapt.plan(body(), env(BASELINE=0.3, STEP=step, FLOOR=0.9 if step else 0))
    assert p.would_set is None or p.would_set < 0.3, p
    assert topa_adapt.plan(body(), env(BASELINE=0.3, STEP=step)).would_set == pytest.approx(0.2)


@pytest.mark.parametrize("provider", ["anthropic", "openai", "openrouter", "google"])
def test_top_a_is_never_sent(provider):
    """`on` with the write gate open: still nothing reaches the body, on any provider."""
    b = body()
    before = repr(b)
    out, ctx, sink = forward(b, env("on", BASELINE=0.3), provider=provider, allow_write=True)
    assert out is b and repr(b) == before and "top_a" not in out and not ctx.applied
    want = "no_api_field" if provider == "anthropic" else "provider"
    assert sink.events[0].detail["write_blocked"] == want or sink.events[0].action == "skip:" + want
    assert "top_a" not in sp.WRITABLE


def test_the_stage_call_keeps_the_provider():
    sink = lk.MemorySink()
    layer_catalog.call_layer(topa_adapt, body(), provider="openai", headers=H, sink=sink,
                             env=env("shadow", BASELINE=0.3), model="m")
    assert [ev.action for ev in sink.events] == ["skip:provider"]


def test_every_decision_is_logged_including_the_skips():
    for b, e, action in ((body(), env(BASELINE=0.3), "shadow"),
                         (body(POEM), env(BASELINE=0.3), "skip:not_deterministic"),
                         (body(), env(), "skip:no_baseline"),
                         (body(top_a=0.4), env(BASELINE=0.3), "skip:client_value"),
                         (body(), env(BASELINE=0.0), "skip:at_bound")):
        _, _, sink = forward(b, e)
        assert [(ev.layer, ev.action) for ev in sink.events] == [("topa_adapt", action)]
        assert JSON not in repr(sink.events[0].detail) and POEM not in repr(sink.events[0].detail)


def test_the_live_stage_logs_it_and_leaves_the_request_alone():
    """The live stage keeps a count per action, not a `layer_events` row (doc, decision 4)."""
    b = body()
    before = more_layers.COUNTERS.snapshot().get("topa_adapt.shadow", 0)
    out, headers, done = more_layers.apply_more(
        b, H, req_headers={}, session="s", model=b["model"], record_event=lambda *a, **k: None,
        env=env("shadow", BASELINE=0.3))
    assert "top_a" not in out and out == b
    assert more_layers.COUNTERS.snapshot().get("topa_adapt.shadow", 0) == before + 1


@pytest.mark.parametrize("headers,extra", [({"x-cheaper-layers-off": "topa_adapt"}, {}),
                                           (H, {"CHEAPER_LAYERS_DISABLE": "1"}),
                                           (H, {"CHEAPER_LAYER_TOPA_ADAPT": "off"})])
def test_kill_switches(headers, extra):
    b = body()
    out, ctx, sink = forward(b, dict(env("on", BASELINE=0.3), **extra), headers=headers)
    assert out is b and ctx is None and sink.events == []


def test_off_by_default():
    assert topa_adapt.mode_for(H, {}) == "off"


def test_p95_added_latency_is_under_200_ms():
    big = body()
    big["messages"] = [{"role": "user" if i % 2 == 0 else "assistant", "content": "x = 1\n" * 400}
                       for i in range(200)] + big["messages"]
    ms = []
    for _ in range(200):
        with lk.timed() as t:
            forward(big, env(BASELINE=0.3))
        ms.append(t.ms)
    p95 = sorted(ms)[int(len(ms) * 0.95) - 1]
    print("topa_adapt p95_ms=%.3f over %d calls, ~%d KB body" % (p95, len(ms), 200 * 2400 // 1024))
    assert p95 < 200.0
