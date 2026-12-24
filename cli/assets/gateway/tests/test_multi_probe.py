"""multi_probe: the cost model, the refusing planner, the rolling window and the structural check.

The property that matters most is the first one: with equal prices a probe can never cost LESS than the
single call it replaces, so it can never avoid a token. The rest pin the places the spec's guard could
go quietly wrong: an unobserved loser must count as worst case (otherwise the 15 % cap can never trip),
an unpriced leg must never be guessed at, and the module must stay a pure library.
"""

import ast
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import layer_kit as lk  # noqa: E402
import multi_probe as mp  # noqa: E402
import task_class as tc  # noqa: E402

A, B, C = (mp.Leg(n, 0.10, 0.30) for n in "abc")       # equal prices: the best case for probing
L2, L3 = (A, B), (A, B, C)
HARNESS = mp.Usage(input_tokens=339_466, output_tokens=876)   # the measured mean harness call, all fresh
APP_DIR = os.path.join(os.path.dirname(__file__), "..", "app")


def _share(usage, leg=A):
    i, o = usage.input_tokens * leg.in_price, usage.output_tokens * leg.out_price
    return i / (i + o)


# ---- the cost model ---------------------------------------------------------------------

@pytest.mark.parametrize("legs", [L2, L3])
@pytest.mark.parametrize("usage", [mp.Usage(1000, 0, 1000), mp.Usage(50, 0, 4000), HARNESS])
@pytest.mark.parametrize("g", [0.0, 0.05, 0.5, 1.0])
def test_equal_price_probe_matches_the_closed_form(legs, usage, g):
    pc = mp.probe_cost(legs, usage, loser_fraction=g)
    assert pc.overhead == pytest.approx(mp.equal_price_overhead(len(legs), _share(usage), g), abs=1e-9)


@pytest.mark.parametrize("usage", [mp.Usage(10, 0, 4000), mp.Usage(5000, 0, 100), HARNESS])
@pytest.mark.parametrize("g", [0.0, 0.3, 1.0])
def test_a_probe_never_costs_less_than_the_single_leg_at_equal_prices(usage, g):
    for legs in (L2, L3):
        pc = mp.probe_cost(legs, usage, loser_fraction=g)
        assert pc.overhead >= 0 and pc.extra_tokens >= 0


def test_the_measured_harness_shape_cannot_get_under_the_cap_even_with_instant_cancel():
    pc = mp.probe_cost(L2, HARNESS, loser_fraction=0.0)
    assert pc.overhead > 0.9 > 5 * mp.OVERHEAD_CAP


def test_unknown_loser_output_counts_as_worst_case_not_zero():
    unknown = mp.probe_cost(L2, HARNESS, loser_fraction=None)
    full = mp.probe_cost(L2, HARNESS, loser_fraction=1.0)
    none = mp.probe_cost(L2, HARNESS, loser_fraction=0.0)
    assert mp.UNKNOWN_LOSER_FRACTION == 1.0
    assert unknown.probe == full.probe > none.probe
    assert unknown.loser_fraction == 1.0


@pytest.mark.parametrize("mode", ["full", "no-such-mode"])
def test_a_provider_that_bills_a_cancelled_call_in_full_ignores_the_fraction(mode):
    full = mp.probe_cost(L2, HARNESS, loser_fraction=1.0)
    assert mp.probe_cost(L2, HARNESS, loser_fraction=0.0, cancel_billing=mode).probe == full.probe


def test_an_unpriced_leg_has_no_cost_and_blocks_the_probe_cost():
    unpriced = mp.Leg("x", 0.085, None)
    assert mp.leg_cost(unpriced, HARNESS) is None
    assert mp.probe_cost((A, unpriced), HARNESS) is None
    assert mp.predicted_overhead((A, unpriced), HARNESS) is None


def test_extra_tokens_are_each_extra_legs_input_plus_the_losers_output():
    pc = mp.probe_cost(L3, mp.Usage(1000, 0, 500), loser_fraction=0.2)
    assert pc.extra_tokens == (3 - 1) * (1000 + 0.2 * 500)


def test_cached_input_is_cheap_only_on_a_warm_leg_so_it_makes_a_probe_worse():
    warm = mp.Leg("a", 1.0, 2.0, cache_read_price=0.1)
    u = mp.Usage(0, 1_000_000, 0)
    assert mp.leg_cost(warm, u, warm=True) == pytest.approx(0.1)
    assert mp.leg_cost(warm, u, warm=False) == pytest.approx(1.0)
    pc = mp.probe_cost((warm, mp.Leg("b", 1.0, 2.0, cache_read_price=0.1)), u, loser_fraction=0.0)
    assert pc.overhead == pytest.approx(10.0)


def test_predicted_overhead_is_the_worst_over_every_winner():
    legs = (mp.Leg("a", 0.10, 0.30), mp.Leg("b", 0.30, 0.90))
    u = mp.Usage(2000, 0, 2000)
    each = [mp.probe_cost(legs, u, winner=w, loser_fraction=0.5).overhead for w in (0, 1)]
    assert each[1] > each[0]
    assert mp.predicted_overhead(legs, u, loser_fraction=0.5) == pytest.approx(max(each))


def test_break_even_failure_rate_is_where_retries_repay_the_overhead():
    assert mp.break_even_failure_rate(1.0, 1.0) == pytest.approx(0.5)
    assert mp.break_even_failure_rate(0.0, 0.5) == 0.0
    assert mp.break_even_failure_rate(0.1, 0.0) is None        # a failure that bills nothing repays nothing
    f = mp.break_even_failure_rate(0.05, 0.5)
    assert 0.5 * f / (1 - f) == pytest.approx(0.05)            # phi * f/(1-f) == overhead
    assert mp.break_even_failure_rate(0.5, 1.0) > mp.break_even_failure_rate(0.1, 1.0)


def test_a_sequential_hedge_fits_under_the_cap_where_the_parallel_probe_does_not():
    assert mp.hedged_overhead(0.05, 0.99, None, 2) == pytest.approx(0.05)
    assert mp.equal_price_overhead(2, 0.99, 0.05) > 0.9
    assert mp.hedged_overhead(7.0, 0.99, 0.0, 2) == pytest.approx(mp.equal_price_overhead(2, 0.99, 0.0))


# ---- the structural quality check ----------------------------------------------------------

GOOD = "The function reads the file once and caches the parsed result for later calls."


def anth(text="", stop="end_turn", blocks=None):
    return {"type": "message", "role": "assistant", "stop_reason": stop,
            "content": blocks if blocks is not None else [{"type": "text", "text": text}]}


def oai(text, finish="stop", **msg):
    return {"choices": [{"finish_reason": finish, "message": {"role": "assistant", "content": text, **msg}}]}


@pytest.mark.parametrize("resp", [anth(GOOD), anth(GOOD, "stop_sequence"), oai(GOOD),
                                  anth(" ".join(f"word{i}" for i in range(300)))])
def test_a_finished_answer_passes(resp):
    assert mp.quality_check(resp) == mp.Verdict(True, "ok")


@pytest.mark.parametrize("resp,why", [
    (anth(GOOD, "max_tokens"), "truncated"), (oai(GOOD, "length"), "truncated"),
    (anth(GOOD, None), "no_natural_stop"), (oai(GOOD, "content_filter"), "no_natural_stop"),
    (anth("   "), "empty"), (anth("ok"), "too_short"),
    ({"type": "error", "error": {"message": "overloaded"}}, "error_envelope"),
    ({"error": {"code": 500}}, "error_envelope"),
    (anth(blocks=[{"type": "tool_use", "id": "t", "name": "x", "input": {}}], stop="tool_use"), "tool_call"),
    (oai(GOOD, "tool_calls", tool_calls=[{"id": "1"}]), "tool_call"),
    (anth("the same line again " * 120), "repetition"),
    ([1, 2], "not_object"), (None, "not_object")])
def test_an_unfinished_or_broken_answer_fails_with_its_reason(resp, why):
    v = mp.quality_check(resp)
    assert v.ok is False and v.reason == why


def test_the_quality_check_never_raises_on_a_hostile_shape():
    for resp in ({"content": 5}, {"choices": [None]}, {"choices": [{"message": 3}]}, {"content": [None]}):
        assert mp.quality_check(resp).ok is False


@pytest.mark.parametrize("status,event,ok", [
    (200, b'event: message_start\ndata: {"type":"message_start"}\n\n', True),
    (200, 'data: {"choices":[{"delta":{"role":"assistant"}}]}', True),
    (500, b"data: {}", False), (200, b"", False), (200, b"event: error\ndata: {}", False),
    (200, 'data: {"type": "error", "error": {}}', False), (200, None, False)])
def test_liveness_only_says_a_leg_answered_without_an_error(status, event, ok):
    assert mp.liveness_check(status, event).ok is ok


# ---- leg selection ---------------------------------------------------------------------------

def test_selection_is_cheapest_first_and_leg_zero_is_the_plain_calls_provider():
    dear, mid, cheap, cheaper = (mp.Leg("dear", 0.5, 1.0), mp.Leg("mid", 0.2, 0.6),
                                 mp.Leg("cheap", 0.1, 0.3), mp.Leg("cheaper", 0.08, 0.3))
    sel = mp.select_legs([dear, mid, cheap, cheaper])
    assert [g.provider for g in sel.legs] == ["cheaper", "cheap", "mid"] and sel.reason == "ok"
    assert [g.provider for g in mp.select_legs([dear, mid, cheap], k=2).legs] == ["cheap", "mid"]
    assert len(mp.select_legs([dear, mid, cheap, cheaper], k=9).legs) == mp.MAX_LEGS


def test_a_leg_with_no_output_price_is_excluded_not_guessed_at():
    sel = mp.select_legs([A, B, mp.Leg("x", 0.001, None)])
    assert [g.provider for g in sel.legs] == ["a", "b"] and sel.excluded_unpriced == 1
    sel = mp.select_legs([A, mp.Leg("x", 0.001, None)])
    assert sel.legs == () and sel.reason == "unpriced_legs"
    assert mp.select_legs([A]).reason == "too_few_legs"


def test_usable_and_healthy_filters_are_applied_before_ranking():
    sel = mp.select_legs([A, B, C], usable=lambda p: p != "a", healthy=lambda p: p != "c")
    assert sel.legs == () and sel.reason == "too_few_legs" and sel.excluded_unusable == 2
    assert [g.provider for g in mp.select_legs([A, B, C], healthy=lambda p: p != "a").legs] == ["b", "c"]


def test_selection_never_raises():
    assert mp.select_legs(object()).reason == "fault"


def test_quotes_shaped_like_the_observed_meta_table_cannot_make_a_priced_pair():
    """A frozen copy of what fingerprints_meta held on 2026-12-20 (scout: 3 providers, 1 with an output price;
    maverick: 2, 1). Frozen on purpose: a test that read the live table would fail another thread's PR the
    day a second quote is priced; the feasibility doc says to re-run the cost script when that happens."""
    scout = [mp.Leg("openrouter", 0.10, 0.30), mp.Leg("architect-inference", 0.085, None),
             mp.Leg("deepinfra", 0.18, None)]
    maverick = [mp.Leg("aws-bedrock", 0.24, 1.00), mp.Leg("upend", 0.525, None)]
    for legs in (scout, maverick):
        sel = mp.select_legs(legs)
        assert sel.legs == () and sel.reason == "unpriced_legs" and sel.excluded_unpriced >= 1


# ---- the rolling window and its latched auto-disable ---------------------------------------

def test_a_full_window_over_the_cap_trips_and_not_before():
    st = mp.ProbeState(window=5, cap=0.5)
    for _ in range(4):
        st.record(tc.EXPLAIN, 1.6, 1.0)
        assert not st.is_disabled(tc.EXPLAIN)
    st.record(tc.EXPLAIN, 1.6, 1.0)
    assert st.disabled == {tc.EXPLAIN: "overhead"} and st.ratio(tc.EXPLAIN) == pytest.approx(1.6)


def test_a_window_at_exactly_the_cap_does_not_trip():
    st = mp.ProbeState(window=5, cap=0.5)
    for _ in range(5):
        st.record(tc.EXPLAIN, 1.5, 1.0)
    assert not st.is_disabled(tc.EXPLAIN)


def test_a_window_that_cannot_be_priced_fails_closed():
    blind = mp.ProbeState(window=4)
    for p in (None, None, None, 1.0):
        blind.record(tc.REVIEW, p, 1.0)
    assert blind.disabled == {tc.REVIEW: "blind"}
    ok = mp.ProbeState(window=4)
    for p in (None, 1.0, 1.0, 1.0):
        ok.record(tc.REVIEW, p, 1.0)
    assert not ok.is_disabled(tc.REVIEW)
    zero = mp.ProbeState(window=2)
    zero.record(tc.REVIEW, 1.0, 0.0)             # a zero baseline is not a price
    zero.record(tc.REVIEW, 1.0, None)
    assert zero.disabled == {tc.REVIEW: "blind"}


def test_unobserved_losers_make_the_guard_trip_on_an_output_heavy_workload():
    """The reason unknown is worst case: with the loser's output counted as zero this workload models at
    +0.06 % and the 15 % guard could never fire."""
    st = mp.ProbeState()
    pc = mp.probe_cost(L2, mp.Usage(10, 0, 4000))
    assert pc.overhead > 0.9
    for _ in range(mp.WINDOW):
        st.record(tc.EXPLAIN, pc.probe, pc.baseline)
    assert st.disabled == {tc.EXPLAIN: "overhead"}


def test_the_disable_is_latched_per_class_and_cleared_only_by_reset():
    st = mp.ProbeState(window=2, cap=0.1)
    for _ in range(2):
        st.record(tc.EXPLAIN, 2.0, 1.0)
        st.record(tc.SUMMARIZE, 1.0, 1.0)
    assert st.is_disabled(tc.EXPLAIN) and not st.is_disabled(tc.SUMMARIZE)
    for _ in range(5):
        st.record(tc.EXPLAIN, 1.0, 1.0)          # a good run does not re-enable it
    assert st.is_disabled(tc.EXPLAIN)
    assert st.snapshot()["disabled"] == {tc.EXPLAIN: "overhead"}
    st.reset(tc.EXPLAIN)
    assert not st.is_disabled(tc.EXPLAIN)
    st.reset()
    assert st.snapshot() == {"disabled": {}, "n": {}, "unpriced": {}}


# ---- the planner -------------------------------------------------------------------------------

ON = {"CHEAPER_LAYER_MULTI_PROBE": "on"}
SHADOW = {"CHEAPER_LAYER_MULTI_PROBE": "shadow"}
OPT = {"x-cheaper-probe": "1"}


def req(text="Explain how this works", **extra):
    return {"model": "m", "max_tokens": 1024, "messages": [{"role": "user", "content": text}], **extra}


def plan(body=None, *, headers=OPT, env=ON, candidates=L2, state=None, **kw):
    return mp.plan_probe(req() if body is None else body, headers=headers, env=env, candidates=candidates,
                         state=state or mp.ProbeState(), **kw)


def test_a_typical_request_is_refused_on_predicted_overhead_and_says_how_much():
    p = plan()
    assert (p.go, p.reason, p.task_class) == (False, "predicted_overhead", tc.EXPLAIN)
    assert p.predicted_overhead == pytest.approx(1.0) and len(p.legs) == 2


def test_the_planner_goes_only_when_losers_are_cancelled_early_on_an_output_heavy_request():
    p = plan(loser_fraction=0.05, expected_output=4000)
    assert (p.go, p.reason, p.apply) == (True, "ok", True)
    assert 0.04 < p.predicted_overhead < mp.OVERHEAD_CAP
    assert plan(loser_fraction=0.05, expected_output=4000, cancel_billing="full").go is False


@pytest.mark.parametrize("body,why", [
    (req(stream=True), "stream"), (req(tools=[{"name": "x"}]), "has_tools"),
    (req(tool_choice={"type": "auto"}), "has_tools"), (req(thinking={"type": "enabled"}), "thinking"),
    (req("Fix the crash in the parser"), "class"), (req("Write a function that parses dates"), "class"),
    (req("hello there"), "class"), (req("Explain this and summarize it"), "class_confidence"),
    ({"model": "m", "messages": [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": "x"}]}]}, "no_plain_user_turn"),
    ({"model": "m", "messages": []}, "no_plain_user_turn"), ([1], "shape")])
def test_ineligible_requests_are_refused_with_the_reason(body, why):
    p = plan(body, loser_fraction=0.0, expected_output=4000)
    assert p.go is False and p.reason == why and p.apply is False


def test_every_task_class_eligible_for_probing_matches_the_cascade_set():
    import cascade
    assert mp.ELIGIBLE_CLASSES == cascade.ELIGIBLE_CLASSES
    assert not set(mp.ELIGIBLE_CLASSES) & tc.CRITICAL


def test_a_disabled_class_and_unusable_legs_are_refused():
    st = mp.ProbeState()
    st.disabled[tc.EXPLAIN] = "overhead"
    assert plan(state=st).reason == "class_disabled"
    assert plan(candidates=[A]).reason == "too_few_legs"
    assert plan(candidates=[A, mp.Leg("x", 0.05, None)]).reason == "unpriced_legs"
    assert plan(candidates=L2, usable=lambda p: p == "a").reason == "too_few_legs"


# ---- kill switches (vacuous until `multi_probe` is in layer_kit.LAYERS, so the control comes first) --

def test_the_layer_is_registered_and_the_env_modes_are_read():
    assert mp.LAYER in lk.LAYERS
    assert lk.layer_mode(mp.LAYER, env=SHADOW) == "shadow" and lk.layer_mode(mp.LAYER, env=ON) == "on"
    assert lk.layer_mode(mp.LAYER, env={}) == "off" and lk.layer_mode(mp.LAYER, env={
        "CHEAPER_LAYER_MULTI_PROBE": "maybe"}) == "off"


@pytest.mark.parametrize("env,headers", [
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, OPT),
    (ON, {**OPT, "x-cheaper-layers-off": "multi_probe"}), (ON, {**OPT, "x-cheaper-layers-off": "all"}),
    ({}, OPT)])
def test_every_kill_switch_stops_the_planner(env, headers):
    p = plan(headers=headers, env=env, loser_fraction=0.05, expected_output=4000)
    assert (p.go, p.reason, p.apply) == (False, "off", False)
    assert plan(headers=OPT, env=ON, loser_fraction=0.05, expected_output=4000).go is True   # control


def test_shadow_runs_the_gates_but_never_applies_and_does_not_need_the_opt_in():
    p = plan(headers={}, env=SHADOW, loser_fraction=0.05, expected_output=4000)
    assert (p.go, p.mode, p.apply, p.opted_in) == (True, "shadow", False, False)
    assert plan(headers={}, env=ON, loser_fraction=0.05, expected_output=4000).reason == "no_opt_in"


def test_the_planner_never_raises_and_never_keeps_a_credential_or_prompt_text():
    assert plan(state=object()).reason == "fault"
    hdr = {**OPT, "authorization": "Bearer SECRET-KEY-123", "x-api-key": "SECRET-KEY-456"}
    p = plan(req("Explain ZEBRA-PROMPT-TEXT"), headers=hdr, loser_fraction=0.05, expected_output=4000)
    assert "SECRET" not in repr(p) and "ZEBRA" not in repr(p)


def test_planning_stays_inside_the_latency_budget_on_a_large_body():
    big = req("Explain " + "word " * 80_000)
    runs = []
    for _ in range(30):
        with lk.timed() as t:
            plan(big)
        runs.append(t.ms)
    assert lk.p95(runs) < lk.LATENCY_BUDGET_MS


# ---- the shadow estimate and the ledger row ------------------------------------------------------

def _est():
    p = plan(loser_fraction=0.05, expected_output=4000)
    return mp.shadow_estimate(p, HARNESS), p


def test_a_shadow_estimate_models_best_and_worst_winner_and_never_changes_the_request():
    est, p = _est()
    assert est.k == 2 and est.overhead_best <= est.overhead_worst and est.extra_tokens > 0
    assert mp.shadow_estimate(mp.ProbePlan(False, "off"), HARNESS) is None
    body = req()
    before = json.dumps(body, sort_keys=True)
    plan(body)
    assert json.dumps(body, sort_keys=True) == before


def test_the_event_is_a_net_loss_in_tokens_spent_with_counts_only():
    est, _ = _est()
    kw = mp.event_kwargs(est, model="meta/llama-4-scout", request_id="r1", session="s1")
    assert kw["tokens_avoided"] == 0 and kw["tokens_spent"] == est.extra_tokens > 0
    assert kw["basis"] == mp.BASIS and len(kw["basis"]) <= 40
    assert set(kw["detail"]) == {"mode", "k", "class", "overhead_best_pct", "overhead_worst_pct"}
    assert json.loads(json.dumps(kw)) == kw


def test_the_event_lands_in_layer_events_as_a_net_loss_with_no_dollar_figure(tmp_path):
    import sqlite3
    from metrics import Metrics
    est, _ = _est()
    m = Metrics(str(tmp_path / "m.db"))
    assert m.record_layer_event(mp.LAYER, **mp.event_kwargs(est, model="meta/llama-4-scout",
                                                            request_id="r1")) is True
    c = sqlite3.connect(m.db_path)
    try:
        row = c.execute("SELECT layer, tokens_avoided, tokens_spent, dollars_avoided, basis "
                        "FROM layer_events").fetchall()
    finally:
        c.close()
    assert row == [(mp.LAYER, 0, est.extra_tokens, None, mp.BASIS)]


# ---- purity -------------------------------------------------------------------------------------------

def test_the_module_is_a_pure_library_that_imports_no_network_router_or_store():
    tree = ast.parse(open(os.path.join(APP_DIR, "multi_probe.py"), encoding="utf-8").read())
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert imported <= {"__future__", "re", "threading", "collections", "dataclasses", "typing",
                        "layer_kit", "task_class"}, imported
    assert not [n for n in ast.walk(tree) if isinstance(n, (ast.AsyncFunctionDef, ast.Await))]


# ---- faults are counted, a cost that cannot be read is unpriced, and unequal prices ------------------

class _Boom(dict):
    def get(self, *a, **k):
        raise RuntimeError("boom")


def _bumped(name, fn):
    mp.COUNTERS.reset()
    fn()
    return mp.COUNTERS.snapshot().get(name, 0)


def test_every_fault_is_counted_not_only_survived():
    assert _bumped("fault.plan_probe", lambda: plan(state=object())) == 1
    assert _bumped("fault.select_legs", lambda: mp.select_legs(object())) == 1
    assert _bumped("fault.quality_check", lambda: mp.quality_check(_Boom(a=1))) == 1
    assert _bumped("fault.probe_cost", lambda: mp.probe_cost(L2, None)) == 1
    assert _bumped("fault.shadow_estimate", lambda: mp.shadow_estimate(object(), HARNESS)) == 1
    assert _bumped("legs.malformed_quote", lambda: mp.legs_from_quotes([object()])) == 1
    assert mp.COUNTERS.snapshot()["legs.malformed_quote"] == 1


def test_a_cost_that_cannot_be_read_is_recorded_as_unpriced_and_counted():
    st = mp.ProbeState(window=2)
    mp.COUNTERS.reset()
    st.record(tc.EXPLAIN, "not-a-number", 1.0)
    st.record(tc.EXPLAIN, float("nan"), 1.0)
    assert st.snapshot()["unpriced"] == {tc.EXPLAIN: 2} and st.disabled == {tc.EXPLAIN: "blind"}
    assert mp.COUNTERS.snapshot()["fault.record"] == 1          # the nan is a quiet None, the string a fault


def test_with_unequal_prices_the_lowest_overhead_can_be_negative_but_never_below_the_cheapest_leg_alone():
    a, b = mp.Leg("a", 0.10, 0.30), mp.Leg("b", 0.39, 0.02)     # b is dearer on input, far cheaper on output
    u = mp.Usage(200, 0, 8000)
    lo, hi = mp.overhead_range((a, b), u, loser_fraction=0.05)
    assert lo < 0 < hi and hi == pytest.approx(mp.predicted_overhead((a, b), u, loser_fraction=0.05))
    est = mp.shadow_estimate(mp.ProbePlan(True, "ok", legs=(a, b), task_class=tc.EXPLAIN), u, loser_fraction=0.05)
    assert est.overhead_best == pytest.approx(lo) and est.overhead_worst == pytest.approx(hi)
    single = min(mp.leg_cost(g, u) for g in (a, b))
    assert mp.probe_cost((a, b), u, winner=1, loser_fraction=0.05).probe > single


def test_a_probe_never_costs_less_than_its_cheapest_leg_called_alone_over_a_grid():
    import random
    rng = random.Random(7)
    for _ in range(300):
        legs = tuple(mp.Leg(str(i), rng.uniform(0.01, 2), rng.uniform(0.01, 8)) for i in range(rng.choice((2, 3))))
        u = mp.Usage(rng.randint(1, 400_000), 0, rng.randint(1, 9000))
        floor = min(mp.leg_cost(g, u, warm=True) for g in legs)
        for w in range(len(legs)):
            pc = mp.probe_cost(legs, u, winner=w, loser_fraction=rng.choice((0.0, 0.05, 0.5, 1.0)))
            assert pc.probe >= floor - 1e-12 and pc.extra_tokens >= 0

