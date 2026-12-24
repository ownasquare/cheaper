"""early_exit: advise after two consecutive low-value steps, and change nothing.

The fixture is a growing request: `body(*rounds)` is what a client sends after `len(rounds)`
tool rounds, and `run` sends it once per round, in order, the way a real loop does. A round is
HIGH when its result is long and new (`big(n)`, about 320 estimated tokens, unique per n) and
LOW when it is tiny (`TINY`, 0 tokens) or a repeat of an earlier result. The floor is 100.
"""

from __future__ import annotations

import copy
import json

import pytest

import early_exit as ee
import layer_kit as lk
import task_class as tc

HUMAN = "Explain how the cache layer works"        # classifies as explain: not critical
SECRET = "sk-secret-do-not-store-7731"


def big(n):
    return ("file-%d line of useful content. " % n) * 40


def usage(cost):
    return {"usage_source": "body", "status": 200, "input_tokens": cost}


def rnd(result, n, *, name="Read", todos=None, said="", error=False):
    uid = "toolu_%d" % n
    use = {"type": "tool_use", "id": uid, "name": name, "input": {}}
    if todos is not None:
        use = {"type": "tool_use", "id": uid, "name": "TodoWrite",
               "input": {"todos": [{"content": "t", "status": s} for s in todos]}}
    asst = {"role": "assistant", "content": ([{"type": "text", "text": said}] if said else []) + [use]}
    user = {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": uid, "content": result, "is_error": error}]}
    return [asst, user]


def body(*rounds, human=HUMAN):
    msgs = [{"role": "user", "content": human}]
    for r in rounds:
        msgs += r
    return {"model": "m", "messages": msgs}


class Rec:
    def __init__(self):
        self.events = []

    def record(self, ev):
        self.events.append(ev)

    @property
    def actions(self):
        return [e.action for e in self.events]


def run(rounds, *, inst=None, session="s1", costs=None, human=HUMAN, headers=None, mode="shadow"):
    """Send the request once per depth 0..len(rounds). `costs[d]` is the usage cost of the request
    at depth d. Returns (instance, sink, [ctx per request])."""
    inst = inst or ee.EarlyExit()
    sink, ctxs = Rec(), []
    for d in range(len(rounds) + 1):
        _, ctx = inst.pre_forward(body(*rounds[:d], human=human), session=session, sink=sink,
                                  headers=headers, mode=mode)
        ctxs.append(ctx)
        if costs and d in costs:
            inst.post_usage(ctx, usage(costs[d]))
    return inst, sink, ctxs


TINY = "ok"


# ---- the rule: two in a row ----------------------------------------------------------------

def test_a_diminishing_returns_loop_advises_exit_after_two_low_steps():
    rounds = [rnd(big(1), 1), rnd(big(2), 2), rnd(big(3), 3), rnd(TINY, 4), rnd(TINY + ".", 5),
              rnd(TINY + "..", 6)]
    _, sink, _ = run(rounds)
    assert sink.actions == ["continue"] * 5 + ["would_exit", "after_advice"]


def test_a_still_productive_loop_continues():
    _, sink, _ = run([rnd(big(n), n) for n in range(1, 9)])
    assert sink.actions == ["continue"] * 9


def test_one_low_step_is_not_enough_and_a_productive_step_resets_the_count():
    _, sink, _ = run([rnd(big(1), 1), rnd(TINY, 2), rnd(big(3), 3), rnd(TINY, 4)])
    assert "would_exit" not in sink.actions                  # low, high, low: never two in a row
    assert sink.events[-1].detail["low_streak"] == 1


def test_a_long_result_that_repeats_an_earlier_one_is_low_by_digest():
    _, sink, _ = run([rnd(big(1), 1), rnd(big(1), 2), rnd(big(1), 3)])
    assert sink.actions == ["continue", "continue", "continue", "would_exit"]


def test_identical_results_in_one_round_count_once():
    twin = "a" * 240                                         # 60 estimated tokens each
    asst = {"role": "assistant", "content": [{"type": "tool_use", "id": "x1", "name": "Read", "input": {}},
                                             {"type": "tool_use", "id": "x2", "name": "Read", "input": {}}]}
    user = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x1", "content": twin},
                                        {"type": "tool_result", "tool_use_id": "x2", "content": twin}]}
    inst = ee.EarlyExit()
    inst.pre_forward(body([asst, user]), session="s1", mode="shadow")
    assert inst.current("s1").last_novel == 60                # 120 would clear the floor of 100


# ---- the cost term and the estimate ----------------------------------------------------------

def test_the_cost_of_a_step_raises_the_bar_a_novel_result_must_clear():
    rounds = [rnd(big(1), 1), rnd("m" * 600, 2), rnd("n" * 600, 3)]    # 150 estimated tokens each
    _, sink, _ = run(rounds)
    assert "would_exit" not in sink.actions                  # 150 clears the floor of 100
    _, sink, _ = run(rounds, costs={1: 100000, 2: 100000})   # bar = 0.002 * 100000 = 200
    assert sink.actions[-1] == "would_exit"


def test_the_estimate_is_the_mean_known_step_cost_and_unknown_stays_unknown():
    rounds = [rnd(big(1), 1), rnd(TINY, 2), rnd(TINY + ".", 3)]
    _, sink, _ = run(rounds, costs={0: 1000, 1: 3000})
    ev = [e for e in sink.events if e.action == "would_exit"][0]
    assert (ev.est_tokens_avoided, ev.est_basis) == (2000, ee.BASIS_ADVICE)
    _, sink, _ = run(rounds)                                 # no usage was ever reported
    ev = [e for e in sink.events if e.action == "would_exit"][0]
    assert (ev.est_tokens_avoided, ev.est_basis) == (None, None)


def test_step_cost_weights_and_refuses_an_estimate():
    u = {"usage_source": "body", "status": 200, "input_tokens": 100, "cache_read": 1000,
         "cache_create_5m": 200, "cache_create_1h": 100, "output_tokens": 10}
    assert ee.step_cost(u) == 100 + 100 + 250 + 200 + 50
    assert ee.step_cost({**u, "usage_source": "estimate"}) is None
    assert ee.step_cost({**u, "status": 500}) is None
    assert ee.step_cost("not a mapping") is None and ee.step_cost({}) is None


# ---- the guards -------------------------------------------------------------------------------

LOW_PAIR = [rnd(TINY, 1), rnd(TINY + ".", 2)]


def test_the_full_completion_marker_skips_and_leaves_no_state():
    inst, sink, ctxs = run(LOW_PAIR, headers={"x-cheaper-full-completion": "1"})
    assert sink.actions == ["skip:full_completion"] * 3
    assert not inst._loops and all(c is None for c in ctxs)
    _, sink, _ = run(LOW_PAIR, headers={"x-cheaper-full-completion": "0"})
    assert "skip:full_completion" not in sink.actions and "would_exit" in sink.actions


def test_a_turn_that_opens_with_a_correctness_critical_request_is_skipped():
    assert tc.classify_text("Fix the crash").name in tc.CRITICAL and tc.classify_text(HUMAN).name not in tc.CRITICAL
    _, sink, _ = run(LOW_PAIR, human="Fix the crash")
    assert sink.actions == ["skip:critical_class"] * 3
    _, sink, _ = run(LOW_PAIR, human="Fix the crash", inst=ee.EarlyExit(skip_critical=False))
    assert sink.actions[-1] == "would_exit"


@pytest.mark.parametrize("kw, reason", [
    ({"provider": "openai"}, "not_anthropic_messages"),
    ({"session": ""}, "no_session"),
])
def test_an_ineligible_request_is_skipped_with_its_reason(kw, reason):
    sink = Rec()
    out, ctx = ee.EarlyExit().pre_forward(body(*LOW_PAIR), sink=sink, mode="shadow",
                                          **{"session": "s1", **kw})
    assert ctx is None and sink.actions == ["skip:" + reason]


def test_a_body_with_no_human_turn_is_skipped():
    msgs = {"model": "m", "messages": [{"role": "assistant", "content": "hi"}]}
    sink = Rec()
    ee.EarlyExit().pre_forward(msgs, session="s1", sink=sink, mode="shadow")
    assert sink.actions == ["skip:no_human_turn_in_range"]


# ---- the other signals ------------------------------------------------------------------------

def test_a_falling_open_count_is_progress_even_when_the_result_is_tiny():
    rounds = [rnd(TINY, 1, todos=["pending"] * 3), rnd(TINY + ".", 2, todos=["pending"] * 2)]
    _, sink, _ = run(rounds)
    assert sink.events[-1].detail["low_streak"] == 0         # round 2 cleared an item: not low
    _, sink, _ = run([rnd(TINY, 1, todos=["pending"] * 3), rnd(TINY + ".", 2, todos=["pending"] * 3)])
    assert sink.actions[-1] == "would_exit"


def test_a_completion_phrase_makes_a_round_low_unless_something_is_open_or_it_errored():
    said = "All tests pass, the task is complete."
    _, sink, _ = run([rnd(big(1), 1, said=said)])
    assert sink.events[-1].detail["low_streak"] == 1         # long and new, but only a confirmation
    _, sink, _ = run([rnd(big(1), 1, said=said, todos=["in_progress"])])
    assert sink.events[-1].detail["low_streak"] == 0         # a todo is still open
    _, sink, _ = run([rnd(big(1), 1, said=said, error=True)])
    assert sink.events[-1].detail["low_streak"] == 0         # the "done" came with an error


# ---- measuring what followed the advice ----------------------------------------------------

NEXT_TURN = "Now summarize the module"
ADVISED = [rnd(big(1), 1), rnd(TINY, 2), rnd(TINY + ".", 3), rnd(TINY + "..", 4)]


def test_what_follows_the_advice_is_measured_and_recorded_when_the_turn_ends():
    inst, sink, _ = run(ADVISED, costs={2: 500, 3: 400, 4: 600})   # the advice is at depth 3
    inst.pre_forward(body(human=NEXT_TURN), session="s1", sink=sink, mode="shadow")
    (end,) = [e for e in sink.events if e.action == "loop_end"]
    assert end.est_tokens_avoided == 1000 and end.est_basis == ee.BASIS_AFTER   # 400 + 600, not the 500 before
    assert (end.detail["advised_at"], end.detail["steps_after"], end.detail["steps_after_priced"]) == (3, 2, 2)


def test_a_turn_with_no_reported_usage_after_the_advice_has_an_unknown_figure():
    inst, sink, _ = run(ADVISED)
    inst.pre_forward(body(human=NEXT_TURN), session="s1", sink=sink, mode="shadow")
    (end,) = [e for e in sink.events if e.action == "loop_end"]
    assert (end.est_tokens_avoided, end.est_basis, end.detail["steps_after"]) == (None, None, 0)


def test_a_turn_that_was_never_advised_leaves_no_end_record():
    inst, sink, _ = run([rnd(big(n), n) for n in range(1, 4)])
    inst.pre_forward(body(human=NEXT_TURN), session="s1", sink=sink, mode="shadow")
    assert "loop_end" not in sink.actions
    inst, sink, _ = run(ADVISED)
    inst.finish("s1", sink)
    assert sink.actions.count("loop_end") == 1


# ---- the body is never changed ----------------------------------------------------------------

@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_the_body_is_never_changed_and_is_the_same_object(mode):
    inst = ee.EarlyExit()
    for d in range(len(ADVISED) + 1):
        b = body(*ADVISED[:d])
        before = copy.deepcopy(b)
        out, _ = inst.pre_forward(b, session="s1", mode=mode)
        assert out is b and b == before
    for odd in ("not a dict", None, {"model": "m"}, {"model": "m", "messages": "x"}):
        out, ctx = inst.pre_forward(odd, session="s1", mode=mode)
        assert out is odd and ctx is None


def test_off_returns_the_body_records_nothing_and_keeps_no_state():
    inst, sink = ee.EarlyExit(), Rec()
    b = body(*LOW_PAIR)
    for mode in ("off", "turbo"):                            # an unknown mode is off, never on
        out, ctx = inst.pre_forward(b, session="s1", sink=sink, mode=mode)
        assert out is b and ctx is None
    assert sink.events == [] and not inst._loops


def test_the_kill_switches_decide_when_no_mode_is_passed():
    assert "early_exit" in lk.LAYERS, "the layer's name is added to layer_kit.LAYERS in the last commit"
    live = {"CHEAPER_LAYER_EARLY_EXIT": "shadow"}

    def events(**kw):
        sink = Rec()
        ee.EarlyExit().pre_forward(body(*LOW_PAIR), session="s1", sink=sink, **kw)
        return sink.events

    assert events(env={}) == []                              # off by default
    assert len(events(env=live)) == 1
    assert events(env={**live, "CHEAPER_LAYERS_DISABLE": "1"}) == []
    assert events(env=live, headers={"x-cheaper-layers-off": "early_exit"}) == []
    assert events(env=live, headers={"x-cheaper-layers-off": "all"}) == []
    assert len(events(env=live, headers={"x-cheaper-layers-off": "hoist"})) == 1


# ---- bounds, determinism, faults, privacy ---------------------------------------------------

def test_state_is_bounded():
    inst = ee.EarlyExit(max_sessions=3)
    for i in range(10):
        inst.pre_forward(body(*LOW_PAIR), session="s%d" % i, mode="shadow")
    assert [k[0] for k in inst._loops] == ["s7", "s8", "s9"]
    inst = ee.EarlyExit()                                    # 600 distinct results in one turn
    inst.pre_forward(body(*[rnd("r%d" % i, i) for i in range(600)]), session="s", mode="shadow")
    assert len(inst.current("s").seen) == ee.MAX_DIGESTS
    _, ctx = inst.pre_forward(body(), session="c", mode="shadow")
    for d in range(200):
        inst.post_usage(ee.ExitCtx("shadow", "c", ctx.key, d), usage(100))
    assert len(inst.current("c").costs) == ee.MAX_COSTS


def test_a_turn_longer_than_the_scan_limit_is_skipped_not_scanned():
    sink = Rec()
    ee.EarlyExit().pre_forward(body(*[rnd("r", i) for i in range(1100)]), session="s", sink=sink, mode="shadow")
    assert sink.actions == ["skip:no_human_turn_in_range"]    # 2,200 messages after the human turn


def test_the_same_requests_give_the_same_events_and_the_digest_is_process_independent():
    def events():
        _, sink, _ = run(ADVISED, costs={1: 1000})
        return [(e.action, e.reason, e.est_tokens_avoided, e.est_basis, e.detail) for e in sink.events]

    assert events() == events()
    assert ee._digest("abc") == "d8bb14d833d59559"           # blake2b(8), never the process-seeded hash()


class Boom(dict):
    def get(self, *a, **k):
        raise RuntimeError("boom")


class BadSink:
    def record(self, ev):
        raise RuntimeError("sink down")


def test_a_fault_is_swallowed_counted_and_the_body_comes_back():
    ee.COUNTERS.reset()
    b = {"model": "m", "messages": [Boom(role="user", content="x")]}
    sink = Rec()
    out, ctx = ee.EarlyExit().pre_forward(b, session="s1", sink=sink, mode="shadow")
    assert out is b and ctx is None and sink.actions == ["skip:error:RuntimeError"]
    assert ee.COUNTERS.snapshot()["early_exit.error"] == 1
    out, _ = ee.EarlyExit().pre_forward(body(*LOW_PAIR), session="s1", sink=BadSink(), mode="shadow")
    assert out["messages"][0]["content"] == HUMAN            # a failing sink cannot reach the request
    inst = ee.EarlyExit()
    inst.post_usage(object(), usage(1))
    inst.post_usage(None, usage(1))
    _, ctx = inst.pre_forward(body(), session="s1", mode="shadow")
    inst.post_usage(ctx, object())
    assert ee.COUNTERS.snapshot()["early_exit.usage_unreported"] == 1


def test_no_prompt_text_is_stored_or_emitted():
    ee.COUNTERS.reset()
    rounds = [rnd(SECRET + big(1), 1, said=SECRET), rnd(SECRET + "a", 2), rnd(SECRET + "b", 3)]
    inst, sink, _ = run(rounds, human=HUMAN + " " + SECRET, costs={0: 5})
    state = repr([(k, {s: getattr(v, s) for s in v.__slots__}) for k, v in inst._loops.items()])
    dumped = json.dumps([e.to_dict() for e in sink.events], default=str) + state
    dumped += json.dumps(ee.COUNTERS.snapshot())
    assert SECRET not in dumped and "Explain how" not in dumped and "useful content" not in dumped
    assert sink.events[-1].detail["class"] == "explain"      # a class name, no text


def test_a_shadow_row_cannot_be_priced_as_a_saving(tmp_path):
    from metrics import Metrics
    _, sink, _ = run([rnd(big(1), 1), rnd(TINY, 2), rnd(TINY + ".", 3)], costs={0: 1000, 1: 3000})
    ev = next(e for e in sink.events if e.action == "would_exit")
    kw = ee.shadow_row(ev, model="claude-opus-4-8", request_id="req-1")
    assert kw["tokens_avoided"] == 0 and kw["tokens_spent"] == 0 and kw["token_class"] == "in_tok"
    assert kw["detail"]["est_tokens_avoided"] == 2000 and kw["detail"]["est_basis"] == ee.BASIS_ADVICE
    m = Metrics(str(tmp_path / "metrics.db"))
    assert m.record_layer_event(ee.LAYER, **kw) is True
    total = m.layer_summary()["layers"][ee.LAYER]
    assert (total["tokens_avoided"], total["dollars_avoided"]) == (0, None)


def test_a_turn_that_shrinks_is_started_again():
    inst, sink = ee.EarlyExit(), Rec()
    long = [rnd(big(i), i) for i in range(1, 6)]
    inst.pre_forward(body(*long), session="s1", sink=sink, mode="shadow")
    inst.pre_forward(body(*long[:2]), session="s1", sink=sink, mode="shadow")
    assert inst.current("s1").rounds == 2 and sink.actions[-1] == "continue"


def test_overhead_is_recorded_and_far_under_the_budget():
    ee.LATENCY_MS.clear()
    run(ADVISED)
    assert len(ee.LATENCY_MS) == len(ADVISED) + 1 and ee.latency_p95() < lk.LATENCY_BUDGET_MS


def test_on_behaves_like_shadow_and_says_so():
    ee.COUNTERS.reset()
    _, shadow, _ = run(ADVISED, mode="shadow")
    _, on, _ = run(ADVISED, mode="on")
    assert on.actions == shadow.actions and {e.mode for e in on.events} == {"on"}
    assert ee.COUNTERS.snapshot()["early_exit.on_is_shadow"] == len(ADVISED) + 1


# ---- state is keyed by (session, turn) ---------------------------------------------------------

def test_two_loops_sharing_a_session_keep_their_own_counts():
    """If a sub-agent sends its parent's x-session-id, the two must not reset each other. Each
    request below alternates between the parent's turn and the sub-agent's."""
    inst, sink = ee.EarlyExit(), Rec()
    parent, sub = LOW_PAIR, [rnd(big(8), 8), rnd(big(9), 9)]
    for d in range(3):
        inst.pre_forward(body(*parent[:d]), session="s1", sink=sink, mode="shadow")
        inst.pre_forward(body(*sub[:d], human="Review the module layout"), session="s1", sink=sink, mode="shadow")
    parent_actions = [e.action for e in sink.events[0::2]]
    sub_actions = [e.action for e in sink.events[1::2]]
    assert parent_actions == ["continue", "continue", "would_exit"]
    assert sub_actions == ["continue"] * 3


def test_the_end_record_is_written_once():
    inst, sink, _ = run(ADVISED)
    inst.pre_forward(body(human=NEXT_TURN), session="s1", sink=sink, mode="shadow")
    inst.finish("s1", sink)
    inst.finish("s1", sink)
    assert sink.actions.count("loop_end") == 1


# ---- only read-only rounds are ever judged ---------------------------------------------------

def test_a_run_of_successful_writes_is_never_advised():
    """An edit, a write or a shell command returns a short line ("ok") and may be the productive step."""
    edits = [rnd(TINY, 1, name="Edit"), rnd(TINY + ".", 2, name="Write"), rnd(TINY + "..", 3, name="Bash")]
    _, sink, _ = run(edits)
    assert sink.actions == ["continue"] * 4
    assert sink.events[-1].detail["low_streak"] == 0


def test_one_write_in_a_round_keeps_the_whole_round_unjudged():
    asst = {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": "Read", "input": {}},
                                             {"type": "tool_use", "id": "b", "name": "Edit", "input": {}}]}
    user = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": "x"},
                                        {"type": "tool_result", "tool_use_id": "b", "content": "y"}]}
    inst = ee.EarlyExit()
    inst.pre_forward(body([asst, user], [asst, user]), session="s1", mode="shadow")
    assert inst.current("s1").low_streak == 0


def test_a_completion_phrase_does_not_make_a_write_round_low():
    _, sink, _ = run([rnd(big(1), 1, name="Bash", said="All tests pass, the task is complete.")])
    assert sink.events[-1].detail["low_streak"] == 0
