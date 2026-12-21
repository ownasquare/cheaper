"""budget_allocator.py: the session token-budget allocator (layer `allocate`).

What these pin, each as a test that goes red when its line is broken (the mutation check in
scripts/mutate_budget_allocator.py breaks them one at a time and requires a named test to fail):

  * known answers computed BY HAND from the formula in the module docstring, not read back from it;
  * the ceiling tightens monotonically as the budget depletes, and is never below the class floor;
  * the user can override (header beats env), disable (`off`), and an unparseable value is ignored;
  * a session with no id, no budget or too little history gets NO ceiling;
  * shadow changes nothing downstream; off reads nothing; no prompt text is stored anywhere;
  * the interface to the shipped budget layer can only lower a hint, never raise it.
"""

import json
import math
import os
import random
import sys
from dataclasses import asdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import budget_allocator as ba  # noqa: E402
import layer_kit as lk  # noqa: E402
import output_budget as ob  # noqa: E402

CANARY = "CANARY-PROMPT-TEXT-7f3a"
SUMMARY_BODY = {"model": "claude-sonnet-4-5", "max_tokens": 4096,
                "messages": [{"role": "user", "content": "Summarize the notes. " + CANARY}]}
ON = {"CHEAPER_LAYER_ALLOCATE": "on"}
SHADOW = {"CHEAPER_LAYER_ALLOCATE": "shadow"}


@pytest.fixture(autouse=True)
def _allocate_is_a_known_layer(monkeypatch):
    """`layer_mode` returns off for a name outside LAYERS; the registration lands in its own
    commit, so these tests must not depend on it. A no-op once the name is registered."""
    if "allocate" not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + ("allocate",))


def state(turns=4, spent=0.12, out_usd=0.08, out_tokens=1600, non_out=0.01, budget=1.0, **kw):
    """4 turns of ($0.01 non-output + $0.02 output, 400 tokens): $5e-05 per output token."""
    return ba.SessionState(turns=turns, spent_usd=spent, out_usd=out_usd, out_tokens=out_tokens,
                           non_out_ewma_usd=non_out, budget_usd=budget, **kw)


# ------------------------------------------------------------------ known answers, by hand


def test_known_answer_paced_ceiling():
    # remaining 1.00 - 0.12 = 0.88; turns left max(5, ceil(4 * 1.0)) = 5; allowance 0.88 / 5 = 0.176;
    # output allowance 0.176 - 0.01 = 0.166; price 0.08 / 1600 = 5e-05; 0.166 / 5e-05 = 3320.
    c = ba.ceiling_for(state(), "summarize")
    assert (c.tokens, c.basis, c.floor_applied) == (3320, "paced", False)
    assert c.allowance_usd == pytest.approx(0.176) and c.remaining_turns == 5
    assert c.task_class == "summarize"


def test_known_answer_a_longer_session_plans_for_more_remaining_turns():
    # 10 turns: turns left 10; (1.00 - 0.30) / 10 = 0.07; minus 0.01 = 0.06; price 5e-05 -> 1200.
    c = ba.ceiling_for(state(turns=10, spent=0.30, out_usd=0.20, out_tokens=4000), "explain")
    assert (c.tokens, c.basis, c.remaining_turns) == (1200, "paced", 10)


def test_known_floors_follow_the_budget_layers_own_class_targets():
    assert ba.class_floors() == {"summarize": 244, "explain": 488, "review": 366}
    b, hinted = ob.load_budgets()
    for cls, f in ba.class_floors().items():
        assert f == math.ceil(0.61 * b[cls]) and f < b[cls]      # the ceiling CAN change a hint
        assert cls in hinted


def test_input_dominates_sits_on_the_floor_and_says_so():
    c = ba.ceiling_for(state(non_out=0.30), "summarize")          # 0.30 > allowance 0.176
    assert (c.tokens, c.basis, c.floor_applied) == (244, "input_dominates", True)


def test_exhausted_budget_sits_on_the_floor():
    c = ba.ceiling_for(state(spent=1.05), "review")
    assert (c.tokens, c.basis, c.floor_applied) == (366, "budget_exhausted", True)
    assert c.allowance_usd == 0.0


def test_a_small_positive_figure_is_raised_to_the_floor():
    # output allowance 0.176 - 0.1695 = 0.0065 -> 130 tokens, under the 244 floor.
    c = ba.ceiling_for(state(non_out=0.1695), "summarize")
    assert (c.tokens, c.basis, c.floor_applied) == (244, "floor", True)


def test_the_ceiling_is_capped():
    c = ba.ceiling_for(state(budget=10_000.0), "summarize")
    assert c.tokens == ba.CEILING_CAP and c.basis == "paced"


# ------------------------------------------------------------ monotonic, floor, never raises


def test_ceiling_tightens_monotonically_as_the_budget_depletes():
    seen = []
    for k in range(0, 121):
        spent = 0.12 + k * 0.0075                                  # up to 1.02: past exhaustion
        seen.append(ba.ceiling_for(state(spent=spent), "summarize"))
    toks = [c.tokens for c in seen]
    assert all(t is not None for t in toks)
    assert all(b <= a for a, b in zip(toks, toks[1:])), toks
    assert toks[0] > toks[-1] == 244                               # it really moved, and ends on the floor
    assert len(set(toks)) > 10                                     # not a step function
    assert {c.basis for c in seen} >= {"paced", "floor", "budget_exhausted"}


def test_ceiling_is_never_below_the_class_floor_for_any_state():
    rng = random.Random(7)
    floors = ba.class_floors()
    n = 0
    for _ in range(600):
        st = ba.SessionState(
            turns=rng.randint(0, 60), spent_usd=rng.uniform(0, 3), out_usd=rng.uniform(0, 2),
            out_tokens=rng.randint(0, 50_000), non_out_ewma_usd=rng.uniform(0, 0.5),
            budget_usd=rng.choice([None, 0.05, 0.5, 1.0, 5.0]), disabled=rng.random() < 0.1)
        for cls in ("summarize", "explain", "review", "code_fix", "code_gen", "default"):
            c = ba.ceiling_for(st, cls)
            if c.tokens is not None:
                n += 1
                assert c.tokens >= floors[cls], (st, cls, c)
    assert n > 200                                                 # the loop really produced ceilings


def test_a_garbage_state_never_raises_and_gives_no_ceiling():
    for junk in ("x", 5, object(), {"turns": 3}):
        c = ba.ceiling_for(junk, "summarize")
        assert c.tokens is None and c.basis == "error"


def test_critical_and_unhinted_classes_get_no_output_ceiling_but_get_the_allowance():
    for cls, basis in (("code_fix", "critical_class"), ("code_gen", "critical_class"),
                       ("default", "class_not_hinted")):
        c = ba.ceiling_for(state(), cls)
        assert c.tokens is None and c.basis == basis
        assert c.allowance_usd == pytest.approx(0.176)             # a pruning layer can still read this


# ------------------------------------------------------- stand-downs: no ceiling is the answer


def test_a_session_with_no_budget_yields_no_ceiling():
    assert ba.ceiling_for(state(budget=None), "summarize").basis == "no_budget"
    assert ba.ceiling_for(state(budget=None), "summarize").tokens is None


def test_no_session_yields_no_ceiling_and_the_book_refuses_an_empty_id():
    assert ba.ceiling_for(None, "summarize").basis == "no_session"
    book = ba.SessionBook()
    assert book.state_for("", ba.BudgetSetting("usd", 5.0, "env")) is None
    assert book.state_for(None, ba.BudgetSetting("usd", 5.0, "env")) is None


def test_warmup_no_output_history_and_disabled():
    assert ba.ceiling_for(state(turns=2), "summarize").basis == "warmup"
    assert ba.ceiling_for(state(out_tokens=0, out_usd=0.0), "summarize").basis == "no_output_history"
    assert ba.ceiling_for(state(disabled=True), "summarize").basis == "disabled"


def test_two_chats_never_share_a_budget():
    book = ba.SessionBook()
    a = book.state_for("chat-a", ba.BudgetSetting("usd", 1.0, "header"), now=1.0)
    b = book.state_for("chat-b", ba.BudgetSetting("usd", 9.0, "header"), now=1.0)
    book.observe("chat-a", 0.1, 0.1, 100)
    assert (a.turns, b.turns) == (1, 0) and a is not b and (a.budget_usd, b.budget_usd) == (1.0, 9.0)


# ---------------------------------------------------------- the user's budget, override, disable


def test_header_beats_env_and_both_parse():
    env = {ba.ENV_BUDGET: "5"}
    assert ba.resolve_budget({}, env) == ba.BudgetSetting("usd", 5.0, "env")
    assert ba.resolve_budget({"X-Cheaper-Session-Budget": "2.5"}, env) == \
        ba.BudgetSetting("usd", 2.5, "header")
    assert ba.resolve_budget({}, {}) == ba.BudgetSetting("unset", None, "none")


def test_off_disables_from_either_source_and_wins_over_a_number():
    for words in ("off", "OFF", "0", "none", "false", "disabled"):
        assert ba.resolve_budget({"x-cheaper-session-budget": words}, {ba.ENV_BUDGET: "9"}).kind == "off"
        assert ba.resolve_budget({}, {ba.ENV_BUDGET: words}).kind == "off"


def test_an_unparseable_or_out_of_range_value_is_ignored_and_the_next_source_applies():
    env = {ba.ENV_BUDGET: "7"}
    for bad in ("abc", "nan", "inf", "-3", "0.001", "1e12", ""):
        s = ba.resolve_budget({"x-cheaper-session-budget": bad}, env)
        assert s == ba.BudgetSetting("usd", 7.0, "env"), bad
    assert ba.resolve_budget({"x-cheaper-session-budget": "abc"}, {}).kind == "unset"


def test_off_turns_a_live_session_off_and_a_later_number_turns_it_back_on():
    book = ba.SessionBook()
    st = book.state_for("s", ba.BudgetSetting("usd", 3.0, "env"), now=1.0)
    assert st.budget_usd == 3.0 and st.budget_source == "user" and not st.disabled
    book.state_for("s", ba.BudgetSetting("off", None, "header"), now=2.0)
    assert st.disabled and st.budget_usd is None
    book.state_for("s", ba.BudgetSetting("usd", 4.0, "header"), now=3.0)
    assert not st.disabled and st.budget_usd == 4.0


# ------------------------------------------------------------------------ derived default


def test_derive_budget_known_answers():
    assert ba.derive_budget([1, 2, 3, 4, 5]) == 5.0                # p90 of 5 values: ceil(4.5) = 5th
    assert ba.derive_budget([1, 2, 3, 4]) is None                  # fewer than DERIVE_MIN
    assert ba.derive_budget([]) is None
    assert ba.derive_budget([0, 0, 0, 0, 0, 7]) is None            # zero-spend sessions do not count
    # 25 values: only the last 20 are read (6..25), p90 of 20 values is the 18th = 23.
    assert ba.derive_budget(list(range(1, 26))) == 23.0
    assert ba.derive_budget([float("nan"), "x", None, 1, 2, 3, 4, 5]) == 5.0


def test_idle_sessions_finish_into_the_history_and_seed_a_derived_default():
    clock = [0.0]
    book = ba.SessionBook(idle_s=100.0, clock=lambda: clock[0])
    unset = ba.BudgetSetting("unset", None, "none")
    for i in range(1, 6):                                          # five sessions spending $1..$5
        book.state_for(f"old-{i}", unset)
        book.observe(f"old-{i}", float(i) - 0.5, 0.5, 100)
    clock[0] = 500.0                                               # all five are idle now
    fresh = book.state_for("new", unset)
    assert list(book.history) == [1.0, 2.0, 3.0, 4.0, 5.0]
    assert (fresh.budget_usd, fresh.budget_source) == (5.0, "derived")
    assert book.state_for("new", ba.BudgetSetting("usd", 2.0, "header")).budget_source == "user"
    assert book.state_for("new", unset).budget_source in ("none", "derived")   # a user number does not stick


def test_no_derived_default_before_five_sessions_have_finished():
    book = ba.SessionBook()
    st = book.state_for("only", ba.BudgetSetting("unset", None, "none"))
    assert st.budget_usd is None and st.budget_source == "none"


def test_the_book_is_bounded_and_evicts_least_recently_used():
    book = ba.SessionBook(max_sessions=3)
    unset = ba.BudgetSetting("unset", None, "none")
    for i in range(5):
        book.state_for(f"s{i}", unset, now=float(i))
        book.observe(f"s{i}", 1.0, 0.0, 0)
    assert list(book._s) == ["s2", "s3", "s4"]
    assert len(book.history) == 2


# -------------------------------------------------------------------------------- pricing


def fake_price(model, in_tok=0, out_tok=0, cache_read=0, cache_create_5m=0, cache_create_1h=0):
    if model != "m":
        return None
    return in_tok * 1e-6 + cache_read * 1e-7 + cache_create_5m * 2e-6 + cache_create_1h * 3e-6 \
        + out_tok * 5e-6


def usage(**kw):
    u = {"usage_source": "body", "status": 200, "input_tokens": 100, "output_tokens": 200,
         "cache_read": 1000, "cache_create_5m": 50, "cache_create_1h": 10}
    u.update(kw)
    return u


def test_usage_dollars_splits_output_from_the_rest_exactly():
    non_out, out_usd, tok = ba.usage_dollars(usage(), "m", fake_price)
    assert non_out == pytest.approx(100e-6 + 1000e-7 + 50 * 2e-6 + 10 * 3e-6)   # 0.00033
    assert out_usd == pytest.approx(200 * 5e-6) and tok == 200


def test_usage_dollars_refuses_what_it_cannot_price_instead_of_guessing():
    assert ba.usage_dollars(usage(usage_source="estimate"), "m", fake_price) is None
    assert ba.usage_dollars(usage(usage_source=None), "m", fake_price) is None
    assert ba.usage_dollars(usage(status=529), "m", fake_price) is None
    assert ba.usage_dollars(usage(output_tokens=None), "m", fake_price) is None
    assert ba.usage_dollars(usage(output_tokens=True), "m", fake_price) is None
    assert ba.usage_dollars(usage(), "unpriced-model", fake_price) is None
    assert ba.usage_dollars(usage(), "", fake_price) is None
    assert ba.usage_dollars("not a mapping", "m", fake_price) is None


def test_usage_dollars_matches_the_catalogs_own_total():
    import pricing
    u = usage(input_tokens=1200, output_tokens=800, cache_read=40000, cache_create_5m=3000, cache_create_1h=0)
    non_out, out_usd, _ = ba.usage_dollars(u, "claude-sonnet-4-5")
    total = pricing.cost_of_model("claude-sonnet-4-5", in_tok=1200, out_tok=800, cache_read=40000,
                                  cache_create_5m=3000)
    assert total is not None and non_out + out_usd == pytest.approx(total) and out_usd > 0


def test_record_turn_counts_a_bad_figure_as_unpriced_and_changes_nothing_else():
    st = ba.SessionState()
    for bad in ((None, 1, 1), (1, -1, 1), (float("nan"), 1, 1), (1, 1, True), (1, 1, "9")):
        assert st.record_turn(*bad) is False
    assert (st.turns, st.spent_usd, st.out_tokens, st.unpriced) == (0, 0.0, 0, 5)
    assert st.record_turn(0.01, 0.02, 400) and st.turns == 1 and st.non_out_ewma_usd == 0.01
    st.record_turn(0.03, 0.02, 400)
    assert st.non_out_ewma_usd == pytest.approx(0.3 * 0.03 + 0.7 * 0.01)


# --------------------------------------------------------------------------- the stage


def primed_book(session="s1", n=4):
    # A fixed clock: the stage reads the book's own clock, and the book sweeps a session idle longer than `idle_s`, so
    # a state stamped now=1.0 under the real wall clock is evicted before the stage ever sees it.
    book = ba.SessionBook(clock=lambda: 1.0)
    book.state_for(session, ba.BudgetSetting("usd", 1.0, "header"), now=1.0)
    for _ in range(n):
        book.observe(session, 0.01, 0.02, 400)
    return book


def test_off_by_default_reads_nothing_and_records_nothing():
    sink, book = lk.MemorySink(), ba.SessionBook()
    assert ba.plan_allocation(SUMMARY_BODY, session="s1", sink=sink, env={}, book=book) == (None, None)
    assert sink.events == [] and book._s == {}


def test_kill_switches_turn_it_off():
    for env, headers in (({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None),
                         (ON, {"x-cheaper-layers-off": "allocate"}), (ON, {"x-cheaper-layers-off": "all"})):
        assert ba.plan_allocation(SUMMARY_BODY, headers=headers, session="s", env=env,
                                  book=ba.SessionBook()) == (None, None)


def test_shadow_decides_and_records_but_hands_nothing_downstream_and_never_edits_the_body():
    sink, book = lk.MemorySink(), primed_book()
    before = json.dumps(SUMMARY_BODY, sort_keys=True)
    advice, ctx = ba.plan_allocation(SUMMARY_BODY, headers={"x-cheaper-session-budget": "1"},
                                     session="s1", sink=sink, env=SHADOW, book=book)
    assert advice is None and ctx is not None and ctx.mode == "shadow" and not ctx.advised
    assert json.dumps(SUMMARY_BODY, sort_keys=True) == before
    (ev,) = sink.events
    assert (ev.layer, ev.action, ev.applied) == ("allocate", "shadow", False)
    assert ev.detail["ceiling_tokens"] == ctx.ceiling.tokens is not None


def test_on_hands_the_ceiling_on_and_still_never_edits_the_body():
    sink, book = lk.MemorySink(), primed_book()
    before = json.dumps(SUMMARY_BODY, sort_keys=True)
    advice, ctx = ba.plan_allocation(SUMMARY_BODY, headers={"x-cheaper-session-budget": "1"},
                                     session="s1", sink=sink, env=ON, book=book)
    assert advice is ctx.ceiling and advice.tokens == 3320 and ctx.advised
    assert json.dumps(SUMMARY_BODY, sort_keys=True) == before
    assert sink.events[0].action == "advise" and sink.events[0].applied is False


def test_a_stand_down_is_logged_with_its_basis():
    sink = lk.MemorySink()
    advice, ctx = ba.plan_allocation(SUMMARY_BODY, session="", sink=sink, env=ON,
                                     book=ba.SessionBook())
    assert advice is None and ctx.ceiling.basis == "no_session"
    assert sink.events[0].action == "skip:no_session" and sink.events[0].reason == "no_session"
    advice, ctx = ba.plan_allocation({"model": "x"}, session="s", sink=sink, env=ON,
                                     book=ba.SessionBook())
    assert ctx.ceiling.basis == "shape" and sink.events[-1].action == "skip:shape"


def test_the_stage_never_raises_on_garbage():
    for body in (None, [], "x", 7, {"messages": 3}):
        advice, ctx = ba.plan_allocation(body, session="s", env=ON, book=ba.SessionBook(),
                                         headers=object())
        assert advice is None


def test_the_ceiling_lowers_the_budget_layers_hint_through_its_own_budgets_argument():
    budgets, hinted = ob.load_budgets()
    assert budgets["summarize"] == 400
    tight = ba.Ceiling(250, "floor", True, task_class="summarize")
    adjusted = ba.budgets_with_ceiling(budgets, "summarize", tight)
    assert adjusted["summarize"] == 250 and budgets["summarize"] == 400   # a copy, not an edit
    env = {"CHEAPER_LAYER_BUDGET": "on"}
    out, ctx = ob.pre_forward(SUMMARY_BODY, env=env, budgets=adjusted, hint_classes=hinted)
    assert ob.hint_text(250) in out["messages"][0]["content"] and ctx.plan.target == 250
    plain, _ = ob.pre_forward(SUMMARY_BODY, env=env)
    assert ob.hint_text(400) in plain["messages"][0]["content"]


def test_a_ceiling_can_only_lower_a_target_never_raise_it_or_go_under_the_minimum():
    budgets = {"summarize": 400, "explain": 800}
    assert ba.budgets_with_ceiling(budgets, "summarize", ba.Ceiling(5000, "paced", False))["summarize"] == 400
    assert ba.budgets_with_ceiling(budgets, "summarize", ba.Ceiling(10, "x", True))["summarize"] == ob.MIN_TARGET
    for c in (None, ba.Ceiling(None, "no_budget", False)):
        assert ba.budgets_with_ceiling(budgets, "summarize", c) == budgets
    assert ba.budgets_with_ceiling(budgets, "review", ba.Ceiling(100, "x", True)) == budgets


def test_post_usage_folds_the_call_in_for_shadow_and_on_and_records_no_saving():
    for env in (SHADOW, ON):
        sink, book = lk.MemorySink(), primed_book()
        _, ctx = ba.plan_allocation(SUMMARY_BODY, headers={"x-cheaper-session-budget": "1"},
                                    session="s1", sink=sink, env=env, book=book)
        ba.post_usage(ctx, usage(output_tokens=5000), "m", sink=sink, book=book, price=fake_price)
        st = book._s["s1"]
        assert st.turns == 5 and st.out_tokens == 1600 + 5000
        obs = sink.events[-1]
        assert obs.action == "observe" and obs.observed == {"output_tokens": 5000}
        assert obs.detail["over_ceiling_tokens"] == 5000 - 3320
        assert obs.est_tokens_avoided is None and obs.est_basis is None      # no counterfactual exists


def test_post_usage_counts_an_unpriced_call_and_adds_no_event():
    sink, book = lk.MemorySink(), primed_book()
    _, ctx = ba.plan_allocation(SUMMARY_BODY, headers={"x-cheaper-session-budget": "1"},
                                session="s1", sink=sink, env=SHADOW, book=book)
    n = len(sink.events)
    ba.post_usage(ctx, usage(usage_source="estimate"), "m", sink=sink, book=book, price=fake_price)
    ba.post_usage(None, usage(), "m", sink=sink, book=book, price=fake_price)
    assert book._s["s1"].unpriced == 1 and book._s["s1"].turns == 4 and len(sink.events) == n


# ------------------------------------------------------------------------- privacy, latency


def test_no_prompt_text_is_stored_in_the_state_the_book_or_any_event():
    sink, book = lk.MemorySink(), primed_book()
    for env in (SHADOW, ON):
        _, ctx = ba.plan_allocation(SUMMARY_BODY, headers={"x-cheaper-session-budget": "1"},
                                    session="s1", sink=sink, env=env, book=book)
        ba.post_usage(ctx, usage(), "m", sink=sink, book=book, price=fake_price)
    blobs = [json.dumps(asdict(book._s["s1"])), json.dumps(list(book.history))]
    blobs += [json.dumps(e.to_dict(), default=str) for e in sink.events]
    assert len(sink.events) >= 4
    assert not any(CANARY in b for b in blobs)
    for name, v in asdict(book._s["s1"]).items():             # numbers, one flag, one enum string
        assert isinstance(v, (int, float, bool, type(None))) or name == "budget_source", name


def test_the_stage_stays_far_under_the_latency_budget_on_a_large_conversation():
    msgs = [{"role": "user" if i % 2 == 0 else "assistant", "content": "x" * 900}
            for i in range(2000)]
    msgs.append({"role": "user", "content": "Summarize the notes."})
    body = {"model": "claude-sonnet-4-5", "messages": msgs}
    book, times = primed_book(), []
    for _ in range(60):
        with lk.timed() as t:
            ba.plan_allocation(body, headers={"x-cheaper-session-budget": "1"}, session="s1",
                               env=SHADOW, book=book)
        times.append(t.ms)
    assert lk.p95(times) < 50.0 < lk.LATENCY_BUDGET_MS
