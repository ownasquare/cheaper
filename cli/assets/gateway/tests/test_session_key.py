"""The session key that lets session-keyed layers act on Claude Code traffic (spec 003 R2, AC2 to AC4).

Claude Code sends `x-claude-code-session-id`, never `x-session-id`. With `CHEAPER_CLAUDE_SESSION_KEY` on, the
layers get a salted hash of it (plus the agent id); the ledger, the metrics database and the fallback keep
seeing the raw `x-session-id` only. Off by default.
"""

import json
import os
import sys
import uuid

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import attribution  # noqa: E402
import delta_context  # noqa: E402
import hoist  # noqa: E402
import httpx  # noqa: E402
import layers  # noqa: E402
import learning_store  # noqa: E402
import more_layers as ml  # noqa: E402
import prefetch  # noqa: E402
import pytest  # noqa: E402
from metrics import Metrics  # noqa: E402

FLAG = "CHEAPER_CLAUDE_SESSION_KEY"
CC, AGENT = "x-claude-code-session-id", "x-claude-code-agent-id"
USAGE = {"input_tokens": 12, "output_tokens": 3, "cache_read_input_tokens": 3000,
         "cache_creation_input_tokens": 400}
ANSWER = {"id": "msg_s", "type": "message", "role": "assistant", "content": [],
          "model": "claude-haiku-4-5", "usage": USAGE,
          "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}]}


def big(k, chunk=9000):
    """A growing transcript; big(k + 1) extends big(k)."""
    msgs = []
    for i in range(k):
        msgs.append({"role": "user", "content": [{"type": "text", "text": f"u{i} " + "x" * chunk}]})
        msgs.append({"role": "assistant", "content": [{"type": "text", "text": f"a{i} " + "y" * chunk}]})
    msgs.append({"role": "user", "content": [{"type": "text", "text": f"u{k} " + "x" * chunk}]})
    return {"model": "claude-opus-4-6", "max_tokens": 64, "messages": msgs}


@pytest.fixture()
def rig(monkeypatch, tmp_path):
    import app as app_module
    from fastapi.testclient import TestClient

    class Rig:
        pass

    def handler(request):
        if request.url.path not in ("/v1/messages", "/v1/chat/completions"):
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, headers={"anthropic-request-id": "req_" + uuid.uuid4().hex}, json=ANSWER)

    # A store and a salt of its own: the key is salted per machine, and the byte scan needs a clean file.
    monkeypatch.setenv("CHEAPER_ATTR_SALT_FILE", str(tmp_path / "attr.salt"))
    for key in ("metrics", "writer", "salt"):
        monkeypatch.setitem(attribution._STATE, key, attribution._STATE[key])
    store = Metrics(str(tmp_path / "metrics.db"))
    monkeypatch.setattr(app_module, "METRICS", store)
    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=False))
    for mod in (hoist, delta_context, prefetch):
        monkeypatch.setattr(mod, "_DEFAULT", None)
    for name in ("HOIST", "DELTA", "BUDGET", "PREFETCH", "CASCADE", "DECOMPOSE"):
        monkeypatch.delenv(f"CHEAPER_LAYER_{name}", raising=False)
    monkeypatch.delenv("CHEAPER_LAYERS_DISABLE", raising=False)
    monkeypatch.delenv(FLAG, raising=False)
    monkeypatch.delenv(learning_store.ENV_MODE, raising=False)
    ml.COUNTERS.reset()

    r = Rig()
    r.app, r.store, r.client = app_module, store, TestClient(app_module.app)
    r.routing, r.events = [], []
    real_record, real_event = store.record, store.record_layer_event

    def record(**kw):
        r.routing.append(kw)
        return real_record(**kw)

    def record_event(*a, **kw):
        r.events.append((a, kw))
        return real_event(*a, **kw)

    monkeypatch.setattr(store, "record", record)
    monkeypatch.setattr(store, "record_layer_event", record_event)
    r.post = lambda body, headers: r.client.post(
        "/v1/messages", headers={"x-api-key": "t", "anthropic-version": "2023-06-01", **headers},
        content=json.dumps(body))
    yield r
    ml.COUNTERS.reset()


def db_bytes(store):
    writer = attribution.get_writer()
    writer.flush(force=True)
    out = b""
    for suffix in ("", "-wal"):
        if os.path.exists(store.db_path + suffix):
            with open(store.db_path + suffix, "rb") as f:
                out += f.read()
    return out


def spy(monkeypatch, obj, name, seen):
    real = getattr(obj, name)

    def wrapper(*a, **kw):
        seen.setdefault(name, []).append(kw.get("session"))
        return real(*a, **kw)

    monkeypatch.setattr(obj, name, wrapper)


def test_the_key_truth_table(rig):
    key = attribution.session_key
    on = {FLAG: "1"}
    cc = {CC: "s-1"}
    for env in ({}, on):
        assert key({"x-session-id": "mine", **cc}, env) == "mine"
    for off in ({}, {FLAG: ""}, {FLAG: "0"}, {FLAG: "off"}, {FLAG: "false"}):
        assert key(cc, off) == ""
    for truthy in ("1", "true", "YES", "on"):
        assert key(cc, {FLAG: truthy}).startswith("cc:")
    assert key({}, on) == "" and key({AGENT: "a"}, on) == ""
    assert key(cc, on) == "cc:" + attribution.chat_hash("s-1\0")
    assert key({**cc, AGENT: "a"}, on) == "cc:" + attribution.chat_hash("s-1\0a")
    assert len({key(cc, on), key({**cc, AGENT: "a"}, on), key({**cc, AGENT: "b"}, on)}) == 3


def test_the_key_never_raises_and_needs_a_salt(rig, monkeypatch):
    class Broken:
        def get(self, *_):
            raise RuntimeError("boom")

    assert attribution.session_key(Broken(), {FLAG: "1"}) == ""
    monkeypatch.setattr(attribution, "chat_hash", lambda _raw: None)
    assert attribution.session_key({CC: "s"}, {FLAG: "1"}) == ""


def test_the_real_route_gives_hoist_a_session_only_with_the_flag_on(rig, monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_HOIST", "on")
    rig.post(big(3), {CC: "s-1"})
    rig.post(big(3), {CC: "s-1"})
    assert ml.COUNTERS.snapshot().get("hoist.skip:no_session") == 2, "AC2: off is today's behaviour"
    ml.COUNTERS.reset()
    monkeypatch.setenv(FLAG, "1")
    rig.post(big(3), {CC: "s-1"})
    rig.post(big(3), {CC: "s-1"})
    counts = ml.COUNTERS.snapshot()
    assert not counts.get("hoist.skip:no_session")
    assert sum(v for k, v in counts.items() if k.startswith("hoist.")) == 2
    assert [row["session"] for row in rig.routing] == [""] * 4


def test_the_flag_off_hands_every_layer_an_empty_session(rig, monkeypatch):
    seen = {}
    spy(monkeypatch, rig.app.layers, "apply_request", seen)
    spy(monkeypatch, rig.app.more_layers, "apply_more", seen)
    rig.post(big(1), {CC: "s-1"})
    assert seen == {"apply_request": [""], "apply_more": [""]}


def test_every_layer_and_learning_call_gets_the_same_key(rig, monkeypatch, tmp_path):
    monkeypatch.setenv(FLAG, "1")
    monkeypatch.setenv(learning_store.ENV_DB, str(tmp_path / "learning.db"))
    seen = {}
    for obj, name in ((rig.app.success_bias, "seam"), (rig.app.success_bias, "post_usage"),
                      (rig.app.layers, "apply_request"), (rig.app.more_layers, "apply_more"),
                      (rig.app.constrained_decode, "plan"), (rig.app.learning_store, "observe_request")):
        spy(monkeypatch, obj, name, seen)
    rig.post(big(1), {CC: "s-1"})
    expected = attribution.session_key({CC: "s-1"})
    assert expected.startswith("cc:")
    assert seen == {n: [expected] for n in
                    ("seam", "post_usage", "apply_request", "apply_more", "plan", "observe_request")}
    seen.clear()
    r = rig.client.post("/v1/chat/completions", headers={"authorization": "Bearer t", CC: "s-1"},
                        json={"model": "gpt-5.4", "messages": [{"role": "user", "content": "hello"}]})
    assert r.status_code == 200
    assert seen == {"observe_request": [expected]}
    assert [row["session"] for row in rig.routing] == ["", ""]


def test_two_agents_of_one_session_get_two_keys(rig, monkeypatch):
    monkeypatch.setenv(FLAG, "1")
    seen = {}
    spy(monkeypatch, rig.app.more_layers, "apply_more", seen)
    rig.post(big(1), {CC: "s-1", AGENT: "a"})
    rig.post(big(1), {CC: "s-1", AGENT: "b"})
    a, b = seen["apply_more"]
    assert a.startswith("cc:") and b.startswith("cc:") and a != b


def test_x_session_id_still_wins_and_reaches_the_ledger(rig, monkeypatch):
    monkeypatch.setenv(FLAG, "1")
    seen = {}
    spy(monkeypatch, rig.app.more_layers, "apply_more", seen)
    rig.post(big(1), {CC: "s-1", "x-session-id": "mine"})
    assert seen["apply_more"] == ["mine"] and rig.routing[-1]["session"] == "mine"


def test_neither_the_raw_id_nor_the_key_is_written_to_the_metrics_database(rig, monkeypatch):
    monkeypatch.setenv(FLAG, "1")
    monkeypatch.setenv("CHEAPER_LAYER_DELTA", "on")
    raw, agent = "SENTINELSESSION" + uuid.uuid4().hex, "SENTINELAGENT" + uuid.uuid4().hex
    headers = {CC: raw, AGENT: agent}
    rig.post(big(3), headers)
    rig.post(big(4), headers)
    key = attribution.session_key(headers)
    assert key.startswith("cc:")
    # The layer had a session (it booked a row), and the row was written with the ledger's own empty one.
    rows = [kw for args, kw in rig.events if args == ("delta",)]
    assert rows and all(kw["session"] == "" for kw in rows)
    stored = db_bytes(rig.store)
    for secret in (raw, agent, key, key[3:]):
        assert secret.encode() not in stored, secret[:12]
    # Positive control: an id the client sends as x-session-id IS stored, so the scan can find one.
    control = "SENTINELCONTROL" + uuid.uuid4().hex
    rig.post(big(1), {"x-session-id": control})
    assert control.encode() in db_bytes(rig.store)
