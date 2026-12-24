"""cheap_validate: the cost model, pinned to the numbers in the step-zero doc.

The rates below are the catalog's on 2026-12-15 (claude-haiku-5-5 in $0.10, out $0.50; sonnet-5-5
out $10 and cache read $0.10; opus-5-5 out $20, cache read $0.20; fable-5-2 out $40, cache read
$0.20). They are written out here on purpose: a catalog price change must not turn this test red;
it should make someone re-run scripts/validate_cost_model.py and re-read the doc.
"""

import math
import os
import sys

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "app"))
sys.path.insert(0, os.path.join(HERE, "..", "..", "..", "..", "scripts"))

import pytest  # noqa: E402

import cheap_validate as cv  # noqa: E402
import validate_cost_model as vcm  # noqa: E402

JUDGE = cv.Rates(0.10, 0.50)
MAINS = {"claude-sonnet-5-5": {"out": 10.0, "cache_read": 0.10},
         "claude-opus-5-5": {"out": 20.0, "cache_read": 0.20},
         "claude-fable-5-2": {"out": 40.0, "cache_read": 0.20}}
T = vcm.tables(JUDGE, MAINS)


def test_the_judge_cost_table_matches_the_doc():
    want = {300: 0.000106, 1000: 0.000176, 2000: 0.000276, 4000: 0.000476, 6000: 0.000676}
    for a, usd in want.items():
        assert T["judge_cost"][a] == pytest.approx(usd, abs=5e-10), a


def test_the_break_even_table_matches_the_doc():
    want = {"claude-sonnet-5-5": (69, 104, 138, 241), "claude-opus-5-5": (50, 84, 118, 221),
            "claude-fable-5-2": (40, 57, 74, 126)}
    for name, row in want.items():
        got = tuple(round(v) for v in T["rstar"][name]["by_premature"].values())
        assert got == row, name
    assert T["rstar"]["claude-opus-5-5"]["retry_usd"] == pytest.approx(0.0686, abs=1e-4)
    assert T["rstar"]["claude-sonnet-5-5"]["retry_usd"] == pytest.approx(0.0343, abs=1e-4)


def test_the_latency_and_speed_sensitivity_matches_the_doc():
    want = {0.3: (29, 35, 44, 56), 0.6: (38, 50, 68, 92), 1.0: (50, 70, 100, 140), 2.0: (80, 120, 180, 260)}
    for lat, row in want.items():
        assert tuple(round(v) for v in T["sensitivity"][lat].values()) == row, lat


def test_the_ceiling_table_matches_the_doc():
    c = T["ceiling"]
    assert c[0.08][0.005][0.05] * 100 == pytest.approx(0.002)
    assert c[0.10][0.005][0.05] * 100 == pytest.approx(0.0025)
    assert c[0.10][1.0][0.30] * 100 == pytest.approx(3.0)
    assert c[0.08][1.0][0.30] * 100 == pytest.approx(2.4)
    assert c[0.08][0.25][0.15] * 100 == pytest.approx(0.3)


def test_re_reading_the_answer_repeatedly_costs_a_growing_multiple_of_one_check():
    # the multiple is against ONE check on an answer of the same length
    got = {n: round(r["times_one_check"], 1) for n, r in T["repeat"].items()}
    assert got == {500: 1.8, 1000: 3.1, 2000: 5.5, 4000: 9.7}
    assert T["repeat"][2000]["judge_input_tokens"] == 14600 and T["repeat"][2000]["checks"] == 8


def test_the_net_is_zero_exactly_at_the_break_even():
    r = MAINS["claude-opus-5-5"]
    kw = dict(judge_usd=0.000276, main_out_per_mtok=r["out"], confirm_rate=0.7, tokens_during_judge=30,
              premature_rate=0.02, retry_usd=0.0686)
    star = cv.break_even_remaining_tokens(**kw)
    assert cv.expected_net_usd(remaining_tokens=star, **kw) == pytest.approx(0.0, abs=1e-12)
    assert cv.expected_net_usd(remaining_tokens=star + 50, **kw) > 0
    assert cv.expected_net_usd(remaining_tokens=star - 50, **kw) < 0


def test_a_perfect_judge_and_no_premature_cancel_still_needs_more_than_the_wait():
    kw = dict(judge_usd=0.000276, main_out_per_mtok=20.0, confirm_rate=1.0, tokens_during_judge=30)
    assert cv.break_even_remaining_tokens(**kw) > 30
    assert cv.expected_net_usd(remaining_tokens=30, **kw) == pytest.approx(-0.000276), "nothing left: the judge was wasted"
    assert cv.expected_net_usd(remaining_tokens=100, **kw) == pytest.approx(70 * 20e-6 - 0.000276)


def test_a_one_in_thirty_five_premature_rate_removes_the_whole_margin():
    kw = dict(judge_usd=0.000276, main_out_per_mtok=20.0, confirm_rate=1.0, tokens_during_judge=30, retry_usd=0.0686)
    clean = cv.expected_net_usd(remaining_tokens=100, premature_rate=0.0, **kw)
    one_in_35 = cv.expected_net_usd(remaining_tokens=100, premature_rate=1 / 35, **kw)
    assert clean > 0 and one_in_35 < 0.0005 * 1, "the doc's claim: one premature in 35 erases the saving"


def test_a_zero_rate_or_no_confirmations_never_breaks_even():
    assert cv.break_even_remaining_tokens(judge_usd=1e-4, main_out_per_mtok=0, confirm_rate=0.7,
                                          tokens_during_judge=0) == math.inf
    assert cv.break_even_remaining_tokens(judge_usd=1e-4, main_out_per_mtok=20, confirm_rate=0,
                                          tokens_during_judge=0) == math.inf


def test_the_script_runs_from_the_catalog_and_prints_the_tables(capsys):
    assert vcm.main([]) == 0
    out = capsys.readouterr().out
    assert "R* (tokens that must remain" in out and "claude-opus-5-5" in out and "A= 2000  $0.000276" in out
