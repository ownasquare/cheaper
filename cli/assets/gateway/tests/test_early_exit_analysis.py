"""Known-answer tests for ``scripts/early_exit_analysis.py``.

The analyzer measures one thing about real agent traffic: how often two consecutive steps add
little new context, and what followed. A wrong number here would size (or kill) the early-exit
layer, so every expected value below is computed BY HAND from the fixture, not copied from the
analyzer's output.

Runs are lists of ``(prompt tokens, output tokens, cost in dollars)``. Two runs carry the proof:

    R1  growth after the first step: 50, 50, 50, 4050, 50. Costs 1, 1, 1, 2, 4, 8 (total 17).
    R2  growth 300, 300, 300 with 300 output tokens each, so the "net" signal is 0 while the
        "growth" signal is 300. It is the only fixture on which the two signals disagree.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import types

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import early_exit_analysis as ee  # noqa: E402  (path added by conftest)

R1 = [(1000, 100, 1.0), (1050, 10, 1.0), (1100, 10, 1.0), (1150, 10, 2.0),
      (5200, 10, 4.0), (5250, 10, 8.0)]
R2 = [(100, 300, 1.0), (400, 300, 1.0), (700, 300, 1.0), (1000, 300, 1.0)]


def floor_of(result, signal, floor):
    return result[signal]["floors"][str(floor)]


@pytest.fixture()
def two_runs():
    return ee.analyze_runs([R1, R2], floors=(100,), big=3000, lookahead=3)


# ---------------------------------------------------------------------------
# the would-exit statistics, computed by hand
# ---------------------------------------------------------------------------

def test_growth_signal_known_answer(two_runs):
    f = floor_of(two_runs, "growth", 100)
    assert f["low_step_share"] == 0.5                       # 4 of 8 steps (R1 only)
    assert f["persistence"] == {"p_low": 0.5, "p_low_given_previous_low": 0.6667,
                                "p_low_given_two_previous_low": 0.5, "pairs": 3, "triples": 2}
    assert f["would_exit_points"] == 1                      # R1 at its third step; R2 never low
    assert f["steps_after_would_exit"] == 3                 # steps 3, 4, 5 of R1
    assert f["ceiling_usd"] == 14.0                         # 2 + 4 + 8
    assert f["ceiling_share_of_priced_spend"] == 0.6667     # 14 of 21
    assert f["regret"]["share_within_lookahead"] == 1.0     # the 4050-token step is 2nd after the exit


def test_net_signal_differs_from_growth_where_the_output_explains_the_growth(two_runs):
    f = floor_of(two_runs, "net", 100)
    assert f["low_step_share"] == 0.875                     # 7 of 8: R2's growth was its own output
    assert f["persistence"]["p_low_given_previous_low"] == 0.8
    assert f["persistence"]["p_low_given_two_previous_low"] == 0.6667
    assert f["would_exit_points"] == 2
    assert f["steps_after_would_exit"] == 4
    assert f["ceiling_usd"] == 15.0                         # 14 from R1, 1 from R2
    assert f["ceiling_share_of_priced_spend"] == 0.7143     # 15 of 21
    assert f["regret"]["exits_with_a_later_step"] == 2
    assert f["regret"]["share_within_lookahead"] == 0.5     # only R1 is followed by a big step


def test_run_and_percentile_summary(two_runs):
    assert (two_runs["runs"], two_runs["steps_in_runs"], two_runs["runs_of_3_or_more_steps"]) == (2, 10, 2)
    assert two_runs["run_length"] == {"p50": 4, "p90": 6, "max": 6}
    assert two_runs["total_priced_spend_usd"] == 21.0
    assert two_runs["growth"]["step_value_tokens"]["p50"] == 50
    assert two_runs["growth"]["step_value_tokens"]["p90"] == 4050
    assert two_runs["net"]["step_value_tokens"]["p50"] == 0
    assert two_runs["net"]["step_value_tokens"]["p10"] == 0        # R1's first net is -50, floored at 0
    assert two_runs["net"]["step_value_tokens"]["p90"] == 4040


def test_a_step_exactly_at_the_floor_is_not_low():
    """Growth of exactly 50 is NOT under a floor of 50, and is under a floor of 51."""
    at = ee.analyze_runs([R1], floors=(50, 51), big=3000, lookahead=3)
    assert floor_of(at, "growth", 50)["would_exit_points"] == 0
    assert floor_of(at, "growth", 51)["would_exit_points"] == 1


def test_an_exit_with_no_step_after_it_saves_nothing_and_has_no_regret_rate():
    run = [(1000, 0, 1.0), (1010, 0, 1.0), (1020, 0, 1.0)]
    f = floor_of(ee.analyze_runs([run], floors=(100,)), "growth", 100)
    assert (f["would_exit_points"], f["would_exit_at_the_end_of_the_run"]) == (1, 1)
    assert (f["steps_after_would_exit"], f["ceiling_usd"]) == (0, 0.0)
    assert f["regret"]["share_within_lookahead"] is None    # no exit had a later step to judge


@pytest.mark.parametrize("lookahead, within", [(3, 0), (4, 1)])
def test_the_lookahead_window_is_exact(lookahead, within):
    """A 5000-token step sits 4 steps after the exit. It is a regret within a lookahead of 4
    and not within 3; it is a regret 'anywhere later' either way."""
    run = [(1000, 0, 1.0), (1010, 0, 1.0), (1020, 0, 1.0), (1030, 0, 1.0),
           (1040, 0, 1.0), (1050, 0, 1.0), (6050, 0, 1.0)]
    f = floor_of(ee.analyze_runs([run], floors=(100,), big=3000, lookahead=lookahead), "growth", 100)
    assert f["regret"]["big_step_within_lookahead"] == within
    assert f["regret"]["big_step_anywhere_later"] == 1


def test_an_unpriced_step_is_counted_and_adds_no_cost():
    run = [(1000, 0, 1.0), (1010, 0, 1.0), (1020, 0, 1.0), (1030, 0, None)]
    r = ee.analyze_runs([run], floors=(100,))
    assert r["unpriced_steps"] == 1
    assert floor_of(r, "growth", 100)["ceiling_usd"] == 0.0


# ---------------------------------------------------------------------------
# runs: streams, gaps and shrinking prompts
# ---------------------------------------------------------------------------

T0 = 1_700_000_000_000          # epoch ms; a real call never has ts 0, and ts 0 means "no time"


def call(sess, t_s, tin, *, out=10, sub=False, cost=(0.1, 0.2, 0.3, 0.4, 9.0), cid=None):
    return types.SimpleNamespace(sess=sess, ts=T0 + int(t_s * 1000), tin=tin, out=out, sub=sub,
                                 cost=cost, id=cid or "%s-%s-%s" % (sess, t_s, sub))


def test_a_gap_over_the_limit_ends_a_run_and_the_exposure_is_not_cost():
    calls = [call("a", 0, 1000), call("a", 10, 1050), call("a", 20, 1100), call("a", 220, 1150)]
    runs, st = ee.build_runs(calls, gap_s=60)
    assert [len(r) for r in runs] == [3, 1] and st["run_ended_by_gap"] == 1
    assert runs[0][0] == (1000, 10, 1.0)          # 0.1 + 0.2 + 0.3 + 0.4: index 4 is exposure, not spend
    runs, st = ee.build_runs(calls, gap_s=300)
    assert [len(r) for r in runs] == [4]


def test_a_shrinking_prompt_ends_a_run():
    calls = [call("a", 0, 5000), call("a", 10, 5100), call("a", 20, 900), call("a", 30, 950)]
    runs, st = ee.build_runs(calls, gap_s=60)
    assert [len(r) for r in runs] == [2, 2] and st["run_ended_by_shrinking_prompt"] == 1


def test_main_thread_and_sub_agent_calls_never_share_a_stream():
    """A sub-agent call between two main-thread calls has a SMALLER prompt. Pooled, that would
    read as a shrink and cut the main run in two."""
    calls = [call("a", 0, 5000), call("a", 10, 300, sub=True), call("a", 20, 5100),
             call("a", 25, 400, sub=True)]
    main, _ = ee.build_runs(calls, 60, sub=False)
    sub, _ = ee.build_runs(calls, 60, sub=True)
    both, _ = ee.build_runs(calls, 60, sub=None)
    assert [len(r) for r in main] == [2]
    assert [len(r) for r in sub] == [2]
    assert sorted(len(r) for r in both) == [2, 2]


def test_calls_without_a_session_or_a_time_are_dropped_and_an_unpriced_call_has_no_cost():
    calls = [call("", 0, 1000), call("a", 0, 1000, cost=None), call("a", 10, 1050)]
    calls.append(types.SimpleNamespace(sess="a", ts=0, tin=1, out=1, sub=False, cost=None, id="z"))
    runs, st = ee.build_runs(calls, 60)
    assert st["streams"] == 1 and [len(r) for r in runs] == [2]
    assert runs[0][0][2] is None and runs[0][1][2] == 1.0


# ---------------------------------------------------------------------------
# end to end through the product's own reader and fold
# ---------------------------------------------------------------------------

import pricing  # noqa: E402

MODEL, DAY, S1 = "claude-opus-4-5", "2026-08-15", "sess-alpha-91x"
E0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)


def event(rid, dt_s, tin, *, out, sub=False):
    return {"v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript", "usrc": "body",
            "sess": S1, "sessions": [S1], "ts": E0 + int(dt_s * 1000), "tzo": 0, "pday": DAY,
            "harness": "claude-code", "sub": sub, "served": MODEL, "in": 50, "out": out,
            "cr": tin - 50, "c5": 0, "c1": 0, "cu": 0, "speed": None, "svc": "standard", "status": 200}


def dollars(tin, out):
    e = pricing.resolve_model(MODEL, DAY)
    return (50 * e["in"] + (tin - 50) * e["cacheRead"] + out * e["out"]) / 1e6


@pytest.fixture()
def real(tmp_path):
    main = [(0, 2000), (10, 2050), (20, 2100), (30, 2150), (40, 6200)]
    rows = [event("m%d" % t, t, tin, out=10) for t, tin in main]
    rows += [event("s15", 15, 100, out=5, sub=True), event("s25", 25, 150, out=5, sub=True)]
    d = tmp_path / "events"
    d.mkdir()
    (d / "2026-08.testinst.cli.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return ee.analyze(str(d), floors=(100, 3000), big=3000, lookahead=3), dict(main)


def test_the_real_reader_path_splits_main_thread_from_sub_agent(real):
    r, _ = real
    assert r["population"]["calls"] == 7 and r["population"]["sub_agent_call_share"] == 0.2857
    assert sorted(r["by_gap"]) == ["1800.0", "300.0", "60.0"]
    m = r["by_gap"]["60.0"]["main_thread"]
    s = r["by_gap"]["60.0"]["sub_agent"]
    assert (m["runs"], m["steps_in_runs"]) == (1, 5)         # the sub-agent's smaller prompts did not cut it
    assert (s["runs"], s["steps_in_runs"]) == (1, 2)
    f = floor_of(m, "growth", 100)
    assert f["would_exit_points"] == 1 and f["steps_after_would_exit"] == 2
    assert floor_of(s, "growth", 100)["would_exit_points"] == 0   # two steps give one growth value


def test_the_ceiling_is_the_catalog_cost_of_the_steps_after_the_exit(real):
    r, main = real
    total = sum(dollars(tin, 10) for tin in main.values()) + dollars(100, 5) + dollars(150, 5)
    after = dollars(2150, 10) + dollars(6200, 10)
    f = floor_of(r["by_gap"]["60.0"]["main_thread"], "growth", 100)
    assert f["ceiling_share_of_priced_spend"] == pytest.approx(after / total, abs=1e-4)
    assert f["regret"]["share_within_lookahead"] == 1.0       # the 4,050-token step follows


def test_the_output_names_no_session_and_states_what_it_cannot_measure(real):
    r, _ = real
    assert S1 not in json.dumps(r)
    assert any("content hash" in x for x in r["not_measured"])


def test_two_lows_before_means_both_of_the_two_steps_before():
    """Flags (growth under 100): high, low, low, high. Only the fourth step has two lows before it;
    counting the third step as having them too (it has one) would give 2 triples and 1 low."""
    run = [(1000, 0, 1.0), (2000, 0, 1.0), (2010, 0, 1.0), (2020, 0, 1.0), (5000, 0, 1.0)]
    p = floor_of(ee.analyze_runs([run], floors=(100,)), "growth", 100)["persistence"]
    assert p["triples"] == 1 and p["p_low_given_two_previous_low"] == 0.0
