"""Known-answer tests for ``scripts/prune_ceiling.py``.

The script steers a build decision (whether history pruning is worth wiring), so every expected
value is derived BY HAND from a five-call fixture and the catalog's own per-token rates, not read
back from the script. Prompt sizes are tin = in + cr + c5 + c1, and the session's head is the first
call's tin (10,000):

    A  t=0       tin 10000  (c1 9900)               first call: wrote a 1-hour entry
    B  t=60      tin 12000  (cr 10000, c1 1900)     warm
    C  t=4060    tin 20000  (c1 19900, cr 0)        gap 4000 s > 3600 s: COLD, and really cold
    D  t=4120    tin 21000  (cr 20000, c1 900)      warm, after a cold call
    E  t=8120    tin 30000  (cr 25000, c1 4900)     gap 4000 s: COLD by the clock, cache ALIVE
    S  t=100     a sub-agent call: in the spend, never in the main-thread chain
    X  a codex row: excluded and counted
"""

import collections
import datetime
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import pricing  # noqa: E402  (path added by conftest)
import prune_ceiling as pc  # noqa: E402
import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

MODEL, DAY, SESS = "claude-opus-4-5", "2026-08-15", "sess-secret-ceiling-42"
T0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)


def row(rid, dt_s, *, inn, cr, c5=0, c1=0, out, sub=False, harness="claude-code", usrc="body"):
    return {"v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript", "usrc": usrc,
            "sess": SESS, "sessions": [SESS], "ts": T0 + int(dt_s * 1000), "tzo": 0, "pday": DAY,
            "harness": harness, "sub": sub, "served": MODEL, "in": inn, "out": out, "cr": cr, "c5": c5,
            "c1": c1, "cu": 0, "speed": None, "svc": "standard", "status": 200}


ROWS = [
    row("a", 0, inn=100, cr=0, c1=9900, out=50),
    row("b", 60, inn=100, cr=10000, c1=1900, out=50),
    row("s", 100, inn=10, cr=5000, out=5, sub=True),
    row("c", 4060, inn=100, cr=0, c1=19900, out=50),
    row("d", 4120, inn=100, cr=20000, c1=900, out=50),
    row("e", 8120, inn=100, cr=25000, c1=4900, out=50),
    row("x", 9000, inn=500, cr=0, out=5, harness="codex", usrc="estimate"),
]


@pytest.fixture()
def events(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    (d / "2026-08.testinst.cli.jsonl").write_bytes("".join(json.dumps(r) + "\n" for r in ROWS).encode())
    return d


def rates():
    e = pricing.resolve_model(MODEL, DAY)
    assert e and e.get("cacheRead") and e.get("cacheWrite1h")
    assert not e.get("longContext") or e["longContext"]["over"] > 40000
    return e["cacheRead"] / 1e6, e["cacheWrite1h"] / 1e6, e


def build(events):
    stats = {"segments": 0, "rows": 0, "bad": 0, "partial_tail": 0, "future_schema": 0, "unreadable": 0, "corrupt": 0}
    folded = store.fold(ta._iter_rows(str(events), stats))
    excluded = collections.Counter()
    recs = pc.build_recs(folded["rows"], None, excluded)
    return recs, excluded, pc.annotate(recs)


def test_the_population_and_the_clock_cold_calls_are_found_by_hand(events):
    recs, excluded, by = build(events)
    assert dict(excluded) == {"other_harness": 1} and len(recs) == 6
    chain = list(by.values())
    assert len(chain) == 1 and [c.tin for c in chain[0]] == [10000, 12000, 20000, 21000, 30000]
    assert [c.cold for c in chain[0]] == [False, False, True, False, True]
    assert [c.gap for c in chain[0]] == [None, 60.0, 4000.0, 60.0, 4000.0]
    # B..E: alive means the provider read more than the head plus a tenth of the history
    assert [pc._alive(c) for c in chain[0][1:]] == [False, False, True, True]


def test_the_full_history_model_is_the_hand_computed_one(events):
    read, w1h, _ = rates()
    recs, _, by = build(events)
    got = pc.model_savings(by, fractions=(0.5,))[0.5]
    # C: removed = 0.5 * (20000 - 10000) = 5000 at the 1-hour write rate; D: the same 5000 at the read rate;
    # E: alive, removed 10000 of a 20000 history: read history 15000 -> 15000*read - (15000 - 10000)*write
    assert got["write_side_usd"] == pytest.approx(5000 * w1h, rel=1e-9)
    assert got["read_side_usd"] == pytest.approx(5000 * read, rel=1e-9)
    assert got["false_cold_usd"] == pytest.approx(15000 * read - 5000 * w1h, rel=1e-9)
    assert got["removed_tokens"] == 5000 + 5000 + 10000
    assert (got["true_cold_calls_pruned"], got["false_cold_calls"]) == (1, 1)


def test_the_beyond_clearing_model_only_touches_what_the_assistant_wrote(events):
    read, w1h, _ = rates()
    recs, _, by = build(events)
    got = pc.model_savings(by, fractions=(0.5,), base_kind="beyond_trim")[0.5]
    # outputs so far: before C 50+50 = 100 -> remove 50; D carries 50; before E 200 -> remove 100 of 15000 read
    assert got["write_side_usd"] == pytest.approx(50 * w1h, rel=1e-9)
    assert got["read_side_usd"] == pytest.approx(50 * read, rel=1e-9)
    assert got["false_cold_usd"] == pytest.approx(15000 * read - 14900 * w1h, rel=1e-9)
    assert got["false_cold_usd"] < 0


def test_the_summary_counts_the_pool_and_the_alive_cache_by_gap_band(events):
    r = pc.analyze(str(events))
    pool = r["pool"]
    assert pool["cold_calls"] == 2 and pool["cold_share_of_later_calls"] == 0.5
    assert r["population"]["calls"] == 6 and r["population"]["main_thread_later_calls"] == 4
    assert r["source"]["excluded"] == {"other_harness": 1}
    miss = r["cold_gap_versus_provider_miss"]
    assert miss["later_calls_gap_cold"] == {"calls": 2, "provider_reported_miss": 0.5}     # C missed, E did not
    assert miss["later_calls_gap_warm"] == {"calls": 2, "provider_reported_miss": 0.0}
    band = r["history_cache_alive_by_gap_band"]["3600-7200s"]
    assert band["calls"] == 2 and band["history_cache_alive"] == 0.5 and band["session_had_written_1h"] == 1.0
    assert r["history_cache_alive_by_gap_band"]["300-1800s"]["calls"] == 0
    assert pool["warm_calls_after_a_cold_call_in_their_session"] == 1                       # D


def test_the_report_prints_no_session_id_and_the_summary_names_the_false_cold_charge(events):
    r = pc.analyze(str(events))
    assert SESS not in json.dumps(r) and SESS not in pc.render_summary(r)
    assert "false-cold charge" in pc.render_summary(r)
    assert set(r["sensitivity_to_removable_share_f"]) == {"full_history", "beyond_provider_clearing"}


def test_a_session_that_never_wrote_a_one_hour_entry_is_cold_after_five_minutes(tmp_path):
    d = tmp_path / "ev"
    d.mkdir()
    rows = [row("a", 0, inn=100, cr=0, c5=9900, out=5), row("b", 400, inn=100, cr=0, c5=11900, out=5)]
    (d / "2026-08.testinst.cli.jsonl").write_bytes("".join(json.dumps(r) + "\n" for r in rows).encode())
    recs, _, by = build(d)
    assert [c.cold for c in next(iter(by.values()))] == [False, True]
