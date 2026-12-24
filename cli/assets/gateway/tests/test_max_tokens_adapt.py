"""max_tokens_adapt: a shadow estimator that never writes `max_tokens`.

The properties worth pinning: the body object comes back untouched in every mode; the
estimator is p90 plus a buffer with a floor of 64 and returns None for an unknown class; a
client's own lower value is never raised; the harm (would-have-capped turns, the tokens they
spent, the tokens a cap could have cut) is counted exactly; and the three kill switches agree
with `layer_kit.layer_mode`.
"""

import copy
import json
import random
import threading

import pytest

import layer_kit as lk
import max_tokens_adapt as mta
import task_class as tc

SHADOW = {mta.ENV_NAME: "shadow"}
ON = {mta.ENV_NAME: "on"}


def body(text="Please summarize this report.", **kw):
    b = {"model": "claude-x", "max_tokens": 4096,
         "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


def feed(est, cls, n, value):
    for _ in range(n):
        assert est.observe(cls, value)


def warm(cls=tc.SUMMARIZE, value=100):
    est = mta.Estimator()
    feed(est, cls, 30, value)
    return est


def run(b, est, env=SHADOW, **kw):
    sink = lk.MemorySink()
    out, ctx = mta.pre_forward(b, env=env, sink=sink, estimator=est, **kw)
    return out, ctx, sink


@pytest.fixture(autouse=True)
def clean():
    mta.COUNTERS.reset()
    mta.DEFAULT._d.clear()
    yield
    mta.COUNTERS.reset()
    mta.DEFAULT._d.clear()


# --- the estimator --------------------------------------------------------------------------

def test_a_known_short_class_gets_a_lower_limit_and_an_unknown_class_gets_none():
    est = warm(tc.SUMMARIZE, 120)
    assert est.estimate(tc.SUMMARIZE) == 144                      # 120 + 20 %
    p = mta.plan(body(), estimator=est)
    assert p.reason == "ok" and p.cap == 144 and p.cap < p.client_max_tokens == 4096
    assert est.estimate(tc.EXPLAIN) is None                       # never observed
    assert est.estimate(tc.DEFAULT) is None                       # nothing matched
    assert est.estimate("nonsense") is None
    assert mta.plan(body("Explain how this works."), estimator=est).cap is None
    assert mta.plan(body("Good morning to you."), estimator=est).reason == "class_default"


def test_p90_is_the_nearest_rank_and_the_buffer_is_added_to_it():
    est = mta.Estimator()
    for v in range(1, 101):
        est.observe(tc.SUMMARIZE, v)
    assert est.percentile_value(tc.SUMMARIZE) == 90
    assert est.estimate(tc.SUMMARIZE) == 108                      # 90 * 1.2, floor 64 not reached


def test_the_buffer_rounds_up_in_integer_arithmetic():
    est = mta.Estimator()
    feed(est, tc.SUMMARIZE, 30, 1001)
    assert est.estimate(tc.SUMMARIZE) == 1202                     # ceil(1201.2)
    est2 = mta.Estimator()
    feed(est2, tc.SUMMARIZE, 30, 1000)
    assert est2.estimate(tc.SUMMARIZE) == 1200                    # exact, no float drift upward


def test_the_floor_is_64_and_holds_for_tiny_completions():
    est = mta.Estimator()
    feed(est, tc.SUMMARIZE, 100, 5)
    assert est.percentile_value(tc.SUMMARIZE) == 5
    assert est.estimate(tc.SUMMARIZE) == mta.FLOOR == 64


def test_a_class_is_unknown_until_it_has_min_samples():
    est = mta.Estimator()
    feed(est, tc.REVIEW, mta.MIN_SAMPLES - 1, 300)
    assert est.estimate(tc.REVIEW) is None
    feed(est, tc.REVIEW, 1, 300)
    assert est.estimate(tc.REVIEW) == 360


def test_the_window_forgets_old_completions():
    est = mta.Estimator(window=50, min_samples=10)
    feed(est, tc.SUMMARIZE, 50, 1000)
    feed(est, tc.SUMMARIZE, 50, 100)
    assert est.samples(tc.SUMMARIZE) == 50 and est.estimate(tc.SUMMARIZE) == 120


@pytest.mark.parametrize("cls,val", [(tc.DEFAULT, 5), ("nonsense", 5), (tc.SUMMARIZE, True),
                                      (tc.SUMMARIZE, -1), (tc.SUMMARIZE, "5"),
                                      (tc.SUMMARIZE, None), (tc.SUMMARIZE, 1.5)])
def test_bad_names_and_bad_lengths_are_rejected_and_store_nothing(cls, val):
    est = mta.Estimator()
    assert est.observe(cls, val) is False
    assert est._d == {}


def test_concurrent_observers_neither_lose_nor_overflow():
    est = mta.Estimator()

    def work():
        for i in range(200):
            est.observe(tc.SUMMARIZE, i)

    ts = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert est.samples(tc.SUMMARIZE) == mta.WINDOW == 500


def test_would_set_never_raises_a_client_value():
    assert mta.would_set(100, 50) is None                         # client lower: untouched
    assert mta.would_set(100, 100) is None                        # equal: nothing to change
    assert mta.would_set(100, 200) == 100
    assert mta.would_set(100, None) == 100
    assert mta.would_set(None, 5) is None
    rng = random.Random(7)
    for _ in range(2000):
        cap = rng.choice([None, rng.randint(0, 5000)])
        cl = rng.choice([None, rng.randint(0, 5000)])
        r = mta.would_set(cap, cl)
        assert r is None or cl is None or r < cl


# --- who is judged ----------------------------------------------------------------------------

TOOL = {"name": "lookup", "description": "d", "input_schema": {"type": "object", "properties": {}}}
TOOL_RESULT_TURN = {"role": "user", "content": [
    {"type": "tool_result", "tool_use_id": "t1", "content": "42"}]}


@pytest.mark.parametrize("b,kw,reason", [
    (body(), {"provider": "openai"}, "provider"),
    ({"messages": "x"}, {}, "shape"),
    (body(tools=[TOOL]), {}, "has_tools"),
    (body(thinking={"type": "enabled", "budget_tokens": 1024}), {}, "has_thinking"),
    (body(thinking={"type": "adaptive"}), {}, "has_thinking"),
    ({"model": "m", "max_tokens": 9, "messages": [TOOL_RESULT_TURN]}, {}, "tool_result_turn"),
    ({"model": "m", "max_tokens": 9,
      "messages": [{"role": "assistant", "content": "hi"}]}, {}, "no_user_turn"),
    (body("Fix the bug in this function."), {}, "critical_class"),
    (body("Write a function that parses dates."), {}, "critical_class"),
    (body("Good morning to you."), {}, "class_default"),
])
def test_every_skip_reason_and_nothing_is_judged_for_it(b, kw, reason):
    est = warm(tc.SUMMARIZE, 100)
    p = mta.plan(b, estimator=est, **kw)
    assert p.reason == reason and not p.judge and p.cap is None
    assert p.learn is False


def test_thinking_disabled_is_not_thinking():
    p = mta.plan(body(thinking={"type": "disabled"}), estimator=warm())
    assert p.reason == "ok"


def test_tool_result_turn_is_class_default():
    """Why agent traffic is `default`: the classifier reads text blocks only, and a turn that
    carries nothing but a tool result has none."""
    b = {"model": "m", "max_tokens": 9, "messages": [
        {"role": "user", "content": "Please summarize this report."},
        {"role": "assistant", "content": "ok"}, TOOL_RESULT_TURN]}
    c = tc.classify(b)
    assert c.name == tc.DEFAULT and c.confidence == 0.0


def test_a_class_with_no_estimate_yet_is_warmup_and_learns():
    p = mta.plan(body(), estimator=mta.Estimator())
    assert p.reason == "warmup" and p.cap is None and p.learn and not p.judge


def test_a_client_cap_at_or_below_the_would_be_cap_is_not_judged_but_still_learns():
    est = warm(tc.SUMMARIZE, 100)                                  # cap 120
    for cmt in (120, 100, 1):
        p = mta.plan(body(max_tokens=cmt), estimator=est)
        assert p.reason == "client_cap_lower" and not p.judge and p.learn and p.cap == 120
    assert mta.plan(body(max_tokens=121), estimator=est).judge


# --- the layer never writes -------------------------------------------------------------------

def test_off_by_default_returns_the_same_object_and_records_nothing():
    b = body()
    out, ctx, sink = run(b, warm(), env={})
    assert out is b and ctx is None and sink.events == []
    assert mta.COUNTERS.snapshot() == {}


def _random_body(rng):
    texts = ["Please summarize this report.", "Explain how this works.", "Fix the bug here.",
             "Good morning.", "Please review this essay.", "Write a function for dates."]
    b = {"model": "claude-x", "max_tokens": rng.choice([1, 63, 64, 100, 4096, 64000]),
         "messages": [{"role": "user", "content": rng.choice(texts)}]}
    if rng.random() < 0.2:
        b["tools"] = [TOOL]
    if rng.random() < 0.2:
        b["thinking"] = {"type": "enabled", "budget_tokens": 1024}
    if rng.random() < 0.2:
        b["messages"] = [TOOL_RESULT_TURN]
    if rng.random() < 0.2:
        b["messages"][-1] = {"role": "user", "content": [{"type": "text", "text": rng.choice(texts)}]}
    if rng.random() < 0.1:
        b.pop("max_tokens")
    return b


@pytest.mark.parametrize("env", [SHADOW, ON])
def test_the_body_comes_back_as_the_same_object_and_unchanged_in_every_mode(env):
    est = warm(tc.SUMMARIZE, 100)
    feed(est, tc.EXPLAIN, 30, 100)
    feed(est, tc.REVIEW, 30, 100)
    rng = random.Random(11)
    for _ in range(1500):
        b = _random_body(rng)
        snap = copy.deepcopy(b)
        out, ctx, _ = run(b, est, env=env)
        assert out is b and b == snap
        assert json.dumps(out, sort_keys=True) == json.dumps(snap, sort_keys=True)
        mta.post_usage(ctx, {"output_tokens": 9999})
        assert out is b and b == snap


def test_on_behaves_exactly_as_shadow_and_says_so():
    est_s, est_o = warm(), warm()
    _, cs, ss = run(body(), est_s, env=SHADOW)
    mta.post_usage(cs, {"output_tokens": 500})
    snap_s = mta.COUNTERS.snapshot()
    mta.COUNTERS.reset()
    _, co, so = run(body(), est_o, env=ON)
    mta.post_usage(co, {"output_tokens": 500})
    assert mta.COUNTERS.snapshot() == snap_s
    assert so.events[0].action == ss.events[0].action == "shadow"
    assert so.events[0].detail["on_is_shadow"] is True and ss.events[0].detail["on_is_shadow"] is False
    assert all(e.applied is False and e.est_tokens_avoided is None for e in so.events + ss.events)


# --- the harm, counted ------------------------------------------------------------------------

def test_the_harm_counters_are_exact():
    est = warm(tc.SUMMARIZE, 100)                                  # cap 120
    for out in (100, 120, 121, 500):
        _, ctx, _ = run(body(), est)
        assert ctx.plan.cap == 120
        mta.post_usage(ctx, {"output_tokens": out})
    s = mta.COUNTERS.snapshot()
    assert s["judged.summarize"] == 4 and s["would_cap.summarize"] == 2     # 120 is not over 120
    assert s["out_sum.summarize"] == 841
    assert s["capped_out_sum.summarize"] == 621
    assert s["cut_sum.summarize"] == (121 - 120) + (500 - 120) == 381
    assert s["cap_sum.summarize"] == 240
    r = mta.report()["per_class"]["summarize"]
    assert r["harm_rate"] == 0.5 and r["harm_turns"] == 2 and r["judged"] == 4
    assert r["tokens_spent_on_harmed_turns"] == 621 and r["saving_ceiling_tokens"] == 381
    assert r["saving_ceiling_share_of_output"] == round(381 / 841, 4)
    assert r["net_if_redone_tokens"] == -240                       # a redo always loses the caps


def test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards():
    est = warm(tc.SUMMARIZE, 100)
    _, ctx, _ = run(body(), est)
    assert ctx.plan.cap == 120
    mta.post_usage(ctx, {"output_tokens": 4000})       # over the cap, under the client's own max_tokens (4096)
    s = mta.COUNTERS.snapshot()
    assert s["would_cap.summarize"] == 1 and s["cut_sum.summarize"] == 4000 - 120
    assert ctx.plan.cap == 120 and est.samples(tc.SUMMARIZE) == 31   # learned after the judgement


def test_a_turn_that_hit_the_clients_own_cap_is_judged_but_not_learned():
    # c3f43cc: a length cut by the client's max_tokens is only a lower bound, so it never enters the estimate.
    est = warm(tc.SUMMARIZE, 100)
    _, ctx, _ = run(body(), est)
    mta.post_usage(ctx, {"output_tokens": 100000})
    s = mta.COUNTERS.snapshot()
    assert s["would_cap.summarize"] == 1 and s["censored_not_learned.summarize"] == 1
    assert est.samples(tc.SUMMARIZE) == 30 and "learned.summarize" not in s


def test_warmup_and_client_cap_lower_learn_without_judging():
    est = mta.Estimator()
    for _ in range(30):
        _, ctx, _ = run(body(), est)
        mta.post_usage(ctx, {"output_tokens": 100})
    s = mta.COUNTERS.snapshot()
    assert s["plan.warmup"] == 30 and s["learned.summarize"] == 30 and "judged.summarize" not in s
    assert est.estimate(tc.SUMMARIZE) == 120
    _, ctx, _ = run(body(max_tokens=100), est)
    mta.post_usage(ctx, {"output_tokens": 100})                   # the client's own cap cut it
    s = mta.COUNTERS.snapshot()
    assert s["plan.client_cap_lower"] == 1 and s["client_cap_reached.summarize"] == 1
    assert "judged.summarize" not in s and s["learned.summarize"] == 30    # a lower bound: not learned
    assert s["censored_not_learned.summarize"] == 1 and est.samples(tc.SUMMARIZE) == 30
    _, ctx, _ = run(body(max_tokens=100), est)
    mta.post_usage(ctx, {"output_tokens": 90})                    # finished under its own cap
    s = mta.COUNTERS.snapshot()
    assert s["learned.summarize"] == 31 and s["client_cap_reached.summarize"] == 1


@pytest.mark.parametrize("usage", [None, {}, {"output_tokens": None}, {"output_tokens": True},
                                    {"output_tokens": -5}, {"output_tokens": "7"}, "x"])
def test_unreported_usage_is_counted_and_learns_nothing(usage):
    est = warm()
    _, ctx, _ = run(body(), est)
    mta.post_usage(ctx, usage)
    s = mta.COUNTERS.snapshot()
    assert s["usage_unreported"] == 1 and "judged.summarize" not in s
    assert est.samples(tc.SUMMARIZE) == 30


def test_post_usage_without_a_ctx_or_for_a_skipped_request_does_nothing():
    mta.post_usage(None, {"output_tokens": 5})
    _, ctx, _ = run(body(tools=[TOOL]), warm())
    mta.post_usage(ctx, {"output_tokens": 5})
    s = mta.COUNTERS.snapshot()
    assert s == {"plan.has_tools": 1}


def test_stop_reason_is_counted_and_missing_is_unknown():
    _, ctx, _ = run(body(), warm())
    mta.post_usage(ctx, {"output_tokens": 50}, stop_reason="max_tokens")
    _, ctx, _ = run(body(), warm())
    mta.post_usage(ctx, {"output_tokens": 50})
    s = mta.COUNTERS.snapshot()
    assert s["stop_reason.max_tokens"] == 1 and s["stop_reason.unknown"] == 1


def test_the_report_shows_reach_and_handles_an_empty_tally():
    assert mta.report({})["per_class"] == {}
    assert mta.report({})["reach"]["judged_share"] is None
    est = warm()
    for b in (body(), body(tools=[TOOL]), body("Good morning."), body("Good evening."),
              body("Fix the bug.")):
        _, ctx, _ = run(b, est)
        mta.post_usage(ctx, {"output_tokens": 50})
    r = mta.report()["reach"]
    assert r["total"] == 5 and r["judged_share"] == 0.2
    assert r["default_class_share"] == 0.4 and r["has_tools_share"] == 0.2


def test_a_fault_in_planning_never_reaches_the_request(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(mta, "plan", boom)
    b = body()
    out, ctx, sink = run(b, warm())
    assert out is b and ctx.plan.reason == "error:RuntimeError"
    assert mta.COUNTERS.snapshot()["error"] == 1
    mta.post_usage(ctx, {"output_tokens": 5})            # a faulted plan judges and learns nothing


# --- the kill switches ------------------------------------------------------------------------

class H(dict):
    def get(self, k, default=None):
        return {a.lower(): b for a, b in self.items()}.get(k.lower(), default)


def test_default_off_typo_off_and_the_three_switches():
    assert mta.layer_mode(None, {}) == "off"
    assert mta.layer_mode(None, {mta.ENV_NAME: "shadwo"}) == "off"
    assert mta.layer_mode(None, SHADOW) == "shadow" and mta.layer_mode(None, ON) == "on"
    assert mta.layer_mode(None, {**SHADOW, lk.ENV_DISABLE_ALL: "1"}) == "off"
    assert mta.layer_mode(H({lk.KILL_HEADER: "all"}), SHADOW) == "off"
    assert mta.layer_mode(H({lk.KILL_HEADER: "max_tokens_adapt"}), SHADOW) == "off"
    assert mta.layer_mode(H({"X-Cheaper-Layers-Off": "budget, MAX_TOKENS_ADAPT"}), SHADOW) == "off"
    assert mta.layer_mode(H({lk.KILL_HEADER: "budget"}), SHADOW) == "shadow"


def test_the_kill_switches_turn_pre_forward_off():
    for env, hdr in ((SHADOW, H({lk.KILL_HEADER: "all"})), ({**SHADOW, lk.ENV_DISABLE_ALL: "true"}, None)):
        b = body()
        out, ctx, sink = run(b, warm(), env=env, headers=hdr)
        assert out is b and ctx is None and sink.events == [] and mta.COUNTERS.snapshot() == {}


@pytest.mark.parametrize("envv", ["", "off", "shadow", "on", " ON ", "Shadow", "typo", "1"])
@pytest.mark.parametrize("disable", [None, "", "0", "1", "true", "no"])
@pytest.mark.parametrize("kill", [None, "all", "1", "budget", "max_tokens_adapt",
                                   "prefetch,max_tokens_adapt", "", "nothing"])
def test_layer_mode_agrees_with_layer_kit_for_every_switch_combination(envv, disable, kill):
    env_a = {mta.ENV_NAME: envv}
    env_b = {"CHEAPER_LAYER_BUDGET": envv}
    if disable is not None:
        env_a[lk.ENV_DISABLE_ALL] = env_b[lk.ENV_DISABLE_ALL] = disable
    ha = None if kill is None else H({lk.KILL_HEADER: kill})
    # Swap the two names, so a header naming the OTHER layer ("budget" for this one) is also the other layer's name
    # in the reference call: it must kill neither, instead of killing only the reference.
    hb = None if kill is None else H({lk.KILL_HEADER: kill.replace("max_tokens_adapt", "@@")
                                      .replace("budget", "max_tokens_adapt").replace("@@", "budget")})
    assert mta.layer_mode(ha, env_a) == lk.layer_mode("budget", hb, env_b)


def test_the_process_environment_and_the_features_overlay_are_read_when_no_env_is_given(
        monkeypatch, tmp_path):
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "features.json"))
    monkeypatch.delenv(lk.ENV_DISABLE_ALL, raising=False)
    monkeypatch.setenv(mta.ENV_NAME, "shadow")
    assert mta.layer_mode() == "shadow"
    monkeypatch.setenv(lk.ENV_DISABLE_ALL, "1")
    assert mta.layer_mode() == "off"


# --- latency ----------------------------------------------------------------------------------

def test_p95_overhead_is_far_under_the_200ms_budget_with_full_windows():
    est = mta.Estimator()
    for c in tc.CLASSES:
        for i in range(mta.WINDOW):
            est.observe(c, 50 + i)
    sink = lk.MemorySink()
    for i in range(600):
        b = body("Please summarize this report " + "x " * 3000 + str(i))
        _, ctx = mta.pre_forward(b, env=SHADOW, sink=sink, estimator=est)
        mta.post_usage(ctx, {"output_tokens": 77}, sink=sink)
    ms = [e.overhead_ms for e in sink.events if e.overhead_ms is not None]
    assert len(ms) >= 600
    assert lk.p95(ms) < lk.LATENCY_BUDGET_MS
