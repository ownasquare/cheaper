"""The seams `app.py` gets from patches A1 and A2 (spec 002 T017, contracts/request-scope.md "Patches for lane A").

Both are in `app.py`. A2 follows spec 003 R2: the features get a Claude Code session only with
CHEAPER_CLAUDE_SESSION_KEY on (default off), and it is `attribution.session_key`'s value. A tree without a patch skips
its tests, and `CHEAPER_REQUIRE_SEAMS=1` turns the skips off, which is how they are seen to fail there.
docs/routing/app-seams.md says more.
"""

from __future__ import annotations

import inspect
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

import httpx
import pytest

APP_DIR = Path(__file__).resolve().parent.parent / "app"
sys.path.insert(0, str(APP_DIR))

import app as app_module  # noqa: E402
import attribution  # noqa: E402
import conversation_plan  # noqa: E402
import layers  # noqa: E402
import learning_store  # noqa: E402
import request_scope  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from metrics import Metrics  # noqa: E402

_SOURCE = inspect.getsource(app_module)
_REQUIRE = os.environ.get("CHEAPER_REQUIRE_SEAMS") == "1"
# Either mark is enough to run the A1 tests: a patch applied by halves must fail them, not skip them.
A1 = "request_scope" in _SOURCE or "conversation_plan" in _SOURCE
A2 = "feature_session" in _SOURCE
a1 = pytest.mark.skipif(not (A1 or _REQUIRE), reason="patch A1 (docs/routing/app-seams-a1.patch) is not applied")
a2 = pytest.mark.skipif(not (A2 or _REQUIRE), reason="patch A2 (docs/routing/app-seams-a2.patch) is not applied")

CC, AGENT = "x-claude-code-session-id", "x-claude-code-agent-id"
# Made up, in the forms request_scope tells apart.
API_KEY = "sk-ant-" + "api03-" + "made-up"
OAUTH = "sk-ant-" + "oat01-" + "made-up"
ANSWER = {"id": "msg_s", "type": "message", "role": "assistant", "model": "claude-haiku-4-5",
          "content": [{"type": "text", "text": "haiku"}],
          "usage": {"input_tokens": 12, "output_tokens": 3},
          "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}}]}


def body(text="hello", history=False, **extra):
    messages = [{"role": "user", "content": text}]
    if history:
        messages += [{"role": "assistant", "content": "yes"}, {"role": "user", "content": "and now?"}]
    return {"model": "claude-opus-4-6", "max_tokens": 16, "messages": messages, **extra}


@pytest.fixture()
def rig(monkeypatch, tmp_path):
    class Rig:
        pass

    r = Rig()
    r.provider, r.routing, r.events = [], [], []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        r.provider.append(request)
        return httpx.Response(200, headers={"anthropic-request-id": "req_" + uuid.uuid4().hex}, json=ANSWER)

    monkeypatch.setenv("CHEAPER_ATTR_SALT_FILE", str(tmp_path / "attr.salt"))
    for key in ("metrics", "writer", "salt"):
        monkeypatch.setitem(attribution._STATE, key, attribution._STATE[key])
    store = Metrics(str(tmp_path / "metrics.db"))
    monkeypatch.setattr(app_module, "METRICS", store)
    # The app's own request hooks, so that a tree without patch A1 has none.
    monkeypatch.setattr(app_module, "_client", httpx.AsyncClient(
        transport=httpx.MockTransport(handler), event_hooks=app_module._client.event_hooks))
    monkeypatch.setattr(app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=False))
    monkeypatch.setattr(app_module, "MODE", "heuristic")
    for name in list(os.environ):
        if name.startswith("CHEAPER_LAYER"):
            monkeypatch.delenv(name)
    for name in ("CHEAPER_CLAUDE_SESSION_KEY", "CHEAPER_FRONT_URL", learning_store.ENV_MODE):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(conversation_plan, "PATH", str(tmp_path / "plans.db"))
    conversation_plan.reset()
    request_scope.reset()

    real_record, real_event = store.record, store.record_layer_event

    def record(**kw):
        r.routing.append(kw)
        return real_record(**kw)

    def record_event(*a, **kw):
        r.events.append((a, kw))
        return real_event(*a, **kw)

    monkeypatch.setattr(store, "record", record)
    monkeypatch.setattr(store, "record_layer_event", record_event)
    r.store, r.client, r.tmp = store, TestClient(app_module.app), tmp_path

    def post(payload=None, headers=None, path="/v1/messages", key=API_KEY):
        login = {"authorization": f"Bearer {key}"} if key == OAUTH else {"x-api-key": key}
        return r.client.post(path, headers={**login, "anthropic-version": "2023-06-01", **(headers or {})},
                             content=json.dumps(body() if payload is None else payload))

    r.post = post
    yield r
    conversation_plan.reset()
    request_scope.reset()


def spy(monkeypatch, obj, name, seen):
    """What each call of `obj.name` got: its session, and the conversation plan that was in place."""
    real = getattr(obj, name)

    def wrapper(*a, **kw):
        scope = request_scope._current()
        seen.setdefault(name, []).append((kw.get("session"), getattr(scope, "plan", None)))
        return real(*a, **kw)

    monkeypatch.setattr(obj, name, wrapper)


def sessions(seen, name):
    return [session for session, _ in seen[name]]


def stored_bytes(rig):
    attribution.get_writer().flush(force=True)
    out, read = b"", 0
    for base in (rig.store.db_path, str(rig.tmp / "plans.db")):
        for suffix in ("", "-wal"):
            if os.path.exists(base + suffix):
                out += Path(base + suffix).read_bytes()
                read += 1
    assert read >= 2, "both databases were scanned"
    return out


# ---- A1: the wrapper, the hook and the plan ----

@a1
def test_the_wrapper_sits_inside_the_host_and_cors_guards_and_the_client_has_the_hook():
    stack = [m.cls.__name__ for m in app_module.app.user_middleware]      # outermost first
    assert stack.index("TrustedHostMiddleware") < stack.index("RequestScopeMiddleware")
    assert stack.index("RequestScopeMiddleware") == stack.index("AttributionMiddleware") - 1
    assert request_scope.on_provider_request in app_module._client.event_hooks["request"]


@a1
def test_the_plan_exists_before_the_first_feature_runs(rig, monkeypatch):
    seen = {}
    spy(monkeypatch, app_module.layers, "apply_request", seen)
    spy(monkeypatch, app_module.more_layers, "apply_more", seen)
    assert rig.post().status_code == 200
    for name in ("apply_request", "apply_more"):
        plan = seen[name][0][1]
        assert plan is not None and plan.key, name


@a1
def test_chat_completions_makes_a_plan_too(rig, monkeypatch):
    made = []
    real = conversation_plan.begin
    monkeypatch.setattr(conversation_plan, "begin", lambda b, h: made.append(real(b, h)) or made[-1])
    r = rig.post({"model": "gpt-5.4", "messages": [{"role": "user", "content": "hi"}]}, path="/v1/chat/completions")
    assert r.status_code == 200
    assert len(made) == 1 and made[0].key


@a1
def test_trim_follows_the_conversation(rig, monkeypatch):
    """`trim` adds a parameter only (edit_zones.json), so it stays as configured, except for a permission check."""
    monkeypatch.setenv("CHEAPER_LAYER_TRIM", "1")
    monkeypatch.setattr(app_module, "LAYER_TRIM_CFG", layers.TrimConfig(enabled=True))
    given = []
    real = app_module.layers.apply_request
    monkeypatch.setattr(app_module.layers, "apply_request",
                        lambda b, h, **kw: given.append(kw["cfg"].enabled) or real(b, h, **kw))
    rig.post(body("an ordinary one"))
    rig.post(body("may this command run?", metadata={"user_id": json.dumps({"fallback_check": "1"})}))
    assert given == [True, False]


@a1
def test_the_request_is_claimed_before_the_provider_is_asked(rig, monkeypatch):
    claims = []

    def front(request):
        claims.append((request.url.path, len(rig.provider)))
        return httpx.Response(200)

    monkeypatch.setenv("CHEAPER_FRONT_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(request_scope, "claim_transport", httpx.MockTransport(front))
    rid = uuid.uuid4().hex
    assert rig.post(headers={"x-cheaper-rid": rid}).status_code == 200
    assert claims == [(f"/claim/{rid}", 0)] and len(rig.provider) == 1
    assert "x-cheaper-rid" not in rig.provider[0].headers


@a1
@pytest.mark.parametrize("triage", [False, True])
def test_a_refused_claim_asks_no_provider_and_is_not_an_own_fault(rig, monkeypatch, caplog, triage):
    monkeypatch.setenv("CHEAPER_FRONT_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(request_scope, "claim_transport", httpx.MockTransport(lambda _r: httpx.Response(409)))
    monkeypatch.setattr(app_module, "MODE", "triage" if triage else "heuristic")
    before = layers.COUNTERS.snapshot().get("own_fault", 0)
    r = rig.post(headers={"x-cheaper-rid": uuid.uuid4().hex})
    assert r.status_code == 503 and r.content == b""
    assert rig.provider == []
    assert request_scope.counts()["claim_refused"] == 1
    assert layers.COUNTERS.snapshot().get("own_fault", 0) == before
    assert not [x for x in caplog.records if x.exc_info]


@a1
@pytest.mark.parametrize("key, calls", [(API_KEY, 2), (OAUTH, 1)])
def test_the_classifier_is_asked_only_with_a_key(rig, monkeypatch, key, calls):
    monkeypatch.setattr(app_module, "MODE", "triage")
    assert rig.post(key=key).status_code == 200
    assert len(rig.provider) == calls


@a1
def test_the_features_answer_names_the_running_code(rig):
    import auth
    r = rig.client.get("/api/v1/features", headers={"x-cheaper-token": auth.ensure_token()})
    assert r.status_code == 200
    assert r.json()["code_sha"] == app_module.CODE_SHA and r.json()["features"]


@a1
def test_the_parent_is_watched_from_start_up_to_shut_down(monkeypatch):
    stopped, started = [], []

    class Event:
        def set(self):
            stopped.append(True)

    monkeypatch.setattr(request_scope, "watch_parent", lambda *a, **kw: started.append(True) or Event())
    with TestClient(app_module.app):
        assert started == [True] and stopped == []
    assert stopped == [True]


_ROUTERS = r'''
import sys, types
sys.path.insert(0, sys.argv[1])
from fastapi import APIRouter
for name in ("resources_api", "scorecard_api"):
    module = types.ModuleType(name)
    module.router = APIRouter()
    module.router.add_api_route("/api/v1/" + name, lambda name=name: {"own": name}, methods=["GET"])
    sys.modules[name] = module
import app
from fastapi.testclient import TestClient
client = TestClient(app.app)
for name in ("resources_api", "scorecard_api"):
    print("RESULT", client.get("/api/v1/" + name).json().get("own"))
'''


@a1
def test_the_two_new_routers_are_served_and_not_proxied(tmp_path):
    env = {**os.environ, "ANTHROPIC_UPSTREAM_URL": "http://127.0.0.1:9",
           "CHEAPER_FEATURES_FILE": str(tmp_path / "features.json")}
    done = subprocess.run([sys.executable, "-c", _ROUTERS, str(APP_DIR)], env=env, capture_output=True, text=True,
                          timeout=180)
    assert done.returncode == 0, done.stderr[-2000:]
    assert [ln for ln in done.stdout.splitlines() if ln.startswith("RESULT")] == [
        "RESULT resources_api", "RESULT scorecard_api"]


@a1
def test_reports_keep_the_session_value_they_have_today(rig, monkeypatch):
    seen = {}
    for obj, name in ((app_module.success_bias, "seam"), (app_module.constrained_decode, "plan"),
                      (app_module.learning_store, "observe_request")):
        spy(monkeypatch, obj, name, seen)
    rig.post(headers={CC: "s-1"})
    rig.post(headers={CC: "s-1", "x-session-id": "mine"})
    for name in ("seam", "plan", "observe_request"):
        assert sessions(seen, name) == ["", "mine"], name
    assert [row["session"] for row in rig.routing] == ["", "mine"]


@a1
def test_no_raw_session_or_agent_id_is_written(rig, monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_DELTA", "on")
    raw, agent = "SENTINELSESSION" + uuid.uuid4().hex, "SENTINELAGENT" + uuid.uuid4().hex
    rig.post(body("x " * 20000), {CC: raw, AGENT: agent})
    rig.post(body("x " * 20000, history=True), {CC: raw, AGENT: agent})
    control = "SENTINELCONTROL" + uuid.uuid4().hex
    rig.post(headers={"x-session-id": control})
    out = stored_bytes(rig)
    assert control.encode() in out, "positive control: what is stored is found"
    assert raw.encode() not in out and agent.encode() not in out


# ---- A2: the session the features get (spec 003 R2) ----

FLAG = "CHEAPER_CLAUDE_SESSION_KEY"


@a2
def test_features_get_a_session_from_claude_codes_headers_and_two_agents_differ(rig, monkeypatch):
    monkeypatch.setenv(FLAG, "1")
    seen = {}
    spy(monkeypatch, app_module.layers, "apply_request", seen)
    spy(monkeypatch, app_module.more_layers, "apply_more", seen)
    for headers in ({CC: "s-1", AGENT: "a"}, {CC: "s-1", AGENT: "b"}, {CC: "s-1", AGENT: "a"}, {},
                    {CC: "s-1", "x-session-id": "mine"}):
        rig.post(headers=headers)
    got = sessions(seen, "apply_more")
    assert got == sessions(seen, "apply_request")
    one, two, again, none, own = got
    assert one == attribution.session_key({CC: "s-1", AGENT: "a"})
    assert one.startswith("cc:") and one == again and one != two
    assert none == "" and own == "mine"


@a2
def test_with_the_flag_off_the_features_get_no_session_from_claude_codes_headers(rig, monkeypatch):
    seen = {}
    spy(monkeypatch, app_module.layers, "apply_request", seen)
    spy(monkeypatch, app_module.more_layers, "apply_more", seen)
    rig.post(headers={CC: "s-1", AGENT: "a"})
    rig.post(headers={CC: "s-1", "x-session-id": "mine"})
    assert sessions(seen, "apply_request") == sessions(seen, "apply_more") == ["", "mine"]


@a2
def test_the_derived_session_is_written_to_no_table(rig, monkeypatch):
    monkeypatch.setenv(FLAG, "1")
    monkeypatch.setenv("CHEAPER_LAYER_DELTA", "on")
    seen = {}
    spy(monkeypatch, app_module.more_layers, "apply_more", seen)
    # A growing transcript that `delta` books a row for: it needs the provider to report cache use.
    monkeypatch.setitem(ANSWER, "usage", {**ANSWER["usage"], "cache_read_input_tokens": 3000,
                                          "cache_creation_input_tokens": 400})
    for k in (3, 4):
        roles = ["user", "assistant"] * k + ["user"]           # each transcript extends the one before
        rig.post(body(messages=[{"role": role, "content": [{"type": "text", "text": f"{i} " + "x" * 9000}]}
                                for i, role in enumerate(roles)]), {CC: "s-1"})
    derived = sessions(seen, "apply_more")[0]
    assert derived.startswith("cc:") and len(derived) > 3
    assert [row["session"] for row in rig.routing] == [""] * 2
    assert rig.events and all(kw.get("session", "") == "" for _, kw in rig.events)
    out = stored_bytes(rig)
    assert derived.encode() not in out and derived[3:].encode() not in out
