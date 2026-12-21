"""Known-answer tests for `depth_limit`, the adaptive tool-depth ceiling (a pure library).

Every expected number below is worked out BY HAND from the fixture and the constants in the
module's docstring (FLOOR / SLACK per class, progress = 60 * signals / 2 + 40 * stall / 100),
never copied from the module's own output. The fixtures are built so each rule has a body that
would break it:

    near_complete(n)  a code_fix turn of n rounds: n-2 productive rounds with new results, then
                      two rounds that re-read the first file (novelty 0), the first with
                      "All tests pass. The fix is complete." (2 completion signals) and the last
                      with "That's everything." (1 more).  Depth 8 reaches the code floor.
    productive(n)     the same task, every result new, no completion words.
    explain_loop      an explain turn (floor 3, slack 4) where the last two rounds repeat results.
"""

from __future__ import annotations

import copy
import itertools
import json

import pytest

import depth_limit as dl
import layer_kit as lk
import task_class as tc

_ids = itertools.count(1)
FIX = "Fix the failing test in parser.py"
EXPLAIN = "Explain how the tokenizer works"


def human(text):
    return {"role": "user", "content": [{"type": "text", "text": text}]}


def asst(*calls, words=""):
    blocks = [{"type": "text", "text": words}] if words else []
    for name, inp in calls:
        blocks.append({"type": "tool_use", "id": f"tu_{next(_ids)}", "name": name, "input": inp or {}})
    return {"role": "assistant", "content": blocks}


def res(*texts, error=False, extra=None):
    blocks = [{"type": "tool_result", "tool_use_id": f"tu_{i}", "content": t, "is_error": error}
              for i, t in enumerate(texts)]
    if extra:
        blocks.append({"type": "text", "text": extra})
    return {"role": "user", "content": blocks}


def body(*msgs):
    return {"model": "claude-sonnet-5-5", "max_tokens": 1024, "messages": list(msgs)}


def lines(tag, n=3):
    """n distinct lines, each longer than the 12-character floor, all derived from `tag`."""
    return "\n".join(f"{tag} listing entry number {i} of the file" for i in range(n))


def rounds(spec, opener=FIX):
    """spec: (tool name, result text, words) triples -> a body ending in the last result."""
    msgs = [human(opener)]
    for name, result, words in spec:
        msgs += [asst((name, {"path": "parser.py"}), words=words), res(result)]
    return body(*msgs)


def near_complete(n, opener=FIX):
    spec = [("Read", lines(f"p{i}"), "") for i in range(n - 2)]
    spec += [("Read", lines("p0"), "All tests pass. The fix is complete."),
             ("Read", lines("p0"), "That's everything.")]
    return rounds(spec, opener)


def productive(n, words=""):
    return rounds([("Read", lines(f"q{i}"), words) for i in range(n)])


def explain_loop():
    spec = [("Read", lines("e1"), ""), ("Read", lines("e2"), ""), ("Read", lines("e3"), ""),
            ("Grep", lines("e4"), ""), ("Read", lines("e1"), ""),
            ("Read", lines("e2"), "All tests pass. The work is complete.")]
    return rounds(spec, EXPLAIN)


@pytest.fixture(autouse=True)
def _fresh_counters():
    dl.COUNTERS.reset()
    yield
    dl.COUNTERS.reset()          # leave nothing behind for a test that reads the process-wide tally


@pytest.fixture
def registered(monkeypatch):
    """The layer's name is added to layer_kit.LAYERS in the last commit; stay green either way."""
    if dl.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (dl.LAYER,))


# --- reading the loop ----------------------------------------------------------------------

def test_mid_loop_classify_is_default_but_the_turn_opener_decides_the_class():
    b = near_complete(8)
    assert tc.classify(b).name == tc.DEFAULT          # why classify_text on the opener is used
    assert dl.advise(b).task_class == tc.CODE_FIX
    assert dl.advise(near_complete(8, EXPLAIN)).task_class == tc.EXPLAIN


def test_depth_counts_rounds_and_parallel_calls_are_one_round():
    msgs = [human(FIX), asst(("Read", {}), ("Grep", {}), ("Glob", {})), res("a" * 20, "b" * 20, "c" * 20),
            asst(("Read", {})), res(lines("x"))]
    t = dl.read_turn(body(*msgs))
    assert (len(t.rounds), t.calls) == (2, 4)


def test_text_beside_a_tool_result_does_not_end_the_turn():
    msgs = [human(FIX), asst(("Read", {})), res(lines("a"), extra="<system-reminder>hi</system-reminder>"),
            asst(("Read", {})), res(lines("b"))]
    assert len(dl.read_turn(body(*msgs)).rounds) == 2


def test_a_new_human_message_restarts_depth_and_system_messages_are_transparent():
    b = near_complete(6)
    assert dl.advise(body(*b["messages"], asst(words="done"), human("Now something else"))) is None
    sysmsg = {"role": "system", "content": "mid-conversation note"}
    msgs = list(b["messages"])
    msgs.insert(4, sysmsg)
    assert len(dl.read_turn(body(*msgs)).rounds) == 6


def test_an_unanswered_trailing_call_is_not_a_round():
    b = near_complete(4)
    b["messages"].append(asst(("Read", {})))
    assert len(dl.read_turn(b).rounds) == 4

# --- the decision: the spec's test, the floor, the class -------------------------------------

def test_near_complete_task_rejects_a_low_value_additional_tool_call():
    a = dl.advise(near_complete(8))
    # signals min(2, 2 + 1) = 2, stall 100: progress 60 + 40 = 100, slack 10 * 0 // 100 = 0,
    # limit max(floor 8, depth 8 + 0) = 8, so a ninth round is over the ceiling.
    assert (a.depth, a.task_class, a.progress, a.slack, a.limit) == (8, "code_fix", 100, 0, 8)
    v = a.assess(("Read",))
    assert v.low_value and v.reason == "over_limit_read_only"


def test_a_productive_task_allows_the_same_additional_call():
    a = dl.advise(productive(8))
    # every result is new: stall 0, no signal, progress 0, slack 10, limit max(8, 8 + 10) = 18.
    assert (a.progress, a.stall, a.slack, a.limit) == (0, 0, 10, 18)
    assert a.assess(("Read",)) == dl.Verdict(False, "within_limit")


def test_the_floor_holds_at_the_same_progress_one_round_shallower():
    a = dl.advise(near_complete(7))
    assert (a.depth, a.progress, a.limit) == (7, 100, 8)    # max(8, 7 + 0): the floor, not depth
    assert a.assess(("Read",)) == dl.Verdict(False, "within_limit")


@pytest.mark.parametrize("cls", sorted(dl.FLOOR))
def test_the_limit_never_drops_below_the_class_floor_or_the_depth(cls):
    seen = 0
    for depth in range(2, 40):
        for done, nov, err in itertools.product((0, 1, 2, 3), (0.0, 0.5, 1.0), (0, 1)):
            rs = tuple(dl.Round(("Read",), 10, nov, err if i == depth - 1 else 0, 0, 0, None)
                       for i in range(depth))
            a = dl._advise(rs, ((done, 0), (0, 0)), cls, None, depth)
            assert a.limit is not None
            assert a.limit >= dl.FLOOR[cls] and a.limit >= depth and a.slack >= 0
            seen += 1
    assert seen == 38 * 24


def test_a_code_task_keeps_a_higher_floor_than_an_explain_task():
    ex, code = dl.advise(near_complete(4, EXPLAIN)), dl.advise(near_complete(4))
    assert (ex.task_class, ex.floor, ex.limit) == ("explain", 3, 4)      # max(3, 4 + 0)
    assert (code.task_class, code.floor, code.limit) == ("code_fix", 8, 8)
    assert ex.assess(("Read",)).low_value and not code.assess(("Read",)).low_value


def test_an_unclassified_turn_keeps_the_code_floor():
    assert tc.classify_text("hello there").name == tc.DEFAULT
    a = dl.advise(near_complete(8, "hello there"))
    assert (a.task_class, a.floor, a.limit) == ("default", 8, 8)


def test_only_read_only_tools_are_ever_judged_low_value():
    a = dl.advise(near_complete(8))
    assert a.assess(("Read", "Grep", "Glob")).low_value
    for names in (("Edit",), ("Bash",), ("Write",), ("mcp__x__tool",), ("Read", "Edit")):
        assert a.assess(names) == dl.Verdict(False, "not_read_only")
    assert a.assess(()) == dl.Verdict(False, "no_call")


def test_an_error_or_an_open_item_blocks_a_rejection_even_at_full_progress():
    b = near_complete(8)
    b["messages"][-1] = res(lines("p0"), error=True)
    a = dl.advise(b)
    assert (a.blocked, a.progress, a.slack, a.limit) == (True, 25, 7, 15)   # 10 * 75 // 100
    assert a.assess(("Read",)) == dl.Verdict(False, "open_items")
    o = dl.advise(productive(8, words="Next I'll look at config.py"))
    assert o.blocked and o.open_phrases == 2 and o.assess(("Read",)).reason == "open_items"


def test_a_negated_completion_phrase_is_not_a_completion_signal():
    b = productive(4, words="Not all tests pass yet, the fix is not complete.")
    assert dl.advise(b).completion_signals == 0

# --- signals: todo lists, novelty, media -----------------------------------------------------

def _todo(*statuses):
    return {"todos": [{"content": f"item {i}", "status": s} for i, s in enumerate(statuses)]}


def test_a_finished_todo_list_is_one_completion_signal_and_the_latest_list_wins():
    done = body(human(FIX), asst(("Read", {})), res(lines("a")),
                asst(("TodoWrite", _todo("completed", "completed"))), res("Todos have been modified"))
    a = dl.advise(done)
    # signals 1 -> 60 * 1 // 2 = 30; both rounds are new so stall 0; slack 10 * 70 // 100 = 7;
    # limit max(8, 2 + 7) = 9.
    assert (a.open_items, a.completion_signals, a.progress, a.limit) == (0, 1, 30, 9)
    pending = body(human(FIX), asst(("TodoWrite", _todo("completed", "pending"))), res("Todos have been modified"),
                   asst(("Read", {})), res(lines("a")))
    p = dl.advise(pending)
    assert (p.open_items, p.blocked, p.progress, p.reason) == (1, True, 0, "blocked")
    later = body(*pending["messages"], asst(("TodoWrite", _todo("completed", "completed"))), res("Todos saved ok"))
    assert dl.advise(later).open_items == 0


def test_novelty_is_the_share_of_new_lines_and_hashes_only():
    seen, whole = set(), set()
    assert dl._novelty([lines("n", 4)], seen, whole) == 1.0
    assert dl._novelty([lines("n", 4)], seen, whole) == 0.0
    assert dl._novelty([lines("n", 2) + "\n" + lines("m", 2)], seen, whole) == 0.5   # 2 of 4 new
    assert dl._novelty([""], seen, whole) == 0.0                                     # empty adds nothing
    assert dl._novelty(["short"], seen, whole) == 1.0 and dl._novelty(["short"], seen, whole) == 0.0
    assert all(isinstance(h, bytes) and len(h) == 8 for h in seen)

def test_an_image_only_result_has_unknown_novelty_not_zero():
    img = {"type": "tool_result", "tool_use_id": "t", "content": [{"type": "image", "source": {}}]}
    msgs = [human(FIX)]
    for _ in range(3):
        msgs += [asst(("Read", {})), {"role": "user", "content": [img]}]
    t = dl.read_turn(body(*msgs))
    assert [r.novelty for r in t.rounds] == [None, None, None]
    a = dl.advise(body(*msgs))
    assert (a.limit, a.reason) == (None, "no_signal")                  # no ceiling without a signal
    assert dl.evaluate_last_round(t).outcome == "unknown"


def test_too_shallow_and_no_loop_give_no_ceiling():
    a = dl.advise(productive(1))
    assert (a.limit, a.reason, a.depth) == (None, "too_shallow", 1)
    assert a.assess(("Read",)) == dl.Verdict(False, "no_advice")
    assert dl.advise(body(human(FIX))) is None

# --- the retrospective check -----------------------------------------------------------------

def test_the_last_round_is_judged_with_only_what_was_known_before_it_ran():
    r = dl.evaluate_last_round(dl.read_turn(explain_loop()))
    # before call 6: rounds 1..5 (stall over rounds 4,5 = 50), words of round 6 (2 signals):
    # progress 60 + 20 = 80, slack 4 * 20 // 100 = 0, limit max(3, 5 + 0) = 5; a sixth round is over.
    assert (r.before.depth, r.before.progress, r.before.limit) == (5, 80, 5)
    assert r.verdict.low_value and r.outcome == "stale"            # the repeated read added nothing
    # the same history with a NEW result for the last call: the advice before it cannot change.
    b = explain_loop()
    b["messages"][-1] = res(lines("brand-new"))
    r2 = dl.evaluate_last_round(dl.read_turn(b))
    assert r2.before == r.before and r2.verdict == r.verdict and r2.outcome == "novel"


def test_a_rejection_of_a_call_whose_result_was_new_is_counted_as_a_miss():
    b = explain_loop()
    b["messages"][-1] = res(lines("brand-new"))
    dl.apply_depth(b, {}, req_headers={}, mode="shadow")
    assert dl.COUNTERS.snapshot()["depth_limit.would_reject.novel"] == 1

def test_a_limit_change_and_a_would_reject_are_logged_with_the_would_be_figure():
    sink = lk.MemorySink()
    b = explain_loop()
    out_body, out_headers, cb = dl.apply_depth(b, {"h": 1}, req_headers={}, session="s1",
                                               model="claude-sonnet-5-5", sink=sink, mode="shadow")
    assert out_body is b and out_headers == {"h": 1} and cb(None) is None
    assert [e.action for e in sink.events] == ["advise", "limit_change", "would_reject"]
    advise, change, reject = sink.events
    assert advise.detail["limit"] == 6 and advise.detail["depth"] == 6
    assert (change.detail["from"], change.detail["to"]) == (5, 6)
    # 3 lines of 37 characters joined by newlines = 113 characters; 113 // 4 = 28 tokens, a low estimate.
    assert reject.detail["would_avoid_tokens_est"] == len(lines("e2")) // 4 == 28
    assert (reject.detail["token_class"], reject.detail["model"], reject.detail["outcome"]) == (
        "in_tok", "claude-sonnet-5-5", "stale")
    assert reject.detail["claims_saving"] is False
    assert all(e.applied is False and e.est_tokens_avoided is None and e.layer == "depth_limit"
               for e in sink.events)
    c = dl.COUNTERS.snapshot()
    assert c["depth_limit.would_reject"] == 1 and c["depth_limit.would_reject.stale"] == 1

# --- the body is never changed; off means no work; the switches ---------------------------------

@pytest.mark.parametrize("mode", ["off", "shadow", "on"])
def test_the_body_and_headers_come_back_unchanged_in_every_mode(mode):
    b, h = explain_loop(), {"anthropic-version": "2023-06-01"}
    snapshot = copy.deepcopy((b, h))
    sink = lk.MemorySink()
    out_b, out_h, cb = dl.apply_depth(b, h, req_headers={}, mode=mode, sink=sink)
    assert out_b is b and out_h is h and cb(None) is None
    assert (b, h) == snapshot                                   # not mutated either
    assert bool(sink.events) == (mode != "off")
    assert all(not e.applied for e in sink.events)
    assert dl.COUNTERS.snapshot().get("depth_limit.on_is_shadow", 0) == (1 if mode == "on" else 0)


def test_off_does_no_work_and_a_foreign_family_or_body_is_left_alone():
    sink = lk.MemorySink()
    dl.apply_depth(explain_loop(), {}, req_headers={}, mode="off", sink=sink)
    dl.apply_depth(explain_loop(), {}, req_headers={}, mode="shadow", family="openai", sink=sink)
    assert dl.apply_depth("not a dict", {}, req_headers={}, mode="shadow", sink=sink)[0] == "not a dict"
    assert sink.events == [] and dl.COUNTERS.snapshot() == {}


def test_the_mode_comes_from_the_environment_and_the_per_request_kill_switch(registered):
    sink = lk.MemorySink()
    on = {"CHEAPER_LAYER_DEPTH_LIMIT": "shadow"}
    dl.apply_depth(explain_loop(), {}, req_headers={}, env={}, sink=sink)
    dl.apply_depth(explain_loop(), {}, req_headers={"x-cheaper-layers-off": "depth_limit"}, env=on, sink=sink)
    dl.apply_depth(explain_loop(), {}, req_headers={}, env={**on, "CHEAPER_LAYERS_DISABLE": "1"}, sink=sink)
    assert sink.events == []
    dl.apply_depth(explain_loop(), {}, req_headers={}, env=on, sink=sink)
    assert [e.mode for e in sink.events] == ["shadow"] * 3

# --- the override: it can only raise the floor --------------------------------------------------

def test_an_explicit_depth_override_raises_the_floor_and_lifts_the_ceiling():
    a = dl.advise(near_complete(8), {"X-Cheaper-Depth-Limit": "20"})    # header names are case-blind
    assert (a.floor, a.limit, a.override) == (20, 20, 20)
    assert a.assess(("Read",)) == dl.Verdict(False, "within_limit")     # 9 <= 20


def test_an_override_below_the_class_floor_cannot_lower_the_ceiling():
    a = dl.advise(near_complete(8), {"x-cheaper-depth-limit": "1"})
    assert (a.floor, a.limit) == (8, 8) and a.assess(("Read",)).low_value


@pytest.mark.parametrize("raw", ["abc", "0", "201", "-3", "", "2.5"])
def test_a_malformed_override_is_ignored_and_counted(raw):
    assert dl.advise(near_complete(8), {"x-cheaper-depth-limit": raw}).override is None
    dl.apply_depth(near_complete(8), {}, req_headers={"x-cheaper-depth-limit": raw}, mode="shadow")
    assert dl.COUNTERS.snapshot()["depth_limit.override_ignored"] == 1


# --- determinism and faults ------------------------------------------------------------------

def test_the_same_history_gives_the_same_advice_whatever_the_key_order():
    b = near_complete(8)
    twin = json.loads(json.dumps(b, sort_keys=True))
    assert dl.advise(b) == dl.advise(b) == dl.advise(twin)
    assert dl.evaluate_last_round(dl.read_turn(b)) == dl.evaluate_last_round(dl.read_turn(twin))


MALFORMED = [None, {}, {"messages": "x"}, {"messages": []}, {"messages": [None, 1, "x"]},
             {"messages": [{"role": "user", "content": None}]},
             {"messages": [{"role": "user", "content": 5}, {"role": "assistant", "content": [None, {"type": 7}]}]},
             {"messages": [human(FIX), asst(("Read", {})), {"role": "user", "content": [
                 {"type": "tool_result", "content": 12345, "is_error": "yes"}]}]},
             {"messages": [human(FIX), {"role": "assistant", "content": [
                 {"type": "tool_use", "name": 5}]}, res("x" * 30)]}]


@pytest.mark.parametrize("bad", MALFORMED)
def test_a_malformed_body_gives_no_advice_and_never_raises(bad):
    assert dl.advise(bad) is None or isinstance(dl.advise(bad), dl.Advice)
    out = dl.apply_depth(bad, {}, req_headers={}, mode="shadow")
    assert out[0] is bad


def test_a_fault_inside_the_layer_returns_no_advice_and_the_caller_keeps_its_body(monkeypatch):
    def boom(_body):
        raise RuntimeError("boom")
    monkeypatch.setattr(dl, "read_turn", boom)
    assert dl.advise(near_complete(8)) is None
    b = near_complete(8)
    assert dl.apply_depth(b, {}, req_headers={}, mode="shadow")[0] is b
    assert dl.COUNTERS.snapshot()["depth_limit.error"] == 2

# --- no text stored, bounded work, latency ------------------------------------------------------

def test_events_and_counters_carry_no_text_from_the_request():
    marker = "ZEBRA-MARKER-7731"
    spec = [("Read", lines("a" + marker), f"{marker} notes")] * 2 + [
        ("Read", lines("a" + marker), f"All tests pass. {marker} The fix is complete.")]
    sink = lk.MemorySink()
    dl.apply_depth(rounds(spec, f"Fix {marker} please"), {}, req_headers={}, mode="shadow", sink=sink)
    dumped = json.dumps([e.to_dict() for e in sink.events]) + json.dumps(dl.COUNTERS.snapshot())
    assert sink.events and marker not in dumped and "listing entry" not in dumped


def test_work_is_bounded_to_the_last_rounds_and_says_so():
    big = rounds([("Read", lines(f"r{i}"), "") for i in range(dl.MAX_ROUNDS + 25)])
    t = dl.read_turn(big)
    assert t.truncated and len(t.rounds) == dl.MAX_ROUNDS
    assert not dl.read_turn(rounds([("Read", lines("x"), "")] * 3)).truncated


def test_p95_added_latency_on_a_deep_loop_is_far_below_the_200_ms_budget():
    spec = [("Read", "\n".join(f"line {r} {i} " + "w" * 40 for i in range(80)), "") for r in range(120)]
    b = rounds(spec)                                         # 120 rounds, ~80 lines each
    for _ in range(12):
        dl.apply_depth(b, {}, req_headers={}, mode="shadow")
    p = dl.latency_p95()
    assert p is not None and p < lk.LATENCY_BUDGET_MS, p
