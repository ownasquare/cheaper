"""`incremental_inject` driven through the real `/v1/messages` route, with no call of its own in `app.py`.

The layer runs only through the generic stage (`more_layers.apply_more`, catalog `ADOPTED_DIRECT`). This file
pins the bytes sent upstream, that no routing fact moves, that the per-request kill reaches the layer (the
gateway strips `x-cheaper-*` from the upstream headers), the ledger rows, and that a layer which raises, in
the request step or the completion step, can never fail the request."""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import features  # noqa: E402
import httpx  # noqa: E402
import incremental_inject as it  # noqa: E402
import layers  # noqa: E402
import more_layers as ml  # noqa: E402
import pytest  # noqa: E402

ARROW = "\u2192"
HDRS = {"x-api-key": "t", "anthropic-version": "2023-06-01", "content-type": "application/json",
        "x-session-id": "sess-it"}
USAGE = {"input_tokens": 12, "output_tokens": 3, "cache_read_input_tokens": 3000,
         "cache_creation_input_tokens": 400}
ANSWER = {"id": "msg_s", "type": "message", "role": "assistant", "content": [],
          "model": "claude-haiku-4-5", "usage": USAGE}
OPEN = {"model": "claude-opus-4-6", "max_tokens": 4096,
        "messages": [{"role": "user", "content": "Read the file and tell me what it does."}]}


def numbered(n):
    return "\n".join("%6d%sline %d of the file, some filler text to give it weight" % (i, ARROW, i)
                     for i in range(1, n + 1))


def with_results(*pairs):
    """OPEN followed by one Read per (tool_use_id, path, text)."""
    msgs = list(OPEN["messages"])
    for tid, path, text in pairs:
        msgs.append({"role": "assistant", "content": [
            {"type": "text", "text": "ok"},
            {"type": "tool_use", "id": tid, "name": "Read", "input": {"file_path": path}}]})
        msgs.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}]})
    return {**OPEN, "messages": msgs}


@pytest.fixture()
def rig(monkeypatch, tmp_path):
    import app as app_module
    from fastapi.testclient import TestClient

    class Rig:
        pass

    r = Rig()
    r.sent, r.routing_rows, r.layer_rows = [], [], []

    def handler(request):
        if request.url.path != "/v1/messages":
            return httpx.Response(200, json={"data": []})
        r.sent.append(request)
        return httpx.Response(200, headers={"anthropic-request-id": "req_seam%d" % len(r.sent)}, json=ANSWER)

    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    # This file posts one conversation again and again with the switches changed in between, to test the layer's own
    # seam. Which conversation may be edited is test_stage_deadline.py's and test_conversation_plan.py's subject.
    monkeypatch.setattr(app_module.conversation_plan, "begin", lambda *a: None)
    monkeypatch.setattr(app_module.METRICS, "record", lambda **kw: r.routing_rows.append(kw))
    monkeypatch.setattr(app_module.METRICS, "record_layer_event", lambda *a, **kw: r.layer_rows.append((a, kw)))
    monkeypatch.setattr(app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=False))
    monkeypatch.setenv(features.STORE_ENV, str(tmp_path / "features.json"))
    monkeypatch.delenv("CHEAPER_LAYER_INCREMENTAL_INJECT", raising=False)
    monkeypatch.delenv("CHEAPER_LAYERS_DISABLE", raising=False)
    monkeypatch.setattr(it, "_STATE", None)
    ml.COUNTERS.reset()
    layers.COUNTERS.reset()
    r.client = TestClient(app_module.app)
    r.env = lambda mode: monkeypatch.setenv("CHEAPER_LAYER_INCREMENTAL_INJECT", mode)
    r.post = lambda body, headers=None: r.client.post(
        "/v1/messages", headers={**HDRS, **(headers or {})}, content=json.dumps(body))
    yield r
    ml.COUNTERS.reset()
    layers.COUNTERS.reset()


def sent_body(rig, i=-1):
    return json.loads(rig.sent[i].content)


def result_text(body, k=0):
    """The text of the k-th tool_result block, in the order they appear."""
    out = [b["content"] for m in body["messages"] if isinstance(m["content"], list)
           for b in m["content"] if b.get("type") == "tool_result"]
    return out[k]


def test_off_sends_exactly_what_the_gateway_sent_before_this_seam_existed(rig):
    body = with_results(("t1", "/src/app.py", numbered(900)))
    r = rig.post(body)
    assert sent_body(rig) == {**body, "model": r.headers["x-router-model"]}
    assert rig.layer_rows == [] and it.default_state().ledgers == {}


def test_on_condenses_the_result_upstream_and_moves_no_routing_fact(rig):
    body = with_results(("t1", "/src/app.py", numbered(900)))
    off = rig.post(body)
    off_row = dict(rig.routing_rows[-1])
    rig.sent.clear()
    rig.env("on")
    rig.post(OPEN)                                          # a session's first request has no result
    rig.sent.clear()
    on = rig.post(body)
    sent = sent_body(rig)
    assert result_text(sent).startswith("[cheaper: Read result condensed") and len(result_text(sent)) < 2000
    assert result_text(body) == numbered(900), "the caller's own result is the bytes it sent"
    for h in ("x-router-tier", "x-router-model", "x-router-original-model", "x-router-reason"):
        assert on.headers[h] == off.headers[h], h
    on_row = dict(rig.routing_rows[-1])
    assert {k: v for k, v in on_row.items() if k != "request_id"} == {k: v for k, v in off_row.items() if k != "request_id"}


def test_the_per_request_kill_header_reaches_the_layer_and_is_not_forwarded(rig):
    body = with_results(("t1", "/src/app.py", numbered(900)))
    rig.env("on")
    rig.post(OPEN)
    rig.sent.clear()
    rig.post(body, headers={"x-cheaper-layers-off": "incremental_inject"})
    assert result_text(sent_body(rig)) == numbered(900)
    assert "x-cheaper-layers-off" not in rig.sent[-1].headers


def test_shadow_sends_the_same_bytes_as_off_and_still_decides(rig):
    body = with_results(("t1", "/src/app.py", numbered(900)))
    rig.post(body)
    off_bytes = rig.sent[-1].content
    rig.sent.clear()
    rig.env("shadow")
    rig.post(OPEN)
    rig.sent.clear()
    rig.post(body)
    assert rig.sent[-1].content == off_bytes
    assert it.default_state().counters["request.shadow"] == 1


def test_a_request_that_asks_for_thinking_is_left_alone(rig):
    body = {**with_results(("t1", "/src/app.py", numbered(900))), "thinking": {"type": "enabled", "budget_tokens": 2048}}
    rig.env("on")
    rig.post({**OPEN, "thinking": {"type": "enabled", "budget_tokens": 2048}})
    rig.sent.clear()
    rig.post(body)
    assert result_text(sent_body(rig)) == numbered(900)
    assert it.default_state().counters["request.skip:thinking_requested"] == 2


def test_the_ledger_rows_are_two_layers_and_the_routing_row_count_is_unchanged(rig):
    rig.env("on")
    rig.post(OPEN)
    one = with_results(("t1", "/src/a.py", numbered(900)))
    two = with_results(("t1", "/src/a.py", numbered(900)), ("t2", "/src/b.py", numbered(900)))
    rig.post(one)
    rig.post(two)
    names = [a[0] for a, kw in rig.layer_rows]
    assert names.count(it.LAYER) == 2 and names.count(it.LAYER_RESENT) == 1, names
    assert len(rig.routing_rows) == 3
    first = [kw for a, kw in rig.layer_rows if a[0] == it.LAYER][0]
    assert first["basis"] == it.BASIS_FIRST and first["tokens_avoided"] > 5000 and first["session"] == "sess-it"


def test_a_layer_that_raises_never_fails_the_request_and_the_bytes_stay_the_callers(rig, monkeypatch):
    body = with_results(("t1", "/src/app.py", numbered(900)))
    rig.post(body)
    off_bytes = rig.sent[-1].content
    rig.sent.clear()
    rig.env("on")

    def boom(*a, **kw):
        raise RuntimeError("layer fault")

    monkeypatch.setattr(it, "pre_forward", boom)
    r = rig.post(body)
    assert r.status_code == 200 and rig.sent[-1].content == off_bytes
    assert not [a for a, kw in rig.layer_rows if a[0].startswith("incremental_inject")]


def test_a_completion_step_that_raises_never_fails_the_request(rig, monkeypatch):
    body = with_results(("t1", "/src/app.py", numbered(900)))
    rig.env("on")

    def boom(*a, **kw):
        raise RuntimeError("layer fault")

    monkeypatch.setattr(it, "post_usage", boom)
    rig.post(OPEN)
    r = rig.post(body)
    assert r.status_code == 200 and result_text(sent_body(rig)).startswith("[cheaper: Read result condensed")
