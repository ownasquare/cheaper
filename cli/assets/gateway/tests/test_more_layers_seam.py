"""The second call in `messages()`: `more_layers.apply_more`, driven through the real route.

What the trim seam's test pins for one layer, this pins for the "more" layers: the bytes sent
upstream, the routing facts, the rows written, and that no failure crosses the boundary.
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import delta_context  # noqa: E402
import hoist  # noqa: E402
import httpx  # noqa: E402
import layers  # noqa: E402
import more_layers as ml  # noqa: E402
import prefetch  # noqa: E402
import pytest  # noqa: E402

NOTE = "Please summarize this note: the quarterly numbers were flat and the team shipped two features."
# The gateway routes this to a current model, which can think unasked, so `budget` needs thinking disabled.
BODY = {"model": "claude-opus-4-6", "max_tokens": 4096, "thinking": {"type": "disabled"},
        "messages": [{"role": "user", "content": NOTE}]}
HDRS = {"x-api-key": "t", "anthropic-version": "2023-06-01", "content-type": "application/json",
        "x-session-id": "sess-1"}
USAGE = {"input_tokens": 12, "output_tokens": 3, "cache_read_input_tokens": 3000,
         "cache_creation_input_tokens": 400}
ANSWER = {"id": "msg_s", "type": "message", "role": "assistant", "content": [],
          "model": "claude-haiku-4-5", "usage": USAGE}


def big(k, chunk=9000):
    """A growing transcript; big(k + 1) extends big(k). About 3k tokens per turn."""
    msgs = []
    for i in range(k):
        msgs.append({"role": "user", "content": [{"type": "text", "text": f"u{i} " + "x" * chunk}]})
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": f"a{i} " + "y" * chunk}]})
    msgs.append({"role": "user", "content": [{"type": "text", "text": f"u{k} " + "x" * chunk}]})
    return {"model": "claude-opus-4-6", "max_tokens": 64, "messages": msgs}


@pytest.fixture()
def rig(monkeypatch):
    import app as app_module
    from fastapi.testclient import TestClient

    class Rig:
        answer = ANSWER
        stream = None

    r = Rig()
    r.sent, r.routing_rows, r.layer_rows = [], [], []

    def handler(request):
        if request.url.path != "/v1/messages":
            return httpx.Response(200, json={"data": []})
        r.sent.append(request)
        if r.stream is not None:
            async def agen():
                for e in r.stream:
                    yield e
            return httpx.Response(200, headers={"content-type": "text/event-stream",
                                                "anthropic-request-id": "req_seam"}, content=agen())
        return httpx.Response(200, headers={"anthropic-request-id": "req_seam"}, json=r.answer)

    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    # This file posts one conversation again and again with the switches changed in between, to test the layer's own
    # seam. Which conversation may be edited is test_stage_deadline.py's and test_conversation_plan.py's subject.
    monkeypatch.setattr(app_module.conversation_plan, "begin", lambda *a: None)
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: r.routing_rows.append(kw))
    monkeypatch.setattr(app_module.METRICS, "record_layer_event", lambda *a, **kw: r.layer_rows.append((a, kw)))
    monkeypatch.setattr(app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=False))
    for mod in (hoist, delta_context, prefetch):
        monkeypatch.setattr(mod, "_DEFAULT", None)
    for name in ("HOIST", "DELTA", "BUDGET", "PREFETCH", "CASCADE", "DECOMPOSE"):
        monkeypatch.delenv(f"CHEAPER_LAYER_{name}", raising=False)
    monkeypatch.delenv("CHEAPER_LAYERS_DISABLE", raising=False)
    ml.COUNTERS.reset()
    layers.COUNTERS.reset()
    r.client, r.app = TestClient(app_module.app), app_module
    r.env = lambda **kw: [monkeypatch.setenv(f"CHEAPER_LAYER_{k.upper()}", v) for k, v in kw.items()]
    r.post = lambda body=BODY, headers=None: r.client.post(
        "/v1/messages", headers={**HDRS, **(headers or {})}, content=json.dumps(body))
    yield r
    ml.COUNTERS.reset()
    layers.COUNTERS.reset()


def upstream(rig, i=-1):
    return rig.sent[i]


def last_block_text(sent):
    c = json.loads(sent.content)["messages"][-1]["content"]
    return c if isinstance(c, str) else c[-1]["text"]


def test_off_sends_exactly_what_the_gateway_sent_before_this_seam_existed(rig):
    r = rig.post()
    up = upstream(rig)
    assert up.content == json.dumps({**BODY, "model": r.headers["x-router-model"]}).encode()
    assert rig.layer_rows == [] and ml.COUNTERS.snapshot() == {}
    assert layers.COUNTERS.snapshot() == {"trim.disabled": 1}, "the trim seam's own counts are untouched"


def test_budget_on_changes_only_the_last_turn_and_no_routing_fact(rig):
    off = rig.post()
    off_row = dict(rig.routing_rows[-1])
    rig.sent.clear()
    rig.env(budget="on")
    on = rig.post()
    assert on.headers["x-router-model"] == off.headers["x-router-model"]
    for h in ("x-router-tier", "x-router-original-model", "x-router-reason"):
        assert on.headers[h] == off.headers[h], h
    assert dict(rig.routing_rows[-1]) == off_row, "the routing row must not move"
    sent = json.loads(upstream(rig).content)
    assert sent["messages"][0]["content"] == NOTE + "\n\n" + "Keep your answer concise: aim for no more than about 400 tokens."
    assert {k: v for k, v in sent.items() if k != "messages"} == {
        **{k: v for k, v in BODY.items() if k != "messages"}, "model": on.headers["x-router-model"]}
    assert ml.COUNTERS.snapshot()["budget.apply"] == 1 and rig.layer_rows == []


def test_the_per_request_kill_header_actually_reaches_the_layer_and_is_not_forwarded(rig):
    rig.env(budget="on")
    rig.post(headers={"x-cheaper-layers-off": "budget"})
    killed = upstream(rig)
    assert killed.content == json.dumps({**BODY, "model": json.loads(killed.content)["model"]}).encode()
    assert "x-cheaper-layers-off" not in killed.headers
    assert ml.COUNTERS.snapshot() == {}
    rig.post()                                                        # control: without it the hint is there
    assert "Keep your answer concise" in last_block_text(upstream(rig))


def test_the_output_budget_header_override_reaches_the_layer(rig):
    rig.env(budget="on")
    rig.post(headers={"x-cheaper-output-budget": "250"})
    assert "about 250 tokens" in last_block_text(upstream(rig))


def test_delta_marks_the_second_call_and_writes_one_row_from_the_providers_answer(rig):
    rig.env(delta="on")
    rig.post(big(3))
    assert rig.layer_rows == [] and "cache_control" not in upstream(rig).content.decode()
    r = rig.post(big(4))
    sent = json.loads(upstream(rig).content)
    assert sent["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    (args, kw), = rig.layer_rows
    assert args == ("delta",) and kw["tokens_avoided"] == 2600 and kw["tokens_spent"] == 0
    assert kw["token_class"] == "in_tok" and kw["basis"] == "net_cache_estimate"
    assert kw["model"] == r.headers["x-router-model"] and kw["request_id"] == "req_seam"
    assert kw["session"] == "sess-1" and len(rig.routing_rows) == 2


def test_a_streamed_answer_writes_its_row_after_the_stream_and_relays_it_byte_for_byte(rig):
    rig.env(delta="on")
    rig.post(big(3))
    rig.stream = [
        b'event: message_start\ndata: {"type":"message_start","message":{"id":"msg_st","usage":'
        + json.dumps(USAGE).encode() + b'}}\n\n',
        b'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn"},'
        b'"usage":{"output_tokens":9}}\n\n',
        b'event: message_stop\ndata: {"type":"message_stop"}\n\n']
    r = rig.post({**big(4), "stream": True})
    assert r.content == b"".join(rig.stream)
    (args, kw), = rig.layer_rows
    assert args == ("delta",) and kw["tokens_avoided"] == 2600 and kw["request_id"] == "req_seam"


def test_a_bypassed_request_never_reaches_the_layers(rig):
    rig.env(budget="on", delta="on", hoist="on")
    raw = json.dumps(BODY)
    rig.client.post("/v1/messages", headers={**HDRS, "x-router-bypass": "1"}, content=raw)
    assert upstream(rig).content == raw.encode() and ml.COUNTERS.snapshot() == {}


def test_a_failing_layer_write_cannot_stop_the_routing_row_or_the_response(rig, monkeypatch):
    rig.env(delta="on")
    rig.post(big(3))

    def boom(*a, **kw):
        raise RuntimeError("layer ledger down")
    monkeypatch.setattr(rig.app.METRICS, "record_layer_event", boom)
    r = rig.post(big(4))
    assert r.status_code == 200 and r.json() == ANSWER
    assert len(rig.routing_rows) == 2 and ml.COUNTERS.snapshot()["more.record_error"] == 1


def test_a_failing_routing_write_does_not_skip_the_layer_row(rig, monkeypatch):
    rig.env(delta="on")
    rig.post(big(3))
    monkeypatch.setattr(rig.app.METRICS, "record", lambda **kw: (_ for _ in ()).throw(RuntimeError("x")))
    rig.post(big(4))
    assert len(rig.layer_rows) == 1, "the layer row is written before the routing write"


def test_with_the_trim_seam_on_the_cache_layers_stand_down(rig, monkeypatch):
    rig.env(delta="on")
    monkeypatch.setattr(rig.app, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=True))
    tools = [{"name": "Read", "input_schema": {"type": "object"}}]
    rig.post({**big(3), "tools": tools})
    rig.post({**big(4), "tools": tools})
    sent = json.loads(upstream(rig).content)
    assert "context_management" in sent, "control: the trim edit really rode on this request"
    assert "cache_control" not in upstream(rig).content.decode()
    assert ml.COUNTERS.snapshot()["more.cache_skipped_trim_active"] == 2
