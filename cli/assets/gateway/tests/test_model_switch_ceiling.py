"""scripts/model_switch_ceiling.py: the replay arithmetic, checked against brute force and the library."""

import importlib.util
import random
import sys
import types
from pathlib import Path

import pytest

import model_switch as ms

ROOT = Path(__file__).resolve().parents[4]
SCRIPTS = ROOT / "scripts"
OPUS, SONNET = "claude-opus-5-5", "claude-sonnet-5-5"


def load():
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("model_switch_ceiling", SCRIPTS / "model_switch_ceiling.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mc = load()


def row(base=10.0, cf=4.0, sw=12.0, down=True, gap=10.0, served=OPUS, tin=100_000, out=1_000):
    r = mc.Row()
    r.served, r.tin, r.gap, r.out = served, tin, gap, out
    r.inn = r.cr = r.w5 = r.w1 = 0
    r.base, r.cf, r.sw, r.down = base, cf, sw, down
    return r


def test_the_linear_time_saving_tables_equal_a_brute_force_replay():
    rnd = random.Random(7)
    for _ in range(60):
        rows = [row(base=rnd.uniform(1, 20), cf=rnd.uniform(0, 10), sw=rnd.uniform(0, 30), down=rnd.random() < 0.7)
                for _ in range(rnd.randint(1, 12))]
        tables = mc.suffix_tables(rows)
        for k in range(len(rows)):
            total, first = 0.0, True
            for r in rows[k:]:
                if r.down:
                    total += r.base - (r.sw if first else r.cf)
                    first = False
            assert mc.saving_from(rows, tables, k) == pytest.approx(total)


def test_a_hand_session_known_answers_and_the_oracle():
    rows = [row() for _ in range(4)]
    tables = mc.suffix_tables(rows)
    assert [round(mc.saving_from(rows, tables, k), 6) for k in range(4)] == [16.0, 10.0, 4.0, -2.0]
    assert mc.evaluate_session(rows, SONNET, 1.5)["oracle"] == 16.0
    assert mc.evaluate_session([row(down=False) for _ in range(3)], SONNET, 1.5)["oracle"] == 0.0


def test_each_rule_fires_where_its_inputs_say_and_decides_on_the_past_only():
    rows = [row() for _ in range(4)]
    rows[2].gap = 400.0                                    # a cold boundary at call 2
    res = mc.evaluate_session(rows, SONNET, 1.5)
    assert res["literal"] == 10.0 and res["online_3"] == 10.0 and res["online_3_cold"] == 4.0
    assert mc.evaluate_session(rows, SONNET, 3.0)["literal"] is None          # blind ratio 2.0 < 3.0
    assert mc.first_fire(rows, mc.online_rule(3, False)) == 1
    later = [rows[0], rows[1]] + [row(base=1e6, cf=0.0, sw=1e6, gap=0.0) for _ in range(2)]
    assert mc.first_fire(later, mc.online_rule(3, False)) == 1                # the future cannot move the decision


def test_a_rule_does_not_fire_when_the_horizon_is_too_short_to_repay_the_penalty():
    rows = [row() for _ in range(4)]                       # penalty 8, steady 6: needs 2 turns
    assert mc.first_fire(rows, mc.online_rule(1, False)) is None
    assert mc.first_fire(rows, mc.online_rule(3, False)) == 1


def test_fold_totals_count_fired_and_losing_sessions():
    per = [{"oracle": 5.0, "spend": 50.0, "a": 3.0}, {"oracle": 0.0, "spend": 20.0, "a": -2.0},
           {"oracle": 1.0, "spend": 30.0, "a": None}, {"oracle": 0.0, "spend": 10.0, "a": 4.0}]
    f = mc.fold(per, ["a"])
    assert f["spend"] == 110.0 and f["sessions"] == 4
    assert f["oracle"] == {"saving": 6.0, "sessions_positive": 2}
    assert f["a"] == {"fired": 3, "net": 5.0, "lost_money": 1, "lost": -2.0}


def test_the_replay_prices_a_call_exactly_as_the_library_does():
    c = types.SimpleNamespace(served=OPUS, tin=101_100, gap=10.0, inn=100, cr=100_000, w5=1_000, w1=0, out=1_000)
    (r,) = mc.build_rows([c], SONNET, 1.0)
    s = ms.Shape(100_000, 1_000, 0, 100, 1_000)
    assert r.down is True
    assert r.base == pytest.approx(ms.turn_cost(OPUS, s))
    assert r.cf == pytest.approx(ms.turn_cost(SONNET, s))
    assert r.sw == pytest.approx(ms.turn_cost(SONNET, s, rewrite=True))
    (r2,) = mc.build_rows([c], "claude-opus-5-5", 1.0)
    assert r2.down is False and r2.cf == r2.sw == r2.base                   # a same-tier target replaces nothing


def test_model_changes_inside_a_session_are_counted_and_the_extra_rewrite_estimated():
    def call(model, gap, w5):
        return types.SimpleNamespace(served=model, tin=50_000, gap=gap, w5=w5, w1=0)
    session = [call(OPUS, None, 1_000_000), call(OPUS, 10.0, 1_000_000), call(SONNET, 10.0, 3_000_000),
               call(SONNET, 10.0, 1_000_000)]
    out = mc.model_changes([session])
    assert out["priced_calls"] == 4 and out["switch_calls"] == 1 and out["warm_switch_calls"] == 1
    assert out["excess_rewrite_usd_estimate"] == pytest.approx(3.75)          # 7.5 on the switch, 3.75 on the others


def test_an_empty_events_directory_yields_a_report_with_no_sessions(tmp_path):
    r = mc.analyze(events_dir=str(tmp_path))
    assert r["population"]["sessions"] == 0 and r["population"]["calls"] == 0
    assert set(r["targets"]) == {SONNET, "claude-haiku-5-5"}
