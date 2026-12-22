"""The stage must be able to book what an adopted layer applied.

`loop_unroll`, `partial_eval` and `substring_hoist` guard their `post_usage` on `usage.get("usage_source") == "body"`,
and the generic stage handed them a normalised dict that did not carry that key, so they returned before booking and
no ledger row could ever exist for them (read in the per-feature evidence survey). The per-call record shows such a
layer as applied with an estimate and no booked row; this pins the repair at the stage, where it belongs.
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import layer_kit as lk  # noqa: E402,F401
import more_layers as ml  # noqa: E402
import test_loop_unroll as t  # noqa: E402

USAGE = {"status": 200, "usage_source": "body", "input_tokens": 1000, "output_tokens": 5, "cache_read": 0,
         "cache_create_5m": 0, "cache_create_1h": 0, "request_id": "req_book_1", "message_id": "msg_1"}


def _run(usage):
    body = t.req(t.user("Please explain this code:\n" + t.fenced()))
    calls = []

    def rec(layer, **kw):
        calls.append((layer, kw))
        return True
    out, _h, done = ml.apply_more(body, {}, req_headers={}, session="s1", model="claude-x", record_event=rec,
                                  env=t.ON)
    assert out is not body, "the fixture must make loop_unroll APPLY, or this test proves nothing"
    done(usage)
    return calls


def test_an_adopted_layer_that_applied_books_its_row_through_the_stage():
    calls = _run(USAGE)
    assert [c[0] for c in calls] == ["loop_unroll"], calls
    kw = calls[0][1]
    assert kw["tokens_avoided"] >= 1 and kw["tokens_spent"] == 0 and kw["request_id"] == "req_book_1"


def test_a_failed_call_still_books_nothing():
    assert _run({**USAGE, "status": 500}) == []


def test_an_estimated_usage_call_still_books_nothing():
    assert _run({**USAGE, "usage_source": "estimate"}) == []
