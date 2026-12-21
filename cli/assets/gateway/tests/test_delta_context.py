"""delta_context: a breakpoint at the end of what repeats, never a hash on the wire."""

import json

import pytest

import cache_prefix as cp
import delta_context as dc
import layer_kit as lk
from layer_fixtures import system_blocks, tool, turns

ON = {"CHEAPER_LAYER_DELTA": "on"}
SHADOW = {"CHEAPER_LAYER_DELTA": "shadow"}
CC = {"type": "ephemeral"}


def step(layer, body, env=ON, session="s", **kw):
    sink = lk.MemorySink()
    out, ctx = layer.pre_forward(body, session=session, env=env, sink=sink, **kw)
    return out, ctx, sink


def two_calls(prev, cur, env=ON, gap=10.0, **kw):
    layer = dc.DeltaLayer()
    step(layer, prev, env, now=1000.0)
    out, ctx, sink = step(layer, cur, env, now=1000.0 + gap, **kw)
    return layer, out, ctx, sink


def reason(sink):
    return sink.events[0].reason


def test_off_by_default_does_nothing_and_remembers_nothing():
    layer = dc.DeltaLayer()
    b = turns(3)
    out, ctx, sink = step(layer, b, env={})
    assert out is b and ctx is None and sink.events == [] and len(layer.tracker) == 0


def test_the_first_call_is_skipped_but_remembered():
    layer = dc.DeltaLayer()
    b = turns(3)
    out, ctx, sink = step(layer, b)
    assert out is b and reason(sink) == "first_call" and len(layer.tracker) == 1


def test_an_extension_is_marked_at_its_own_last_block():
    prev, cur = turns(3), turns(4)
    before = json.dumps(cur, sort_keys=True)
    layer, out, ctx, sink = two_calls(prev, cur)
    ev = sink.events[0]
    assert ctx.applied and ev.action == "apply" and ev.applied and ev.reason == "ok"
    assert out["messages"][-1]["content"][-1]["cache_control"] == CC
    assert cp.count_breakpoints(out) == 1
    assert json.dumps(cur, sort_keys=True) == before                 # the input is not mutated
    assert out["max_tokens"] == cur["max_tokens"] and out["model"] == cur["model"]
    assert out["messages"][0] is cur["messages"][0]                  # earlier messages shared
    assert ev.detail["pure_append"] is True and ev.detail["stable_segments"] == 7
    assert ev.detail["delta_ratio"] < 0.5 and ev.detail["prefix_est_tokens"] >= 512
    assert ev.overhead_ms is not None


def test_head_blocks_are_part_of_the_stable_prefix():
    kw = dict(system=system_blocks(300), tools=[tool()])
    layer, out, ctx, sink = two_calls(turns(3, **kw), turns(4, **kw))
    assert ctx.applied
    assert sink.events[0].detail["stable_segments"] == 9             # tool + system + 7 messages


def test_an_edit_inside_the_run_marks_the_end_of_the_run_instead():
    prev, cur = turns(3), turns(4)
    cur["messages"][5]["content"][0]["text"] = "a2 " + "z" * 2500    # same length, new content
    layer, out, ctx, sink = two_calls(prev, cur)
    ev = sink.events[0]
    assert ev.reason == "ok" and ev.detail["pure_append"] is False and ev.detail["stable_segments"] == 5
    assert out["messages"][4]["content"][0]["cache_control"] == CC
    assert "cache_control" not in out["messages"][-1]["content"][0]


def test_more_than_half_changed_is_a_full_resend():
    prev, cur = turns(3), turns(3)
    cur["messages"][2]["content"][0]["text"] = "u1 " + "q" * 2500
    layer, out, ctx, sink = two_calls(prev, cur)
    assert out is cur and reason(sink) == "delta_over_half"
    assert sink.events[0].detail["delta_ratio"] > 0.5


def test_a_changed_first_block_leaves_no_stable_prefix():
    prev, cur = turns(3), turns(4)
    cur["messages"][0]["content"][0]["text"] = "different"
    assert reason(two_calls(prev, cur)[3]) == "no_stable_prefix"


def test_a_gap_over_the_cache_lifetime_skips_and_one_just_under_does_not():
    assert reason(two_calls(turns(3), turns(4), gap=301.0)[3]) == "gap_over_ttl"
    assert reason(two_calls(turns(3), turns(4), gap=299.0)[3]) == "ok"


def test_a_prefix_under_the_models_minimum_is_not_marked():
    kw = dict(chunk=600, model="claude-opus-4-6")                   # minimum 4,096 tokens
    layer, out, ctx, sink = two_calls(turns(3, **kw), turns(4, **kw))
    assert reason(sink) == "below_min_cacheable" and sink.events[0].detail["min_cacheable"] == 4096
    kw["model"] = "claude-sonnet-5-5"                                # minimum 512
    assert reason(two_calls(turns(3, **kw), turns(4, **kw))[3]) == "ok"
    kw["model"] = "mystery-model"                                    # unknown: the largest minimum
    assert reason(two_calls(turns(3, **kw), turns(4, **kw))[3]) == "below_min_cacheable"


@pytest.mark.parametrize("where", ["block", "top", "tool", "system"])
def test_a_client_that_set_its_own_breakpoint_is_left_alone(where):
    cur = turns(4, system=system_blocks(60), tools=[tool()])
    prev = turns(3, system=system_blocks(60), tools=[tool()])
    if where == "block":
        cur["messages"][1]["content"][0]["cache_control"] = CC
    elif where == "top":
        cur["cache_control"] = CC
    elif where == "tool":
        cur["tools"] = [{**tool(), "cache_control": CC}]
    else:
        cur["system"] = [{**system_blocks(60)[0], "cache_control": CC}]
    layer, out, ctx, sink = two_calls(prev, cur)
    assert out is cur and reason(sink) == "client_has_breakpoints"


def test_a_body_that_already_carries_our_marker_is_not_marked_twice():
    layer, out, _, _ = two_calls(turns(3), turns(4))
    out2, ctx2, sink2 = step(layer, out, now=1020.0)
    assert out2 is out and reason(sink2) == "client_has_breakpoints"


def test_no_session_other_provider_and_bad_shapes_are_skipped():
    layer = dc.DeltaLayer()
    b = turns(3)
    assert reason(step(layer, b, session="")[2]) == "no_session"
    assert reason(step(layer, b, provider="openai")[2]) == "provider"
    for bad in (None, {}, {"model": "m"}, "x"):
        out, _, sink = step(layer, bad)
        assert out is bad and reason(sink) == "shape"
    assert len(layer.tracker) == 0


def test_sessions_do_not_see_each_other():
    layer = dc.DeltaLayer()
    step(layer, turns(3), session="a", now=1000.0)
    out, ctx, sink = step(layer, turns(4), session="b", now=1005.0)
    assert reason(sink) == "first_call" and not ctx.applied


def _str_tail(body):
    body["messages"][-1]["content"] = "u4 " + "x" * 2500
    return body


def test_a_trailing_string_turn_is_converted_when_no_thinking_block_exists():
    layer, out, ctx, sink = two_calls(turns(3), _str_tail(turns(4)))
    assert ctx.applied
    assert out["messages"][-1]["content"] == [
        {"type": "text", "text": "u4 " + "x" * 2500, "cache_control": CC}]


def test_with_a_thinking_block_in_history_nothing_is_rewritten_and_the_marker_steps_back():
    def withthink(b):
        b["messages"][1]["content"].insert(0, {"type": "thinking", "thinking": "t", "signature": "s"})
        return b
    cur = _str_tail(withthink(turns(4)))
    layer, out, ctx, sink = two_calls(withthink(turns(3)), cur)
    assert ctx.applied
    assert out["messages"][-1]["content"] == cur["messages"][-1]["content"]      # the str is untouched
    assert out["messages"][-2]["content"][-1]["cache_control"] == CC            # one block earlier
    assert all("cache_control" not in b for b in out["messages"][1]["content"])  # never on thinking


def test_shadow_decides_and_records_but_never_changes_the_body():
    layer, out, ctx, sink = two_calls(turns(3), turns(4), env=SHADOW)
    ev = sink.events[0]
    assert ctx.reason == "ok" and ctx.applied is False
    assert ev.action == "shadow" and ev.applied is False and ev.detail["stable_segments"] == 7
    assert cp.count_breakpoints(out) == 0


def test_every_off_switch_works():
    for env, hdr in ((ON, {"x-cheaper-layers-off": "delta"}), (ON, {"x-cheaper-layers-off": "all"}),
                     ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None), ({"CHEAPER_LAYER_DELTA": "yes"}, None)):
        layer = dc.DeltaLayer()
        b = turns(3)
        out, ctx = layer.pre_forward(b, session="s", env=env, headers=hdr)
        assert out is b and ctx is None and len(layer.tracker) == 0
    layer = dc.DeltaLayer()
    out, ctx = layer.pre_forward(turns(3), session="s", env=ON, headers={"x-cheaper-layers-off": "hoist"})
    assert ctx is not None                                 # another layer's name does not kill this one
