"""cheap_validate rows in the real ledger: a shadow row books no saving, an `on` row is valued at
the OUTPUT rate.

Why it exists: layer 3 avoids OUTPUT tokens by cancelling a finished answer. `record_layer_event`
accepts `token_class="output"` (an alias of `out_tok`) and prices it at the output rate; this pins
that the rows this layer builds use it, so an avoided output token on opus-4-8 is $25 per million
and never the $5 input rate. The ledger itself is exercised for real (a temporary SQLite file).
"""

import os
import sqlite3
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import cheap_validate as cv  # noqa: E402
from metrics import Metrics  # noqa: E402

TS = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()
MODEL = "claude-opus-4-8"   # catalog row: in 5, out 25, cacheRead 0.5 (dollars per million)


@pytest.fixture()
def m(tmp_path):
    return Metrics(str(tmp_path / "metrics.db"))


def _dollars(m):
    c = sqlite3.connect(m.db_path)
    try:
        return [r[0] for r in c.execute("SELECT dollars_avoided FROM layer_events ORDER BY rowid")]
    finally:
        c.close()


def test_the_ledger_values_the_output_class_at_the_output_rate(m):
    m.record_layer_event("validate", tokens_avoided=1_000_000, model=MODEL, token_class="output",
                         request_id="o1", basis="est_chars_div4", ts=TS)
    assert _dollars(m) == [pytest.approx(25.0)], "1M avoided output tokens on opus-4-8 is $25, not the $5 input rate"


def test_a_shadow_row_books_no_dollars_and_no_avoided_tokens(m):
    detail = {"status": "would_cancel", "tokens_after_est": 900, "judge": {"tin": 10, "tout": 2}}
    kw = cv.event_kwargs("shadow", detail, model=MODEL, request_id="s1")
    m.record_layer_event(cv.LAYER, ts=TS, **kw)
    t = m.layer_summary()["layers"][cv.LAYER]
    assert t["tokens_avoided"] == 0 and t["dollars_avoided"] in (None, 0, 0.0)
    assert t["tokens_spent"] == 12, "the judge's real spend is booked, separately"


def test_a_cancelled_row_with_a_calibrated_remainder_is_valued_at_the_output_rate(m):
    detail = {"status": "cancelled", "avoided_est": 400_000, "judge": {"tin": 0, "tout": 0}}
    kw = cv.event_kwargs("on", detail, model=MODEL, request_id="n1")
    assert kw["token_class"] == "output" and kw["basis"] == "est_calibrated"
    m.record_layer_event(cv.LAYER, ts=TS, **kw)
    t = m.layer_summary()["layers"][cv.LAYER]
    assert t["tokens_avoided"] == 400_000 and t["dollars_avoided"] == pytest.approx(10.0)


def test_a_cancelled_row_without_a_calibration_books_no_saving_and_no_dollars(m):
    detail = {"status": "cancelled", "avoided_est": None, "judge": {"tin": 900, "tout": 12}}
    kw = cv.event_kwargs("on", detail, model=MODEL, request_id="n2")
    assert kw["tokens_avoided"] == 0 and kw["basis"] == "unmeasured" and kw["tokens_spent"] == 912
    m.record_layer_event(cv.LAYER, ts=TS, **kw)
    t = m.layer_summary()["layers"][cv.LAYER]
    assert t["tokens_avoided"] == 0 and t["dollars_avoided"] in (None, 0, 0.0) and t["tokens_spent"] == 912


def test_a_stream_the_run_watched_lands_in_the_ledger_as_one_shadow_row(m):
    from validate_fixtures import FINISHED, make_run, play, stream
    run = make_run()
    play(run, stream(FINISHED))
    cv.make_on_complete(run, MODEL, "sess", lambda layer, **kw: m.record_layer_event(layer, ts=TS, **kw))(
        {"request_id": "rq-1"})
    t = m.layer_summary()["layers"][cv.LAYER]
    assert t["events"] == 1 and t["tokens_avoided"] == 0 and t["tokens_spent"] == 2712
    det = m.layer_shadow_summary(cv.LAYER)
    assert det["streams"] == 1, "the generic shadow reader sees the row too"
