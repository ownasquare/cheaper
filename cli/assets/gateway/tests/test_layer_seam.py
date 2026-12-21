"""The seam: `layers.apply_request` called from `/v1/messages`, exercised through the real route.

Every other layer test works on a function. This one drives the handler and looks at the only
thing that matters to a user: the bytes and headers the gateway actually sends upstream, and the
rows it writes afterwards. It pins five properties, in order of how badly each would hurt:

1. OFF IS A NO-OP. With the flag off the upstream body is byte-for-byte what the gateway sent
   before the seam existed (the caller's body with only `model` rewritten), and no
   `anthropic-beta` header appears. The seam must be invisible until someone turns it on.
2. ROUTING IS NEVER TOUCHED. With the flag on, the routed model, the `x-router-*` response
   headers and the routing row (`METRICS.record`) are identical to the flag-off run. A layer
   change that moved a routing decision would show here first.
3. THE CALLER'S CHOICES WIN. A `context_management` the harness sent, a request with no tools,
   and `x-router-bypass` are all forwarded untouched.
4. THE LAYER ROW IS WRITTEN FROM THE PROVIDER'S ANSWER, on the buffered and the streamed path,
   once, against the served model.
5. NO FAILURE CROSSES THE BOUNDARY. A layer write that raises cannot stop the routing row or
   break the response.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import layers  # noqa: E402

BODY = {"model": "claude-opus-4-6", "max_tokens": 8,
        "tools": [{"name": "Read", "input_schema": {"type": "object"}}],
        "messages": [{"role": "user", "content": "hi"}]}
EDIT = {"type": "clear_tool_uses_20250919", "cleared_tool_uses": 8, "cleared_input_tokens": 50000}
ANSWER = {"id": "msg_s", "type": "message", "role": "assistant", "content": [],
          "model": "claude-haiku-4-5", "usage": {"input_tokens": 12, "output_tokens": 3},
          "context_management": {"applied_edits": [EDIT]}}
HDRS = {"x-api-key": "t", "anthropic-version": "2023-06-01", "content-type": "application/json",
        "x-session-id": "sess-1"}


def _sse(events):
    async def agen():
        for e in events:
            yield e
    return agen()


@pytest.fixture()
def rig(monkeypatch):
    """The real app with its upstream replaced. Returns an object that records what was sent."""
    import app as app_module

    class Rig:
        answer = ANSWER
        stream = None        # bytes events; when set the upstream answers with a stream

    rig = Rig()
    rig.sent, rig.routing_rows, rig.layer_rows = [], [], []

    def handler(request):
        if request.url.path != "/v1/messages":
            return httpx.Response(200, json={"data": []})   # model discovery, not under test
        rig.sent.append(request)
        if rig.stream is not None:
            return httpx.Response(200, headers={"content-type": "text/event-stream",
                                                "anthropic-request-id": "req_seam"},
                                  content=_sse(rig.stream))
        return httpx.Response(200, headers={"anthropic-request-id": "req_seam"}, json=rig.answer)

    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(app_module.METRICS, "record",
                        lambda **kw: rig.routing_rows.append(kw))
    monkeypatch.setattr(app_module.METRICS, "record_layer_event",
                        lambda *a, **kw: rig.layer_rows.append((a, kw)))
    layers.COUNTERS.reset()
    from fastapi.testclient import TestClient
    rig.client = TestClient(app_module.app)
    rig.app = app_module
    rig.on = lambda **kw: monkeypatch.setattr(
        app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=True, **kw))
    rig.off = lambda: monkeypatch.setattr(
        app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=False))
    rig.post = lambda body=BODY, headers=None, raw=None: rig.client.post(
        "/v1/messages", headers={**HDRS, **(headers or {})},
        content=raw if raw is not None else json.dumps(body))
    yield rig
    layers.COUNTERS.reset()


def _upstream(rig):
    assert len(rig.sent) == 1, "exactly one upstream /v1/messages call expected"
    return rig.sent[0]


# ---- 1. off is a no-op ------------------------------------------------------

def test_off_sends_exactly_what_the_gateway_sent_before_the_seam_existed(rig):
    rig.off()
    r = rig.post()
    routed = r.headers["x-router-model"]
    up = _upstream(rig)
    assert up.content == json.dumps({**BODY, "model": routed}).encode(), \
        "flag off must change nothing but `model`"
    assert "anthropic-beta" not in up.headers
    assert rig.layer_rows == [], "nothing may be recorded while off, even if the provider answers"
    assert layers.COUNTERS.snapshot() == {"trim.disabled": 1}


# ---- 2. routing is never touched --------------------------------------------

def test_on_leaves_every_routing_fact_identical_to_off(rig):
    rig.off()
    off = rig.post()
    off_row = dict(rig.routing_rows[-1])
    rig.sent.clear()
    rig.on()
    on = rig.post()
    on_row = dict(rig.routing_rows[-1])
    assert on.headers["x-router-model"] == off.headers["x-router-model"]
    for h in ("x-router-tier", "x-router-original-model", "x-router-reason"):
        assert on.headers[h] == off.headers[h], h
    assert on_row == off_row, "the routing row must be identical with the layer on"
    assert json.loads(_upstream(rig).content)["model"] == on.headers["x-router-model"]


def test_on_adds_only_the_edit_and_the_beta(rig):
    rig.on(exclude_tools=("memory",))
    r = rig.post()
    up = _upstream(rig)
    sent = json.loads(up.content)
    expected = {**BODY, "model": r.headers["x-router-model"]}
    assert {k: v for k, v in sent.items() if k != "context_management"} == expected
    edit, = sent["context_management"]["edits"]
    assert edit["type"] == "clear_tool_uses_20250919" and edit["exclude_tools"] == ["memory"]
    assert up.headers["anthropic-beta"] == layers.BETA_CONTEXT_MANAGEMENT
    assert up.headers["x-api-key"] == "t" and up.headers["anthropic-version"] == "2023-06-01"


def test_a_beta_flag_the_harness_already_sent_is_kept(rig):
    rig.on()
    rig.post(headers={"anthropic-beta": "interleaved-thinking-2025-05-14"})
    assert _upstream(rig).headers["anthropic-beta"] == \
        f"interleaved-thinking-2025-05-14,{layers.BETA_CONTEXT_MANAGEMENT}"


# ---- 3. the caller's choices win --------------------------------------------

def test_a_request_the_layer_cannot_help_is_forwarded_untouched(rig):
    rig.on()
    no_tools = {k: v for k, v in BODY.items() if k != "tools"}
    r = rig.post(no_tools)
    assert _upstream(rig).content == json.dumps(
        {**no_tools, "model": r.headers["x-router-model"]}).encode()
    assert layers.COUNTERS.snapshot() == {"trim.no_tools": 1}


def test_the_harnesses_own_context_management_is_never_overridden(rig):
    rig.on()
    own = {**BODY, "context_management": {"edits": [{"type": "clear_thinking_20251015"}]}}
    r = rig.post(own)
    up = _upstream(rig)
    assert json.loads(up.content)["context_management"] == own["context_management"]
    assert "anthropic-beta" not in up.headers
    assert layers.COUNTERS.snapshot() == {"trim.caller_owns_context": 1}
    assert r.status_code == 200


def test_the_router_bypass_header_still_means_untouched(rig):
    rig.on()
    raw = json.dumps(BODY)
    rig.post(headers={"x-router-bypass": "1"}, raw=raw)
    up = _upstream(rig)
    assert up.content == raw.encode() and "anthropic-beta" not in up.headers
    assert layers.COUNTERS.snapshot() == {}, "a bypassed request never reaches the layers"


def test_a_body_that_is_not_json_is_forwarded_untouched(rig):
    rig.on()
    rig.post(raw="this is not json")
    assert _upstream(rig).content == b"this is not json"
    assert layers.COUNTERS.snapshot() == {}


# ---- 4. the layer row comes from the provider's answer ----------------------

def test_a_buffered_answer_writes_one_layer_row_against_the_served_model(rig):
    rig.on()
    r = rig.post()
    (args, kw), = rig.layer_rows
    assert args == ("trim",)
    assert kw["tokens_avoided"] == 50000 and kw["token_class"] == "cache_read"
    assert kw["model"] == r.headers["x-router-model"], "valued on the model that really ran"
    assert kw["request_id"] == "req_seam" and kw["session"] == "sess-1"
    assert len(rig.routing_rows) == 1
    assert layers.COUNTERS.snapshot() == {"trim.applied": 1, "trim.recorded": 1}


def test_an_answer_with_nothing_cleared_writes_no_layer_row(rig):
    rig.on()
    rig.answer = {k: v for k, v in ANSWER.items() if k != "context_management"}
    rig.post()
    assert rig.layer_rows == []
    assert layers.COUNTERS.snapshot() == {"trim.applied": 1, "trim.sent_nothing_cleared": 1}


def test_a_streamed_answer_writes_its_layer_row_after_the_stream_ends(rig):
    rig.on()
    rig.stream = [
        b'event: message_start\ndata: {"type":"message_start","message":{"id":"msg_st",'
        b'"usage":{"input_tokens":2,"output_tokens":1}}}\n\n',
        b'event: message_delta\ndata: ' + json.dumps({
            "type": "message_delta", "delta": {"stop_reason": "end_turn"},
            "usage": {"output_tokens": 9},
            "context_management": {"applied_edits": [EDIT]}}).encode() + b'\n\n',
        b'event: message_stop\ndata: {"type":"message_stop"}\n\n',
    ]
    r = rig.post({**BODY, "stream": True})
    assert r.content == b"".join(rig.stream), "the stream must be relayed byte for byte"
    (args, kw), = rig.layer_rows
    assert kw["tokens_avoided"] == 50000 and kw["request_id"] == "req_seam"
    assert len(rig.routing_rows) == 1


# ---- 5. no failure crosses the boundary -------------------------------------

def test_a_failing_layer_write_cannot_stop_the_routing_row_or_the_response(rig, monkeypatch):
    rig.on()

    def boom(*a, **kw):
        raise RuntimeError("layer ledger down")
    monkeypatch.setattr(rig.app.METRICS, "record_layer_event", boom)
    r = rig.post()
    assert r.status_code == 200 and r.json() == ANSWER
    assert len(rig.routing_rows) == 1, "the routing row must still be written"
    assert layers.COUNTERS.snapshot() == {"trim.applied": 1, "trim.record_error": 1}


def test_a_failing_routing_write_does_not_skip_the_layer_row(rig, monkeypatch):
    rig.on()

    def boom(**kw):
        raise RuntimeError("routing ledger down")
    monkeypatch.setattr(rig.app.METRICS, "record", boom)
    rig.post()
    assert len(rig.layer_rows) == 1, "the layer row is written before the routing write"
