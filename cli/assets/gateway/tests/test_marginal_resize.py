"""The `resize` layer (marginal_resize.py): what it drops, what it never touches, and the money.

Until the layer's name is in `layer_kit.LAYERS` (the last commit of the PR), `layer_mode("resize")`
answers `off` for everything, so a shadow or keep-set test would pass over nothing. The autouse
fixture adds the name for these tests, and the ON control in each pair asserts the body CHANGED.

Fixture rate sheet (hand-computed expectations below):

    base sheet   in 1.00  out 5.00  cacheRead 0.10  cacheWrite 1.25
    long sheet   in 2.00  out 10.00 cacheRead 0.20  cacheWrite 2.50   (over 100,000 tokens)
"""

from __future__ import annotations

import json
import os

import cache_prefix as cp
import layer_kit as lk
import marginal_resize as mr
import pricing
import pytest
from layer_fixtures import blk, system_blocks, tool

NOW = 1_000_000.0
ENTRY = {
    "id": "tier-test-1", "in": 1.0, "out": 5.0, "cacheRead": 0.1, "cacheWrite": 1.25,
    "cacheWrite1h": None,
    "longContext": {"over": 100000, "in": 2.0, "out": 10.0, "cacheRead": 0.2},
}
ON = {"CHEAPER_LAYER_RESIZE": "on"}
SHADOW = {"CHEAPER_LAYER_RESIZE": "shadow"}


@pytest.fixture(autouse=True)
def named(monkeypatch):
    monkeypatch.setattr(lk, "LAYERS", tuple(dict.fromkeys(lk.LAYERS + ("resize",))))


def agent_body(pairs=20, chars=25000, overrides=None, names=None, model="claude-haiku-5-5"):
    """An agent transcript: the task, then `pairs` (tool_use, tool_result) pairs, then two text
    turns. Result i sits at message index 2 + 2*i. `overrides[i]` edits result i; `names[i]`
    renames the tool of pair i."""
    overrides, names = overrides or {}, names or {}
    msgs = [{"role": "user", "content": [blk("Fix the bug. FIRSTMSG")]}]
    for i in range(pairs):
        msgs.append({"role": "assistant", "content": [
            {"type": "tool_use", "id": f"t{i}", "name": names.get(i, "Read"), "input": {"path": f"f{i}"}}]})
        r = {"type": "tool_result", "tool_use_id": f"t{i}", "content": f"R{i}-SECRETTEXT " + "x" * chars}
        r.update(overrides.get(i, {}))
        msgs.append({"role": "user", "content": [r]})
    msgs.append({"role": "assistant", "content": [blk("Done reading.")]})
    msgs.append({"role": "user", "content": [blk("Now summarise.")]})
    return {"model": model, "max_tokens": 1024, "system": system_blocks(3000), "tools": [tool()],
            "messages": msgs}


def extend(body, i, chars=25000):
    msgs = list(body["messages"])
    msgs.append({"role": "assistant", "content": [
        {"type": "tool_use", "id": f"x{i}", "name": "Read", "input": {"path": "p"}}]})
    msgs.append({"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": f"x{i}", "content": f"X{i}-SECRETTEXT " + "y" * chars}]})
    msgs.append({"role": "assistant", "content": [blk("noted")]})
    msgs.append({"role": "user", "content": [blk(f"continue {i}")]})
    return {**body, "messages": msgs}


def anchor(tracker, body, session="s", ratio=0.25, ts=NOW - 10, growth=0.0, spend=0.0):
    s = tracker.ensure(session)
    chars = mr.body_chars(body)
    s.anchor_chars, s.anchor_tokens = chars, int(chars * ratio)
    s.anchor_ts, s.cf_tokens, s.growth, s.spend = ts, s.anchor_tokens, growth, spend
    return s


def usage_for(chars, ratio=0.25, out=800, fresh=500):
    total = int(chars * ratio)
    return {"input_tokens": fresh, "cache_read": total - fresh, "cache_create_5m": 0,
            "cache_create_1h": 0, "output_tokens": out}


def run(body, env=ON, tracker=None, session="s", sink=None, now=NOW, entry=ENTRY, model="m",
        headers=None, provider="anthropic"):
    return mr.pre_forward(body, provider=provider, headers=headers, session=session, sink=sink,
                          env=env, model=model,
                          tracker=mr.ResizeTracker() if tracker is None else tracker, now=now,
                          entry=entry)


def pointers(out):
    return [mi for mi, m in enumerate(out["messages"])
            for b in (m["content"] if isinstance(m["content"], list) else [])
            if isinstance(b, dict) and b.get("type") == "tool_result"
            and isinstance(b.get("content"), str) and b["content"].startswith(mr.POINTER_PREFIX)]


def event(sink, action_prefix=""):
    return [e for e in sink.events if e.action.startswith(action_prefix)]


# ------------------------------------------------- a low-value block goes, a high-value one stays


def test_the_on_control_changes_the_body_and_shadow_does_not():
    body = agent_body()
    tr_on, tr_sh = mr.ResizeTracker(), mr.ResizeTracker()
    anchor(tr_on, body), anchor(tr_sh, body)
    out_on, ctx_on = run(body, ON, tr_on)
    out_sh, ctx_sh = run(body, SHADOW, tr_sh)
    assert out_on is not body and ctx_on.applied and pointers(out_on)
    assert out_sh is body and not ctx_sh.applied               # a shadow run does not touch the request
    assert ctx_sh.plan.apply and ctx_sh.plan.reason == "ok"    # ... but it did decide to drop
    assert tr_sh.get("s").memo == {} and tr_on.get("s").memo   # and it remembered nothing


def test_a_low_value_old_result_is_replaced_and_high_value_blocks_survive():
    body = agent_body(overrides={3: {"is_error": True}, 5: {"cache_control": {"type": "ephemeral"}}})
    before = json.dumps(body, sort_keys=True)
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = run(body, ON, tr)
    assert out is not body
    first = out["messages"][2]["content"][0]                    # the oldest ordinary result
    assert first["content"].startswith(mr.POINTER_PREFIX) and "SECRETTEXT" not in first["content"]
    assert first["tool_use_id"] == "t0" and first["type"] == "tool_result"
    assert out["messages"][8] == body["messages"][8]            # the error result (i=3), old and large
    assert out["messages"][12] == body["messages"][12]          # the caller-marked result (i=5)
    n = len(body["messages"])
    for mi in range(n - mr.RECENT_MESSAGES, n):                 # the newest messages: untouched
        assert out["messages"][mi] == body["messages"][mi]
    assert out["messages"][0] == body["messages"][0]            # the task
    assert out["system"] is body["system"] and out["tools"] is body["tools"]
    assert [m["role"] for m in out["messages"]] == [m["role"] for m in body["messages"]]
    assert json.dumps(body, sort_keys=True) == before           # the caller's own body is never mutated


def test_the_lowest_value_blocks_go_first_and_stop_once_the_target_is_reached():
    body = agent_body()
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = run(body, ON, tr)
    dropped = pointers(out)
    eligible = [2 + 2 * i for i in range(15)]                   # results older than the recent window
    assert dropped == sorted(dropped) and dropped == eligible[:len(dropped)]   # oldest first, no gaps
    assert 0 < len(dropped) < len(eligible)                     # it stops: it sheds to the target
    ratio = tr.get("s").anchor_tokens / tr.get("s").anchor_chars
    assert mr.body_chars(out) * ratio <= 100000 * mr.TARGET_FRACTION + 6500   # back under `over`, with room


def test_density_falls_with_age_and_the_recent_window_is_never_a_candidate():
    sc = mr.scan(agent_body())
    assert [c.mi for c in sc.cands] == [2 + 2 * i for i in range(15)]
    dens = [c.density for c in sc.cands]                        # listed oldest message first
    assert dens == sorted(dens) and len(set(dens)) == len(dens)  # older = strictly lower value density
    assert dens[0] < dens[-1] <= mr.PRIOR_TOOL_RESULT
    assert sc.kept["recent"] == 5 and all(c.age >= mr.RECENT_MESSAGES for c in sc.cands)


@pytest.mark.parametrize("name,override", [
    ("error", {"is_error": True}),
    ("caller_marked", {"cache_control": {"type": "ephemeral"}}),
    ("non_text", {"content": [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                            "data": "AAAA"}}]}),
    ("caller_marked", {"content": "cheaper:keep " + "x" * 25000}),
    ("unmatched", {"tool_use_id": "no-such-tool-use"}),
    ("small", {"content": "tiny"}),
])
def test_keep_set_blocks_are_never_dropped(name, override):
    body = agent_body(overrides={0: override})
    tr = mr.ResizeTracker()
    anchor(tr, body)
    sink = lk.MemorySink()
    out, ctx = run(body, ON, tr, sink=sink)
    assert out is not body and pointers(out)                    # the layer DID act on the others
    assert out["messages"][2] == body["messages"][2]            # the oldest block, spared
    assert 2 not in pointers(out) and 4 in pointers(out)
    assert event(sink)[0].detail["kept"][name] >= 1


def test_a_tool_named_in_the_keep_env_is_never_dropped():
    body = agent_body(names={0: "Secret"})
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, _ = run(body, {**ON, mr.ENV_KEEP_TOOLS: "Secret, Other"}, tr)
    assert out["messages"][2] == body["messages"][2] and 4 in pointers(out)


def test_a_thinking_block_anywhere_means_the_whole_request_is_skipped():
    body = agent_body()
    body["messages"][1]["content"] = [{"type": "thinking", "thinking": "hmm", "signature": "sig"}] + \
        body["messages"][1]["content"]
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = run(body, ON, tr)
    assert out is body and ctx.plan.reason == "thinking"


@pytest.mark.parametrize("think,expected", [
    ({"type": "enabled", "budget_tokens": 2048}, "thinking"),
    ({"type": "adaptive"}, "thinking"),
    ({"type": "disabled"}, "ok"),
])
def test_requested_thinking_stands_the_layer_down(think, expected):
    body = agent_body()
    body["thinking"] = think
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = run(body, ON, tr)
    assert ctx.plan.reason == expected
    assert (out is body) == (expected != "ok")


def test_a_context_management_edit_already_on_the_body_stands_the_layer_down():
    body = agent_body()
    body["context_management"] = {"edits": [{"type": "clear_tool_uses_20250919"}]}
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = run(body, ON, tr)
    assert out is body and ctx.plan.reason == "trim_active"


# ------------------------------------------------------------ the same bytes on every later turn


def test_a_second_turn_reproduces_the_first_turns_drops_byte_for_byte():
    body1 = agent_body()
    tr = mr.ResizeTracker()
    anchor(tr, body1)
    out1, ctx1 = run(body1, ON, tr)
    assert pointers(out1)
    mr.post_usage(ctx1, usage_for(ctx1.chars_sent), tracker=tr, now=NOW)
    body2 = extend(body1, 0)
    sink = lk.MemorySink()
    out2, ctx2 = run(body2, ON, tr, sink=sink, now=NOW + 5)
    n1 = len(out1["messages"])
    assert json.dumps(out2["messages"][:n1], sort_keys=True) == json.dumps(out1["messages"], sort_keys=True)
    assert ctx2.memo_hits == len(pointers(out1)) and out2 is not body2
    assert event(sink)[0].detail["memo_hits"] == ctx2.memo_hits


def test_the_same_input_gives_the_same_output():
    body = agent_body()
    outs = []
    for _ in range(2):
        tr = mr.ResizeTracker()
        anchor(tr, body)
        outs.append(json.dumps(run(body, ON, tr)[0], sort_keys=True))
    assert outs[0] == outs[1]


def test_a_block_that_changed_or_moved_is_left_alone_and_counted_stale():
    body1 = agent_body()
    tr = mr.ResizeTracker()
    anchor(tr, body1)
    out1, ctx1 = run(body1, ON, tr)
    mr.post_usage(ctx1, usage_for(ctx1.chars_sent), tracker=tr, now=NOW)
    body2 = extend(body1, 0)
    body2["messages"][2] = {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t0", "content": "EDITED " + "z" * 25000}]}
    sink = lk.MemorySink()
    out2, _ = run(body2, ON, tr, sink=sink, now=NOW + 5)
    assert out2["messages"][2] == body2["messages"][2]          # not matched byte for byte: untouched
    assert event(sink)[0].detail["memo_stale"] == 1


def test_tightening_with_spend_only_adds_drops_it_never_undoes_one():
    body1 = agent_body()
    tr = mr.ResizeTracker()
    anchor(tr, body1)
    out1, ctx1 = run(body1, ON, tr)
    d1 = set(pointers(out1))
    mr.post_usage(ctx1, usage_for(ctx1.chars_sent), tracker=tr, now=NOW)
    tr.get("s").spend = 100.0                                   # the session got expensive
    body2 = extend(body1, 0, chars=60000)
    out2, ctx2 = run(body2, ON, tr, now=NOW + 5)
    d2 = set(pointers(out2))
    assert d1 <= d2 and len(d2) > len(d1)


def test_the_threshold_rises_with_spend_and_with_the_long_context_premium():
    t0, t1, t5 = (mr.theta_for(ENTRY, s) for s in (0.0, 1.0, 5.0))
    assert t0 == pytest.approx(0.16)                            # 0.11 + 0.05 * (2x premium - 1)
    assert t1 == pytest.approx(0.192) and t5 == pytest.approx(0.32)   # x (1 + spend / $5)
    assert t0 < t1 < t5 <= mr.THETA_MAX
    assert mr.theta_for(ENTRY, 1e9) == mr.THETA_MAX
    five_x = {**ENTRY, "in": 0.1, "longContext": {**ENTRY["longContext"], "in": 0.5}}
    assert mr.theta_for(five_x, 0.0) == pytest.approx(0.31)     # haiku-5-5's 5x premium
    assert mr.theta_for(five_x, 0.0) > t0


def test_the_value_threshold_binds_and_a_rising_spend_admits_more_blocks():
    # 0.45 tokens per char makes the request big enough that the target needs 13 results; at spend 0
    # only the 11 results old enough to be low value are eligible, so it cannot reach the target and
    # drops NOTHING; at $5 of spend the threshold doubles, all 15 are eligible and it fires.
    body = agent_body()

    def go(spend):
        tr = mr.ResizeTracker()
        anchor(tr, body, ratio=0.45, spend=spend)
        sink = lk.MemorySink()
        out, ctx = run(body, ON, tr, sink=sink)
        return out, ctx, event(sink)[0].detail
    out0, ctx0, d0 = go(0.0)
    assert out0 is body and ctx0.plan.reason == "insufficient"
    assert d0["candidates"] == 15 and d0["eligible"] == 11      # the 4 youngest are held back by value
    out5, ctx5, d5 = go(5.0)
    assert out5 is not body and ctx5.plan.reason == "ok" and d5["eligible"] == 15
    assert set(pointers(out5)) <= {2 + 2 * i for i in range(15)} and len(pointers(out5)) > 11


@pytest.mark.parametrize("kind,reason", [("thinking", "thinking"), ("trim", "trim_active")])
def test_once_a_memo_exists_a_later_stand_down_keeps_it_applied_and_adds_no_drop(kind, reason):
    # the model's thinking (or the provider's clearing) was produced against the DROPPED history, so
    # sending the original history back would be the earlier-message change the provider refuses
    body1 = agent_body()
    tr = mr.ResizeTracker()
    anchor(tr, body1)
    out1, ctx1 = run(body1, ON, tr)
    d1 = pointers(out1)
    assert d1
    mr.post_usage(ctx1, usage_for(ctx1.chars_sent), tracker=tr, now=NOW)
    body2 = extend(body1, 0, chars=60000)                       # big enough that a NEW drop would fire
    if kind == "thinking":
        body2["thinking"] = {"type": "adaptive"}
    else:
        body2["context_management"] = {"edits": [{"type": "clear_tool_uses_20250919"}]}
    out2, ctx2 = run(body2, ON, tr, now=NOW + 5)
    assert ctx2.plan.reason == reason and ctx2.applied and out2 is not body2
    assert pointers(out2) == d1                                  # the same blocks, and no more
    assert json.dumps(out2["messages"][:len(out1["messages"])], sort_keys=True) == \
        json.dumps(out1["messages"], sort_keys=True)


# ------------------------------------------------------------- when it must do nothing


def test_under_the_threshold_nothing_happens():
    body = agent_body(pairs=3, chars=2000)
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = run(body, ON, tr)
    assert out is body and ctx.plan.reason == "under_threshold"


def test_an_unreachable_target_drops_nothing_rather_than_dropping_part():
    body = agent_body(overrides={i: {"is_error": True} for i in range(20)})
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = run(body, ON, tr)
    assert out is body and ctx.plan.reason == "insufficient"


def test_a_warm_cache_with_fast_growth_makes_the_drop_net_negative_and_a_cold_one_does_not():
    body = agent_body()
    warm = mr.ResizeTracker()
    anchor(warm, body, growth=5000.0, ts=NOW - 10)
    sink = lk.MemorySink()
    out, ctx = run(body, ON, warm, sink=sink)
    d = event(sink)[0].detail
    assert out is body and ctx.plan.reason == "net_negative"
    assert d["warm"] is True and d["rewrite_usd"] > 0 and d["est_net_usd"] < mr.MIN_NET_USD
    cold = mr.ResizeTracker()
    anchor(cold, body, growth=5000.0, ts=NOW - 400)             # past the 300 s cache lifetime
    out2, ctx2 = run(body, ON, cold)
    assert out2 is not body and ctx2.plan.reason == "ok"


def test_an_explicit_empty_tracker_is_used_and_the_module_global_is_not():
    # ResizeTracker defines __len__, so an empty one is falsy: `tracker or _TRACKER` used to
    # discard it and write the session into the process-wide tracker instead.
    tr = mr.ResizeTracker()
    assert len(tr) == 0 and not tr
    body = agent_body()
    out, ctx = mr.pre_forward(body, session="only-in-this-tracker", env=ON, model="m",
                              tracker=tr, now=NOW, entry=ENTRY)
    assert tr.get("only-in-this-tracker") is not None
    assert mr._TRACKER.get("only-in-this-tracker") is None
    mr.post_usage(ctx, usage_for(mr.body_chars(body)), tracker=tr, now=NOW)
    assert tr.get("only-in-this-tracker").anchor_tokens == int(mr.body_chars(body) * 0.25)
    assert mr._TRACKER.get("only-in-this-tracker") is None


def test_no_anchor_means_no_action_and_the_first_usage_creates_one():
    body = agent_body()
    tr = mr.ResizeTracker()
    out, ctx = run(body, ON, tr)
    assert out is body and ctx.plan.reason == "no_anchor"
    mr.post_usage(ctx, usage_for(mr.body_chars(body)), tracker=tr, now=NOW)
    s = tr.get("s")
    assert s.anchor_tokens == int(mr.body_chars(body) * 0.25) and s.anchor_chars == mr.body_chars(body)
    out2, ctx2 = run(body, ON, tr, now=NOW + 5)
    assert out2 is not body and ctx2.plan.reason == "ok"


@pytest.mark.parametrize("kw,reason", [
    ({"provider": "openai"}, "provider"),
    ({"session": ""}, "no_session"),
    ({"entry": {k: v for k, v in ENTRY.items() if k != "longContext"}}, "no_tier"),
])
def test_ineligible_requests_are_skipped_with_a_reason(kw, reason):
    body = agent_body()
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = run(body, ON, tr, **kw)
    assert out is body and ctx.plan.reason == reason


def test_off_is_free_and_the_kill_switches_win():
    body = agent_body()
    assert run(body, {}) == (body, None)
    assert run(body, ON, headers={"x-cheaper-layers-off": "resize"}) == (body, None)
    assert run(body, ON, headers={"x-cheaper-layers-off": "all"}) == (body, None)
    assert run(body, {**ON, lk.ENV_DISABLE_ALL: "1"}) == (body, None)


def test_the_layer_is_invisible_until_its_name_is_in_the_tuple(monkeypatch):
    monkeypatch.setattr(lk, "LAYERS", tuple(n for n in lk.LAYERS if n != "resize"))
    body = agent_body()
    assert run(body, ON) == (body, None)


@pytest.mark.parametrize("junk", [
    None, [], "x", 5, {}, {"model": "m"}, {"model": "m", "messages": "nope"},
    {"model": "m", "messages": [None, 3, "x", {"role": "user", "content": 7}] * 40},
    {"model": "m", "messages": [{"role": "user", "content": [None, 5, {"type": "tool_result"}]}] * 80},
])
def test_garbage_never_raises_and_never_changes_the_caller_body(junk):
    tr = mr.ResizeTracker()
    s = tr.ensure("s")
    s.anchor_tokens, s.anchor_chars, s.anchor_ts = 200000, 400000, NOW - 5
    out, ctx = run(junk, ON, tr)
    assert out is junk or out == junk
    mr.post_usage(ctx, {"input_tokens": "x"}, tracker=tr)       # and the callback is just as safe


def test_a_full_memo_stops_new_drops_instead_of_growing(monkeypatch):
    monkeypatch.setattr(mr, "MAX_MEMO", 2)
    body = agent_body()
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = run(body, ON, tr)
    assert out is body and ctx.plan.reason == "memo_full" and tr.get("s").memo == {}


# ------------------------------------------------------------------------------ the money


def make_ctx(**kw):
    base = dict(mode="on", applied=True, session="s", plan=mr.ResizePlan(True, "ok"), entry=ENTRY,
                model="m", chars_sent=1000, elided_est_tokens=20000, prev_cf_tokens=100000,
                prev_anchor_ts=NOW - 10)
    base.update(kw)
    return mr.ResizeCtx(**base)


def observed(sink):
    return [e for e in sink.events if e.action == "observe"][-1]


def test_a_drop_that_lands_under_the_cliff_has_a_hand_computed_net_saving():
    # actual: base sheet, 79000 read + the 1500 it had to rewrite: 0.0005 + 0.0079 + 0.001875 + 0.005
    # counterfactual: 101000 tokens is over the cliff, long sheet, the cache would have held 100000:
    #                 0.001 + 0.02 + 500 * 2.5 / 1e6 + 0.01      net 0.03225 - 0.015275 = 0.016975
    sink = lk.MemorySink()
    usage = {"input_tokens": 500, "cache_read": 79000, "cache_create_5m": 1500, "cache_create_1h": 0,
             "output_tokens": 1000}
    mr.post_usage(make_ctx(), usage, sink=sink, tracker=mr.ResizeTracker(), now=NOW)
    e = observed(sink)
    assert e.detail["actual_usd"] == pytest.approx(0.015275)
    assert e.detail["counterfactual_usd"] == pytest.approx(0.03225)
    assert e.detail["net_usd"] == pytest.approx(0.016975)
    assert e.detail["crossed_back"] is True and e.detail["counterfactual_tokens"] == 101000
    assert e.est_tokens_avoided == 20000 and e.est_basis == mr.EST_BASIS


def test_a_drop_that_stays_over_the_cliff_and_rewrites_everything_is_a_reported_loss():
    # actual: 105500 tokens, long sheet, all of it written: 0.001 + 0.2625 + 0.01 = 0.2735
    # counterfactual: 125500, long sheet, 100000 read + 25000 written: 0.001+0.02+0.0625+0.01 = 0.0935
    sink = lk.MemorySink()
    usage = {"input_tokens": 500, "cache_read": 0, "cache_create_5m": 105000, "cache_create_1h": 0,
             "output_tokens": 1000}
    mr.post_usage(make_ctx(), usage, sink=sink, tracker=mr.ResizeTracker(), now=NOW)
    e = observed(sink)
    assert e.detail["net_usd"] == pytest.approx(-0.18) and e.detail["crossed_back"] is False
    assert e.est_tokens_avoided is None and e.est_basis is None      # a loss is never a saving


def test_a_cold_cache_counterfactual_rewrites_everything_too():
    sink = lk.MemorySink()
    usage = {"input_tokens": 500, "cache_read": 0, "cache_create_5m": 80500, "cache_create_1h": 0,
             "output_tokens": 1000}
    mr.post_usage(make_ctx(prev_anchor_ts=NOW - 900), usage, sink=sink, tracker=mr.ResizeTracker(), now=NOW)
    e = observed(sink)
    # actual: 500*1 + 80500*1.25 + 1000*5 = 0.0005 + 0.100625 + 0.005 = 0.106125 (base sheet, 81000 <= over)
    # counterfactual: 500*2 + 100500*2.5 + 1000*10 = 0.001 + 0.25125 + 0.01 = 0.26225
    assert e.detail["actual_usd"] == pytest.approx(0.106125)
    assert e.detail["counterfactual_usd"] == pytest.approx(0.26225)
    assert e.detail["net_usd"] == pytest.approx(0.156125)


def test_post_usage_updates_the_anchor_the_growth_and_the_session_spend():
    tr = mr.ResizeTracker()
    s = tr.ensure("s")
    s.anchor_tokens, s.anchor_chars = 60000, 240000
    ctx = make_ctx(applied=False, plan=mr.ResizePlan(False, "under_threshold"), chars_sent=300000)
    usage = {"input_tokens": 1000, "cache_read": 69000, "cache_create_5m": 0, "cache_create_1h": 0,
             "output_tokens": 2000}
    mr.post_usage(ctx, usage, tracker=tr, now=NOW)
    assert (s.anchor_tokens, s.anchor_chars, s.anchor_ts) == (70000, 300000, NOW)
    assert s.growth == 10000                                   # 70000 now minus 60000 before
    # spend: 1000*1 + 69000*0.1 + 2000*5 per million, base sheet since 70000 <= over
    assert s.spend == pytest.approx(0.001 + 0.0069 + 0.01)


def test_unknown_usage_stays_unknown_and_changes_nothing():
    tr = mr.ResizeTracker()
    s = tr.ensure("s")
    s.anchor_tokens, s.anchor_chars = 60000, 240000
    for usage in ({"input_tokens": None, "cache_read": 1, "cache_create_5m": 0, "cache_create_1h": 0},
                  {"input_tokens": True, "cache_read": 1, "cache_create_5m": 0, "cache_create_1h": 0},
                  {"input_tokens": -5, "cache_read": 1, "cache_create_5m": 0, "cache_create_1h": 0},
                  "not a mapping", None):
        mr.post_usage(make_ctx(), usage, sink=lk.MemorySink(), tracker=tr, now=NOW)
    assert (s.anchor_tokens, s.anchor_chars, s.spend) == (60000, 240000, 0.0)


def test_end_to_end_the_applied_call_records_a_positive_net_when_it_lands_under_the_cliff():
    body = agent_body()
    tr = mr.ResizeTracker()
    anchor(tr, body, growth=0.0)
    sink = lk.MemorySink()
    out, ctx = run(body, ON, tr, sink=sink)
    assert ctx.applied and ctx.elided_est_tokens > 0
    # the provider reports a prompt of ~90k with 2k freshly written (the new turn), nothing forced
    total = int(ctx.chars_sent * 0.25)
    usage = {"input_tokens": 500, "cache_read": total - 2500, "cache_create_5m": 2000,
             "cache_create_1h": 0, "output_tokens": 800}
    mr.post_usage(ctx, usage, sink=sink, tracker=tr, now=NOW)
    e = observed(sink)
    assert e.detail["crossed_back"] is True and e.detail["net_usd"] > 0 and e.est_tokens_avoided > 0


# --------------------------------------------------------------- privacy, latency, the real catalog


def test_no_prompt_text_reaches_an_event():
    body = agent_body()
    tr = mr.ResizeTracker()
    anchor(tr, body)
    sink = lk.MemorySink()
    out, ctx = run(body, ON, tr, sink=sink)
    mr.post_usage(ctx, usage_for(ctx.chars_sent), sink=sink, tracker=tr, now=NOW)
    text = json.dumps([e.to_dict() for e in sink.events], default=str)
    for secret in ("SECRETTEXT", "FIRSTMSG", "Fix the bug", "Done reading", "Now summarise"):
        assert secret not in text
    assert sink.events and all(e.layer == "resize" for e in sink.events)


def test_the_pointer_is_deterministic_and_carries_no_token_count():
    p = mr.pointer_for("Read", 1234)
    assert p == "[cheaper:resize] output of Read elided (1234 chars). Re-run the tool if it is needed."
    assert mr.pointer_for("x" * 200, 1).count("x") == 48         # a tool name is capped


def test_p95_overhead_on_a_100k_token_request_stays_far_under_the_budget():
    body = agent_body()
    assert mr.body_chars(body) * 0.25 > 100000
    sink = lk.MemorySink()
    for _ in range(40):
        tr = mr.ResizeTracker()
        anchor(tr, body)
        run(body, ON, tr, sink=sink)
    ms = [e.overhead_ms for e in sink.events]
    assert len(ms) == 40 and lk.p95(ms) < lk.LATENCY_BUDGET_MS


def test_the_real_catalog_gives_a_tier_to_exactly_one_claude_model_and_the_layer_reads_it():
    here = os.path.dirname(os.path.abspath(__file__))
    with open(os.path.join(here, "..", "app", "model_prices.json"), encoding="utf-8") as fh:
        models = json.load(fh)["models"]
    assert len(models) > 50
    tiered = sorted(m["id"] for m in models if str(m["id"]).startswith("claude-") and m.get("longContext"))
    assert tiered == ["claude-haiku-5-5"]                       # the whole reach of this layer on Anthropic
    entry = pricing.resolve_model("claude-haiku-5-5")
    assert entry["longContext"]["over"] == 100000
    body = agent_body(model="claude-haiku-5-5")
    tr = mr.ResizeTracker()
    anchor(tr, body)
    out, ctx = mr.pre_forward(body, session="s", env=ON, model="claude-haiku-5-5", tracker=tr,
                              now=NOW, entry=None)
    assert out is not body and ctx.plan.reason == "ok"          # resolved from the real catalog
