"""Known-answer tests for ``scripts/packing_replay.py``.

Every expected number is computed BY HAND from the catalog's own per-token rates and a fixture small
enough to follow, not copied from the script's output. The fixture stream has three calls of one
5-minute client: a first write, a warm read 10 s later, and a cold rewrite after a 700 s gap, which
is exactly where a 1-hour TTL would have read instead.
"""

from __future__ import annotations

import datetime
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import packing as pk  # noqa: E402  (path added by conftest)
import pricing  # noqa: E402
import packing_replay as rp  # noqa: E402

MODEL = "claude-opus-4-5"
DAY = "2026-08-15"
T0 = datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp()
K = 100                                  # token scale: dollars big enough for six-digit rounding


def rates():
    return pricing.rates_for(pricing.resolve_model(MODEL, DAY), input_tokens=1)


def row(sess, t, *, inn=10, cr=0, c5=0, c1=0, cu=0, out=100, sub=False, served=MODEL, usrc="body",
        status=200, harness="claude-code"):
    return {"id": "%s-%d" % (sess, t), "sess": sess, "ts": (T0 + t) * 1000, "served": served,
            "usrc": usrc, "status": status, "harness": harness, "sub": sub, "in": inn, "cr": cr,
            "c5": c5, "c1": c1, "cu": cu, "out": out, "pday": DAY}


def three(sess="a", gap=700, sub=False, base=0):
    """A 5m client: write, warm read, then a call after `gap` seconds (cold when gap > 300)."""
    cold = gap > 300
    return [row(sess, base, c5=1000 * K, sub=sub),
            row(sess, base + 10, cr=1000 * K, c5=200 * K, sub=sub),
            row(sess, base + 10 + gap, cr=0 if cold else 1200 * K, c5=1300 * K if cold else 100 * K,
                sub=sub)]


def cost(r, inn, rd, w5, w1):
    return (inn * r["in"] + rd * r["cacheRead"] + w5 * r["cacheWrite"] + w1 * r["cacheWrite1h"]) / 1e6


def test_census_counts_every_row_and_only_provider_reported_ones_are_usable():
    rows = three("a") + [row("b", 0, served="gemini-3.8-flash", cr=5, c5=1),
                         row("c", 0, harness="codex", usrc="estimate", served="gpt-6-astra"),
                         row("d", 0, status=429)]
    c = rp.census(rows)
    assert c["anthropic|claude-code|body"] == {"rows": 4, "usable": 3, "cache_read_gt0": 1, "written_gt0": 3}
    assert c["google|claude-code|body"]["usable"] == 1
    assert c["openai|codex|estimate"] == {"rows": 1}


def test_a_stream_keeps_only_anthropic_provider_reported_2xx_calls_and_folds_cu_into_5m():
    rows = (three("a") + [row("b", 0, served="gpt-6-astra"), row("c", 0, usrc="estimate"),
                          row("d", 0, status=500), row("", 0), row("e", 0, cu=70, c5=30)])
    streams, skipped = rp.build_streams(rows)
    assert sorted(k[0] for k in streams) == ["a", "e"]
    assert skipped == {"not_anthropic_named": 1, "estimated_usage": 1, "non_2xx": 1,
                       "no_time_or_session": 1}
    assert streams[("e", False, MODEL)][0].write_5m == 100
    assert [c.ts for c in streams[("a", False, MODEL)]] == sorted(c.ts for c in streams[("a", False, MODEL)])


def test_gaps_and_cold_restarts_and_what_ttl_the_client_uses():
    streams, _ = rp.build_streams(three("a") + three("b", gap=100))
    g = rp.ttl_and_gaps(streams)
    assert g["gaps"] == {"le_60s": 2, "60_240s": 1, "240_300s": 0, "300s_1h": 1, "over_1h": 0}
    assert g["cold_restarts_by_gap"]["300s_1h"] == 1 and sum(g["cold_restarts_by_gap"].values()) == 1
    assert g["calls"]["calls"] == 6 and g["calls"]["calls_writing_1h"] == 0
    assert g["calls"]["tokens_written_5m"] == (1000 + 200 + 1300 + 1000 + 200 + 100) * K


def test_the_simulator_reproduces_a_5m_client_and_the_calibration_says_so():
    streams, _ = rp.build_streams(three("a") + three("b", gap=60))
    c = rp.calibrate(streams)
    assert c["sim_over_observed_reads"] == 1.0 and c["mean_abs_error_over_observed_reads"] == 0.0
    assert c["cold_restarts_also_cold_in_sim"] == 1.0 and c["warm_calls_also_warm_in_sim"] == 1.0
    assert c["calls_compared"] == 4


def test_the_calibration_catches_a_client_the_model_does_not_describe():
    """A read 400 s after a write the client only made at 5m: a different cache than the model's."""
    rows = [row("x", 0, c5=1000 * K), row("x", 400, cr=1000 * K, c5=50 * K)]
    streams, _ = rp.build_streams(rows)
    c = rp.calibrate(streams)
    assert c["sim_over_observed_reads"] == 0.0 and c["calls_within_2pct_of_extent"] == 0.0


def test_the_estimate_matches_a_hand_computation_and_the_exposure_bound():
    streams, _ = rp.build_streams(three("a"))
    r = rates()
    e = rp.spend(streams)
    k = K
    as_sent = (cost(r, 10, 0, 1000 * k, 0) + cost(r, 10, 1000 * k, 200 * k, 0)
               + cost(r, 10, 0, 1300 * k, 0))
    ttl_1h = (cost(r, 10, 0, 0, 1000 * k) + cost(r, 10, 1000 * k, 0, 200 * k)
              + cost(r, 10, 1200 * k, 0, 100 * k))
    assert e["templates"]["as_sent"]["sim_input_usd"] == pytest.approx(as_sent, abs=1e-6)
    assert e["templates"]["ttl_1h"]["sim_input_usd"] == pytest.approx(ttl_1h, abs=1e-6)
    assert e["templates"]["ttl_1h"]["delta_vs_as_sent_usd"] == pytest.approx(ttl_1h - as_sent, abs=1e-6)
    assert ttl_1h < as_sent
    assert e["observed_input_usd"] == pytest.approx(as_sent, abs=1e-6)
    assert e["sim_as_sent_vs_observed_input"] == 1.0
    assert e["observed_tokens"] == {"read": 1000 * k, "written_5m": 2500 * k, "written_1h": 0}
    assert e["cold_calls_5m_to_1h_gap"] == 1              # only the call after the 700 s gap
    assert e["rescue_upper_bound_usd"] == pytest.approx(
        1300 * k * (r["cacheWrite"] - r["cacheRead"]) / 1e6, abs=1e-6)
    writes5 = (1000 + 200 + 1300) * k
    assert e["worst_case_exposure_usd"] == pytest.approx(
        writes5 * (r["cacheWrite1h"] - r["cacheWrite"]) / 1e6, abs=1e-6)


def test_a_fast_session_pays_a_premium_and_the_gate_keeps_the_slow_template_free_of_it():
    streams, _ = rp.build_streams(three("a", gap=60))
    e = rp.spend(streams)["templates"]
    assert e["ttl_1h"]["delta_vs_as_sent_usd"] > 0
    assert e["ttl_1h_slow"]["delta_vs_as_sent_usd"] == 0


def test_main_thread_only_leaves_sub_agent_streams_out():
    streams, _ = rp.build_streams(three("a") + three("b", sub=True))
    both = rp.spend(streams)
    main = rp.spend(streams, lambda k: not k[1])
    assert both["calls_priced"] == 6 and main["calls_priced"] == 3
    assert rp.calibrate(streams, lambda k: not k[1])["calls_compared"] == 2
    assert rp.calibrate(streams)["calls_compared"] == 4
    assert main["observed_input_usd"] == pytest.approx(both["observed_input_usd"] / 2, abs=1e-6)


def test_an_unpriced_model_is_counted_and_never_averaged():
    streams, _ = rp.build_streams([{**r, "served": "claude-not-in-the-catalog-9"} for r in three("a")])
    e = rp.spend(streams)
    assert e["calls_priced"] == 0 and e["calls_unpriced"] == 3


def slow_sessions(n, base=0.0, prefix="s"):
    rows = []
    for i in range(n):
        rows += three("%s%d" % (prefix, i), gap=700, base=base + i * 50)
    return rows


POLICY = pk.Policy(min_calls=50, min_sessions=20)


def test_the_selector_over_history_can_only_say_fallback_but_the_estimate_can_say_more():
    rep = rp.analyze(slow_sessions(25), policy=POLICY)
    assert rep["weekly_checkpoints"] == 1
    assert rep["select_outcomes"] == {"as_sent:thin_metrics": 1}          # one arm was ever sent
    assert rep["recommend_outcomes"] == {"ttl_1h:estimated_better": 1}
    last = rep["last_checkpoint"]
    assert last["select"] == {"template": "as_sent", "policy": "fallback", "reason": "thin_metrics"}
    assert last["arms"]["observed:as_sent"]["sessions"] == 25
    assert last["arms"]["estimated:ttl_1h"]["eipr"] < last["arms"]["estimated:as_sent"]["eipr"]
    v = rep["whole_history_estimated_verdicts"]["ttl_1h"]
    assert v["kind"] == "better" and v["diff"] > 0


def test_a_checkpoint_never_sees_a_session_that_starts_after_it():
    week = 7 * 86400.0
    rep_rows = slow_sessions(25) + slow_sessions(25, base=week + 5000, prefix="late")
    streams, _ = rp.build_streams(rep_rows)
    cps, _w = rp.chronological(streams, POLICY)
    assert len(cps) == 2
    assert cps[0]["arms"]["estimated:as_sent"]["sessions"] == 25
    assert cps[1]["arms"]["estimated:as_sent"]["sessions"] == 50


def test_no_rows_and_a_store_with_no_segments_do_not_raise(tmp_path, capsys):
    rep = rp.analyze([], policy=POLICY)
    assert rep["population"]["calls"] == 0 and rep["last_checkpoint"] is None
    assert rp.main(["--events-dir", str(tmp_path), "--summary"]) == 0
    assert "packing replay (READ-ONLY): 0 calls" in capsys.readouterr().out


def test_the_summary_prints_counts_and_no_session_id(capsys):
    rows = slow_sessions(25, prefix="SECRET-SESSION-ID-")
    rep = rp.analyze(rows, policy=POLICY)
    rp._print_summary(rep)
    out = capsys.readouterr().out
    assert "calibration:" in out and "select (observed only)" in out
    assert "SECRET-SESSION-ID" not in out
    import json
    assert "SECRET-SESSION-ID" not in json.dumps(rep, default=str)
