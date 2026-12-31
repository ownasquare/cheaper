"""The back-off controller, fed made-up minutes (spec 002 T038, contracts/machine.md "Limits" and "Back-off")."""

import copy

import pytest

import backoff
import limits

SHIPPED = limits.load()["limits"]
# Every limit acting, as it will once the figures are calibrated.
ALL = {i: {**lim, "status": "design"} for i, lim in SHIPPED.items()}
MIN = 60_000


class Run:
    """A clock and the controller's memory; one call of ``minute`` is one sample."""

    def __init__(self, table=ALL):
        self.history = {"limits": table, "samples": [], "events": []}
        self.level, self.ts, self.events = 0, 1_000_000_000_000, []

    def minute(self, values=None, requests=100, pressure=False, gap=1):
        self.ts += gap * MIN
        sample = {"ts": self.ts, "values": values or {}, "requests_10m": requests, "pressure": pressure}
        self.level, event = backoff.step(sample, self.level, self.history)
        self.history["samples"].append(sample)
        if event:
            self.history["events"].append(event)
            self.events.append(event)
        return event

    def minutes(self, n, values=None, **kw):
        return [self.minute(values, **kw) for _ in range(n)]

    def hold(self, value):
        event = backoff.hold_event(value, self.level, self.history["events"], self.ts)
        if event:
            self.level = event["to"]
            self.history["events"].append(event)
        return event


def bad(limit_id):
    return {limit_id: ALL[limit_id]["warn"] + 0.5}


def over(limit_id):
    return {limit_id: ALL[limit_id]["hard"] * 10}


WARNED = ["wait_p95_ms", "cpu_idle_pct", "cpu_busy_pct", "mem_total_mb", "mem_growth_mb_per_1k", "disk_work_mb",
          "disk_temp_growth_mb_per_1k", "proc_count", "hook_p95_ms", "engine_restarts_10m"]


@pytest.mark.parametrize("limit_id", WARNED)
def test_two_bad_minutes_go_up_and_ten_good_come_down(limit_id):
    run = Run()
    run.minute(bad(limit_id))
    assert run.level == 0
    event = run.minute(bad(limit_id))
    assert run.level == 1 and event["limit"] == limit_id and event["by"] == "auto"
    assert (event["from"], event["to"], event["value"]) == (0, 1, bad(limit_id)[limit_id])
    run.minutes(9)
    assert run.level == 1
    run.minute()
    assert run.level == 0


def test_one_bad_minute_between_good_ones_never_goes_up():
    run = Run()
    for _ in range(30):
        run.minute(bad("wait_p95_ms"))
        run.minute()
    assert run.level == 0 and not run.events


@pytest.mark.parametrize("limit_id", ["wait_p95_ms", "cpu_idle_pct", "cpu_busy_pct"])
def test_over_hard_goes_up_at_once(limit_id):
    run = Run()
    run.minute(over(limit_id))
    assert run.level == 1


@pytest.mark.parametrize("limit_id,highest", [
    ("wait_p95_ms", 2), ("cpu_idle_pct", 3), ("cpu_busy_pct", 3), ("mem_total_mb", 3), ("mem_growth_mb_per_1k", 3),
    ("disk_work_mb", 1), ("disk_temp_growth_mb_per_1k", 1), ("proc_count", 1), ("hook_p95_ms", 1),
    ("engine_restarts_10m", 3), ("wait_one_ms", 0), ("proc_orphans", 0), ("hook_one_ms", 0),
    ("wait_s_per_usd", 0)])
def test_highest_level_of_each_limit(limit_id, highest):
    """An hour far over the hard figure."""
    run = Run()
    run.minutes(60, over(limit_id))
    assert run.level == highest


@pytest.mark.parametrize("limit_id", ["mem_total_mb", "mem_growth_mb_per_1k"])
def test_memory_warn_alone_never_reaches_three(limit_id):
    run = Run()
    run.minutes(60, bad(limit_id))
    assert run.level == 2


def test_memory_over_hard_replaces_the_engine_first_then_goes_up():
    run = Run({"mem_total_mb": {**ALL["mem_total_mb"], "warn": None}})
    assert run.minutes(2, over("mem_total_mb")) == [None, None]
    event = run.minute(over("mem_total_mb"))
    assert backoff.is_recycle(event) and event["from"] == event["to"] == 0 and run.level == 0
    run.minutes(3, over("mem_total_mb"))
    assert run.level == 1
    assert sum(map(backoff.is_recycle, run.events)) == 1


def test_memory_back_under_hard_but_replaced_less_than_ten_minutes_ago_goes_up():
    run = Run({"mem_total_mb": {**ALL["mem_total_mb"], "warn": None}})
    run.minutes(3, over("mem_total_mb"))
    run.minute()
    run.minutes(3, over("mem_total_mb"))
    assert run.level == 1


def test_memory_over_hard_again_long_after_is_replaced_again():
    run = Run({"mem_total_mb": {**ALL["mem_total_mb"], "warn": None}})
    run.minutes(3, over("mem_total_mb"))
    run.minutes(15)
    run.minutes(3, over("mem_total_mb"))
    assert run.level == 0 and sum(map(backoff.is_recycle, run.events)) == 2


def test_restart_limit_is_level_three_for_an_hour():
    run = Run()
    event = run.minute({"engine_restarts_10m": 5})
    assert run.level == 3 and event["limit"] == "engine_restarts_10m"
    run.minutes(59)
    assert run.level == 3
    run.minutes(2)
    assert run.level == 2


def test_a_limit_that_could_not_have_caused_the_level_does_not_keep_it():
    """Disk (highest level 1) stays over its warning figure after the restart hour: down to 1, one at a time."""
    run = Run()
    run.minute({"engine_restarts_10m": 5})
    run.minutes(59, bad("disk_work_mb"))
    assert run.level == 3
    run.minute(bad("disk_work_mb"))
    assert run.level == 2
    run.minutes(9, bad("disk_work_mb"))
    assert run.level == 2
    run.minute(bad("disk_work_mb"))
    assert run.level == 1
    run.minutes(60, bad("disk_work_mb"))
    assert run.level == 1


def test_one_limit_that_could_have_caused_the_level_keeps_it():
    run = Run()
    run.minutes(3, over("cpu_busy_pct"))
    assert run.level == 3
    run.minutes(30, {**bad("disk_work_mb"), **bad("cpu_busy_pct")})
    assert run.level == 3


def test_waiting_is_not_judged_below_ten_requests():
    run = Run()
    run.minutes(5, over("wait_p95_ms"), requests=9)
    assert run.level == 0
    run.minute(over("wait_p95_ms"), requests=10)
    assert run.level == 1


def test_level_three_without_traffic_comes_down():
    run = Run()
    run.minutes(3, over("cpu_busy_pct"))
    assert run.level == 3
    run.minutes(30, over("wait_p95_ms"), requests=0)
    assert run.level == 0


def test_no_flapping_around_a_limit():
    run = Run()
    for _ in range(60):
        run.minute(bad("wait_p95_ms"))
        run.minute(bad("wait_p95_ms"))
        run.minutes(5)
    assert [e["to"] for e in run.events] == [1, 2]


def _come_back(run):
    """Up, then wait until it is down again. The number of good minutes that took."""
    run.minutes(2, bad("wait_p95_ms"))
    assert run.level == 1
    good = 0
    while run.level and good < 500:
        run.minute()
        good += 1
    return good


def test_a_cause_that_comes_back_doubles_the_good_time_up_to_two_hours():
    run = Run()
    assert [_come_back(run) for _ in range(6)] == [10, 20, 40, 80, 120, 120]


def test_a_day_without_a_change_brings_the_good_time_back_to_ten():
    run = Run()
    _come_back(run)
    assert _come_back(run) == 20
    run.minute(gap=24 * 60)
    assert _come_back(run) == 10


@pytest.mark.parametrize("gap", [4, -30])
def test_a_sleep_gap_or_a_clock_going_back_breaks_a_row_of_minutes(gap):
    run = Run()
    run.minute(bad("wait_p95_ms"))
    run.minute(bad("wait_p95_ms"), gap=gap)
    assert run.level == 0
    run.minute(bad("wait_p95_ms"))
    assert run.level == 1
    run.minutes(9)
    run.minute(gap=gap)
    assert run.level == 1


def test_pressure_is_at_least_level_one_while_it_lasts():
    run = Run()
    event = run.minute(pressure=True)
    assert run.level == 1 and event["by"] == "system_pressure"
    run.minutes(60, pressure=True)
    assert run.level == 1
    run.minutes(10)
    assert run.level == 0


def test_unreadable_pressure_and_figures_are_ignored():
    run = Run()
    run.minutes(5, {"wait_p95_ms": None, "mem_total_mb": None}, pressure=None, requests=None)
    assert run.level == 0 and not run.events


def test_proposed_never_acts():
    table = {i: {**lim, "status": "proposed"} for i, lim in SHIPPED.items()}
    run = Run(table)
    run.minutes(30, {i: 10 ** 9 for i in SHIPPED})
    assert run.level == 0 and not run.events


def test_shipped_limits_leave_memory_cpu_and_disk_without_effect():
    run = Run(SHIPPED)
    run.minutes(30, {i: 10 ** 9 for i, lim in SHIPPED.items() if lim["status"] == "proposed"})
    assert run.level == 0


def test_a_held_level_ignores_samples_and_auto_gives_it_back():
    run = Run()
    run.minutes(2, bad("wait_p95_ms"))
    assert run.hold(3)["by"] == "user"
    run.minutes(30)
    assert run.level == 3
    run.hold(0)
    run.minutes(30, over("cpu_busy_pct"))
    assert run.level == 0
    assert run.hold("auto")["to"] == 1
    assert run.level == 1
    assert run.hold("auto") is None
    with pytest.raises(ValueError):
        run.hold(4)


def test_step_is_pure():
    run = Run()
    run.minutes(5, bad("wait_p95_ms"))
    sample = {"ts": run.ts + MIN, "values": over("mem_total_mb"), "requests_10m": 100, "pressure": True}
    before = copy.deepcopy((sample, run.history))
    first = backoff.step(sample, run.level, run.history)
    assert backoff.step(sample, run.level, run.history) == first
    assert (sample, run.history) == before


# ---- the controller of the running engine ----

@pytest.fixture
def engine():
    backoff.reset()
    backoff.configure(ALL)
    yield backoff
    backoff.reset()


def _sample(minute, values=None):
    return {"ts": 1_000_000_000_000 + minute * MIN, "values": values or {}, "requests_10m": 100, "pressure": False}


def test_engine_level_and_recycle(engine):
    assert engine.level() == 0
    for n in range(3):
        engine.observe(_sample(n, over("mem_total_mb")))
    assert engine.level() == 0
    assert engine.recycle() is True
    engine.observe(_sample(4))
    assert engine.recycle() is False


def test_hold_survives_a_restart(engine):
    event = engine.hold(2, 1_000_000_000_000)
    engine.reset()
    assert engine.restore([event], 1_000_000_000_000 + 30 * 24 * 60 * MIN) == 2
    assert engine.held() == 2 and engine.level() == 2


@pytest.mark.parametrize("age_min,expected", [(9, 2), (10, 0)])
def test_a_new_engine_starts_at_a_recent_level(engine, age_min, expected):
    row = {"ts": 0, "from": 1, "to": 2, "limit": "wait_p95_ms", "value": 500, "by": "auto"}
    assert engine.restore([row], age_min * MIN) == expected
    assert engine.held() is None and engine.recycle() is False


def test_a_new_engine_stays_at_three_within_the_restart_hour(engine):
    row = {"ts": 0, "from": 0, "to": 3, "limit": "engine_restarts_10m", "value": 5, "by": "auto"}
    assert engine.restore([row], 30 * MIN) == 3


@pytest.mark.parametrize("text,expected", [
    ("some avg10=10.01 avg60=0.00 avg300=0.00 total=1\nfull avg10=0.00", True),
    ("some avg10=10.00 avg60=0.00 avg300=0.00 total=1", False),
    ("", None), ("some avg10=x", None)])
def test_linux_pressure_text(text, expected):
    assert backoff.linux_pressure(text) is expected


def test_reading_pressure_never_raises():
    assert backoff.memory_pressure() in (True, False, None)
