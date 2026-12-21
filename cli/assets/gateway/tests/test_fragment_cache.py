"""Known-answer tests for ``scripts/fragment_head_size.py``, the measurement behind the `fragment_cache` boundary.

There is no ``fragment_cache.py``. Step zero (docs/infra-savings/2026-12-21-fragment-set-fragment-cache.md) found that a
fragment replaced by a reference and expanded locally before the provider call puts the same bytes on the wire, so it
avoids no billed token, and that the breakpoint half of the idea is shipped as ``hoist`` and ``delta_context`` (pinned by
``test_hoist.py::test_a_repeated_head_is_marked_at_its_last_block_and_nothing_else_moves``,
``test_delta_context.py::test_head_blocks_are_part_of_the_stable_prefix`` and
``test_hoist.py::test_a_client_that_caches_gets_no_marker_from_either_layer``). What is left to test is the number the
decision rests on, so this file holds the tests of the script that produces it.

Every expected value is computed BY HAND from the fixture below, with round per-token prices so the arithmetic can be
followed (fresh 5, read 0.5, 5-minute write 6.25, 1-hour write 10, output 25 dollars per million tokens).

    S1  A1 first call, reads a shared head of 30,000      A2 reads 30,500
        A3 sub-agent, reads nothing, 10 s after A2 (a full miss within 5 minutes)
        A4 reads nothing, 320 s after A3 (a full miss, but past the 5-minute lifetime)
    S2  B1 first call, reads 50,000                       B2 reads 50,000, writes 2,000 at the 1-hour rate
    S3  C1 first call, reads 500 (under the 1,000 floor, so no shared head)
"""

from __future__ import annotations

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import fragment_head_size as fh  # noqa: E402
import traffic_analysis as ta  # noqa: E402

MODEL = "claude-opus-4-5"
BASE_MS = 1_000_000_000


def mk(sess, t_s, *, inn=10, cr=0, w5=0, w1=0, out=10, sub=False, priced=True):
    c = ta.Call()
    c.sess, c.ts, c.id = sess, BASE_MS + int(t_s * 1000), "%s@%s" % (sess, t_s)
    c.month, c.sub, c.served = "2026-08", sub, MODEL
    c.inn, c.cr, c.w5, c.w1, c.out = inn, cr, w5, w1, out
    c.tin = inn + cr + w5 + w1
    c.cost = (inn * 5e-6, cr * 0.5e-6, w5 * 6.25e-6 + w1 * 10e-6, out * 25e-6, 0.0) if priced else None
    return c


def measured(calls):
    ta._annotate(calls)
    return fh.measure(calls)


def fixture():
    return [
        mk("S1", 0, inn=100, cr=30000, w5=500), mk("S1", 10, inn=50, cr=30500, w5=1000),
        mk("S1", 20, w5=100000, sub=True), mk("S1", 340, w5=120000),
        mk("S2", 1000, inn=100, cr=50000), mk("S2", 1010, inn=100, cr=50000, w1=2000),
        mk("S3", 2000, cr=500, w5=20000),
    ]


def test_the_head_is_the_median_of_what_first_calls_read_from_a_shared_cache():
    h = measured(fixture())["head"]
    # C1 read 500, under the 1,000 floor, so only A1 (30,000) and B1 (50,000) count: median 40,000.
    assert (h["tokens_median"], h["tokens_p10"], h["tokens_p90"]) == (40000, 30000, 50000)
    # Prompt sizes: 30,600 + 31,550 + 100,010 + 120,010 + 50,100 + 52,100 + 20,510 = 404,880 over 7 calls.
    assert h["mean_prompt_tokens"] == 57840 and h["share_of_mean_prompt"] == 0.6916
    assert h["later_calls_reading_at_least_1000"] == 2          # A2 and B2; A3 and A4 read nothing


def test_a_full_miss_is_a_later_call_that_read_nothing_and_only_one_within_five_minutes_counts_for_the_ceiling():
    r = measured(fixture())
    assert r["sessions"] == 3 and r["later_calls"] == 4 and r["first_calls_reading_a_shared_head"] == 2
    m = r["full_miss"]
    assert m["calls"] == 2 and m["share_of_later_calls"] == 0.5     # A3 and A4 of A2, A3, A4, B2
    assert m["within_5_min_of_previous_call"] == 1                  # A3 (10 s), not A4 (320 s)
    assert m["sub_agent_calls"] == 1
    assert m["write_tokens"] == 220000                              # 100,000 + 120,000
    assert m["write_tokens_all_calls"] == 243500                    # + 500 + 1,000 + 2,000 + 20,000


def test_the_dollar_ceilings_follow_from_the_fixtures_own_prices():
    c = measured(fixture())["ceiling"]
    # Spend, dollars: A1 .018875  A2 .022  A3 .6253  A4 .7503  B1 .02575  B2 .04575  C1 .12555 = 1.613525.
    # Head read at the read rate, each call capped at the 40,000-token head: A1 .015  A2 .01525  B1 .02  B2 .02
    # C1 .00025 = .0705, so .0705 / 1.613525 = .04369.
    assert c["head_read_share_of_total_spend"] == 0.0437
    # Write price 1.529375 / 243,500 tokens = 6.2808e-6 per token; read price 0.5e-6. One in-lifetime miss
    # (A3) x 40,000 head x (6.2808e-6 - 0.5e-6) = .23123, over 1.613525 = .14331.
    assert c["head_rewrite_premium_share_of_total_spend_within_5_min"] == pytest.approx(0.14331, abs=2e-5)
    assert c["write_to_read_price_ratio_population_mean"] == pytest.approx(12.56, abs=0.01)


def test_the_boundaries_are_inclusive_where_the_analyzer_says_so():
    calls = [mk("P", 0, cr=1000), mk("P", 10, cr=1000),            # exactly 1,000 is a shared head, and not a miss
             mk("Q", 0, cr=999), mk("Q", 10, cr=999),              # 999 is neither
             mk("R", 0, cr=2000), mk("R", 300, cr=0),              # a miss exactly 300 s on is within the lifetime
             mk("T", 0, cr=2000), mk("T", 301, cr=0)]              # 301 s is not
    r = measured(calls)
    assert r["first_calls_reading_a_shared_head"] == 3             # P, R, T
    assert r["head"]["tokens_median"] == 2000                      # of 1,000, 2,000, 2,000; their mean would be 1,667
    assert r["full_miss"]["calls"] == 3                          # Q's later call, R's and T's
    assert r["full_miss"]["within_5_min_of_previous_call"] == 2    # Q's (10 s) and R's (300 s)


def test_nothing_to_measure_returns_empty_sections_instead_of_failing():
    assert measured([])["head"] is None
    assert measured([mk("A", 0, cr=0, w5=5000)])["ceiling"] is None             # no first call read a shared head
    only_unpriced = [mk("A", 0, cr=5000, priced=False), mk("A", 10, cr=5000, priced=False)]
    r = measured(only_unpriced)
    assert r["full_miss"] is None and r["sessions"] == 1


def ledger_row(rid, sess, dt_s, *, inn, cr, c5=0, out=10, sub=False, rev=1):
    import datetime
    t0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
    return {"v": 1, "id": "rid:" + rid, "rev": rev, "w": "cli", "prov": "transcript", "usrc": "body", "sess": sess,
            "sessions": [sess], "ts": t0 + int(dt_s * 1000), "tzo": 0, "pday": "2026-08-15", "harness": "claude-code",
            "sub": sub, "served": MODEL, "in": inn, "out": out, "cr": cr, "c5": c5, "c1": 0, "cu": 0,
            "speed": None, "svc": "standard", "status": 200}


def test_the_command_folds_a_ledger_and_prints_counts_only(tmp_path, capsys):
    rows = [ledger_row("a1", "sess-alpha-91x", 0, inn=100, cr=30000, c5=500),
            ledger_row("a2", "sess-alpha-91x", 10, inn=50, cr=30500, c5=1000),
            ledger_row("a3", "sess-alpha-91x", 20, inn=10, cr=0, c5=100000, sub=True, out=40),
            ledger_row("a3", "sess-alpha-91x", 20, inn=10, cr=0, c5=100000, sub=True, out=50, rev=2),
            ledger_row("b1", "sess-bravo-72q", 1000, inn=100, cr=50000),
            ledger_row("b2", "sess-bravo-72q", 1010, inn=100, cr=50000)]
    d = tmp_path / "events"
    d.mkdir()
    (d / "2026-08.testinst.cli.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert fh.main(["--events-dir", str(d)]) == 0
    text = capsys.readouterr().out
    r = json.loads(text)
    # Six log lines, one restated: five calls. A restated row counted twice would make it six.
    assert (r["calls"], r["sessions"], r["later_calls"]) == (5, 2, 3)
    assert r["head"]["tokens_median"] == 40000
    assert (r["full_miss"]["calls"], r["full_miss"]["within_5_min_of_previous_call"],
            r["full_miss"]["sub_agent_calls"], r["full_miss"]["write_tokens"]) == (1, 1, 1, 100000)
    assert 0 < r["ceiling"]["head_read_share_of_total_spend"] < 1
    assert "sess-" not in text and "rid:" not in text and str(tmp_path) not in text
    assert fh.main(["--events-dir", str(d), "--since", "2026-09-01"]) == 0
    assert json.loads(capsys.readouterr().out)["calls"] == 0
