"""The shadow sentinel through the real `/v1/messages` route and the real stream sniffer.

`test_layer_shadow.py` proves the sentinel on text. This file proves the wiring: that the
sniffer feeds it only the text the model wrote, that a stream is relayed byte for byte whether the
layer is on or off, that the request the gateway sends upstream is never touched by it, and that
one row per watched stream reaches the ledger with `tokens_avoided = 0`.

The handlers are not patched. `rig` is the same real-app fixture the seam tests use: only the
upstream and the two ledger writes are replaced.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import layers  # noqa: E402
from test_layer_seam import BODY, rig  # noqa: E402,F401  (rig is a fixture, imported by name)

FENCE = "```"
SENT = "The function adds the value to the total and returns the total to the caller. "
STABLE_ANSWER = SENT * 2 + f"{FENCE}python\ndef add(t, v):\n    return t + v\n{FENCE}\n" + SENT * 4
NOVEL_ANSWER = (SENT * 2 + f"{FENCE}python\ndef add(t, v):\n    return t + v\n{FENCE}\n"
                "Remember to run the schema migration before deploying, because last week's "
                "change dropped the old index and every write will now block until it is "
                "rebuilt by hand, so schedule it outside peak hours. ")


def ev(name, obj):
    return f"event: {name}\ndata: {json.dumps(obj)}\n\n".encode()


def stream(text_pieces, *, blocks=None, stop=True, out_tokens=400):
    """An Anthropic-shaped SSE stream. `blocks` is a list of extra content_block_start dicts."""
    events = [ev("message_start", {"type": "message_start", "message": {
        "id": "msg_sh", "usage": {"input_tokens": 5, "output_tokens": 1}}})]
    i = 0
    for cb in (blocks or []):
        events.append(ev("content_block_start", {"type": "content_block_start", "index": i,
                                                 "content_block": cb}))
        i += 1
    events.append(ev("content_block_start", {"type": "content_block_start", "index": i,
                                             "content_block": {"type": "text", "text": ""}}))
    for piece in text_pieces:
        events.append(ev("content_block_delta", {"type": "content_block_delta", "index": i,
                                                 "delta": {"type": "text_delta", "text": piece}}))
    events.append(ev("content_block_stop", {"type": "content_block_stop", "index": i}))
    events.append(ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
                                       "usage": {"output_tokens": out_tokens}}))
    if stop:
        events.append(ev("message_stop", {"type": "message_stop"}))
    return events


def pieces(text, n=37):
    return [text[i:i + n] for i in range(0, len(text), n)]


@pytest.fixture()
def shadow(monkeypatch):
    monkeypatch.setattr(layers, "SHADOW_CFG", layers.ShadowConfig(enabled=True))
    layers.COUNTERS.reset()
    yield
    layers.COUNTERS.reset()


def _shadow_rows(rig):
    return [(a, kw) for a, kw in rig.layer_rows if a and a[0] == "terminate_shadow"]


def _post_stream(rig, events):
    rig.stream = events
    return rig.post({**BODY, "stream": True})


# ---- the stream is never touched --------------------------------------------

def test_a_watched_stream_is_relayed_byte_for_byte(rig, shadow):
    rig.off()
    events = stream(pieces(STABLE_ANSWER))
    r = _post_stream(rig, events)
    assert r.content == b"".join(events)


def test_the_request_sent_upstream_is_unchanged_by_the_shadow_layer(rig, shadow):
    rig.off()                                    # trim off: only the shadow layer is on
    r = _post_stream(rig, stream(pieces(STABLE_ANSWER)))
    up = rig.sent[0]
    assert up.content == json.dumps({**BODY, "stream": True,
                                     "model": r.headers["x-router-model"]}).encode()
    assert "anthropic-beta" not in up.headers


# ---- one row per watched stream, with the right verdict ---------------------

def test_a_stable_tail_after_a_closing_fence_writes_a_would_fire_row(rig, shadow):
    rig.off()
    _post_stream(rig, stream(pieces(STABLE_ANSWER), out_tokens=400))
    (args, kw), = _shadow_rows(rig)
    d = kw["detail"]
    assert kw["tokens_avoided"] == 0 and kw["basis"] == "shadow_estimate"
    assert kw["request_id"] == "req_seam" and kw["session"] == "sess-1"
    assert d["status"] == "would_fire" and d["fences"] == 2
    assert d["chars_total"] == len(STABLE_ANSWER) and d["output_tokens"] == 400
    assert d["tokens_after_est"] == d["chars_after"] // 4 and d["chars_after"] > 0
    assert layers.COUNTERS.snapshot()["shadow.would_fire"] == 1


def test_an_answer_with_something_new_after_the_fence_writes_a_no_fire_row(rig, shadow):
    rig.off()
    _post_stream(rig, stream(pieces(NOVEL_ANSWER)))
    (_, kw), = _shadow_rows(rig)
    assert kw["detail"]["status"] == "no_fire" and kw["detail"]["fire_char"] is None


def test_a_response_with_a_tool_use_block_is_skipped_never_analysed(rig, shadow):
    rig.off()
    events = stream(pieces(STABLE_ANSWER),
                    blocks=[{"type": "tool_use", "id": "toolu_1", "name": "Read", "input": {}}])
    _post_stream(rig, events)
    (_, kw), = _shadow_rows(rig)
    assert kw["detail"]["status"] == "skipped" and kw["detail"]["reason"] == "tool_use"
    assert kw["detail"]["fire_char"] is None


def test_thinking_text_is_not_fed_to_the_sentinel(rig, shadow):
    rig.off()
    events = stream(pieces(NOVEL_ANSWER), blocks=[{"type": "thinking", "thinking": ""}])
    # a thinking_delta that WOULD fire if it were counted as answer text
    think = ev("content_block_delta", {"type": "content_block_delta", "index": 0, "delta": {
        "type": "thinking_delta", "thinking": STABLE_ANSWER}})
    events.insert(2, think)
    _post_stream(rig, events)
    (_, kw), = _shadow_rows(rig)
    assert kw["detail"]["status"] == "no_fire", "thinking must not be analysed as answer text"
    assert kw["detail"]["chars_total"] == len(NOVEL_ANSWER)


def test_a_stream_that_never_reaches_message_stop_is_incomplete(rig, shadow):
    rig.off()
    _post_stream(rig, stream(pieces(STABLE_ANSWER), stop=False))
    (_, kw), = _shadow_rows(rig)
    assert kw["detail"]["status"] == "incomplete" and kw["detail"]["tokens_after_est"] is None


# ---- when it does not run ---------------------------------------------------

def test_a_request_that_does_not_stream_writes_no_shadow_row(rig, shadow):
    rig.off()
    rig.post()                                   # buffered
    assert _shadow_rows(rig) == []
    assert layers.COUNTERS.snapshot().get("shadow.not_applicable") == 1


def test_with_the_layer_off_no_shadow_row_is_written_and_no_sentinel_exists(rig, monkeypatch):
    monkeypatch.setattr(layers, "SHADOW_CFG", layers.ShadowConfig(enabled=False))
    rig.off()
    assert layers.new_sentinel() is None
    events = stream(pieces(STABLE_ANSWER))
    r = _post_stream(rig, events)
    assert r.content == b"".join(events)
    assert _shadow_rows(rig) == []


def test_shadow_and_trim_together_write_both_rows_and_the_routing_row_once(rig, shadow):
    rig.on()
    ans = ev("message_delta", {"type": "message_delta", "delta": {"stop_reason": "end_turn"},
                               "usage": {"output_tokens": 400}, "context_management": {
                                   "applied_edits": [{"type": "clear_tool_uses_20250919",
                                                      "cleared_tool_uses": 2,
                                                      "cleared_input_tokens": 12000}]}})
    events = stream(pieces(STABLE_ANSWER))
    events[-2] = ans                              # replace the plain message_delta
    _post_stream(rig, events)
    assert [a[0] for a, _ in rig.layer_rows] == ["trim", "terminate_shadow"]
    assert len(rig.routing_rows) == 1


def test_a_failing_shadow_write_cannot_stop_the_routing_row_or_the_stream(rig, shadow, monkeypatch):
    rig.off()

    def boom(*a, **kw):
        raise RuntimeError("layer ledger down")
    monkeypatch.setattr(rig.app.METRICS, "record_layer_event", boom)
    events = stream(pieces(STABLE_ANSWER))
    r = _post_stream(rig, events)
    assert r.content == b"".join(events) and len(rig.routing_rows) == 1
    assert layers.COUNTERS.snapshot()["shadow.record_error"] == 1
