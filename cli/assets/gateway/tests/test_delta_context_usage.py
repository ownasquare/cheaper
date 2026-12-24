"""delta_context, second half: what it records after the response, the self-disable, and cost."""

import json

import cache_prefix as cp
import delta_context as dc
import layer_kit as lk
from layer_fixtures import turns

ON = {"CHEAPER_LAYER_DELTA": "on"}
SHADOW = {"CHEAPER_LAYER_DELTA": "shadow"}


def step(layer, body, env=ON, session="s", **kw):
    sink = lk.MemorySink()
    out, ctx = layer.pre_forward(body, session=session, env=env, sink=sink, **kw)
    return out, ctx, sink


def chain(layer, n, start=3, env=ON):
    """n calls, each extending the last, 10 s apart."""
    return [step(layer, turns(start + k), env, now=1000.0 + 10 * k) for k in range(n)]


def test_post_usage_records_the_providers_numbers_and_a_net_estimate():
    layer = dc.DeltaLayer()
    _, (out, ctx, _) = chain(layer, 2)
    assert ctx.applied
    sink = lk.MemorySink()
    layer.post_usage(ctx, {"cache_read": 10000, "cache_create_5m": 400, "cache_create_1h": 0,
                           "input_tokens": 50}, sink=sink)
    ev = sink.events[0]
    assert ev.action == "observe" and ev.observed["cache_read"] == 10000
    assert ev.est_tokens_avoided == 9400 and ev.est_basis and ev.to_dict()["est_tokens_avoided"] == 9400   # claude-sonnet-5-5: catalog read ratio 0.05


def test_post_usage_in_shadow_is_the_control_group_with_no_estimate():
    layer = dc.DeltaLayer()
    _, (_, ctx, _) = chain(layer, 2, env=SHADOW)
    sink = lk.MemorySink()
    layer.post_usage(ctx, {"cache_read": 0, "input_tokens": 9000}, sink=sink)
    ev = sink.events[0]
    assert ev.applied is False and ev.est_tokens_avoided is None and ev.observed["input_tokens"] == 9000


def test_post_usage_ignores_skipped_calls_and_missing_usage():
    layer = dc.DeltaLayer()
    sink = lk.MemorySink()
    [(_, ctx0, _)] = chain(layer, 1)
    layer.post_usage(ctx0, {"cache_read": 5}, sink=sink)       # first_call: nothing to record
    layer.post_usage(None, {"cache_read": 5}, sink=sink)
    assert sink.events == []
    [(_, ctx1, _)] = chain(layer, 1, start=4)
    assert ctx1.reason == "ok"
    layer.post_usage(ctx1, None, sink=sink)
    assert sink.events == []


def test_two_marked_calls_that_read_nothing_switch_the_layer_off_for_the_session():
    layer = dc.DeltaLayer()
    calls = chain(layer, 4)
    for _, ctx, _ in calls[1:]:                                # calls 2, 3, 4 were all marked
        assert ctx.applied
        layer.post_usage(ctx, {"cache_read": 0, "cache_create_5m": 100})
    out, ctx, sink = step(layer, turns(7), now=1100.0)
    assert sink.events[0].reason == "session_disabled" and not ctx.applied


def test_a_real_read_keeps_the_layer_on():
    layer = dc.DeltaLayer()
    calls = chain(layer, 4)
    for (_, ctx, _), u in zip(calls[1:], [{"cache_read": 0}, {"cache_read": 0}, {"cache_read": 6000}]):
        layer.post_usage(ctx, u)
    out, ctx, sink = step(layer, turns(7), now=1100.0)
    assert sink.events[0].reason == "ok" and ctx.applied


def test_a_layer_fault_never_reaches_the_request(monkeypatch):
    layer = dc.DeltaLayer()
    monkeypatch.setattr(cp, "analyze", lambda b: (_ for _ in ()).throw(RuntimeError("boom")))
    b = turns(3)
    out, ctx, sink = step(layer, b)
    assert out is b and sink.events[0].reason == "error:RuntimeError"


def test_a_sink_that_raises_does_not_break_the_call():
    class Boom:
        def record(self, ev):
            raise OSError("full")
    out, ctx = dc.DeltaLayer().pre_forward(turns(3), session="s", env=ON, sink=Boom())
    assert ctx is not None


def test_module_level_functions_share_one_default_layer():
    assert dc.default() is dc.default()
    out, ctx = dc.pre_forward(turns(3), session="mod", env={})
    assert ctx is None
    dc.post_usage(None, {"cache_read": 1})                    # a no-op, not an error


def test_p95_overhead_on_a_two_megabyte_conversation_is_inside_the_200ms_budget():
    prev, cur = turns(149, chunk=6000), turns(150, chunk=6000)
    assert len(json.dumps(cur)) > 1_800_000
    times = []
    for _ in range(9):
        layer = dc.DeltaLayer()
        step(layer, prev, now=1000.0)
        out, ctx, sink = step(layer, cur, now=1010.0)
        assert ctx.applied
        times.append(sink.events[0].overhead_ms)
    assert len(times) == 9 and lk.p95(times) < lk.LATENCY_BUDGET_MS
