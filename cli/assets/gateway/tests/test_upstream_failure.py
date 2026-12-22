"""The provider never answers (readiness gap G04): the gateway must fail open with a typed error.

Before this change `_forward` let `httpx.ConnectError` / `httpx.ReadTimeout` escape: the harness got a
bare 500 from the gateway with no JSON body, and the failed call left no ledger row. Every test replaces
`app._client` with an httpx MockTransport whose handler raises, so the assertions are about what a
harness would actually receive. The 200 path is asserted too, so a handler that always returned the
error would not pass.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

CALLER_KEY = "sk-ant-caller-must-never-leak"
MSG_HEADERS = {"x-api-key": CALLER_KEY, "anthropic-version": "2023-06-01"}
CHAT_HEADERS = {"authorization": "Bearer sk-caller-must-never-leak"}


def msgs(**kw):
    return {"model": "claude-sonnet-4-5", "max_tokens": 16,
            "messages": [{"role": "user", "content": "say hi"}], **kw}


def chat(**kw):
    return {"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "say hi"}], **kw}


@pytest.fixture()
def gw(monkeypatch):
    import app as app_module
    from fastapi.testclient import TestClient

    state = {"raise": None, "calls": 0}

    def handler(request):
        state["calls"] += 1
        if state["raise"] is not None:
            raise state["raise"]
        return httpx.Response(200, json={
            "id": "msg_ok", "type": "message", "role": "assistant", "model": "claude-sonnet-4-5",
            "content": [{"type": "text", "text": "hi"}],
            "usage": {"input_tokens": 11, "output_tokens": 7},
            "choices": [{"message": {"content": "hi"}}]})

    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    recorded = []
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: recorded.append(kw))

    async def no_discovery(*a, **k):
        return a[1] if len(a) > 1 else {}
    monkeypatch.setattr(app_module, "_account_model_map", no_discovery)
    return TestClient(app_module.app), state, recorded


def _assert_typed_error(r, status, kind):
    assert r.status_code == status, r.text
    assert r.headers["x-cheaper-upstream-error"] == kind
    body = r.json()                      # a bare 500 has no JSON body: this raises on the old code
    assert body["type"] == "error"
    assert body["error"]["type"] == "api_error"
    assert "did not answer" in body["error"]["message"]
    # nothing from the caller's request or the exception text is echoed back
    assert "must-never-leak" not in r.text
    assert "api.anthropic.com" not in r.text and "api.openai.com" not in r.text


@pytest.mark.parametrize("stream", [False, True])
def test_messages_with_a_dead_upstream_gets_a_502_and_a_ledger_row(gw, stream):
    client, state, recorded = gw
    state["raise"] = httpx.ConnectError("connection refused")
    r = client.post("/v1/messages", json=msgs(stream=stream), headers=MSG_HEADERS)
    _assert_typed_error(r, 502, "connect")
    assert state["calls"] == 1
    assert len(recorded) == 1, recorded
    row = recorded[0]
    assert row["status"] == 502
    assert row["in_tokens"] is None and row["out_tokens"] is None, "an unanswered call has no token counts"
    assert row["usage_source"] == "estimate"


def test_a_timeout_is_a_504_with_its_own_kind(gw):
    client, state, recorded = gw
    state["raise"] = httpx.ReadTimeout("slow")
    r = client.post("/v1/messages", json=msgs(), headers=MSG_HEADERS)
    _assert_typed_error(r, 504, "timeout")
    assert [x["status"] for x in recorded] == [504]


def test_the_openai_shaped_route_fails_open_the_same_way(gw):
    client, state, recorded = gw
    state["raise"] = httpx.ConnectError("connection refused")
    r = client.post("/v1/chat/completions", json=chat(), headers=CHAT_HEADERS)
    _assert_typed_error(r, 502, "connect")
    assert [x["status"] for x in recorded] == [502]


def test_the_router_bypass_path_fails_open_too(gw):
    client, state, recorded = gw
    state["raise"] = httpx.ConnectError("connection refused")
    r = client.post("/v1/messages", json=msgs(), headers={**MSG_HEADERS, "x-router-bypass": "1"})
    _assert_typed_error(r, 502, "connect")
    # a bypassed call is forwarded raw and has no recorder of its own: nothing to assert about the ledger
    assert state["calls"] == 1


def test_a_healthy_upstream_is_untouched(gw):
    client, state, recorded = gw
    r = client.post("/v1/messages", json=msgs(), headers=MSG_HEADERS)
    assert r.status_code == 200
    assert "x-cheaper-upstream-error" not in r.headers
    assert json.loads(r.text)["id"] == "msg_ok"
    assert [x["status"] for x in recorded] == [200]
    assert recorded[0]["in_tokens"] == 11


@pytest.mark.parametrize("stream", [False, True])
def test_a_caller_that_reads_the_transport_error_still_gets_it(gw, stream):
    # `_forward_meta` marks the provider failed and re-raises, so the quota fallback can decline and
    # the caller keeps the ORIGINAL answer (test_app_meta_wiring::test_a_failing_fallback_costs_the_caller_nothing).
    # The first version of the fail-open change swallowed the error for it too and turned that 429 into
    # a 502; `fail_open=False` is how a caller that handles the error itself keeps seeing it.
    import asyncio
    import app as app_module
    client, state, recorded = gw
    state["raise"] = httpx.ConnectError("refused")
    with pytest.raises(httpx.ConnectError):
        asyncio.run(app_module._forward("https://api.anthropic.com/v1/messages", b"{}", {}, None,
                                        stream=stream, fail_open=False))
    assert recorded == [], "a re-raised failure must not also write a ledger row"


def test_the_gateway_recovers_the_moment_the_upstream_does(gw):
    client, state, recorded = gw
    state["raise"] = httpx.ConnectError("down")
    assert client.post("/v1/messages", json=msgs(), headers=MSG_HEADERS).status_code == 502
    state["raise"] = None
    assert client.post("/v1/messages", json=msgs(), headers=MSG_HEADERS).status_code == 200
    assert [x["status"] for x in recorded] == [502, 200]
