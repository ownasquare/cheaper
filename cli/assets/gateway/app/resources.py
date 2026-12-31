"""The recorder: what Cheaper itself uses of this computer (spec 002 T037).

Contract: specs/002-feature-evaluation/contracts/machine.md, "Recorder". Fields: data-model.md, "ResourceSample, Hour and
SessionDay" and "HookTiming". docs/machine-cost/recorder.md says what each part does and why.

Once a minute a thread of its own writes one row per process to ``resources.db``; once an hour it makes hourly rows,
adds up the hooks' reports and the size of each store; once a day and at a clean stop it truncates the SQLite logs.
Nothing here holds text, a header, a credential or a session id, and nothing here raises into a request: every public
function catches what goes wrong.

    start(level_of=None, on_sample=None)   once, when the app starts
    stop()                                 once, when it stops
    note_request()                         once per request, inside the request's scope
    note_level(event)                      when the back-off level changes
    level_events()                         after start, for `backoff.restore`
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import os
import sqlite3
import threading
import time
import urllib.request
from typing import Any, Callable, Optional

import features
import proc_sample
import request_scope

MINUTE_MS = 60_000
HOUR_MS = 3_600_000
DAY_MS = 86_400_000
INTERVAL_S = 60.0
SLEEP_GAP_MS = 3 * MINUTE_MS
RAW_MS = 48 * HOUR_MS
KEEP_MS = 400 * DAY_MS
CAP_BYTES = 5 * 1024 * 1024
STATE_STALE_MS = 30_000
BUCKETS = 6
STORES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stores.json")

_log = logging.getLogger("cheaper.resources")

_SCHEMA = (
    # pid and the *_d columns are what the hourly rows are made from; cpu_s is since the process started.
    "CREATE TABLE IF NOT EXISTS sample (ts INTEGER, role TEXT, memory_mb REAL, cpu_s REAL, requests INTEGER,"
    " wait_p95_ms REAL, wait_s REAL, level INTEGER, pid INTEGER, cpu_d REAL, paused_d INTEGER, key_d INTEGER,"
    " subscription_d INTEGER, unknown_d INTEGER)",
    "CREATE INDEX IF NOT EXISTS sample_ts ON sample (ts)",
    "CREATE TABLE IF NOT EXISTS hour (hour INTEGER, role TEXT, memory_p50_mb REAL, memory_p95_mb REAL, cpu_s REAL,"
    " requests INTEGER, wait_s REAL, wait_p95_ms REAL, samples INTEGER, requests_paused INTEGER,"
    " requests_key INTEGER, requests_subscription INTEGER, requests_unknown_login INTEGER, PRIMARY KEY (hour, role))",
    "CREATE TABLE IF NOT EXISTS hook_hour (hour INTEGER PRIMARY KEY, runs INTEGER, ms_total REAL, ms_max REAL,"
    " cpu_s REAL, peak_mb REAL, text_bytes INTEGER, ms_buckets TEXT)",
    "CREATE TABLE IF NOT EXISTS hook_seen (file TEXT, event TEXT, figures TEXT, ts INTEGER, PRIMARY KEY (file, event))",
    "CREATE TABLE IF NOT EXISTS session_day (day TEXT, app TEXT, sessions INTEGER, through INTEGER,"
    " PRIMARY KEY (day, app))",
    "CREATE TABLE IF NOT EXISTS disk (day TEXT, store TEXT, bytes INTEGER, files INTEGER, PRIMARY KEY (day, store))",
    'CREATE TABLE IF NOT EXISTS level (ts INTEGER, "from" INTEGER, "to" INTEGER, "limit" TEXT, value REAL, "by" TEXT)',
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)",
)


# ---- small helpers ----

def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return value


def _count(value: Any) -> int:
    return max(0, int(_number(value) or 0))


def _rank(values: list, share: float) -> Optional[float]:
    """Nearest rank; None for no values, never 0."""
    ordered = sorted(v for v in values if v is not None)
    return ordered[math.ceil(share * len(ordered)) - 1] if ordered else None


def _total(values: list) -> Optional[float]:
    known = [v for v in values if v is not None]
    return sum(known) if known else None


def _day(ms: float) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(ms / 1000))


def _read_json(path: str) -> Optional[dict]:
    try:
        with open(path, "rb") as fh:
            doc = json.loads(fh.read().decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    return doc if isinstance(doc, dict) else None


def _backoff_level() -> int:
    try:
        import backoff  # T038

        return int(backoff.level())
    except Exception:  # noqa: BLE001
        return 0


# ---- where things are ----

def cheaper_dir() -> str:
    """Beside features.json: that is how the gateway already finds the Cheaper folder."""
    return os.path.dirname(features.store_path())


def db_path() -> str:
    return os.path.join(cheaper_dir(), "resources.db")


def roots(cheaper: Optional[str] = None) -> dict:
    """The named roots of stores.json, as cli/src/stores.js has them."""
    cheaper = cheaper or cheaper_dir()
    hook_state = os.environ.get("CHEAPER_HOOK_STATE") or os.environ.get("CLAUDE_PLUGIN_DATA")
    if not hook_state:  # only a hook knows its folder, so the session-start hook writes it down
        hook_state = (_read_json(os.path.join(cheaper, "run", "hooks.json")) or {}).get("state_dir")
    claude = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.dirname(cheaper), ".claude")
    return {"cheaper": cheaper, "hook_state": hook_state if isinstance(hook_state, str) else None,
            "claude_config": claude}


# ---- stores: the gateway's small reader of stores.json ----

def _locate(store: dict, at: dict, environ: Any) -> Optional[tuple]:
    """(base, kind) of one store on this machine, by the rules of cli/src/stores.js."""
    path = store["path"]
    star = path.endswith("*")
    literal = path[:-1] if star else path
    kind = "exact" if not star else "tree" if literal.endswith("/") else "segment"
    env = store.get("env")
    moved = environ.get(env) if env else None
    if moved and env.endswith("_DIR"):
        base = os.path.abspath(moved) + "/" + literal[literal.find("/") + 1:]
    elif moved:
        base = os.path.abspath(moved)
    elif at.get(store.get("root")):
        base = at[store["root"]] + "/" + literal
    else:
        return None
    return os.path.normpath(base) + ("/" if base.endswith("/") else ""), kind


def _covers(base: str, kind: str, path: str) -> bool:
    if kind == "exact":
        return path == base
    return path.startswith(base) and (kind == "tree" or os.sep not in path[len(base):])


def _located(at: dict, env: Any = None) -> list:
    doc = _read_json(STORES_FILE) or {}
    out = []
    for store in doc.get("stores") or []:
        if isinstance(store, dict) and isinstance(store.get("path"), str) and isinstance(store.get("id"), str):
            loc = _locate(store, at, os.environ if env is None else env)
            if loc:
                out.append((store["id"], loc[0], loc[1]))
    # Exact paths first, then the longest: the first that covers a file owns it.
    out.sort(key=lambda s: (s[2] != "exact", -len(s[1])))
    return out


def _candidates(base: str, kind: str) -> list:
    if kind == "exact":
        return [base]
    if kind == "tree":
        return [os.path.join(folder, name) for folder, _, names in os.walk(base[:-1]) for name in names]
    folder = os.path.dirname(base + "_")
    try:
        return [os.path.join(folder, name) for name in os.listdir(folder)]
    except OSError:
        return []


def store_sizes(at: dict, env: Any = None) -> dict:
    """``{store id: (bytes, files)}`` for the plain files of every store. A link is never followed."""
    located = _located(at, env)
    out = {}
    for store_id, base, kind in located:
        size = files = 0
        for path in _candidates(base, kind):
            if next((s for s, b, k in located if _covers(b, k, path)), None) != store_id:
                continue
            try:
                info = os.lstat(path)
            except OSError:
                continue
            if info.st_mode & 0o170000 == 0o100000:
                size, files = size + info.st_size, files + 1
        out[store_id] = (size, files)
    return out


def checkpoint_stores(at: dict, env: Any = None) -> None:
    """``wal_checkpoint(TRUNCATE)`` on each SQLite store that exists. One that is busy is left for the next time."""
    for _, base, _kind in _located(at, env):
        if not base.endswith(".db") or not os.path.isfile(base):
            continue
        try:
            db = sqlite3.connect("file:%s?mode=rw" % urllib.request.pathname2url(base), uri=True, timeout=0.2)
            try:
                db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            finally:
                db.close()
        except (OSError, sqlite3.Error):
            pass


# ---- the recorder ----

class Recorder:
    def __init__(self, *, path: Optional[str] = None, at: Optional[dict] = None, env: Optional[dict] = None,
                 level_of: Optional[Callable[[], int]] = None, on_sample: Optional[Callable[[dict], Any]] = None,
                 clock: Callable[[], float] = lambda: time.time() * 1000, mono: Callable[[], float] = time.monotonic,
                 sample: Callable[[int], dict] = proc_sample.sample,
                 started: Callable[[int], Optional[int]] = proc_sample.started,
                 waits: Callable[[], dict] = request_scope.waits, pid: Optional[int] = None,
                 cap_bytes: int = CAP_BYTES):
        self.path = path or db_path()
        self.at, self.env = at, env          # env: where the variables that move a store are read; None: os.environ
        self.level_of = level_of or _backoff_level
        self.on_sample = on_sample
        self.clock, self.mono, self.sample_of, self.started_of, self.waits = clock, mono, sample, started, waits
        self.pid = pid or os.getpid()
        self.cap_bytes = cap_bytes
        self.born = clock()
        self.errors = 0
        self.last_sample: Optional[dict] = None
        self._lock = threading.RLock()          # the file and the figures of the last round
        self._counter = threading.Lock()        # for what is noted, so a request never waits for the file
        self._noted: Optional[list] = None      # paused, key, subscription, unknown login; None: nobody reports them
        self._levels: list = []                 # level changes not yet written
        self._last: Optional[tuple] = None      # (wall ms, monotonic s) of the last sample
        self._cpu: dict = {}                    # pid -> cpu_s at the last sample
        self._own = 0.0                         # CPU seconds of the recorder itself
        self._waits = self._read_waits() or {"count": 0, "total_s": 0.0}
        self._last_request: Optional[float] = None
        self._hour: Optional[int] = None
        self._db: Optional[sqlite3.Connection] = None
        self._reported: set = set()
        self._stop = threading.Event()
        self._wake = threading.Event()          # a level change to write, or the stop
        self._thread: Optional[threading.Thread] = None

    # -- the file

    def _fail(self, what: str, err: Exception) -> None:
        self.errors += 1
        if what not in self._reported:  # once per kind: the log is not filled once a minute
            self._reported.add(what)
            _log.warning("recorder: %s failed: %s", what, type(err).__name__)

    def _open(self) -> sqlite3.Connection:
        if self._db is None:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            os.close(os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600))
            os.chmod(self.path, 0o600)
            db = sqlite3.connect(self.path, timeout=1.0, isolation_level=None, check_same_thread=False)
            try:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("PRAGMA synchronous=NORMAL")
                db.execute("PRAGMA journal_size_limit=262144")
                for statement in _SCHEMA:
                    db.execute(statement)
                db.execute("INSERT OR IGNORE INTO meta VALUES ('since', ?)", (str(int(self.born)),))
            except BaseException:
                db.close()
                raise
            self._db = db
        return self._db

    def _write(self, work: Callable[[sqlite3.Connection], Any]) -> Any:
        """``work(db)`` in one transaction, so the two engines of a replacement never see half a step."""
        with self._lock:
            db = self._open()
            db.execute("BEGIN IMMEDIATE")
            try:
                result = work(db)
                db.execute("COMMIT")
                return result
            except BaseException:
                db.execute("ROLLBACK")
                raise

    # -- what is noted as it happens

    def note_request(self) -> None:
        kind = request_scope.login_kind()
        paused = self.level_of() >= 1
        with self._counter:
            if self._noted is None:
                self._noted = [0, 0, 0, 0]
            self._noted[0] += paused
            self._noted[{"key": 1, "subscription": 2}.get(kind, 3)] += 1

    def note_level(self, event: dict) -> None:
        row = (int(_number(event.get("ts")) or self.clock()), _number(event.get("from")), _number(event.get("to")),  # INTEGER columns
               str(event.get("limit") or "")[:64] or None, _number(event.get("value")),
               str(event.get("by") or "auto")[:32])
        with self._counter:  # the recorder's thread writes it: the caller may be the event loop
            self._levels = self._levels[-99:] + [row]
        self._wake.set()

    def level_events(self, since_ms: float = 0) -> list:
        """The rows of the `level` table, oldest first, in the shape `backoff.restore` takes."""
        with self._lock:
            rows = self._open().execute(
                'SELECT ts, "from", "to", "limit", value, "by" FROM level WHERE ts >= ? ORDER BY ts, rowid',
                (int(since_ms),)).fetchall()
        events = [dict(zip(("ts", "from", "to", "limit", "value", "by"), row)) for row in rows]
        for event in events:  # a hold keeps a level in `value`, which the column made a float
            if isinstance(event["value"], float) and event["value"].is_integer():
                event["value"] = int(event["value"])
        return events

    def _write_levels(self) -> None:
        with self._counter:
            rows, self._levels = self._levels, []
        if not rows:
            return
        try:
            self._write(lambda db: db.executemany("INSERT INTO level VALUES (?, ?, ?, ?, ?, ?)", rows))
        except Exception as err:  # noqa: BLE001
            with self._counter:  # kept for the next try
                self._levels = (rows + self._levels)[-100:]
            self._fail("level", err)

    # -- one round a minute

    def _read_waits(self) -> Optional[dict]:
        for _ in range(3):  # the event loop may add to the list while it is read
            try:
                return dict(self.waits())
            except RuntimeError:
                continue
            except Exception:  # noqa: BLE001
                return None
        return None

    def _state(self, now: float) -> Optional[dict]:
        """run/runtime.json when the front door is alive, else None."""
        doc = _read_json(os.path.join(os.path.dirname(self.path), "run", "runtime.json"))
        updated = _number((doc or {}).get("updated_at"))
        return doc if updated is not None and abs(now - updated) <= STATE_STALE_MS else None

    def primary(self, state: Optional[dict]) -> bool:
        """Of two engines only the one named in runtime.json does the shared work. Alone, this one does it."""
        if state is None:
            return True
        engine = state.get("engine")
        return isinstance(engine, dict) and engine.get("pid") == self.pid

    def _processes(self, state: Optional[dict]) -> list:
        """``[(role, pid)]`` of the front door and the helpers; a pid that was given to something else is left out."""
        out = []
        front = (state or {}).get("front_door")
        if isinstance(front, dict) and _count(front.get("pid")):
            out.append(("front-door", _count(front.get("pid"))))
        folder = os.path.join(os.path.dirname(self.path), "run", "processes")
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            names = []
        for name in names:
            record = _read_json(os.path.join(folder, name)) if name.endswith(".json") else None
            if not record or record.get("role") != "shadow":
                continue
            pid, began = _count(record.get("pid")), _number(record.get("started"))
            now_began = self.started_of(pid) if pid else None
            if began is not None and now_began is not None and abs(now_began - began) <= 2:
                out.append(("shadow", pid))
        return out

    def _cpu_since(self, pid: int, cpu: Optional[float], gap: bool) -> Optional[float]:
        before = self._cpu.get(pid)
        if cpu is None:
            return None
        self._cpu[pid] = cpu
        if gap:
            return None
        if before is None:  # first sight: all of it only if the process began while this recorder was running
            began = self.started_of(pid)
            return cpu if began is not None and began * 1000 >= self.born - 1000 else None
        return cpu - before if cpu >= before else cpu

    def tick(self, *, hourly: bool = True) -> Optional[dict]:
        """One sample. Returns it, or None when it could not be taken. Never raises."""
        spent = time.thread_time()
        try:
            with self._lock:
                return self._tick(spent, hourly)
        except Exception as err:  # noqa: BLE001
            self._fail("sample", err)
            return None
        finally:
            self._own += max(0.0, time.thread_time() - spent)

    def _tick(self, spent: float, hourly: bool) -> dict:
        now, mono = self.clock(), self.mono()
        gap = False
        if self._last is not None:
            # The monotonic clock stands still in sleep on some systems, so the longer of the two is the gap.
            gap = max(now - self._last[0], (mono - self._last[1]) * 1000) > SLEEP_GAP_MS
        self._last = (now, mono)
        state = self._state(now)
        primary = self.primary(state)

        waits = self._read_waits()
        requests = wait_s = None
        if waits is not None:
            requests = waits["count"] - self._waits["count"]
            wait_s = waits["total_s"] - self._waits["total_s"]
            if requests < 0 or wait_s < 0:
                requests, wait_s = waits["count"], waits["total_s"]
            self._waits = waits
            if requests:
                self._last_request = now
        with self._counter:  # until the first report the four figures are unknown, not 0
            noted = self._noted or [None] * 4
            self._noted = None if self._noted is None else [0, 0, 0, 0]
        if gap:  # a sleep is left out of every rate
            requests = wait_s = None
            noted = [None] * 4
        recent = self._last_request is not None and now - self._last_request <= 10 * MINUTE_MS
        p95 = waits["p95_ms"] if waits is not None and recent and not gap else None
        level = self.level_of()

        rows = []
        for role, pid in [("engine", self.pid)] + (self._processes(state) if primary else []):
            figures = self.sample_of(pid)
            memory, cpu = _number(figures.get("memory_mb")), _number(figures.get("cpu_s"))
            engine = role == "engine"
            rows.append((int(now), role, memory, cpu, requests if engine else None, p95 if engine else None,
                         wait_s if engine else None, level, pid, self._cpu_since(pid, cpu, gap),
                         *(noted if engine else [None] * 4)))
        # Its own cost is one of its rows. It is a thread of the engine, so it has no memory figure of its own.
        own = self._own + max(0.0, time.thread_time() - spent)
        before = self._cpu.get("recorder", 0.0)
        self._cpu["recorder"] = own
        rows.append((int(now), "recorder", None, own, None, None, None, level, self.pid,
                     None if gap else own - before, None, None, None, None))
        self._write(lambda db: db.executemany("INSERT INTO sample VALUES (%s)" % ", ".join("?" * 14), rows))
        self._write_levels()

        sample = {"ts": int(now), "requests": requests, "wait_s": wait_s, "wait_p95_ms": p95, "level": level,
                  "after_sleep": gap, "primary": primary,
                  "roles": {r[1]: {"memory_mb": r[2], "cpu_s": r[3], "cpu_delta_s": r[9]} for r in rows}}
        self.last_sample = sample
        if primary and hourly and int(now // HOUR_MS) != self._hour:
            self._hour = int(now // HOUR_MS)
            self.hourly()
            self.daily()
        if self.on_sample is not None:
            try:
                self.on_sample(sample)
            except Exception as err:  # noqa: BLE001
                self._fail("on_sample", err)
            self._write_levels()  # what it noted must be there for an engine that starts now
        return sample

    # -- once an hour

    def hourly(self) -> None:
        """Hooks, hourly rows, store sizes and the age limits. A step that fails does not stop the others."""
        now = self.clock()
        at = self.at or roots(os.path.dirname(self.path))
        for name, step in (("hooks", lambda: self._hooks(now, at)), ("sessions", lambda: self._sessions(at)),
                           ("hours", lambda: self._hours(now)), ("disk", lambda: self._disk(now, at)),
                           ("cap", self._cap)):
            try:
                with self._lock:
                    step()
            except Exception as err:  # noqa: BLE001
                self._fail(name, err)

    @staticmethod
    def _sessions_files(at: dict) -> list:
        folder = at.get("hook_state")
        if not folder:
            return []
        try:
            names = os.listdir(folder)
        except OSError:
            return []
        return [os.path.join(folder, n) for n in names if n.startswith("session-") and n.endswith(".json")]

    def _hooks(self, now: float, at: dict) -> None:
        """The hooks' counters only grow, so each pass adds what is new since the last one: every run once."""
        found = []
        for path in self._sessions_files(at):
            doc = _read_json(path)
            try:
                changed = os.path.getmtime(path) * 1000
            except OSError:
                continue
            events = (doc or {}).get("hooks")
            if not isinstance(events, dict):
                continue
            key = hashlib.sha256(os.path.basename(path).encode()).hexdigest()[:16]  # the name holds a session id
            for event, figures in events.items():
                if isinstance(figures, dict):
                    found.append((key, str(event)[:64], figures, changed))

        def work(db):
            since = float(db.execute("SELECT value FROM meta WHERE key = 'since'").fetchone()[0])
            add = {"runs": 0, "ms_total": 0.0, "cpu_ms": 0.0, "text_bytes": 0, "ms_max": None, "peak": None,
                   "buckets": [0] * BUCKETS}
            for key, event, figures, changed in found:
                row = db.execute("SELECT figures FROM hook_seen WHERE file = ? AND event = ?", (key, event)).fetchone()
                raw = figures.get("ms_buckets") if isinstance(figures.get("ms_buckets"), list) else []
                seen = {"n": _count(figures.get("n")), "ms_total": _number(figures.get("ms_total")) or 0,
                        "cpu_ms_total": _number(figures.get("cpu_ms_total")) or 0,
                        "text_bytes": _count(figures.get("text_bytes")),
                        "ms_buckets": [_count(raw[i]) if i < len(raw) else 0 for i in range(BUCKETS)]}
                db.execute("INSERT OR REPLACE INTO hook_seen VALUES (?, ?, ?, ?)",
                           (key, event, json.dumps(seen), int(now)))
                if row is None and changed < since:
                    continue  # from before there was a recorder: not this hour's work
                old = json.loads(row[0]) if row else None
                if old is None or seen["n"] < old["n"]:
                    old = {"n": 0, "ms_total": 0, "cpu_ms_total": 0, "text_bytes": 0, "ms_buckets": [0] * BUCKETS}
                runs = seen["n"] - old["n"]
                if not runs:
                    continue
                add["runs"] += runs
                add["ms_total"] += seen["ms_total"] - old["ms_total"]
                add["cpu_ms"] += seen["cpu_ms_total"] - old["cpu_ms_total"]
                add["text_bytes"] += seen["text_bytes"] - old["text_bytes"]
                add["buckets"] = [t + s - o for t, s, o in zip(add["buckets"], seen["ms_buckets"], old["ms_buckets"])]
                for name, field in (("ms_max", "ms_max"), ("peak", "mem_max_mb")):
                    value = _number(figures.get(field))
                    if value is not None:
                        add[name] = value if add[name] is None else max(add[name], value)
            if not add["runs"]:
                return
            hour = (int(now // HOUR_MS) - 1) * HOUR_MS  # read once an hour: what is new is the last hour's
            row = db.execute("SELECT runs, ms_total, ms_max, cpu_s, peak_mb, text_bytes, ms_buckets FROM hook_hour"
                             " WHERE hour = ?", (hour,)).fetchone()
            if row:
                add["runs"] += row[0]
                add["ms_total"] += row[1]
                add["ms_max"] = _rank([add["ms_max"], row[2]], 1.0)
                add["cpu_ms"] += row[3] * 1000
                add["peak"] = _rank([add["peak"], row[4]], 1.0)
                add["text_bytes"] += row[5]
                add["buckets"] = [a + b for a, b in zip(add["buckets"], json.loads(row[6]))]
            db.execute("INSERT OR REPLACE INTO hook_hour VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                       (hour, add["runs"], add["ms_total"], add["ms_max"], add["cpu_ms"] / 1000, add["peak"],
                        add["text_bytes"], json.dumps(add["buckets"])))

        self._write(work)

    def _sessions(self, at: dict) -> None:
        """Sessions by day and app. The files go after 30 days, so a count already written never goes down."""
        counts: dict = {}
        for path in self._sessions_files(at):
            doc = _read_json(path) or {}
            day, route = doc.get("started_day"), doc.get("route")
            if not isinstance(day, str) or len(day) != 10:
                continue
            route = route if isinstance(route, dict) else {}
            app = route.get("app") if route.get("app") in ("terminal", "editor", "desktop") else "unknown"
            total = counts.setdefault((day, app), [0, 0])
            total[0] += 1
            total[1] += route.get("through") == "cheaper"

        def work(db):
            for (day, app), (sessions, through) in counts.items():
                db.execute("INSERT INTO session_day VALUES (?, ?, ?, ?) ON CONFLICT (day, app) DO UPDATE SET"
                           " sessions = max(sessions, excluded.sessions), through = max(through, excluded.through)",
                           (day, app, sessions, through))

        self._write(work)

    def _hours(self, now: float) -> None:
        """Hourly rows from the raw samples, then the age limits. Run again, it gives the same rows."""
        current = int(now // HOUR_MS) * HOUR_MS
        oldest_whole = int(-(-(now - RAW_MS) // HOUR_MS)) * HOUR_MS  # an hour already trimmed is not made again

        def work(db):
            hours = [r[0] for r in db.execute(
                "SELECT DISTINCT (ts / ?) * ? FROM sample WHERE ts >= ? AND ts < ?",
                (HOUR_MS, HOUR_MS, oldest_whole, current))]
            for hour in hours:
                self._make_hour(db, hour)
            db.execute("DELETE FROM sample WHERE ts < ?", (int(now - RAW_MS),))
            old = int(now - KEEP_MS)
            db.execute("DELETE FROM hour WHERE hour < ?", (old,))
            db.execute("DELETE FROM hook_hour WHERE hour < ?", (old,))
            db.execute("DELETE FROM hook_seen WHERE ts < ?", (old,))
            db.execute("DELETE FROM session_day WHERE day < ?", (_day(old),))
            db.execute("DELETE FROM disk WHERE day < ?", (_day(old),))
            db.execute("DELETE FROM level WHERE ts < ?", (old,))

        self._write(work)

    @staticmethod
    def _make_hour(db: sqlite3.Connection, hour: int) -> None:
        rows = db.execute(
            "SELECT ts, role, memory_mb, cpu_d, requests, wait_s, wait_p95_ms, paused_d, key_d, subscription_d,"
            " unknown_d FROM sample WHERE ts >= ? AND ts < ?", (hour, hour + HOUR_MS)).fetchall()
        hooks = db.execute("SELECT cpu_s, peak_mb FROM hook_hour WHERE hour = ?", (hour,)).fetchone()
        by_role: dict = {}
        for row in rows:
            by_role.setdefault(row[1], []).append(row)
        # The whole of Cheaper: the processes of each minute added up. The recorder is inside the engine already.
        # A minute in which one of them could not be read has no total.
        minutes: dict = {}
        for row in rows:
            if row[1] != "recorder":
                minutes.setdefault(row[0] // MINUTE_MS, []).append(row[2])
        totals = [None if None in values else sum(values) for values in minutes.values()]

        def put(role, mine, memory, cpu):
            columns = list(zip(*mine)) if mine else [()] * 11
            values = (hour, role, _rank(memory, 0.5), _rank(memory, 0.95), cpu, _total(columns[4]),
                      _total(columns[5]), _rank(columns[6], 0.95), len({r[0] // MINUTE_MS for r in mine}),
                      *[_total(columns[i]) for i in (7, 8, 9, 10)])
            stored = db.execute("SELECT samples FROM hour WHERE hour = ? AND role = ?", (hour, role)).fetchone()
            if stored is None or values[8] >= stored[0]:
                db.execute("INSERT OR REPLACE INTO hour VALUES (%s)" % ", ".join("?" * 13), values)

        for role, mine in by_role.items():
            put(role, mine, [r[2] for r in mine], _total([r[3] for r in mine]))
        cpu = [r[3] for r in rows if r[1] != "recorder"] + ([hooks[0]] if hooks else [])
        put("all", [r for r in rows if r[1] != "recorder"], totals, _total(cpu))
        if hooks:
            db.execute("INSERT OR REPLACE INTO hour (hour, role, memory_p95_mb, cpu_s, samples) VALUES"
                       " (?, 'hooks', ?, ?, 0)", (hour, hooks[1], hooks[0]))

    def _disk(self, now: float, at: dict) -> None:
        sizes, day = store_sizes(at, self.env), _day(now)
        self._write(lambda db: db.executemany(
            "INSERT OR REPLACE INTO disk VALUES (?, ?, ?, ?)",
            [(day, store, size, files) for store, (size, files) in sizes.items()]))

    def size(self) -> int:
        total = 0
        for suffix in ("", "-wal", "-shm"):
            try:
                total += os.path.getsize(self.path + suffix)
            except OSError:
                pass
        return total

    def _cap(self) -> None:
        """At most `cap_bytes` on disk. The oldest rows of the long history go first, a tenth at a time, until a tenth
        of the cap is free. The raw samples go only when that history is gone; `hook_seen` never, or hook runs would
        be counted twice."""
        db = self._open()
        db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
        if self.size() <= self.cap_bytes:
            return

        def trim(table, column):
            return db.execute("DELETE FROM %s WHERE rowid IN (SELECT rowid FROM %s ORDER BY %s LIMIT "
                              "(SELECT (count(*) + 9) / 10 FROM %s))" % (table, table, column, table)).rowcount

        for _ in range(60):
            if self.size() <= self.cap_bytes * 0.9:
                return
            removed = sum([trim("disk", "day"), trim("hour", "hour"), trim("hook_hour", "hour"),
                           trim("session_day", "day"), trim("level", "ts")])
            removed = removed or trim("sample", "ts")
            db.execute("VACUUM")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchall()
            if not removed:
                return

    # -- once a day and at a clean stop

    def daily(self, *, force: bool = False) -> None:
        try:
            today = _day(self.clock())

            def due(db):
                row = db.execute("SELECT value FROM meta WHERE key = 'checkpoint_day'").fetchone()
                db.execute("INSERT OR REPLACE INTO meta VALUES ('checkpoint_day', ?)", (today,))
                return force or not row or row[0] != today

            if self._write(due):
                checkpoint_stores(self.at or roots(os.path.dirname(self.path)), self.env)
        except Exception as err:  # noqa: BLE001
            self._fail("checkpoint", err)

    # -- the thread

    def run_in_background(self, interval: float = INTERVAL_S) -> None:
        def run():
            due = time.monotonic() + interval
            while True:
                woken = self._wake.wait(max(0.0, due - time.monotonic()))
                self._wake.clear()
                if self._stop.is_set():
                    return
                if woken:
                    self._write_levels()
                if time.monotonic() >= due:
                    self.tick()
                    due = time.monotonic() + interval

        self._thread = threading.Thread(target=run, name="cheaper-recorder", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """A clean stop: the last part of a minute, the logs truncated, the file closed. Never raises."""
        try:
            self._stop.set()
            self._wake.set()
            if self._thread is not None:
                self._thread.join(5.0)
                if self._thread.is_alive():
                    return  # stuck in a round: it is a daemon thread and goes with the process
                self._thread = None
            self.tick(hourly=False)
            if self.primary(self._state(self.clock())):  # an engine that was replaced leaves the stores alone
                self.daily(force=True)
            with self._lock:
                if self._db is not None:
                    self._db.close()
                    self._db = None
        except Exception as err:  # noqa: BLE001
            self._fail("stop", err)


# ---- the one recorder of the engine ----

_recorder: Optional[Recorder] = None


def start(*, level_of: Optional[Callable[[], int]] = None, on_sample: Optional[Callable[[dict], Any]] = None,
          interval: float = INTERVAL_S) -> Optional[Recorder]:
    """Start the recorder once. ``level_of`` defaults to ``backoff.level``; ``on_sample(sample)`` is called once a
    minute on the recorder's thread. Returns None when it cannot start: the engine runs on without it."""
    global _recorder
    if _recorder is not None:
        return _recorder
    try:
        recorder = Recorder(level_of=level_of, on_sample=on_sample)
        recorder.run_in_background(interval)
    except Exception as err:  # noqa: BLE001
        _log.warning("the recorder did not start: %s", type(err).__name__)
        return None
    _recorder = recorder
    return recorder


def stop() -> None:
    global _recorder
    recorder, _recorder = _recorder, None
    if recorder is not None:
        recorder.stop()


def note_request() -> None:
    """One request came in: its kind of login and whether watching was paused. Counts only; never raises."""
    recorder = _recorder
    if recorder is not None:
        try:
            recorder.note_request()
        except Exception as err:  # noqa: BLE001
            recorder._fail("note_request", err)


def level_events(since_ms: float = 0) -> list:
    """For `backoff.restore` at start: the recorded level changes, or [] without a recorder or a readable file."""
    recorder = _recorder
    if recorder is None:
        return []
    try:
        return recorder.level_events(since_ms)
    except Exception as err:  # noqa: BLE001
        recorder._fail("level_events", err)
        return []


def note_level(event: dict) -> None:
    """A change of level: {"from", "to", "limit", "value", "by", "ts"}; missing parts are null. Never raises."""
    recorder = _recorder
    if recorder is not None:
        try:
            recorder.note_level(event)
        except Exception as err:  # noqa: BLE001
            recorder._fail("note_level", err)
