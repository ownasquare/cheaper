"""`Metrics.layer_shadow_summary`: reading a shadow layer's hypothetical numbers back.

The summary answers the one question the shadow layer exists for: of the output the model wrote,
how much came after the moment the sentinel would have cut? The tests pin that it reads the right
rows, that it keeps skipped and incomplete streams out of the denominator (a tool_use answer says
nothing about whether cutting a prose answer would save anything), that nothing in it is a saving,
and that a bad row is counted instead of crashing the report.
"""

import copy
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

from metrics import Metrics  # noqa: E402

TS = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc).timestamp()
MODEL = "claude-opus-4-8"


@pytest.fixture()
def m(tmp_path):
    return Metrics(str(tmp_path / "metrics.db"))


def fire(chars_total, chars_after, out_tokens):
    return {"status": "would_fire", "reason": "fence_closed_and_tail_stable", "fences": 2,
            "chars_total": chars_total, "fire_char": chars_total - chars_after,
            "chars_after": chars_after, "tokens_after_est": chars_after // 4,
            "output_tokens": out_tokens}


def nofire(chars_total, out_tokens):
    return {"status": "no_fire", "reason": "signals_not_both_met", "fences": 0,
            "chars_total": chars_total, "fire_char": None, "chars_after": None,
            "tokens_after_est": None, "output_tokens": out_tokens}


def put(m, n, detail, session="s", layer="terminate_shadow", ts=TS):
    m.record_layer_event(layer, tokens_avoided=0, model=MODEL, request_id=f"rid-{layer}-{n}",
                         session=session, basis="shadow_estimate", detail=detail, ts=ts + n)


def test_it_totals_what_would_have_followed_the_cut_over_the_analysed_streams(m):
    put(m, 1, fire(4000, 800, 1000))        # 200 est tokens after the cut
    put(m, 2, fire(2000, 400, 500))         # 100
    put(m, 3, nofire(3000, 750))
    s = m.layer_shadow_summary()
    assert s["streams"] == 3 and s["analysed"] == 3
    assert s["would_fire"] == 2 and s["no_fire"] == 1
    assert s["chars_total"] == 9000 and s["chars_after"] == 1200
    assert s["tokens_after_est"] == 300 and s["output_tokens"] == 2250
    assert s["share_of_analysed_output"] == pytest.approx(300 / 2250)


def test_skipped_and_incomplete_streams_are_counted_but_never_enter_the_share(m):
    put(m, 1, fire(4000, 800, 1000))
    put(m, 2, {"status": "skipped", "reason": "tool_use", "output_tokens": 9000})
    put(m, 3, {"status": "skipped", "reason": "tool_use", "output_tokens": 9000})
    put(m, 4, {"status": "skipped", "reason": "too_long", "output_tokens": 50000})
    put(m, 5, {"status": "incomplete", "reason": "stream_not_finished", "output_tokens": 70})
    s = m.layer_shadow_summary()
    assert s["streams"] == 5 and s["analysed"] == 1 and s["incomplete"] == 1
    assert s["skipped"] == {"tool_use": 2, "too_long": 1}
    assert s["output_tokens"] == 1000, "only analysed streams are in the denominator"
    assert s["share_of_analysed_output"] == pytest.approx(200 / 1000)


def test_a_row_that_is_not_readable_is_counted_not_fatal(m):
    put(m, 1, fire(4000, 800, 1000))
    m.record_layer_event("terminate_shadow", tokens_avoided=0, request_id="no-detail", ts=TS + 2)
    put(m, 3, ["a", "list", "not", "a", "dict"])
    put(m, 4, {"status": "something_new"})
    s = m.layer_shadow_summary()
    assert s["streams"] == 4 and s["unreadable"] == 3 and s["analysed"] == 1


def test_an_empty_ledger_gives_zeros_and_no_share_rather_than_a_division_error(m):
    s = m.layer_shadow_summary()
    assert s["streams"] == 0 and s["share_of_analysed_output"] is None
    put(m, 1, nofire(100, 0))                # analysed, but the provider reported no output tokens
    assert m.layer_shadow_summary()["share_of_analysed_output"] is None


def test_it_scopes_by_session_and_by_time_and_ignores_other_layers(m):
    put(m, 1, fire(4000, 800, 1000), session="a")
    put(m, 2, fire(2000, 400, 500), session="b", ts=TS + 7200)
    put(m, 3, fire(9999, 9999, 9999), layer="trim")          # not a shadow layer
    assert m.layer_shadow_summary()["streams"] == 2
    assert m.layer_shadow_summary(session="a")["tokens_after_est"] == 200
    assert m.layer_shadow_summary(since_ts=TS + 3600)["tokens_after_est"] == 100
    assert m.layer_shadow_summary(session="nobody")["streams"] == 0


# ---- the property that matters: a shadow row is never a saving ---------------

def test_shadow_rows_add_no_tokens_and_no_dollars_to_the_layer_savings(m):
    put(m, 1, fire(4000, 800, 1000))
    put(m, 2, fire(2000, 400, 500))
    t = m.layer_summary()["layers"]["terminate_shadow"]
    assert t["events"] == 2
    assert t["tokens_avoided"] == 0 and t["calls_avoided"] == 0
    assert not t["dollars_avoided"], "a shadow row must never carry a dollar saving"
    assert t["events_unpriced"] == 0, "zero avoided tokens is not an unpriced event"


def _stable(summary):
    s = copy.deepcopy(summary)
    s["timeseries"].pop("now")
    s["freshness"].pop("age_seconds")
    return s


def test_routing_savings_are_unchanged_by_shadow_rows(m):
    m.record(tier="haiku", model="claude-haiku-4-5", original_model="claude-opus-4-6",
             requested_tier="opus", reason="t", source="test", in_tokens=1000, out_tokens=100,
             status=200, session="s", request_id="shared", usage_source="body")
    before = _stable(m.summary())
    assert before == _stable(m.summary()), "control: summary() must be stable"
    assert before["timeseries"]["points"], "control: the decision row is counted"
    put(m, 1, fire(4000, 800, 1000))
    put(m, 2, fire(4000, 800, 1000), layer="terminate_shadow")
    assert _stable(m.summary()) == before


def test_the_detail_survives_the_ledger_round_trip_unchanged(m):
    d = fire(4000, 800, 1000)
    put(m, 1, d)
    c = sqlite3.connect(m.db_path)
    try:
        (raw,), = c.execute("SELECT detail FROM layer_events WHERE layer='terminate_shadow'").fetchall()
    finally:
        c.close()
    assert json.loads(raw) == d
