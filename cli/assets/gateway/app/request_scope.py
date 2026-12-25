"""One scope per request (spec 002 T014, contracts/request-scope.md "request_scope.py").

A plain ASGI wrapper (`RequestScopeMiddleware`) plus one request hook on the shared HTTP client
(`on_provider_request`). Behind the front door the hook claims the request before the first call that is not GET or
HEAD, so it can no longer be taken back and sent twice. Before that, such a request waits its turn and then for a
connection (`room.py`); one whose time runs out is not claimed, and the front door sends its copy. Nothing here writes
a header, a body or a login anywhere.

docs/routing/request-scope.md and line-and-connections.md say what each name does and why.
"""

from __future__ import annotations

import asyncio
import contextvars
import http.client
import inspect
import math
import os
import re
import signal
import threading
import time
import urllib.parse
import zlib
from collections import deque
from typing import Any, Callable, Optional

import httpx
from starlette.datastructures import Headers

import limits
import room

_RID_HEADER = b"x-cheaper-rid"
_RID = re.compile(r"[0-9a-f]{32}")
_MARKER = b"bound to a different conversation"
_SNIFF = 8 * 1024
CLAIM_SECONDS = 0.5
TAIL_SECONDS = 5.0
STAGE_SHARE = 0.8  # of wait_one_ms
# The front door keeps no copy of a body above this (front-door.md, "Copies"), so such a request is never left to it.
COPY_LIMIT = 64 * 1024 * 1024
_PLANNED_PATHS = ("/v1/messages", "/v1/chat/completions")   # where `conversation_plan.begin` is called

_wait_one = (limits.load()["limits"].get("wait_one_ms") or {}).get("hard") or 1000
STAGE_MS = STAGE_SHARE * _wait_one

_now = time.monotonic
claim_transport: Optional[httpx.AsyncBaseTransport] = None  # tests put a stand-in claims port here

_SCOPE: contextvars.ContextVar[Optional["Scope"]] = contextvars.ContextVar("cheaper_scope", default=None)
_SIDE: contextvars.ContextVar[bool] = contextvars.ContextVar("cheaper_side_call", default=False)
_TAIL: contextvars.ContextVar[bool] = contextvars.ContextVar("cheaper_tail", default=False)

_tasks: set = set()
_recent: deque = deque(maxlen=100)  # (when, seconds)
_total = {"waits": 0, "seconds": 0.0}
_counts = {"claim_refused": 0, "tail_errors": 0}
_client: tuple = (None, None, None)  # (event loop, transport, client)


class ClaimRefused(Exception):
    """The front door did not give this request to the engine. Deliberately not an HTTP client error."""


class RoomFull(ClaimRefused):
    """No turn or no place in time (room.py): the request is not claimed, so the front door sends its copy."""


class Scope:
    def __init__(self, rid: Optional[str], headers: list):
        self.rid = rid
        self.front_url = os.environ.get("CHEAPER_FRONT_URL", "")
        self.login = _login_of(headers)  # the kind only; no header is kept
        self.arrived: Optional[float] = None  # when the last body part came
        self.waited = False
        self.claim: Optional[asyncio.Future] = None
        self.refused = False
        self.started = False
        self.answered = False
        self.done = False
        self.tail: list = []
        # The line and the places (room.py). Only for a request the front door can take back.
        self.edited = False
        self.may_refuse = True      # False once the body is too large for the front door to have kept
        self.late = False           # refused for want of time, not by the front door
        self.turn: Optional[room.Ticket] = None
        self.place: Optional[room.Ticket] = None
        self.placing: Optional[asyncio.Future] = None


def _current() -> Optional[Scope]:
    scope = _SCOPE.get()
    if scope is None or (scope.done and not _TAIL.get()):
        return None  # a task that outlived its request is a background task
    return scope


def reset() -> None:
    """Forget the figures. For tests."""
    _recent.clear()
    _total.update(waits=0, seconds=0.0)
    _counts.update(claim_refused=0, tail_errors=0)
    room.reset()


def counts() -> dict:
    return dict(_counts)


# ---- login ----

def _form(value: str) -> str:
    """The kind one credential has by its form. Only a known form counts as a key."""
    if value.startswith("sk-ant-oat"):
        return "subscription"
    if value.startswith("sk-ant-api") or (value.startswith("sk-") and not value.startswith("sk-ant-")):
        return "key"
    return "unknown"


def _login_of(headers: list) -> str:
    """The kind of login these request headers carry."""
    forms = set()
    for name, value in headers:
        name, text = name.lower(), value.decode("latin-1").strip()
        if not text:
            continue
        if name in (b"x-api-key", b"api-key"):
            forms.add(_form(text))
        elif name == b"authorization":
            scheme, _, token = text.partition(" ")
            forms.add(_form(token.strip()) if scheme.lower() == "bearer" else "unknown")
    if "subscription" in forms:
        return "subscription"
    return "key" if forms == {"key"} else "unknown"


def login_kind() -> str:
    """``key``, ``subscription`` or ``unknown``. ``unknown`` is treated like ``subscription`` everywhere."""
    scope = _current()
    return "unknown" if scope is None else scope.login


# ---- the line and the places ----

def _claimable(scope: Scope) -> bool:
    return scope.rid is not None and bool(scope.front_url)


def _end_turn(scope: Scope) -> None:
    if scope.turn is not None:
        scope.turn.release()


async def _take_turn(scope: Scope) -> bool:
    """False only when the line was waited in for all the time there was. A fault in it delays and refuses nothing."""
    try:
        scope.turn = await room.turn(scope.edited, time_left() / 1000, STAGE_MS / 1000)
    except Exception:  # noqa: BLE001
        room.fault()
        return True
    return scope.turn is not None


async def _find_place(scope: Scope) -> bool:
    try:
        scope.place = await room.slot(scope.edited, time_left() / 1000)
    except Exception:  # noqa: BLE001
        room.fault()
        return True
    if scope.place is None:
        return False
    if scope.done:
        scope.place.release()
    return True


def _too_late(scope: Scope) -> RoomFull:
    scope.late = scope.refused = True
    return RoomFull("no turn or no place in time")


async def _take_place(scope: Scope) -> None:
    """One place for each request, taken before the claim."""
    if scope.placing is None:
        scope.placing = asyncio.ensure_future(_find_place(scope))
    # Shielded: a side call that is given up must not leave the line and join it again at the back.
    if await asyncio.shield(scope.placing) or not scope.may_refuse:
        return
    if scope.edited:
        try:
            import conversation_plan  # here, because it imports this module

            conversation_plan.broken("deadline")
        except Exception:  # noqa: BLE001
            room.fault()
    raise _too_late(scope)


def _has_edits(headers: list) -> bool:
    try:
        import conversation_plan

        return bool(conversation_plan.has_edits(Headers(raw=headers)))
    except Exception:  # noqa: BLE001
        return False


def _gave_up(raw: bytes, headers: list) -> None:
    try:
        import conversation_plan

        conversation_plan.gave_up(raw, Headers(raw=headers))
    except Exception:  # noqa: BLE001
        room.fault()


# ---- the claim ----

def _claim_client() -> httpx.AsyncClient:
    global _client
    loop = asyncio.get_running_loop()
    if _client[0] is not loop or _client[1] is not claim_transport:
        # Kept alive, but for less than the 5 seconds after which the front door closes an idle connection.
        client = httpx.AsyncClient(transport=claim_transport, trust_env=False, timeout=CLAIM_SECONDS,
                                   limits=httpx.Limits(keepalive_expiry=4.0))
        _client = (loop, claim_transport, client)
    return _client[2]


async def _ask(front_url: str, rid: str) -> bool:
    """True only for a 200. Never raises, so a claim nobody waits for any more leaves no warning."""
    if not _RID.fullmatch(rid):
        return False
    try:
        url = f"{front_url.rstrip('/')}/claim/{rid}"
        reply = await asyncio.wait_for(_claim_client().post(url), CLAIM_SECONDS)
    except Exception:  # noqa: BLE001 - whatever went wrong, the request was not given to us
        return False
    return reply.status_code == 200


async def _claim(scope: Scope) -> None:
    if scope.claim is None:
        scope.claim = asyncio.ensure_future(_ask(scope.front_url, scope.rid))
    # Shielded: a side call that is given up must not leave the answer unread and ask a second time.
    if not await asyncio.shield(scope.claim):
        if not _TAIL.get():
            scope.refused = True
        raise ClaimRefused("the front door did not give this request to the engine")


def _record_wait(seconds: float) -> None:
    _recent.append((_now(), seconds))
    _total["waits"] += 1
    _total["seconds"] += seconds


async def on_provider_request(request: httpx.Request) -> None:
    """Request hook of the shared client."""
    scope = _current()
    if scope is None:
        return
    if not _SIDE.get() and not _TAIL.get():
        _end_turn(scope)    # at any call, a GET included: model discovery must not hold up the line
    if request.method.upper() in ("GET", "HEAD"):
        return
    if _claimable(scope):
        if not _TAIL.get():
            if scope.late:
                raise RoomFull("already given up")
            await _take_place(scope)
        await _claim(scope)
    if not scope.waited and not _SIDE.get() and not _TAIL.get():
        scope.waited = True
        _record_wait(0.0 if scope.arrived is None else max(0.0, _now() - scope.arrived))


# ---- time ----

def time_left() -> float:
    """Milliseconds until the stage deadline, counted from the last body byte."""
    scope = _current()
    if scope is None or scope.arrived is None:
        return STAGE_MS
    return max(0.0, STAGE_MS - (_now() - scope.arrived) * 1000)


async def side_call(make: Callable[[], Any]) -> Any:
    """A provider call Cheaper makes for itself. ``None`` without a key, without time, or when it fails."""
    if login_kind() != "key":
        return None
    scope = _current()
    budget = TAIL_SECONDS if _TAIL.get() else time_left() / 1000
    if budget <= 0:
        return None
    if scope.refused:
        raise ClaimRefused("already refused")
    result = None
    held = scope.turn is not None and scope.turn.held
    _end_turn(scope)    # the line moves on while the provider thinks
    mark = _SIDE.set(True)
    try:
        result = await asyncio.wait_for(make(), budget)
    except ClaimRefused:
        raise
    except Exception:  # noqa: BLE001 - given up or failed: the router decides without it
        pass
    finally:
        _SIDE.reset(mark)
    if held and not scope.refused:
        await _take_turn(scope)    # it is claimed by now: without a turn in time it goes on all the same
    if scope.refused:  # `make` swallowed it
        raise ClaimRefused("already refused")
    return result


def waits() -> dict:
    """``count`` and ``total_s`` since the start; percentiles over the last 100 requests of the last 10 minutes."""
    since = _now() - 600
    recent = sorted(seconds for when, seconds in _recent if when >= since)

    def at(share: float) -> float:
        return recent[math.ceil(share * len(recent)) - 1] * 1000 if recent else 0

    return {"count": _total["waits"], "total_s": _total["seconds"], "p50_ms": at(0.50), "p95_ms": at(0.95)}


# ---- after the answer ----

async def _run_after(fn: Callable[[], Any]) -> None:
    _TAIL.set(True)  # in this task's own copy of the context
    try:
        result = fn()
        if inspect.isawaitable(result):
            await result
    except Exception:  # noqa: BLE001 - counted, never raised
        _counts["tail_errors"] += 1


def _spawn(fn: Callable[[], Any]) -> None:
    task = asyncio.get_running_loop().create_task(_run_after(fn))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


def on_tail(fn: Callable[[], Any]) -> None:
    """Run ``fn`` once, after the first part of the answer was sent. Outside a request it runs at once."""
    scope = _current()
    if scope is not None and not scope.answered:
        scope.tail.append(fn)
        return
    try:
        _spawn(fn)
    except RuntimeError:  # no event loop: a plain test
        try:
            fn()
        except Exception:  # noqa: BLE001
            _counts["tail_errors"] += 1


# ---- the wrapper ----

class _Sniffer:
    """Looks for the provider's refusal in the first 8 KB of a 400, without touching what is passed on."""

    def __init__(self, encoding: str):
        self.unzip = zlib.decompressobj(47) if encoding in ("gzip", "deflate") else None
        self.read = 0
        self.seen = b""
        self.found = False

    def feed(self, chunk: bytes) -> None:
        if self.found or self.read >= _SNIFF:
            return
        chunk = chunk[:_SNIFF - self.read]
        self.read += len(chunk)
        try:
            if self.unzip is not None:
                chunk = self.unzip.decompress(chunk, _SNIFF)
            self.seen = (self.seen + chunk)[:_SNIFF]
            if _MARKER in self.seen:
                self.found = True
                import conversation_plan  # T016; until then there is no plan to mark

                conversation_plan.refused()
        except ImportError:
            pass
        except Exception:  # noqa: BLE001
            _counts["tail_errors"] += 1


class RequestScopeMiddleware:
    """Pure ASGI. Web sockets and start-up events pass untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http":
            return await self.app(scope, receive, send)
        rid, kept = None, []
        for name, value in scope["headers"]:
            if name.lower() == _RID_HEADER:
                rid = value.decode("latin-1")
            else:
                kept.append((name, value))
        scope["headers"] = kept
        state = Scope(rid, kept)
        sniffer: Optional[_Sniffer] = None
        lines_up = _claimable(state) and scope.get("method", "").upper() not in ("GET", "HEAD")
        planned = scope.get("path") in _PLANNED_PATHS
        if lines_up:
            state.edited = _has_edits(kept)
        parts: list = []    # an edited conversation's body, until its turn has come
        size = 0

        async def wrapped_receive():
            nonlocal size
            message = await receive()
            if message["type"] != "http.request":
                return message
            first = state.arrived is None
            if lines_up and first:
                size += len(message.get("body", b""))
                state.may_refuse = size <= COPY_LIMIT
                if state.edited and planned:
                    parts.append(message.get("body", b""))
            if not message.get("more_body", False):
                state.arrived = _now()
                if lines_up and first and not await _take_turn(state) and state.may_refuse:
                    if parts:
                        _gave_up(b"".join(parts), kept)
                    raise _too_late(state)
                parts.clear()
            return message

        async def wrapped_send(message):
            nonlocal sniffer
            if state.refused:
                return  # whatever the handler made of it does not reach the front door
            if message["type"] == "http.response.start":
                state.started = True
                _end_turn(state)    # an answer is under way: no work of the engine's is left before the request leaves
                if message["status"] == 400:
                    encoding = dict((k.lower(), v) for k, v in message.get("headers", ())).get(b"content-encoding", b"")
                    sniffer = _Sniffer(encoding.decode("latin-1").strip().lower())
            await send(message)
            if message["type"] != "http.response.body":
                return
            if sniffer is not None:
                sniffer.feed(message.get("body", b""))
            if not state.answered:
                state.answered = True
                pending, state.tail = state.tail, []
                for fn in pending:
                    _spawn(fn)

        token = _SCOPE.set(state)
        try:
            try:
                await self.app(scope, wrapped_receive, wrapped_send)
            except Exception:
                if not state.refused:
                    raise
            if state.refused:
                if not state.late:    # those are counted by room.py
                    _counts["claim_refused"] += 1
                if not state.started:
                    # 503, not an empty 200: the front door passes on anything under 500, and sends its copy to
                    # the provider on 500 and up. After a 409 it has already done so and dropped this connection.
                    await send({"type": "http.response.start", "status": 503,
                                "headers": [(b"content-length", b"0"), (b"connection", b"close")]})
                    await send({"type": "http.response.body", "body": b""})
                # An answer already under way is left unfinished, so the server closes the connection.
        finally:
            # The answer has ended or the client has left.
            state.done = True
            _end_turn(state)
            if state.placing is not None and not state.placing.done():
                state.placing.cancel()
            if state.place is not None:
                state.place.release()
            _SCOPE.reset(token)


# ---- the parent watch ----

def _answers(front_url: str, patience: float) -> bool:
    """Did the front door answer at all? The claims port says 404 to this, which is an answer."""
    address = urllib.parse.urlsplit(front_url)
    connection = http.client.HTTPConnection(address.hostname or "127.0.0.1", address.port, timeout=patience)
    try:
        connection.request("GET", "/healthz")
        connection.getresponse().read()
        return True
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def _end_engine(grace: float = 10.0) -> None:
    """Ask this process to stop as a service manager would, and leave anyway after ``grace`` seconds."""
    timer = threading.Timer(grace, os._exit, (0,))
    timer.daemon = True
    timer.start()
    os.kill(os.getpid(), signal.SIGTERM)


class ParentWatch:
    """One look every ``interval`` seconds. `tick` returns True once the engine has been told to end."""

    def __init__(self, url: str, *, interval: float = 5.0, patience: float = 1.0, misses: int = 3,
                 probe: Callable[[str, float], bool] = _answers, getppid: Callable[[], int] = os.getppid,
                 kill: Callable[[int, int], None] = os.kill, end: Callable[[], None] = _end_engine,
                 clock: Callable[[], float] = time.time):
        self.url, self.interval, self.patience, self.misses = url, interval, patience, misses
        self.probe, self.getppid, self.kill, self.end, self.clock = probe, getppid, kill, end, clock
        self.parent = getppid()
        self.missed = 0
        self.last = clock()

    def tick(self) -> bool:
        if self.getppid() != self.parent:
            self.end()
            return True
        answered = self.probe(self.url, self.patience)
        now = self.clock()
        # The wall clock goes on while the computer sleeps. A gap much longer than one round is not the
        # front door's silence, so nothing counted so far is held against it.
        slept = now - self.last > self.interval + self.patience + max(self.interval, 1.0)
        self.last = now
        self.missed = 0 if answered or slept else self.missed + 1
        if self.missed < self.misses:
            return False
        # Its identity: a process that is still our parent is the one that started us, because a child is moved
        # to another parent the moment its own ends. So the id cannot have gone to a stranger. Windows does not
        # move children, so there nothing is signalled.
        if self.parent > 1 and self.getppid() == self.parent and os.name != "nt":
            try:
                self.kill(self.parent, signal.SIGKILL)  # a stuck process does not react to a request to stop
            except OSError:
                pass
        self.end()
        return True


def watch_parent(url: Optional[str] = None, **options) -> Optional[threading.Event]:
    """Start the watch when ``CHEAPER_FRONT_URL`` is set. Setting the returned event stops it.

    A thread of its own, so that a busy event loop can neither delay a look nor make an answer seem late.
    """
    url = url or os.environ.get("CHEAPER_FRONT_URL", "")
    if not url:
        return None
    watch = ParentWatch(url, **options)
    stop = threading.Event()

    def run():
        while not stop.wait(watch.interval):
            if watch.tick():
                return

    threading.Thread(target=run, name="cheaper-parent-watch", daemon=True).start()
    return stop
