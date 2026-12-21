"""The phase-A learning seam, end to end through the real handlers (mocked upstream).

THIS FILE ONLY PASSES WHEN `docs/learning-loop/2026-12-21-learning-seam.patch` HAS BEEN APPLIED to
app.py. It ships INSIDE that patch and is not in the tree until the decide-path owner applies it
(board hard rule 1: the handlers that call decide() are theirs to edit).
"""

import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import httpx  # noqa: E402
import pytest  # noqa: E402

import learning_store as L  # noqa: E402

FIRST = "please refactor the payment module so the retry logic lives in one place and add tests"
OTHER = "what is the capital of australia and how many people live there roughly today"


@pytest.fixture()
def gw(monkeypatch, tmp_path):
    import app as app_module

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        try:
            captured["body"] = json.loads(request.content.decode())
        except Exception:
            captured["body"] = None
        return httpx.Response(200, json={
            "id": "msg_1", "type": "message", "role": "assistant", "model": "m",
            "content": [{"type": "text", "text": "ok"}],
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}],
            "usage": {"input_tokens": 5, "output_tokens": 2}})

    monkeypatch.setattr(app_module, "_client",
                        httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setenv(L.ENV_DB, str(tmp_path / "learning.db"))
    monkeypatch.delenv(L.ENV_MODE, raising=False)
    L._stores.clear()
    from fastapi.testclient import TestClient
    client = TestClient(app_module.app)
    client.upstream = captured          # the body that actually left for the provider
    return client, tmp_path / "learning.db"


def post(client, *texts, model="claude-opus-4-6"):
    msgs = []
    for i, t in enumerate(texts):
        msgs.append({"role": "user", "content": t})
        if i < len(texts) - 1:
            msgs.append({"role": "assistant", "content": "ok"})
    return client.post("/v1/messages",
                       headers={"x-api-key": "test", "anthropic-version": "2023-06-01"},
                       json={"model": model, "max_tokens": 16, "messages": msgs})


def test_default_is_off_and_creates_no_database(gw):
    client, db = gw
    r = post(client, FIRST)
    assert r.status_code == 200
    assert r.headers.get("x-router-tier")            # the router still routed
    assert not db.exists()


def test_record_mode_writes_the_turn_with_the_served_tier_and_status(gw, monkeypatch):
    client, db = gw
    monkeypatch.setenv(L.ENV_MODE, "record")
    r = post(client, FIRST)
    assert r.status_code == 200
    rows = L.get_store(dict(os.environ)).rows()
    assert len(rows) == 1
    assert rows[0]["tier"] == r.headers["x-router-tier"]
    assert rows[0]["model"] == r.headers["x-router-model"]
    assert rows[0]["family"] == "anthropic" and rows[0]["status"] == 200


def test_the_second_turn_closes_the_first(gw, monkeypatch):
    client, db = gw
    monkeypatch.setenv(L.ENV_MODE, "record")
    post(client, FIRST)
    post(client, FIRST, OTHER)
    rows = L.get_store(dict(os.environ)).rows()
    assert [r["turn_idx"] for r in rows] == [0, 1]
    assert rows[0]["sim_next"] is not None and rows[0]["sim_next"] <= 0.25


def test_recording_never_changes_the_response_or_the_routing(gw, monkeypatch):
    client, _db = gw
    off = post(client, FIRST)
    monkeypatch.setenv(L.ENV_MODE, "record")
    on = post(client, FIRST)
    for h in ("x-router-tier", "x-router-model", "x-router-reason"):
        assert off.headers.get(h) == on.headers.get(h), h
    assert off.json() == on.json()


def test_a_failing_store_does_not_fail_the_request(gw, monkeypatch):
    client, _db = gw
    monkeypatch.setenv(L.ENV_MODE, "record")

    def boom(*a, **k):
        raise RuntimeError("disk full")
    monkeypatch.setattr(L.LearningStore, "note_turn", boom)
    monkeypatch.setattr(L.LearningStore, "set_status", boom)
    assert post(client, FIRST).status_code == 200


def test_the_openai_front_end_records_under_its_own_family(gw, monkeypatch):
    import app as app_module
    client, _db = gw
    monkeypatch.setenv(L.ENV_MODE, "record")
    r = client.post("/v1/chat/completions", headers={"authorization": "Bearer test"},
                    json={"model": "gpt-5.4", "messages": [{"role": "user", "content": FIRST}]})
    assert r.status_code == 200
    rows = L.get_store(dict(os.environ)).rows()
    assert len(rows) == 1 and rows[0]["family"] == app_module.OPENAI_COMPAT_FAMILY
    assert rows[0]["status"] == 200


def test_the_store_reads_the_conversation_not_the_layer_edited_body(gw, monkeypatch):
    """The call site passes `body`, never `up_body`. With the layers OFF the two are the same
    object, so only a layer that really edits the request can tell them apart: the trim layer adds
    `context_management` to the FORWARDED body, and the recorder must not be handed that."""
    import app as app_module
    import layers
    client, _db = gw
    seen = {}
    real = L.observe_request

    def spy(body, **kw):
        seen["body"] = body
        return real(body, **kw)

    monkeypatch.setattr(L, "observe_request", spy)
    monkeypatch.setattr(app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=True))
    monkeypatch.setenv(L.ENV_MODE, "record")
    tool = {"name": "t", "description": "d", "input_schema": {"type": "object", "properties": {}}}
    r = client.post("/v1/messages",
                    headers={"x-api-key": "test", "anthropic-version": "2023-06-01"},
                    json={"model": "claude-opus-4-6", "max_tokens": 16, "tools": [tool],
                          "messages": [{"role": "user", "content": FIRST}]})
    assert r.status_code == 200
    assert "context_management" in client.upstream["body"], "the layer must really have edited it"
    assert "body" in seen, "the recorder must have been called"
    assert "context_management" not in seen["body"], "the recorder was handed the edited body"
