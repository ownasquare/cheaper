"""Known-answer tests for ``scripts/traffic_analysis.py``.

The analyzer exists to answer three questions about real traffic before any cache,
retrieval or index layer is built (see ``docs/infra-savings``). A wrong number here
steers a build decision, so every expected value below is computed BY HAND from the
fixture, not copied from the analyzer's own output.

The fixture is built so each rule has a call that would break it:

    A1..A5   one session. A3 is written twice (rev 1 then rev 2): the fold must keep one
             call with the restated output, or calls and output double-count. A4 follows
             a 400 s gap (past the 5-minute cache lifetime). A5 has cr EXACTLY 1000, the
             boundary of ">= 1000", and the same prompt size as A2 (a within-session
             exact-duplicate candidate).
    B1..B3   a second session. B2 is a sub-agent call with cr 900 and a prompt under the
             duplicate floor. B3 carries its cache write in ``cu`` (unknown TTL).
    C1       a third session whose prompt size equals A1's (a cross-session candidate)
             and whose FIRST call already reads a cached prefix.
    X1       a codex row. Its usage is estimated, so it must be excluded and counted.

Dollars are checked two independent ways: from the catalog entry's own per-token rates,
and against ``pricing.cost_of_model``, the function the product prices with.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import pricing  # noqa: E402  (path added by conftest)
import store  # noqa: E402
import traffic_analysis as ta  # noqa: E402

MODEL = "claude-opus-4-5"
DAY = "2026-08-15"
T0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0,
                           tzinfo=datetime.timezone.utc).timestamp() * 1000)

# Session ids are deliberately distinctive so the privacy test can grep for them.
S1, S2, S3, S4 = "sess-alpha-91x", "sess-bravo-72q", "sess-charlie-55z", "sess-delta-08k"


def row(rid, sess, dt_s, *, inn, cr, c5=0, c1=0, cu=0, out, sub=False, rev=1,
        harness="claude-code", usrc="body", served=MODEL):
    return {
        "v": 1, "id": "rid:" + rid, "rev": rev, "w": "cli", "prov": "transcript",
        "usrc": usrc, "sess": sess, "sessions": [sess], "ts": T0 + int(dt_s * 1000),
        "tzo": 0, "pday": DAY, "harness": harness, "sub": sub, "served": served,
        "in": inn, "out": out, "cr": cr, "c5": c5, "c1": c1, "cu": cu,
        "speed": None, "svc": "standard", "status": 200,
    }


def write_events(directory, rows, extra_lines=(), tail=None):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "2026-08.testinst.cli.jsonl"
    text = "".join(json.dumps(r) + "\n" for r in rows)
    text += "".join(line + "\n" for line in extra_lines)
    if tail is not None:
        text += tail                      # NO trailing newline: a partial last record
    path.write_bytes(text.encode("utf-8"))
    return path


# (in, cr, write-5m incl. cu, write-1h, out) per population call, in a fixed order.
CALLS = {
    "A1": (100, 0, 4000, 1000, 200),
    "A2": (50, 5000, 200, 0, 100),
    "A3": (20, 5200, 100, 0, 50),        # rev 2 values
    "A4": (30, 0, 5400, 0, 40),
    "A5": (4250, 1000, 0, 0, 10),
    "B1": (200, 0, 3000, 0, 20),
    "B2": (10, 900, 0, 0, 5),
    "B3": (5, 3000, 50, 0, 5),
    "C1": (3100, 2000, 0, 0, 30),
}


def fixture_rows():
    return [
        row("a1", S1, 0, inn=100, cr=0, c5=4000, c1=1000, out=200),
        row("a2", S1, 60, inn=50, cr=5000, c5=200, out=100),
        row("a3", S1, 120, inn=20, cr=5200, c5=100, out=40, rev=1),
        row("a3", S1, 120, inn=20, cr=5200, c5=100, out=50, rev=2),
        row("a4", S1, 520, inn=30, cr=0, c5=5400, out=40),
        row("a5", S1, 620, inn=4250, cr=1000, out=10),
        row("b1", S2, 1000, inn=200, cr=0, c5=3000, out=20),
        row("b2", S2, 1010, inn=10, cr=900, out=5, sub=True),
        row("b3", S2, 1100, inn=5, cr=3000, cu=50, out=5),
        row("c1", S3, 2000, inn=3100, cr=2000, out=30),
        row("x1", S4, 3000, inn=500, cr=0, out=50, harness="codex", usrc="estimate"),
    ]


@pytest.fixture()
def events(tmp_path):
    d = tmp_path / "events"
    write_events(d, fixture_rows(),
                 extra_lines=("this line is not json", "{not json either}"),
                 tail='{"v":1,"id":"rid:partial"')
    return d


@pytest.fixture()
def result(events):
    return ta.analyze(str(events))


def entry():
    e = pricing.resolve_model(MODEL, DAY)
    assert e is not None, "fixture model must be priceable on the fixture day"
    for k in ("in", "out", "cacheRead", "cacheWrite", "cacheWrite1h"):
        assert e.get(k) is not None, "fixture model needs an explicit %s rate" % k
    assert not e.get("longContext") or e["longContext"]["over"] > 10000
    return e


def cost_parts(c):
    e = entry()
    inn, cr, w5, w1, out = c
    return {
        "fresh": inn * e["in"] / 1e6,
        "read": cr * e["cacheRead"] / 1e6,
        "write": (w5 * e["cacheWrite"] + w1 * e["cacheWrite1h"]) / 1e6,
        "out": out * e["out"] / 1e6,
        "exposure": cr * (e["cacheWrite"] - e["cacheRead"]) / 1e6,
    }


# ---------------------------------------------------------------------------
# the fold: calls, not log lines
# ---------------------------------------------------------------------------

def test_fold_counts_calls_not_log_lines(result):
    src = result["source"]
    assert src["raw_log_lines_read"] == 11            # 11 well-formed lines
    assert src["fold"]["input"] == 11
    assert src["folded_rows"] == 10                   # A3 rev 1 + rev 2 -> one row
    assert result["population"]["calls"] == 9         # minus the codex row
    # The restated output (50, not 40) is the one that counts: 460 / 9 calls.
    assert result["q2_repeated_input"]["mean_output_tokens_per_call"] == round(460 / 9)


def test_a_weak_key_restatement_does_not_crash_the_fold(tmp_path):
    """``store.fold`` used to index ``m["source_mask"]``, which a restated weak-key row
    lacks, and raised KeyError where its JS twin (``undefined & n`` is 0) did not. It now
    reads an absent mask as 0 (docs/parity-gates/2026-12-21-weak-key-restatement-fold.md).
    The analyzer used to PRE-SET ``source_mask`` to dodge that; it no longer does, so this
    test drives the product fold's own restatement path through the analyzer. Only a
    ``wk:`` id reaches that line (a ``rid:`` short-circuits on ``is_strong_key``)."""
    d = tmp_path / "wk"
    first = row("w", S1, 0, inn=10, cr=0, c5=2000, out=10, rev=1)
    second = row("w", S1, 0, inn=10, cr=0, c5=2000, out=12, rev=2)
    first["id"] = second["id"] = "wk:weakkey"
    write_events(d, [first, second])
    r = ta.analyze(str(d))
    assert r["source"]["folded_rows"] == 1
    assert r["population"]["calls"] == 1
    assert r["q2_repeated_input"]["mean_output_tokens_per_call"] == 12   # the restated rev


def test_field_conflicts_are_reported_as_a_lower_bound_over_the_fields_read(tmp_path):
    """The analyzer keeps only the fields it reads, and a field it drops cannot conflict.
    The product's fold over the full rows counts BOTH pairs below; the analyzer can see
    only the first. Printed as plain ``field_conflicts`` that read as the total, and an
    earlier report quoted it as one (88 where the product's fold says 442)."""
    d = tmp_path / "conf"
    kept_1 = row("c1", S1, 0, inn=10, cr=0, c5=2000, out=10)
    kept_2 = dict(kept_1, svc="priority")        # same id and rev; a field the tool KEEPS differs
    drop_1 = dict(row("c2", S1, 60, inn=10, cr=0, c5=2000, out=10), ctier="haiku")
    drop_2 = dict(drop_1, ctier="opus")          # only a field the tool DROPS differs
    write_events(d, [kept_1, kept_2, drop_1, drop_2])
    fold = ta.analyze(str(d))["source"]["fold"]
    assert "field_conflicts" not in fold, "the unqualified name read as the total"
    assert fold["field_conflicts_in_fields_read"] == 1
    full = store.fold([dict(r) for r in (kept_1, kept_2, drop_1, drop_2)])
    assert full["stats"]["field_conflicts"] == 2     # the product's own count sees both


def test_unreadable_lines_are_counted_never_dropped_silently(result):
    rs = result["source"]["read_stats"]
    assert rs["bad"] == 2
    assert rs["partial_tail"] == 1
    assert rs["segments"] == 1
    assert rs["unreadable"] == 0 and rs["corrupt"] == 0


def test_exclusions_are_named(result):
    assert result["population"]["excluded"] == {"other_harness": 1}
    assert result["population"]["calls_in_session_order"] == 9
    assert result["population"]["window"] == {"first": "2026-08", "last": "2026-08"}


# ---------------------------------------------------------------------------
# Q1: provider-reported prefix sharing
# ---------------------------------------------------------------------------

def test_q1_prefix_sharing_known_answer(result):
    q1 = result["q1_prefix_sharing"]
    assert q1["threshold_tokens"] == 1000
    # later calls: A2 A3 A4 A5 B2 B3. cr >= 1000: A2 A3 A5(=1000) B3. Not: A4 (0), B2 (900).
    assert q1["calls_with_earlier_call_in_session"] == {
        "calls": 6, "cache_read_ge_1000": 4, "share": round(4 / 6, 4)}
    # within 5 min of the previous call: A2 A3 A5 B2 B3 (4 hit). Over 5 min: A4 only (0).
    assert q1["gap_within_5m_of_previous_call"] == {
        "calls": 5, "cache_read_ge_1000": 4, "share": 0.8}
    assert q1["gap_over_5m_of_previous_call"] == {
        "calls": 1, "cache_read_ge_1000": 0, "share": 0.0}
    assert q1["main_thread_later_calls"]["calls"] == 5
    assert q1["main_thread_later_calls"]["cache_read_ge_1000"] == 4
    assert q1["sub_agent_later_calls"] == {
        "calls": 1, "cache_read_ge_1000": 0, "share": 0.0}
    # first calls: A1 B1 C1. Only C1 already reads a cached prefix.
    assert q1["first_call_of_session"] == {
        "calls": 3, "cache_read_ge_1000": 1, "share": round(1 / 3, 4)}


# ---------------------------------------------------------------------------
# Q2: repeated-input share, in tokens and in catalog dollars
# ---------------------------------------------------------------------------

def test_q2_token_shares_known_answer(result):
    q2 = result["q2_repeated_input"]
    # sums: in 7765, cr 17100, write 12750 (5m, incl. B3's cu 50) + 1000 (1h), tin 38615.
    assert q2["input_tokens"] == 38615
    assert q2["token_share"] == {
        "cache_read": round(17100 / 38615, 4),
        "fresh": round(7765 / 38615, 4),
        "cache_write": round(13750 / 38615, 4),
    }
    assert q2["mean_input_tokens_per_call"] == round(38615 / 9)


def test_q2_dollar_decomposition_matches_the_catalog_two_ways(result):
    q2 = result["q2_repeated_input"]
    parts = {k: 0.0 for k in ("fresh", "read", "write", "out", "exposure")}
    product_total = 0.0
    for c in CALLS.values():
        for k, v in cost_parts(c).items():
            parts[k] += v
        inn, cr, w5, w1, out = c
        product_total += pricing.cost_of_model(
            MODEL, in_tok=inn, out_tok=out, cache_read=cr, cache_create_5m=w5,
            cache_create_1h=w1, at=DAY)
    got = q2["spend_usd"]
    for k in ("fresh", "read", "write", "out", "exposure"):
        assert got[k] == pytest.approx(parts[k], abs=2e-6), k
    # components sum to the product's own price for the same calls
    assert q2["spend_total_usd"] == pytest.approx(product_total, abs=2e-6)
    assert q2["spend_total_usd"] == pytest.approx(
        parts["fresh"] + parts["read"] + parts["write"] + parts["out"], abs=2e-6)
    inp = parts["fresh"] + parts["read"] + parts["write"]
    assert q2["input_spend_share"]["cache_read"] == pytest.approx(parts["read"] / inp, abs=1e-4)
    assert q2["rewrite_exposure_share_of_spend"] == pytest.approx(
        parts["exposure"] / (inp + parts["out"]), abs=1e-4)
    assert q2["priced_calls"] == 9
    assert result["population"]["unpriced_calls"] == 0


def test_an_unpriceable_model_is_counted_and_kept_out_of_the_dollars(tmp_path):
    d = tmp_path / "e"
    write_events(d, [
        row("p1", S1, 0, inn=100, cr=0, c5=900, out=10),
        row("u1", S1, 10, inn=100, cr=900, out=10, served="no-such-model-xyz"),
    ])
    r = ta.analyze(str(d))
    assert r["population"]["calls"] == 2
    assert r["population"]["unpriced_calls"] == 1
    assert r["q2_repeated_input"]["priced_calls"] == 1
    # tokens still count both; dollars cover only the priced call
    assert r["q2_repeated_input"]["input_tokens"] == 100 + 900 + 100 + 900
    only = cost_parts((100, 0, 900, 0, 10))
    assert r["q2_repeated_input"]["spend_total_usd"] == pytest.approx(
        only["fresh"] + only["write"] + only["out"], abs=2e-6)


# ---------------------------------------------------------------------------
# exact-duplicate upper bound (the layer-one gate)
# ---------------------------------------------------------------------------

def test_exact_duplicate_upper_bounds_known_answer(result):
    d = result["exact_duplicate_upper_bound"]
    # within a session: A5 repeats A2's prompt size (5250). B2 (910) is under the floor.
    assert d["within_session"]["candidate_calls"] == 1
    assert d["within_session"]["rate"] == round(1 / 9, 4)
    # across sessions, in time order: A5 (= A2) and C1 (= A1, 5100).
    assert d["across_sessions"]["candidate_calls"] == 2
    assert d["across_sessions"]["rate"] == round(2 / 9, 4)
    total = sum(sum(v for k, v in cost_parts(c).items() if k != "exposure")
                for c in CALLS.values())
    a5 = sum(v for k, v in cost_parts(CALLS["A5"]).items() if k != "exposure")
    assert d["within_session"]["spend_share"] == pytest.approx(a5 / total, abs=1e-4)
    # B2 (910 tokens) is under the floor, so it can never be flagged; the CEILING adds it
    # to both scopes as a worst case, in calls and in spend.
    assert d["below_floor"]["calls"] == 1
    assert d["below_floor"]["rate"] == round(1 / 9, 4)
    assert d["within_session"]["ceiling_rate"] == round(2 / 9, 4)
    assert d["across_sessions"]["ceiling_rate"] == round(3 / 9, 4)
    b2 = sum(v for k, v in cost_parts(CALLS["B2"]).items() if k != "exposure")
    assert d["within_session"]["ceiling_spend_share"] == pytest.approx(
        (a5 + b2) / total, abs=1e-4)


def test_gate_reads_an_upper_bound_in_both_directions(result, tmp_path):
    # the fixture's across-session ceiling is 33% -> the gate cannot be ruled out
    assert result["gates"]["layer1_response_cache_ge_10pct"]["cleared"] == "cannot rule out"
    # a session that only ever grows (every prompt a different size) -> bound 0 -> "no"
    d = tmp_path / "growing"
    write_events(d, [row("g%d" % i, S1, i * 30, inn=10, cr=1000 * (i + 1), out=5)
                     for i in range(6)])
    g = ta.analyze(str(d))["gates"]["layer1_response_cache_ge_10pct"]
    assert g["upper_bound_within_session"] == 0.0
    assert g["upper_bound_across_sessions"] == 0.0
    assert g["cleared"] == "no"


def test_small_prompts_count_toward_the_ceiling_so_the_gate_cannot_pass_on_them(tmp_path):
    """Calls under the 1,000-token floor are never flagged, yet small identical requests
    are the likeliest real cache hits. If they were left out, a store of nothing but tiny
    prompts would report a ceiling of 0 and 'clear' the gate with no evidence at all."""
    d = tmp_path / "tiny"
    write_events(d, [row("t%d" % i, S1, i * 30, inn=100 + i, cr=0, out=5)
                     for i in range(4)])                       # prompt sizes 100..103
    r = ta.analyze(str(d))
    dup = r["exact_duplicate_upper_bound"]
    assert dup["below_floor"]["calls"] == 4
    assert dup["across_sessions"]["rate"] == 0.0               # nothing at/over the floor repeats
    assert dup["across_sessions"]["ceiling_rate"] == 1.0       # but every call might have been
    assert r["gates"]["layer1_response_cache_ge_10pct"]["cleared"] == "cannot rule out"


def test_chance_control_separates_coincidence_from_repeats(tmp_path):
    """p2 and q2 share a size across sessions (a repeat); q1 is 7 tokens off p1 (a near
    miss, which the offset copies of the test must pick up); p3 repeats p2 inside ONE
    session (must not count: only cross-session pairs feed the control)."""
    d = tmp_path / "control"
    write_events(d, [
        row("p1", "sess-p", 0, inn=10000, cr=0, out=5),
        row("p2", "sess-p", 50, inn=20000, cr=0, out=5),
        row("p3", "sess-p", 60, inn=20000, cr=0, out=5),
        row("q1", "sess-q", 100, inn=10007, cr=0, out=5),
        row("q2", "sess-q", 200, inn=20000, cr=0, out=5),
        row("q3", "sess-q", 300, inn=30000, cr=0, out=5),
    ])
    c = ta.analyze(str(d))["chance_control"]
    assert c["eligible_calls"] == 6
    assert c["cross_session_matches_at_zero"] == 1                 # q2 against p2
    assert c["cross_session_matches_by_offset"]["-7"] == 1         # q1 is 7 tokens above p1
    assert sum(c["cross_session_matches_by_offset"].values()) == 1
    assert c["baseline_mean_at_nonzero_offsets"] == pytest.approx(1 / 8, abs=0.01)
    assert c["excess_over_baseline"] == pytest.approx(1 - 1 / 8, abs=0.01)
    assert c["excess_rate"] == pytest.approx((1 - 1 / 8) / 6, abs=0.001)


def test_boilerplate_gate_fires_on_tokens_not_dollars(result):
    g = result["gates"]["retrieval_boilerplate_ge_40pct"]
    assert g["repeated_token_share"] == round(17100 / 38615, 4)
    assert g["fires"] is True                       # 44% >= 40%


# ---------------------------------------------------------------------------
# Q3 proxy
# ---------------------------------------------------------------------------

def test_q3_resend_proxy_known_answer(result):
    q3 = result["q3_resend"]
    assert q3["sessions"] == 3
    assert q3["calls_per_session"] == {"p50": 3, "p90": 5, "p99": 5, "max": 5}
    # sum of prompt sizes 38615 over the sum of each session's largest (5430+3200+5100).
    assert q3["resend_factor_overall"] == round(38615 / 13730, 2)
    assert q3["resend_factor_per_session"]["p50"] == round(7165 / 3200, 2)
    assert q3["sub_agent_call_share"] == round(1 / 9, 4)
    assert q3["sessions_with_12_or_more_calls"] == 0.0
    assert q3["calls_in_sessions_with_50_or_more_calls"] == 0.0
    assert q3["prompt_size_per_call"] == {"p50": 5100, "p90": 5430, "p99": 5430}
    # the question this store cannot answer is labelled unanswered, not reported as 0
    assert q3["answered"] is False


def test_by_month_agrees_with_overall_for_a_single_month(result):
    m = result["by_month"]["2026-08"]
    assert m["calls"] == 9
    assert m["token_share"] == result["q2_repeated_input"]["token_share"]
    assert m["q1_later_calls_cr_ge_1000"] == round(4 / 6, 4)
    assert m["dup_within_session_rate"] == round(1 / 9, 4)


# ---------------------------------------------------------------------------
# honesty: empty stays empty, filters count, nothing identifying leaks, read-only
# ---------------------------------------------------------------------------

def test_empty_store_reports_none_not_zero(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    r = ta.analyze(str(d))
    assert r["population"]["calls"] == 0
    assert r["q2_repeated_input"]["token_share"]["cache_read"] is None
    assert r["q1_prefix_sharing"]["calls_with_earlier_call_in_session"]["share"] is None
    assert r["gates"]["layer1_response_cache_ge_10pct"]["cleared"] is None
    assert r["gates"]["retrieval_boilerplate_ge_40pct"]["fires"] is None
    assert r["q3_resend"]["resend_factor_overall"] is None


def test_since_filter_is_counted(events):
    r = ta.analyze(str(events), since="2026-08-16")
    assert r["population"]["calls"] == 0
    assert r["population"]["excluded"]["before_since"] == 9
    r2 = ta.analyze(str(events), since="2026-08-15")
    assert r2["population"]["calls"] == 9


def test_output_carries_no_identifier_or_path(result, events):
    text = json.dumps(result)
    for needle in (S1, S2, S3, S4, "rid:", str(events), "/Users", "sess-"):
        assert needle not in text, needle


def test_the_store_is_never_modified(events):
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in events.iterdir()}
    ta.analyze(str(events))
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in events.iterdir()}
    assert before == after
    assert sorted(before) == ["2026-08.testinst.cli.jsonl"]    # and nothing was added


def test_cli_writes_json_and_prints_a_summary(events, tmp_path, capsys):
    out = tmp_path / "out.json"
    assert ta.main(["--events-dir", str(events), "--json-out", str(out), "--summary"]) == 0
    data = json.loads(out.read_text())
    assert data["population"]["calls"] == 9
    printed = capsys.readouterr().out
    assert "Q1 later calls with cr>=1000: 4 of 6" in printed
    assert "dup ceiling within session 0.2222 (flagged 0.1111)" in printed
