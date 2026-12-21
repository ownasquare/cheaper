"""Known-answer tests for ``scripts/race_cost_model.py``.

The script decides whether layer 4 (speculative model racing) is built at all
(``docs/infra-savings/2026-12-20-model-race-cost-model.md``). A wrong number steers that
decision, so every expected value below is worked BY HAND from a fake price table, never
copied from the script's own output. The fake table is deliberately round:

                 fresh in   out   cache read   5m write   1h write
    cheap (C)        1        2       0.1         1.25        2
    up    (U)       10       20       1          12.5        20

Profile P1: 100 fresh, 900 cache-read, 50 out.
    C warm  = 100*1 + 900*0.1 + 50*2                = 290
    C cold  = 100*1 + 900*1.25 + 50*2               = 1325   (the prefix is written, not read)
    U warm  = 100*10 + 900*1 + 50*20                = 2900   (u_in 1900, u_out 1000)
    U cold  = 100*10 + 900*12.5 + 50*20             = 13250  (u_in 12250)
Profile P2: 100 fresh, 100000 cache-read, 10 out.
    C warm  = 100 + 10000 + 20                      = 10120
    U warm  = 1000 + 100000 + 200                   = 101200 (u_in 101000, u_out 200)

The real catalog is checked only for what cannot drift with a price refresh: a cache write
never costs less than a cache read.
"""

from __future__ import annotations

import json
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import race_cost_model as rcm  # noqa: E402

RATES = {
    "cheap": dict(inn=1.0, out=2.0, cr=0.1, c5=1.25, c1=2.0),
    "up": dict(inn=10.0, out=20.0, cr=1.0, c5=12.5, c1=20.0),
}


def fake_price(model, in_tok, out_tok, cache_read, c5, c1):
    r = RATES.get(model)
    if r is None:
        return None
    return in_tok * r["inn"] + out_tok * r["out"] + cache_read * r["cr"] + c5 * r["c5"] + c1 * r["c1"]


P1 = rcm.Profile(inn=100, cr=900, w5=0, w1=0, out=50)
P2 = rcm.Profile(inn=100, cr=100000, w5=0, w1=0, out=10)
PAIR = {"cheap+up": ("cheap", "up")}


def T(profile, cstate="warm"):
    t = rcm.terms(profile, "cheap", "up", cstate, fake_price)
    assert t is not None
    return t


# ----------------------------------------------------------------------------- pricing


def test_price_warm_and_cold_known_answers():
    assert rcm.price(P1, "cheap", "warm", price_fn=fake_price) == pytest.approx(290)
    assert rcm.price(P1, "cheap", "cold", price_fn=fake_price) == pytest.approx(1325)
    assert rcm.price(P1, "up", "warm", price_fn=fake_price) == pytest.approx(2900)
    assert rcm.price(P1, "up", "cold", price_fn=fake_price) == pytest.approx(13250)


def test_cold_turns_every_cache_read_into_a_five_minute_write_and_keeps_one_hour_writes():
    p = rcm.Profile(inn=0, cr=100, w5=10, w1=20, out=0)
    # cold: 5m = 10 + 100 = 110 at 1.25, 1h = 20 at 2, no reads
    assert rcm.price(p, "cheap", "cold", price_fn=fake_price) == pytest.approx(110 * 1.25 + 20 * 2)
    # warm: 100 reads at 0.1, 10 at 1.25, 20 at 2
    assert rcm.price(p, "cheap", "warm", price_fn=fake_price) == pytest.approx(100 * 0.1 + 10 * 1.25 + 20 * 2)


def test_price_without_output_drops_exactly_the_output_term():
    assert rcm.price(P1, "up", "warm", with_out=False, price_fn=fake_price) == pytest.approx(1900)


def test_price_rejects_an_unknown_cache_state():
    with pytest.raises(ValueError):
        rcm.price(P1, "cheap", "lukewarm", price_fn=fake_price)


def test_unpriceable_model_gives_none_not_zero():
    assert rcm.price(P1, "mystery", "warm", price_fn=fake_price) is None
    assert rcm.terms(P1, "mystery", "up", "warm", fake_price) is None
    assert rcm.terms(P1, "cheap", "mystery", "warm", fake_price) is None


# ------------------------------------------------------------------------ the formulas


def test_terms_known_answers():
    w = T(P1, "warm")
    assert (w.c_full, w.u_in, w.u_out, w.u_full) == pytest.approx((290, 1900, 1000, 2900))
    c = T(P1, "cold")
    assert c.c_full == pytest.approx(1325)
    assert (c.u_in, c.u_out) == pytest.approx((1900, 1000))   # U is warm in both cases


def test_race_cost_pass_and_fail_branches():
    t = T(P1)
    # C passes (p=1): C in full, U's input, and a share f of U's answer.
    assert rcm.race_cost(t, 1.0, 0.5) == pytest.approx(290 + 1900 + 500)
    # C fails (p=0): both run to the end, whatever f is.
    assert rcm.race_cost(t, 0.0, 0.5) == pytest.approx(290 + 2900)
    assert rcm.race_cost(t, 0.0, 0.0) == pytest.approx(290 + 2900)
    # a mix
    assert rcm.race_cost(t, 0.5, 0.5) == pytest.approx(290 + 0.5 * (1900 + 500) + 0.5 * 2900)


def test_net_known_answers():
    t = T(P1)
    assert rcm.net_vs_up(t, 1.0, 0.5) == pytest.approx(210)       # 2900 - 2690
    assert rcm.net_vs_up(t, 0.5, 0.5) == pytest.approx(-40)       # 2900 - 2940
    assert rcm.net_vs_up(T(P1, "cold"), 1.0, 0.5) == pytest.approx(-825)   # 500 - 1325


@pytest.mark.parametrize("profile", [P1, P2])
@pytest.mark.parametrize("cstate", ["warm", "cold"])
def test_net_equals_its_closed_form_on_a_grid(profile, cstate):
    t = T(profile, cstate)
    for p in (0.0, 0.3, 0.8, 1.0):
        for f in (0.0, 0.25, 0.5, 1.0):
            assert rcm.net_vs_up(t, p, f) == pytest.approx(p * (1 - f) * t.u_out - t.c_full)


def test_break_even_pass_rate():
    assert rcm.break_even_p(T(P1), 0.5) == pytest.approx(290 / 500)       # 0.58
    assert rcm.break_even_p(T(P1), 0.0) == pytest.approx(0.29)
    assert rcm.break_even_p(T(P1, "cold"), 0.5) == pytest.approx(1325 / 500)   # 2.65: never
    assert math.isinf(rcm.break_even_p(T(P1), 1.0))   # U already finished: nothing left to save


def test_break_even_is_where_net_crosses_zero():
    t = T(P1)
    p_star = rcm.break_even_p(t, 0.5)
    assert rcm.net_vs_up(t, p_star, 0.5) == pytest.approx(0.0, abs=1e-9)
    assert rcm.net_vs_up(t, p_star + 0.05, 0.5) > 0
    assert rcm.net_vs_up(t, p_star - 0.05, 0.5) < 0


@pytest.mark.parametrize("p", [0.0, 0.4, 1.0])
@pytest.mark.parametrize("f", [0.0, 0.5, 1.0])
def test_race_always_costs_at_least_the_cascade_by_exactly_the_up_tier_it_launched(p, f):
    t = T(P1)
    assert rcm.cascade_cost(t, p) == pytest.approx(290 + (1 - p) * 2900)
    diff = rcm.race_cost(t, p, f) - rcm.cascade_cost(t, p)
    assert diff == pytest.approx(p * (1900 + f * 1000))
    assert diff >= 0


def test_s1_premium_is_the_whole_difference_when_the_router_picks_the_cheap_tier():
    p, f = 1.0, 0.5
    assert rcm.s1_premium(P1, "up", p, f, fake_price) == pytest.approx(12250 + 500)
    # Build both sides explicitly: the session was on the cheap tier, so U is cold.
    u_cold_full, u_cold_in = 13250, 12250
    baseline = 290 + (1 - p) * u_cold_full
    race = 290 + p * (u_cold_in + f * (u_cold_full - u_cold_in)) + (1 - p) * u_cold_full
    assert race - baseline == pytest.approx(rcm.s1_premium(P1, "up", p, f, fake_price))
    # and at a lower pass rate the premium shrinks but never goes negative
    assert rcm.s1_premium(P1, "up", 0.5, f, fake_price) == pytest.approx(0.5 * 12750)
    assert rcm.s1_premium(P1, "mystery", p, f, fake_price) is None


# -------------------------------------------------------------------------- aggregation


def test_summarize_known_answers():
    s = rcm.summarize([P1, P2], pairs=PAIR, price_fn=fake_price)
    w = s["pairs"]["cheap+up"]["by_cheap_cache_state"]["warm"]
    assert w["calls_priced"] == 2 and w["calls_unpriced"] == 0
    assert w["baseline_up_total"] == pytest.approx(2900 + 101200)
    assert w["c_full_total"] == pytest.approx(290 + 10120)
    assert w["u_out_total"] == pytest.approx(1000 + 200)
    assert w["net"]["p=1.0,f=0.6"]["dollars"] == pytest.approx((0.4 * 1000 - 290) + (0.4 * 200 - 10120))
    og = w["oracle_gate"]["p=1.0,f=0.6"]
    assert og["gain"] == pytest.approx(0.4 * 1000 - 290)       # only P1 pays, P2 is not raced
    assert og["calls"] == 1 and og["share_of_calls"] == pytest.approx(0.5)
    assert og["share_of_baseline"] == pytest.approx((0.4 * 1000 - 290) / 104100)
    be = w["break_even"]["f=0.6"]
    assert be["share_calls_p_star_le_1"] == pytest.approx(0.5)
    assert be["p10_p_star"] == pytest.approx(290 / (0.4 * 1000))
    assert w["race_minus_cascade"]["p=1,f=0.3"] == pytest.approx((1900 + 0.3 * 1000) + (101000 + 0.3 * 200))


def test_summarize_cold_cheap_cache_turns_the_winner_into_a_loser():
    s = rcm.summarize([P1], pairs=PAIR, price_fn=fake_price)
    st = s["pairs"]["cheap+up"]["by_cheap_cache_state"]
    assert st["warm"]["oracle_gate"]["p=1.0,f=0.6"]["calls"] == 1
    assert st["cold"]["oracle_gate"]["p=1.0,f=0.6"]["calls"] == 0     # 1325 > 0.4 * 1000
    assert st["cold"]["oracle_gate"]["p=1.0,f=0.6"]["gain"] == 0.0


def test_summarize_counts_unpriceable_calls_and_never_divides_by_zero():
    s = rcm.summarize([P1], pairs={"x": ("mystery", "up")}, price_fn=fake_price)
    w = s["pairs"]["x"]["by_cheap_cache_state"]["warm"]
    assert w["calls_priced"] == 0 and w["calls_unpriced"] == 1
    assert w["net"]["p=1.0,f=0.0"]["share_of_baseline"] is None
    assert s["pairs"]["x"]["s1_insurance"]["premium_p=1,f=0.3"]["share_of_cheap_total"] is None


def test_summarize_s1_insurance_known_answer():
    s = rcm.summarize([P1], pairs=PAIR, price_fn=fake_price)
    ins = s["pairs"]["cheap+up"]["s1_insurance"]
    assert ins["cheap_single_call_total"] == pytest.approx(290)
    assert ins["premium_p=1,f=0.3"]["dollars"] == pytest.approx(12250 + 0.3 * 1000)
    assert ins["premium_p=1,f=0.6"]["share_of_cheap_total"] == pytest.approx((12250 + 600) / 290)


def test_buckets_have_inclusive_lower_and_exclusive_upper_bounds():
    ps = [rcm.Profile(1999, 0, 0, 0, 5), rcm.Profile(2000, 0, 0, 0, 5),
          rcm.Profile(99999, 0, 0, 0, 5), rcm.Profile(100000, 0, 0, 0, 5),
          rcm.Profile(100001, 0, 0, 0, 5)]
    b = rcm.summarize(ps, pairs=PAIR, price_fn=fake_price)["pairs"]["cheap+up"]["buckets"]
    by_lo = {row["range"][0]: row["calls"] for row in b}
    assert by_lo[0] == 1            # 1999
    assert by_lo[2000] == 1         # 2000 is in [2000, 10000)
    assert by_lo[50000] == 1        # 99999
    assert by_lo[100000] == 2       # 100000 and 100001
    assert sum(row["calls"] for row in b) == 5
    assert sum(row["share_of_calls"] for row in b) == pytest.approx(1.0)


def test_population_block():
    ps = [rcm.Profile(1000, 0, 0, 0, 10), rcm.Profile(0, 100000, 0, 0, 30),
          rcm.Profile(1, 100000, 0, 0, 50)]
    pop = rcm.summarize(ps, pairs=PAIR, price_fn=fake_price)["population"]
    assert pop["calls"] == 3
    assert pop["calls_under_2000_prompt_tokens"] == 1
    assert pop["share_prompt_over_100k"] == pytest.approx(1 / 3)      # strictly over: 100000 is not
    assert pop["mean_output_tokens"] == pytest.approx(30)
    assert pop["cache_read_share_of_input_tokens"] == pytest.approx(200000 / 201001)


@pytest.mark.parametrize("model", [rcm.CHEAP, rcm.MID, rcm.TOP])
def test_catalog_prices_the_three_tiers_and_a_write_never_beats_a_read(model):
    p = rcm.Profile(100, 150000, 0, 0, 0)
    warm = rcm.price(p, model, "warm")
    cold = rcm.price(p, model, "cold")
    assert warm is not None and cold is not None, "model must be priceable from the catalog"
    assert cold > warm


def test_main_on_an_empty_store_prints_a_zero_call_report(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    out = tmp_path / "r.json"
    assert rcm.main(["--events-dir", str(d), "--json-out", str(out)]) == 0
    r = json.loads(out.read_text())
    assert r["population"]["calls"] == 0
    assert set(r["pairs"]) == {"haiku+sonnet", "sonnet+opus"}
    assert r["source"]["read_stats"]["rows"] == 0
