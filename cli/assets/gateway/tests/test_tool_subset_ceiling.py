"""Known-answer tests for ``scripts/tool_subset_ceiling.py``.

The script prices two things from a call's own cache counters: what dropping D tool-schema
tokens saves on that call, and what one change of the tool set costs (the call's rewrite
exposure). A wrong number here would steer the decision to ship a layer that can lose money,
so every expected value is computed BY HAND from the fixture, not copied from the tool.

Hand fixture: a base input rate of $5 per million tokens and an output rate of $25 per
million, with the catalog's multipliers (read 0.1x, 5-minute write 1.25x, 1-hour write 2x):

    A  read class    inn 100, cr 10000                     cost 0.0005 / 0.005 / 0 / 0.0025
                     exposure 10000 * (1.25 - 0.1) * 5e-6 = 0.0575
    B  5m write      inn  50, w5 8000, out 0               cost 0.00025 / 0 / 0.05 / 0
    C  1h write      w1 6000, w5 0, out 0                  cost 0 / 0 / 0.06 / 0
    D  fresh         inn 3000, nothing cached              cost 0.015 / 0 / 0 / 0
"""

from __future__ import annotations

import datetime
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import pricing  # noqa: E402  (path added by conftest)
import tool_subset_ceiling as tsc  # noqa: E402
import traffic_analysis as ta  # noqa: E402

B = 5e-6          # dollars per fresh input token
O = 25e-6         # dollars per output token


def call(sess, idx, *, inn=0, cr=0, w5=0, w1=0, out=0, gap=None, sub=False):
    c = ta.Call()
    c.sess, c.idx, c.gap, c.sub = sess, idx, gap, sub
    c.ts, c.id, c.month, c.served = idx * 1000, "id%s-%s" % (sess, idx), "2026-08", "m"
    c.inn, c.cr, c.w5, c.w1, c.out = inn, cr, w5, w1, out
    c.tin = inn + cr + w5 + w1
    c.cost = (inn * B, cr * 0.1 * B, (w5 * 1.25 + w1 * 2.0) * B, out * O,
              cr * (1.25 - 0.1) * B)
    return c


def A(sess, idx):
    return call(sess, idx, inn=100, cr=10000, out=100)


def Bc(sess, idx):
    return call(sess, idx, inn=50, w5=8000)


def Cc(sess, idx):
    return call(sess, idx, w1=6000)


def Dc(sess, idx):
    return call(sess, idx, inn=3000)


# ---------------------------------------------------------------------------
# what dropping D tokens is worth on ONE call: the class of the call decides the rate
# ---------------------------------------------------------------------------

def test_a_call_that_read_its_prefix_saves_at_the_cache_read_rate():
    assert tsc.saving_of_dropping(A("s", 1), 4000) == pytest.approx(4000 * 0.1 * B)   # 0.002


def test_a_call_that_wrote_a_5m_prefix_saves_at_the_write_rate():
    assert tsc.saving_of_dropping(Bc("s", 0), 4000) == pytest.approx(4000 * 1.25 * B)  # 0.025


def test_a_call_that_wrote_a_1h_prefix_saves_at_the_1h_write_rate():
    assert tsc.saving_of_dropping(Cc("s", 0), 4000) == pytest.approx(4000 * 2.0 * B)   # 0.04


def test_a_call_with_no_cache_saves_at_the_fresh_rate_and_is_capped_by_its_own_size():
    assert tsc.saving_of_dropping(Dc("s", 0), 4000) == pytest.approx(3000 * B)         # 0.015
    # D can never exceed what the call actually carried in that class.
    assert tsc.saving_of_dropping(Cc("s", 0), 10000) == pytest.approx(6000 * 2.0 * B)
    assert tsc.saving_of_dropping(A("s", 1), 50000) == pytest.approx(10000 * 0.1 * B)


def test_an_unpriced_call_has_no_saving_not_a_zero():
    c = A("s", 1)
    c.cost = None
    assert tsc.saving_of_dropping(c, 4000) is None


def test_the_base_rate_is_recovered_from_the_calls_own_priced_cost():
    for c in (A("s", 1), Bc("s", 0), Cc("s", 0), Dc("s", 0)):
        assert tsc._base_rate(c) == pytest.approx(B)


# ---------------------------------------------------------------------------
# the table
# ---------------------------------------------------------------------------

@pytest.fixture()
def table():
    # s1: three read-class calls.  s2: a 5m write, then a read.  s3: no idx (not in a session).
    calls = [A("s1", 0), A("s1", 1), A("s1", 2), Bc("s2", 0), A("s2", 1)]
    stray = A("s3", 0)
    stray.idx = None
    return tsc.ceiling(calls + [stray], dropped_list=(4000,), widen_at=(1, 5))


def test_only_priced_in_session_calls_are_counted(table):
    assert table["population"]["priced_in_session_calls"] == 5
    assert table["population"]["sessions"] == 2


def test_total_spend_is_the_sum_of_the_calls_own_costs(table):
    # four A at 0.0005 + 0.005 + 0.0025 = 0.008 each, one B at 0.00025 + 0.05
    assert table["population"]["total_spend_usd"] == pytest.approx(4 * 0.008 + 0.05025, abs=1e-4)


def test_ideal_saving_is_the_sum_over_every_call(table):
    row = table["by_dropped_tokens"]["4000"]
    # 4 read-class calls at 0.002 and one 5m write at 0.025
    assert row["ideal_saving_usd"] == pytest.approx(0.033, abs=1e-4)
    assert row["ideal_share_of_total_spend"] == pytest.approx(0.033 / 0.08225, abs=1e-5)


def test_one_break_is_repaid_after_exposure_over_mean_saving_calls(table):
    row = table["by_dropped_tokens"]["4000"]
    # mean exposure (4 * 0.0575) / 5 = 0.046 ; mean saving 0.033 / 5 = 0.0066 ; 6.97 calls
    assert row["calls_to_repay_one_break"] == pytest.approx(7.0, abs=0.05)


def test_widening_early_costs_more_than_the_whole_saving(table):
    w = table["by_dropped_tokens"]["4000"]["widen_once_at_call_k"]["1"]
    assert w["sessions_that_widen"] == 2
    # s1: 0.002 - 0.0575 ; s2: 0.025 - 0.0575
    assert w["net_saving_usd"] == pytest.approx(-0.088, abs=1e-4)
    assert w["net_share_of_total_spend"] < 0


def test_a_session_too_short_to_widen_keeps_its_whole_saving(table):
    w = table["by_dropped_tokens"]["4000"]["widen_once_at_call_k"]["5"]
    assert w["sessions_that_widen"] == 0
    assert w["net_saving_usd"] == pytest.approx(0.033, abs=1e-4)


def test_an_empty_population_does_not_divide_by_zero():
    t = tsc.ceiling([], dropped_list=(4000,), widen_at=(2,))
    row = t["by_dropped_tokens"]["4000"]
    assert t["population"]["priced_in_session_calls"] == 0
    assert row["ideal_share_of_total_spend"] is None
    assert row["calls_to_repay_one_break"] is None


def test_calls_after_a_gap_over_an_hour_are_counted_as_cold():
    calls = [A("s", 0), call("s", 1, inn=10, cr=0, w5=9000, gap=4000.0), A("s", 2)]
    for c in calls[2:]:
        c.gap = 5.0
    assert tsc.ceiling(calls, (1000,), (2,))["population"]["calls_after_a_gap_over_1h"] == 1


# ---------------------------------------------------------------------------
# end to end through the product's own fold and the catalog's own rates
# ---------------------------------------------------------------------------

MODEL = "claude-opus-4-5"
DAY = "2026-08-15"
T0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)


def _row(rid, dt_s, *, inn, cr, c5, out):
    return {"v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript",
            "usrc": "body", "sess": "sess-ceiling-1", "sessions": ["sess-ceiling-1"],
            "ts": T0 + dt_s * 1000, "tzo": 0, "pday": DAY, "harness": "claude-code",
            "sub": False, "served": MODEL, "in": inn, "out": out, "cr": cr, "c5": c5, "c1": 0,
            "cu": 0, "speed": None, "svc": "standard", "status": 200}


def test_end_to_end_prices_with_the_catalogs_own_rates(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    rows = [_row("c1", 0, inn=100, cr=0, c5=6000, out=50),
            _row("c2", 60, inn=40, cr=6000, c5=500, out=60),
            _row("c3", 120, inn=30, cr=6500, c5=300, out=70)]
    (d / "2026-08.testinst.cli.jsonl").write_bytes(
        "".join(json.dumps(r) + "\n" for r in rows).encode("utf-8"))
    e = pricing.resolve_model(MODEL, DAY)
    assert e is not None and e["in"] and e["cacheRead"] and e["cacheWrite"]
    res = tsc.analyze(str(d), dropped_list=(2000,), widen_at=(1,))
    assert res["population"]["priced_in_session_calls"] == 3
    row = res["by_dropped_tokens"]["2000"]
    # call 1 wrote its prefix, calls 2 and 3 read it
    ideal = 2000 * e["cacheWrite"] / 1e6 + 2 * 2000 * e["cacheRead"] / 1e6
    assert row["ideal_saving_usd"] == pytest.approx(ideal, abs=1e-4)
    # widening on call 2 pays that call's own rewrite exposure and saves nothing after it
    net = 2000 * e["cacheWrite"] / 1e6 - 6000 * (e["cacheWrite"] - e["cacheRead"]) / 1e6
    assert row["widen_once_at_call_k"]["1"]["net_saving_usd"] == pytest.approx(net, abs=1e-4)


def test_the_output_names_no_session_and_no_path(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    (d / "2026-08.testinst.cli.jsonl").write_bytes(
        (json.dumps(_row("c1", 0, inn=100, cr=0, c5=6000, out=50)) + "\n").encode("utf-8"))
    text = json.dumps(tsc.analyze(str(d)))
    assert "sess-ceiling-1" not in text
    assert str(tmp_path) not in text
