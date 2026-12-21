"""The `layer_events` ledger: infrastructure savings kept apart from routing savings.

The property that matters most: **a layer saving and a routing saving are on disjoint token
sets and must never meet.** Routing is priced on the tokens a call actually sent; a layer is
priced on tokens it did not send. They live in different tables and `summary()` never reads
the layer one, so no row can be counted as both. `test_summary_is_unchanged_by_layer_events`
is the control that would go red if anyone joined them.

The rest pin the write discipline copied from `Metrics.record`: idempotent on
(request_id, layer), unknown stored as unknown (a model outside the catalog is NULL dollars,
not zero), a timestamp the read path cannot render is refused and counted, and an old database
gains the table additively.
"""

import copy
import os
import sqlite3
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

from metrics import Metrics  # noqa: E402

# A fixed noon-UTC instant: the price date is the same calendar day in every real timezone
# except UTC+12 and beyond, and no promotional window opens or shuts on it.
TS = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()
MODEL = "claude-opus-4-8"   # catalog row: in 5, cacheRead 0.5 (dollars per million)


@pytest.fixture()
def m(tmp_path):
    return Metrics(str(tmp_path / "metrics.db"))


def _rows(m):
    c = sqlite3.connect(m.db_path)
    try:
        return c.execute("SELECT layer, request_id, tokens_avoided, dollars_avoided, basis "
                         "FROM layer_events ORDER BY rowid").fetchall()
    finally:
        c.close()


# ---- valuing the saving -----------------------------------------------------

def test_avoided_tokens_are_valued_at_the_served_models_cache_read_rate(m):
    assert m.record_layer_event("trim", tokens_avoided=1_000_000, model=MODEL,
                                request_id="r1", basis="gross_cache_read", ts=TS) is True
    (layer, rid, tokens, dollars, basis), = _rows(m)
    assert (layer, rid, tokens, basis) == ("trim", "r1", 1_000_000, "gross_cache_read")
    assert dollars == pytest.approx(0.5), "1M cache-read tokens on opus-4-8 is $0.50, not $5"


def test_token_class_in_values_at_the_fresh_input_rate_so_the_class_is_not_ignored(m):
    m.record_layer_event("probe", tokens_avoided=1_000_000, model=MODEL, token_class="in",
                         request_id="r2", ts=TS)
    assert _rows(m)[0][3] == pytest.approx(5.0)


def test_a_model_outside_the_catalog_stores_null_dollars_and_is_counted_unpriced(m):
    m.record_layer_event("trim", tokens_avoided=5000, model="no-such-model-xyz",
                         request_id="r3", ts=TS)
    assert _rows(m)[0][3] is None, "unknown must be stored as unknown, never as 0"
    t = m.layer_summary()["layers"]["trim"]
    assert t["events"] == 1 and t["tokens_avoided"] == 5000
    assert t["dollars_avoided"] is None and t["events_unpriced"] == 1


def test_an_event_with_no_avoided_tokens_is_not_called_unpriced(m):
    m.record_layer_event("trim", tokens_avoided=0, model="no-such-model-xyz", ts=TS)
    assert m.layer_summary()["layers"]["trim"]["events_unpriced"] == 0


# ---- idempotency ------------------------------------------------------------

def test_a_replayed_callback_is_a_noop_and_is_counted(m):
    assert m.record_layer_event("trim", tokens_avoided=10, request_id="same", ts=TS) is True
    assert m.record_layer_event("trim", tokens_avoided=10, request_id="same", ts=TS) is False
    assert len(_rows(m)) == 1 and m.layer_duplicate_suppressed == 1


def test_the_same_request_can_carry_two_different_layers(m):
    m.record_layer_event("trim", tokens_avoided=10, request_id="same", ts=TS)
    m.record_layer_event("compact", tokens_avoided=20, request_id="same", ts=TS)
    assert [r[0] for r in _rows(m)] == ["trim", "compact"]


def test_rows_with_no_request_id_are_never_deduplicated(m):
    m.record_layer_event("trim", tokens_avoided=10, ts=TS)
    m.record_layer_event("trim", tokens_avoided=10, ts=TS)
    assert len(_rows(m)) == 2


# ---- timestamps -------------------------------------------------------------

@pytest.mark.parametrize("bad", [1700000000000.0, "soon", []])
def test_a_timestamp_the_read_path_cannot_render_is_refused_and_counted(m, bad):
    with pytest.raises(ValueError):
        m.record_layer_event("trim", tokens_avoided=1, ts=bad)
    assert m.rejected_ts == 1 and _rows(m) == []


# ---- scoping and the summary ------------------------------------------------

def test_layer_summary_scopes_by_session_and_by_time(m):
    m.record_layer_event("trim", tokens_avoided=100, model=MODEL, session="a",
                         request_id="x1", ts=TS)
    m.record_layer_event("trim", tokens_avoided=300, model=MODEL, session="b",
                         request_id="x2", ts=TS + 3600)
    allr = m.layer_summary()["layers"]["trim"]
    assert allr["events"] == 2 and allr["tokens_avoided"] == 400
    a = m.layer_summary(session="a")["layers"]["trim"]
    assert a["events"] == 1 and a["tokens_avoided"] == 100
    late = m.layer_summary(since_ts=TS + 1800)["layers"]["trim"]
    assert late["events"] == 1 and late["tokens_avoided"] == 300
    assert m.layer_summary(session="nobody") == {"layers": {}}


def _stable(summary):
    """summary() minus the two fields that are a function of the wall clock, not the ledger."""
    s = copy.deepcopy(summary)
    s["timeseries"].pop("now")
    s["freshness"].pop("age_seconds")
    return s


def test_summary_is_unchanged_by_layer_events(m):
    m.record(tier="haiku", model="claude-haiku-4-5", original_model="claude-opus-4-6",
             requested_tier="opus", reason="t", source="test", in_tokens=1000,
             out_tokens=100, status=200, session="s", request_id="shared-id",
             usage_source="body")
    before, again = _stable(m.summary()), _stable(m.summary())
    assert before == again, "control: summary() must be stable or this test proves nothing"
    assert before["timeseries"]["points"], "control: the decision row must actually be counted"
    # Same request_id as the decision row, on purpose: the tables must not interact.
    m.record_layer_event("trim", tokens_avoided=9_999_999, model=MODEL, session="s",
                         request_id="shared-id", ts=TS)
    assert _stable(m.summary()) == before, "a layer event leaked into the routing savings figures"
    assert m.layer_summary()["layers"]["trim"]["events"] == 1


# ---- additive migration -----------------------------------------------------

def test_an_old_database_gains_the_table_without_touching_its_rows(tmp_path):
    path = str(tmp_path / "old.db")
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE decisions (ts REAL, tier TEXT, model TEXT, original_model TEXT, "
              "requested_tier TEXT, reason TEXT, source TEXT, in_tokens INTEGER, "
              "out_tokens INTEGER, status INTEGER)")
    c.execute("INSERT INTO decisions VALUES (1.0,'haiku','m','o','opus','r','s',5,6,200)")
    c.commit()
    c.close()
    m = Metrics(path)
    assert m.record_layer_event("trim", tokens_avoided=1, ts=TS) is True
    c = sqlite3.connect(path)
    try:
        assert c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 1
    finally:
        c.close()
