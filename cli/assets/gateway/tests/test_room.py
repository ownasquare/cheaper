"""room.py and its calls (spec 002 T091, contracts/request-scope.md "Line and connections"), with a small ASGI app.

The claims port and the provider are stand-ins; the provider can hold its answers. One test uses a real loopback
server, so that the shared client's own connection limits are in the path. Every login and session here is made up.
"""

from __future__ import annotations

import asyncio
import json
import resource
import time

import httpx
import pytest
from starlette.responses import StreamingResponse

import conversation_plan
import request_scope
import room

RID = "0123456789abcdef" * 2
FRONT = "http://127.0.0.1:9"
BODY = {"model": "made-up", "messages": [{"role": "user", "content": "hello"}]}


class World:
    def __init__(self):
        self.claims = 0
        self.arrived: list = []                  # names, in the order the provider got them
        self.gate: asyncio.Event | None = None   # set: provider answers are held until it opens

    async def _claim(self, request):
        self.claims += 1
        return httpx.Response(200)

    async def _provider(self, request):
        self.arrived.append(request.headers.get("x-name", ""))
        if self.gate is not None and request.url.path == "/hold":
            await self.gate.wait()
        return httpx.Response(200, json={"ok": True})

    def client(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(self._provider),
                                 event_hooks={"request": [request_scope.on_provider_request]})


@pytest.fixture(autouse=True)
def _fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("CHEAPER_FRONT_URL", FRONT)
    monkeypatch.setattr(conversation_plan, "PATH", str(tmp_path / "plans.db"))
    monkeypatch.setattr(room, "_fitted", True)
    request_scope.reset()
    monkeypatch.setattr(room, "_fitted", True)   # `reset` clears it; the machine's file limit is not under test
    conversation_plan.reset()
    yield
    request_scope.reset()
    conversation_plan.reset()


@pytest.fixture
def world(monkeypatch):
    w = World()
    monkeypatch.setattr(request_scope, "claim_transport", httpx.MockTransport(w._claim))
    return w


@pytest.fixture
def edits(monkeypatch):
    """Sessions whose name begins with `edit` count as edited conversations."""
    monkeypatch.setattr(conversation_plan, "has_edits",
                        lambda headers: headers.get("x-session-id", "").startswith("edit"))


async def drive(handler, name="a", *, method="POST", rid=True, path="/v1/messages", body=None, leave=None):
    """One request through the wrapper. Returns what was sent to the client."""
    headers = [(b"x-session-id", name.encode())]
    if rid:
        headers.append((b"x-cheaper-rid", RID.encode()))
    scope = {"type": "http", "method": method, "path": path, "asgi": {"spec_version": "2.3"}, "headers": headers}
    queue = [{"type": "http.request", "body": json.dumps(body or BODY).encode(), "more_body": False}]
    sent: list = []

    async def receive():
        if queue:
            return queue.pop(0)
        await (leave or asyncio.Event()).wait()
        return {"type": "http.disconnect"}

    async def send(message):
        sent.append(message)

    async def app(scope, receive, send):
        await receive()
        await handler(scope, receive, send)

    await request_scope.RequestScopeMiddleware(app)(scope, receive, send)
    return sent


def calls(client, name, path="/now"):
    async def handler(scope, receive, send):
        await client.post("http://provider" + path, headers={"x-name": name})
        await _answer(send)

    return handler


async def _answer(send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"done"})


def status(sent):
    return sent[0]["status"]


async def until(check, seconds=5.0):
    end = time.monotonic() + seconds
    while not check():
        assert time.monotonic() < end, "it did not happen"
        await asyncio.sleep(0.005)


async def hold(world, client, names):
    """Requests whose answers the provider holds. Returns their tasks once all have arrived there."""
    before = len(world.arrived)
    tasks = []
    for name in names:
        tasks.append(asyncio.ensure_future(drive(calls(client, name, "/hold"), name)))
        await until(lambda: len(world.arrived) == before + len(tasks))
    return tasks


def planned(name):
    """An edited conversation in the real plan store."""
    headers = {"x-session-id": name}
    plan = conversation_plan.Plan(key=conversation_plan._key(BODY, headers), features={"made_up": "0" * 8},
                                  who=conversation_plan._who_of(headers), created_at=conversation_plan._now_ms(),
                                  last_seen=conversation_plan._now_ms())
    conversation_plan._insert(plan)
    conversation_plan._remember(plan)
    return plan


# ---- places ----

def test_the_last_40_places_are_for_edited_conversations_only_and_400_are_all(world, edits):
    async def go():
        world.gate = asyncio.Event()
        client = world.client()
        held = await hold(world, client, [f"plain{i}" for i in range(360)])
        assert room.places() == {"total": 400, "free": 40, "waiting": 0}

        claims, started = world.claims, time.monotonic()
        refused = await drive(calls(client, "one-too-many"), "one-too-many")
        assert status(refused) == 503
        assert time.monotonic() - started < 5
        assert world.claims == claims and "one-too-many" not in world.arrived   # not claimed, not sent

        held += await hold(world, client, [f"edit{i}" for i in range(40)])
        assert room.places()["free"] == 0
        claims = world.claims
        assert status(await drive(calls(client, "edit-too-many"), "edit-too-many")) == 503
        assert world.claims == claims

        world.gate.set()
        assert [status(s) for s in await asyncio.gather(*held)] == [200] * 400
        assert room.places() == {"total": 400, "free": 400, "waiting": 0}
        assert room.counts()["no_place"] == 2
        assert request_scope.counts()["claim_refused"] == 0

    asyncio.run(go())


def test_an_edited_conversation_that_gets_no_place_is_broken_by_the_deadline(world, monkeypatch):
    async def go():
        monkeypatch.setattr(room._places, "size", 0)
        monkeypatch.setattr(request_scope, "STAGE_MS", 100)
        plan = planned("edit-me")

        async def handler(scope, receive, send):
            request_scope._current().plan = plan
            await world.client().post("http://provider/now")
            await _answer(send)

        assert status(await drive(handler, "edit-me")) == 503
        assert plan.broken == "deadline" and world.claims == 0

    asyncio.run(go())


def test_the_edited_request_that_arrives_last_gets_the_next_place(world, edits, monkeypatch):
    async def go():
        monkeypatch.setattr(room._places, "size", 1)
        monkeypatch.setattr(room._places, "reserved", 0)
        world.gate = asyncio.Event()
        client = world.client()
        held = await hold(world, client, ["holder"])
        tasks = []
        for name in ("plain1", "plain2", "edit-last"):
            tasks.append(asyncio.ensure_future(drive(calls(client, name), name)))
            await until(lambda: room.places()["waiting"] == len(tasks))
        world.gate.set()
        await asyncio.gather(*held, *tasks)
        assert world.arrived == ["holder", "edit-last", "plain1", "plain2"]

    asyncio.run(go())


def test_a_place_comes_back_after_the_client_leaves(world):
    async def go():
        client, leave = world.client(), asyncio.Event()

        async def handler(scope, receive, send):
            await client.post("http://provider/now")

            async def endless():
                while True:
                    yield b"."
                    await asyncio.sleep(0.01)

            await StreamingResponse(endless())(scope, receive, send)

        task = asyncio.ensure_future(drive(handler, leave=leave))
        await until(lambda: room.places()["free"] == 399)
        leave.set()
        await asyncio.wait_for(task, 5)
        assert room.places()["free"] == 400

    asyncio.run(go())


def test_one_place_for_a_request_however_many_calls_it_makes_and_none_for_get_or_a_tail(world):
    async def go():
        client = world.client()
        seen = []

        async def handler(scope, receive, send):
            await asyncio.gather(client.post("http://provider/now"), client.post("http://provider/now"))
            await client.get("http://provider/now")
            seen.append(room.places()["free"])
            request_scope.on_tail(lambda: client.post("http://provider/now", headers={"x-name": "tail"}))
            await _answer(send)

        async def only_get(scope, receive, send):
            await client.get("http://provider/now")
            seen.append(room.places()["free"])
            await _answer(send)

        await drive(handler)
        await until(lambda: "tail" in world.arrived)
        await drive(only_get, method="GET")
        assert seen == [399, 400] and room.places()["free"] == 400

    asyncio.run(go())


@pytest.fixture
def open_files():
    """Both ends of every held connection are in this process, so it needs more files than the usual 256."""
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    want = 1024 if hard == resource.RLIM_INFINITY else min(1024, hard)
    if soft != resource.RLIM_INFINITY and soft < want:
        resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
    yield
    resource.setrlimit(resource.RLIMIT_NOFILE, (soft, hard))


def test_150_answers_that_never_end_do_not_delay_the_next_request(world, open_files):
    """Over real connections, with the limits `room.client_limits` gives the shared client."""
    async def go():
        forever = asyncio.Event()
        open_now = []

        async def serve(reader, writer):
            line = await reader.readline()
            while (await reader.readline()).strip():
                pass
            writer.write(b"HTTP/1.1 200 OK\r\ncontent-length: 2\r\nconnection: close\r\n\r\n")
            if b"/hold" in line:
                open_now.append(writer)
                await writer.drain()
                await forever.wait()
            writer.write(b"ok")
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(serve, "127.0.0.1", 0, backlog=512)
        base = f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}"
        client = httpx.AsyncClient(limits=room.client_limits(), trust_env=False,
                                   timeout=httpx.Timeout(30.0, pool=room.POOL_WAIT_S),
                                   event_hooks={"request": [request_scope.on_provider_request]})

        def asks(path):
            async def handler(scope, receive, send):
                async with client.stream("POST", base + path) as reply:
                    await reply.aread()
                await _answer(send)

            return handler

        held = [asyncio.ensure_future(drive(asks("/hold"), f"h{i}")) for i in range(150)]
        await until(lambda: len(open_now) == 150, 20)
        started = time.monotonic()
        assert status(await drive(asks("/now"), "next")) == 200
        assert time.monotonic() - started < 5
        forever.set()
        await asyncio.gather(*held)
        await client.aclose()
        server.close()

    asyncio.run(go())


def test_the_client_limits_hold_every_place_and_20_more():
    limits = room.client_limits()
    assert limits.max_connections == limits.max_keepalive_connections == 420
    assert room.POOL_WAIT_S == 1.0


@pytest.mark.parametrize("soft, hard, total, reserved, asked", [
    (256, resource.RLIM_INFINITY, 400, 40, 2048),
    (256, 256, 128, 40, None),
    (100, 100, 50, 25, None),
    (100_000, 100_000, 400, 40, None),
])
def test_the_places_fit_the_number_of_files_the_system_allows(monkeypatch, soft, hard, total, reserved, asked):
    raised = []
    monkeypatch.setattr(resource, "getrlimit", lambda what: (soft, hard))
    monkeypatch.setattr(resource, "setrlimit", lambda what, value: raised.append(value[0]))
    room.reset()
    room._fit()
    assert (room.places()["total"], room._places.reserved) == (total, reserved)
    assert raised == ([] if asked is None else [asked])


# ---- the line ----

def test_an_edited_request_that_arrives_last_goes_first(world, edits):
    async def go():
        client = world.client()
        holder = await room.turn(False, 1)
        tasks = []
        for name in ("plain1", "plain2", "edit-last"):
            tasks.append(asyncio.ensure_future(drive(calls(client, name), name)))
            await until(lambda: room.places()["waiting"] == len(tasks))
        assert world.arrived == [] and world.claims == 0
        holder.release()
        await asyncio.gather(*tasks)
        assert world.arrived == ["edit-last", "plain1", "plain2"]

    asyncio.run(go())


def test_50_at_the_same_moment_are_worked_on_one_at_a_time(world, edits):
    async def go():
        client = world.client()
        working, most = [0], [0]

        async def handler(scope, receive, send):
            working[0] += 1
            most[0] = max(most[0], working[0])
            for _ in range(3):
                await asyncio.sleep(0)
            working[0] -= 1
            await client.post("http://provider/now")
            await _answer(send)

        sent = await asyncio.gather(*[drive(handler, f"edit{i}" if i % 2 else f"plain{i}") for i in range(50)])
        assert [status(s) for s in sent] == [200] * 50
        assert most[0] == 1 and world.claims == 50
        assert room.places() == {"total": 400, "free": 400, "waiting": 0}

    asyncio.run(go())


def test_no_turn_in_time_is_not_claimed_and_is_closed(world, monkeypatch):
    async def go():
        monkeypatch.setattr(request_scope, "STAGE_MS", 100)
        holder = await room.turn(False, 1)
        sent = await asyncio.wait_for(drive(calls(world.client(), "late"), "late"), 5)
        assert status(sent) == 503 and (b"connection", b"close") in sent[0]["headers"]
        assert world.claims == 0 and world.arrived == []
        assert room.counts()["no_turn"] == 1 and room.places()["waiting"] == 0
        holder.release()
        assert status(await drive(calls(world.client(), "next"), "next")) == 200

    asyncio.run(go())


@pytest.mark.parametrize("path, broken", [("/v1/messages", "deadline"), ("/v1/messages/count_tokens", None)])
def test_an_edited_conversation_that_gets_no_turn_is_broken_by_the_deadline(world, monkeypatch, path, broken):
    async def go():
        monkeypatch.setattr(request_scope, "STAGE_MS", 100)
        plan = planned("edit-me")
        other = planned("edit-other")
        holder = await room.turn(False, 1)
        assert status(await drive(calls(world.client(), "x"), "edit-me", path=path)) == 503
        assert plan.broken == broken and other.broken is None
        conversation_plan.reset()     # a restart: the mark is in the file
        assert conversation_plan._read(plan.key).broken == broken
        holder.release()

    asyncio.run(go())


def test_a_turn_held_past_its_deadline_ends_by_itself(world, monkeypatch):
    async def go():
        monkeypatch.setattr(request_scope, "STAGE_MS", 200)
        stuck = asyncio.Event()

        async def never_calls(scope, receive, send):
            await stuck.wait()
            await _answer(send)

        first = asyncio.ensure_future(drive(never_calls, "stuck"))
        await until(lambda: room._turns.used == 1)
        await asyncio.sleep(0.4)
        assert status(await drive(calls(world.client(), "next"), "next")) == 200
        stuck.set()
        await first

    asyncio.run(go())


def test_a_get_to_the_provider_ends_the_turn(world):
    async def go():
        client, gate = world.client(), asyncio.Event()
        seen = []

        async def handler(scope, receive, send):
            seen.append(room._turns.used)
            await client.get("http://provider/now")      # model discovery
            seen.append(room._turns.used)
            await _answer(send)

        await drive(handler)
        assert seen == [1, 0]

    asyncio.run(go())


def test_the_turn_is_given_up_for_a_side_call_and_taken_again(world):
    async def go():
        seen = []

        async def handler(scope, receive, send):
            client = world.client()

            async def classify():
                seen.append(room._turns.used)
                await client.post("http://provider/now")
                return "haiku"

            request_scope._current().login = "key"
            assert await request_scope.side_call(classify) == "haiku"
            seen.append(room._turns.used)
            await client.post("http://provider/now")
            seen.append(room._turns.used)
            await _answer(send)

        assert status(await drive(handler)) == 200
        assert seen == [0, 1, 0] and world.claims == 1

    asyncio.run(go())


def test_an_answer_that_starts_without_a_provider_call_ends_the_turn(world):
    async def go():
        seen = []

        async def handler(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            seen.append(room._turns.used)
            await send({"type": "http.response.body", "body": b""})

        await drive(handler)
        assert seen == [0]

    asyncio.run(go())


def test_a_waiter_that_is_cancelled_leaves_the_line_and_passes_a_granted_turn_on():
    async def go():
        holder = await room.turn(False, 1)
        gone = asyncio.ensure_future(room.turn(True, 30))
        stays = asyncio.ensure_future(room.turn(False, 30))
        await until(lambda: room.places()["waiting"] == 2)
        holder.release()      # grants `gone` ...
        gone.cancel()         # ... which leaves before it runs
        ticket = await asyncio.wait_for(stays, 5)
        assert ticket is not None and room._turns.used == 1
        ticket.release()
        ticket.release()
        assert room._turns.used == 0 and room.places()["waiting"] == 0

    asyncio.run(go())


# ---- when nothing may wait or be refused ----

@pytest.mark.parametrize("rid, front", [(False, FRONT), (True, "")])
def test_without_a_front_door_nothing_waits_and_nothing_is_refused(world, monkeypatch, rid, front):
    async def go():
        monkeypatch.setenv("CHEAPER_FRONT_URL", front)
        monkeypatch.setattr(room._places, "size", 0)
        holder = await room.turn(False, 1)
        sent = await asyncio.wait_for(drive(calls(world.client(), "a"), rid=rid), 0.5)
        assert status(sent) == 200 and world.arrived == ["a"]
        assert room.counts() == {"no_turn": 0, "no_place": 0, "faults": 0}
        holder.release()

    asyncio.run(go())


def test_a_body_the_front_door_cannot_have_kept_is_never_refused(world, monkeypatch):
    async def go():
        monkeypatch.setattr(request_scope, "COPY_LIMIT", 10)
        monkeypatch.setattr(request_scope, "STAGE_MS", 100)
        monkeypatch.setattr(room._places, "size", 0)
        holder = await room.turn(False, 1)
        assert status(await drive(calls(world.client(), "big"), "big")) == 200
        assert world.arrived == ["big"] and world.claims == 1
        holder.release()

    asyncio.run(go())


def test_a_fault_in_the_room_neither_delays_nor_refuses(world, monkeypatch):
    async def go():
        async def broken(*args, **kwargs):
            raise RuntimeError("made up")

        monkeypatch.setattr(room, "turn", broken)
        monkeypatch.setattr(room, "slot", broken)
        assert status(await asyncio.wait_for(drive(calls(world.client(), "a")), 0.5)) == 200
        assert world.arrived == ["a"] and room.counts()["faults"] == 2

    asyncio.run(go())


# ---- short ----

def test_short_when_an_edited_one_waits():
    async def go():
        holder = await room.turn(False, 1)
        assert not room.short()
        waiter = asyncio.ensure_future(room.turn(True, 30))
        await until(lambda: room.places()["waiting"] == 1)
        assert room.short()
        holder.release()
        (await waiter).release()
        assert not room.short()

    asyncio.run(go())


def test_short_below_80_free_places(monkeypatch):
    monkeypatch.setattr(room._places, "used", 320)
    assert not room.short()
    monkeypatch.setattr(room._places, "used", 321)
    assert room.short()


def test_short_when_the_newest_in_the_line_would_use_half_its_deadline():
    async def go():
        room._holds.extend([0.15])
        holder = await room.turn(False, 1)
        waiters = []
        for expected in (False, False, True):     # 150, 300 and 450 ms of waiting against 400
            waiters.append(asyncio.ensure_future(room.turn(False, 30)))
            await until(lambda: room.places()["waiting"] == len(waiters))
            assert room.short() is expected
        for task in waiters:
            task.cancel()
        holder.release()

    asyncio.run(go())


def test_while_short_a_new_conversation_gets_no_edits(world, monkeypatch):
    async def go():
        monkeypatch.setattr(room._places, "used", 399)
        made = []

        async def handler(scope, receive, send):
            made.append(conversation_plan.begin(BODY, {"x-session-id": "new"}))
            await _answer(send)

        await drive(handler, "new")
        assert made[0].short and made[0].features == {}

    asyncio.run(go())
