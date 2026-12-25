"""The line in front of the engine's own work, and the places among the connections to the provider (spec 002 T091,
contracts/request-scope.md "Line and connections (`room.py`)").

Two queues were hidden in the engine: its own work, one request at a time, and the shared HTTP client, where a request
waited up to 600 seconds after it was claimed. Both are here, short and fair: edited conversations go first, then the
others, each in order of arrival, and nobody waits longer than the time it says. `request_scope` calls this only for a
request the front door can still take back. docs/routing/line-and-connections.md says what each choice is.

Everything runs on the engine's one event loop, so no lock is needed. Nothing here reads or keeps a header or a body.
"""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Optional

import httpx

PLACES = 400            # status `design` in the contract
EDITED_ONLY = 40        # the last places, for edited conversations only
SHORT_FREE = 80         # fewer free places than this: room is short
SPARE = 20              # connections beside the places, for GET and HEAD
POOL_WAIT_S = 1.0       # the client's own wait for a connection, a guard against a mistake
FILES_PER_PLACE = 2
FILES_WANTED = 2048

_holds: deque = deque(maxlen=50)     # seconds the last turns were held
_counts = {"no_turn": 0, "no_place": 0, "faults": 0}
_fitted = False


class Ticket:
    """One turn or one place. `release` gives it back once; calling it again does nothing."""

    def __init__(self, line: "_Line", timed: bool):
        self.line, self.since, self.held = line, time.monotonic(), True
        self.timed = timed
        self.timer: Optional[asyncio.TimerHandle] = None

    def release(self) -> None:
        if not self.held:
            return
        self.held = False
        if self.timer is not None:
            self.timer.cancel()
        if self.timed:
            _holds.append(time.monotonic() - self.since)
        self.line.give_back()


class _Line:
    """`size` of something, the last `reserved` of them for edited conversations."""

    def __init__(self, size: int, reserved: int, timed: bool = False):
        self.size, self.reserved, self.timed = size, reserved, timed
        self.used = 0
        self.first: deque = deque()      # edited conversations waiting
        self.rest: deque = deque()       # the others

    def waiting(self) -> int:
        return len(self.first) + len(self.rest)

    def _open(self, edited: bool) -> bool:
        return self.used < self.size - (0 if edited else self.reserved)

    async def take(self, edited: bool, timeout: float) -> Optional[Ticket]:
        """A ticket, or None when none came within `timeout` seconds. One that is free is given even with no time."""
        queue = self.first if edited else self.rest
        ahead = self.first or (not edited and self.rest)
        if not ahead and self._open(edited):
            self.used += 1
            return Ticket(self, self.timed)
        if timeout <= 0:
            return None
        granted = asyncio.get_running_loop().create_future()
        queue.append(granted)
        try:
            await asyncio.wait((granted,), timeout=timeout)    # does not cancel `granted` when the time is up
        except BaseException:
            if not self._leave(queue, granted):
                self.give_back()                               # granted to one that is gone: it passes on
            raise
        if self._leave(queue, granted):
            return None
        return Ticket(self, self.timed)

    def _leave(self, queue: deque, granted: asyncio.Future) -> bool:
        """True when nothing had been granted: the waiter is taken out of the line."""
        if granted.done() and not granted.cancelled():
            return False
        granted.cancel()
        if granted in queue:
            queue.remove(granted)
        self._grant()                                          # an edited one that left may unblock the others
        return True

    def give_back(self) -> None:
        self.used -= 1
        self._grant()

    def _grant(self) -> None:
        for queue, edited in ((self.first, True), (self.rest, False)):
            while queue and self._open(edited):
                granted = queue.popleft()
                if not granted.done():
                    self.used += 1
                    granted.set_result(None)
            if queue:
                return                                         # nobody overtakes a waiting edited conversation


_turns = _Line(1, 0, timed=True)
_places = _Line(PLACES, EDITED_ONLY)


def reset() -> None:
    """Forget every turn, place and figure. For tests."""
    global _turns, _places, _fitted
    _turns, _places, _fitted = _Line(1, 0, timed=True), _Line(PLACES, EDITED_ONLY), False
    _holds.clear()
    _counts.update(no_turn=0, no_place=0, faults=0)


def fault() -> None:
    _counts["faults"] += 1


def counts() -> dict:
    return dict(_counts)


def _fit() -> None:
    """Raise the number of files the engine may open; with fewer than two for each place, lower the places. Once."""
    global _fitted
    if _fitted:
        return
    _fitted = True
    try:
        import resource  # not on Windows

        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        if soft == resource.RLIM_INFINITY:
            return
        want = FILES_WANTED if hard == resource.RLIM_INFINITY else min(FILES_WANTED, hard)
        if soft < want:
            try:
                resource.setrlimit(resource.RLIMIT_NOFILE, (want, hard))
                soft = want
            except (OSError, ValueError):
                pass
        total = max(1, min(PLACES, soft // FILES_PER_PLACE))
        _places.size, _places.reserved = total, min(EDITED_ONLY, total // 2)
    except Exception:  # noqa: BLE001 - the limit stays what it was
        return


async def turn(edited: bool, timeout: float, hold: Optional[float] = None) -> Optional[Ticket]:
    """The engine's own work, one request at a time. A turn still held after `hold` seconds ends by itself, so one
    request that never reaches a provider cannot stop the line."""
    ticket = await _turns.take(edited, timeout)
    if ticket is not None:
        if hold is not None:
            ticket.timer = asyncio.get_running_loop().call_later(hold, ticket.release)
    else:
        _counts["no_turn"] += 1
    return ticket


async def slot(edited: bool, timeout: float) -> Optional[Ticket]:
    """A place among the connections to the provider."""
    _fit()
    ticket = await _places.take(edited, timeout)
    if ticket is None:
        _counts["no_place"] += 1
    return ticket


def short() -> bool:
    """True while new conversations should get no edits. Never raises."""
    try:
        if _turns.first or _places.size - _places.used < SHORT_FREE:
            return True
        line = _turns.waiting()
        if not line or not _holds:
            return False
        import request_scope  # here, because it imports this module

        # The newest in the line waits for all those ahead of it, each about as long as the last ones took.
        return line * (sum(_holds) / len(_holds)) * 1000 > request_scope.STAGE_MS / 2
    except Exception:  # noqa: BLE001
        fault()
        return False


def places() -> dict:
    """``RuntimeState.places`` (data-model.md): connections to the provider, and requests in line."""
    return {"total": _places.size, "free": _places.size - _places.used,
            "waiting": _turns.waiting() + _places.waiting()}


def client_limits() -> httpx.Limits:
    """The limits of the shared client, so that nothing waits inside it (patch A8, T092)."""
    _fit()
    most = _places.size + SPARE
    return httpx.Limits(max_connections=most, max_keepalive_connections=most)
