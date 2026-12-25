"""request_scope.py (spec 002 T014, contracts/request-scope.md) with a small ASGI test app.

The provider and the claims port are httpx.MockTransport stand-ins; every login here is made up. The only real sockets
and processes are loopback ones this file starts itself, for the parent watch.
"""

from __future__ import annotations

import asyncio
import gzip
import logging
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from starlette.responses import StreamingResponse

import request_scope

APP_DIR = str(Path(__file__).resolve().parent.parent / "app")
RID = "0123456789abcdef" * 2
FRONT = "http://127.0.0.1:9"
# Made up, and put together so that no scanner takes them for real ones.
API_KEY = "sk-ant-" + "api03-" + "made-up"
OAUTH = "sk-ant-" + "oat01-" + "made-up"
ADMIN = "sk-ant-" + "admin01-" + "made-up"
OTHER_KEY = "sk-" + "proj-" + "made-up"
MARKER = b"bound to a different conversation"


class Clock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


class World:
    """What the engine talks to: a claims port and a provider."""

    def __init__(self):
        self.claims: list = []
        self.sent: list = []
        self.order: list = []
        self.claim_status = 200
        self.claim_error = None
        self.claim_delay = 0.0

    async def _claim(self, request):
        self.claims.append(request.url.path)
        self.order.append("claim")
        if self.claim_delay:
            await asyncio.sleep(self.claim_delay)
        if self.claim_error:
            raise self.claim_error("gone", request=request)
        return httpx.Response(self.claim_status)

    def _provider(self, request):
        self.sent.append(request.method)
        self.order.append("provider")
        return httpx.Response(200, json={"ok": True})

    def client(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self._provider),
                                 event_hooks={"request": [request_scope.on_provider_request]})


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    request_scope.reset()
    monkeypatch.setenv("CHEAPER_FRONT_URL", FRONT)
    yield
    request_scope.reset()


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(request_scope, "claim_transport", httpx.MockTransport(w._claim))
    return w


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(request_scope, "_now", c)
    return c


async def _drive(handler, headers=None, method="POST", parts=(b"{}",), clock=None, step=0.0):
    """One request through the wrapper. Returns what was sent to the client."""
    headers = {"x-cheaper-rid": RID} if headers is None else headers
    scope = {"type": "http", "method": method, "path": "/v1/messages", "asgi": {"spec_version": "2.3"},
             "headers": [(k.encode(), v.encode()) for k, v in headers.items()]}
    queue = [{"type": "http.request", "body": p, "more_body": i + 1 < len(parts)} for i, p in enumerate(parts)]
    sent: list = []

    async def receive():
        if not queue:
            await asyncio.Event().wait()
        if clock is not None:
            clock.now += step
        return queue.pop(0)

    async def send(message):
        sent.append(message)

    async def app(scope, receive, send):
        more = True
        while more:
            more = (await receive()).get("more_body", False)
        await handler(scope, receive, send)

    await request_scope.RequestScopeMiddleware(app)(scope, receive, send)
    await asyncio.sleep(0.01)  # let what runs after the answer finish
    return sent


def drive(handler, **kw):
    return asyncio.run(_drive(handler, **kw))


async def _answer(send, status=200, body=b"done", headers=()):
    await send({"type": "http.response.start", "status": status, "headers": list(headers)})
    await send({"type": "http.response.body", "body": body})


def _status(sent):
    return sent[0]["status"]


def _body(sent):
    return b"".join(m.get("body", b"") for m in sent[1:])


# ---- login ----

@pytest.mark.parametrize("headers, kind", [
    ({"x-api-key": API_KEY}, "key"),
    ({"authorization": "Bearer " + API_KEY}, "key"),
    ({"authorization": "bearer " + OTHER_KEY}, "key"),
    ({"authorization": "Bearer " + OAUTH}, "subscription"),
    ({"x-api-key": OAUTH}, "subscription"),
    ({"x-api-key": API_KEY, "authorization": "Bearer " + OAUTH}, "subscription"),
    ({}, "unknown"),
    ({"x-api-key": ""}, "unknown"),
    ({"x-api-key": "made-up-gateway-key"}, "unknown"),
    ({"api-key": "0" * 32}, "unknown"),
    ({"x-api-key": ADMIN}, "unknown"),
    ({"authorization": "Bearer made.up.token"}, "unknown"),
    ({"authorization": "Basic " + API_KEY}, "unknown"),
    ({"x-api-key": API_KEY, "authorization": "Bearer made.up.token"}, "unknown"),
])
def test_login_kind_and_no_side_call_without_a_key(world, headers, kind):
    seen: dict = {}

    async def handler(scope, receive, send):
        built = []
        client = world.client()

        def make():
            built.append(1)
            return client.post("http://provider/v1/messages")

        seen["kind"] = request_scope.login_kind()
        seen["result"] = await request_scope.side_call(make)
        seen["built"] = len(built)
        await _answer(send)

    drive(handler, headers=dict(headers, **{"x-cheaper-rid": RID}))
    assert seen["kind"] == kind
    if kind == "key":
        assert seen["built"] == 1 and seen["result"].status_code == 200
        assert world.order == ["claim", "provider"]
    else:
        assert seen["built"] == 0 and seen["result"] is None
        assert world.order == []


def test_outside_a_request_nothing_is_known_and_nothing_is_built():
    async def go():
        assert request_scope.login_kind() == "unknown"
        assert await request_scope.side_call(lambda: pytest.fail("built")) is None
        assert request_scope.time_left() == pytest.approx(800)

    asyncio.run(go())


def test_the_login_is_not_kept_once_the_kind_is_known(world):
    kept: dict = {}

    async def handler(scope, receive, send):
        request_scope.login_kind()
        kept.update(vars(request_scope._current()))
        await _answer(send)

    drive(handler, headers={"x-api-key": API_KEY})
    assert kept["login"] == "key"
    assert API_KEY not in repr(kept)


# ---- the claim ----

def test_the_id_is_read_and_removed(world):
    seen: dict = {}

    async def handler(scope, receive, send):
        seen["names"] = [k for k, _ in scope["headers"]]
        await world.client().post("http://provider/v1/messages")
        await _answer(send)

    drive(handler, headers={"x-cheaper-rid": RID, "accept": "*/*"})
    assert seen["names"] == [b"accept"]
    assert world.claims == ["/claim/" + RID]


def test_one_claim_before_the_first_provider_call(world):
    async def handler(scope, receive, send):
        client = world.client()
        await client.post("http://provider/v1/messages")
        await client.post("http://provider/v1/messages")
        await asyncio.gather(client.post("http://provider/a"), client.put("http://provider/b"))
        await _answer(send)

    sent = drive(handler)
    assert _status(sent) == 200
    assert world.claims == ["/claim/" + RID]
    assert world.order[0] == "claim" and world.order.count("provider") == 4


def test_get_and_head_are_not_claimed(world):
    async def handler(scope, receive, send):
        client = world.client()
        await client.get("http://provider/v1/models")
        await client.head("http://provider/v1/models")
        await _answer(send)

    drive(handler)
    assert world.claims == [] and world.sent == ["GET", "HEAD"]
    assert request_scope.waits()["count"] == 0


@pytest.mark.parametrize("headers, front", [({}, FRONT), ({"x-cheaper-rid": RID}, "")])
def test_without_an_id_or_a_front_door_the_engine_works_alone(world, monkeypatch, headers, front):
    monkeypatch.setenv("CHEAPER_FRONT_URL", front)

    async def handler(scope, receive, send):
        await world.client().post("http://provider/v1/messages")
        await _answer(send)

    assert _status(drive(handler, headers=headers)) == 200
    assert world.claims == [] and world.sent == ["POST"]
    assert request_scope.waits()["count"] == 1


@pytest.mark.parametrize("status, error, rid", [
    (409, None, RID),
    (404, None, RID),
    (500, None, RID),
    (200, httpx.ConnectError, RID),
    (200, httpx.ReadTimeout, RID),
    (200, None, "../claim/not-an-id"),
])
def test_a_refused_claim_closes_the_request_without_an_answer(world, caplog, status, error, rid):
    world.claim_status, world.claim_error = status, error
    caught: list = []

    async def handler(scope, receive, send):
        client = world.client()
        try:
            await client.post("http://provider/v1/messages")
        except httpx.HTTPError:  # what `_forward` catches: a refusal must not be one
            await _answer(send, 502, b"upstream unavailable")
            return
        except request_scope.ClaimRefused as exc:
            caught.append(exc)
            raise
        await _answer(send)

    with caplog.at_level(logging.WARNING):
        sent = drive(handler, headers={"x-cheaper-rid": rid})
    # A status under 500 would be passed on to Claude by the front door; 503 makes it send its copy.
    assert _status(sent) == 503 and _body(sent) == b""
    assert (b"connection", b"close") in sent[0]["headers"]
    assert caught and world.sent == []
    assert request_scope.counts()["claim_refused"] == 1
    assert caplog.records == []
    if rid != RID:
        assert world.claims == []


def test_a_handler_that_swallows_the_refusal_still_sends_nothing(world):
    world.claim_status = 409
    again: list = []

    async def handler(scope, receive, send):
        client = world.client()
        for _ in range(2):
            try:
                await client.post("http://provider/v1/messages")
            except Exception:  # noqa: BLE001 - what `_triage_tier` does
                again.append(1)
        await _answer(send, 200, b"made up anyway")

    sent = drive(handler)
    assert _status(sent) == 503 and _body(sent) == b""
    assert len(sent) == 2
    assert again == [1, 1] and len(world.claims) == 1 and world.sent == []


def test_a_claim_given_up_half_way_is_not_asked_twice(world, clock):
    world.claim_delay = 0.1
    seen: dict = {}

    async def handler(scope, receive, send):
        client = world.client()
        clock.now += 0.78  # 20 ms of the stage are left
        seen["side"] = await request_scope.side_call(lambda: client.post("http://provider/side"))
        await client.post("http://provider/v1/messages")
        await _answer(send)

    sent = drive(handler, headers={"x-cheaper-rid": RID, "x-api-key": API_KEY})
    assert seen["side"] is None and _status(sent) == 200
    assert len(world.claims) == 1 and world.sent == ["POST"]


# ---- the clock ----

def test_the_clock_runs_from_the_last_body_part_to_the_first_provider_call(world, clock):
    left: list = []

    async def handler(scope, receive, send):
        left.append(request_scope.time_left())
        clock.now += 0.25
        left.append(request_scope.time_left())
        client = world.client()
        await client.post("http://provider/v1/messages")
        clock.now += 5
        await client.post("http://provider/v1/messages")
        left.append(request_scope.time_left())
        await _answer(send)

    # Three body parts, a second apart: the time they took to arrive does not count.
    drive(handler, parts=(b"a", b"b", b"c"), clock=clock, step=1.0)
    assert left == [pytest.approx(800), pytest.approx(550), 0]
    assert request_scope.waits() == {"count": 1, "total_s": pytest.approx(0.25), "p50_ms": pytest.approx(250),
                                     "p95_ms": pytest.approx(250)}


def test_a_side_call_counts_as_waiting_and_does_not_stop_the_clock(world, clock):
    async def handler(scope, receive, send):
        client = world.client()

        async def classify():
            await client.post("http://provider/side")
            clock.now += 0.4
            return "haiku"

        assert await request_scope.side_call(classify) == "haiku"
        assert request_scope.waits()["count"] == 0
        assert request_scope.time_left() == pytest.approx(400)
        clock.now += 0.1
        await client.post("http://provider/v1/messages")
        await _answer(send)

    drive(handler, headers={"x-cheaper-rid": RID, "x-api-key": API_KEY})
    assert request_scope.waits()["total_s"] == pytest.approx(0.5)


def test_a_side_call_is_given_up_when_the_time_is_up(world, clock):
    seen: dict = {}

    async def handler(scope, receive, send):
        clock.now += 0.75  # 50 ms left

        async def never():
            await asyncio.sleep(30)

        started = time.monotonic()
        seen["result"] = await request_scope.side_call(never)
        seen["took"] = time.monotonic() - started
        clock.now += 0.1
        seen["late"] = await request_scope.side_call(lambda: pytest.fail("built with no time left"))
        await _answer(send)

    drive(handler, headers={"x-api-key": API_KEY})
    assert seen["result"] is None and seen["late"] is None
    assert 0.03 < seen["took"] < 5


def test_a_side_call_that_fails_gives_nothing_and_a_refusal_gets_through(world):
    async def fails():
        raise ValueError("made up")

    async def handler(scope, receive, send):
        assert await request_scope.side_call(fails) is None
        world.claim_status = 409
        client = world.client()

        async def swallows():
            try:
                await client.post("http://provider/side")
            except Exception:  # noqa: BLE001 - what `_triage_tier` does
                return None

        with pytest.raises(request_scope.ClaimRefused):
            await request_scope.side_call(swallows)
        raise request_scope.ClaimRefused()

    assert _status(drive(handler, headers={"x-cheaper-rid": RID, "x-api-key": API_KEY})) == 503


def test_waits_takes_percentiles_over_the_last_100_of_the_last_10_minutes(clock):
    for ms in range(1, 151):  # the first 50 fall out of the last 100
        request_scope._record_wait(ms / 1000)
    got = request_scope.waits()
    assert got["count"] == 150 and got["total_s"] == pytest.approx(sum(range(1, 151)) / 1000)
    assert got["p50_ms"] == pytest.approx(100) and got["p95_ms"] == pytest.approx(145)
    clock.now += 601
    assert request_scope.waits() == {"count": 150, "total_s": pytest.approx(got["total_s"]), "p50_ms": 0, "p95_ms": 0}


# ---- after the answer ----

def test_tail_runs_once_after_the_first_part_and_errors_are_counted(world, clock):
    events: list = []

    async def handler(scope, receive, send):
        client = world.client()

        async def later():
            clock.now += 10  # no deadline is left to share after the answer
            reply = await request_scope.side_call(lambda: client.post("http://provider/count"))
            events.append(("tail", reply.status_code))

        def broken():
            events.append("broken")
            raise ValueError("made up")

        await client.post("http://provider/v1/messages")
        request_scope.on_tail(later)
        request_scope.on_tail(broken)
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await asyncio.sleep(0.01)
        events.append("start sent")
        await send({"type": "http.response.body", "body": b"a", "more_body": True})
        await asyncio.sleep(0.01)
        events.append("first sent")
        await send({"type": "http.response.body", "body": b"b"})

    sent = drive(handler, headers={"x-cheaper-rid": RID, "x-api-key": API_KEY})
    assert _body(sent) == b"ab"
    assert events[0] == "start sent" and events[-1] == "first sent"
    assert sorted(map(str, events[1:-1])) == sorted(["('tail', 200)", "broken"])
    assert request_scope.counts()["tail_errors"] == 1


def test_a_refusal_after_the_answer_does_not_cut_it_short(world):
    async def handler(scope, receive, send):
        client = world.client()
        request_scope.on_tail(lambda: client.post("http://provider/count"))
        world.claim_status = 409
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"a", "more_body": True})
        await asyncio.sleep(0.02)
        await send({"type": "http.response.body", "body": b"b"})

    assert _body(drive(handler)) == b"ab"
    assert request_scope.counts() == {"claim_refused": 0, "tail_errors": 1}


def test_tail_does_not_run_for_a_refused_request_and_runs_at_once_outside_one(world):
    world.claim_status = 409
    ran: list = []

    async def handler(scope, receive, send):
        request_scope.on_tail(lambda: ran.append("tail"))
        await world.client().post("http://provider/v1/messages")

    drive(handler)
    assert ran == []

    async def alone():
        request_scope.on_tail(lambda: ran.append("alone"))
        await asyncio.sleep(0.01)

    asyncio.run(alone())
    assert ran == ["alone"]


# ---- a refusal by the provider ----

@pytest.fixture
def plan(monkeypatch):
    calls: list = []
    monkeypatch.setitem(sys.modules, "conversation_plan", types.SimpleNamespace(refused=lambda: calls.append(1)))
    return calls


def _streamed(status, chunks, headers=None):
    async def handler(scope, receive, send):
        async def body():
            for chunk in chunks:
                yield chunk

        await StreamingResponse(body(), status_code=status, headers=headers)(scope, receive, send)

    return handler


ERROR = b'{"type":"error","error":{"message":"thinking blocks are ' + MARKER + b'"}}'


@pytest.mark.parametrize("status, chunks, headers, told", [
    (400, [ERROR], None, 1),
    (400, [ERROR[:50], ERROR[50:70], ERROR[70:]], None, 1),
    (400, [MARKER, MARKER], None, 1),
    (400, [gzip.compress(ERROR)], {"content-encoding": "gzip"}, 1),
    (400, [b'{"error":"something else"}'], None, 0),
    (200, [ERROR], None, 0),
    (400, [b" " * 8192, MARKER], None, 0),
])
def test_a_refusal_is_seen_in_a_streamed_400_and_the_body_is_unchanged(plan, status, chunks, headers, told):
    sent = drive(_streamed(status, chunks, headers))
    assert _status(sent) == status and _body(sent) == b"".join(chunks)
    assert len(plan) == told


def test_a_broken_plan_module_does_not_break_the_answer(monkeypatch):
    def boom():
        raise RuntimeError("made up")

    monkeypatch.setitem(sys.modules, "conversation_plan", types.SimpleNamespace(refused=boom))
    sent = drive(_streamed(400, [ERROR]))
    assert _body(sent) == ERROR
    assert request_scope.counts()["tail_errors"] == 1


# ---- what is left alone ----

@pytest.mark.parametrize("kind", ["websocket", "lifespan"])
def test_web_sockets_and_start_up_pass_untouched(kind):
    seen: list = []

    async def app(scope, receive, send):
        seen.extend([scope, receive, send, request_scope._current()])

    scope = {"type": kind, "headers": [(b"x-cheaper-rid", RID.encode())]}

    async def receive():
        return {}

    async def send(message):
        pass

    asyncio.run(request_scope.RequestScopeMiddleware(app)(scope, receive, send))
    assert seen == [scope, receive, send, None]
    assert scope["headers"] == [(b"x-cheaper-rid", RID.encode())]


# ---- the parent watch ----

class Parent:
    def __init__(self, clock):
        self.clock, self.pid, self.answers, self.killed, self.ended = clock, 4321, True, [], 0

    def watch(self):
        return request_scope.ParentWatch(FRONT, probe=lambda url, patience: self.answers, getppid=lambda: self.pid,
                                         kill=lambda pid, sig: self.killed.append((pid, sig)), end=self._end,
                                         clock=self.clock)

    def _end(self):
        self.ended += 1


def _ticks(watch, clock, n, step=5.0):
    out = []
    for _ in range(n):
        clock.now += step
        out.append(watch.tick())
    return out


def test_three_misses_in_a_row_end_the_parent_and_then_the_engine():
    clock = Clock()
    parent = Parent(clock)
    watch = parent.watch()
    parent.answers = False
    assert _ticks(watch, clock, 2) == [False, False]
    parent.answers = True
    assert _ticks(watch, clock, 1) == [False]
    parent.answers = False
    assert _ticks(watch, clock, 3) == [False, False, True]
    assert parent.killed == [(4321, getattr(signal, "SIGKILL", signal.SIGTERM))] if os.name != "nt" else not parent.killed
    assert parent.ended == 1


def test_a_sleeping_computer_causes_no_miss():
    clock = Clock()
    parent = Parent(clock)
    watch = parent.watch()
    parent.answers = False
    assert _ticks(watch, clock, 2) == [False, False]
    assert _ticks(watch, clock, 1, step=3600.0) == [False]  # it slept: this probe and the two before do not count
    assert _ticks(watch, clock, 2) == [False, False]
    assert parent.killed == [] and parent.ended == 0


@pytest.mark.parametrize("new_parent", [1, 999])
def test_a_parent_that_changed_ends_the_engine_and_nothing_is_signalled(new_parent):
    clock = Clock()
    parent = Parent(clock)
    watch = parent.watch()
    parent.pid = new_parent
    assert _ticks(watch, clock, 1) == [True]
    assert parent.killed == [] and parent.ended == 1


def test_process_one_is_never_signalled():
    clock = Clock()
    parent = Parent(clock)
    parent.pid, parent.answers = 1, False
    assert _ticks(parent.watch(), clock, 3) == [False, False, True]
    assert parent.killed == [] and parent.ended == 1


def test_no_front_door_no_watch(monkeypatch):
    monkeypatch.delenv("CHEAPER_FRONT_URL")
    assert request_scope.watch_parent() is None


class _NotFound(BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802 - the claims port answers 404 to all but a claim
        self.send_response(404)
        self.send_header("content-length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def claims_port():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _NotFound)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def test_any_answer_is_alive_and_silence_is_a_miss(claims_port):
    assert request_scope._answers(claims_port, 1.0) is True
    with socket.socket() as silent:
        silent.bind(("127.0.0.1", 0))
        silent.listen(8)
        assert request_scope._answers(f"http://127.0.0.1:{silent.getsockname()[1]}", 0.2) is False


CHILD = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
import request_scope
request_scope.watch_parent(url=sys.argv[2], interval=0.1, patience=0.3)
open(sys.argv[3], "w").write(str(os.getpid()))
time.sleep(60)
"""

PARENT = """
import socket, subprocess, sys, time
url = sys.argv[2]
if url == "silent":  # a front door that is stuck: the port opens and nothing answers
    s = socket.socket(); s.bind(("127.0.0.1", 0)); s.listen(64)
    url = "http://127.0.0.1:%d" % s.getsockname()[1]
subprocess.Popen([sys.executable, "-c", sys.argv[4], sys.argv[1], url, sys.argv[3]])
time.sleep(60)
"""


def _alive(pid):
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _wait_for(check, seconds=20.0):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if check():
            return True
        time.sleep(0.05)
    return False


@pytest.mark.skipif(os.name == "nt", reason="the parent's id does not change on Windows")
@pytest.mark.parametrize("how", ["killed", "stuck"])
def test_the_process_ends_with_its_parent(tmp_path, claims_port, how):
    mark = tmp_path / "child.pid"
    url = claims_port if how == "killed" else "silent"
    parent = subprocess.Popen([sys.executable, "-c", PARENT, APP_DIR, url, str(mark), CHILD])
    child = 0
    try:
        assert _wait_for(lambda: mark.exists() and mark.read_text() != "")
        child = int(mark.read_text())
        if how == "killed":
            time.sleep(0.5)  # an answering front door is left alone
            assert _alive(child) and parent.poll() is None
            parent.kill()
        assert _wait_for(lambda: parent.poll() is not None)
        assert parent.returncode == -signal.SIGKILL
        assert _wait_for(lambda: not _alive(child))
    finally:
        if parent.poll() is None:
            parent.kill()
        parent.wait()
        if child and _alive(child):
            os.kill(child, signal.SIGKILL)
