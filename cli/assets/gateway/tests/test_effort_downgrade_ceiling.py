"""scripts/effort_downgrade_ceiling.py: the output-share arithmetic, on synthetic calls with hand-computed rates."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

ROOT = Path(__file__).resolve().parents[4]
SCRIPTS = ROOT / "scripts"
RATES = {"in": 4.0, "out": 20.0, "cacheRead": 0.2, "cacheWrite": 5.0, "cacheWrite1h": 8.0}


def load():
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location("effort_downgrade_ceiling", SCRIPTS / "effort_downgrade_ceiling.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


ec = load()


def resolve(model):
    return {"id": model} if model.startswith("claude-") else None


def rates(ent, input_tokens=0):
    return RATES


def call(model="claude-opus-5-5", inn=0, cr=0, w5=0, w1=0, out=0):
    return NS(served=model, inn=inn, cr=cr, w5=w5, w1=w1, out=out, tin=inn + cr + w5 + w1, sub=False)


@pytest.fixture(autouse=True)
def fake_catalog(monkeypatch):
    monkeypatch.setattr(ec.pricing, "rates_for", rates)


def test_the_output_share_known_answer():
    r = ec.summarize(ec.shares([[call(inn=1_000_000, out=1_000_000)]], resolve, rates))["all"]
    assert r == {"calls": 1, "output_tokens": 1_000_000, "output_usd": 20.0, "total_usd": 24.0,
                 "output_share": 0.8333}


def test_every_input_term_is_in_the_total_but_only_output_is_in_the_numerator():
    c = call(inn=1_000_000, cr=1_000_000, w5=1_000_000, w1=1_000_000, out=500_000)
    r = ec.summarize(ec.shares([[c]], resolve, rates))["all"]
    assert (r["output_usd"], r["total_usd"]) == (10.0, 27.2)
    assert r["output_share"] == pytest.approx(0.3676, abs=1e-4)


def test_an_unpriced_model_is_skipped_and_models_are_kept_apart():
    by = ec.shares([[call(out=10), call("mystery-1", out=99)], [call("claude-sonnet-5-5", out=5)]], resolve, rates)
    assert sorted(by) == ["claude-opus-5-5", "claude-sonnet-5-5"] and by["claude-opus-5-5"][1] == 10


def test_the_hypothetical_bound_is_q_times_output_spend_and_says_it_is_unmeasured():
    r = ec.summarize(ec.shares([[call(inn=1_000_000, out=1_000_000)]], resolve, rates))   # output $20, total $24
    assert r["ceiling_if_q"]["0.10"]["usd"] == 2.0 and r["ceiling_if_q"]["0.50"]["usd"] == 10.0
    assert r["ceiling_if_q"]["0.10"]["share_of_total"] == pytest.approx(2.0 / 24.0, abs=1e-4)
    text = ec.render({**r, "population": {"calls": 1, "sessions": 1, "sub_agent_calls_excluded": 0}})
    assert "HYPOTHETICAL" in text and "unmeasured" in text


def test_an_empty_population_does_not_divide_by_zero():
    r = ec.summarize(ec.shares([], resolve, rates))
    assert r["all"]["output_share"] is None and r["ceiling_if_q"]["0.10"]["share_of_total"] is None
