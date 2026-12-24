"""cheap_validate: one stream end to end (SYNTHETIC streams, a fake judge, no network).

What these pin: the judge never delays forwarding; money is spent on the judge only for a stream
that could cancel; `shadow` changes nothing; the premature-cancel measurement catches a cut that
loses content; the shadow row books no saving and holds no text.
"""

import asyncio
import copy
import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import cheap_validate as cv  # noqa: E402
import layer_kit  # noqa: E402
from validate_fixtures import (FINISHED, FIRE_CHAR, RESTATE, RESTATE_THEN_MORE, SIGNOFF,  # noqa: E402
                               CODE, INTRO, FakeJudge, SilentJudge, body, feed_until, make_run, play, stream)


# --- off the forwarding path --------------------------------------------------------------------

def test_launching_the_judge_does_not_wait_for_it_and_forwarding_carries_on():
    async def go():
        run = make_run(judge=FakeJudge(delay=0.3))
        ev = stream(FINISHED)
        n = feed_until(run, ev, FIRE_CHAR)
        t0 = time.perf_counter()
        task = run.launch()
        launch_ms = (time.perf_counter() - t0) * 1000.0
        assert task is not None and not task.done()
        await asyncio.sleep(0)                     # let the judge start: it reads the text as it is NOW
        for e in ev[n:n + 4]:                      # the stream keeps flowing while the judge works
            run.on_event(e)
        assert not task.done()
        await task
        return run, launch_ms
    run, launch_ms = asyncio.run(go())
    assert launch_ms < 50, "launch must be a scheduling call, not the judge's wait (%.1f ms)" % launch_ms
    assert run.verdicts[0].at_chars == FIRE_CHAR, "the judge read the text as it stood when it started"
    assert run.cut is not None and run.cut.chars == FIRE_CHAR + 4 * 37, (
        "the cut is where the stream was when the verdict landed, so the saving is already net of the wait")


def test_a_verdict_that_arrives_after_the_stream_ended_cancels_nothing():
    async def go():
        run = make_run(judge=FakeJudge(delay=0.1))
        ev = stream(FINISHED)
        n = feed_until(run, ev, FIRE_CHAR)
        task = run.launch()
        await asyncio.sleep(0)
        for e in ev[n:]:
            run.on_event(e)                        # the whole rest of the answer, message_stop included
        await task
        return run
    run = asyncio.run(go())
    assert run.cut is None and run.last_decision.reason == "no_open_text_block"
    assert run.outcome()["status"] == "no_cancel"


def test_the_judge_is_launched_once_per_check_and_never_twice_at_the_same_time():
    judge = FakeJudge(complete=False, delay=0.05)

    async def go():
        run = make_run(judge=judge)
        ev = stream(RESTATE_THEN_MORE)
        n = feed_until(run, ev, FIRE_CHAR)
        first = run.launch()
        assert first is not None and run.launch() is None, "one in flight at a time"
        await first
        return run, ev, n
    run, ev, n = asyncio.run(go())
    assert len(judge.calls) == 1 and run.checks_started == 1


def test_a_judge_that_declines_is_asked_once_and_no_cancel_follows():
    judge = FakeJudge(complete=False)
    run = make_run(judge=judge)
    play(run, stream(RESTATE_THEN_MORE))
    assert run.checks_started == len(judge.calls) == 1, "a real verdict is never re-asked"
    assert run.cut is None and run.outcome()["stage"] == "judge_declined"


def test_a_call_that_gave_no_verdict_is_retried_once_and_no_more():
    judge = SilentJudge()
    run = make_run(judge=judge)
    play(run, stream(RESTATE_THEN_MORE))
    assert run.checks_started == len(judge.calls) == 2 == run.cfg.max_checks
    assert run.cut is None and run.outcome()["stage"] == "judge_no_verdict"
    assert run.outcome()["judge"]["calls"] == 0, "no verdict means nothing to account for"


def test_the_retry_budget_is_the_configured_one():
    judge = SilentJudge()
    run = make_run(judge=judge, cfg=cv.ValidateConfig(max_checks=1))
    play(run, stream(RESTATE_THEN_MORE))
    assert len(judge.calls) == 1


# --- money is spent only where a cancel is possible ---------------------------------------------

def test_a_stream_that_offers_tools_never_pays_for_a_judge():
    judge = FakeJudge()
    run = make_run(judge=judge, tools=True)
    play(run, stream(FINISHED))
    assert judge.calls == [] and run.cut is None and run.outcome()["stage"] == "tools_offered"


def test_a_high_stakes_request_never_pays_for_a_judge():
    judge = FakeJudge()
    run = make_run("Fix the failing test in auth.py", judge=judge)
    play(run, stream(FINISHED))
    assert judge.calls == [] and run.cut is None and run.outcome()["stage"] == "high_stakes_class"


def test_the_default_judge_means_nothing_ever_cancels():
    run = make_run(judge=cv.NoVerdictJudge())
    play(run, stream(FINISHED))
    assert run.cut is None and run.outcome()["stage"] == "fired_no_judge"
    assert run.observer.signal().fired, "the sentinel fired; with no judge that is one signal, not two"


def test_a_stream_whose_sentinel_never_fires_is_counted_as_such():
    run = make_run()
    play(run, stream("A short plain answer with no code block at all. " * 30))
    assert run.outcome()["stage"] == "no_sentinel_fire" and run.checks_started == 0


# --- shadow changes nothing ---------------------------------------------------------------------

@pytest.fixture()
def registered(monkeypatch):
    monkeypatch.setattr(layer_kit, "LAYERS", tuple(dict.fromkeys(layer_kit.LAYERS + (cv.LAYER,))))


def _new(b=None, headers=None, env=None, **kw):
    return cv.new_run(b if b is not None else body(), headers or {}, family="anthropic",
                      model="claude-opus-5-5", env=env if env is not None else {"CHEAPER_LAYER_VALIDATE": "shadow"}, **kw)


def test_new_run_does_not_touch_the_request(registered):
    b = body(tools=True)
    h = {"x-api-key": "k"}
    snap_b, snap_h = copy.deepcopy(b), copy.deepcopy(h)
    run = _new(b, h)
    assert run is not None and run.mode == "shadow"
    assert b == snap_b and h == snap_h


@pytest.mark.parametrize("name,kw", [
    ("off by default", dict(env={})),
    ("explicitly off", dict(env={"CHEAPER_LAYER_VALIDATE": "off"})),
    ("a typo is off", dict(env={"CHEAPER_LAYER_VALIDATE": "shdow"})),
    ("kill switch", dict(env={"CHEAPER_LAYER_VALIDATE": "on", "CHEAPER_LAYERS_DISABLE": "1"})),
    ("per request header", dict(headers={"x-cheaper-layers-off": "validate"})),
    ("a non-streaming request", dict(b=body(stream_=False))),
])
def test_new_run_is_none_unless_asked_for(registered, name, kw):
    assert _new(**kw) is None, name


def test_new_run_is_none_for_other_families_and_junk(registered):
    env = {"CHEAPER_LAYER_VALIDATE": "shadow"}
    assert cv.new_run(body(), {}, family="openai", model="m", env=env) is None
    assert cv.new_run(None, {}, family="anthropic", model="m", env=env) is None
    assert cv.new_run("x", None, family="anthropic", model="m", env=env) is None


def test_an_unregistered_layer_is_off_even_when_asked_for(monkeypatch):
    # Registration is the catalog's job (layer_catalog SEAM_ROWS, in the seam patch); until then
    # `layer_mode` answers off for the name, so the layer cannot be switched on by mistake.
    monkeypatch.setattr(layer_kit, "LAYERS", tuple(n for n in layer_kit.LAYERS if n != cv.LAYER))
    assert _new() is None


def test_the_question_is_only_kept_when_a_judge_needs_it(registered):
    assert _new(judge=cv.NoVerdictJudge())._question == ""
    assert "normalise" in _new(judge=FakeJudge())._question


def test_tool_choice_none_is_not_tools_offered(registered):
    b = body(tools=True)
    b["tool_choice"] = {"type": "none"}
    assert _new(b).tools_offered is False
    assert _new(body(tools=True)).tools_offered is True


def test_a_shadow_run_is_never_asked_to_cancel_and_an_on_run_is():
    for mode, expect in (("shadow", False), ("on", True)):
        run = make_run(mode=mode)
        play(run, stream(FINISHED))
        assert run.cut is not None
        assert run.cancel_requested() is expect, mode
    assert make_run(mode="on").cancel_requested() is False, "no cut yet, so nothing to ask"


# --- the bytes a cancel would send (used only by the handler seam patch) ------------------------

def _data_events(raw):
    return [json.loads(l[len("data: "):]) for l in raw.decode().split("\n") if l.startswith("data: ")]


def test_the_synthetic_ending_is_three_well_formed_events_with_an_estimate():
    b = cv.synthetic_ending(2, 321)
    ev = _data_events(b)
    assert [e["type"] for e in ev] == ["content_block_stop", "message_delta", "message_stop"]
    assert ev[0]["index"] == 2
    assert ev[1]["delta"]["stop_reason"] == "end_turn" and ev[1]["usage"]["output_tokens"] == 321
    assert b.startswith(b"event: content_block_stop\n") and b.endswith(b"\n\n") and b.count(b"event: ") == 3
    assert _data_events(cv.synthetic_ending(0, -5))[1]["usage"]["output_tokens"] == 0


def _until_just_after_the_fire(mode):
    run = make_run(mode=mode)
    play(run, stream(FINISHED)[:22])               # message_start, the block start, 20 text deltas (777 chars)
    return run


def test_cancel_bytes_exist_only_in_on_mode_after_a_cut_with_the_text_block_open():
    on = _until_just_after_the_fire("on")
    assert on.cut is not None and on.observer.open_text_index() == 0
    b = on.cancel_bytes()
    assert b is not None and _data_events(b)[0] == {"type": "content_block_stop", "index": 0}
    assert _data_events(b)[1]["usage"]["output_tokens"] == on.observer.tokens_est()
    shadow = _until_just_after_the_fire("shadow")
    assert shadow.cut is not None and shadow.cancel_bytes() is None, "a shadow run never gets bytes"
    assert make_run(mode="on").cancel_bytes() is None, "no cut yet"


def test_cancel_bytes_are_withheld_when_cutting_would_not_be_safe_now():
    done = make_run(mode="on")
    play(done, stream(FINISHED))
    assert done.cut is not None and done.observer.complete and done.cancel_bytes() is None
    closed = _until_just_after_the_fire("on")
    closed.on_event({"type": "content_block_stop", "index": 0})
    assert closed.cancel_bytes() is None, "the text block is already closed"
    tool = _until_just_after_the_fire("on")
    tool.on_event({"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use"}})
    assert tool.cancel_bytes() is None
    offered = make_run(mode="on", tools=True)
    offered.cut = cv.CutPoint(10, 2)
    offered.on_event(stream(FINISHED)[1])
    assert offered.cancel_bytes() is None, "tools offered, so a tool_use may still be coming"


# --- the exact premature-cancel measurement -----------------------------------------------------

def _outcome(text, **kw):
    run = make_run(judge=FakeJudge())
    play(run, stream(text, **kw))
    return run, run.outcome()


def test_a_cut_before_a_whole_new_section_is_measured_as_premature():
    run, out = _outcome(RESTATE_THEN_MORE)
    assert run.cut is not None
    assert out["status"] == "would_cancel" and out["premature"] is True
    assert out["why"] == ["new_content_after"] and out["tail_novelty"] > 0.5


def test_a_cut_before_a_tool_use_is_measured_as_premature():
    run, out = _outcome(FINISHED, tool_after=True)
    assert out["premature"] is True and "tool_use_after" in out["why"]


def test_a_cut_before_a_new_code_block_is_measured_as_premature():
    text = INTRO + CODE + RESTATE + "\nAnd here is the second variant:\n```python\nprint(1)\n```\n"
    _run, out = _outcome(text)
    assert out["premature"] is True and "new_code_block_after" in out["why"]


def test_the_rest_of_a_restating_tail_and_a_sign_off_is_not_premature():
    run, out = _outcome(FINISHED)
    assert out["premature"] is False and out["why"] == []
    assert out["tail_novelty"] is not None and out["tail_novelty"] <= 0.5, "judged, and mostly words already said"
    assert out["tokens_after_est"] > 0 and out["chars_after"] == len(FINISHED) - run.cut.chars


def test_a_few_words_after_the_cut_are_a_sign_off_and_are_not_judged_for_novelty():
    run, out = _outcome(FINISHED[:FIRE_CHAR + 25])
    assert run.cut is not None and out["chars_after"] == 25
    assert out["premature"] is False and out["tail_novelty"] is None, "under 12 words is not judged"


def test_an_unfinished_stream_is_incomplete_not_a_measurement():
    run = make_run()
    play(run, stream(FINISHED)[:-1])               # no message_stop: a disconnect
    out = run.outcome()
    assert out["status"] == "incomplete" and "premature" not in out


def test_no_cut_is_no_cancel_and_says_why():
    run = make_run()
    play(run, stream("plain " * 120))
    assert run.outcome()["status"] == "no_cancel"


def test_shadow_outcome_is_pure_and_never_raises():
    out = cv.shadow_outcome(full_text=None, cut=cv.CutPoint(5, 1), non_text_chars=[], stop_reason=None,
                            complete=True)
    assert out == {"status": "error"}


# --- what is recorded ---------------------------------------------------------------------------

def test_the_shadow_row_books_no_saving_and_the_judges_real_spend():
    run, out = _outcome(FINISHED)
    kw = cv.event_kwargs("shadow", out, model="claude-opus-5-5", request_id="r1", session="s")
    assert kw["tokens_avoided"] == 0 and kw["basis"] == "shadow_estimate" and "token_class" not in kw
    assert kw["tokens_spent"] == 2700 + 12 and kw["detail"]["tokens_after_est"] > 0
    assert out["judge"] == {"calls": 1, "tin": 2700, "tout": 12, "usd": pytest.approx(0.000276)}


def test_an_on_run_that_cut_the_stream_books_no_saving_it_cannot_measure():
    run = _until_just_after_the_fire("on")
    assert run.cancel_bytes() is not None and run.cancel_sent
    out = run.outcome()
    assert out["status"] == "cancelled" and out["cut"] == run.cut.chars and out["avoided_est"] is None
    kw = cv.event_kwargs("on", out, model="claude-opus-5-5")
    assert kw["token_class"] == "output" and kw["tokens_avoided"] == 0 and kw["basis"] == "unmeasured"
    assert kw["tokens_spent"] == 2712, "the judge's real spend is booked either way"


def test_an_operator_calibrated_remainder_is_the_only_credit_a_cut_stream_gets():
    run = make_run(mode="on", cfg=cv.ValidateConfig(expected_remaining_tokens=60))
    play(run, stream(FINISHED)[:22])
    assert run.cancel_bytes() is not None
    kw = cv.event_kwargs("on", run.outcome(), model="claude-opus-5-5")
    assert kw["tokens_avoided"] == 60 and kw["basis"] == "est_calibrated" and kw["token_class"] == "output"


def test_an_on_run_whose_cut_never_reached_the_client_books_like_a_shadow_row():
    run = make_run(mode="on")
    play(run, stream(FINISHED))                      # the stream ended before anyone asked for the bytes
    assert run.cut is not None and not run.cancel_sent
    out = run.outcome()
    assert out["status"] == "would_cancel"
    kw = cv.event_kwargs("on", out, model="m")
    assert kw["tokens_avoided"] == 0 and kw["basis"] == "shadow_estimate" and "token_class" not in kw
    assert cv.event_kwargs("on", {"status": "no_cancel", "judge": {}}, model="m")["tokens_avoided"] == 0


def test_net_dollars_subtract_the_judges_cost_from_the_estimated_saving():
    run, out = _outcome(FINISHED)
    assert out["saved_usd_est"] == pytest.approx(out["tokens_after_est"] * 20.0 / 1e6)
    assert out["net_usd_est"] == pytest.approx(out["saved_usd_est"] - 0.000276)


def test_net_dollars_are_unknown_not_zero_when_the_judge_cost_is_unknown():
    run = make_run(judge=FakeJudge(cost=None))
    play(run, stream(FINISHED))
    out = run.outcome()
    assert out["judge"]["usd"] is None and out["net_usd_est"] is None


def test_the_detail_holds_no_prompt_or_answer_text():
    q = "ZEBRAQUILL explain the quarterly ledger"
    secret = "XYLOPHONE_SECRET_TOKEN"
    text = INTRO.replace("Python", secret) + CODE + RESTATE + SIGNOFF
    run = make_run(q, judge=FakeJudge())
    play(run, stream(text))
    blob = json.dumps(cv.event_kwargs("shadow", run.outcome(), model="m", session="s"))
    assert "ZEBRAQUILL" not in blob and secret not in blob and "normalise" not in blob
    assert len(blob) < 1500, "the ledger truncates detail at 2000 characters; stay well under"
    # no 20-character window of the answer or the question appears anywhere in what is recorded
    for source in (text, q):
        leaked = [source[i:i + 20] for i in range(len(source) - 20) if source[i:i + 20] in blob]
        assert leaked == [], "recorded text: %r" % leaked[:1]


def test_the_recorder_writes_one_row_and_swallows_every_fault():
    rows = []
    run = make_run()
    play(run, stream(FINISHED))
    cv.make_on_complete(run, "claude-opus-5-5", "s", lambda layer, **kw: rows.append((layer, kw)))({"request_id": "r9"})
    assert len(rows) == 1 and rows[0][0] == cv.LAYER and rows[0][1]["request_id"] == "r9"

    def broken(layer, **kw):
        raise RuntimeError("ledger down")
    cv.make_on_complete(run, "m", "s", broken)({})
    cv.make_on_complete(None, "m", "s", broken)({})


# --- reading the rows back ----------------------------------------------------------------------

def test_summarize_shadow_counts_the_funnel_and_the_premature_rate():
    details = []
    for text, kw in ((FINISHED, {}), (FINISHED, {}), (RESTATE_THEN_MORE, {}), (FINISHED, {"tool_after": True})):
        details.append(_outcome(text, **kw)[1])
    r = make_run(tools=True)
    play(r, stream(FINISHED))
    details.append(r.outcome())
    details.append({"unrelated": 1})
    s = cv.summarize_shadow(details)
    assert s["streams"] == 6 and s["unreadable"] == 1
    assert s["funnel"] == {"would_cancel": 4, "tools_offered": 1}
    assert s["would_cancel"] == 4 and s["premature"] == 2 and s["premature_rate"] == 0.5
    assert s["premature_upper95"] > 0.5 and s["judge_calls"] == 4
    assert s["judge_usd"] == pytest.approx(4 * 0.000276)
    assert s["saved_usd_known"] is True and s["tokens_after_est"] > 0


def test_wilson_upper_bound_known_values():
    assert cv.wilson_upper(0, 0) is None
    assert cv.wilson_upper(0, 100) == pytest.approx(0.0370, abs=1e-4)
    assert cv.wilson_upper(1, 35) == pytest.approx(0.1453, abs=2e-3)
    assert cv.wilson_upper(5, 5) == 1.0


# --- the cost of watching -----------------------------------------------------------------------

def test_the_observer_overhead_per_event_is_far_under_the_latency_budget():
    run = make_run(judge=cv.NoVerdictJudge())
    ev = stream("word " * 12000, chunk=40)             # about 60,000 characters in 1,500 deltas
    samples = []
    for e in ev:
        with layer_kit.timed() as t:
            run.on_event(e)
        samples.append(t.ms)
    p95 = layer_kit.p95(samples)
    assert len(samples) > 1400 and p95 < layer_kit.LATENCY_BUDGET_MS / 10, "p95 %.3f ms" % p95
    assert run.outcome()["max_ev_ms"] < layer_kit.LATENCY_BUDGET_MS
