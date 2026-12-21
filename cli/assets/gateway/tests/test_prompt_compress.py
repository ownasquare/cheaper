"""prompt_compress: a shadow scorer that never writes `system`.

What is pinned: the economics (the provider's per-model read prices, which models a changed `system` breaks, the
break-even arithmetic and the relayed figures it reproduces); relevance and the bounded in-memory tracker; the
fail-closed meaning of "required" (undeclared, pinned by cache_control, over the size cap: never scored, never marked);
the cost of the switch each decision would be; and that the body object comes back untouched in every mode.
"""

import builtins
import copy
import json
import random
import threading

import pytest

import cache_prefix as cp
import layer_kit as lk
import prompt_compress as pc
import task_class as tc

SHADOW = {pc.ENV_NAME: "shadow"}
ON = {pc.ENV_NAME: "on"}

SQL = "database migration schema index query table column constraint transaction rollback postgres replica " * 3
MEET = "meeting agenda minutes attendees decisions followups calendar invitation scheduling reminder " * 3
SQL_D, MEET_D = pc.digest(SQL), pc.digest(MEET)
ASK_SQL = "Please summarize the database migration schema changes."
ASK_MEET = "Please summarize the meeting minutes and decisions."
BLOCKS = [{"type": "text", "text": SQL}, {"type": "text", "text": MEET}]
THINKING = {"role": "assistant", "content": [{"type": "thinking", "thinking": "", "signature": "x"},
                                             {"type": "text", "text": "ok"}]}


def convo(final=ASK_SQL, *, turns=0, system=None, model="claude-sonnet-4-6", extra=None, bulk=0):
    msgs = []
    for i in range(turns):
        msgs.append({"role": "user", "content": "earlier question %d %s" % (i, "pad " * bulk)})
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": "answer %d" % i}]})
    msgs.append({"role": "user", "content": final})
    b = {"model": model, "max_tokens": 1024, "messages": msgs}
    b["system"] = BLOCKS if system is None else system
    b.update(extra or {})
    return b


def warm(trk, n=pc.MIN_TURNS, ask=ASK_SQL, session="s", system=None, declared=(SQL_D, MEET_D)):
    """n judged requests, each a later turn of the same session."""
    for i in range(n):
        out, ctx = pc.pre_forward(convo(ask, turns=i + 1, system=system), env=SHADOW, session=session,
                                  tracker=trk, compressible=declared)
        assert ctx.plan.reason == "ok"


@pytest.fixture(autouse=True)
def clean():
    pc.COUNTERS.reset()
    pc.DEFAULT._s.clear()
    yield
    pc.COUNTERS.reset()
    pc.DEFAULT._s.clear()


# --- the economics --------------------------------------------------------------------------------

@pytest.mark.parametrize("model,want", [
    ("claude-fable-5-2", 0.025), ("claude-fable-5-1", 0.025), ("claude-mythos-5-2", 0.025),
    ("claude-mythos-5-1", 0.025), ("claude-opus-5-5", 0.05), ("claude-sonnet-5-5", 0.05),
    ("claude-haiku-5-5", 0.1), ("claude-opus-5", 0.1), ("claude-fable-5", 0.1), ("claude-sonnet-4-6", 0.1),
    ("claude-fable-5-20260101", 0.1), ("", 0.1), (None, 0.1)])
def test_the_read_multiplier_follows_the_providers_price_table(model, want):
    assert pc.read_multiplier(model) == want


@pytest.mark.parametrize("model,want", [
    ("claude-fable-5-2", "400"), ("claude-mythos-5-2", "400"), ("claude-mythos-5-1", "400"),
    ("claude-fable-5-1", "possible_400"), ("claude-opus-5-5", "possible_400"),
    ("claude-sonnet-5-5", "possible_400"), ("claude-haiku-5-5", "possible_400"),
    ("claude-opus-5", None), ("claude-sonnet-5", None), ("claude-fable-5", None), ("claude-sonnet-4-6", None)])
def test_a_changed_system_after_thinking_is_a_400_only_on_the_preserved_thinking_models(model, want):
    assert pc.prefix_check_risk(model, True) == want
    assert pc.prefix_check_risk(model, False) is None            # no thinking in the history: nothing to fail


def test_the_break_even_formula_and_its_known_values():
    assert pc.switch_penalty(256_116, 0.1) == pytest.approx(294_533.4)
    assert pc.breakeven_calls(256_116, 10_000, 0.1) == 295
    assert pc.breakeven_calls(256_116, 10_000, 0.05) == 615
    assert pc.breakeven_calls(256_116, 10_000, 0.025) == 1255          # cheaper reads: a longer wait
    assert pc.breakeven_calls(339_466, 1_000, 0.1) == 3904 and pc.breakeven_calls(339_466, 10_000, 0.1) == 391
    assert pc.breakeven_calls(256_116, 1_000, 0.1) == 2946                  # calls are rounded UP: 2945.3 is not enough
    assert pc.breakeven_calls(256_116, 0, 0.1) is None and pc.gain_per_call(-5, 0.1) == 0
    assert pc.switch_penalty(-1, 0.1) == 0


def test_the_relayed_numbers_are_reproduced_from_the_step_one_figures():
    assert pc.breakeven_calls(339_466, 1_000, 0.1) == pytest.approx(3990, rel=0.025)       # board row 72
    assert pc.breakeven_calls(339_466, 10_000, 0.1) == pytest.approx(399, rel=0.025)
    assert pc.session_saving_share(1_000) == pytest.approx(0.00216, rel=0.015)             # 0.216 percent
    assert pc.session_saving_share(1_000) == pytest.approx(0.0021823, abs=2e-6)
    assert pc.session_saving_share(1_000, n_calls=10 ** 9) == pytest.approx(0.0020652, abs=2e-6)


@pytest.mark.parametrize("kw", [{"d_tokens": 0}, {"d_tokens": -1}, {"d_tokens": 5, "n_calls": 0},
                                {"d_tokens": 5, "r": 0}, {"d_tokens": 5, "mean_prompt": 0}])
def test_the_saving_ceiling_is_zero_for_degenerate_input(kw):
    assert pc.session_saving_share(**kw) == 0.0


# --- relevance -----------------------------------------------------------------------------------

def test_a_segment_about_the_turn_scores_high_and_an_unrelated_one_scores_zero():
    turn = pc.vocab(ASK_SQL)
    assert pc.relevance(pc.vocab(SQL), turn) >= 50
    assert pc.relevance(pc.vocab(MEET), turn) == 0


def test_a_turn_with_nothing_to_judge_by_scores_100_so_the_answer_errs_toward_keeping():
    assert pc.relevance(pc.vocab(MEET), pc.vocab("ok")) == 100
    assert pc.relevance(pc.vocab(MEET), pc.vocab("please about would")) == 100        # stop words only
    assert pc.vocab("word " + "x" * 50_000 + " tail", cap=30) >= {"word", "tail"}      # head and tail survive


# --- the tracker ---------------------------------------------------------------------------------

def test_a_segment_is_stably_low_only_after_min_turns_low_turns_of_that_class():
    t = pc.Tracker()
    for i in range(pc.MIN_TURNS - 1):
        assert t.observe("s", tc.SUMMARIZE, MEET_D, 0)
    assert not t.stably_low("s", tc.SUMMARIZE, MEET_D)
    t.observe("s", tc.SUMMARIZE, MEET_D, 0)
    assert t.stably_low("s", tc.SUMMARIZE, MEET_D)
    assert not t.stably_low("s", tc.EXPLAIN, MEET_D) and not t.stably_low("other", tc.SUMMARIZE, MEET_D)


def test_a_score_exactly_at_the_low_bound_counts_as_low_and_one_above_breaks_the_run():
    t = pc.Tracker()
    for _ in range(pc.MIN_TURNS):
        t.observe("s", tc.SUMMARIZE, MEET_D, pc.LOW)
    assert t.stably_low("s", tc.SUMMARIZE, MEET_D)
    t.observe("s", tc.SUMMARIZE, MEET_D, pc.LOW + 1)
    assert not t.stably_low("s", tc.SUMMARIZE, MEET_D)
    for _ in range(pc.MIN_TURNS - 1):
        t.observe("s", tc.SUMMARIZE, MEET_D, 0)
    assert not t.stably_low("s", tc.SUMMARIZE, MEET_D)              # the high turn is still in the last six
    t.observe("s", tc.SUMMARIZE, MEET_D, 0)
    assert t.stably_low("s", tc.SUMMARIZE, MEET_D)


def test_memory_is_bounded_by_window_sessions_and_keys():
    t = pc.Tracker(max_sessions=3, max_keys=2, window=4)
    for _ in range(50):
        t.observe("a", tc.SUMMARIZE, MEET_D, 5)
    assert len(t._s["a"]["obs"][(tc.SUMMARIZE, MEET_D)]) == 4
    for k in ("aaaaaaaaaaa1", "aaaaaaaaaaa2", "aaaaaaaaaaa3"):
        t.observe("a", tc.EXPLAIN, k, 5)
    assert len(t._s["a"]["obs"]) == 2 and (tc.EXPLAIN, "aaaaaaaaaaa1") not in t._s["a"]["obs"]
    for s in ("b", "c", "d"):
        t.observe(s, tc.EXPLAIN, MEET_D, 5)
    assert len(t) == 3 and "a" not in t._s


@pytest.mark.parametrize("args", [("", tc.SUMMARIZE, MEET_D, 5), (None, tc.SUMMARIZE, MEET_D, 5),
                                  ("s", tc.DEFAULT, MEET_D, 5), ("s", "nope", MEET_D, 5),
                                  ("s", tc.SUMMARIZE, "xyz", 5), ("s", tc.SUMMARIZE, "a" * 11, 5),
                                  ("s", tc.SUMMARIZE, MEET_D, -1), ("s", tc.SUMMARIZE, MEET_D, 101),
                                  ("s", tc.SUMMARIZE, MEET_D, True), ("s", tc.SUMMARIZE, MEET_D, 5.0),
                                  ("s", tc.SUMMARIZE, MEET_D, "5")])
def test_bad_input_is_rejected_and_stores_nothing(args):
    t = pc.Tracker()
    assert t.observe(*args) is False and len(t) == 0


def test_concurrent_observers_neither_lose_the_bound_nor_raise():
    t = pc.Tracker(max_sessions=5, max_keys=4, window=6)
    errs = []

    def work(n):
        try:
            for i in range(300):
                t.observe("s%d" % (i % 9), tc.SUMMARIZE, "%012x" % (i % 7), i % 100)
                t.stably_low("s%d" % (i % 9), tc.SUMMARIZE, "%012x" % (i % 7))
        except Exception as exc:                       # pragma: no cover
            errs.append(exc)
    th = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    [x.start() for x in th]
    [x.join() for x in th]
    assert not errs and len(t) <= 5
    assert all(len(st["obs"]) <= 4 and all(len(d) <= 6 for d in st["obs"].values()) for st in t._s.values())


def test_the_last_set_round_trips_and_an_empty_session_is_ignored():
    t = pc.Tracker()
    assert t.last_set("s") == frozenset()
    t.commit_set("s", [MEET_D])
    assert t.last_set("s") == frozenset({MEET_D})
    t.commit_set("", [MEET_D])
    assert len(t) == 1



# --- required, declared, marked ------------------------------------------------------------------

FIX = "Please fix the crash in the parser."
TOOL_TURN = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": "ok"}]}


def judge(trk, final=ASK_SQL, *, turns=1, session="s", declared=(SQL_D, MEET_D), **kw):
    return pc.plan(convo(final, turns=turns, **kw), session=session, compressible=declared, tracker=trk)


def test_a_declared_unrelated_segment_is_marked_after_min_turns_and_a_relevant_one_is_not():
    t = pc.Tracker()
    warm(t)
    p = judge(t)
    assert p.reason == "ok" and [d for d, _ in p.would_compress] == [MEET_D]
    assert p.n_segments == 2 and p.n_required == 0 and p.ceiling_tokens == lk.est_tokens(len(MEET))
    assert p.harmed == 0


def test_nothing_is_marked_one_turn_early():
    t = pc.Tracker()
    warm(t, pc.MIN_TURNS - 1)
    assert judge(t).would_compress == ()
    warm(t, 1)
    assert [d for d, _ in judge(t).would_compress] == [MEET_D]


def test_without_a_declaration_nothing_is_ever_marked_and_everything_is_required():
    t = pc.Tracker()
    warm(t, 12, declared=())
    p = judge(t, declared=())
    assert p.would_compress == () and p.n_required == p.n_segments == 2
    assert len(t._s["s"]["obs"]) == 0                  # a required segment is never even scored


def test_a_required_segment_is_never_scored_or_marked_even_at_zero_relevance():
    t = pc.Tracker()
    warm(t, 12, declared=(SQL_D,))                     # MEET is not declared, and scores 0 against every turn
    p = judge(t, declared=(SQL_D,))
    assert p.would_compress == () and p.n_required == 1
    assert all(k[1] != MEET_D for k in t._s["s"]["obs"]) and not t.stably_low("s", tc.SUMMARIZE, MEET_D)


def test_a_block_that_carries_cache_control_is_required_even_when_declared():
    pinned = [{"type": "text", "text": SQL}, {"type": "text", "text": MEET, "cache_control": {"type": "ephemeral"}}]
    t = pc.Tracker()
    warm(t, 12, system=pinned)
    p = judge(t, system=pinned)
    assert p.would_compress == () and p.n_required == 1
    assert all(k[1] != MEET_D for k in t._s["s"]["obs"])


def test_the_header_declares_segments_like_the_argument_and_junk_is_ignored():
    t = pc.Tracker()
    hdr = {"x-cheaper-compressible": "nonsense, %s ,%s" % (MEET_D.upper(), "z" * 12)}
    for i in range(pc.MIN_TURNS):
        pc.pre_forward(convo(turns=i + 1), env=SHADOW, session="s", tracker=t, headers=hdr)
    p = pc.plan(convo(turns=7), session="s", headers=hdr, tracker=t)
    assert [d for d, _ in p.would_compress] == [MEET_D]


def test_a_string_system_is_one_segment_and_a_segment_over_the_size_cap_is_required(monkeypatch):
    p = pc.plan(convo(system=SQL), session="s", tracker=pc.Tracker())
    assert p.n_segments == 1 and p.n_required == 1
    assert pc.plan(convo(system=SQL), session="s", tracker=pc.Tracker(), compressible=[SQL_D]).n_required == 0
    monkeypatch.setattr(pc, "MAX_JUDGE_CHARS", 50)
    assert pc.plan(convo(), session="s", tracker=pc.Tracker(), compressible=[SQL_D, MEET_D]).n_required == 2


def _no_system():
    b = convo()
    del b["system"]
    return b


@pytest.mark.parametrize("make,kw,reason", [
    (lambda: convo(), {"session": ""}, "no_session"),
    (lambda: convo(), {"provider": "openai"}, "provider"),
    (lambda: {"model": "x"}, {}, "shape"),
    (lambda: convo(), {"headers": {"x-cheaper-literal": "1"}}, "literal"),
    (_no_system, {}, "no_system"),
    (lambda: convo(FIX), {}, "critical_class"),
    (lambda: convo("Good morning."), {}, "class_default"),
    (lambda: convo(extra={"messages": [TOOL_TURN]}), {}, "tool_result_turn"),
    (lambda: convo(extra={"messages": [{"role": "assistant", "content": "hi"}]}), {}, "no_user_turn")])
def test_every_skip_reason_judges_and_marks_nothing(make, kw, reason):
    t = pc.Tracker()
    for _ in range(pc.MIN_TURNS):
        for c in tc.CLASSES:
            t.observe("s", c, MEET_D, 0)
    args = dict(session="s", tracker=t, compressible=[SQL_D, MEET_D])
    args.update(kw)
    p = pc.plan(make(), **args)
    assert p.reason == reason and p.would_compress == () and p.scores == ()


def test_a_skipped_turn_still_reports_the_shape_of_the_system_prompt():
    for ask, reason in ((FIX, "critical_class"), ("Good morning.", "class_default")):
        p = pc.plan(convo(ask), session="s", tracker=pc.Tracker())
        assert p.reason == reason and p.n_segments == 2 and p.system_tokens > 0


# --- the cache cost of the decision --------------------------------------------------------------

def test_relevance_needs_turns_so_a_first_call_never_has_a_verdict():
    p = pc.plan(convo(turns=0), session="s", tracker=pc.Tracker(), compressible=[SQL_D, MEET_D])
    assert p.reason == "ok" and p.first_call and p.would_compress == () and p.verdict == "none"


def test_a_seeded_tracker_on_a_first_call_is_a_pin_candidate_and_costs_nothing():
    t = pc.Tracker()
    for _ in range(pc.MIN_TURNS):
        t.observe("s", tc.SUMMARIZE, MEET_D, 0)
    p = pc.plan(convo(turns=0), session="s", tracker=t, compressible=[SQL_D, MEET_D])
    assert p.verdict == "pin_candidate" and p.changed and p.penalty_eq == 0 and p.breakeven is None


def test_a_switch_after_thinking_on_a_preserved_thinking_model_is_blocked_by_the_prefix_check():
    t = pc.Tracker()
    warm(t)
    for model, risk, verdict in (("claude-fable-5-2", "400", "blocked_prefix_check"),
                                 ("claude-opus-5-5", "possible_400", "blocked_prefix_check"),
                                 ("claude-sonnet-4-6", None, "switch_pays_within_horizon")):
        b = convo(turns=2, model=model)
        b["messages"].insert(1, copy.deepcopy(THINKING))
        p = pc.plan(b, session="s", tracker=t, compressible=[SQL_D, MEET_D])
        assert p.risk == risk and p.verdict == verdict, model
    nothink = pc.plan(convo(turns=2, model="claude-fable-5-2"), session="s", tracker=t, compressible=[SQL_D, MEET_D])
    assert nothink.risk is None                         # no thinking in the history: nothing to fail yet


def _size_scenario(seg, bulk):
    sysb = [{"type": "text", "text": SQL}, {"type": "text", "text": seg}]
    dsg = pc.digest(seg)
    t = pc.Tracker()
    warm(t, system=sysb, declared=(SQL_D, dsg))
    b = convo(turns=3, system=sysb, bulk=bulk)
    return b, pc.plan(b, session="s", compressible=[SQL_D, dsg], tracker=t), dsg


def test_a_big_unrelated_block_pays_back_inside_a_median_session_and_a_small_one_does_not():
    for seg, bulk, verdict in ((MEET * 200, 0, "switch_pays_within_horizon"), (MEET, 1000, "switch_over_horizon")):
        b, p, dsg = _size_scenario(seg, bulk)
        assert [d for d, _ in p.would_compress] == [dsg] and p.changed and p.verdict == verdict
        an = cp.analyze(b)
        k = next(i for i, s in enumerate(an.segs) if s.kind == "system" and s.i == 1)
        prefix = lk.est_tokens(sum(s.chars for s in an.segs[k:]))
        assert p.penalty_eq == pytest.approx(pc.switch_penalty(prefix, 0.1))
        assert p.breakeven == pc.breakeven_calls(prefix, p.ceiling_tokens, 0.1)
        assert (p.breakeven <= pc.HORIZON_CALLS) == (verdict == "switch_pays_within_horizon")


def test_an_unchanged_set_is_held_and_a_reversal_pays_the_switch_again_and_shows_the_harm():
    t = pc.Tracker()
    warm(t)

    def go(ask, turns):
        return pc.pre_forward(convo(ask, turns=turns), env=SHADOW, session="s", tracker=t,
                              compressible=[SQL_D, MEET_D])[1].plan
    ps = [go(ASK_SQL, 7 + i) for i in range(3)]
    assert [p.changed for p in ps] == [True, False, False] and [p.verdict for p in ps[1:]] == ["held", "held"]
    assert ps[0].penalty_eq > 0 and ps[1].penalty_eq == 0
    harm = go(ASK_MEET, 10)                            # the turn that needs the segment finds it marked
    assert [d for d, _ in harm.would_compress] == [MEET_D] and harm.harmed == 1 and harm.verdict == "held"
    back = go(ASK_MEET, 11)
    assert back.would_compress == () and back.changed and back.penalty_eq > 0 and back.verdict == "none"



# --- the layer never writes ----------------------------------------------------------------------

def run(b, env=SHADOW, **kw):
    sink = lk.MemorySink()
    kw.setdefault("session", "s")
    kw.setdefault("tracker", pc.Tracker())
    out, ctx = pc.pre_forward(b, env=env, sink=sink, **kw)
    return out, ctx, sink


def test_off_by_default_returns_the_same_object_and_records_nothing():
    b = convo()
    out, ctx, sink = run(b, env={})
    assert out is b and ctx is None and sink.events == [] and pc.COUNTERS.snapshot() == {}


def _random_body(rng):
    b = convo(rng.choice([ASK_SQL, ASK_MEET, FIX, "Good morning.", ""]), turns=rng.randrange(0, 4))
    b["system"] = rng.choice([BLOCKS, SQL, "", [], [{"type": "image"}], [None, 5],
                              [{"type": "text", "text": None}], 7])
    if rng.random() < 0.15:
        b["messages"] = [TOOL_TURN]
    if rng.random() < 0.1:
        b["messages"][-1] = {"role": "user", "content": None}
    if rng.random() < 0.1:
        b["model"] = rng.choice(["claude-fable-5-2", "claude-opus-5-5", ""])
    if rng.random() < 0.1:
        del b["system"]
    return b


@pytest.mark.parametrize("env", [SHADOW, ON])
def test_the_body_comes_back_as_the_same_object_and_unchanged_in_every_mode(env):
    rng, t = random.Random(7), pc.Tracker()
    for _ in range(800):
        b = _random_body(rng)
        snap = copy.deepcopy(b)
        out, ctx = pc.pre_forward(b, env=env, session="s%d" % rng.randrange(4), tracker=t,
                                  compressible=[SQL_D, MEET_D, pc.digest("")])
        assert out is b and b == snap
        assert json.dumps(out, sort_keys=True, default=str) == json.dumps(snap, sort_keys=True, default=str)


def test_on_behaves_exactly_as_shadow_and_says_so():
    _, cs, ss = run(convo(), env=SHADOW)
    snap = pc.COUNTERS.snapshot()
    pc.COUNTERS.reset()
    _, co, so = run(convo(), env=ON)
    assert pc.COUNTERS.snapshot() == snap
    assert ss.events[0].action == so.events[0].action == "shadow"
    assert so.events[0].detail["on_is_shadow"] is True and ss.events[0].detail["on_is_shadow"] is False
    assert all(e.applied is False and e.est_tokens_avoided is None for e in ss.events + so.events)


def test_events_counters_and_the_tracker_hold_counts_and_digests_never_text():
    secret = " ZEBRAUNIQUEPHRASE quokka "
    sysb = [{"type": "text", "text": SQL + secret}, {"type": "text", "text": MEET}]
    t, sink = pc.Tracker(), lk.MemorySink()
    for i in range(8):
        pc.pre_forward(convo(ASK_SQL + " quokkafinal", turns=i + 1, system=sysb), env=SHADOW, session="s",
                       sink=sink, tracker=t, compressible=[pc.digest(SQL + secret), MEET_D])
    blob = json.dumps([e.to_dict() for e in sink.events]) + json.dumps(pc.COUNTERS.snapshot()) \
        + json.dumps(pc.report()) + repr(t._s)
    assert MEET_D in blob and "ZEBRAUNIQUEPHRASE" in SQL + secret             # the controls: digests are there
    for needle in ("ZEBRAUNIQUEPHRASE", "quokka", "quokkafinal", "database migration", "meeting agenda"):
        assert needle not in blob


def test_the_tracker_never_touches_the_disk(monkeypatch):
    def deny(*a, **k):
        raise AssertionError("opened a file")
    t = pc.Tracker()
    with monkeypatch.context() as m:
        m.setattr(builtins, "open", deny)
        for i in range(pc.MIN_TURNS + 2):
            pc.pre_forward(convo(turns=i + 1), env=SHADOW, session="s", tracker=t, compressible=[MEET_D])
    assert pc.report()["economics"]["would_compress_requests"] >= 1


def _boom(*a, **k):
    raise RuntimeError("x")


def test_a_fault_in_planning_never_reaches_the_request(monkeypatch):
    monkeypatch.setattr(pc, "plan", _boom)
    b = convo()
    out, ctx, sink = run(b)
    assert out is b and ctx.plan.reason == "error:RuntimeError" and pc.COUNTERS.snapshot()["error"] == 1
    assert sink.events[0].action == "skip:error:RuntimeError"


def test_a_fault_in_the_prefix_analysis_never_reaches_the_request_either(monkeypatch):
    monkeypatch.setattr(cp, "analyze", _boom)
    b = convo()
    out, ctx, _ = run(b)
    assert out is b and ctx.plan.reason == "error:RuntimeError"


def test_a_skipped_turn_does_not_reset_the_remembered_set():
    t = pc.Tracker()
    warm(t)
    for extra in (None, {"messages": [TOOL_TURN]}):
        pc.pre_forward(convo(turns=7, extra=extra), env=SHADOW, session="s", tracker=t,
                       compressible=[SQL_D, MEET_D])
        assert t.last_set("s") == frozenset({MEET_D})


# --- the report ----------------------------------------------------------------------------------

def test_the_report_shows_the_shape_the_economics_and_the_harm():
    t = pc.Tracker()
    warm(t)
    for i in range(3):
        pc.pre_forward(convo(turns=7 + i), env=SHADOW, session="s", tracker=t, compressible=[SQL_D, MEET_D])
    pc.pre_forward(convo(ASK_MEET, turns=10), env=SHADOW, session="s", tracker=t, compressible=[SQL_D, MEET_D])
    r = pc.report()
    e = r["economics"]
    assert (e["would_compress_requests"], e["would_segments"], e["harmed_segments"], e["harm_rate"]) == (4, 4, 1, 0.25)
    assert e["set_changes"] == 1 and e["penalty_eq"] > 0
    assert e["gain_eq"] == 4 * int(round(pc.gain_per_call(lk.est_tokens(len(MEET)), 0.1)))
    assert e["net_eq"] == e["gain_eq"] - e["penalty_eq"] and e["pays"] is False
    assert r["system"]["requests"] == 10 and r["system"]["blocks"] == {"le3": 10}
    assert r["system"]["tokens"] == {"le1000": 10} and r["system"]["required_share"] == 0.0
    assert r["verdicts"]["held"] == 3 and sum(v for k, v in r["verdicts"].items() if k.startswith("switch")) == 1
    assert r["claim"].startswith("no saving is claimed") and r["errors"] == 0


def test_an_empty_tracker_passed_in_is_used_and_not_replaced_by_the_shared_one():
    t = pc.Tracker()
    assert len(t) == 0
    pc.pre_forward(convo(turns=1), env=SHADOW, session="mine", tracker=t, compressible=[MEET_D])
    assert len(t) == 1 and len(pc.DEFAULT) == 0
    assert pc.plan(convo(turns=1), session="mine", tracker=pc.Tracker()).reason == "ok"


def test_the_report_counts_reach_and_handles_an_empty_tally():
    empty = pc.report({})
    assert empty["reach"]["total"] == 0 and empty["reach"]["judged_share"] is None
    assert empty["economics"]["pays"] is None and empty["economics"]["harm_rate"] is None
    for b, kw in ((convo(), {"session": ""}), (convo(extra={"messages": [TOOL_TURN]}), {}), (convo(FIX), {}),
                  (convo("Good morning."), {}), (convo(), {})):
        run(b, **kw)
    r = pc.report()["reach"]
    assert r["total"] == 5 and r["judged_share"] == 0.2 and r["tool_result_turn_share"] == 0.2
    assert r["no_session_share"] == 0.2


# --- the kill switches ---------------------------------------------------------------------------

class H(dict):
    def get(self, k, default=None):
        return {a.lower(): b for a, b in self.items()}.get(k.lower(), default)


def test_default_off_typo_off_and_the_three_switches():
    assert pc.layer_mode(None, {}) == "off" and pc.layer_mode(None, {pc.ENV_NAME: "shadwo"}) == "off"
    assert pc.layer_mode(None, SHADOW) == "shadow" and pc.layer_mode(None, ON) == "on"
    assert pc.layer_mode(None, {**SHADOW, lk.ENV_DISABLE_ALL: "1"}) == "off"
    assert pc.layer_mode(H({lk.KILL_HEADER: "all"}), SHADOW) == "off"
    assert pc.layer_mode(H({"X-Cheaper-Layers-Off": "budget, PROMPT_COMPRESS"}), SHADOW) == "off"
    assert pc.layer_mode(H({lk.KILL_HEADER: "budget"}), SHADOW) == "shadow"


def test_the_kill_switches_turn_pre_forward_off():
    for env, hdr in ((SHADOW, H({lk.KILL_HEADER: "all"})), ({**SHADOW, lk.ENV_DISABLE_ALL: "true"}, None)):
        b = convo()
        out, ctx, sink = run(b, env=env, headers=hdr)
        assert out is b and ctx is None and sink.events == [] and pc.COUNTERS.snapshot() == {}


@pytest.mark.parametrize("envv", ["", "off", "shadow", "on", " ON ", "Shadow", "typo", "1"])
@pytest.mark.parametrize("disable", [None, "", "0", "1", "true", "no"])
@pytest.mark.parametrize("kill", [None, "all", "1", "prefetch", "prompt_compress", "prefetch,prompt_compress", "", "x"])
def test_layer_mode_agrees_with_layer_kit_for_every_switch_combination(envv, disable, kill):
    env_a, env_b = {pc.ENV_NAME: envv}, {"CHEAPER_LAYER_BUDGET": envv}
    if disable is not None:
        env_a[lk.ENV_DISABLE_ALL] = env_b[lk.ENV_DISABLE_ALL] = disable
    ha = None if kill is None else H({lk.KILL_HEADER: kill})
    hb = None if kill is None else H({lk.KILL_HEADER: kill.replace("prompt_compress", "budget")})
    assert pc.layer_mode(ha, env_a) == lk.layer_mode("budget", hb, env_b)


def test_the_process_environment_and_the_features_overlay_are_read_when_none_is_given(monkeypatch, tmp_path):
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "features.json"))
    monkeypatch.delenv(lk.ENV_DISABLE_ALL, raising=False)
    monkeypatch.setenv(pc.ENV_NAME, "shadow")
    assert pc.layer_mode() == "shadow"
    monkeypatch.setenv(lk.ENV_DISABLE_ALL, "1")
    assert pc.layer_mode() == "off"


# --- latency, on a body the size of real traffic -------------------------------------------------

def _big_body():
    tools = [{"name": "tool%d" % i, "description": "d" * 2100, "input_schema": {"type": "object", "properties": {}}}
             for i in range(40)]
    blocks = [{"type": "text", "text": (MEET if i % 2 else SQL) * 93 + " filler%d" % i} for i in range(6)]
    b = convo(ASK_SQL, turns=150, system=blocks, bulk=1200)
    b["tools"] = tools
    return b, [pc.digest(blocks[i]["text"]) for i in (1, 3, 5)]


def test_p95_overhead_is_far_under_the_200ms_budget_on_a_one_megabyte_body_with_a_67k_token_head():
    b, declared = _big_body()
    head = sum(len(json.dumps(x)) for x in b["tools"]) + sum(len(x["text"]) for x in b["system"])
    assert len(json.dumps(b)) >= 900_000 and lk.est_tokens(head) >= 67_000
    t, sink = pc.Tracker(), lk.MemorySink()
    for _ in range(40):
        _, ctx = pc.pre_forward(b, env=SHADOW, session="lat", sink=sink, tracker=t, compressible=declared)
    ms = [e.overhead_ms for e in sink.events if e.overhead_ms is not None]
    assert len(ms) == 40 and ctx.plan.reason == "ok" and len(ctx.plan.would_compress) == 3
    assert lk.p95(ms) < lk.LATENCY_BUDGET_MS
