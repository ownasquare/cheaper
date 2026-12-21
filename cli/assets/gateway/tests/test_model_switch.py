"""model_switch: a cache-correct, evidence-gated, advice-only switch recommendation.

Known-answer tests use fixed fake rate sheets (hand-computed, in millionths of a dollar per token times
tokens), so a catalog price change cannot move them; a few tests read the real catalog for the one structural
fact the fakes assume (the haiku long-context cliff)."""

import copy
import inspect
import json

import pytest

import layer_kit as lk
import model_switch as ms

OPUS, SONNET, HAIKU = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"
BIG = {"in": 4.0, "out": 20.0, "cacheRead": 0.2, "cacheWrite": 5.0, "cacheWrite1h": 8.0}
MID = {"in": 2.0, "out": 10.0, "cacheRead": 0.1, "cacheWrite": 2.5, "cacheWrite1h": 4.0}
TINY = {"in": 0.1, "out": 0.5, "cacheRead": 0.01, "cacheWrite": 0.125, "cacheWrite1h": 0.2}
TINY_LONG = {"in": 0.5, "out": 2.5, "cacheRead": 0.05, "cacheWrite": 0.625, "cacheWrite1h": 1.0}


def fake(model, tokens):
    if model == OPUS:
        return BIG
    if model == SONNET:
        return MID
    if model == HAIKU:
        return TINY_LONG if tokens > 100_000 else TINY
    return None


def usage(ctx=100_000, new=1_000, fresh=100, out=1_000):
    return {"input_tokens": fresh, "cache_read_input_tokens": ctx,
            "cache_creation_input_tokens": new, "output_tokens": out}


def eco(cur, tgt, u, **kw):
    kw.setdefault("rates_fn", fake)
    return ms.analyse(cur, tgt, u, **kw)


def rec(**kw):
    base = dict(current_model=OPUS, usage=usage(), task_class="explain", session_key="k", expected_turns=40,
                evidence=lambda c, m: True, rates_fn=fake)
    base.update(kw)
    return ms.recommend(**base)


def test_known_answer_penalty_steady_saving_and_break_even_for_a_warm_cache():
    e = eco(OPUS, SONNET, usage())
    assert e.cold is False
    assert e.switch_penalty_usd == pytest.approx(0.2196)
    assert e.steady_saving_usd == pytest.approx(0.0229)
    assert e.break_even_turns == 11


def test_net_at_the_horizon_is_a_loss_before_break_even_and_a_gain_after():
    assert eco(OPUS, SONNET, usage(), horizon=10).net_usd == pytest.approx(-0.0099)
    assert eco(OPUS, SONNET, usage(), horizon=10).ratio == pytest.approx(465_000 / 474_900)
    assert eco(OPUS, SONNET, usage(), horizon=11).net_usd == pytest.approx(0.0139)
    assert eco(OPUS, SONNET, usage(), horizon=10).break_even_turns == 11


def test_a_cold_cache_means_both_models_rewrite_and_the_switch_pays_at_once():
    e = eco(OPUS, SONNET, usage(), gap_s=301.0)
    assert e.cold is True
    assert e.switch_penalty_usd == pytest.approx(-0.2652)
    assert e.break_even_turns == 1


def test_the_cache_lifetime_is_one_hour_only_when_the_last_call_wrote_only_one_hour_entries():
    u1h = {"input_tokens": 100, "cache_read_input_tokens": 100_000,
           "cache_creation": {"ephemeral_1h_input_tokens": 1_000}, "output_tokens": 1_000}
    assert eco(OPUS, SONNET, u1h, gap_s=400.0).cold is False
    assert eco(OPUS, SONNET, u1h, gap_s=3601.0).cold is True
    assert eco(OPUS, SONNET, usage(), gap_s=300.0).cold is False      # exactly the lifetime is still warm
    assert eco(OPUS, SONNET, usage(), gap_s=300.1).cold is True


def test_the_haiku_cliff_flips_the_sign_of_the_switch_penalty():
    below = eco(OPUS, HAIKU, usage(ctx=90_000))
    above = eco(OPUS, HAIKU, usage(ctx=120_000))
    assert below.switch_penalty_usd == pytest.approx(-0.03159)
    assert below.break_even_turns == 1
    assert above.switch_penalty_usd == pytest.approx(0.0292)
    assert above.steady_saving_usd == pytest.approx(0.040525)
    assert above.break_even_turns == 2


def test_a_context_growing_across_the_cliff_is_flagged_only_when_it_crosses_inside_the_horizon():
    assert eco(OPUS, HAIKU, usage(ctx=97_000), horizon=5).crosses_long_context is True
    assert eco(OPUS, HAIKU, usage(ctx=97_000), horizon=1).crosses_long_context is False
    assert eco(OPUS, SONNET, usage(ctx=97_000), horizon=5).crosses_long_context is False


def test_the_real_catalog_has_the_cliff_the_fake_rates_assume():
    below = ms.analyse(OPUS, HAIKU, usage(ctx=60_000))
    above = ms.analyse(OPUS, HAIKU, usage(ctx=150_000))
    assert below.switch_penalty_usd < 0 < above.switch_penalty_usd


def test_growth_per_turn_decides_whether_a_borderline_context_reaches_the_cliff():
    flat = eco(OPUS, HAIKU, usage(ctx=97_000), horizon=30, growth=0.0)
    steep = eco(OPUS, HAIKU, usage(ctx=97_000), horizon=30, growth=1_500.0)
    assert flat.crosses_long_context is False and steep.crosses_long_context is True


def break_even(ctx, out):
    return eco(OPUS, SONNET, usage(ctx=ctx, new=0, fresh=0, out=out), growth=0.0).break_even_turns


def test_context_only_break_even_does_not_depend_on_the_context_size():
    # penalty 2.3 x ctx, recovery 0.1 x ctx per turn: 25 turns at 20k and at 300k alike (23 recovered turns tie).
    assert break_even(20_000, 0) == 25
    assert break_even(300_000, 0) == 25


def test_with_output_counted_a_larger_context_lengthens_the_break_even():
    # the output saving (10,000 per turn) does not scale with the context, the penalty does.
    assert break_even(20_000, 1_000) == 5
    assert break_even(300_000, 1_000) == 19


def test_the_specs_trigger_is_blind_to_the_cache_and_to_what_is_cached():
    cached = eco(OPUS, SONNET, usage(ctx=100_000, new=0))
    uncached = eco(OPUS, SONNET, usage(ctx=0, new=0, fresh=100_000))
    assert cached.cache_blind_ratio == pytest.approx(2.0)
    assert uncached.cache_blind_ratio == pytest.approx(2.0)
    assert cached.switch_penalty_usd > 0 > uncached.switch_penalty_usd


def test_the_specs_large_context_triggers_small_does_not_is_reversed_for_opus_to_sonnet():
    kw = dict(targets=[SONNET], multiple=1.2, expected_turns=10, growth=0.0)
    small = rec(usage=usage(ctx=20_000, new=0, fresh=0), **kw)
    large = rec(usage=usage(ctx=300_000, new=0, fresh=0), **kw)
    assert small.action == "switch" and small.target == SONNET
    assert large.action == "stay" and large.reason == "skip:not_worth_it"


def test_a_target_that_emits_more_output_tokens_saves_less():
    same = eco(OPUS, SONNET, usage(), horizon=20)
    chatty = eco(OPUS, SONNET, usage(), horizon=20, out_mult=2.0)
    assert chatty.net_usd < same.net_usd


def test_the_real_catalog_pair_matches_the_documented_break_even_arithmetic():
    e = ms.analyse(OPUS, SONNET, usage(ctx=60_000, new=0, fresh=0, out=0), growth=0.0)
    assert e.break_even_turns == 25
    assert e.reasoning_dropped is True


@pytest.mark.parametrize("kw,reason", [
    ({"session_key": ""}, "skip:no_session_key"),
    ({"mid_tool_loop": True}, "skip:mid_tool_loop"),
    ({"task_class": "code_fix"}, "skip:critical_class"),
    ({"task_class": "code_gen"}, "skip:critical_class"),
    ({"task_class": "default"}, "skip:unclassified_class"),
    ({"current_model": "claude-tiny-9"}, "skip:unpriced_model"),
    ({"current_model": HAIKU}, "skip:no_cheaper_target"),
    ({"usage": None}, "skip:bad_usage_or_unpriced_target"),
    ({"evidence": None}, "skip:no_evidence"),
    ({"evidence": lambda c, m: None}, "skip:no_evidence"),
    ({"evidence": lambda c, m: False}, "skip:recorded_failure"),
    ({"expected_turns": None}, "skip:no_horizon"),
    ({"expected_turns": 1}, "skip:not_worth_it"),
    ({"multiple": 1000.0}, "skip:not_worth_it"),
    ({"min_net_usd": 1e9}, "skip:not_worth_it"),
])
def test_every_stand_down_names_its_reason_and_applies_nothing(kw, reason):
    r = rec(**kw)
    assert r.action == "stay" and r.reason == reason and r.applied is False


@pytest.mark.parametrize("cls", ["summarize", "explain", "review"])
def test_only_the_safe_classes_can_switch(cls):
    assert rec(task_class=cls, multiple=1.0).action == "switch"


def test_a_switch_picks_the_target_with_the_larger_net_saving_and_is_advice_only():
    r = rec(multiple=1.0, targets=[SONNET, HAIKU])
    nets = {t: eco(OPUS, t, usage(), horizon=40).net_usd for t in (SONNET, HAIKU)}
    assert r.action == "switch" and r.applied is False
    assert r.target == max(nets, key=nets.get) == HAIKU


def test_evidence_is_asked_per_class_and_target_and_a_fault_or_a_non_bool_is_unknown():
    seen = []

    def ev(cls, model):
        seen.append((cls, model))
        return True
    assert rec(evidence=ev, multiple=1.0).action == "switch"
    assert ("explain", SONNET) in seen and ("explain", HAIKU) in seen

    def boom(cls, model):
        raise RuntimeError("store down")
    for bad in (boom, lambda c, m: 1, lambda c, m: "yes", lambda c, m: object()):
        assert rec(evidence=bad).reason == "skip:no_evidence"


def test_recommend_never_mutates_its_usage_and_the_default_targets_come_from_the_catalog():
    u = usage()
    before = copy.deepcopy(u)
    rec(usage=u)
    assert u == before
    assert ms.default_targets(OPUS) == [SONNET, HAIKU]
    assert ms.default_targets(SONNET) == [HAIKU]
    assert ms.default_targets(HAIKU) == []


def run_shadow(mode, sink=None, **kw):
    args = dict(current_model=OPUS, usage=usage(), task_class="explain", expected_turns=40, multiple=1.0,
                evidence=lambda c, m: True, rates_fn=fake, session="s1")
    args.update(kw)
    return ms.shadow(mode=mode, sink=sink, **args)


def test_shadow_records_one_advice_only_event_and_changes_nothing():
    sink, u = lk.MemorySink(), usage()
    before = copy.deepcopy(u)
    r = run_shadow("shadow", sink, usage=u)
    (ev,) = sink.by_layer("model_switch")
    assert r.action == "switch" and ev.mode == "shadow" and ev.applied is False
    assert ev.action == "recommend:" + r.target and ev.est_tokens_avoided is None and ev.session == "s1"
    assert u == before
    json.dumps(ev.to_dict())                        # numbers and ids only, serializable


def test_on_records_the_same_advice_and_still_applies_nothing():
    sink = lk.MemorySink()
    run_shadow("on", sink)
    (ev,) = sink.by_layer("model_switch")
    assert ev.mode == "on" and ev.applied is False


def test_off_and_an_unknown_mode_compute_and_record_nothing():
    sink = lk.MemorySink()
    assert run_shadow("off", sink) is None and run_shadow("loud", sink) is None
    assert sink.events == []


def test_a_stand_down_is_recorded_with_its_reason_not_dropped():
    sink = lk.MemorySink()
    run_shadow("shadow", sink, evidence=None)
    (ev,) = sink.by_layer("model_switch")
    assert ev.action == "skip:no_evidence" and ev.detail["action"] == "stay"


def test_a_fault_is_counted_and_never_raised(monkeypatch):
    def boom(**kw):
        raise RuntimeError("x")
    monkeypatch.setattr(ms, "recommend", boom)
    before = ms.STATS["faults"]
    assert run_shadow("shadow", lk.MemorySink()) is None
    assert ms.STATS["faults"] == before + 1


def test_a_sink_that_raises_does_not_reach_the_caller():
    class Bad:
        def record(self, ev):
            raise OSError("disk full")
    assert run_shadow("shadow", Bad()).action == "switch"


def test_the_p95_overhead_of_a_recommendation_is_far_inside_the_latency_budget():
    times = []
    for _ in range(60):
        with lk.timed() as t:
            ms.recommend(current_model=OPUS, usage=usage(), task_class="explain", session_key="k",
                         expected_turns=40, evidence=lambda c, m: False)
        times.append(t.ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS


def test_the_kill_switches_fail_closed():
    on = {"CHEAPER_LAYER_MODEL_SWITCH": "on"}
    assert ms.resolve_mode(env={}) == "off"
    assert ms.resolve_mode(env=on) == "on"
    assert ms.resolve_mode(env={"CHEAPER_LAYER_MODEL_SWITCH": "SHADOW"}) == "shadow"
    assert ms.resolve_mode(env={"CHEAPER_LAYER_MODEL_SWITCH": "loud"}) == "off"
    assert ms.resolve_mode(env={**on, "CHEAPER_LAYERS_DISABLE": "1"}) == "off"
    assert ms.resolve_mode({"x-cheaper-layers-off": "all"}, on) == "off"
    assert ms.resolve_mode({"x-cheaper-layers-off": "budget, model_switch"}, on) == "off"
    assert ms.resolve_mode({"x-cheaper-layers-off": "budget"}, on) == "on"


def test_the_fallback_agrees_with_layer_kit_for_every_switch_combination(monkeypatch):
    envs = [{}, {"CHEAPER_LAYER_MODEL_SWITCH": "shadow"}, {"CHEAPER_LAYER_MODEL_SWITCH": "on"},
            {"CHEAPER_LAYER_MODEL_SWITCH": "x"}, {"CHEAPER_LAYER_MODEL_SWITCH": "on", "CHEAPER_LAYERS_DISABLE": "true"}]
    heads = [None, {}, {"x-cheaper-layers-off": "all"}, {"x-cheaper-layers-off": "model_switch"},
             {"x-cheaper-layers-off": "cascade"}, {"x-cheaper-layers-off": "yes"}]
    others = tuple(n for n in lk.LAYERS if n != "model_switch")
    monkeypatch.setattr(lk, "LAYERS", others)                  # the name is not registered: the fallback runs
    got = [ms.resolve_mode(h, e) for e in envs for h in heads]
    monkeypatch.setattr(lk, "LAYERS", others + ("model_switch",))
    assert got == [lk.layer_mode("model_switch", h, e) for e in envs for h in heads]
    assert got == [ms.resolve_mode(h, e) for e in envs for h in heads]     # now delegating
    assert len(got) == 30 and "shadow" in got and "on" in got and "off" in got


def test_the_reasoning_table_matches_the_providers_which_switches_keep_the_reasoning():
    assert ms.reasoning_readable(OPUS, SONNET) is False
    assert ms.reasoning_readable(OPUS, HAIKU) is False
    assert ms.reasoning_readable(SONNET, HAIKU) is False
    assert ms.reasoning_readable(SONNET, OPUS) is True
    assert ms.reasoning_readable(HAIKU, OPUS) is True
    assert ms.reasoning_readable(HAIKU, SONNET) is True
    assert ms.reasoning_readable(OPUS, OPUS) is True
    assert ms.reasoning_readable("claude-fable-5-2", OPUS) is False
    assert ms.reasoning_readable(OPUS, "claude-fable-5-2") is True
    assert ms.reasoning_readable("claude-opus-4-8", OPUS) is None


def test_usage_parsing_takes_the_provider_shape_and_ignores_garbage():
    s = ms.shape_from_usage({"input_tokens": 5, "cache_read_input_tokens": 100, "cache_creation_input_tokens": 7,
                             "output_tokens": 9})
    assert (s.fresh, s.ctx, s.new5, s.new1, s.out) == (5, 100, 7, 0, 9)
    s = ms.shape_from_usage({"cache_creation": {"ephemeral_5m_input_tokens": 3, "ephemeral_1h_input_tokens": 4},
                             "cache_creation_input_tokens": 99, "input_tokens": 1})
    assert (s.new5, s.new1) == (3, 4)
    s = ms.shape_from_usage({"input_tokens": -4, "cache_read_input_tokens": float("nan"),
                             "cache_creation_input_tokens": "x", "output_tokens": 2})
    assert s is None
    assert ms.shape_from_usage(None) is None and ms.shape_from_usage([1, 2]) is None
    assert ms.analyse(OPUS, SONNET, {"foo": 1}, rates_fn=fake) is None
    assert ms.analyse(OPUS, "claude-tiny-9", usage(), rates_fn=fake) is None


def test_the_module_never_imports_the_router_and_nothing_in_it_writes_a_request():
    src = inspect.getsource(ms)
    for banned in ("import router", "from router", "import app", "from app", "import store", "import metrics",
                   "learning_store"):
        assert banned not in src, banned


ON = {"CHEAPER_LAYER_MODEL_SWITCH": "shadow"}
NORM = {"input_tokens": 100, "cache_read": 100_000, "cache_create_5m": 1_000, "cache_create_1h": 0,
        "output_tokens": 1_000, "status": 200, "usage_source": "body"}


def chat(first="please explain how the retry logic works", last=None):
    msgs = [{"role": "user", "content": first}]
    if last:
        msgs += [{"role": "assistant", "content": "ok"}, {"role": "user", "content": last}]
    return {"model": OPUS, "messages": msgs}


class Clock:
    def __init__(self, t=1_000.0):
        self.t = t

    def __call__(self):
        return self.t


def test_the_gateways_normalised_usage_reads_like_the_providers():
    a = ms.shape_from_usage(NORM)
    b = ms.shape_from_usage(usage(ctx=100_000, new=1_000, fresh=100, out=1_000))
    assert a == b


def test_observe_off_by_default_changes_nothing_and_remembers_nothing():
    tr, sink = ms.Tracker(), lk.MemorySink()
    done = ms.observe_request(chat(), model=OPUS, sink=sink, env={}, tracker=tr)
    done(NORM)
    assert sink.events == [] and tr._d == {}


def test_the_second_request_records_advice_from_the_first_calls_usage():
    tr, sink, clock = ms.Tracker(), lk.MemorySink(), Clock()
    ms.observe_request(chat(), model=OPUS, sink=sink, env=ON, tracker=tr, clock=clock, rates_fn=fake)(NORM)
    assert sink.events == []                                   # nothing to advise on before a first call
    clock.t += 30.0
    body = chat(last="explain it again")
    before = copy.deepcopy(body)
    ms.observe_request(body, model=OPUS, sink=sink, env=ON, tracker=tr, clock=clock, rates_fn=fake)(NORM)
    (ev,) = sink.by_layer("model_switch")
    assert body == before and ev.applied is False and ev.action == "skip:no_evidence"
    assert ev.detail["economics"]["cold"] is False and ev.detail["economics"]["break_even_turns"] == 11
    clock.t += 400.0
    ms.observe_request(chat(last="explain it once more"), model=OPUS, sink=sink, env=ON, tracker=tr, clock=clock,
                       rates_fn=fake)
    assert sink.events[-1].detail["economics"]["cold"] is True


def seen(model_now, first_usage=NORM, last="explain it again", body=None, env=ON):
    tr, sink, clock = ms.Tracker(), lk.MemorySink(), Clock()
    ms.observe_request(chat(), model=OPUS, sink=sink, env=env, tracker=tr, clock=clock)(first_usage)
    clock.t += 5.0
    ms.observe_request(body or chat(last=last), model=model_now, sink=sink, env=env, tracker=tr, clock=clock,
                       rates_fn=fake)
    return tr, sink


def test_a_router_flip_between_the_two_calls_is_recorded_not_advised_on():
    _, sink = seen(SONNET)
    assert [e.action for e in sink.events] == ["skip:model_changed"]


def test_a_usage_that_is_an_estimate_or_a_failure_is_never_remembered():
    for bad in (dict(NORM, usage_source="estimate"), dict(NORM, status=529), {"status": 200}):
        tr, sink = seen(OPUS, first_usage=bad)
        assert tr._d == {} and sink.events == []


def test_a_tool_loop_turn_and_a_critical_turn_stand_down_with_their_reasons():
    loop = chat(last="x")
    loop["messages"][-1] = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok"}]}
    assert seen(OPUS, body=loop)[1].events[0].action == "skip:mid_tool_loop"
    assert seen(OPUS, last="fix this crash in the parser")[1].events[0].action == "skip:critical_class"


def test_the_key_is_stable_per_conversation_and_stores_no_text():
    a, b = ms.conversation_key(chat()), ms.conversation_key(chat(last="more"))
    assert a == b and len(a) == 16 and a != ms.conversation_key(chat(first="something else entirely"))
    assert ms.conversation_key({"messages": []}) == "" and ms.conversation_key(None) == ""
    assert ms.conversation_key(chat(), session="sid-1") != a
    _, sink = seen(OPUS)
    blob = json.dumps([e.to_dict() for e in sink.events])
    assert "retry logic" not in blob and "explain it again" not in blob


def test_the_tracker_is_bounded_and_forgets_after_an_hour():
    tr = ms.Tracker(maxlen=3, ttl_s=100.0)
    s = ms.shape_from_usage(NORM)
    for i in range(5):
        tr.put("k%d" % i, 10.0, OPUS, s)
    assert [tr.get("k%d" % i, 20.0) is not None for i in range(5)] == [False, False, True, True, True]
    assert tr.get("k4", 111.0) is None and tr.get("k4", 20.0) is None      # expired entries are dropped


def test_other_families_and_garbage_bodies_are_ignored_and_a_fault_is_counted():
    sink = lk.MemorySink()
    assert ms.observe_request(chat(), model=OPUS, family="openai", sink=sink, env=ON) is ms._noop
    assert ms.observe_request("not a body", model=OPUS, sink=sink, env=ON) is ms._noop
    before = ms.STATS["faults"]
    ms.observe_request(chat(), model=OPUS, sink=sink, env=ON, tracker=object())(NORM)
    assert ms.STATS["faults"] > before and sink.events == []
