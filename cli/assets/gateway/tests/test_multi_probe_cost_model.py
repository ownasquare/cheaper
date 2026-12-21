"""Known-answer tests for scripts/multi_probe_cost_model.py.

The script's tables are quoted in docs/infra-savings/2026-12-21-multi-probe-feasibility.md, so a wrong cell
steers a decision. Every expected value is worked by hand from the request shape and the quoted price
(openrouter's llama-4-scout, $0.10 in and $0.30 out per million), not copied from the script's output.
"""

import ast
import importlib.util
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "..", "..", "..", "..", "scripts", "multi_probe_cost_model.py")
sys.path.insert(0, os.path.join(HERE, "..", "app"))


@pytest.fixture(scope="module")
def cm():
    spec = importlib.util.spec_from_file_location("multi_probe_cost_model", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _row(tables, name_prefix, k):
    return next(r for r in tables["equal"] if r[0].startswith(name_prefix) and r[1] == k)


def test_the_output_heavy_cell_matches_the_hand_worked_figure(cm):
    # 200 in, 8000 out: s = 200*0.10 / (200*0.10 + 8000*0.30) = 20/2420; k=2, g=0.05:
    # overhead = s + g*(1-s) = 20/2420 + 0.05 * 2400/2420
    row = _row(cm.build(), "output-heavy", 2)
    assert row[2] == pytest.approx(20 / 2420, abs=1e-9)
    assert row[4] == pytest.approx(20 / 2420 + 0.05 * 2400 / 2420, abs=1e-9)


def test_the_harness_cell_is_all_input_and_a_full_loser_doubles_the_bill(cm):
    row = _row(cm.build(), "harness turn", 2)
    assert row[2] == pytest.approx(339_466 * 0.10 / (339_466 * 0.10 + 876 * 0.30), abs=1e-9)
    assert row[3] == pytest.approx(row[2], abs=1e-9)          # g=0: only the extra input
    assert row[6] == pytest.approx(1.0, abs=1e-9)             # g=1: k-1 = 1 whole extra call
    assert _row(cm.build(), "harness turn", 3)[6] == pytest.approx(2.0, abs=1e-9)


def test_no_meta_model_has_a_priceable_pair(cm):
    quotes = cm.build()["quotes"]
    assert len(quotes) == 7 and all(q[3] is False for q in quotes)


def test_a_hedge_at_five_percent_costs_five_percent_whatever_the_input_share(cm):
    for row in cm.build()["hedge"]:
        assert row[2] == pytest.approx(0.05)


def test_the_tables_render_and_are_deterministic(cm):
    a, b = cm.render(cm.build()), cm.render(cm.build())
    assert a == b and a.count("### ") == 5 and "| output-heavy | 2 |" in a


def test_the_script_opens_no_network_connection_or_database():
    tree = ast.parse(open(SCRIPT, encoding="utf-8").read())
    imported = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    assert not imported & {"socket", "httpx", "requests", "urllib", "http", "sqlite3", "subprocess", "metrics"}
