"""Known-answer tests for ``scripts/template_select_sign.py``, the measurement behind the doc's sign.

Every expected value is computed by hand from the fixture below, not copied from the script. The
numbers are chosen so no comparison sits on a tie: a saving of exactly the exposure would be decided
by float rounding, and a test must not depend on that.
"""

import json
import os
import sys
from types import SimpleNamespace as NS

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import template_select_sign as sign  # noqa: E402
import traffic_analysis as ta  # noqa: E402
from test_traffic_analysis import fixture_rows, write_events  # noqa: E402

RT = {"in": 10.0, "cacheRead": 1.0, "cacheWrite": 12.5, "cacheWrite1h": 20.0}      # dollars per Mtok
RT_LONG = {**RT, "cacheWrite": 12.75}


def call(*, cr=10000, inn=0, w5=0, w1=0, rt=RT, sess="SECRET-SESSION-ID"):
    cost = (inn * rt["in"] / 1e6, cr * rt["cacheRead"] / 1e6,
            (w5 * rt["cacheWrite"] + w1 * rt["cacheWrite1h"]) / 1e6, 0.0,
            cr * (rt["cacheWrite"] - rt["cacheRead"]) / 1e6)
    return NS(tin=inn + cr + w5 + w1, cr=cr, inn=inn, w5=w5, w1=w1, rt=rt, cost=cost, sub=False, sess=sess)


def test_the_head_is_billed_front_to_back_reads_then_writes_then_fresh():
    c = call(inn=100, cr=5000, w5=300)
    assert sign.head_cost(c, 2000) == 2000 * 1.0 / 1e6                           # all reads
    assert sign.head_cost(c, 5100) == (5000 * 1.0 + 100 * 12.5) / 1e6            # 100 tokens into the writes
    assert sign.head_cost(c, 5400) == (5000 * 1.0 + 300 * 12.5 + 100 * 10.0) / 1e6   # writes, then fresh
    assert sign.head_cost(c, 10 ** 9) == sign.head_cost(c, 5400)                 # capped at the prompt


def test_a_call_with_two_write_ttls_is_billed_at_their_weighted_rate():
    c = call(cr=0, w5=100, w1=100)
    assert sign.head_cost(c, 200) == (100 * 12.5 + 100 * 20.0) / 1e6
    assert sign.head_cost(c, 100) == 100 * ((100 * 12.5 + 100 * 20.0) / 200) / 1e6


def long_session():
    return {"s": [call(rt=RT_LONG) for _ in range(300)]}


def test_the_sticky_saving_the_full_price_view_and_the_break_even_match_the_hand_calculation():
    by = long_session()
    r = sign.sign_report([c for s in by.values() for c in s], by, depths=(2000,))
    d = r["by_head_tokens_removed"]["2000"]
    assert "total_spend_usd_rounded" not in r and "mean_switch_exposure_usd" not in r   # shares only, no dollars
    assert d["sticky_share_of_spend"] == 0.2                            # 2000 of 10000 tokens, all reads
    assert d["full_price_share_of_spend"] == 2.0 and d["full_price_overstates_by"] == 10.0
    assert r["mean_switch_exposure_in_calls_of_spend"] == 11.75         # 0.1175 of a $0.01 call
    assert d["break_even_calls"] == 59                                  # 0.1175 / 0.002 = 58.75


def test_a_switch_pays_back_only_when_enough_calls_remain():
    by = long_session()
    r = sign.sign_report([c for s in by.values() for c in s], by, depths=(2000,))
    # a switch at call i keeps (299 - i) calls; it pays when (299 - i) x 0.002 > 0.1175, i.e. i <= 240
    assert r["switch_points"] == 299
    assert r["by_head_tokens_removed"]["2000"]["net_positive_share_of_switch_points"] == round(240 / 299, 4)


def test_a_switch_at_a_call_that_read_nothing_is_free_and_saves_nothing_after_the_end():
    by = {"s": [call(), call(cr=0, w5=10000)]}
    r = sign.sign_report([c for s in by.values() for c in s], by, depths=(1000,))
    assert r["free_switch_share"] == 1.0 and r["mean_switch_exposure_in_calls_of_spend"] == 0.0
    assert r["by_head_tokens_removed"]["1000"]["net_positive_share_of_switch_points"] == 0.0


def test_the_first_logged_call_bounds_nothing_when_every_session_starts_big():
    by = {f"s{i}": [call(cr=70000 + i), call()] for i in range(4)}
    r = sign.sign_report([c for s in by.values() for c in s], by)
    assert r["first_logged_call_prompt_tokens"]["p1"] == 70000 and r["sessions"] == 4


def test_an_empty_or_unpriced_population_is_a_short_report_not_a_crash():
    assert sign.sign_report([], {})["calls"] == 0
    assert "nothing priced" in sign.render(sign.sign_report([], {}))
    unpriced = call()
    unpriced.cost = None
    assert "by_head_tokens_removed" not in sign.sign_report([unpriced], {"s": [unpriced]})


def test_neither_the_report_nor_its_text_carries_a_session_id():
    by = long_session()
    r = sign.sign_report([c for s in by.values() for c in s], by)
    assert "SECRET-SESSION-ID" not in json.dumps(r) and "SECRET-SESSION-ID" not in sign.render(r)


# ----------------------------------------------------------------------------- over a real event directory


def test_load_reads_the_product_fold_keeps_the_rates_and_restores_the_analyzer(tmp_path, capsys):
    d = tmp_path / "events"
    write_events(d, fixture_rows())
    rates, call_cls = ta.pricing.rates_for, ta.Call
    calls, by_sess, excluded = sign.load(str(d))
    assert (ta.pricing.rates_for, ta.Call) == (rates, call_cls)       # the patch lasted one build
    assert len(calls) == 9 and len(by_sess) == 3 and excluded.get("other_harness") == 1
    assert all(c.rt is not None and c.rt["cacheRead"] > 0 for c in calls if c.cost is not None)
    r = sign.sign_report(calls, by_sess)
    assert r["priced_calls"] == 9 and set(r["by_head_tokens_removed"]) == {"1000", "2000", "5000", "10000"}
    assert sign.main(["--events-dir", str(d), "--json"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["calls"] == 9 and "sess-alpha-91x" not in json.dumps(printed)
