"""analytics.build: the pure aggregation behind GET /analytics/v1.

Takes ``Metrics.logs`` rows (already priced, both legs) and returns the contract payload
plus the counts of what it refused to include. No network, no app import.
"""

import copy
import math
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
sys.path.insert(0, os.path.dirname(__file__))
import analytics  # noqa: E402
import analytics_fixtures as fx  # noqa: E402
import pricing  # noqa: E402
from metrics import Metrics  # noqa: E402

WATERFALL_KEYS = {"modelId", "vendorFamily", "actualCost", "counterfactualCost", "savings",
                  "topEffortLevel", "topSaving"}
EFFORT_KEYS = {"vendorFamily", "effortLevel", "spend", "savings", "callCount"}


@pytest.fixture()
def seeded():
    with tempfile.TemporaryDirectory() as d:
        m = Metrics(db_path=os.path.join(d, "m.db"))
        fx.seed(m)
        rows, truncated = analytics.collect(m)
        yield m, rows, truncated


def row(served="claude-haiku-5-5", actual=3.0, cf=24.0, effort="high", **kw):
    r = {"routed_model": served, "original_model": "claude-opus-5-5",
         "actual_cost": actual, "original_cost": cf, "savings": round(cf - actual, 6),
         "unpriced_reason": "", "requested_effort": effort}
    r.update(kw)
    return r


def test_the_fixture_prices_are_what_the_hand_arithmetic_assumes():
    for model, usd in [("claude-haiku-5-5", 3.0), ("claude-sonnet-5-5", 12.0),
                       ("claude-opus-5-5", 24.0), ("kimi-k3", 18.0), ("gpt-5.5", 55.0)]:
        assert pricing.cost_of_model(model, fx.M, fx.M, at="2026-12-10") == usd, model


def test_a_seeded_ledger_yields_exactly_the_hand_computed_waterfall(seeded):
    _, rows, truncated = seeded
    payload, stats = analytics.build(rows, truncated=truncated)
    got = [(r["modelId"], r["vendorFamily"], r["actualCost"], r["counterfactualCost"],
            r["savings"], r["topEffortLevel"], r["topSaving"]) for r in payload["waterfall"]]
    assert got == fx.EXPECTED_WATERFALL


def test_effort_breakdown_is_the_requested_level_per_family(seeded):
    _, rows, _ = seeded
    payload, stats = analytics.build(rows)
    got = [(r["vendorFamily"], r["effortLevel"], r["spend"], r["savings"], r["callCount"])
           for r in payload["effortBreakdown"]]
    assert got == fx.EXPECTED_EFFORT
    # F is priced and in the waterfall, but its effort was never recorded: counted, not
    # filed under 'none' (asking for none is a different claim from "not recorded").
    assert stats["effort_not_recorded"] == 1


def test_savings_is_counterfactual_minus_actual_on_every_record(seeded):
    _, rows, _ = seeded
    for r in analytics.build(rows)[0]["waterfall"]:
        assert r["savings"] == pytest.approx(r["counterfactualCost"] - r["actualCost"], abs=1e-9)


def test_unpriceable_and_inferred_rows_are_excluded_and_counted_never_zero(seeded):
    _, rows, _ = seeded
    payload, stats = analytics.build(rows)
    assert stats["excluded"] == fx.EXPECTED_EXCLUDED
    assert stats["priced"] == 6                                  # A-F
    assert "zz-not-a-model" not in {r["modelId"] for r in payload["waterfall"]}
    # G and H would have added $3 each to haiku had they leaked in.
    haiku = next(r for r in payload["waterfall"] if r["modelId"] == "claude-haiku-5-5")
    assert haiku["actualCost"] == 9.0


def test_an_empty_ledger_reports_empty_lists_and_omits_tier_readiness():
    payload, stats = analytics.build([])
    assert payload == {"waterfall": [], "effortBreakdown": []}
    assert "tierReadiness" not in payload
    assert stats["priced"] == 0


def test_records_carry_only_contract_fields(seeded):
    _, rows, _ = seeded
    payload, _ = analytics.build(rows)
    assert set(payload) == {"waterfall", "effortBreakdown"}
    assert all(set(r) == WATERFALL_KEYS for r in payload["waterfall"])
    assert all(set(r) == EFFORT_KEYS for r in payload["effortBreakdown"])


def test_effort_level_is_never_null_because_no_registry_says_a_vendor_has_no_knob(seeded):
    _, rows, _ = seeded
    levels = {r["effortLevel"] for r in analytics.build(rows)[0]["effortBreakdown"]}
    assert levels <= {"none", "low", "medium", "high"} and None not in levels


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), -0.01])
def test_no_nan_infinity_or_negative_cost_can_be_emitted(bad):
    payload, stats = analytics.build([row(actual=bad), row(cf=bad), row()])
    assert stats["excluded"].get("invalid_cost") == 2
    blob = repr(payload)
    assert "nan" not in blob and "inf" not in blob
    assert len(payload["waterfall"]) == 1 and payload["waterfall"][0]["actualCost"] == 3.0


def test_a_served_model_with_no_vendor_family_is_excluded_and_counted():
    payload, stats = analytics.build([row(served="zzz-unknown-x"), row()])
    assert stats["excluded"] == {"no_vendor_family": 1}
    assert [r["modelId"] for r in payload["waterfall"]] == ["claude-haiku-5-5"]


def test_ids_the_page_would_drop_are_excluded_here_and_counted():
    payload, stats = analytics.build([row(served="claude-" + "x" * 80), row(served="")])
    assert payload["waterfall"] == []
    assert stats["excluded"] == {"unrepresentable_model_id": 2}


def test_lists_are_capped_at_500_keeping_the_largest_savings():
    rows = [row(served="gpt-5.5-m%03d" % i, actual=1.0, cf=1.0 + i / 10) for i in range(600)]
    payload, stats = analytics.build(rows)
    assert len(payload["waterfall"]) == 500
    assert payload["waterfall"][0]["modelId"] == "gpt-5.5-m599"
    assert "gpt-5.5-m000" not in {r["modelId"] for r in payload["waterfall"]}
    assert stats["records_dropped_by_cap"]["waterfall"] == 100


def test_build_never_mutates_the_rows_it_is_given(seeded):
    _, rows, _ = seeded
    before = copy.deepcopy(rows)
    analytics.build(rows)
    assert rows == before


def test_every_emitted_number_is_finite_and_costs_are_non_negative(seeded):
    payload, _ = analytics.build(seeded[1])
    for r in payload["waterfall"]:
        for k in ("actualCost", "counterfactualCost"):
            assert math.isfinite(r[k]) and r[k] >= 0
        assert math.isfinite(r["savings"])


class FakeMetrics:
    """Serves ``logs`` pages from a list; ``totals`` lets a test move the count mid-read."""

    def __init__(self, n, totals=None):
        self.n, self.calls, self.totals = n, 0, list(totals or [])

    def logs(self, *, limit, offset, session, include_effort):
        assert include_effort is True and session is None
        total = self.totals.pop(0) if self.totals else self.n
        self.calls += 1
        return {"rows": [{"i": i} for i in range(offset, min(offset + limit, self.n))],
                "total": total}


def test_collect_reads_every_row_when_under_the_cap():
    rows, truncated = analytics.collect(FakeMetrics(2500))
    assert len(rows) == 2500 and truncated is False


def test_collect_stops_at_the_cap_and_says_it_was_truncated():
    rows, truncated = analytics.collect(FakeMetrics(2500), cap=2000)
    assert len(rows) == 2000 and truncated is True


def test_collect_rereads_when_a_call_lands_between_pages():
    m = FakeMetrics(2500, totals=[2500, 2501])       # the count moved after page one
    rows, truncated = analytics.collect(m)
    assert m.calls > 3                               # one full read was thrown away
    assert len(rows) == 2500 and truncated is False


def test_the_coverage_header_names_priced_excluded_and_truncated():
    _, stats = analytics.build([row(), row(savings=None, unpriced_reason="non_2xx")],
                               truncated=True)
    assert analytics.coverage_header(stats) == "priced=1; excluded=non_2xx:1; truncated=1"
    assert analytics.coverage_header(analytics.build([])[1]) == "priced=0; excluded=none; truncated=0"
