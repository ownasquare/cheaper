"""`record_layer_event(token_class="out_tok")`: tokens a layer kept the model from WRITING are
valued at the output rate.

Why this file exists. `layer_events` values every avoided token at either the cache-read rate or
the fresh input rate. A layer that shortens the ANSWER (structured-output forcing, an output
budget, an early stop) saves output tokens, which the provider bills at several times the input
rate. Valuing them at the input rate understates the saving, and it did so silently: a model's
`out` rate is not an input to the old call at all. `structured_output.py` says so in its own
docstring and leaves the class to the ledger; `max_tokens_adapt.py` wrote no dollars for the same
reason. Section 7 of the six-layer spec wants tokens avoided AND dollars avoided as separate
figures per layer, so the dollar half has to be right before any display shows it.

Pinned against the catalog row for `claude-opus-4-8` (dollars per million: in 5, cacheRead 0.5,
out 25), so each assertion is a number a reader can check against `model_prices.json`.

The existing classes are pinned here too, because the change touched the branch that picks them:
`test_layer_events.py` pins cache_read and the fresh input rate, and these tests pin that the
output class did not move either of them.
"""

import copy
import os
import sqlite3
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

from metrics import Metrics  # noqa: E402

TS = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()
MODEL = "claude-opus-4-8"   # in 5, cacheRead 0.5, out 25 (dollars per million tokens)
M = 1_000_000


@pytest.fixture()
def m(tmp_path):
    return Metrics(str(tmp_path / "metrics.db"))


def _dollars(m):
    c = sqlite3.connect(m.db_path)
    try:
        return [r[0] for r in c.execute("SELECT dollars_avoided FROM layer_events ORDER BY rowid")]
    finally:
        c.close()


def test_out_tok_is_valued_at_the_served_models_output_rate(m):
    assert m.record_layer_event("structured_output", tokens_avoided=M, model=MODEL,
                                token_class="out_tok", request_id="o1", ts=TS) is True
    assert _dollars(m) == [pytest.approx(25.0)], "1M output tokens on opus-4-8 is $25, not $5"


def test_the_three_classes_give_three_different_prices_for_the_same_tokens(m):
    """A mutant that makes `out_tok` fall through to the input rate, or makes the two input
    classes collapse, turns this red: the three figures must be 25, 5 and 0.5."""
    for cls, rid in (("out_tok", "a"), ("in_tok", "b"), ("cache_read", "c")):
        m.record_layer_event("probe", tokens_avoided=M, model=MODEL, token_class=cls,
                             request_id=rid, ts=TS)
    assert _dollars(m) == [pytest.approx(25.0), pytest.approx(5.0), pytest.approx(0.5)]


def test_the_default_class_is_still_cache_read(m):
    """No caller of the old signature changes meaning: omitting `token_class` is cache_read."""
    m.record_layer_event("trim", tokens_avoided=M, model=MODEL, request_id="d1", ts=TS)
    assert _dollars(m) == [pytest.approx(0.5)]


def test_a_model_outside_the_catalog_has_unknown_output_dollars_not_zero(m):
    m.record_layer_event("structured_output", tokens_avoided=4000, model="no-such-model-xyz",
                         token_class="out_tok", request_id="u1", ts=TS)
    assert _dollars(m) == [None], "unknown is stored as unknown, never as 0"
    t = m.layer_summary()["layers"]["structured_output"]
    assert t["tokens_avoided"] == 4000 and t["dollars_avoided"] is None
    assert t["events_unpriced"] == 1


def test_layer_summary_sums_output_dollars_per_layer_and_keeps_layers_apart(m):
    m.record_layer_event("structured_output", tokens_avoided=2 * M, model=MODEL,
                         token_class="out_tok", request_id="s1", ts=TS)
    m.record_layer_event("structured_output", tokens_avoided=M, model=MODEL,
                         token_class="out_tok", request_id="s2", ts=TS)
    m.record_layer_event("trim", tokens_avoided=M, model=MODEL, token_class="cache_read",
                         request_id="s3", ts=TS)
    layers = m.layer_summary()["layers"]
    assert layers["structured_output"]["tokens_avoided"] == 3 * M
    assert layers["structured_output"]["dollars_avoided"] == pytest.approx(75.0)
    assert layers["trim"]["dollars_avoided"] == pytest.approx(0.5), \
        "an output-rate layer must not move another layer's dollars"


def _stable(summary):
    """summary() minus the two fields that are a function of the wall clock, not the ledger (the
    same helper `test_layer_events.py` uses; without it two reads a millisecond apart differ)."""
    s = copy.deepcopy(summary)
    s["timeseries"].pop("now")
    s["freshness"].pop("age_seconds")
    return s


def test_the_output_class_cannot_reach_routing_savings(m):
    """The ledger stays apart from `summary()`: an output-token layer row adds nothing to it, even
    one that shares a request id with a routed call. The output rate is the largest rate a layer row
    can carry, so this is the class most able to leak a large figure into routing if the tables met."""
    m.record(tier="haiku", model="claude-haiku-4-5", original_model="claude-opus-4-6",
             requested_tier="opus", reason="t", source="test", in_tokens=1000,
             out_tokens=100, status=200, session="s", request_id="shared-id", usage_source="body")
    before, again = _stable(m.summary()), _stable(m.summary())
    assert before == again, "control: summary() must be stable or this test proves nothing"
    assert before["timeseries"]["points"], "control: the routed call must actually be counted"
    m.record_layer_event("structured_output", tokens_avoided=9_999_999, model=MODEL, session="s",
                         token_class="out_tok", request_id="shared-id", ts=TS)
    assert _stable(m.summary()) == before, "an output-token layer event leaked into routing savings"
    assert m.layer_summary()["layers"]["structured_output"]["events"] == 1
