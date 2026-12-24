"""cache_prefix: the engine under the delta and hoist layers."""

import copy
import json
from array import array

import pytest

import cache_prefix as cp
import layer_kit as lk
from layer_fixtures import blk, system_blocks, tool, turns


# ---- minimum cacheable length (provider docs table, 2026-12-21) ------------------------

@pytest.mark.parametrize("model,n", [
    ("claude-fable-5-2", 512), ("claude-fable-5", 512), ("claude-mythos-5-1", 512),
    ("claude-opus-5-5", 512), ("claude-opus-5", 512), ("claude-sonnet-5-5", 512),
    ("claude-haiku-5-5", 512),
    ("claude-sonnet-5", 1024), ("claude-sonnet-4-6", 1024), ("claude-opus-4-8", 1024),
    ("claude-opus-4-1", 1024),
    ("claude-mythos-preview", 2048), ("claude-opus-4-7", 2048),
    ("claude-opus-4-6", 4096), ("claude-opus-4-5-20251101", 4096),
    ("claude-haiku-4-5-20251001", 4096),
    ("some-future-model", 4096), ("", 4096), (None, 4096),
])
def test_min_cacheable_tokens(model, n):
    assert cp.min_cacheable_tokens(model) == n


def test_sonnet_5_and_5_5_are_not_confused():
    assert cp.min_cacheable_tokens("claude-sonnet-5") == 1024
    assert cp.min_cacheable_tokens("claude-sonnet-5-5") == 512


# ---- counting the client's own breakpoints ---------------------------------------------

def test_count_breakpoints_every_place_one_can_live():
    b = turns(1, system=[{**blk("s"), "cache_control": {"type": "ephemeral"}}],
              tools=[{**tool(), "cache_control": {"type": "ephemeral"}}])
    b["messages"][0]["content"][0]["cache_control"] = {"type": "ephemeral"}
    b["cache_control"] = {"type": "ephemeral"}
    assert cp.count_breakpoints(b) == 4
    assert cp.count_breakpoints(turns(1)) == 0


def test_count_breakpoints_sees_one_nested_in_a_tool_result():
    b = turns(0)
    b["messages"][0]["content"] = [{"type": "tool_result", "tool_use_id": "t", "content": [
        {"type": "text", "text": "r", "cache_control": {"type": "ephemeral"}}]}]
    assert cp.count_breakpoints(b) == 1


# ---- analysis and digests --------------------------------------------------------------

def test_segment_order_is_tools_then_system_then_messages():
    an = cp.analyze(turns(1, system=system_blocks(50), tools=[tool("a"), tool("b")]))
    assert [(s.kind, s.region) for s in an.segs] == [
        ("tool", "head"), ("tool", "head"), ("system", "head"),
        ("message", "conv"), ("message", "conv"), ("message", "conv")]
    assert an.head_len == 3 and len(an.digests) == 6 and an.model == "claude-sonnet-5-5"


def test_the_cache_control_key_is_not_part_of_a_digest():
    plain = cp.analyze(turns(1))
    marked = turns(1)
    marked["messages"][1]["content"][0]["cache_control"] = {"type": "ephemeral"}
    assert list(cp.analyze(marked).digests) == list(plain.digests)


def test_position_is_part_of_the_digest():
    a = {"model": "m", "messages": [
        {"role": "user", "content": [blk("same")]}, {"role": "user", "content": [blk("same")]}]}
    d = cp.analyze(a).digests
    assert d[0] != d[1]


def test_a_content_change_changes_only_that_digest():
    a, b = turns(2), turns(2)
    b["messages"][2]["content"][0]["text"] = "changed"
    da, db = cp.analyze(a).digests, cp.analyze(b).digests
    assert [i for i in range(len(da)) if da[i] != db[i]] == [2]


def test_str_content_and_a_one_block_list_are_distinct_segments():
    s = {"model": "m", "messages": [{"role": "user", "content": "hello"}]}
    l = {"model": "m", "messages": [{"role": "user", "content": [blk("hello")]}]}
    assert cp.analyze(s).segs[0].convertible and not cp.analyze(s).segs[0].markable
    assert cp.analyze(l).segs[0].markable
    assert cp.analyze(s).digests[0] != cp.analyze(l).digests[0]


def test_empty_and_thinking_blocks_are_not_markable():
    b = {"model": "m", "messages": [{"role": "assistant", "content": [
        {"type": "thinking", "thinking": "t", "signature": "s"}, blk("  "), blk("ok")]}]}
    an = cp.analyze(b)
    assert [s.markable for s in an.segs] == [False, False, True]
    assert an.has_thinking_blocks is True
    assert cp.last_usable_before(an, 3) == 2
    assert cp.last_usable_before(an, 2) is None          # nothing earlier can carry it


def test_last_usable_before_respects_convertibility_only_without_thinking():
    b = {"model": "m", "messages": [{"role": "user", "content": [blk("a b c")]},
                                    {"role": "user", "content": "plain string"}]}
    an = cp.analyze(b)
    assert cp.last_usable_before(an, 2) == 1             # the str is convertible
    b["messages"].insert(0, {"role": "assistant", "content": [
        {"type": "thinking", "thinking": "t", "signature": "s"}]})
    an2 = cp.analyze(b)
    assert cp.last_usable_before(an2, 3) == 1            # the str is NOT usable: stand back one


def test_common_prefix():
    assert cp.common_prefix(array("Q", [1, 2, 3]), array("Q", [1, 2, 9, 4])) == 2
    assert cp.common_prefix(array("Q"), array("Q", [1])) == 0
    assert cp.common_prefix(array("Q", [1, 2]), array("Q", [1, 2])) == 2


# ---- placing a breakpoint --------------------------------------------------------------

def _seg(body, kind, i=0, j=None):
    return next(s for s in cp.analyze(body).segs if s.kind == kind and s.i == i and s.j == j)


def test_mark_a_message_block_copies_only_the_path():
    b = turns(2)
    before = json.dumps(b, sort_keys=True)
    out = cp.mark(b, _seg(b, "message", 3, 0), True)
    assert json.dumps(b, sort_keys=True) == before                       # input untouched
    assert out["messages"][3]["content"][0]["cache_control"] == {"type": "ephemeral"}
    assert out["messages"][0] is b["messages"][0] and out["messages"][4] is b["messages"][4]
    assert out["messages"][3] is not b["messages"][3]
    assert cp.count_breakpoints(out) == 1


def test_mark_a_tool_and_a_system_block():
    b = turns(0, system=system_blocks(50), tools=[tool("a"), tool("b")])
    t = cp.mark(b, _seg(b, "tool", 1), True)
    assert t["tools"][1]["cache_control"] and "cache_control" not in t["tools"][0]
    assert t["system"] is b["system"] and t["messages"] is b["messages"]
    s = cp.mark(b, _seg(b, "system", 0), True)
    assert s["system"][0]["cache_control"] and s["tools"] is b["tools"]


def test_mark_converts_a_str_only_when_allowed():
    b = {"model": "m", "system": "be brief", "messages": [{"role": "user", "content": "hi there"}]}
    seg_s, seg_m = _seg(b, "system"), _seg(b, "message", 0)
    assert cp.mark(b, seg_s, False) is None and cp.mark(b, seg_m, False) is None
    s = cp.mark(b, seg_s, True)
    assert s["system"] == [{"type": "text", "text": "be brief", "cache_control": {"type": "ephemeral"}}]
    m = cp.mark(b, seg_m, True)
    assert m["messages"][0]["content"] == [
        {"type": "text", "text": "hi there", "cache_control": {"type": "ephemeral"}}]
    assert b["system"] == "be brief" and b["messages"][0]["content"] == "hi there"


def test_mark_refuses_a_block_that_already_carries_one():
    b = turns(0)
    b["messages"][0]["content"][0]["cache_control"] = {"type": "ephemeral"}
    assert cp.mark(b, _seg(b, "message", 0, 0), True) is None


# ---- per-session state -----------------------------------------------------------------

def test_tracker_is_bounded_and_keeps_counters_across_commits():
    t = cp.PrefixTracker(max_sessions=3)
    an = cp.analyze(turns(1))
    for i in range(10):
        t.commit(f"s{i}", an, 1.0)
    assert len(t) == 3 and t.get("s0") is None and t.get("s9") is not None
    c = t.counters("s9", "delta")
    c.applied = 4
    t.commit("s9", an, 2.0)
    assert t.counters("s9", "delta").applied == 4 and t.get("s9").ts == 2.0
    assert t.counters("never", "delta").applied == 0


def test_tracker_state_is_eight_bytes_per_segment():
    an = cp.analyze(turns(40))
    assert an.digests.itemsize == 8 and len(an.digests) == 81


# ---- usage accounting ------------------------------------------------------------------

def _t():
    t = cp.PrefixTracker()
    t.commit("s", cp.analyze(turns(1)), 1.0)
    return t


def test_record_usage_estimate_is_net_of_the_write_premium():
    t = _t()
    obs, est = cp.record_usage(t, "delta", "s", True,
                               {"cache_read": 10000, "cache_create_5m": 400, "cache_create_1h": 100,
                                "input_tokens": 50})
    assert obs == {"cache_read": 10000, "cache_create_5m": 400, "cache_create_1h": 100,
                   "input_tokens": 50}
    assert est == round(9000 - 100 - 100)


@pytest.mark.parametrize("model,saved", [("claude-opus-5-6", 9500), ("claude-fable-5-2", 9750),
                                         ("claude-sonnet-4-6", 9000), ("mystery-model", 9000), (None, 9000)])
def test_the_estimate_uses_the_catalog_read_ratio_of_the_served_model(model, saved):
    assert cp.record_usage(_t(), "delta", "s", True, {"cache_read": 10000}, model=model)[1] == saved


def test_the_model_travels_from_the_request_to_the_usage_estimate():
    class Always(cp.CacheLayer):
        LAYER = "delta"

        def decide(self, an, cb, prev, session, now):
            return {"reason": "ok", "boundary": 0}

    layer, sink = Always(), lk.MemorySink()
    for _ in range(2):
        _, ctx = layer.pre_forward({**turns(2), "model": "claude-opus-5-6"}, session="s",
                                   env={"CHEAPER_LAYER_DELTA": "on"})
    layer.post_usage(ctx, {"cache_read": 10000}, sink=sink)
    assert [e.est_tokens_avoided for e in sink.events] == [9500]


def test_record_usage_makes_no_estimate_for_an_unmarked_call_or_unknown_reads():
    t = _t()
    assert cp.record_usage(t, "delta", "s", False, {"cache_read": 500})[1] is None
    assert cp.record_usage(t, "delta", "s", True, {"cache_read": None})[1] is None
    assert cp.record_usage(t, "delta", "s", True, {"cache_read": True})[0]["cache_read"] is None
    assert cp.record_usage(t, "delta", "s", True, None) == (None, None)
    assert cp.record_usage(t, "delta", "s", True, "x") == (None, None)


def test_two_marked_calls_with_no_reads_turn_the_layer_off_for_the_session():
    t = _t()
    zero = {"cache_read": 0, "cache_create_5m": 100}
    cp.record_usage(t, "delta", "s", True, zero)        # first marked call: a write is expected
    assert t.counters("s", "delta").disabled is False
    cp.record_usage(t, "delta", "s", True, zero)        # streak 1
    assert t.counters("s", "delta").disabled is False
    cp.record_usage(t, "delta", "s", True, zero)        # streak 2
    assert t.counters("s", "delta").disabled is True
    assert t.counters("s", "hoist").disabled is False   # per layer, not per session


def test_a_read_resets_the_streak_and_an_unknown_read_changes_nothing():
    t = _t()
    z = {"cache_read": 0}
    cp.record_usage(t, "delta", "s", True, z)
    cp.record_usage(t, "delta", "s", True, z)           # streak 1
    cp.record_usage(t, "delta", "s", True, {"cache_read": None})   # unknown: untouched
    cp.record_usage(t, "delta", "s", True, {"cache_read": 900})    # reset
    cp.record_usage(t, "delta", "s", True, z)           # streak 1 again
    assert t.counters("s", "delta").zero_streak == 1 and not t.counters("s", "delta").disabled


def test_copying_a_body_does_not_change_its_analysis():
    b = turns(2, system=system_blocks(60), tools=[tool()])
    assert list(cp.analyze(copy.deepcopy(b)).digests) == list(cp.analyze(b).digests)
