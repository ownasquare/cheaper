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

import json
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
    # cached. S4 (1 large call) and S5 (3) qualify: 2 sessions and 0 + 2 calls after each one's first.
    s = sm.measure(FIXTURE, 1024)["sessions_all_large_uncached"]
    assert s == {"sessions": 2, "later_large_calls": 2}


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
    assert only_cached["small_tin"] == 0 and only_cached["uncached_large_tin"] == 0


def test_the_output_names_no_session_or_text():
    ids = ("sess-alpha-91x", "sess-bravo-72q")        # distinctive, so a leak cannot hide in a key
    rows = [row(ids[0], 1, inn=2000), row(ids[1], 1, inn=3000, cr=10)]
    flat = repr(sm.measure(rows, 1024))
    assert "uncached_large_calls" in flat              # non-empty companion: it printed something
    for s in ids:
        assert s not in flat


@pytest.mark.parametrize("bad", [{}, {"usrc": "body", "status": "x"}, {"usrc": "body", "in": "7"}])
def test_junk_rows_do_not_raise(bad):
    res = sm.measure([bad], 1024)
    if bad.get("usrc") != "body":
        assert res["groups"] == {} and res["skipped"] == {"estimated_usage": 1}
    else:
        assert res["groups"]["?|?"]["calls"] == 1


def test_since_drops_older_days_and_counts_them():
    old = dict(row("A", 1, inn=2000), pday="2026-01-05")
    new = dict(row("B", 1, inn=3000), pday="2026-08-15")
    undated = dict(row("C", 1, inn=4000), pday=None)
    both = sm.measure([old, new, undated], 1024)["groups"][KEY]
    assert both["calls"] == 3
    cut = sm.measure([old, new, undated], 1024, since="2026-08-01")
    assert cut["groups"][KEY]["calls"] == 1 and cut["groups"][KEY]["tin_total"] == 3000
    assert cut["skipped"] == {"before_since": 2}      # the old day and the undated row


def store_row(rid, inn=0, cr=0):
    return {"v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript", "usrc": "body",
            "sess": "sess-main-" + rid, "sessions": ["sess-main-" + rid], "ts": 1_786_000_000_000,
            "tzo": 0,
            "pday": "2026-08-15", "harness": "claude-code", "sub": False, "served": "claude-opus-4-5",
            "in": inn, "out": 5, "cr": cr, "c5": 0, "c1": 0, "cu": 0, "speed": None,
            "svc": "standard", "status": 200}


def test_main_reads_a_real_segment_and_surfaces_reader_loss(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    lines = [json.dumps(store_row("r1", inn=3000)), json.dumps(store_row("r2", cr=3000)),
             "{this is not json"]
    (d / "2026-08.testinst.cli.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = tmp_path / "out.json"
    assert sm.main(["--events-dir", str(d), "--json-out", str(out)]) == 0
    res = json.loads(out.read_text(encoding="utf-8"))
    g = res["groups"][KEY]
    assert (g["calls"], g["cached_calls"], g["uncached_large_calls"]) == (2, 1, 1)
    assert res["source"]["reader"]["bad"] == 1            # the bad line is counted, not dropped
    assert res["source"]["folded_rows"] == 2
    assert sm.main(["--events-dir", str(d), "--json-out", str(out), "--since", "2026-08-16"]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["groups"] == {}


def test_main_refuses_a_missing_events_directory(tmp_path, capsys):
    assert sm.main(["--events-dir", str(tmp_path / "nope")]) == 2
    cap = capsys.readouterr()
    assert "not found" in cap.err and str(tmp_path) not in cap.err + cap.out


def test_either_cache_write_ttl_alone_counts_as_cached():
    g = sm.measure([row("W", 1, inn=10, c5=3000), row("V", 1, inn=10, c1=3000)], 1024)["groups"][KEY]
    assert (g["cached_calls"], g["uncached_large_calls"], g["tin_total"]) == (2, 0, 6020)


def session_totals(rows):
    return sm.measure(rows, 1024)["sessions_all_large_uncached"]


def test_sessions_ignore_small_calls_and_keep_harnesses_apart():
    mixed = [row("M", 1, inn=100), row("M", 2, inn=2000), row("M", 3, inn=2000)]
    assert session_totals(mixed) == {"sessions": 1, "later_large_calls": 1}
    two = [row("H", 1, inn=2000), dict(row("H", 2, inn=2000), harness="codex")]
    assert session_totals(two) == {"sessions": 2, "later_large_calls": 0}


def test_rows_without_a_session_or_a_time_make_no_session():
    rows = [row("", 1, inn=2000), row("", 2, inn=2000), row("Z", 0, inn=2000)]
    assert session_totals(rows) == {"sessions": 0, "later_large_calls": 0}


@pytest.mark.parametrize("status,counted", [(0, True), (199, False), (200, True), (299, True),
                                            (300, False), (399, False), (500, False)])
def test_only_2xx_or_unknown_status_is_counted(status, counted):
    res = sm.measure([row("A", 1, inn=2000, status=status)], 1024)
    assert (res["groups"] != {}) is counted
    assert res["skipped"] == ({} if counted else {"non_2xx": 1})


def test_blank_usage_source_is_not_provider_reported():
    res = sm.measure([row("A", 1, inn=2000, usrc="")], 1024)
    assert res["groups"] == {} and res["skipped"] == {"estimated_usage": 1}


def test_since_keeps_its_own_day_and_drops_a_non_string_day():
    same = dict(row("A", 1, inn=2000), pday="2026-08-15")
    assert sm.measure([same], 1024, since="2026-08-15")["groups"][KEY]["calls"] == 1
    number = dict(row("B", 1, inn=2000), pday=20260815)
    assert sm.measure([number], 1024, since="2026-08-01")["skipped"] == {"before_since": 1}


def test_the_result_echoes_its_settings_and_default_floor():
    res = sm.measure(FIXTURE, 2000, since=None)
    assert (res["min_tokens"], res["since"], res["label"]) == (2000, None, sm.LABEL)
    assert sm.measure([], 5, since="2026-08-01")["since"] == "2026-08-01"
    assert sm.DEFAULT_MIN == 1024 and sm.measure(FIXTURE) == sm.measure(FIXTURE, 1024)


def test_main_passes_the_floor_prints_json_and_folds_duplicates(tmp_path, capsys):
    d = tmp_path / "events"
    d.mkdir()
    again = dict(store_row("r1", inn=3000), rev=2)
    lines = [json.dumps(x) for x in (store_row("r1", inn=3000), again, store_row("r2", cr=3000))]
    (d / "2026-08.testinst.cli.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert sm.main(["--events-dir", str(d), "--min-tokens", "5000"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["min_tokens"] == 5000 and res["groups"][KEY]["small_calls"] == 2
    assert (res["source"]["reader"]["rows"], res["source"]["folded_rows"]) == (3, 2)


def test_main_refuses_a_file_and_a_badly_formed_day(tmp_path, capsys):
    f = tmp_path / "plain.txt"
    f.write_text("x", encoding="utf-8")
    assert sm.main(["--events-dir", str(f)]) == 2
    assert sm.main(["--events-dir", str(tmp_path), "--since", "2026-8-1"]) == 2
    assert "YYYY-MM-DD" in capsys.readouterr().err

