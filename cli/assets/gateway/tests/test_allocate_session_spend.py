"""Known-answer tests for ``scripts/allocate_session_spend.py``.

The script's numbers go into a layer's step-zero doc and steer whether the layer is built, so every
expected value below is computed BY HAND from the fixture, not copied from the script's output.

Fixture: every call costs (fresh 0.25, read 0.125, write 0.0625, output 0.0625) = $0.50, binary-exact
so a "$1.00 session" is exactly 1.0, and emits 1000 output tokens, i.e. $6.25e-05 per output token.

    A  4 calls          $2.00      B  2 calls          $1.00      total $3.00 over 6 calls

Against a $1 budget the ceiling starts to tighten at $0.70. A's spend BEFORE each call is
0, 0.5, 1.0, 1.5, so its 3rd and 4th calls are tightened; B's is 0, 0.5, so none is. The allocator's
own band per tightened call, at 1000 output tokens, is (min(1000, T) - floor) x $6.25e-05:
    summarize T=400 floor=244 -> 156 tokens = $0.00975
    review    T=600 floor=366 -> 234 tokens = $0.014625
    explain   T=800 floor=488 -> 312 tokens = $0.0195
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))
sys.path.insert(0, os.path.dirname(__file__))

import allocate_session_spend as ass  # noqa: E402
import budget_allocator as ba  # noqa: E402

CENT = 1e-4                                  # the script rounds its dollars to 4 places


class C:
    """The few Call attributes the script reads."""

    def __init__(self, sess, ts, cid, out=1000, cost=(0.25, 0.125, 0.0625, 0.0625, 0.0)):
        self.sess, self.ts, self.id, self.out, self.cost = sess, ts, cid, out, cost


def session(name, start, n):
    return [C(name, start + i, f"{name}{i}") for i in range(n)]


def analyze(calls):
    by, counts = ass.split_sessions(calls)
    return ass.analyze_sessions(by, counts)


FIXTURE = session("sess-A-secret", 1000, 4) + session("sess-B-secret", 5000, 2)


def test_the_distribution_is_the_hand_computed_one():
    r = analyze(FIXTURE)
    assert r["population"] == {"calls": 6, "priced": 6, "unpriced": 0, "no_session_or_time": 0,
                               "in_sessions": 6, "sessions": 2}
    s = r["spend"]
    assert s["total_dollars"] == 3.0 and s["output_share_of_spend"] == 0.125   # 6 x 0.0625 / 3.0
    assert s["per_session_max_dollars"] == 2.0 and s["sessions_under_1_dollar"] == 0.0
    assert r["output_tokens_per_call"]["p50"] == 1000
    assert r["output_tokens_per_call"]["share_above_target"] == {
        "summarize": 1.0, "review": 1.0, "explain": 1.0}


def test_a_one_dollar_budget_tightens_exactly_the_third_and_fourth_calls_of_one_session():
    z = analyze(FIXTURE)["user_set_budget"]["1"]
    assert z["sessions"] == 2 and z["sessions_reaching_tighten_point"] == 1
    assert z["share_of_sessions_reaching_tighten_point"] == 0.5
    assert z["sessions_exhausting_budget"] == 2                     # B ends at exactly $1.00
    assert z["tightened_calls"] == 2 and z["share_of_calls_tightened"] == pytest.approx(2 / 6, abs=CENT)
    assert z["tightened_spend"] == 1.0 and z["share_of_spend_tightened"] == pytest.approx(1 / 3, abs=CENT)
    assert z["tightened_output_spend"] == 0.125                     # 2 x 0.0625


def test_the_two_upper_bounds_are_kept_apart_and_computed_by_hand():
    z = analyze(FIXTURE)["user_set_budget"]["1"]
    layer = z["budget_layer_reach_upper_bound"]                      # 0.39 x $0.125
    assert layer["dollars"] == pytest.approx(0.04875, abs=CENT)
    assert layer["share_of_all_spend"] == pytest.approx(0.01625, abs=CENT)
    inc = z["allocator_increment_upper_bound"]                       # band tokens x $6.25e-05 x 2 calls
    assert (inc["summarize"]["target"], inc["summarize"]["floor"]) == (400, 244)
    assert inc["summarize"]["dollars"] == pytest.approx(0.0195, abs=CENT)
    assert inc["summarize"]["share_of_all_spend"] == pytest.approx(0.0065, abs=CENT)
    assert (inc["review"]["target"], inc["review"]["floor"]) == (600, 366)
    assert inc["review"]["dollars"] == pytest.approx(0.02925, abs=CENT)
    assert (inc["explain"]["target"], inc["explain"]["floor"]) == (800, 488)
    assert inc["explain"]["dollars"] == pytest.approx(0.039, abs=CENT)
    for k in inc:                                                    # the allocator adds less than the layer reaches
        assert inc[k]["dollars"] < layer["dollars"]


def test_a_call_under_the_target_adds_only_the_band_below_what_it_emitted():
    # 300 output tokens: min(300, 400) - 244 = 56 tokens in the summarize band, none in the others.
    c = C("s", 1, "x", out=300, cost=(0.0, 0.0, 0.0, 0.03, 0.0))
    assert ass.increment_dollars(c, "summarize") == pytest.approx(56 * 1e-4)
    assert ass.increment_dollars(c, "review") == 0.0 and ass.increment_dollars(c, "explain") == 0.0
    assert ass.increment_dollars(C("s", 1, "y", out=0), "summarize") == 0.0


def test_a_two_dollar_budget_tightens_only_the_last_call_and_a_five_dollar_one_none():
    z2 = analyze(FIXTURE)["user_set_budget"]["2"]
    assert z2["sessions_reaching_tighten_point"] == 1 and z2["tightened_calls"] == 1
    assert z2["tightened_spend"] == 0.5 and z2["sessions_exhausting_budget"] == 1
    z5 = analyze(FIXTURE)["user_set_budget"]["5"]
    assert z5["sessions_reaching_tighten_point"] == 0 and z5["tightened_calls"] == 0
    assert z5["tightened_spend"] == 0 and z5["budget_layer_reach_upper_bound"]["dollars"] == 0


def test_the_floors_the_script_uses_are_the_allocators_own():
    assert ass.FLOORS == {"summarize": 244, "review": 366, "explain": 488}
    assert ass.TIGHTEN_FROM == 0.70 and ass.HINT_OUT_CUT == 0.39
    assert (ba.DERIVE_WINDOW, ba.DERIVE_MIN, ba.DERIVE_PCT) == (20, 5, 90)


def test_a_call_without_a_price_or_a_session_is_counted_not_dropped():
    calls = list(FIXTURE) + [C("sess-A-secret", 9000, "u", cost=None), C("", 9001, "n"),
                             C("sess-X", 0, "t")]
    p = analyze(calls)["population"]
    assert (p["calls"], p["priced"], p["unpriced"], p["no_session_or_time"], p["in_sessions"]) == (
        9, 8, 1, 2, 6)


# --------------------------------------------------------------- the derived default


def sequential(n_sessions, calls_each=2, gap=100):
    out, t = [], 1000
    for i in range(n_sessions):
        out += session(f"seq{i}", t, calls_each)
        t += calls_each + gap
    return out


def test_the_derived_default_needs_five_sessions_that_had_ENDED():
    # Six $1 sessions in a row, then a $2 one. The 6th has five finished before it, the 7th six;
    # the first five have fewer than five and get no default. Budget for both = p90 of 1.0s = 1.0.
    r = analyze(sequential(6) + session("last", 5000, 4))
    d = r["derived_default"]
    assert d["sessions_with_a_derived_default"] == 2
    # seq5 ($1.00, spend before each call 0 and 0.5) reaches nothing; "last" ($2.00, before:
    # 0, .5, 1, 1.5) has its 3rd and 4th calls tightened against $1.
    assert d["sessions_reaching_tighten_point"] == 1 and d["tightened_calls"] == 2
    assert d["sessions_exhausting_budget"] == 2


def test_a_session_still_running_does_not_leak_its_final_spend_into_a_later_sessions_default():
    # Five sequential sessions, then a sixth that STARTS while the fifth is still running: only
    # four had ended, so it has no default. Starting after the fifth ends, it has one.
    five = sequential(5)
    overlapping = session("ov", five[-1].ts - 1, 2)                  # starts at seq4's first call
    after = session("after", five[-1].ts + 50, 2)
    assert analyze(five + overlapping)["derived_default"]["sessions_with_a_derived_default"] == 0
    assert analyze(five + after)["derived_default"]["sessions_with_a_derived_default"] == 1


def test_a_session_that_starts_at_a_running_sessions_last_call_does_not_count_it_as_ended():
    # seq4 started before this session and has not finished when it starts, so only four have ended.
    five = sequential(5)
    tied = session("tied", five[-1].ts, 2)
    assert analyze(five + tied)["derived_default"]["sessions_with_a_derived_default"] == 0


def test_the_note_says_a_p90_default_is_exceeded_by_construction():
    assert "by construction" in analyze(sequential(6))["derived_default"]["note"]


# ------------------------------------------------------------------ the real pipeline, end to end


def test_through_the_real_reader_and_fold_and_no_session_id_is_ever_printed(tmp_path):
    import test_traffic_analysis as tta
    tta.write_events(tmp_path / "events", tta.fixture_rows())
    r = ass.analyze(str(tmp_path / "events"))
    p = r["population"]
    assert p["sessions"] == 3 and p["in_sessions"] == 9 and p["unpriced"] == 0
    assert r["source"]["excluded"].get("other_harness") == 1         # the codex row, counted
    text = json.dumps(r) + ass.render_summary(r)
    for sid in (tta.S1, tta.S2, tta.S3, tta.S4):
        assert sid not in text
    assert "budget $1:" in ass.render_summary(r) and "derived" in ass.render_summary(r)
