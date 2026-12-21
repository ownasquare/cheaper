"""scripts/memory_economics.py: known-answer tests. Expected values are computed by hand."""

import os
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import external_memory as em  # noqa: E402
import memory_economics as me  # noqa: E402

RATES = {"in": 4.0, "cacheRead": 0.2, "cacheWrite": 5.0, "cacheWrite1h": 8.0, "out": 20.0}


def call(tin, inn=0, w5=0, w1=0):
    return SimpleNamespace(tin=tin, inn=inn, w5=w5, w1=w1, served="m", month="2026-08")


def flat(_c):
    return RATES


def test_a_session_that_never_reaches_the_trigger_is_not_counted():
    assert me.simulate_session([call(50_000)] * 5, 20_000, 0, 40_000, flat) is None


def test_the_hand_calculation_for_four_calls_from_the_trigger():
    calls = [call(50_000), call(120_000), call(125_000), call(130_000), call(135_000)]
    s = me.simulate_session(calls, 20_000, 500, 40_000, flat)
    assert s["gross"] == pytest.approx(4 * 20_000 * 0.2 / 1e6)          # 0.016
    assert s["memory"] == pytest.approx(4 * 500 * 4.0 / 1e6)            # 0.008
    assert s["rewrite"] == pytest.approx(40_000 * (5.0 - 0.2) / 1e6)    # 0.192
    assert s["net"] == pytest.approx(0.016 - 0.008 - 0.192)


def test_it_agrees_with_the_layers_own_per_call_formula():
    calls = [call(120_000)] * 100
    s = me.simulate_session(calls, 20_000, 500, 40_000, flat)
    r = em.net_saving(cleared_tokens=20_000, tail_tokens=40_000, block_tokens=500, calls=100, rates=RATES)
    assert s["net"] == pytest.approx(r["net"])


def test_a_clear_cannot_remove_more_than_half_a_prompt():
    s = me.simulate_session([call(100_000)], 90_000, 0, 0, flat)
    assert s["gross"] == pytest.approx(50_000 * 0.2 / 1e6)


def test_an_unpriced_call_drops_the_session_rather_than_pricing_it_as_free():
    assert me.simulate_session([call(120_000), call(120_000)], 20_000, 0, 0, lambda c: None) is None


def test_the_scenario_row_counts_positive_sessions_and_sums_dollars():
    long = [call(120_000)] * 200                       # pays back
    short = [call(120_000)] * 3                         # does not
    row = me.scenario_row({"a": long, "b": short, "c": [call(10_000)]}, 20_000, 0, 40_000, flat)
    assert row["sessions"] == 2 and row["net_positive"] == 1
    assert row["net"] == pytest.approx((200 + 3) * 0.004 - 2 * 0.192)


def test_the_extractor_is_priced_on_new_tokens_only():
    c = call(300_000, inn=1_000, w5=3_000, w1=0)
    cost = me.extractor_cost([c], out_tokens=250)
    assert cost > 0
    # new input is 4,000 tokens, not 300,000: doubling the cached prefix must not move the cost
    assert me.extractor_cost([call(600_000, inn=1_000, w5=3_000)], out_tokens=250) == pytest.approx(cost)
