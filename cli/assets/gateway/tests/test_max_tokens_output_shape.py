"""Known-answer tests for ``scripts/max_tokens_output_shape.py``.

Every expected value is computed by hand from the fixture, not copied from the script's own
output. The fixture is two months of one model:

    2026-08   20 calls. 14 main-thread calls of 100 tokens, 1 main-thread call of 1000, and
              5 sub-agent calls of 100.   p90 (nearest rank, 18th of 20) = 100, cap = 120.
    2026-09   10 main-thread calls of 300. Its own p90 is 300 (cap 360, nothing over). The cap
              learned from August is 120, so every call is over it.
    X         a codex row (estimated usage): excluded and counted.
"""

import datetime
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", "scripts"))

import pytest  # noqa: E402

import pricing  # noqa: E402  (path added by conftest)
import max_tokens_output_shape as shape_mod  # noqa: E402

MODEL = "claude-opus-4-5"
AUG, SEP = "2026-08-15", "2026-09-15"
T0 = int(datetime.datetime(2026, 8, 15, 12, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000)
SESS = "sess-privacy-canary-91x"


def row(rid, dt_s, out, *, pday=AUG, sub=False, harness="claude-code", usrc="body"):
    return {"v": 1, "id": "rid:" + rid, "rev": 1, "w": "cli", "prov": "transcript", "usrc": usrc,
            "sess": SESS, "sessions": [SESS], "ts": T0 + dt_s * 1000, "tzo": 0, "pday": pday,
            "harness": harness, "sub": sub, "served": MODEL, "in": 100, "out": out, "cr": 0,
            "c5": 0, "c1": 0, "cu": 0, "speed": None, "svc": "standard", "status": 200}


def fixture(tmp_path):
    rows = [row(f"a{i}", i, 100) for i in range(14)]
    rows.append(row("a-long", 20, 1000))
    rows += [row(f"s{i}", 30 + i, 100, sub=True) for i in range(5)]
    rows += [row(f"b{i}", 100 + i, 300, pday=SEP) for i in range(10)]
    rows.append(row("x1", 200, 5, harness="codex", usrc="estimate"))
    d = tmp_path / "events"
    d.mkdir()
    (d / "2026-08.testinst.cli.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    return str(d)


def test_the_cap_arithmetic_is_the_estimators_own():
    assert shape_mod.cap_for([100] * 19 + [1000]) == (120, 100)
    assert shape_mod.cap_for([5] * 10) == (64, 5)                      # the floor
    assert shape_mod.cap_for(list(range(1, 101))) == (108, 90)


def test_known_answers_for_the_whole_population(tmp_path):
    r = shape_mod.analyze(fixture(tmp_path), "2026-08-01")
    assert r["population"]["calls"] == 30 and r["population"]["excluded"] == {"other_harness": 1}
    a = r["by_month"]["2026-08"]
    assert (a["calls"], a["p50"], a["p90"], a["p99"], a["max"], a["cap"]) == (20, 100, 100, 1000, 1000, 120)
    assert a["calls_over_cap"] == 1 and a["share_calls_over_cap"] == 0.05
    assert a["share_output_tokens_over_cap"] == round(880 / 2900, 4)       # 1000 - 120 of 2900
    assert a["mean_out"] == 145.0 and a["unpriced_calls"] == 0
    main, sub = r["main_thread"], r["sub_agent"]
    assert main["calls"] == 25 and sub["calls"] == 5
    assert sub["calls_over_cap"] == 0 and sub["share_output_tokens_over_cap"] == 0.0


def test_a_cap_learned_from_earlier_months_is_applied_to_the_next(tmp_path):
    r = shape_mod.analyze(fixture(tmp_path), "2026-08-01")
    own = r["by_month"]["2026-09"]
    assert own["cap"] == 360 and own["calls_over_cap"] == 0              # in-sample: nothing cut
    oos = r["next_month_with_a_cap_learned_from_earlier_months"]["2026-09"]
    assert oos["cap"] == 120 and oos["cap_learned_from"] == ["2026-08"]
    assert oos["calls_over_cap"] == 10 and oos["share_calls_over_cap"] == 1.0
    assert oos["share_output_tokens_over_cap"] == round(1800 / 3000, 4)  # 10 * (300 - 120)


def test_the_dollar_shares_agree_with_the_token_shares_and_the_catalog(tmp_path):
    r = shape_mod.analyze(fixture(tmp_path), "2026-08-01")
    a = r["by_month"]["2026-08"]
    entry = pricing.resolve_model(MODEL, AUG)
    rt = pricing.rates_for(entry, input_tokens=100, speed=None, service_tier="standard")
    out_usd = (19 * 100 + 1000) / 1e6 * rt["out"]
    in_usd = 20 * 100 / 1e6 * rt["in"]
    cut_usd = (1000 - 120) / 1e6 * rt["out"]
    assert a["output_share_of_spend"] == round(out_usd / (out_usd + in_usd), 4)
    assert a["ceiling_saving_share_of_spend"] == round(cut_usd / (out_usd + in_usd), 4)
    wasted = 120 / 1e6 * rt["out"]                                         # the one cut turn, to the cap
    assert a["wasted_if_redone_share_of_spend"] == round(wasted / (out_usd + in_usd), 4)


def test_thresholds_and_the_zero_output_share(tmp_path):
    r = shape_mod.analyze(fixture(tmp_path), "2026-08-01")
    t = r["share_of_calls_longer_than"]
    # over 256: the ten September calls of 300 and the one August call of 1000; 1000 is not over 1024
    assert t["64"] == 1.0 and t["256"] == round(11 / 30, 4) and t["1024"] == 0.0
    assert r["share_of_calls_with_zero_output"] == 0.0


def test_it_prints_aggregates_only_and_never_an_id(tmp_path, capsys):
    assert shape_mod.main(["--events-dir", fixture(tmp_path), "--since", "2026-08-01"]) == 0
    text = capsys.readouterr().out
    assert json.loads(text)["population"]["calls"] == 30
    assert SESS not in text and "rid:" not in text


def test_a_non_integer_output_count_is_excluded_and_counted_never_silently_dropped(tmp_path):
    d = tmp_path / "events"
    d.mkdir()
    rows = [row(f"n{i}", i, 100) for i in range(10)] + [row("frac", 50, 12.5)]
    (d / "2026-08.testinst.cli.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    r = shape_mod.analyze(str(d), "2026-08-01")
    assert r["population"]["calls"] == 10 and r["population"]["excluded"] == {"non_integer_output": 1}
    assert r["all"]["calls"] == 10 and r["all"]["max"] == 100
    with pytest.raises(ValueError):
        shape_mod.cap_for([100, 12.5])


def test_an_empty_store_gives_none_not_a_crash(tmp_path):
    d = tmp_path / "empty"
    d.mkdir()
    r = shape_mod.analyze(str(d), "2026-08-01")
    assert r["population"]["calls"] == 0 and r["all"] is None and r["by_month"] == {}
