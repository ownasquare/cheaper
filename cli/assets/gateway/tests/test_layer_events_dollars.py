"""`record_layer_event(dollars_avoided=...)`: a layer's own net dollars, for a saving that is a
repricing and not "avoided tokens at one rate" (the resize layer's long-context cliff).

The default (no argument) must leave every existing caller exactly as it was, and a bad value must
never write a negative, NaN or infinite dollar: it is ignored and the computed figure stands.
"""

import math
import os
import sqlite3
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

from metrics import Metrics  # noqa: E402

TS = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()
MODEL = "claude-opus-4-8"   # cacheRead 0.5, in 5 (dollars per million)


@pytest.fixture()
def m(tmp_path):
    return Metrics(str(tmp_path / "metrics.db"))


def rows(m):
    c = sqlite3.connect(m.db_path)
    try:
        return c.execute("SELECT layer, tokens_avoided, tokens_spent, dollars_avoided, basis "
                         "FROM layer_events ORDER BY rowid").fetchall()
    finally:
        c.close()


def test_an_explicit_figure_replaces_the_computed_one(m):
    m.record_layer_event("resize", tokens_avoided=10000, dollars_avoided=0.42, model=MODEL,
                         request_id="r1", basis="cliff_counterfactual", ts=TS)
    assert rows(m) == [("resize", 10000, 0, pytest.approx(0.42), "cliff_counterfactual")]


def test_without_the_argument_nothing_changes(m):
    m.record_layer_event("trim", tokens_avoided=1_000_000, model=MODEL, request_id="r1", ts=TS)
    assert rows(m)[0][3] == pytest.approx(0.5)        # 1M cache-read tokens on opus-4-8, as before


def test_zero_is_a_real_figure_and_a_loss_row_keeps_it(m):
    m.record_layer_event("resize", tokens_spent=27000, dollars_avoided=0.0, model=MODEL,
                         request_id="r2", basis="cliff_counterfactual", ts=TS)
    assert rows(m) == [("resize", 0, 27000, 0.0, "cliff_counterfactual")]


@pytest.mark.parametrize("bad", [-0.01, float("nan"), float("inf"), float("-inf"), "x", True, [1], {}])
def test_a_value_that_is_not_a_finite_non_negative_number_is_ignored(m, bad):
    m.record_layer_event("resize", tokens_avoided=1_000_000, dollars_avoided=bad, model=MODEL,
                         request_id="r3", ts=TS)
    d = rows(m)[0][3]
    assert d == pytest.approx(0.5) and math.isfinite(d)    # the computed figure stands


def test_a_numeric_string_is_accepted_like_a_float(m):
    m.record_layer_event("resize", tokens_avoided=1, dollars_avoided="0.25", model=MODEL,
                         request_id="r4", ts=TS)
    assert rows(m)[0][3] == pytest.approx(0.25)


def test_an_explicit_figure_is_kept_even_for_a_model_outside_the_catalog(m):
    # without it the dollars would be NULL (unknown); the caller computed its own from a priced entry
    m.record_layer_event("resize", tokens_avoided=5000, dollars_avoided=0.1, model="no-such-model-xyz",
                         request_id="r5", ts=TS)
    assert rows(m)[0][3] == pytest.approx(0.1)


def test_the_summary_adds_explicit_dollars_and_counts_a_loss_row_in_tokens_spent(m):
    m.record_layer_event("resize", tokens_avoided=10000, dollars_avoided=0.42, model=MODEL,
                         request_id="r6", ts=TS)
    m.record_layer_event("resize", tokens_spent=27000, dollars_avoided=0.0, model=MODEL,
                         request_id="r7", ts=TS)
    t = m.layer_summary()["layers"]["resize"]
    assert t["events"] == 2 and t["tokens_avoided"] == 10000 and t["tokens_spent"] == 27000
    assert t["dollars_avoided"] == pytest.approx(0.42)


def test_a_replayed_request_is_still_idempotent_with_an_explicit_figure(m):
    assert m.record_layer_event("resize", tokens_avoided=1, dollars_avoided=0.3, model=MODEL,
                                request_id="dup", ts=TS) is True
    assert m.record_layer_event("resize", tokens_avoided=1, dollars_avoided=0.3, model=MODEL,
                                request_id="dup", ts=TS) is False
    assert len(rows(m)) == 1
