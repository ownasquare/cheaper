"""presence_adapt: an inert planner. The negative properties matter most: it stands down on every route,
model, class and request shape where a write would be a 400, a surprise or an unmeasured change, never
touches a caller's own value, never writes unless explicitly allowed, and never claims a saving it
has not proven against a control.
"""

import json
import math

import pytest

import layer_kit as lk
import presence_adapt as pa
from layers import Counters

ALLOW = {("openai", "gpt-x"): 0.0}
RATES = {"summarize": (0.40, 500), "explain": (0.40, 500), "review": (0.10, 500),
         "code_fix": (0.90, 900), "code_gen": (0.90, 900), "default": (0.90, 900)}
SHADOW = {"CHEAPER_LAYER_PRESENCE_ADAPT": "shadow"}
ON = {"CHEAPER_LAYER_PRESENCE_ADAPT": "on"}
SUM = "Summarize this report in three bullet points."
EXPLAIN = "Explain how a hash map works."
REVIEW = "Review this paragraph for tone."
FIX = "Fix the crash in this function."
GEN = "Write a function that parses a CSV line."
HELLO = "hello there"
SALT = "test-salt"
KEY_T = next(k for k in map(str, range(10000)) if pa.arm_for(k, SALT) == "treat")
KEY_C = next(k for k in map(str, range(10000)) if pa.arm_for(k, SALT) == "control")


def chat(text=SUM, model="gpt-x", **kw):
    return {"model": model, "messages": [{"role": "user", "content": text}], **kw}


def plan(b=None, **kw):
    args = dict(family="openai", served_model="gpt-x", tier="haiku", rates=RATES, allowed=ALLOW,
                unit_key=KEY_T, salt=SALT)
    args.update(kw)
    return pa.plan_presence(chat() if b is None else b, **args)


def run(b=None, env=SHADOW, **kw):
    sink = lk.MemorySink()
    args = dict(family="openai", served_model="gpt-x", tier="haiku", rates=RATES, allowed=ALLOW,
                unit_key=KEY_T, salt=SALT, sink=sink, env=env)
    args.update(kw)
    b = chat() if b is None else b
    out, ctx = pa.pre_forward(b, **args)
    return b, out, ctx, sink


def test_spec_an_off_topic_class_gets_a_higher_penalty_and_an_on_topic_class_does_not():
    hi, lo = plan(chat(SUM)), plan(chat(REVIEW))
    assert hi.apply and hi.target == 0.15 and hi.task_class == "summarize"
    assert not lo.apply and lo.reason == "class_not_flagged" and lo.target is None


@pytest.mark.parametrize("default,target", [(0.0, 0.15), (0.4, 0.55), (0.1, 0.25), (0.9, 1.0), (-0.5, -0.35)])
def test_the_target_is_the_provider_default_plus_the_step_capped_at_one(default, target):
    p = plan(allowed={("openai", "gpt-x"): default})
    assert p.apply and p.base == default and p.target == target and p.target <= pa.CAP


@pytest.mark.parametrize("default", [1.0, 1.5])
def test_a_default_at_or_above_the_cap_is_never_lowered(default):
    p = plan(allowed={("openai", "gpt-x"): default})
    assert not p.apply and p.reason == "at_cap" and p.target is None


def test_the_shipped_allow_list_is_empty_so_nothing_qualifies_by_default():
    assert pa.ALLOWED == {}
    p = pa.plan_presence(chat(), family="openai", served_model="gpt-x", tier="haiku", rates=RATES,
                         unit_key=KEY_T, salt=SALT)
    assert not p.apply and not p.eligible and p.reason == "not_allowed"


@pytest.mark.parametrize("family,model", [("xai", "gpt-x"), ("openai", "other"), ("openai", None)])
def test_only_the_listed_family_and_served_model_qualify(family, model):
    p = plan(family=family, served_model=model)
    assert not p.apply and p.reason == "not_allowed"


@pytest.mark.parametrize("bad", [True, "0", None, 3.0, float("nan"), -2.5])
def test_a_malformed_allow_list_default_means_not_allowed(bad):
    assert plan(allowed={("openai", "gpt-x"): bad}).reason == "not_allowed"


def test_a_passthrough_is_never_touched():
    assert plan(tier=None).reason == "passthrough"


@pytest.mark.parametrize("b", [None, [], {"model": "m"}, {"messages": "hi"}])
def test_a_body_without_a_message_list_stands_down(b):
    assert pa.plan_presence(b, family="openai", served_model="gpt-x", tier="haiku",
                            rates=RATES, allowed=ALLOW).reason == "no_messages"


@pytest.mark.parametrize("value", [0, 0.5, 1.5, -1, None])
def test_a_callers_own_value_is_never_touched(value):
    b, out, ctx, sink = run(chat(presence_penalty=value), env=ON, allow_write=True)
    assert out is b and ctx.plan.reason == "caller_value" and b["presence_penalty"] == value


@pytest.mark.parametrize("value,target", [(0.0, 0.15), (0.5, 0.65), (0.95, 1.0)])
def test_the_opt_in_may_raise_a_callers_value_below_the_cap(value, target):
    p = plan(chat(presence_penalty=value), raise_callers_value=True)
    assert p.apply and p.base == value and p.target == target


@pytest.mark.parametrize("value", [1.0, 1.5, -0.2, True, float("nan"), "0.1", None])
def test_the_opt_in_still_leaves_out_of_range_and_malformed_values_alone(value):
    p = plan(chat(presence_penalty=value), raise_callers_value=True)
    assert not p.apply and p.reason == "caller_value"


@pytest.mark.parametrize("text,reason", [(FIX, "critical_class"), (GEN, "critical_class"),
                                         (HELLO, "default_class")])
def test_critical_and_unclassified_requests_are_left_alone_even_when_the_table_flags_them(text, reason):
    p = plan(chat(text))
    assert not p.apply and p.reason == reason


@pytest.mark.parametrize("rate,n,flagged", [
    (0.25, 200, True), (0.2499, 200, False), (0.25, 199, False), (1.0, 500, True), (0.0, 500, False),
    (1.2, 500, False), (True, 500, False), (0.5, True, False), (float("nan"), 500, False)])
def test_a_class_is_flagged_only_by_enough_observations_and_a_high_enough_rate(rate, n, flagged):
    assert pa.class_flagged({"summarize": (rate, n)}, "summarize") is flagged


@pytest.mark.parametrize("table", [None, {}, {"summarize": "high"}, {"summarize": (0.9,)}, {"explain": (0.9, 900)}])
def test_a_missing_or_malformed_class_table_flags_nothing(table):
    assert not pa.class_flagged(table, "summarize")
    p = plan(rates=table)
    assert not p.apply and p.reason == "class_not_flagged"


def test_the_thresholds_are_the_documented_placeholders():
    assert (pa.STEP, pa.CAP, pa.RATE_THRESHOLD, pa.MIN_CLASS_N) == (0.15, 1.0, 0.25, 200)


def test_arm_is_a_stable_pure_function_of_the_key_and_the_salt():
    assert [pa.arm_for(k, SALT) for k in ("a", "b", "c")] == [pa.arm_for(k, SALT) for k in ("a", "b", "c")]
    assert any(pa.arm_for(str(k), "x") != pa.arm_for(str(k), "y") for k in range(200))


def test_the_split_follows_the_requested_share():
    arms = [pa.arm_for(str(k), SALT) for k in range(4000)]
    assert 0.45 < arms.count("treat") / len(arms) < 0.55
    assert {pa.arm_for(str(k), SALT, 0) for k in range(300)} == {"control"}
    assert {pa.arm_for(str(k), SALT, 1000) for k in range(300)} == {"treat"}
    assert pa.arm_for("k", SALT, -5) == "control" and pa.arm_for("k", SALT, 5000) == "treat"


def test_a_control_request_has_the_same_eligibility_but_no_write():
    t, c = plan(unit_key=KEY_T), plan(unit_key=KEY_C)
    assert (t.apply, t.arm, t.eligible) == (True, "treat", True)
    assert (c.apply, c.arm, c.eligible, c.reason) == (False, "control", True, "holdout_control")
    assert t.target == c.target == 0.15 and t.task_class == c.task_class


def test_without_a_holdout_key_nothing_is_ever_written():
    b, out, ctx, sink = run(env=ON, allow_write=True, unit_key=None)
    assert out is b and ctx.plan.arm == "unassigned" and ctx.plan.reason == "no_holdout_key"


def test_off_is_the_default_and_touches_nothing():
    b, out, ctx, sink = run(env={})
    assert out is b and ctx is None and sink.events == []


def test_shadow_never_writes_and_records_what_it_would_have_done():
    b, out, ctx, sink = run(env=SHADOW, allow_write=True)
    assert out is b and "presence_penalty" not in b and ctx.mode == "shadow" and not ctx.applied
    (ev,) = sink.events
    assert ev.action == "shadow" and not ev.applied and ev.detail["target"] == 0.15


def test_on_without_the_write_flag_still_never_writes():
    b, out, ctx, sink = run(env=ON)
    assert out is b and sink.events[0].action == "shadow" and sink.events[0].detail["write_enabled"] is False


def test_on_with_the_write_flag_sets_one_key_on_a_copy_and_leaves_the_rest_the_callers():
    b, out, ctx, sink = run(env=ON, allow_write=True)
    assert out is not b and out["presence_penalty"] == 0.15 and "presence_penalty" not in b
    assert out["messages"] is b["messages"] and {k: v for k, v in out.items() if k != "presence_penalty"} == b
    assert ctx.applied and sink.events[0].action == "apply" and sink.events[0].applied


def test_a_control_request_is_planned_but_never_written_even_when_writing_is_allowed():
    b, out, ctx, sink = run(env=ON, allow_write=True, unit_key=KEY_C)
    assert out is b and sink.events[0].action == "skip:holdout_control" and ctx.plan.arm == "control"


@pytest.mark.parametrize("env,headers,mode", [
    ({}, None, "off"), (SHADOW, None, "shadow"), (ON, None, "on"),
    ({"CHEAPER_LAYER_PRESENCE_ADAPT": "onn"}, None, "off"),
    ({"CHEAPER_LAYER_PRESENCE_ADAPT": " ON "}, None, "on"),
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None, "off"),
    ({**ON, "CHEAPER_LAYERS_DISABLE": "yes"}, None, "off"),
    ({**ON, "CHEAPER_LAYERS_DISABLE": "0"}, None, "on"),
    (ON, {"x-cheaper-layers-off": "presence_adapt"}, "off"),
    (ON, {"x-cheaper-layers-off": "budget, ALL"}, "off"),
    (ON, {"X-Cheaper-Layers-Off": " Presence_Adapt "}, "off"),
    (ON, {"x-cheaper-layers-off": "budget"}, "on")])
def test_the_kill_switches(env, headers, mode):
    assert pa.mode_for(headers, env) == mode


def test_a_killed_request_is_untouched_and_unrecorded():
    b, out, ctx, sink = run(env=ON, headers={"x-cheaper-layers-off": "all"}, allow_write=True)
    assert out is b and ctx is None and sink.events == []


def test_events_carry_no_savings_claim_and_no_prompt_text():
    secret = "ZEBRA-MARKER-7731 quarterly numbers"
    b, out, ctx, sink = run(chat("Summarize this: " + secret), env=SHADOW)
    pa.post_usage(ctx, {"output_tokens": 50}, sink=sink)
    assert len(sink.events) == 2 and all(e.est_tokens_avoided is None for e in sink.events)
    assert "ZEBRA" not in json.dumps([e.to_dict() for e in sink.events], default=str)


def groups_of(env, unit_key, write=False):
    b, out, ctx, sink = run(env=env, unit_key=unit_key, allow_write=write)
    pa.post_usage(ctx, {"output_tokens": 10}, sink=sink)
    return [e.detail.get("group") for e in sink.events if e.action == "observe"]


def test_each_drawn_call_lands_in_the_group_that_describes_what_really_happened():
    assert groups_of(SHADOW, KEY_T) == ["shadow_treat"]          # assigned treat, nothing written
    assert groups_of(ON, KEY_T, write=True) == ["treat"]         # actually written
    assert groups_of(SHADOW, KEY_C) == ["control"] == groups_of(ON, KEY_C, write=True)


@pytest.mark.parametrize("kw", [dict(unit_key=None), dict(allowed={}), dict(tier=None),
                                dict(rates={}), dict(b=chat(FIX)), dict(b=chat(presence_penalty=0.2))])
def test_a_call_that_was_never_eligible_is_not_counted_in_either_arm(kw):
    b, out, ctx, sink = run(**kw)
    pa.post_usage(ctx, {"output_tokens": 10}, sink=sink)
    assert [e for e in sink.events if e.action == "observe"] == []


@pytest.mark.parametrize("usage,counted", [({"output_tokens": 7}, True), ({"output_tokens": 0}, True),
                                           ({"output_tokens": True}, False), ({"output_tokens": -3}, False),
                                           ({"output_tokens": 2.5}, False), ({}, False), (None, False)])
def test_only_a_provider_reported_integer_count_reaches_the_tally(usage, counted):
    b, out, ctx, sink = run(env=SHADOW)
    c = Counters()
    pa.post_usage(ctx, usage, sink=pa.CountSink(c))
    snap = c.snapshot()
    assert snap.get("presence_adapt.out_n.shadow_treat.summarize", 0) == (1 if counted else 0)
    assert snap.get("presence_adapt.observe") == 1


def test_the_sink_keeps_counts_sums_and_sums_of_squares_per_group_and_class():
    c = Counters()
    sink = pa.CountSink(c)
    for n in (3, 4):
        b, out, ctx, _ = run(env=SHADOW, unit_key=KEY_C)
        pa.post_usage(ctx, {"output_tokens": n}, sink=sink)
    snap = c.snapshot()
    assert [snap[f"presence_adapt.{k}.control.summarize"] for k in ("out_n", "out_sum", "out_sumsq")] == [2, 7, 25]


def test_a_failing_counters_object_never_breaks_a_request():
    class Bad:
        def bump(self, *a, **k):
            raise RuntimeError("boom")
    b, out, ctx, _ = run(env=SHADOW)
    pa.post_usage(ctx, {"output_tokens": 5}, sink=pa.CountSink(Bad()))
    pa.CountSink(Bad()).record(object())


def cells(group, values, cls="summarize"):
    k = f"{group}.{cls}"
    return {f"presence_adapt.out_n.{k}": len(values), f"presence_adapt.out_sum.{k}": sum(values),
            f"presence_adapt.out_sumsq.{k}": sum(v * v for v in values)}


def snap(treat, control, treated="treat"):
    return {**cells(treated, treat), **cells("control", control)}


def edge(a, b, deff=1.0, sign=1):
    """Independent re-derivation of the interval edge from raw lists, via the statistics module."""
    import statistics as st
    se = math.sqrt(deff * (st.variance(a) / len(a) + st.variance(b) / len(b)))
    return (st.mean(a) - st.mean(b)) + sign * 1.959964 * se


LOW, MID, HIGH = [70, 90] * 1000, [90, 110] * 1000, [110, 130] * 1000


def test_a_proven_saving_is_the_conservative_edge_and_needs_a_passed_guardrail():
    r = pa.compare(snap(LOW, MID), "summarize", quality_ok=True)
    assert r["reason"] == "saving_proven" and r["tokens_avoided"] == math.floor(-edge(LOW, MID) * 2000)
    assert r["tokens_spent"] is None and 0 < r["tokens_avoided"] < 20 * 2000       # edge, not the point estimate
    for q in (None, False):
        r = pa.compare(snap(LOW, MID), "summarize", quality_ok=q)
        assert r["reason"] == "guardrail_unproven" and r["tokens_avoided"] is None


def test_a_proven_rise_is_a_loss_and_never_a_saving():
    r = pa.compare(snap(HIGH, MID), "summarize", quality_ok=True)
    assert r["reason"] == "net_loss" and r["tokens_avoided"] is None
    assert r["tokens_spent"] == math.floor(edge(HIGH, MID, sign=-1) * 2000)


def test_no_shown_difference_is_unknown_not_zero():
    r = pa.compare(snap(MID, list(MID)), "summarize", quality_ok=True)
    assert r["reason"] == "no_difference_shown" and r["tokens_avoided"] is None and r["tokens_spent"] is None


@pytest.mark.parametrize("n,reason", [(999, "insufficient_n"), (1000, "saving_proven")])
def test_the_minimum_sample_boundary(n, reason):
    r = pa.compare(snap(LOW[:n], MID[:n]), "summarize", quality_ok=True)
    assert r["reason"] == reason and (r["tokens_avoided"] is None) == (reason == "insufficient_n")


def test_the_minimum_is_a_parameter_and_an_absent_arm_is_insufficient():
    assert pa.compare(snap(LOW[:600], MID[:600]), "summarize", min_n=500, quality_ok=True)["reason"] == "saving_proven"
    assert pa.compare(cells("control", MID), "summarize")["reason"] == "insufficient_n"


def test_identical_values_in_each_arm_have_no_variance_and_claim_nothing():
    r = pa.compare(snap([80] * 2000, [100] * 2000), "summarize", quality_ok=True)
    assert r["reason"] == "no_variance" and r["tokens_avoided"] is None


def test_a_design_effect_widens_the_interval_until_the_win_is_no_longer_shown():
    t, c = [58, 134] * 1000, [62, 138] * 1000
    assert edge(t, c) < 0 < edge(t, c, deff=4)
    assert pa.compare(snap(t, c), "summarize", quality_ok=True)["reason"] == "saving_proven"
    assert pa.compare(snap(t, c), "summarize", design_effect=4.0, quality_ok=True)["reason"] == "no_difference_shown"


def test_the_shadow_arm_gives_an_a_a_check_on_the_same_rule():
    s = snap(MID, list(MID), treated="shadow_treat")
    assert pa.compare(s, "summarize", treated="shadow_treat")["reason"] == "no_difference_shown"
    assert pa.compare(s, "summarize")["reason"] == "insufficient_n"


@pytest.mark.parametrize("garbage", [None, "x", {"presence_adapt.out_n.treat.summarize": "n"}, []])
def test_compare_never_raises(garbage):
    assert pa.compare(garbage, "summarize")["tokens_avoided"] is None


def test_end_to_end_the_counters_a_gateway_would_keep_decide_the_same_way_as_the_raw_lists():
    c = Counters()
    sink = pa.CountSink(c)
    t, k = [70, 90] * 550, [90, 110] * 550
    for tv, kv in zip(t, k):
        for key, out_tokens, write in ((KEY_T, tv, True), (KEY_C, kv, True)):
            b, out, ctx, _ = run(env=ON, unit_key=key, allow_write=write)
            assert (out is not b) == (key == KEY_T)
            pa.post_usage(ctx, {"output_tokens": out_tokens}, sink=sink)
    r = pa.compare(c.snapshot(), "summarize", quality_ok=True)
    assert (r["n_treat"], r["n_control"]) == (1100, 1100)
    assert r["reason"] == "saving_proven" and r["tokens_avoided"] == math.floor(-edge(t, k) * 1100)


def test_the_guardrail_bound_matches_the_formula_and_refuses_small_arms():
    pt, pc, n = 0.125, 0.10, 5000
    want = (pt - pc) + 1.644854 * math.sqrt(pt * (1 - pt) / n + pc * (1 - pc) / n)
    assert pa.harm_upper(625, n, 500, n) == pytest.approx(want)
    assert want > pa.GUARD_MARGIN > pa.harm_upper(500, n, 500, n)      # same rate passes, +2.5 points fails
    assert pa.harm_upper(5, 99, 5, 5000) is None and pa.harm_upper(6000, 5000, 5, 5000) is None


def test_a_planner_fault_stands_down_and_the_request_is_untouched(monkeypatch):
    def boom(_body):
        raise RuntimeError("classifier fault")
    monkeypatch.setattr(pa.tc, "classify", boom)
    assert plan().reason == "error:RuntimeError"                    # the planner itself never raises
    b, out, ctx, sink = run(env=ON, allow_write=True)
    assert out is b and ctx.plan.reason == "error:RuntimeError" and sink.events[0].action.startswith("skip:error")


@pytest.mark.parametrize("b", [None, 5, [], {"messages": [None, 3, {"role": "user"}]}])
def test_odd_bodies_never_raise(b):
    out, ctx = pa.pre_forward(b, family="openai", served_model="gpt-x", tier="haiku", env=ON, allow_write=True)
    assert out is b


def test_p95_added_latency_on_a_very_long_conversation_is_far_under_the_budget():
    msgs = [{"role": "user" if i % 2 == 0 else "assistant", "content": "lorem ipsum dolor sit amet " * 60}
            for i in range(800)]
    b = {"model": "gpt-x", "messages": msgs + [{"role": "user", "content": SUM}]}
    times = []
    for _ in range(100):
        with lk.timed() as t:
            pa.pre_forward(b, family="openai", served_model="gpt-x", tier="haiku", env=SHADOW,
                           rates=RATES, allowed=ALLOW, unit_key=KEY_T, salt=SALT)
        times.append(t.ms)
    print("presence_adapt p95_ms=%.3f max_ms=%.3f" % (lk.p95(times), max(times)))
    assert lk.p95(times) < 20.0 < lk.LATENCY_BUDGET_MS
