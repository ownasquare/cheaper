"""The recorder (spec 002 T037, contracts/machine.md "Recorder"). Made-up clocks, processes and hook files."""
from __future__ import annotations

import json
import os
import sqlite3
import time

import pytest

import backoff
import resources

T0 = 1_800_000_000_000 // resources.HOUR_MS * resources.HOUR_MS  # the start of an hour
MB = 1024 * 1024


class World:
    """A made-up computer: two clocks, a process table and the engine's waiting figures."""

    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.cheaper = tmp_path / "cheaper"
        self.hook_state = tmp_path / "hook_state"
        self.cheaper.mkdir()
        self.hook_state.mkdir()
        self.wall = float(T0)
        self.mono = 100.0
        self.procs = {1: (80.0, 1.0)}          # pid -> (memory_mb, cpu_s)
        self.began = {}                        # pid -> start time in seconds
        self.waits = {"count": 0, "total_s": 0.0, "p50_ms": 0, "p95_ms": 0}
        self.level = 0

    def recorder(self, pid=1, **options):
        at = {"cheaper": str(self.cheaper), "hook_state": str(self.hook_state),
              "claude_config": str(self.tmp / "claude")}
        return resources.Recorder(
            path=str(self.cheaper / "resources.db"), at=at, env={}, pid=pid, level_of=lambda: self.level,
            clock=lambda: self.wall, mono=lambda: self.mono,
            sample=lambda p: dict(zip(("memory_mb", "cpu_s"), self.procs.get(p, (None, None)))),
            started=lambda p: self.began.get(p), waits=lambda: self.waits, **options)

    def advance(self, seconds=60, *, mono=None):
        self.wall += seconds * 1000
        self.mono += seconds if mono is None else mono

    def requests(self, count, seconds, p95=20):
        self.waits = {"count": self.waits["count"] + count, "total_s": self.waits["total_s"] + seconds,
                      "p50_ms": p95, "p95_ms": p95}

    def run(self, key, *args):
        folder = self.cheaper / "run"
        folder.mkdir(exist_ok=True)
        (folder / key).parent.mkdir(exist_ok=True)
        (folder / key).write_text(json.dumps(*args))

    def rows(self, sql, *args):
        db = sqlite3.connect(str(self.cheaper / "resources.db"))
        try:
            return db.execute(sql, args).fetchall()
        finally:
            db.close()

    def session(self, name, **doc):
        (self.hook_state / f"session-{name}.json").write_text(json.dumps(doc))


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)  # env={} and explicit roots: conftest's redirects stay as they are


def test_a_sample_is_one_row_per_process_with_requests_on_the_engine(world):
    rec = world.recorder()
    world.requests(3, 0.06)
    world.advance()
    sample = rec.tick(hourly=False)
    assert sample["requests"] == 3 and sample["wait_p95_ms"] == 20
    assert world.rows("SELECT role, memory_mb, requests FROM sample ORDER BY role") == [
        ("engine", 80.0, 3), ("recorder", None, None)]


def test_an_unreadable_process_gives_null_never_zero(world):
    world.procs = {}
    rec = world.recorder()
    rec.tick()
    world.advance(3600)
    rec.tick()
    assert world.rows("SELECT memory_mb, cpu_s, cpu_d FROM sample WHERE role = 'engine'")[0] == (None, None, None)
    assert world.rows("SELECT memory_p95_mb, cpu_s, wait_p95_ms FROM hour WHERE role = 'engine'") == [
        (None, None, None)]
    assert world.rows("SELECT memory_p95_mb FROM hour WHERE role = 'all'") == [(None,)]


def test_a_sleep_gap_is_left_out_of_every_rate(world):
    rec = world.recorder()
    rec.tick(hourly=False)
    world.advance()
    world.procs[1] = (80.0, 1.5)
    assert rec.tick(hourly=False)["roles"]["engine"]["cpu_delta_s"] == pytest.approx(0.5)
    # The monotonic clock stood still, as it does in sleep on macOS.
    world.advance(8 * 3600, mono=60)
    world.procs[1] = (80.0, 9.0)
    world.requests(5, 1.0)
    woke = rec.tick(hourly=False)
    assert woke["after_sleep"] and woke["requests"] is None and woke["wait_s"] is None
    assert woke["roles"]["engine"]["cpu_delta_s"] is None
    world.advance()
    world.procs[1] = (80.0, 9.25)
    after = rec.tick(hourly=False)
    assert not after["after_sleep"] and after["roles"]["engine"]["cpu_delta_s"] == pytest.approx(0.25)
    assert after["requests"] == 0


def test_a_gap_of_two_minutes_is_not_sleep(world):
    rec = world.recorder()
    rec.tick(hourly=False)
    world.advance(120)
    assert rec.tick(hourly=False)["after_sleep"] is False


def test_a_clock_moved_back_never_makes_a_negative_figure(world):
    rec = world.recorder()
    rec.tick()
    for minute in range(3):
        world.advance()
        world.procs[1] = (80.0, 2.0 + minute)
        world.requests(1, 0.01)
        rec.tick()
    world.wall -= 3_600_000
    world.mono += 60
    world.requests(1, 0.01)
    sample = rec.tick()
    assert sample["requests"] == 1 and sample["wait_s"] >= 0 and sample["roles"]["engine"]["cpu_delta_s"] >= 0
    world.advance(2 * 3600)
    rec.tick()
    figures = world.rows("SELECT cpu_s, requests, wait_s FROM hour WHERE role = 'engine'")
    assert figures
    assert all(v is None or v >= 0 for row in figures for v in row)


def test_hourly_rows_are_made_from_samples_and_making_them_again_changes_nothing(world):
    rec = world.recorder()
    for minute in range(60):
        world.procs[1] = (50.0 + minute, 1.0 + minute)
        world.requests(2, 0.02)
        rec.tick()
        world.advance()
    rec.tick()
    first = world.rows("SELECT * FROM hour ORDER BY hour, role")
    rec.hourly()
    assert world.rows("SELECT * FROM hour ORDER BY hour, role") == first
    (samples, p50, p95, cpu, requests), = world.rows(
        "SELECT samples, memory_p50_mb, memory_p95_mb, cpu_s, requests FROM hour WHERE role = 'all' AND hour = ?", T0)
    assert (samples, p50, p95, requests) == (60, 79.0, 106.0, 120)
    assert cpu == pytest.approx(59.0)


def test_raw_samples_go_after_48_hours_and_hours_after_400_days(world):
    rec = world.recorder()
    rec.tick()
    world.advance(3600)
    rec.tick()
    assert world.rows("SELECT count(*) FROM hour")[0][0] > 0
    world.advance(48 * 3600)
    rec.tick()
    assert world.rows("SELECT count(*) FROM sample WHERE ts < ?", world.wall - resources.RAW_MS) == [(0,)]
    assert world.rows("SELECT count(*) FROM hour WHERE hour = ?", T0)[0][0] > 0
    world.advance(401 * 86400)
    rec.tick()
    assert world.rows("SELECT count(*) FROM hour WHERE hour = ?", T0) == [(0,)]


def test_the_file_stays_under_its_cap_and_keeps_the_newest_rows(world):
    rec = world.recorder()
    rec.tick(hourly=False)
    db = sqlite3.connect(str(world.cheaper / "resources.db"))
    db.executemany("INSERT INTO hour (hour, role, samples) VALUES (?, ?, 60)",
                   [(T0 - h * resources.HOUR_MS, role) for h in range(400 * 24)
                    for role in ("engine", "front-door", "shadow", "recorder", "hooks", "all")])
    db.commit()
    db.close()
    db = sqlite3.connect(str(world.cheaper / "resources.db"))
    db.execute("INSERT INTO hook_seen VALUES ('k', 'prompt', '{}', ?)", (T0,))
    db.commit()
    db.close()
    rec.cap_bytes = 1 * MB
    assert rec.size() > rec.cap_bytes
    rec.hourly()
    assert rec.size() <= rec.cap_bytes
    assert world.rows("SELECT max(hour) FROM hour")[0][0] == T0
    assert world.rows("SELECT count(*) FROM sample")[0][0] > 0
    assert world.rows("SELECT count(*) FROM hook_seen") == [(1,)]


def test_the_default_cap_is_five_megabytes():
    assert resources.CAP_BYTES == 5 * MB


def test_of_two_engines_only_the_named_one_samples_the_others_and_does_the_hourly_work(world):
    world.procs = {1: (80.0, 1.0), 2: (90.0, 1.0), 7: (30.0, 1.0), 8: (20.0, 1.0), 9: (20.0, 1.0)}
    world.began = {8: 500, 9: 900}
    world.run("runtime.json", {"v": 1, "updated_at": world.wall, "engine": {"pid": 2}, "front_door": {"pid": 7}})
    world.run("processes/8.json", {"v": 1, "pid": 8, "started": 500, "role": "shadow"})
    world.run("processes/9.json", {"v": 1, "pid": 9, "started": 100, "role": "shadow"})  # pid given to another
    old, new = world.recorder(pid=1), world.recorder(pid=2)
    assert set(old.tick()["roles"]) == {"engine", "recorder"}
    assert world.rows("SELECT count(*) FROM disk") == [(0,)]
    sample = new.tick()
    assert set(sample["roles"]) == {"engine", "front-door", "shadow", "recorder"}
    assert world.rows("SELECT pid FROM sample WHERE role = 'shadow'") == [(8,)]
    assert world.rows("SELECT count(*) FROM disk")[0][0] > 0


def test_a_stale_runtime_file_names_nobody(world):
    world.run("runtime.json", {"v": 1, "updated_at": world.wall - 60_000, "engine": {"pid": 2}})
    assert world.recorder().tick(hourly=False)["primary"] is True


def test_hook_reports_are_added_up_once_each(world):
    rec = world.recorder()
    world.wall += 1000

    def state(n):
        return {"hooks": {"prompt": {"n": n, "ms_total": 10 * n, "ms_max": 30, "ms_buckets": [n, 0, 0, 0, 0, 0],
                                     "cpu_ms_total": 500 * n, "mem_max_mb": 40, "text_bytes": 100 * n}}}

    def stamp():
        os.utime(world.hook_state / "session-aaaa.json", (world.wall / 1000, world.wall / 1000))

    world.session("aaaa", **state(2))
    stamp()
    world.advance(3600)
    rec.hourly()
    rec.hourly()
    world.recorder().hourly()  # a restarted engine reads the same files
    assert world.rows("SELECT sum(runs), sum(cpu_s), sum(text_bytes) FROM hook_hour") == [(2, 1.0, 200)]
    world.session("aaaa", **state(5))
    stamp()
    world.advance(3600)
    rec.hourly()
    assert world.rows("SELECT sum(runs), sum(cpu_s), sum(text_bytes) FROM hook_hour") == [(5, 2.5, 500)]
    assert "aaaa" not in str(world.rows("SELECT * FROM hook_seen"))


def test_hook_figures_from_before_the_recorder_are_not_counted(world):
    world.session("old", hooks={"prompt": {"n": 900}})
    os.utime(world.hook_state / "session-old.json", (T0 / 1000 - 9999, T0 / 1000 - 9999))
    rec = world.recorder()
    rec.hourly()
    assert world.rows("SELECT count(*) FROM hook_hour") == [(0,)]


def test_hook_cpu_is_part_of_cheapers_cpu(world):
    rec = world.recorder()
    rec.tick()
    world.advance()
    world.procs[1] = (80.0, 3.0)
    rec.tick(hourly=False)
    world.session("bbbb", hooks={"prompt": {"n": 1, "cpu_ms_total": 4000, "mem_max_mb": 45}})
    os.utime(world.hook_state / "session-bbbb.json", (world.wall / 1000, world.wall / 1000))
    world.advance(3600)
    rec.hourly()
    assert world.rows("SELECT cpu_s FROM hour WHERE role = 'all' AND hour = ?", T0) == [(6.0,)]
    assert world.rows("SELECT cpu_s, memory_p95_mb FROM hour WHERE role = 'hooks'") == [(4.0, 45.0)]


def test_sessions_are_counted_by_day_and_app(world):
    world.session("a", started_day="2027-01-02", route={"app": "terminal", "through": "cheaper"})
    world.session("b", started_day="2027-01-02", route={"app": "terminal", "through": "provider"})
    world.session("c", started_day="2027-01-02", route={"app": None, "through": "unknown"})
    rec = world.recorder()
    rec.hourly()
    rec.hourly()
    assert world.rows("SELECT app, sessions, through FROM session_day ORDER BY app") == [
        ("terminal", 2, 1), ("unknown", 1, 0)]
    os.remove(world.hook_state / "session-a.json")  # housekeeping
    rec.hourly()
    assert world.rows("SELECT sessions FROM session_day WHERE app = 'terminal'") == [(2,)]


def test_the_hook_folder_is_found_in_run_hooks_json(world, tmp_path, monkeypatch):
    monkeypatch.delenv("CHEAPER_HOOK_STATE", raising=False)
    monkeypatch.delenv("CLAUDE_PLUGIN_DATA", raising=False)
    world.run("hooks.json", {"v": 1, "state_dir": str(tmp_path / "there")})
    assert resources.roots(str(world.cheaper))["hook_state"] == str(tmp_path / "there")


def test_store_sizes_are_recorded_once_a_day_per_store(world):
    (world.cheaper / "gateway.log").write_bytes(b"x" * 100)
    (world.cheaper / "gateway.log.1").write_bytes(b"x" * 20)
    rec = world.recorder()
    rec.hourly()
    rec.hourly()
    assert world.rows("SELECT bytes, files FROM disk WHERE store = 'log.gateway'") == [(120, 2)]


def test_requests_while_paused_and_kinds_of_login_are_counts(world, monkeypatch):
    rec = world.recorder()
    for level, kind in ((0, "key"), (1, "subscription"), (2, "unknown"), (0, "key")):
        world.level = level
        monkeypatch.setattr(resources.request_scope, "login_kind", lambda kind=kind: kind)
        rec.note_request()
    rec.tick(hourly=False)
    world.advance(3600, mono=3600)
    rec.hourly()
    assert world.rows("SELECT requests_paused, requests_key, requests_subscription, requests_unknown_login"
                      " FROM hour WHERE role = 'engine'") == [(2, 2, 1, 1)]


def test_login_figures_are_null_until_somebody_reports_them(world):
    world.recorder().tick(hourly=False)
    assert world.rows("SELECT paused_d, key_d, subscription_d, unknown_d FROM sample WHERE role = 'engine'") == [
        (None, None, None, None)]


def test_a_replaced_engine_leaves_the_other_stores_alone_at_its_stop(world, monkeypatch):
    world.run("runtime.json", {"v": 1, "updated_at": world.wall, "engine": {"pid": 2}})
    calls = []
    monkeypatch.setattr(resources, "checkpoint_stores", lambda *a: calls.append(a))
    world.recorder(pid=1).stop()
    assert calls == []
    world.recorder(pid=2).stop()
    assert len(calls) == 1


def test_a_level_change_is_kept(world):
    rec = world.recorder()
    rec.note_level({"from": 0, "to": 1, "limit": "wait_p95_ms", "value": 250, "by": "auto"})
    rec.tick(hourly=False)
    assert world.rows('SELECT "from", "to", "limit", value, "by" FROM level') == [
        (0, 1, "wait_p95_ms", 250.0, "auto")]
    assert rec.level_events() == [
        {"ts": int(world.wall), "from": 0, "to": 1, "limit": "wait_p95_ms", "value": 250.0, "by": "auto"}]


def test_an_event_noted_in_the_callback_is_in_the_file_when_the_round_ends(world):
    event = {"ts": T0, "from": 0, "to": 1, "limit": "wait_p95_ms", "value": 250, "by": "auto"}
    rec = world.recorder()
    rec.on_sample = lambda _: rec.note_level(event)
    rec.tick(hourly=False)
    assert world.recorder().level_events() == [event]  # the engine that takes over reads it


def test_a_hold_by_the_user_survives_through_the_file(world):
    backoff.reset()
    try:
        rec = world.recorder()
        rec.note_level(backoff.hold(2, T0))
        rec.tick(hourly=False)
        events = world.recorder().level_events()
        backoff.reset()
        assert backoff.restore(events, T0 + 3_600_000) == 2
        assert backoff.held() == 2
    finally:
        backoff.reset()


def test_the_thread_writes_a_level_change_without_waiting_for_the_minute(world):
    rec = world.recorder()
    rec.run_in_background(3600)
    try:
        rec.note_level({"from": 0, "to": 1, "by": "user"})
        until = time.monotonic() + 5
        while not world.recorder().level_events() and time.monotonic() < until:
            time.sleep(0.01)
        assert [e["to"] for e in world.recorder().level_events()] == [1]
        assert rec.last_sample is None
    finally:
        rec.stop()


def test_a_clean_stop_truncates_the_log_of_each_sqlite_store(world):
    other = sqlite3.connect(str(world.cheaper / "metrics.db"))
    other.execute("PRAGMA journal_mode=WAL")
    other.execute("CREATE TABLE t (x)")
    other.commit()
    assert os.path.getsize(world.cheaper / "metrics.db-wal") > 0
    rec = world.recorder()
    rec.stop()
    assert os.path.getsize(world.cheaper / "metrics.db-wal") == 0
    other.close()


def test_a_broken_file_or_a_failing_part_never_raises(world, monkeypatch):
    (world.cheaper / "resources.db").write_bytes(b"not a database" * 100)
    rec = world.recorder()
    assert rec.tick() is None
    rec.hourly()
    rec.stop()
    assert rec.errors > 0

    def boom(*_):
        raise ValueError("planted")

    monkeypatch.setattr(resources, "_recorder", world.recorder())
    monkeypatch.setattr(resources.request_scope, "login_kind", boom)
    resources.note_request()
    resources.note_level(None)


def test_a_failing_callback_does_not_lose_the_sample(world):
    def boom(_):
        raise ValueError("planted")

    rec = world.recorder(on_sample=boom)
    assert rec.tick(hourly=False) is not None and rec.errors == 1


def test_the_thread_starts_once_and_stops(tmp_path, monkeypatch):
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "features.json"))
    monkeypatch.setenv("CHEAPER_HOOK_STATE", str(tmp_path / "hooks"))   # never the real sessions or settings
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.delenv("CLAUDE_PLUGIN_DATA", raising=False)
    monkeypatch.setattr(resources, "_recorder", None)
    rec = resources.start(interval=0.01)
    try:
        assert resources.start() is rec
        until = time.monotonic() + 5
        while rec.last_sample is None and time.monotonic() < until:
            time.sleep(0.01)
        assert rec.last_sample is not None
    finally:
        resources.stop()
    assert resources._recorder is None and rec._thread is None


def test_its_own_cost_over_one_hour_is_under_its_limit(tmp_path):
    """FR-028: 0.5% of one core on average is 18 s in an hour, and 5 MB. Real sampling, a made-up clock."""
    for folder in ("cli", "marketplace", "events/.hw"):   # something for the hourly store walk to walk
        (tmp_path / folder).mkdir(parents=True)
        for n in range(700):
            (tmp_path / folder / f"f{n}").write_bytes(b"x")
    now = {"ms": float(T0), "s": 0.0}
    rec = resources.Recorder(
        env={}, path=str(tmp_path / "resources.db"),
        at={"cheaper": str(tmp_path), "hook_state": None, "claude_config": str(tmp_path / "claude")},
        clock=lambda: now["ms"], mono=lambda: now["s"])
    spent = time.process_time()
    for _ in range(61):
        assert rec.tick() is not None
        now["ms"] += 60_000
        now["s"] += 60
    spent = time.process_time() - spent
    assert rec.errors == 0
    assert spent < 0.005 * 3600, f"{spent:.3f} s of CPU for one hour of samples"
    assert 0 < rec.last_sample["roles"]["recorder"]["cpu_s"] <= spent + 0.5
    assert rec.size() < resources.CAP_BYTES
