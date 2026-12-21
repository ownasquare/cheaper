"""Known-answer tests for ``scripts/length_prior_measure.py``.

The script answers one question before a `length_prior` layer is built: how much of the output on
the local event store sits in SHORT calls (under the spec's 120-token gate), and what is the most
that could save? A wrong number here decides whether a layer is built, so every expected value
below is computed from the fixture by hand or from the catalog's own per-token rates, never copied
from the script's output.

Fixture (all provider-reported, 2xx, priced on 2026-08-15):

    main thread, claude-opus-4-5   outs 10, 30, 119, 120, 121, 500, 2000, with content tiers
                                   haiku, haiku, haiku, sonnet, sonnet, opus, opus
    sub-agent,   claude-haiku-4-5  outs 5, 15, 100, with no content tier
    excluded (must not count)      a codex row (estimated usage), a claude-code row whose usage
                                   is estimated, a claude-code row with status 500; each carries
                                   an output of 9999 so any leak is visible.

119 and 120 sit on both sides of the gate on purpose: "under 120" is strict.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import pricing  # noqa: E402  (path added by conftest)
import length_prior_measure as lpm  # noqa: E402

OPUS = "claude-opus-4-5"
HAIKU = "claude-haiku-4-5"
DAY = "2026-08-15"
T0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
S_MAIN, S_SUB, S_X = "sess-main-31q", "sess-sub-77z", "sess-excluded-19k"
IN_TOKENS = 100                      # fresh input on every call, so input spend is not zero

MAIN_OUTS = (10, 30, 119, 120, 121, 500, 2000)
SUB_OUTS = (5, 15, 100)
# The router's frozen content verdict per main-thread call; the sub-agent rows carry none.
MAIN_CTIER = ("haiku", "haiku", "haiku", "sonnet", "sonnet", "opus", "opus")


def row(rid, sess, dt_s, *, out, served, sub=False, harness="claude-code", usrc="body", status=200,
        ctier=None):
    r = {
        "v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript", "usrc": usrc,
        "sess": sess, "sessions": [sess], "ts": T0 + int(dt_s * 1000), "tzo": 0, "pday": DAY,
        "harness": harness, "sub": sub, "served": served, "in": IN_TOKENS, "out": out, "cr": 0,
        "c5": 0, "c1": 0, "cu": 0, "speed": None, "svc": "standard", "status": status,
    }
    if ctier is not None:
        r["ctier"] = ctier
    return r


def fixture_rows():
    rows = [row("m%d" % i, S_MAIN, 10 * i, out=o, served=OPUS, ctier=MAIN_CTIER[i])
            for i, o in enumerate(MAIN_OUTS)]
    rows += [row("s%d" % i, S_SUB, 100 + 10 * i, out=o, served=HAIKU, sub=True)
             for i, o in enumerate(SUB_OUTS)]
    rows += [
        row("x1", S_X, 500, out=9999, served=OPUS, harness="codex", usrc="estimate"),
        row("x2", S_X, 510, out=9999, served=OPUS, usrc="estimate"),
        row("x3", S_X, 520, out=9999, served=OPUS, status=500),
    ]
    return rows


def write_events(directory, rows):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "2026-08.testinst.cli.jsonl"
    path.write_bytes("".join(json.dumps(r) + "\n" for r in rows).encode("utf-8"))
    return path


@pytest.fixture()
def events(tmp_path):
    d = tmp_path / "events"
    write_events(d, fixture_rows())
    return d


@pytest.fixture()
def result(events):
    return lpm.analyze(str(events))


def rates(model):
    e = pricing.resolve_model(model, DAY)
    assert e is not None and e.get("in") and e.get("out"), "fixture model must be priced on the day"
    assert not e.get("longContext"), "fixture assumes no long-context tier"
    return e["in"], e["out"]


def dollars(pairs):
    """(input_usd, output_usd) for [(model, out_tokens), ...], from the catalog rates alone."""
    inp = out = 0.0
    for model, o in pairs:
        r_in, r_out = rates(model)
        inp += IN_TOKENS * r_in / 1e6
        out += o * r_out / 1e6
    return inp, out


ALL = [(OPUS, o) for o in MAIN_OUTS] + [(HAIKU, o) for o in SUB_OUTS]
SHORT = [(m, o) for m, o in ALL if o < 120]


# ---------------------------------------------------------------------------
# the population
# ---------------------------------------------------------------------------

def test_population_counts_only_provider_reported_2xx_claude_code(result):
    assert result["population"]["calls"] == 10
    assert result["population"]["excluded"] == {"other_harness": 1, "estimated_usage": 1, "non_2xx": 1}
    assert result["output_tokens"]["max"] == 2000          # the 9999 rows never got in


# ---------------------------------------------------------------------------
# the distribution (nearest rank, the repo's `_pct` convention)
# ---------------------------------------------------------------------------

def test_output_distribution_known_answer(result):
    # sorted: 5 10 15 30 100 119 120 121 500 2000 ; rank = ceil(p/100 * 10)
    d = result["output_tokens"]
    assert d["calls"] == 10
    assert d["mean"] == 302.0                                 # 3020 / 10
    assert d["pct"] == {"p10": 5, "p25": 15, "p50": 100, "p75": 121, "p90": 500, "p99": 2000}


# ---------------------------------------------------------------------------
# the gate: strictly under 120
# ---------------------------------------------------------------------------

def test_gate_is_strict_under_120_not_up_to_it(result):
    s = result["short_calls"]["120"]
    assert result["gate_tokens"] == 120
    # 10, 30, 119, 5, 15, 100 are under; 120 itself and 121 are not.
    assert s["calls"] == 6
    assert s["output_tokens"] == 10 + 30 + 119 + 5 + 15 + 100
    assert result["short_calls"]["50"]["calls"] == 4          # 10, 30, 5, 15
    assert result["short_calls"]["250"]["calls"] == 8         # everything but 500 and 2000


def test_short_call_shares_of_calls_and_output_tokens(result):
    s = result["short_calls"]["120"]
    assert s["share_of_calls"] == pytest.approx(6 / 10)
    assert s["share_of_output_tokens"] == pytest.approx(279 / 3020, abs=1e-6)


# ---------------------------------------------------------------------------
# spend, from the catalog's own rates
# ---------------------------------------------------------------------------

def test_spend_shares_and_ceilings_from_catalog_rates(result):
    all_in, all_out = dollars(ALL)
    _, short_out = dollars(SHORT)
    total = all_in + all_out
    s = result["short_calls"]["120"]
    assert result["output_share_of_total_spend"] == pytest.approx(all_out / total, abs=1e-6)
    assert s["share_of_output_spend"] == pytest.approx(short_out / all_out, abs=1e-6)
    assert s["share_of_total_spend"] == pytest.approx(short_out / total, abs=1e-6)
    c = s["ceiling_share_of_total_spend"]
    assert c["every_output_token_removed"] == pytest.approx(short_out / total, abs=1e-6)
    assert c["at_illustrative_reduction"] == pytest.approx(short_out / total * 0.39, abs=1e-6)
    assert result["illustrative_reduction"] == 0.39
    # the family-wide figures: a note on every call. The ceiling is the whole output share; the
    # illustrative one applies the same 0.39 and is not a bound.
    assert result["all_calls_ceiling_share_of_total_spend"] == pytest.approx(all_out / total, abs=1e-6)
    assert result["all_calls_at_illustrative_reduction_share_of_total_spend"] == pytest.approx(
        all_out / total * 0.39, abs=1e-6)


def test_the_ceiling_never_exceeds_the_output_share(result):
    s = result["short_calls"]["120"]["ceiling_share_of_total_spend"]
    assert s["at_illustrative_reduction"] <= s["every_output_token_removed"] <= result["output_share_of_total_spend"]


# ---------------------------------------------------------------------------
# the splits
# ---------------------------------------------------------------------------

def test_main_thread_and_sub_agent_split(result):
    g = result["by_group"]
    assert g["main_thread"]["calls"] == 7 and g["sub_agent"]["calls"] == 3
    assert g["sub_agent"]["pct"]["p50"] == 15 and g["sub_agent"]["max"] == 100
    assert g["main_thread"]["pct"]["p50"] == 120             # ceil(0.5 * 7) = rank 4 of 7
    assert g["sub_agent"]["share_under_gate"] == 1.0
    assert g["main_thread"]["share_under_gate"] == pytest.approx(3 / 7, abs=1e-6)
    assert g["main_thread"]["share_of_all_output_tokens"] + g["sub_agent"][
        "share_of_all_output_tokens"] == pytest.approx(1.0, abs=1e-6)


def test_family_split_names_haiku_and_opus(result):
    f = result["by_family"]
    assert sorted(f) == ["haiku", "opus"]
    assert f["haiku"]["calls"] == 3 and f["opus"]["calls"] == 7
    assert f["haiku"]["share_of_all_output_tokens"] == pytest.approx(120 / 3020, abs=1e-6)


def test_content_tier_split_is_the_only_per_class_view(result):
    t = result["by_content_tier"]
    assert sorted(t) == ["haiku", "none", "opus", "sonnet"]
    assert {k: v["calls"] for k, v in t.items()} == {"haiku": 3, "sonnet": 2, "opus": 2, "none": 3}
    # nearest-rank medians: haiku [10 30 119] -> 30 ; sonnet [120 121] -> 120 ;
    # opus [500 2000] -> 500 ; none [5 15 100] -> 15
    assert {k: v["pct"]["p50"] for k, v in t.items()} == {"haiku": 30, "sonnet": 120, "opus": 500, "none": 15}
    # strictly under the gate: sonnet's median IS 120, so its calls are not under it
    assert {k: v["share_under_gate"] for k, v in t.items()} == {
        "haiku": 1.0, "sonnet": 0.0, "opus": 0.0, "none": 1.0}
    assert t["haiku"]["share_of_all_output_tokens"] == pytest.approx(159 / 3020, abs=1e-6)
    assert t["opus"]["share_of_all_output_tokens"] == pytest.approx(2500 / 3020, abs=1e-6)
    assert sum(v["share_of_all_output_tokens"] for v in t.values()) == pytest.approx(1.0, abs=1e-6)


def test_tier_of_maps_anything_but_the_three_tiers_to_none():
    assert [lpm.tier_of(x) for x in ("haiku", "sonnet", "opus", "weird", None, "")] == [
        "haiku", "sonnet", "opus", "none", "none", "none"]


def test_reading_ctier_does_not_change_the_analyzers_own_keep_list(events):
    import traffic_analysis as ta
    before = ta.KEEP
    lpm.analyze(str(events))
    assert ta.KEEP == before and "ctier" not in ta.KEEP


def test_family_of_names_the_family_and_defaults_to_other():
    assert lpm.family_of("claude-haiku-4-5") == "haiku"
    assert lpm.family_of("Claude-Sonnet-4-6") == "sonnet"
    assert lpm.family_of("claude-opus-4-8") == "opus"
    assert lpm.family_of("gpt-5.5") == "other"
    assert lpm.family_of(None) == "other"


# ---------------------------------------------------------------------------
# edges: empty, read-only, private, and the command line
# ---------------------------------------------------------------------------

def test_an_empty_store_reports_none_not_zero_and_does_not_crash(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    r = lpm.analyze(str(d))
    assert r["population"]["calls"] == 0
    assert r["output_tokens"]["mean"] is None and r["output_tokens"]["pct"]["p50"] is None
    assert r["short_calls"]["120"]["share_of_calls"] is None
    assert r["short_calls"]["120"]["ceiling_share_of_total_spend"]["at_illustrative_reduction"] is None
    assert r["all_calls_ceiling_share_of_total_spend"] is None


def test_the_script_never_writes_to_the_store(events):
    files = sorted(events.iterdir())
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files}
    lpm.analyze(str(events))
    assert sorted(events.iterdir()) == files
    assert {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in files} == before


def test_output_carries_no_session_id_model_response_or_path(events):
    text = json.dumps(lpm.analyze(str(events)))
    for needle in (S_MAIN, S_SUB, S_X, "sess-", str(events), "rid:"):
        assert needle not in text, needle


def test_main_prints_a_summary_and_writes_json(events, tmp_path, capsys):
    out = tmp_path / "out.json"
    assert lpm.main(["--events-dir", str(events), "--json-out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "calls 10" in printed and "calls under 120 output tokens: 0.6 of calls" in printed
    assert json.loads(out.read_text())["population"]["calls"] == 10


def test_since_drops_earlier_days(events):
    assert lpm.analyze(str(events), since="2026-08-16")["population"]["calls"] == 0
    assert lpm.analyze(str(events), since="2026-08-15")["population"]["calls"] == 10


def test_the_script_runs_standalone_without_the_test_runners_path(tmp_path):
    """The pytest run puts the gateway app dir on sys.path through conftest; a real run does not.
    `traffic_analysis` is what adds it, so it must be imported before `store`. Run the script as a
    subprocess with no PYTHONPATH at all, the way heavy-run runs it."""
    empty = tmp_path / "events"
    empty.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    script = os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts",
                          "length_prior_measure.py")
    p = subprocess.run([sys.executable, script, "--events-dir", str(empty)], cwd=str(tmp_path),
                       env=env, capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    assert "calls 0" in p.stdout
