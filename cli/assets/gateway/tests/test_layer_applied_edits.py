"""`_forward` carries the provider's `applied_edits` to the completion callback, unchanged bytes.

The provider reports what context editing cleared in `context_management.applied_edits`:
inside the JSON body on a buffered call, and on the final `message_delta` event on a stream
(not inside `usage`). The layers read it from the `usage` dict `_forward` hands to
`on_complete`, so this file pins three things:

1. it arrives, on both paths, normalised;
2. it never disturbs the usage numbers or the proxied bytes (the sniffer only observes);
3. its absence, or garbage in its place, leaves `usage` without the key and the response
   intact -- an observer must never be able to break the response it is watching.

The handlers are not edited and not patched: `_forward` is spied on at module level, so this
runs against the real handlers exactly as they are.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

CLEARED = {"type": "clear_tool_uses_20250919", "cleared_tool_uses": 8,
           "cleared_input_tokens": 50000}
NORMALISED = [{"type": "clear_tool_uses_20250919", "cleared_tool_uses": 8,
               "cleared_thinking_turns": 0, "cleared_input_tokens": 50000}]


def _sse(events):
    async def agen():
        for e in events:
            yield e
    return agen()


@pytest.fixture()
def completed(monkeypatch):
    """Every `usage` dict `_forward` hands to its completion callback, in order."""
    import app as app_module
    seen = []
    real = app_module._forward

    async def spy(*args, **kw):
        cb = kw.get("on_complete")

        def wrapped(usage):
            seen.append(dict(usage))
            if cb:
                cb(usage)
        kw["on_complete"] = wrapped
        return await real(*args, **kw)

    monkeypatch.setattr(app_module, "_forward", spy)
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: None)
    return seen


def _client(monkeypatch, handler):
    import app as app_module
    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    from fastapi.testclient import TestClient
    return TestClient(app_module.app)


def _post(c, stream=False):
    return c.post("/v1/messages",
                  headers={"x-api-key": "t", "anthropic-version": "2023-06-01"},
                  json={"model": "claude-opus-4-6", "max_tokens": 8, "stream": stream,
                        "messages": [{"role": "user", "content": "hi"}]})


def _stream(delta):
    return [
        b'event: message_start\n'
        b'data: {"type":"message_start","message":{"id":"msg_1","usage":'
        b'{"input_tokens":2,"cache_read_input_tokens":4000,"output_tokens":1}}}\n\n',
        b'event: message_delta\n'
        b'data: ' + json.dumps(delta).encode() + b'\n\n',
        b'event: message_stop\ndata: {"type":"message_stop"}\n\n',
    ]


# ---- buffered ---------------------------------------------------------------

def test_buffered_response_carries_applied_edits_and_leaves_usage_alone(monkeypatch, completed):
    body = {"id": "msg_b", "type": "message", "role": "assistant", "content": [],
            "model": "claude-haiku-4-5",
            "usage": {"input_tokens": 12, "output_tokens": 313},
            "context_management": {"applied_edits": [CLEARED]}}
    c = _client(monkeypatch, lambda req: httpx.Response(200, json=body))
    r = _post(c)
    assert r.status_code == 200 and r.json() == body, "the response must be passed through"
    assert len(completed) == 1
    u = completed[0]
    assert u["applied_edits"] == NORMALISED
    assert u["input_tokens"] == 12 and u["output_tokens"] == 313 and u["usage_source"] == "body"


def test_buffered_response_without_the_block_has_no_key(monkeypatch, completed):
    c = _client(monkeypatch, lambda req: httpx.Response(
        200, json={"id": "m", "content": [], "usage": {"input_tokens": 1, "output_tokens": 2}}))
    _post(c)
    assert "applied_edits" not in completed[0]


@pytest.mark.parametrize("junk", ["nope", [], {"applied_edits": 5}, {"applied_edits": [3]}])
def test_buffered_garbage_in_the_block_never_breaks_the_response(monkeypatch, completed, junk):
    body = {"id": "m", "content": [], "usage": {"input_tokens": 1, "output_tokens": 2},
            "context_management": junk}
    c = _client(monkeypatch, lambda req: httpx.Response(200, json=body))
    r = _post(c)
    assert r.status_code == 200 and r.json() == body
    assert "applied_edits" not in completed[0]


# ---- streamed ---------------------------------------------------------------

def test_streamed_final_message_delta_carries_applied_edits_bytes_untouched(monkeypatch, completed):
    events = _stream({"type": "message_delta", "delta": {"stop_reason": "end_turn"},
                      "usage": {"output_tokens": 313},
                      "context_management": {"applied_edits": [CLEARED]}})
    c = _client(monkeypatch, lambda req: httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=_sse(events)))
    r = _post(c, stream=True)
    assert b"".join(events) == r.content, "the sniffer only observes"
    assert len(completed) == 1
    u = completed[0]
    assert u["applied_edits"] == NORMALISED
    assert u["output_tokens"] == 313 and u["cache_read"] == 4000 and u["usage_source"] == "body"


def test_streamed_applied_edits_survive_one_byte_chunks(monkeypatch, completed):
    events = _stream({"type": "message_delta", "delta": {}, "usage": {"output_tokens": 7},
                      "context_management": {"applied_edits": [CLEARED]}})
    whole = b"".join(events)
    pieces = [whole[i:i + 1] for i in range(len(whole))]
    c = _client(monkeypatch, lambda req: httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=_sse(pieces)))
    _post(c, stream=True)
    assert completed[0]["applied_edits"] == NORMALISED


def test_a_stream_with_no_context_management_has_no_key(monkeypatch, completed):
    events = _stream({"type": "message_delta", "delta": {}, "usage": {"output_tokens": 7}})
    c = _client(monkeypatch, lambda req: httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=_sse(events)))
    _post(c, stream=True)
    assert "applied_edits" not in completed[0]
    assert completed[0]["output_tokens"] == 7


def test_the_last_message_delta_that_carries_edits_wins(monkeypatch, completed):
    first = {"type": "message_delta", "delta": {}, "usage": {"output_tokens": 1},
             "context_management": {"applied_edits": [dict(CLEARED, cleared_input_tokens=1)]}}
    last = {"type": "message_delta", "delta": {}, "usage": {"output_tokens": 9},
            "context_management": {"applied_edits": [CLEARED]}}
    events = _stream(first)[:2] + [b'event: message_delta\ndata: ' + json.dumps(last).encode()
                                   + b'\n\n']
    c = _client(monkeypatch, lambda req: httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=_sse(events)))
    _post(c, stream=True)
    assert completed[0]["applied_edits"] == NORMALISED


def test_the_openai_compatible_route_is_not_given_the_key_by_accident(monkeypatch, completed):
    c = _client(monkeypatch, lambda req: httpx.Response(
        200, json={"id": "c", "choices": [], "usage": {"prompt_tokens": 5, "completion_tokens": 7}}))
    c.post("/v1/chat/completions", headers={"authorization": "Bearer t"},
           json={"model": "gpt-4o", "max_tokens": 8,
                 "messages": [{"role": "user", "content": "hi"}]})
    assert "applied_edits" not in completed[0]
