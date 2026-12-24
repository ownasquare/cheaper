"""hoist: a breakpoint at the end of the head, only once the head has repeated."""

import json

import pytest

import cache_prefix as cp
import delta_context as dc
import hoist as hs
import layer_kit as lk
from layer_fixtures import blk, system_blocks, tool, turns

ON = {"CHEAPER_LAYER_HOIST": "on"}
SHADOW = {"CHEAPER_LAYER_HOIST": "shadow"}
BOTH = {"CHEAPER_LAYER_HOIST": "on", "CHEAPER_LAYER_DELTA": "on"}
CC = {"type": "ephemeral"}
HEAD = dict(system=system_blocks(3000), tools=[tool()])


def bigtool(name="big"):
    return {**tool(name), "description": "d" * 3000}


def step(layer, body, env=ON, session="s", **kw):
    sink = lk.MemorySink()
    out, ctx = layer.pre_forward(body, session=session, env=env, sink=sink, **kw)
    return out, ctx, sink


def two_calls(prev, cur, env=ON, gap=10.0):
    layer = hs.HoistLayer()
    step(layer, prev, env, now=1000.0)
    out, ctx, sink = step(layer, cur, env, now=1000.0 + gap)
    return layer, out, ctx, sink


def reason(sink):
    return sink.events[0].reason


def test_off_by_default_and_first_call_skipped():
    layer = hs.HoistLayer()
    b = turns(1, **HEAD)
    out, ctx, sink = step(layer, b, env={})
    assert out is b and ctx is None and sink.events == [] and len(layer.tracker) == 0
    out, ctx, sink = step(layer, b)
    assert out is b and reason(sink) == "first_call"


def test_a_repeated_head_is_marked_at_its_last_block_and_nothing_else_moves():
    prev, cur = turns(1, **HEAD), turns(2, **HEAD)
    before = json.dumps(cur, sort_keys=True)
    layer, out, ctx, sink = two_calls(prev, cur)
    ev = sink.events[0]
    assert ctx.applied and ev.action == "apply" and ev.reason == "ok"
    assert out["system"][-1]["cache_control"] == CC and cp.count_breakpoints(out) == 1
    assert out["messages"] is cur["messages"] and out["tools"] is cur["tools"]
    assert json.dumps(cur, sort_keys=True) == before
    assert ev.detail["head_segments"] == 2 and ev.detail["head_est_tokens"] >= 512
    assert len(ev.detail["invariant"]) == 12


def test_a_changed_head_is_not_marked_and_the_next_call_is():
    layer = hs.HoistLayer()
    step(layer, turns(1, **HEAD), now=1000.0)
    new_head = dict(system=[blk("Different rules. " + "rule " * 600)], tools=[tool()])
    out, ctx, sink = step(layer, turns(2, **new_head), now=1010.0)
    assert reason(sink) == "head_changed" and not ctx.applied
    inv_changed = sink.events[0].detail["invariant"]
    out, ctx, sink = step(layer, turns(3, **new_head), now=1020.0)
    assert reason(sink) == "ok" and ctx.applied
    assert sink.events[0].detail["invariant"] == inv_changed


def test_a_head_with_a_per_request_value_is_never_marked():
    layer = hs.HoistLayer()
    reasons = []
    for k in range(4):
        sysv = [blk(f"Rules. request-id={k} " + "rule " * 600)]
        _, ctx, sink = step(layer, turns(1 + k, system=sysv, tools=[tool()]), now=1000.0 + k)
        reasons.append(reason(sink))
    assert reasons == ["first_call", "head_changed", "head_changed", "head_changed"]


def test_no_head_a_client_breakpoint_a_short_head_and_a_gap():
    assert reason(two_calls(turns(1), turns(2))[3]) == "no_head"
    cur = turns(2, **HEAD)
    cur["messages"][0]["content"][0]["cache_control"] = CC
    assert reason(two_calls(turns(1, **HEAD), cur)[3]) == "client_has_breakpoints"
    short = dict(system=system_blocks(100))
    assert reason(two_calls(turns(1, **short), turns(2, **short))[3]) == "below_min_cacheable"
    assert reason(two_calls(turns(1, **HEAD), turns(2, **HEAD), gap=301.0)[3]) == "gap_over_ttl"
    assert reason(two_calls(turns(1, **HEAD), turns(2, **HEAD), gap=299.0)[3]) == "ok"


def test_a_str_system_is_converted_only_when_no_thinking_block_exists():
    h = dict(system="You are careful. " + "rule " * 700)
    layer, out, ctx, sink = two_calls(turns(1, **h), turns(2, **h))
    assert ctx.applied and out["system"] == [
        {"type": "text", "text": h["system"], "cache_control": CC}]

    def withthink(b):
        b["messages"][1]["content"].insert(0, {"type": "thinking", "thinking": "t", "signature": "s"})
        return b
    layer, out, ctx, sink = two_calls(withthink(turns(1, **h)), withthink(turns(2, **h)))
    assert reason(sink) == "no_markable_boundary" and out["system"] == h["system"]
    h2 = dict(system=h["system"], tools=[bigtool()])                  # the tool can carry it instead
    layer, out, ctx, sink = two_calls(withthink(turns(1, **h2)), withthink(turns(2, **h2)))
    assert ctx.applied and out["tools"][-1]["cache_control"] == CC and out["system"] == h2["system"]


def test_a_tools_only_head_marks_the_last_tool_without_mutating_the_input():
    h = dict(tools=[tool("a"), bigtool("b")])
    prev, cur = turns(1, **h), turns(2, **h)
    layer, out, ctx, sink = two_calls(prev, cur)
    assert ctx.applied and out["tools"][1]["cache_control"] == CC and "cache_control" not in out["tools"][0]
    assert "cache_control" not in cur["tools"][1]


def test_shadow_decides_but_never_changes_the_body():
    layer, out, ctx, sink = two_calls(turns(1, **HEAD), turns(2, **HEAD), env=SHADOW)
    assert ctx.reason == "ok" and not ctx.applied and sink.events[0].action == "shadow"
    assert cp.count_breakpoints(out) == 0


def test_every_off_switch_works():
    for env, hdr in ((ON, {"x-cheaper-layers-off": "hoist"}), (ON, {"x-cheaper-layers-off": "all"}),
                     ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None), ({"CHEAPER_LAYER_HOIST": "maybe"}, None)):
        layer = hs.HoistLayer()
        b = turns(1, **HEAD)
        out, ctx = layer.pre_forward(b, session="s", env=env, headers=hdr)
        assert out is b and ctx is None and len(layer.tracker) == 0
    out, ctx = hs.HoistLayer().pre_forward(turns(1, **HEAD), session="s", env=ON,
                                           headers={"x-cheaper-layers-off": "delta"})
    assert ctx is not None


def test_provider_and_shape_guards():
    layer = hs.HoistLayer()
    assert reason(step(layer, turns(1, **HEAD), provider="openai")[2]) == "provider"
    assert reason(step(layer, {"model": "m"})[2]) == "shape"
    assert reason(step(layer, turns(1, **HEAD), session="")[2]) == "no_session"


def test_hoist_and_delta_together_add_two_markers_against_one_analysis():
    sink = lk.MemorySink()
    layers = [hs.HoistLayer(), dc.DeltaLayer()]
    cp.run_cache_layers(turns(3, **HEAD), layers, session="s", env=BOTH, now=1000.0, sink=sink)
    out, ctxs = cp.run_cache_layers(turns(4, **HEAD), layers, session="s", env=BOTH, now=1010.0, sink=sink)
    assert [c.applied for c in ctxs] == [True, True]
    assert cp.count_breakpoints(out) == 2
    assert out["system"][-1]["cache_control"] == CC and out["messages"][-1]["content"][-1]["cache_control"] == CC
    assert [e.layer for e in sink.events[-2:]] == ["hoist", "delta"]


def test_a_client_that_caches_gets_no_marker_from_either_layer():
    layers = [hs.HoistLayer(), dc.DeltaLayer()]
    prev = turns(3, **HEAD)
    cp.run_cache_layers(prev, layers, session="s", env=BOTH, now=1000.0)
    cur = turns(4, **HEAD)
    cur["messages"][0]["content"][0]["cache_control"] = CC
    out, ctxs = cp.run_cache_layers(cur, layers, session="s", env=BOTH, now=1010.0)
    assert [c.reason for c in ctxs] == ["client_has_breakpoints"] * 2
    assert out is cur and cp.count_breakpoints(out) == 1


def test_post_usage_estimates_net_and_the_layer_switches_itself_off_after_two_dry_calls():
    layer = hs.HoistLayer()
    calls = [step(layer, turns(1 + k, **HEAD), now=1000.0 + 10 * k) for k in range(4)]
    sink = lk.MemorySink()
    layer.post_usage(calls[1][1], {"cache_read": 3000, "cache_create_5m": 400}, sink=sink)
    assert sink.events[0].est_tokens_avoided == 2750 and sink.events[0].est_basis   # claude-sonnet-5-5: catalog read ratio 0.05
    layer.post_usage(calls[2][1], {"cache_read": 0})
    layer.post_usage(calls[3][1], {"cache_read": 0})
    out, ctx, sink2 = step(layer, turns(5, **HEAD), now=1100.0)
    assert reason(sink2) == "session_disabled" and not ctx.applied


def test_module_level_functions_share_one_default_layer():
    assert hs.default() is hs.default()
    out, ctx = hs.pre_forward(turns(1, **HEAD), session="mod", env={})
    assert ctx is None
    hs.post_usage(None, {"cache_read": 1})
