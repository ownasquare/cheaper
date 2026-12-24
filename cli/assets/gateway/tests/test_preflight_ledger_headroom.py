"""Known-answer tests for ``scripts/preflight_ledger_headroom.py``.

The script steers one decision (whether a context-window pre-flight gate is worth wiring and where
its threshold may come from), so every expected value below is derived BY HAND from the fixture, not
read back from the script. Fixture, prompt size = in + cr (tin):

    claude-opus-5  (1M window)    100000  760000  850000  910000  960000  1000000  1300000
    claude-opus-4-5-20251101 (200K, a dated id)   190000
    claude-opus-5-6 (no documented window)         50000
    claude-haiku-5-5 (1M, soft limit 100000)       60000   100000  130000
    a 500 on opus-5 and a codex row: both excluded
"""

import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import context_advice as ca  # noqa: E402  (path added by conftest)
import preflight_ledger_headroom as pcal  # noqa: E402

DAY, SESS = "2026-08-15", "sess-secret-calibration-77"
T0 = 1_786_000_000_000


def row(rid, model, tin, *, status=200, harness="claude-code", usrc="body"):
    return {"v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript", "usrc": usrc,
            "sess": SESS, "sessions": [SESS], "ts": T0 + len(rid) * 1000, "tzo": 0, "pday": DAY,
            "harness": harness, "sub": False, "served": model, "in": 100, "out": 10, "cr": tin - 100,
            "c5": 0, "c1": 0, "cu": 0, "speed": None, "svc": "standard", "status": status}


ROWS = [row("o1", "claude-opus-5", 100_000), row("o2", "claude-opus-5", 760_000),
        row("o3", "claude-opus-5", 910_000), row("o4", "claude-opus-5", 960_000),
        row("o7", "claude-opus-5", 850_000),     # between 80% and 90% of the window: only a wrong gate sees it
        row("o5", "claude-opus-5", 1_000_000), row("o6", "claude-opus-5", 1_300_000),
        row("d1", "claude-opus-4-5-20251101", 190_000), row("u1", "claude-opus-5-6", 50_000),
        row("h1", "claude-haiku-5-5", 60_000), row("h2", "claude-haiku-5-5", 100_000),
        row("h3", "claude-haiku-5-5", 130_000),
        row("e1", "claude-opus-5", 400_000, status=500), row("x1", "gpt-5", 5_000, harness="codex", usrc="estimate")]


@pytest.fixture()
def result(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    (d / "2026-08.testinst.cli.jsonl").write_bytes("".join(json.dumps(r) + "\n" for r in ROWS).encode())
    return pcal.analyze(str(d))


def test_the_catalog_still_gives_the_soft_limits_this_fixture_assumes():
    # If model_prices.json changes these, the expectations below are wrong for a stated reason.
    assert ca.soft_limit("claude-haiku-5-5") == 100_000
    assert ca.soft_limit("claude-opus-5") is None and ca.soft_limit("claude-opus-4-5") is None


def test_the_population_drops_codex_and_a_500_and_leaks_no_session_id(result):
    assert result["population"]["calls"] == 12
    assert result["population"]["excluded"] == {"other_harness": 1, "non_2xx": 1}
    assert result["population"]["non_2xx_rows_seen"] == 1
    assert SESS not in json.dumps(result)


def test_the_window_fractions_and_overs_are_the_hand_computed_ones(result):
    o = result["by_family"]["opus"]
    assert o["calls"] == 9 and o["window_known"] == 8        # opus-5-6 has no documented window
    # >= 75%: 760k 850k 910k 960k 1.0M 1.3M and 190k of 200k; >= 90%: 910k 960k 1.0M 1.3M 190k;
    # >= 95%: 960k 1.0M 1.3M 190k
    assert o["at_or_over_window_fraction"] == {"0.75": 7, "0.9": 5, "0.95": 4}
    assert o["over_documented_window"] == 1                  # 1.3M only: exactly 1.0M is not over
    # sorted: 50k 100k 190k 760k 850k 910k 960k 1.0M 1.3M; index = ceil(p/100 * 9) - 1 gives 4, 8, 8
    assert o["input_tokens"] == {"p50": 850_000, "p90": 1_300_000, "p99": 1_300_000, "max": 1_300_000}


def test_the_soft_limit_shares_and_the_estimate_sensitivity_are_hand_computed(result):
    h, o = result["by_family"]["haiku"], result["by_family"]["opus"]
    assert h["soft_limit_known"] == 3 and h["over_soft_limit"] == 1       # 130k only: exactly 100k is not over
    assert h["sensitivity"]["1.0"]["soft_limit_fires"] == 1
    assert h["sensitivity"]["0.71"]["soft_limit_fires"] == 0              # 0.71 * 130k = 92.3k < 100k
    assert o["soft_limit_known"] == 0 and o["sensitivity"]["1.0"]["soft_limit_fires"] == 0
    assert o["sensitivity"]["1.0"]["fit_gate_fires_at_90pct"] == 5
    assert o["sensitivity"]["0.71"]["fit_gate_fires_at_90pct"] == 1       # only 0.71 * 1.3M = 923k reaches 900k
    assert result["models_with_soft_limit"] == ["claude-haiku-5-5"]


def test_a_window_is_named_never_guessed_for_a_family(result):
    assert pcal.documented_window("claude-opus-5-6") is None and pcal.documented_window("claude-opus-9") is None
    assert pcal.documented_window("claude-opus-4-5-20251101") == 200_000
    assert pcal.documented_window("claude-opus-5") == 1_000_000
    assert result["models_without_documented_window"] == {"claude-opus-5-6": 1}


def test_canonical_strips_a_date_and_the_one_million_marker():
    assert pcal.canonical("claude-opus-4-5-20251101") == "claude-opus-4-5"
    assert pcal.canonical("Claude-Opus-4.8[1m]") == "claude-opus-4-8"


def test_the_family_is_read_from_the_model_name():
    assert [pcal.family(m) for m in ("claude-opus-5", "claude-sonnet-4-6", "claude-haiku-5-5", "claude-fable-5-2",
                                     "gpt-6-astra")] == ["opus", "sonnet", "haiku", "fable", "other"]


def test_the_output_says_what_it_cannot_measure(result):
    assert set(result["not_computable"]) == {"estimate_error", "rejections"}
    assert "request size" in result["not_computable"]["estimate_error"]
