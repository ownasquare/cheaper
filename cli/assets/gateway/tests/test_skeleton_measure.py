"""Known-answer tests for ``scripts/skeleton_measure.py``.

The script answers one question for the skeleton-reuse feasibility doc: how many calls carry a
large prompt and NO provider-reported cache usage, the only calls a breakpoint layer could add
anything to. A wrong number here would decide whether a layer gets built, so every expected value
below is counted BY HAND from the fixture, not copied from the script's output.

Fixture (min_tokens 1024, `tin` = in + cr + c5 + c1 + cu):
    S1  t1 in 2000                       uncached_large
        t2 in 2000                       uncached_large
        t3 in 100  cr 2000               cached
    S2  t1 in 500                        small (below the minimum: nothing can cache)
    S3  t1 in 10   cu 3000               cached by an unknown-TTL WRITE alone (no read)
    S4  t1 in 1024                       uncached_large (EXACTLY the minimum is not small)
    S5  t1..t3 in 1500 each              three uncached_large, one session
    X1  usrc "estimate"                  skipped: usage is not provider-reported
    X2  status 429                       skipped: not a 2xx
"""

from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import skeleton_measure as sm  # noqa: E402


def row(sess, ts, inn=0, cr=0, c5=0, c1=0, cu=0, usrc="body", status=200):
    return {"prov": "transcript", "harness": "claude-code", "sess": sess, "ts": ts, "in": inn,
            "cr": cr, "c5": c5, "c1": c1, "cu": cu, "usrc": usrc, "status": status}


FIXTURE = [
    row("S1", 1, inn=2000), row("S1", 2, inn=2000), row("S1", 3, inn=100, cr=2000),
    row("S2", 1, inn=500), row("S3", 1, inn=10, cu=3000), row("S4", 1, inn=1024),
    row("S5", 1, inn=1500), row("S5", 2, inn=1500), row("S5", 3, inn=1500),
    row("X1", 1, inn=9000, usrc="estimate"), row("X2", 1, inn=9000, status=429),
]
KEY = "transcript|claude-code"


def test_classify_boundaries_and_write_only_counts_as_cached():
    assert sm.classify(1023, 0, 0, 1024) == "small"
    assert sm.classify(1024, 0, 0, 1024) == "uncached_large"      # the minimum itself is large
    assert sm.classify(5000, 1, 0, 1024) == "cached"              # one read token is cache usage
    assert sm.classify(5000, 0, 1, 1024) == "cached"              # a write with no read too
    assert sm.classify(0, 0, 0, 1024) == "small"


def test_known_answer_totals():
    res = sm.measure(FIXTURE, 1024)
    g = res["groups"][KEY]
    assert len(res["groups"]) == 1                                # non-empty companion
    assert g["calls"] == 9                                        # 11 rows - 2 skipped
    assert (g["small_calls"], g["cached_calls"], g["uncached_large_calls"]) == (1, 2, 6)
    assert g["tin_total"] == 4000 + 2100 + 500 + 3010 + 1024 + 4500
    assert g["uncached_large_tin"] == 2000 + 2000 + 1024 + 4500
    assert g["cached_tin"] == 2100 + 3010
    assert g["uncached_large_call_share"] == round(6 / 9, 4)
    assert res["skipped"] == {"estimated_usage": 1, "non_2xx": 1}


def test_sessions_where_every_large_call_is_uncached():
    # S1 is mixed (its third call reads the cache) so it is out; S2 has no large call; S3 is
    # cached. S4 (1 large call) and S5 (3) qualify: 2 sessions, 2 first calls, 0 + 2 later calls.
    s = sm.measure(FIXTURE, 1024)["sessions_all_large_uncached"]
    assert s == {"sessions": 2, "first_calls": 2, "later_large_calls": 2}


def test_positive_control_the_threshold_moves_the_classes():
    huge = sm.measure(FIXTURE, 10**9)["groups"][KEY]
    assert huge["calls"] == 9 and huge["small_calls"] == 9        # everything is below it
    assert huge["uncached_large_calls"] == 0 and huge["cached_calls"] == 0
    tiny = sm.measure(FIXTURE, 1)["groups"][KEY]
    assert tiny["small_calls"] == 0 and tiny["uncached_large_calls"] == 7
    # 2100 is S1's third call exactly (in 100 + cr 2000): that call is NOT small, and it reads the
    # cache, so with this floor only the two cached calls clear it and no uncached call does.
    mid = sm.measure(FIXTURE, 2100)["groups"][KEY]
    assert (mid["small_calls"], mid["cached_calls"], mid["uncached_large_calls"]) == (7, 2, 0)
    top = sm.measure(FIXTURE, 4096)["groups"][KEY]               # the 4,096-token tier: all small
    assert top["small_calls"] == 9


def test_a_missing_class_reads_zero_not_none():
    only_cached = sm.measure([row("A", 1, inn=10, cr=5000)], 1024)["groups"][KEY]
    assert only_cached["small_calls"] == 0 and only_cached["uncached_large_calls"] == 0
    assert only_cached["uncached_large_call_share"] == 0.0


def test_the_output_names_no_session_or_text():
    flat = repr(sm.measure(FIXTURE, 1024))
    for s in ("S1", "S2", "S3", "S4", "S5"):
        assert "'%s'" % s not in flat


@pytest.mark.parametrize("bad", [None, {}, {"usrc": "body", "status": "x"}])
def test_junk_rows_do_not_raise(bad):
    rows = [bad] if isinstance(bad, dict) else []
    assert isinstance(sm.measure(rows, 1024), dict)
