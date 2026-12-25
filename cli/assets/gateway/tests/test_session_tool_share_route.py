"""session_tool_share through the real `/v1/messages` route, against a mock upstream.

What this pins that the unit tests cannot: the bytes sent upstream are the same with the layer in
`shadow` as with it off; the routing row does not move; one `layer_events` row is written after the
answer (after the last byte of a stream), with nothing avoided; and a rejected request or the kill
header writes nothing.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import layers  # noqa: E402
import more_layers as ml  # noqa: E402
import pytest  # noqa: E402

BIG = "a" * 1500
USAGE = {"input_tokens": 12, "output_tokens": 3, "cache_read_input_tokens": 3000,
         "cache_creation_input_tokens": 400}
ANSWER = {"id": "msg_s", "type": "message", "role": "assistant", "content": [],
          "model": "claude-haiku-4-5", "usage": USAGE}
HDRS = {"x-api-key": "t", "anthropic-version": "2023-06-01", "content-type": "application/json",
        "x-session-id": "sess-1"}


def _call(tid, text):
    return [{"role": "assistant", "content": [
        {"type": "tool_use", "id": tid, "name": "Read", "input": {"file_path": "/a"}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]}]


BODY = {"model": "claude-opus-4-6", "max_tokens": 64,
        "messages": [{"role": "user", "content": "read it twice"}] + _call("t1", BIG) + _call("t2", BIG)}


@pytest.fixture()
def rig(monkeypatch):
    import app as app_module
    from fastapi.testclient import TestClient

    class Rig:
        stream = None
        status = 200

    r = Rig()
    r.sent, r.routing_rows, r.layer_rows = [], [], []

    def handler(request):
        if request.url.path != "/v1/messages":
            return httpx.Response(200, json={"data": []})
        r.sent.append(request)
        h = {"anthropic-request-id": "req_route"}
        if r.stream is not None:
            async def agen():
                for e in r.stream:
                    yield e
            return httpx.Response(r.status, headers={**h, "content-type": "text/event-stream"},
                                  content=agen())
        return httpx.Response(r.status, headers=h, json=ANSWER)

    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    # This file posts one conversation again and again with the switches changed in between, to test the layer's own
    # seam. Which conversation may be edited is test_stage_deadline.py's and test_conversation_plan.py's subject.
    monkeypatch.setattr(app_module.conversation_plan, "begin", lambda *a: None)
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: r.routing_rows.append(kw))
    monkeypatch.setattr(app_module.METRICS, "record_layer_event", lambda *a, **kw: r.layer_rows.append((a, kw)))
    monkeypatch.setattr(app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=False))
    for name in ("HOIST", "DELTA", "BUDGET", "PREFETCH", "CASCADE", "DECOMPOSE", "SESSION_TOOL_SHARE"):
        monkeypatch.delenv(f"CHEAPER_LAYER_{name}", raising=False)
    monkeypatch.delenv("CHEAPER_LAYERS_DISABLE", raising=False)
    ml.COUNTERS.reset()
    layers.COUNTERS.reset()
    r.client = TestClient(app_module.app)
    r.shadow = lambda: monkeypatch.setenv("CHEAPER_LAYER_SESSION_TOOL_SHARE", "shadow")
    r.post = lambda body=BODY, headers=None: r.client.post(
        "/v1/messages", headers={**HDRS, **(headers or {})}, content=json.dumps(body))
    yield r
    ml.COUNTERS.reset()
    layers.COUNTERS.reset()


def test_off_writes_no_row_and_leaves_no_counter(rig):
    rig.post()
    assert rig.layer_rows == [] and ml.COUNTERS.snapshot() == {}


def test_shadow_sends_the_same_bytes_and_one_row_with_nothing_avoided(rig):
    off = rig.post()
    off_bytes, off_row = rig.sent[-1].content, dict(rig.routing_rows[-1])
    rig.layer_rows.clear()
    rig.shadow()
    on = rig.post()
    assert rig.sent[-1].content == off_bytes, "an observer must not change one byte upstream"
    assert dict(rig.routing_rows[-1]) == off_row and on.headers["x-router-model"] == off.headers["x-router-model"]
    (args, kw), = rig.layer_rows
    assert args == ("session_tool_share",) and kw["tokens_avoided"] == 0 and kw["session"] == "sess-1"
    assert kw["request_id"] == "req_route" and kw["detail"]["dup_n"] == 1 and kw["basis"] == "shadow_estimate"
    assert ml.COUNTERS.snapshot()["session_tool_share.recorded"] == 1


def test_a_streamed_answer_is_relayed_byte_for_byte_and_the_row_follows_the_stream(rig):
    rig.shadow()
    rig.stream = [
        b'event: message_start\ndata: {"type":"message_start","message":{"id":"msg_st","usage":'
        + json.dumps(USAGE).encode() + b'}}\n\n',
        b'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn"},'
        b'"usage":{"output_tokens":9}}\n\n',
        b'event: message_stop\ndata: {"type":"message_stop"}\n\n']
    r = rig.post({**BODY, "stream": True})
    assert r.content == b"".join(rig.stream)
    (args, kw), = rig.layer_rows
    assert args == ("session_tool_share",) and kw["request_id"] == "req_route"


def test_the_kill_header_reaches_the_layer_and_is_not_forwarded(rig):
    rig.shadow()
    rig.post(headers={"x-cheaper-layers-off": "session_tool_share"})
    assert rig.layer_rows == [] and ml.COUNTERS.snapshot() == {}
    assert "x-cheaper-layers-off" not in rig.sent[-1].headers


def test_a_rejected_request_writes_no_row(rig):
    rig.shadow()
    rig.status = 500
    rig.post()
    assert rig.layer_rows == []
    assert ml.COUNTERS.snapshot()["session_tool_share.skip:upstream_status"] == 1
