"""Known-answer tests for ``scripts/resize_ceiling.py``.

The script measures, from the per-call ledger, how many calls crossed a model's long-context
price cliff and what that cost. A wrong number steers a build decision, so every expected value
below was computed BY HAND from the fixture's rate sheet, not copied from the script's output.

The fixture model ``tier-test-1`` has a tier at 100,000 tokens:

    base sheet   in 1.00  out 5.00  cacheRead 0.10  cacheWrite 1.25  (1h write falls back to 1.25)
    long sheet   in 2.00  out 10.00 cacheRead 0.20  cacheWrite 2.50  (the base write ratio, 1.25x)

R1  inn 1000, cr 119000, out 2000   tin 120000  crossed. paid 0.0458, at base 0.0229, need 1/6
R2  inn 1000, cr  50000, out 1000   tin  51000  under the tier.
R3  inn 1000, cr  99000, out  500   tin 100000  EXACTLY at `over`: not crossed (the catalog test is `>`).
R4  inn  500, cr 100500, out  100   tin 101000  crossed by 1000 tokens. paid 0.0221, at base 0.01105.

R1 gross saving: shed 20000 from cache reads, then 1000 + 99000*0.1 + 2000*5 per million at base =
0.0209, so 0.0458 - 0.0209 = 0.0249; the rewrite of the 99000 left is 0.099 * (1.25 - 0.10) = 0.11385.
R4 gross saving: 0.0221 - 0.01095 = 0.01115; rewrite 0.0995 * 1.15 = 0.114425.
"""

from __future__ import annotations

import datetime
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import pricing  # noqa: E402  (path added by conftest)
import resize_ceiling as rc  # noqa: E402
import traffic_analysis as ta  # noqa: E402

MODEL = "tier-test-1"
DAY = "2026-08-15"
T0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)

ENTRY = {
    "id": MODEL, "in": 1.0, "out": 5.0, "cacheRead": 0.1, "cacheWrite": 1.25, "cacheWrite1h": None,
    "longContext": {"over": 100000, "in": 2.0, "out": 10.0, "cacheRead": 0.2},
}


@pytest.fixture(autouse=True)
def fixture_catalog(monkeypatch):
    real = pricing.resolve_model
    monkeypatch.setattr(pricing, "resolve_model",
                        lambda m, at=None: ENTRY if m == MODEL else real(m, at))


def row(rid, sess, dt_s, *, inn, cr, out, served=MODEL, harness="claude-code", usrc="body"):
    return {
        "v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript", "usrc": usrc,
        "sess": sess, "sessions": [sess], "ts": T0 + int(dt_s * 1000), "tzo": 0, "pday": DAY,
        "harness": harness, "sub": False, "served": served, "in": inn, "out": out, "cr": cr,
        "c5": 0, "c1": 0, "cu": 0, "speed": None, "svc": "standard", "status": 200,
    }


def write_events(directory, rows):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "2026-08.testinst.cli.jsonl"
    path.write_bytes("".join(json.dumps(r) + "\n" for r in rows).encode("utf-8"))


@pytest.fixture()
def result(tmp_path):
    d = tmp_path / "events"
    write_events(d, [
        row("r1", "sess-a", 0, inn=1000, cr=119000, out=2000),
        row("r2", "sess-a", 60, inn=1000, cr=50000, out=1000),
        row("r3", "sess-b", 120, inn=1000, cr=99000, out=500),
        row("r4", "sess-b", 180, inn=500, cr=100500, out=100),
        # a codex row carries ESTIMATED usage: it must be excluded, not priced
        row("x1", "sess-c", 240, inn=500000, cr=0, out=10, harness="codex", usrc="estimate"),
    ])
    return rc.analyze(str(d))


class Stub:
    """The four fields of a ``traffic_analysis.Call`` that ``call_numbers`` reads."""

    def __init__(self, inn, cr, out, w5=0, w1=0):
        self.inn, self.cr, self.out, self.w5, self.w1 = inn, cr, out, w5, w1
        self.tin = inn + cr + w5 + w1


def test_call_numbers_known_answer_for_r1():
    n = rc.call_numbers(ENTRY, {}, Stub(1000, 119000, 2000))
    assert n["paid"] == pytest.approx(0.0458)
    assert n["at_base"] == pytest.approx(0.0229)
    assert n["premium"] == pytest.approx(0.0229)
    assert n["need"] == pytest.approx(1 / 6)
    assert n["shed"] == 20000
    assert n["gross_saving"] == pytest.approx(0.0249)
    assert n["rewrite"] == pytest.approx(0.11385)


def test_call_numbers_known_answer_for_r4():
    n = rc.call_numbers(ENTRY, {}, Stub(500, 100500, 100))
    assert n["paid"] == pytest.approx(0.0221)
    assert n["premium"] == pytest.approx(0.01105)
    assert n["need"] == pytest.approx(1000 / 101000)
    assert n["gross_saving"] == pytest.approx(0.01115)
    assert n["rewrite"] == pytest.approx(0.114425)


def test_a_call_exactly_at_over_or_without_a_tier_has_no_numbers():
    assert rc.call_numbers(ENTRY, {}, Stub(1000, 99000, 500)) is None          # tin == over
    assert rc.call_numbers(ENTRY, {}, Stub(1000, 50000, 1000)) is None         # under
    no_tier = {k: v for k, v in ENTRY.items() if k != "longContext"}
    assert rc.call_numbers(no_tier, {}, Stub(1000, 500000, 10)) is None
    assert rc.call_numbers(None, {}, Stub(1000, 500000, 10)) is None


def test_the_population_counts_and_excludes_the_estimated_row(result):
    assert result["population"]["calls"] == 4 and result["population"]["priced_calls"] == 4
    assert result["population"]["excluded"] == {"other_harness": 1}
    assert result["population"]["total_spend_usd"] == pytest.approx(0.0923, abs=1e-4)


def test_tier_and_crossing_counts_use_a_strict_greater_than(result):
    t = result["tiered"]
    assert t["calls_on_a_model_with_long_context_tier"] == 4
    assert t["calls_over_the_threshold"] == 2          # R1 and R4; R3 sits exactly at `over`
    assert t["sessions_with_a_crossing"] == 2
    assert t["by_model"][MODEL] == {"calls": 4, "crossed": 2, "over": 100000, "max_tin": 120000}


def test_the_premium_and_its_share_of_spend(result):
    c = result["crossed"]
    assert c["premium_paid_usd"] == pytest.approx(0.03395, abs=1e-4)
    assert c["share_of_total_spend"] == pytest.approx(0.03395 / 0.0923, abs=1e-3)
    assert c["median_need"] == pytest.approx((1 / 6 + 1000 / 101000) / 2)


def test_the_sensitivity_table_selects_by_the_share_that_must_shed(result):
    by_f = {s["removable_share"]: s for s in result["sensitivity"]}
    assert by_f[0.02]["calls"] == 1                    # only R4 needs under 2%
    assert by_f[0.02]["premium_usd"] == pytest.approx(0.01105, abs=1e-4)
    assert by_f[0.05]["calls"] == 1
    assert by_f[0.2]["calls"] == 2                     # R1 needs 16.7%
    assert by_f[0.2]["premium_usd"] == pytest.approx(0.03395, abs=1e-4)
    assert by_f[0.2]["gross_saving_usd"] == pytest.approx(0.0249 + 0.01115, abs=1e-4)
    assert by_f[0.2]["net_of_rewrite_usd"] == pytest.approx(
        0.0249 + 0.01115 - 0.11385 - 0.114425, abs=1e-4)
    assert [s["calls"] for s in result["sensitivity"]] == sorted(s["calls"] for s in result["sensitivity"])


def test_the_exposure_table_counts_prompts_over_each_threshold_whatever_served_them(result):
    by_over = {x["over"]: x for x in result["prompt_size_exposure"]}
    assert by_over[100000]["calls"] == 2               # R1 and R4 only; R3 is not over
    assert by_over[200000]["calls"] == 0
    assert by_over[100000]["top_served"] == [(MODEL, 2)] or by_over[100000]["top_served"] == [[MODEL, 2]]


def test_an_empty_ledger_reports_zero_not_a_crash(tmp_path):
    d = tmp_path / "events"
    write_events(d, [])
    r = rc.analyze(str(d))
    assert r["population"]["calls"] == 0 and r["tiered"]["calls_over_the_threshold"] == 0
    assert r["tiered"]["share_of_priced_calls"] is None
    assert r["crossed"]["median_need"] is None
    assert "n/a" in rc.render_summary(r)


def test_the_output_names_no_session_and_no_path(result):
    text = json.dumps(result) + rc.render_summary(result)
    for secret in ("sess-a", "sess-b", "sess-c", "testinst", "/tmp", "rid:"):
        assert secret not in text


def test_the_script_reuses_the_analyzers_eligibility_rules():
    # the population is the analyzer's, by construction: both call the same builder
    assert rc.ta is ta and callable(ta._build_calls)
