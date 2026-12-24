"""Known-answer tests for ``scripts/prefix_share_analysis.py``.

The probe bounds how much cold-start write premium a cross-session lever could reach, so a wrong
number steers a build decision. Every expected value below is worked out BY HAND from the fixture.

Fixture (seconds from T0; M = claude-opus-4-5, M2 = claude-sonnet-4-5; "write" is c5):

    S1  t=0      first, cold (cr 0), write 5000                  no peer
    S2  t=100    first, cold, write 5000                          peer S1, 100 s: inside 5 min
    S3  t=401    first, cold, write 5000                          peer S2 at 301 s: past 5 min, inside 1 h
    S4  t=410    first, WARM (cr 4000)                            peer S3 at 9 s
    S5  t=10000  first, cold, write 5000, on M2                   no peer
    S6  t=10100  first, cold, write 5000, on M                    S5 is another model: no peer
    S7  t=20000  first, WARM (cr 4000), then sub-agent calls:
        t=20010  sub, cold, write 3000                            no earlier sub call
        t=20100  sub, cold, write 3000                            sibling at 90 s
        t=20105  sub, cold, write 3000                            sibling at 5 s
        t=20150  main thread, cold, write 3000                    not a sub-agent call
        t=20700  sub, cold, write 3000                            nearest sibling 595 s: past 5 min
    S8  t=30000  first, cr 999 (one under the warm line), write 2000    no peer
    S9  t=30100  first, cr 1000 (exactly the warm line)                  peer S8 at 100 s
    X   three rows that must not count: a codex row, an estimated-usage row, a 500.
"""

from __future__ import annotations

import datetime
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import pricing  # noqa: E402  (path added by conftest)
import prefix_share_analysis as psa  # noqa: E402
import traffic_analysis as ta  # noqa: E402

M, M2 = "claude-opus-4-5", "claude-sonnet-4-5"
DAY = "2026-08-15"
T0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)


def row(rid, sess, t, *, cr=0, c5=0, sub=False, served=M, harness="claude-code", usrc="body",
        status=200):
    return {"v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript", "usrc": usrc,
            "sess": sess, "sessions": [sess], "ts": T0 + int(t * 1000), "tzo": 0, "pday": DAY,
            "harness": harness, "sub": sub, "served": served, "in": 10, "out": 5, "cr": cr,
            "c5": c5, "c1": 0, "cu": 0, "speed": None, "svc": "standard", "status": status}


ROWS = [
    row("1", "S1", 0, c5=5000), row("2", "S2", 100, c5=5000), row("3", "S3", 401, c5=5000),
    row("4", "S4", 410, cr=4000), row("5", "S5", 10000, c5=5000, served=M2),
    row("6", "S6", 10100, c5=5000), row("7", "S7", 20000, cr=4000),
    row("8", "S7", 20010, c5=3000, sub=True), row("9", "S7", 20100, c5=3000, sub=True),
    row("10", "S7", 20105, c5=3000, sub=True), row("11", "S7", 20150, c5=3000),
    row("12", "S7", 20700, c5=3000, sub=True),
    row("13", "S8", 30000, cr=999, c5=2000), row("14", "S9", 30100, cr=1000),
    row("x1", "S1", 5, c5=5000, harness="codex"), row("x2", "S1", 6, c5=5000, usrc="estimated"),
    row("x3", "S1", 7, c5=5000, status=500),
]


@pytest.fixture(scope="module")
def result(tmp_path_factory):
    d = tmp_path_factory.mktemp("events")
    (d / "2026-08.testinst.cli.jsonl").write_text("".join(json.dumps(r) + "\n" for r in ROWS))
    r = psa.analyze(str(d), "2026-08-01")
    r["_ta_calls"] = ta.analyze(str(d), "2026-08-01")["population"]["calls"]
    return r


def prem(model, tokens):
    """Hand rate: (cache write - cache read) per token, from the catalog's own entry."""
    rt = pricing.rates_for(pricing.resolve_model(model, DAY), input_tokens=5010)
    return tokens * (rt["cacheWrite"] - rt["cacheRead"]) / 1e6


def test_the_population_is_the_one_traffic_analysis_counts(result):
    p = result["population"]
    assert p["calls"] == 14 == result["_ta_calls"]          # the three X rows are excluded
    assert p["sessions"] == 9 and p["sub_agent_calls"] == 4 and p["unpriced_calls"] == 0


def test_warm_first_calls_and_the_shared_head_estimate(result):
    h = result["shared_head_estimate"]
    assert (h["first_calls"], h["warm_first_calls"]) == (9, 3)      # S4, S7 and S9 (cr == 1000)
    assert h["warm_first_share"] == round(3 / 9, 4)
    assert h["tokens"] == 4000                                       # median of 1000, 4000, 4000


def test_the_control_splits_first_calls_by_a_live_peer(result):
    c = result["control_first_call_warm_rate_by_live_peer"]
    assert c["peer_within_5m"] == {"first_calls": 3, "warm": 2, "warm_share": round(2 / 3, 4)}
    assert c["peer_5m_to_1h_only"] == {"first_calls": 1, "warm": 0, "warm_share": 0.0}
    assert c["no_peer_within_1h"] == {"first_calls": 5, "warm": 1, "warm_share": 0.2}


def test_a_cold_first_call_counts_only_with_a_peer_session_on_the_same_model(result):
    a = result["A_cold_first_calls"]
    assert (a["all"]["calls"], a["all"]["write_tokens"]) == (6, 27000)   # S1,S2,S3,S5,S6,S8
    w5 = a["with_peer_session_within_5m"]
    assert (w5["calls"], w5["write_tokens"]) == (1, 5000)                # S2 only: S3 is 301 s on
    w1 = a["with_peer_session_within_1h"]
    assert (w1["calls"], w1["write_tokens"]) == (2, 10000)               # S2 and S3
    none = a["no_peer_session_within_1h"]
    assert (none["calls"], none["write_tokens"]) == (4, 17000)           # S1, S5, S6 (M2 peer), S8
    assert w5["premium_ceiling_usd"] == pytest.approx(prem(M, 5000), abs=1e-4)
    assert w5["premium_head_only_usd"] == pytest.approx(prem(M, 4000), abs=1e-4)   # head = 4000
    assert w5["premium_head_only_usd"] < w5["premium_ceiling_usd"]


def test_sub_agent_siblings_and_the_gap_bins(result):
    b = result["B_cold_sub_agent_calls"]
    assert (b["all"]["calls"], b["all"]["write_tokens"]) == (4, 12000)
    sib = b["with_sibling_sub_agent_call_within_5m"]
    assert (sib["calls"], sib["write_tokens"]) == (2, 6000)            # the 90 s and the 5 s call
    assert sib["premium_ceiling_usd"] == pytest.approx(prem(M, 6000), abs=1e-4)
    assert b["gap_to_nearest_sibling_s"] == {"<=2s": 0, "2-10s": 1, "10-60s": 0, "60-300s": 1}


def test_the_shares_are_the_premium_over_total_spend(result):
    total = result["population"]["total_spend_usd"]
    blk = result["A_cold_first_calls"]["all"]
    assert total > 0 and blk["ceiling_share_of_total_spend"] == pytest.approx(
        blk["premium_ceiling_usd"] / total, abs=1e-4)


def test_the_probe_prints_no_session_id_and_never_writes(tmp_path, capsys):
    d = tmp_path / "events"
    d.mkdir()
    f = d / "2026-08.testinst.cli.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in ROWS))
    before = f.read_bytes()
    assert psa.main(["--events-dir", str(d), "--since", "2026-08-01", "--summary"]) == 0
    out = capsys.readouterr().out
    assert "calls 14 in 9 sessions" in out and f.read_bytes() == before
    assert not any(s in out for s in ("S1", "S7", "rid:"))
