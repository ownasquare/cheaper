"""cheap_validate (layer 3, `validate`): the decision core and the stream observer.

The four properties the spec asks for, each its own test below:
  * a long valid answer is not cancelled prematurely;
  * one signal alone never cancels;
  * a high-stakes task class is skipped;
  * an open tool_use block is never cancelled.
Everything uses SYNTHETIC streams (validate_fixtures.py): these tests say what the decision core
does, not what real traffic does. The judge is a fake; no test touches a network.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import cheap_validate as cv  # noqa: E402
import router  # noqa: E402
from validate_fixtures import (FENCE_END, FINISHED, FIRE_CHAR, LONG_VALID, NOVEL, RESTATE_THEN_MORE,  # noqa: E402
                               FakeJudge, feed_until, make_run, play, stream)

TEXT = FINISHED[:FIRE_CHAR + 20]       # the answer as it stands just after the fire point


def sig(**kw):
    base = dict(present=True, fired=True, fire_char=FIRE_CHAR, skip=None, open_block="text",
                block_state_known=True, tools_offered=False, saw_non_text=False, saw_thinking=False)
    base.update(kw)
    return cv.SentinelSignal(**base)


def ver(**kw):
    base = dict(complete=True, valid=True, confidence=0.95, at_chars=len(TEXT))
    base.update(kw)
    return cv.JudgeVerdict(**base)


GREEN = sig()


def dec(text=TEXT, task="explain", tokens=-1, verdicts=None, signal=GREEN, cfg=None):
    """`tokens=-1` means "characters over four"; pass None to hand decide() an unknown count."""
    return cv.decide(text, task, len(text) // 4 if tokens == -1 else tokens,
                     [ver()] if verdicts is None else verdicts, signal, cfg=cfg)


def test_the_baseline_cancels_on_two_fresh_signals():
    d = dec()
    assert d == cv.Decision(True, "two_signals", "sentinel+judge")


# --- the four properties ----------------------------------------------------------------------

def test_a_long_valid_answer_is_not_cancelled_prematurely():
    # A code block in the middle of an answer that carries on with new content. The sentinel's tail
    # test sees new words and never fires, so even a judge that says "complete" at every moment
    # (the worst case) can never produce a cancel, and no judge call is even spent.
    judge = FakeJudge(complete=True, confidence=0.99)
    run = make_run(judge=judge)
    ev = stream(LONG_VALID)
    for e in ev:
        run.on_event(e)
        run.verdicts.append(ver(confidence=0.99, at_chars=run.observer.chars))
        run.evaluate()
        assert run.cut is None, "cancelled a valid answer at %d of %d characters" % (
            run.observer.chars, len(LONG_VALID))
    assert not run.observer.signal().fired
    assert judge.calls == [] and run.checks_started == 0, "no money is spent on a stream that cannot cancel"


def test_a_cancel_only_happens_after_the_answer_is_finished_and_costs_no_content():
    judge = FakeJudge()
    run = make_run(judge=judge)
    play(run, stream(FINISHED))
    assert run.cut is not None and FIRE_CHAR <= run.cut.chars < FIRE_CHAR + 37
    out = run.outcome()
    assert out["status"] == "would_cancel" and out["premature"] is False and out["why"] == []
    assert out["tokens_after_est"] == (len(FINISHED) - run.cut.chars) // 4


@pytest.mark.parametrize("name,kw", [
    ("sentinel alone", dict(verdicts=[])),
    ("judge alone (sentinel never fired)", dict(signal=sig(fired=False, fire_char=None))),
    ("judge alone (sentinel stale)", dict(text=RESTATE_THEN_MORE[:FIRE_CHAR + 700],
                                         verdicts=[ver(at_chars=FIRE_CHAR + 700)])),
    ("sentinel alone (judge read less than the fire point)", dict(verdicts=[ver(at_chars=FIRE_CHAR - 10)])),
    ("sentinel alone (judge says incomplete)", dict(verdicts=[ver(complete=False)])),
    ("sentinel alone (judge says invalid)", dict(verdicts=[ver(valid=False)])),
    ("sentinel alone (judge unsure)", dict(verdicts=[ver(confidence=0.5)])),
])
def test_one_signal_alone_never_cancels(name, kw):
    d = dec(**kw)
    assert d.cancel is False, name
    assert d.reason != "two_signals"


@pytest.mark.parametrize("task", ["code_fix", "code_gen", "default", "", None, "something_new", 7])
def test_a_high_stakes_or_unknown_task_class_is_skipped(task):
    d = dec(task=task)
    assert d == cv.Decision(False, "high_stakes_class", ""), task


def test_the_eligible_classes_are_exactly_the_non_critical_named_ones():
    import task_class as tc
    assert cv.ELIGIBLE_CLASSES == {tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW}
    assert cv.HIGH_STAKES_CLASSES == set(tc.CRITICAL) | {tc.DEFAULT}
    assert not (cv.ELIGIBLE_CLASSES & cv.HIGH_STAKES_CLASSES)
    for name in cv.ELIGIBLE_CLASSES:
        assert dec(task=name).cancel is True, name


def test_an_open_tool_use_block_is_never_cancelled():
    d = dec(signal=sig(open_block="tool_use", saw_non_text=True))
    assert d == cv.Decision(False, "open_block:tool_use", "")
    # and in a real stream: the text finished, then a tool_use opened, then the verdict arrived
    run = make_run()
    ev = stream(FINISHED)
    n = feed_until(run, ev, len(FINISHED))             # all the text
    run.on_event(ev[n])                                # content_block_stop of the text block
    run.on_event({"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use"}})
    run.verdicts.append(ver(at_chars=run.observer.chars))
    d = run.evaluate()
    assert d.cancel is False and d.reason == "open_block:tool_use" and run.cut is None


@pytest.mark.parametrize("block", ["thinking", "redacted_thinking", "server_tool_use", "multiple", "x"])
def test_no_other_open_block_is_ever_cancelled(block):
    assert dec(signal=sig(open_block=block)).reason == "open_block:" + block


def test_a_finished_thinking_block_before_the_text_does_not_block():
    assert dec(signal=sig(saw_thinking=True)).cancel is True


# --- every other guard names its reason -------------------------------------------------------

@pytest.mark.parametrize("signal,reason", [
    (None, "no_sentinel"),
    (cv.SentinelSignal(), "no_sentinel"),                         # the default means "nothing known"
    (sig(present=False), "no_sentinel"),
    (sig(block_state_known=False), "block_state_unknown"),
    (sig(tools_offered=None), "tools_unknown"),
    (sig(tools_offered=True), "tools_offered"),
    (sig(open_block=None), "no_open_text_block"),
    (sig(saw_non_text=True), "non_text_block_seen"),
    (sig(skip="too_long"), "sentinel_skip:too_long"),
])
def test_a_missing_or_unknown_state_never_cancels(signal, reason):
    assert dec(signal=signal) == cv.Decision(False, reason, "")


def test_an_open_code_fence_in_the_text_never_cancels():
    d = dec(text=FINISHED[:FENCE_END - 30], tokens=200, signal=sig(fire_char=FENCE_END - 40))
    assert d.cancel is False and d.reason == "open_code_fence"


def test_nothing_is_cancelled_before_the_minimum_tokens():
    assert dec(tokens=10) == cv.Decision(False, "too_early", "")
    assert dec(tokens=cv.ValidateConfig().min_tokens).cancel is True


def test_an_unknown_token_count_falls_back_to_characters_over_four():
    assert dec(tokens=None).cancel is True
    short = "x" * 80
    assert cv.decide(short, "explain", None, [ver(at_chars=80)], sig(fire_char=10)).reason == "too_early"
    assert cv.decide(short, "explain", True, [ver(at_chars=80)], sig(fire_char=10)).reason == "too_early"


def test_the_staleness_window_is_the_configured_one():
    text = RESTATE_THEN_MORE[:FIRE_CHAR + 300]
    v = [ver(at_chars=len(text))]
    assert dec(text=text, verdicts=v).cancel is True
    tight = cv.ValidateConfig(stale_chars=100)
    d = dec(text=text, verdicts=v, cfg=tight)
    assert d.cancel is False and d.reason == "sentinel_stale"


def test_the_latest_verdict_decides_and_an_earlier_complete_one_does_not_save_it():
    early, late = ver(at_chars=FIRE_CHAR + 5), ver(at_chars=FIRE_CHAR + 20, complete=False)
    assert dec(verdicts=[early, late]).reason == "judge_incomplete"
    assert dec(verdicts=[late, early]).reason == "judge_incomplete", "order in the list is irrelevant"


@pytest.mark.parametrize("junk", [None, 0, "text", [], {}, object(), b"bytes", float("nan")])
def test_decide_never_raises_on_junk(junk):
    for args in ((junk, junk, junk, junk, junk), (TEXT, "explain", junk, junk, junk),
                 (TEXT, junk, 200, [junk], sig()), (TEXT, "explain", 200, [ver()], junk)):
        d = cv.decide(*args)
        assert isinstance(d, cv.Decision) and d.cancel is False


def test_this_modules_decide_does_not_shadow_the_routers():
    assert router.decide is not cv.decide
    assert cv.decide.__module__ == "cheap_validate" and router.decide.__module__ == "router"


# --- the observer -----------------------------------------------------------------------------

def test_the_observer_builds_the_text_and_tracks_the_open_block():
    obs = cv.StreamObserver(tools_offered=False)
    assert obs.signal().block_state_known is False
    ev = stream("Hello there", chunk=4, thinking=True)
    seen = set()
    for e in ev:
        obs.on_event(e)
        seen.add(obs.open_block)
    assert obs.partial_text == "Hello there" and obs.chars == 11
    assert {None, "thinking", "text"} <= seen
    assert obs.saw_thinking and not obs.saw_non_text and obs.complete and obs.stop_reason == "end_turn"


def test_a_tool_use_block_is_marked_with_where_it_started():
    obs = cv.StreamObserver(tools_offered=False)
    for e in stream("abcdef", tool_after=True):
        obs.on_event(e)
    assert obs.saw_non_text and obs.non_text_chars == [6]


def test_the_observer_does_not_freeze_the_sentinel_on_a_later_tool_use():
    obs = cv.StreamObserver(tools_offered=False)
    for e in stream(FINISHED, tool_after=True):
        obs.on_event(e)
    assert obs.sentinel.fire_char == FIRE_CHAR, "the fire point before the tool_use stays readable"


def test_the_fire_point_does_not_depend_on_the_chunking():
    fires = set()
    for chunk in (1, 7, 37, 200, 5000):
        obs = cv.StreamObserver(tools_offered=False)
        for e in stream(FINISHED, chunk=chunk):
            obs.on_event(e)
        fires.add(obs.sentinel.fire_char)
    assert fires == {FIRE_CHAR}


def test_the_observer_reads_the_providers_token_count_when_it_has_one():
    obs = cv.StreamObserver(tools_offered=False)
    for e in stream("x" * 400, out_tokens=777):
        obs.on_event(e)
    assert obs.tokens_est() == 777 and obs.output_tokens == 777
    obs2 = cv.StreamObserver(tools_offered=False)
    for e in stream("x" * 400):
        obs2.on_event(e)
    assert obs2.tokens_est() == 100, "400 characters over four, flagged an estimate by the caller"


def test_the_observer_bounds_its_text_and_flags_it():
    obs = cv.StreamObserver(tools_offered=False)
    obs.on_event(stream("a", chunk=1)[1])
    big = {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "y" * 70000}}
    obs.on_event({"type": "content_block_start", "index": 0, "content_block": {"type": "text"}})
    obs.on_event(big)
    assert obs.too_long and obs.chars == 0 and obs.signal().skip == "too_long"


@pytest.mark.parametrize("junk", [None, 5, "x", [], {}, {"type": 3}, {"type": "content_block_delta"},
                                  {"type": "content_block_delta", "delta": 4},
                                  {"type": "content_block_start", "content_block": 9},
                                  {"type": "message_delta", "usage": {"output_tokens": "many"}}])
def test_the_observer_never_raises_on_junk_events(junk):
    obs = cv.StreamObserver(tools_offered=False)
    obs.on_event(junk)
    assert isinstance(obs.signal(), cv.SentinelSignal)
