"""The seams `app.py` gets from patches A1 and A2 (spec 002 T017, contracts/request-scope.md "Patches for lane A").

A8 (T092, the shared client's connections) has its tests at the end. A1 and A2 are in `app.py`. A2 follows spec 003 R2: the features get a Claude Code session only with
CHEAPER_CLAUDE_SESSION_KEY on (default off), and it is `attribution.session_key`'s value. A tree without a patch skips
its tests, and `CHEAPER_REQUIRE_SEAMS=1` turns the skips off, which is how they are seen to fail there.
docs/routing/app-seams.md says more.
"""

from __future__ import annotations

import ast
import asyncio
import inspect
import json
import os
import socket
import subprocess
import sys
import time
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
import room  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from metrics import Metrics  # noqa: E402

_SOURCE = inspect.getsource(app_module)
_REQUIRE = os.environ.get("CHEAPER_REQUIRE_SEAMS") == "1"
# Either mark is enough to run the A1 tests: a patch applied by halves must fail them, not skip them.
A1 = "request_scope" in _SOURCE or "conversation_plan" in _SOURCE
A2 = "feature_session" in _SOURCE
a1 = pytest.mark.skipif(not (A1 or _REQUIRE), reason="patch A1 (docs/routing/app-seams-a1.patch) is not applied")
a2 = pytest.mark.skipif(not (A2 or _REQUIRE), reason="patch A2 (docs/routing/app-seams-a2.patch) is not applied")
A8 = "client_limits" in _SOURCE or "POOL_WAIT_S" in _SOURCE
a8 = pytest.mark.skipif(not (A8 or _REQUIRE), reason="patch A8 (docs/routing/app-seams-a8.patch) is not applied")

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


# ---- A8: the connections of the shared client (T092) ----

def test_every_use_of_the_shared_client_is_of_a_known_kind():
    """request-scope.md rule 6: the caller's own request, a side call, or a request without a login. A new use fails
    here until it is put in this table. Read from the syntax tree, so a client handed to another module counts."""
    uses = set()
    for function in ast.parse(_SOURCE).body:
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        parents = {child: node for node in ast.walk(function) for child in ast.iter_child_nodes(node)}
        for node in ast.walk(function):
            if isinstance(node, ast.Name) and node.id == "_client":
                parent = parents[node]
                if isinstance(parent, ast.Attribute):
                    uses.add((function.name, parent.attr))
                else:
                    assert isinstance(parent, ast.Call), (function.name, ast.dump(parent))
                    uses.add((function.name, "handed to " + ast.unparse(parent.func)))
    # Until patch A3, model discovery sends a request of Cheaper's own with any login: it is none of the three kinds.
    discovery = "_discover_models" if "_discover_models" in _SOURCE else "_account_model_map"
    known = {
        ("_refresh_catalog_once", "get"): "no login",
        ("_relay", "build_request"): "the caller's own", ("_relay", "send"): "the caller's own",
        ("_forward", "build_request"): "the caller's own", ("_forward", "send"): "the caller's own",
        ("_triage_tier", "post"): "a side call (asserted below)",
        (discovery, "get"): "discovery: with an API key only, once patch A3 is in",
        ("_ensure_provider_sheet", "handed to provider_prices.refresh_snapshot"): "no login",
    }
    assert uses == set(known)

    def calls(tree, name):
        return [n for n in ast.walk(tree) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == name]

    tree = ast.parse(_SOURCE)
    inside = [c for outer in ast.walk(tree)
              if isinstance(outer, ast.Call) and ast.unparse(outer.func) == "request_scope.side_call"
              for c in calls(outer, "_triage_tier")]
    assert len(inside) == len(calls(tree, "_triage_tier")) == 1
    # No other client that could reach a provider: the only other one asks the front door for a claim.
    makers = {path.name for path in APP_DIR.glob("*.py")
              for n in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
              if isinstance(n, ast.Call) and ast.unparse(n.func) in ("httpx.AsyncClient", "httpx.Client")}
    assert makers == {"app.py", "request_scope.py"}


@a8
def test_with_all_places_taken_nothing_is_claimed_and_nothing_waits_over_1_1_seconds(rig, monkeypatch):
    claims = []
    monkeypatch.setenv("CHEAPER_FRONT_URL", "http://127.0.0.1:9")
    monkeypatch.setattr(request_scope, "claim_transport",
                        httpx.MockTransport(lambda r: claims.append(r) or httpx.Response(200)))
    rig.post()                                   # warm: the first request imports the features
    del rig.provider[:]
    room.client_limits()                         # fits the places first, so filling them holds
    monkeypatch.setattr(room._places, "used", room._places.size)
    started = time.monotonic()
    r = rig.post(headers={"x-cheaper-rid": uuid.uuid4().hex})
    assert time.monotonic() - started < 1.1
    assert r.status_code == 503 and r.content == b""
    assert claims == [] and rig.provider == []


_POOL = r'''
import asyncio, sys, time
sys.path.insert(0, sys.argv[1])
import httpx
import app, room

async def main():
    async def serve(reader, writer):
        while (await reader.readline()).strip():
            pass
        writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\n\r\n")    # the body never comes
        await writer.drain()

    server = await asyncio.start_server(serve, "127.0.0.1", 0, backlog=1024)
    url = "http://127.0.0.1:%d/" % server.sockets[0].getsockname()[1]
    most = room.places()["total"] + room.SPARE
    ask = lambda: app._client.send(app._client.build_request("GET", url), stream=True)
    held = [await asyncio.wait_for(ask(), 10) for _ in range(most)]
    started = time.monotonic()
    try:
        await asyncio.wait_for(ask(), 10)
        print("RESULT sent")
    except httpx.PoolTimeout:
        print("RESULT", len(held), most, app._client.timeout.pool, time.monotonic() - started)

asyncio.run(main())
'''


def _gateway_env(tmp_path, upstream):
    return {**os.environ, "ANTHROPIC_UPSTREAM_URL": upstream, "CHEAPER_FRONT_URL": "",
            "CHEAPER_FEATURES_FILE": str(tmp_path / "features.json"), "NO_PROXY": "*", "ROUTER_MODE": "heuristic"}


@a8
def test_the_client_holds_every_place_and_20_more_and_then_waits_one_second(tmp_path):
    done = subprocess.run([sys.executable, "-c", _POOL, str(APP_DIR)],
                          env=_gateway_env(tmp_path, "http://127.0.0.1:9"), capture_output=True, text=True, timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    word, held, most, pool, waited = [ln for ln in done.stdout.splitlines() if ln.startswith("RESULT")][0].split()
    assert int(held) == int(most) >= 151 and float(pool) == room.POOL_WAIT_S == 1.0
    assert float(waited) < 1.5            # the second itself, and room for a busy machine


# The gateway as a login service starts it: 256 open files until something raises the limit.
_SERVE = r'''
import resource, socket, sys
resource.setrlimit(resource.RLIMIT_NOFILE, (256, resource.getrlimit(resource.RLIMIT_NOFILE)[1]))
sys.path.insert(0, sys.argv[1])
import app, uvicorn
listening = socket.socket()
listening.bind(("127.0.0.1", 0))
listening.listen(1024)
print("PORT", listening.getsockname()[1], resource.getrlimit(resource.RLIMIT_NOFILE)[0], flush=True)
uvicorn.Server(uvicorn.Config(app.app, log_level="warning")).run(sockets=[listening])
'''


@a8
@pytest.mark.skipif(os.name == "nt", reason="no limit of open files to lower on Windows")
def test_150_answers_held_open_and_one_more_request_leaves_at_once(tmp_path):
    import resource

    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    want = 1024 if hard == resource.RLIM_INFINITY else min(1024, hard)
    if soft != resource.RLIM_INFINITY and soft < want:      # this process holds both far ends
        resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))

    async def go():
        arrived, release = [], asyncio.Event()
        event = b'event: ping\ndata: {"type": "ping"}\n\n'

        async def provider(reader, writer):
            line = await reader.readline()
            length = 0
            while (header := await reader.readline()).strip():
                name, _, value = header.partition(b":")
                if name.lower() == b"content-length":
                    length = int(value)
            await reader.readexactly(length)
            if line.startswith(b"GET"):                     # model discovery
                writer.write(b'HTTP/1.1 200 OK\r\ncontent-length: 11\r\nconnection: close\r\n\r\n{"data":[]}')
            else:
                arrived.append(line)
                writer.write(b"HTTP/1.1 200 OK\r\ncontent-type: text/event-stream\r\nconnection: close\r\n\r\n")
                writer.write(event)
                await writer.drain()
                await release.wait()
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(provider, "127.0.0.1", 0, backlog=1024)
        upstream = "http://127.0.0.1:%d" % server.sockets[0].getsockname()[1]
        gateway = await asyncio.create_subprocess_exec(
            sys.executable, "-c", _SERVE, str(APP_DIR), env=_gateway_env(tmp_path, upstream),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        writers = []
        try:
            port = 0
            while not port:
                words = (await asyncio.wait_for(gateway.stdout.readline(), 90)).split()
                assert words, "the gateway ended before it listened"
                if words[0] == b"PORT":
                    port = int(words[1])
            payload = json.dumps(body(stream=True)).encode()
            request = (b"POST /v1/messages HTTP/1.1\r\nhost: localhost\r\nx-api-key: " + API_KEY.encode()
                       + b"\r\nanthropic-version: 2023-06-01\r\ncontent-type: application/json\r\n"
                       + b"content-length: %d\r\n\r\n" % len(payload) + payload)

            joining = asyncio.Semaphore(32)     # macOS queues 128 connections nobody has accepted yet

            async def ask():
                async with joining:
                    reader, writer = await asyncio.open_connection("127.0.0.1", port)
                    writers.append(writer)
                    writer.write(request)
                    assert b" 200 " in await reader.readline()
                    await reader.readuntil(b"event: ping")

            await asyncio.wait_for(asyncio.gather(*(ask() for _ in range(150))), 90)
            assert len(arrived) == 150 and not release.is_set()
            await asyncio.wait_for(ask(), 10)               # while all 150 are still held
            assert len(arrived) == 151
        finally:
            release.set()
            for writer in writers:
                writer.close()
            gateway.kill()
            await gateway.wait()
            server.close()

    try:
        asyncio.run(go())
    finally:
        resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))
