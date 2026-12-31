"""Back-off levels (spec 002 T038, contracts/machine.md "Limits" and "Back-off").

0 normal; 1 no shadow work; 2 also no edits for new conversations; 3 everything goes straight through.

``step`` is pure: it decides from one sample, the present level and what happened before. The rest of this module
keeps that history for the running engine. A sample is one minute:

    {"ts": ms, "values": {limit id: figure or None}, "requests_10m": int or None, "pressure": True, False or None}

An event is one row of the ``level`` table (data-model.md): ``ts``, ``from``, ``to``, ``limit``, ``value``, ``by``
(``auto``, ``user``, ``system_pressure``), and ``need_min``, the good minutes now needed to come down. An event
with ``from == to`` for a memory limit asks for the engine to be replaced and changes no level.
"""

from __future__ import annotations

import sys
import threading
from typing import Any, Iterable, Optional, Tuple

import limits

MINUTE = 60_000
GAP_MS = 3 * MINUTE                 # a longer pause between samples counts as sleep
GOOD_MIN, GOOD_MIN_MOST = 10, 120
QUICK_RETURN_MS = 10 * MINUTE
QUIET_MS = 24 * 60 * MINUTE
FEW_REQUESTS = 10
RECYCLE_EVERY_MS = 10 * MINUTE
RECENT_LEVEL_MS = 10 * MINUTE
RESTARTS_HELD_MS = 60 * MINUTE
KEPT_SAMPLES, KEPT_EVENTS = 130, 200

WAIT = "wait_p95_ms"
RESTARTS = "engine_restarts_10m"
MEMORY = ("mem_total_mb", "mem_growth_mb_per_1k")
AT_ONCE = (WAIT, "cpu_idle_pct", "cpu_busy_pct")    # over "hard": one level up without a second minute
WARN_HIGHEST = 2                    # level 3 needs a hard limit or the user (FR-023)


# ---- the pure part ----

def is_recycle(event: Optional[dict]) -> bool:
    return bool(event) and event["by"] == "auto" and event["from"] == event["to"] and event["limit"] in MEMORY


def _event(ts: int, frm: int, to: int, limit: str, value: Any, by: str, need: int) -> dict:
    return {"ts": ts, "from": frm, "to": to, "limit": limit, "value": value, "by": by, "need_min": need}


def _last(events: list, wanted) -> Optional[dict]:
    return next((e for e in reversed(events) if wanted(e)), None)


def _age(now: int, event: dict) -> int:
    return max(0, now - event["ts"])


def _holding(events: list) -> Optional[dict]:
    """The user's hold in force, or None."""
    last = _last(events, lambda e: e["by"] == "user")
    return last if last and last["limit"] == "hold" else None


def _restarts_held(events: list, now: int) -> bool:
    last = _last(events, lambda e: e["limit"] == RESTARTS and e["to"] == 3)
    return bool(last) and _age(now, last) < RESTARTS_HELD_MS


def _judge(sample: dict, table: dict) -> dict:
    """``{limit id: (highest level, over hard, figure)}`` for each acting limit this minute is bad by."""
    out = {}
    requests = sample.get("requests_10m")
    for limit_id, value in (sample.get("values") or {}).items():
        limit = table.get(limit_id)
        if value is None or not limits.acts(limit) or not limit.get("max_level"):
            continue
        if limit_id == WAIT and (requests is None or requests < FEW_REQUESTS):
            continue
        warn, hard = limit.get("warn"), limit.get("hard")
        # Five restarts is what holds the engine (front-door.md), so that figure itself is over.
        over_hard = hard is not None and (value >= hard if limit_id == RESTARTS else value > hard)
        if over_hard or (warn is not None and value > warn):
            out[limit_id] = (limit["max_level"], over_hard, value)
    return out


def _keeps(bad: dict, level: int) -> bool:
    """A bad minute keeps ``level`` only if a limit it is bad by could have caused that level."""
    return any(highest >= level for highest, _over, _value in bad.values())


def _row(samples: list) -> list:
    """The newest samples with no sleep and no step back of the clock between them."""
    start = len(samples) - 1
    while start > 0 and 0 <= samples[start]["ts"] - samples[start - 1]["ts"] <= GAP_MS:
        start -= 1
    return samples[start:]


def _since(row: list, event: Optional[dict]) -> list:
    return row if event is None else [s for s in row if s["ts"] > event["ts"]]


def _memory_hard(sample: dict, table: dict) -> Optional[tuple]:
    bad = _judge(sample, table)
    return next(((i, bad[i]) for i in MEMORY if i in bad and bad[i][1]), None)


def _memory(row: list, level: int, events: list, table: dict, need: int) -> Optional[dict]:
    """Three samples in a row over hard: replace the engine; if that did not help, one level up."""
    now = row[-1]["ts"]
    acted = _last(events, lambda e: e["limit"] in MEMORY and e["by"] == "auto")
    last_three = _since(row, acted)[-3:]
    if len(last_three) < 3 or not all(_memory_hard(s, table) for s in last_three):
        return None
    limit_id, (highest, _hard, value) = _memory_hard(row[-1], table)
    recycled = _last(events, is_recycle)
    if recycled is None:
        return _event(now, level, level, limit_id, value, "auto", need)
    after = _since(row, recycled)
    still = bool(after) and after[0]["ts"] - recycled["ts"] <= GAP_MS and all(_memory_hard(s, table) for s in after)
    due = _age(now, recycled) >= RECYCLE_EVERY_MS
    if due and (not still or level >= highest):
        return _event(now, level, level, limit_id, value, "auto", need)
    if level < highest:
        return _event(now, level, level + 1, limit_id, value, "auto", need)
    return None


def step(sample: dict, level: int, history: dict) -> Tuple[int, Optional[dict]]:
    """``(level, event or None)`` after ``sample``.

    ``history`` is ``{"limits": limits.load()["limits"], "samples": [...], "events": [...]}``, both lists oldest
    first and without this sample. Nothing given is changed.
    """
    table, events, now = history["limits"], history["events"], sample["ts"]
    row = _row(list(history["samples"]) + [sample])
    changed = _last(events, lambda e: e["from"] != e["to"])
    need = changed.get("need_min", GOOD_MIN) if changed and _age(now, changed) < QUIET_MS else GOOD_MIN

    def done(event: Optional[dict]) -> Tuple[int, Optional[dict]]:
        return (event["to"] if event else level), event

    def up(to: int, limit_id: str, value: Any, by: str = "auto") -> Tuple[int, dict]:
        wanted = need
        if changed and changed["to"] < changed["from"] and _age(now, changed) <= QUICK_RETURN_MS:
            wanted = min(need * 2, GOOD_MIN_MOST)
        return to, _event(now, level, to, limit_id, value, by, wanted)

    hold = _holding(events)
    memory = _memory(row, level, events, table, need)
    if hold:
        if level != hold["to"]:
            return done(_event(now, level, hold["to"], "hold", hold["value"], "user", need))
        # The level is the user's. The engine is still replaced when it grows, asked as if no level were left.
        grown = _memory(row, 3, events, table, need)
        return done(dict(grown, **{"from": level, "to": level}) if is_recycle(grown) else None)

    bad = _judge(sample, table)
    restarts = bad.get(RESTARTS)
    if restarts and restarts[1] and not _restarts_held(events, now):
        return up(restarts[0], RESTARTS, restarts[2])
    if memory:
        return done(memory) if is_recycle(memory) else up(memory["to"], memory["limit"], memory["value"])
    for limit_id in AT_ONCE:
        if limit_id in bad and bad[limit_id][1] and level < bad[limit_id][0]:
            return up(level + 1, limit_id, bad[limit_id][2])
    pressure = sample.get("pressure") is True
    if pressure and level < 1:
        return up(1, "memory_pressure", None, "system_pressure")

    since = _since(row, changed)
    if bad:
        # Memory over "hard" follows its own column (_memory): replace first, then go up.
        rising = [i for i in bad if not (i in MEMORY and bad[i][1])]
        if rising and len(since) >= 2 and _judge(since[-2], table):
            limit_id = max(rising, key=lambda i: bad[i][0])
            if level < min(bad[limit_id][0], WARN_HIGHEST):
                return up(level + 1, limit_id, bad[limit_id][2])
    if _keeps(bad, level):
        return level, None

    if level > 0 and not pressure and not (level == 3 and _restarts_held(events, now)):
        good = since[-need:]
        if len(good) == need and not any(s.get("pressure") is True or _keeps(_judge(s, table), level)
                                          for s in good):
            cause = _last(events, lambda e: e["from"] < e["to"])
            limit_id = cause["limit"] if cause else "restart"
            return done(_event(now, level, level - 1, limit_id, None, "auto", need))
    return level, None


def hold_event(value: Any, level: int, events: list, now_ms: int) -> Optional[dict]:
    """The event of ``--level value`` (0 to 3 or ``"auto"``), or None when there is nothing to release.

    A hold keeps the level from before it in ``value``, and ``auto`` goes back there.
    """
    hold = _holding(events)
    if value == "auto":
        if hold is None:
            return None
        return _event(now_ms, level, hold.get("value") or 0, "auto", None, "user", GOOD_MIN)
    if isinstance(value, bool) or value not in (0, 1, 2, 3):
        raise ValueError("level must be 0, 1, 2, 3 or auto")
    before = hold["value"] if hold else level
    return _event(now_ms, level, value, "hold", before, "user", GOOD_MIN)


def start_level(events: list, now_ms: int) -> int:
    """Where a new engine starts: the user's hold, the restart hour, or a level recorded under 10 minutes ago."""
    hold = _holding(events)
    if hold:
        return hold["to"]
    if _restarts_held(events, now_ms):
        return 3
    if events and _age(now_ms, events[-1]) < RECENT_LEVEL_MS:
        return events[-1]["to"]
    return 0


# ---- the running engine ----

_lock = threading.RLock()
_level = 0
_recycle = False
_table: Optional[dict] = None
_samples: list = []
_events: list = []


def reset() -> None:
    """What a restart of the engine does to the memory here. For tests."""
    global _level, _recycle, _table
    with _lock:
        _level, _recycle, _table = 0, False, None
        _samples.clear()
        _events.clear()


def configure(table: dict) -> None:
    """Use these limits in place of the installed ``limits.json``."""
    global _table
    with _lock:
        _table = table


def _record(event: dict) -> None:
    global _level, _recycle
    _level = event["to"]
    _recycle = _recycle or is_recycle(event)
    _events.append(event)
    if len(_events) > KEPT_EVENTS:
        user = _last(_events, lambda e: e["by"] == "user")
        del _events[:-KEPT_EVENTS]
        if user and user not in _events:        # an old hold must not fall out
            _events.insert(0, user)


def restore(events: Iterable[dict], now_ms: int) -> int:
    """At engine start, give the rows of the ``level`` table, oldest first. Returns the level to start at."""
    global _level, _recycle
    with _lock:
        _samples.clear()
        _events[:] = [dict(e) for e in events]
        _level, _recycle = start_level(_events, now_ms), False
        return _level


def observe(sample: dict) -> Tuple[int, Optional[dict]]:
    """Take one minute's sample. The caller stores the event, if there is one, in the ``level`` table."""
    global _table, _recycle
    with _lock:
        if _table is None:
            _table = limits.load()["limits"]
        _new, event = step(sample, _level, {"limits": _table, "samples": _samples, "events": _events})
        if _recycle and not _memory_hard(sample, _table):
            _recycle = False
        _samples.append(sample)
        del _samples[:-KEPT_SAMPLES]
        if event:
            _record(event)
        return _level, event


def level() -> int:
    return _level


def recycle() -> bool:
    """``machine.recycle`` of the health answer: memory asks for a fresh engine."""
    return _recycle


def held() -> Optional[int]:
    with _lock:
        hold = _holding(_events)
        return hold["to"] if hold else None


def hold(value: Any, now_ms: int) -> Optional[dict]:
    """``cheaper resources --level``. Acts at once; the caller stores the event."""
    with _lock:
        event = hold_event(value, _level, _events, now_ms)
        if event:
            _record(event)
        return event


# ---- the system's memory pressure ----

def linux_pressure(text: str) -> Optional[bool]:
    """``/proc/pressure/memory``: ``some avg10`` over 10."""
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0] == "some":
            try:
                return float(dict(p.split("=", 1) for p in parts[1:])["avg10"]) > 10
            except (KeyError, ValueError):
                return None
    return None


def memory_pressure() -> Optional[bool]:
    """True or False as the system reports it, None when it cannot be read. No program is started."""
    try:
        if sys.platform.startswith("linux"):
            with open("/proc/pressure/memory", encoding="ascii") as fh:
                return linux_pressure(fh.read())
        import ctypes
        if sys.platform == "darwin":
            out, size = ctypes.c_int(0), ctypes.c_size_t(ctypes.sizeof(ctypes.c_int))
            libc = ctypes.CDLL(None, use_errno=True)
            if libc.sysctlbyname(b"kern.memorystatus_vm_pressure_level", ctypes.byref(out), ctypes.byref(size),
                                 None, 0) != 0:
                return None
            return out.value >= 2
        if sys.platform == "win32":
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (name, ctypes.c_ulonglong) for name in ("tp", "ap", "tf", "af", "tv", "av", "ax")]
            status = Status()
            status.length = ctypes.sizeof(status)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return status.load > 90             # less than 10% free
    except Exception:  # noqa: BLE001 - unreadable is ignored and shown as such
        return None
    return None
