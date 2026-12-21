"""Known-answer tests for scripts/request_overlap.py (layer 5, request_collapse, step zero).

Every expected value is computed BY HAND from the fixture. Each rule has a row that breaks it:

    a1 a2 a3 a4 a7  session S1, tin 2100, starts 0, 300, 5000, 400000, 400200 ms. a3 is a
                    sub-agent. a7 is near a4 and far from a1: the NEAREST earlier call decides.
    a5 a6           tin 3000 and 3007, 200 ms apart: the shifted-size control must see one.
    b1              session S2, tin 2100, 100 ms after a1: a cross-session candidate.
    c1              a different served model, tin 2100, inside a1's window: must not match.
    d1 d2           gap EXACTLY 500 ms: inside the 0.5 s window (the bound is inclusive).
    e1 e2           gap 501 ms: outside 0.5 s, inside 2 s.
    f1 f2           tin EXACTLY 1000: at the floor, so eligible (the floor is >=).
    b2 b3           tin 500, 100 ms apart: under the floor, never eligible.
    x1              a codex row: estimated usage, excluded by the loader.
"""

from __future__ import annotations

import datetime
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import pricing  # noqa: E402
import request_overlap as ro  # noqa: E402

MODEL, OTHER, DAY = "claude-opus-4-5", "unpriced-model-x", "2026-08-15"
T0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
S1, S2, S3, S5, S6 = "sess-alpha-91x", "sess-bravo-72q", "sess-charlie-55z", "sess-echo-31m", "sess-foxtrot-4n"

# id -> (session, start in ms, prompt size, sub-agent, served model, output tokens)
SPEC = {
    "a1": (S1, 0, 2100, False, MODEL, 10), "a2": (S1, 300, 2100, False, MODEL, 20),
    "a3": (S1, 5000, 2100, True, MODEL, 30), "a4": (S1, 400000, 2100, False, MODEL, 40),
    "a5": (S1, 1000000, 3000, False, MODEL, 50), "a6": (S1, 1000200, 3007, False, MODEL, 60),
    "a7": (S1, 400200, 2100, False, MODEL, 70), "b1": (S2, 100, 2100, False, MODEL, 80),
    "c1": (S1, 150, 2100, False, OTHER, 90), "d1": (S3, 3000000, 4000, False, MODEL, 15),
    "d2": (S3, 3000500, 4000, False, MODEL, 25), "e1": (S5, 4000000, 5000, False, MODEL, 35),
    "e2": (S5, 4000501, 5000, False, MODEL, 45), "f1": (S6, 5000000, 1000, False, MODEL, 55),
    "f2": (S6, 5000100, 1000, False, MODEL, 65), "b2": (S2, 2000000, 500, False, MODEL, 5),
    "b3": (S2, 2000100, 500, False, MODEL, 6),
}
SESSIONS = (S1, S2, S3, S5, S6)


def rows():
    out = []
    for rid, (sess, ms, tin, sub, served, o) in SPEC.items():
        out.append({"v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript",
                    "usrc": "body", "sess": sess, "sessions": [sess], "ts": T0 + ms, "tzo": 0,
                    "pday": DAY, "harness": "claude-code", "sub": sub, "served": served,
                    "in": 100, "out": o, "cr": tin - 100, "c5": 0, "c1": 0, "cu": 0,
                    "speed": None, "svc": "standard", "status": 200})
    out.append({"v": 1, "id": "rid:x1", "rev": 1, "w": "cli", "prov": "transcript",
                "usrc": "estimate", "sess": "sess-codex-1", "sessions": ["sess-codex-1"],
                "ts": T0, "tzo": 0, "pday": DAY, "harness": "codex", "sub": False,
                "served": MODEL, "in": 2000, "out": 5, "cr": 0, "c5": 0, "c1": 0, "cu": 0,
                "speed": None, "svc": "standard", "status": 200})
    return out


def write(directory, rs):
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "2026-08.testinst.cli.jsonl").write_text(
        "".join(json.dumps(r) + "\n" for r in rs), encoding="utf-8")
    return directory


@pytest.fixture()
def events(tmp_path):
    return write(tmp_path / "events", rows())


@pytest.fixture()
def result(events):
    return ro.analyze(str(events))


def cost(rid):
    _s, _t, tin, _sub, served, o = SPEC[rid]
    if served != MODEL:
        return None
    return pricing.cost_of_model(MODEL, in_tok=100, out_tok=o, cache_read=tin - 100,
                                 cache_create_5m=0, cache_create_1h=0, at=DAY)


def test_population_and_eligibility(result):
    assert result["population_calls"] == 17          # 18 rows minus the excluded codex row
    assert result["source"]["excluded"] == {"other_harness": 1}
    assert result["eligible_calls"] == 15            # b2 and b3 sit under the 1,000-token floor


def test_session_scope_counts_each_window_by_hand(result):
    got = {w: v["candidate_calls"] for w, v in result["session"].items()}
    assert got == {"0.5": 4, "2.0": 5, "10.0": 6, "60.0": 6, "300.0": 6}
    assert result["session"]["0.5"]["rate"] == pytest.approx(4 / 15, abs=1e-4)


def test_window_bound_is_inclusive_and_the_floor_is_at_or_above(result):
    # d2 is exactly 500 ms after d1 and f2 is 100 ms after f1 at tin exactly 1000: both in.
    # e2 is 501 ms after e1: out of 0.5 s, in at 2 s (the count rises by exactly one).
    s = result["session"]
    assert s["2.0"]["candidate_calls"] - s["0.5"]["candidate_calls"] == 1


def test_the_nearest_earlier_call_decides_not_the_first(result):
    # a7 is 200 ms after a4 and 400 s after a1. Only the nearest earlier call puts it in 0.5 s.
    assert result["session"]["0.5"]["candidate_calls"] == 4


def test_model_is_part_of_the_key(result):
    # c1 shares session, size and a start 150 ms after a1, but a different served model.
    assert result["session"]["0.5"]["candidate_calls"] == 4      # would be 5 with c1 matched


def test_cross_session_scope_excludes_same_session_pairs(result):
    got = {w: v["candidate_calls"] for w, v in result["global"].items()}
    assert got == {"0.5": 2, "2.0": 2, "10.0": 3, "60.0": 3, "300.0": 3}


def test_sub_agent_calls_are_split_out(result):
    assert result["session"]["0.5"]["sub_agent_calls"] == 0
    assert result["session"]["10.0"]["sub_agent_calls"] == 1     # a3


def test_shifted_size_control_counts_a_near_miss_and_nothing_else(result):
    v = result["session"]["0.5"]
    assert v["control_mean"] == pytest.approx(1 / 8, abs=0.01)  # a6 vs a5 at offset -7
    assert v["excess_over_control"] == pytest.approx(4 - 1 / 8, abs=0.01)
    assert result["global"]["0.5"]["control_mean"] == 0.0


def test_spend_share_is_priced_by_the_product_price_function(result):
    num = sum(cost(r) for r in ("a2", "d2", "f2", "a7"))
    den = sum(c for c in (cost(r) for r in SPEC) if c is not None)
    assert result["session"]["0.5"]["spend_share"] == pytest.approx(num / den, abs=1e-4)


def test_output_carries_no_session_or_call_id(result):
    text = json.dumps(result)
    for s in SESSIONS + ("sess-codex-1",):
        assert s not in text
    assert "rid:" not in text


def test_reading_never_writes(events):
    def snap():
        return sorted((p.name, p.stat().st_mtime_ns, p.stat().st_size) for p in events.iterdir())
    before = snap()
    ro.analyze(str(events))
    assert snap() == before


def test_an_empty_store_reports_zero_and_does_not_raise(tmp_path):
    r = ro.analyze(str(write(tmp_path / "e", [])))
    assert r["population_calls"] == 0 and r["eligible_calls"] == 0
    assert r["session"]["0.5"]["candidate_calls"] == 0 and r["session"]["0.5"]["rate"] is None


def test_main_writes_json_and_prints_a_summary(events, tmp_path, capsys):
    out = tmp_path / "o.json"
    assert ro.main(["--events-dir", str(events), "--json-out", str(out), "--summary"]) == 0
    assert json.loads(out.read_text())["eligible_calls"] == 15
    assert "within" in capsys.readouterr().out
