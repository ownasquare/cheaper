"""conversation_plan.py and route_mode.py (spec 002 T016, contracts/request-scope.md).

`edit_zones.json`, the module files, the plan file and connect.json are all made up and live in the test's own folder.
Requests go through the real `RequestScopeMiddleware`; the provider is an httpx.MockTransport stand-in.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import stat
from pathlib import Path

import httpx
import pytest
from starlette.requests import Request
from starlette.responses import StreamingResponse

import conversation_plan as cp
import layer_kit as lk
import layer_timing
import layers
import request_scope
import route_mode

STORES = Path(__file__).resolve().parents[1] / "app" / "stores.json"
BILLING = "x-anthropic-billing-header: cc_version=0.0.0.lab; cc_entrypoint=cli;"
MARKER = b'{"error":{"message":"thinking is bound to a different conversation"}}'
DAY = 24 * 60 * 60 * 1000

# Real layer names, made-up zones. `hoist` edits earlier text, `budget` only parameters, `delta` is missing.
HOIST, BUDGET, DELTA = "hoist", "budget", "delta"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:8]


class Bench:
    def __init__(self, tmp: Path, monkeypatch):
        self.tmp, self.monkeypatch = tmp, monkeypatch
        self.now = 1_800_000_000_000
        self.modules = tmp / "modules"
        self.modules.mkdir()
        for name in ("hoist", "output_budget", "delta_context", "layers"):
            (self.modules / f"{name}.py").write_text(f"# {name} v1\n")
        self.zones_file = tmp / "edit_zones.json"
        self.zones()
        self.db = tmp / "plans.db"
        self.connect = tmp / "connect.json"
        self.status = 200
        self.body = b"ok"
        self.provider_calls = 0

    def zones(self, run="run-1", **extra):
        def row(zones, module):
            return {"zones": zones, "stateful": False, "module_sha": _sha(self.modules / f"{module}.py"), "run": run}
        rows = {HOIST: row(["system", "history"], "hoist"), BUDGET: row(["params", "cache_marks"], "output_budget"),
                "trim": row(["history"], "layers")}
        rows.update(extra)
        self.zones_file.write_text(json.dumps(rows))

    def on(self, *names, state="on"):
        for name in names:
            self.monkeypatch.setenv(lk.ENV_PREFIX + name.upper(), state)

    def mode(self, value):
        self.connect.write_text(json.dumps({"v": 1, "claude": {"mode": value}}))
        route_mode.reset()

    def restart(self):
        cp.reset()
        route_mode.reset()

    # ---- one request through the wrapper ----

    def run(self, body, headers=None, inside=None, *, leaves=True, status=200):
        """Send `body`; call `begin` in the handler, then `inside(plan)`. Returns what `inside` returned."""
        self.status = status
        seen = {}

        def provider(request):
            self.provider_calls += 1
            return httpx.Response(self.status, content=self.body if self.status == 200 else MARKER)

        async def app(scope, receive, send):
            request = Request(scope, receive)
            parsed = json.loads(await request.body())
            plan = cp.begin(parsed, request.headers)
            seen["plan"] = plan
            if inside is not None:
                seen["out"] = inside(plan)
            content = b"ok"
            if leaves:
                async with httpx.AsyncClient(transport=httpx.MockTransport(provider),
                                             event_hooks={"request": [request_scope.on_provider_request]}) as client:
                    content = (await client.post("http://provider.invalid/v1/messages", json=parsed)).content

            async def stream():
                yield content

            await StreamingResponse(stream(), status_code=self.status)(scope, receive, send)

        async def go():
            transport = httpx.ASGITransport(app=request_scope.RequestScopeMiddleware(app))
            async with httpx.AsyncClient(transport=transport, base_url="http://engine.invalid") as client:
                await client.post("/v1/messages", json=body, headers=headers or {})
            for _ in range(5):
                await asyncio.sleep(0)
            while request_scope._tasks:
                await asyncio.gather(*list(request_scope._tasks))

        asyncio.run(go())
        return seen.get("out", seen.get("plan"))


@pytest.fixture
def bench(tmp_path, monkeypatch):
    for key in list(os.environ):
        if key.startswith(lk.ENV_PREFIX) or key in (lk.ENV_DISABLE_ALL, "CHEAPER_FRONT_URL"):
            monkeypatch.delenv(key)
    b = Bench(tmp_path, monkeypatch)
    monkeypatch.setattr(cp, "PATH", str(b.db))
    monkeypatch.setattr(cp, "ZONES_PATH", str(b.zones_file))
    monkeypatch.setattr(cp, "MODULE_DIR", str(b.modules))
    monkeypatch.setattr(cp, "_now_ms", lambda: b.now)
    monkeypatch.setattr(route_mode, "PATH", str(b.connect))
    cp.reset()
    route_mode.reset()
    layer_timing.TIMING.reset()
    request_scope.reset()
    yield b
    cp.reset()
    route_mode.reset()
    layer_timing.TIMING.reset()
    request_scope.reset()


def text(t, **extra):
    return {"type": "text", "text": t, **extra}


def convo(answers=0, first="made-up task", **extra):
    messages = [{"role": "user", "content": [text(first)]}]
    for n in range(answers):
        messages += [{"role": "assistant", "content": [text(f"answer {n}")]},
                     {"role": "user", "content": [text(f"next {n}")]}]
    return {"model": "claude-sonnet-4-5", "system": [text(BILLING), text("a made-up system prompt")],
            "tools": [{"name": "read", "input_schema": {"type": "object"}}], "messages": messages, **extra}


S = {"x-claude-code-session-id": "made-up-session"}


def rows(bench):
    import sqlite3

    with sqlite3.connect(bench.db) as db:
        db.row_factory = sqlite3.Row
        return [dict(r) for r in db.execute("SELECT * FROM plans ORDER BY created_at")]


# ---- hands_off ----

@pytest.mark.parametrize("body", [
    {"system": [text(BILLING)], "messages": []},
    {"system": BILLING, "messages": []},
    {"system": [text(BILLING)], "tools": [], "messages": []},
    convo(metadata={"user_id": json.dumps({"session_id": "x", "fallback_check": True})}),
    convo(metadata={"user_id": json.dumps({"fallback_check": False})}),
])
def test_hands_off_both_forms(body):
    assert cp.hands_off(body) is True


@pytest.mark.parametrize("body", [
    convo(),
    {"system": [text(BILLING), text("Give a short made-up title.")], "messages": []},
    {"system": "You are a made-up lab assistant.", "messages": []},                 # anthropic_plain, no tools
    {"system": [text(BILLING)], "tools": [{"name": "read"}], "messages": []},
    {"system": BILLING + "\nand joined text", "messages": []},
    {"messages": []},
    {"metadata": {"user_id": "fallback_check"}, "messages": []},                    # not JSON
    {"metadata": {"user_id": json.dumps(["fallback_check"])}, "messages": []},
    {"metadata": None, "system": None},
    None,
])
def test_hands_off_leaves_ordinary_requests(body):
    assert cp.hands_off(body) is False


@pytest.mark.parametrize("extra", [
    {"metadata": {"user_id": json.dumps({"fallback_check": True})}},
    {"system": [text(BILLING)], "tools": []},
], ids=["fallback_check", "first_block_only"])
def test_a_permission_check_gets_an_observe_plan_in_save_mode_too(bench, extra):
    bench.mode("save")
    bench.on(HOIST, BUDGET)
    body = convo(**extra)
    got = bench.run(body, S, lambda plan: (plan.mode, plan.features, cp.mode_for(HOIST, "on", False),
                                           cp.mode_for(BUDGET, "on", False), cp.mode_for(DELTA, "shadow", False),
                                           cp.pinned(HOIST), cp.has_edits(S)))
    assert got == ("observe", {}, "shadow", "shadow", "shadow", False, False)
    assert not bench.db.exists() or rows(bench) == []
    assert cp.counts() == {"active": 0, "late": 0, "broken": {}, "refused": 0}


# ---- how a plan is made or read ----

def test_a_first_request_plans_every_byte_changing_feature_that_is_on(bench):
    bench.on(HOIST, BUDGET, DELTA)
    bench.on("prefetch", state="shadow")
    plan = bench.run(convo(), S)
    assert sorted(plan.features) == [DELTA, HOIST]         # budget edits parameters only; delta has no row
    assert plan.features[HOIST] == _sha(bench.modules / "hoist.py")
    assert (plan.origin, plan.mode, plan.short, plan.arm, plan.broken, plan.updated) == (
        "first_request", "save", False, None, None, False)
    (row,) = rows(bench)
    assert row["key"] == plan.key and len(plan.key) == 32 and int(plan.key, 16) >= 0
    assert row["answers"] == 0 and row["created_at"] == row["last_seen"] == bench.now


def test_the_plan_is_in_the_file_before_the_request_leaves(bench):
    bench.on(HOIST)
    assert bench.run(convo(), S, lambda plan: rows(bench)[0]["answers"]) is None


def test_a_request_that_never_left_records_no_answers(bench):
    bench.run(convo(), S, leaves=False)
    assert rows(bench)[0]["answers"] is None


def test_trim_is_planned_from_the_switch_it_was_started_with(bench):
    bench.monkeypatch.setenv("CHEAPER_LAYER_TRIM", "1")
    assert list(bench.run(convo(), S).features) == ["trim"]


def test_the_file_holds_no_text_and_no_session_and_is_private(bench):
    bench.on(HOIST)
    bench.run(convo(first="a secret made-up sentence"), S)
    blob = b"".join(p.read_bytes() for p in bench.tmp.glob("plans.db*"))
    assert b"made-up sentence" not in blob and b"made-up-session" not in blob
    if os.name != "nt":
        assert stat.S_IMODE(bench.db.stat().st_mode) == 0o600


def test_moved_cache_control_and_string_content_keep_the_key(bench):
    first = bench.run(convo(), S)
    marked = convo(1)
    marked["messages"][0]["content"][0]["cache_control"] = {"type": "ephemeral"}
    assert bench.run(marked, S).key == first.key
    plain = convo(1)
    plain["messages"][0]["content"] = "made-up task"
    assert bench.run(plain, S).key == first.key
    assert len(rows(bench)) == 1


def test_two_agents_are_two_conversations(bench):
    one = bench.run(convo(), {**S, "x-claude-code-agent-id": "a"})
    two = bench.run(convo(), {**S, "x-claude-code-agent-id": "b"})
    main = bench.run(convo(), S)
    assert len({one.key, two.key, main.key}) == 3


def test_without_a_session_the_system_text_is_part_of_the_key(bench):
    bench.on(HOIST)
    one = bench.run(convo(), {})
    other = convo()
    other["system"] = "another made-up system prompt"
    assert bench.run(other, {}).key != one.key
    assert bench.run(convo(1), {}).key == one.key
    assert cp.has_edits({}) is False


def test_a_chat_completions_body_is_keyed_on_its_first_turn_not_its_system_message(bench):
    def chat(first):
        return {"model": "m", "messages": [{"role": "system", "content": "made-up"}, {"role": "user", "content": first}]}

    assert bench.run(chat("one"), S).key != bench.run(chat("two"), S).key


def test_a_body_without_messages_gets_no_plan(bench):
    assert bench.run({"model": "m"}, S) is None


def test_restart_reads_the_plan_from_the_file(bench):
    bench.on(HOIST)
    made = bench.run(convo(), S)
    bench.restart()
    bench.on(HOIST, state="off")
    got = bench.run(convo(1), S, lambda plan: (plan.features, plan.broken, cp.mode_for(HOIST, "off", False)))
    assert got == (made.features, None, "on")
    assert rows(bench)[0]["answers"] == 1


def test_a_changed_module_is_kept_and_marked_updated(bench):
    bench.on(HOIST)
    bench.run(convo(), S)
    (bench.modules / "hoist.py").write_text("# hoist v2\n")
    bench.restart()
    got = bench.run(convo(1), S, lambda plan: (plan.updated, plan.broken, cp.mode_for(HOIST, "on", False)))
    assert got == (True, None, "on")
    assert rows(bench)[0]["updated"] == 1


def test_a_late_start_has_no_features(bench):
    bench.on(HOIST)
    got = bench.run(convo(2), S, lambda plan: (plan.origin, plan.features, plan.broken,
                                               cp.mode_for(HOIST, "on", False)))
    assert got == ("late", {}, None, "off")
    assert cp.counts()["late"] == 1


def test_a_missed_turn_marks_the_plan_straight(bench):
    bench.on(HOIST)
    bench.run(convo(), S)
    bench.run(convo(1), S)
    plan = bench.run(convo(3), S)
    assert plan.broken == "straight"
    assert cp.counts()["broken"] == {"straight": 1}
    assert rows(bench)[0]["broken"] == "straight"


def test_a_missed_first_turn_marks_the_plan_straight(bench):
    bench.on(HOIST)
    bench.run(convo(), S, leaves=False)
    assert bench.run(convo(1), S).broken == "straight"


def test_a_repeated_request_and_a_step_back_are_not_missed_turns(bench):
    bench.on(HOIST)
    for answers in (0, 0, 1, 1, 2, 3, 1, 2, 0, 1):
        assert bench.run(convo(answers), S).broken is None, answers


@pytest.mark.parametrize("level,planned,broken", [(0, True, None), (1, True, None), (2, False, None),
                                                  (3, False, "straight")])
def test_levels_at_a_first_request(bench, level, planned, broken):
    bench.on(HOIST)
    bench.monkeypatch.setattr(cp, "_level", lambda: level)
    plan = bench.run(convo(), S)
    assert (bool(plan.features), plan.broken) == (planned, broken)


def test_levels_1_and_2_leave_a_running_plan_alone_and_3_breaks_it(bench):
    bench.on(HOIST)
    bench.run(convo(), S)
    for level, answers in ((1, 1), (2, 2)):
        bench.monkeypatch.setattr(cp, "_level", lambda level=level: level)
        assert bench.run(convo(answers), S, lambda plan: cp.mode_for(HOIST, "on", False)) == "on"
    bench.monkeypatch.setattr(cp, "_level", lambda: 3)
    assert bench.run(convo(3), S, lambda plan: (plan.broken, cp.mode_for(HOIST, "on", False))) == ("straight", "off")


def test_short_room_gives_a_new_conversation_no_edits(bench):
    bench.on(HOIST)
    bench.monkeypatch.setattr(cp, "_room_short", lambda: True)
    plan = bench.run(convo(), S)
    assert (plan.features, plan.short, plan.origin) == ({}, True, "first_request")
    assert rows(bench)[0]["short"] == 1


def test_observe_mode_plans_nothing_and_a_conversation_keeps_its_mode(bench):
    bench.on(HOIST)
    bench.mode("observe")
    plan = bench.run(convo(), S)
    assert (plan.mode, plan.features) == ("observe", {})
    bench.mode("save")
    assert bench.run(convo(1), S, lambda p: (p.mode, cp.mode_for(HOIST, "on", False))) == ("observe", "shadow")


def test_a_tripped_feature_is_not_planned(bench):
    bench.on(HOIST, DELTA)
    for _ in range(layer_timing.STRIKES):
        layer_timing.TIMING.record(HOIST, 10_000.0)
    assert list(bench.run(convo(), S).features) == [DELTA]


def test_a_trip_a_switch_and_a_profile_change_leave_a_plan_alone(bench):
    bench.on(HOIST)
    made = bench.run(convo(), S)
    for _ in range(layer_timing.STRIKES):
        layer_timing.TIMING.record(HOIST, 10_000.0)          # a trip
    bench.on(HOIST, state="off")                             # a switch
    bench.on(DELTA, BUDGET)                                  # a profile change
    got = bench.run(convo(1), S, lambda plan: (plan.features, plan.broken, cp.pinned(HOIST), cp.pinned(DELTA),
                                               cp.mode_for(HOIST, "off", False), cp.mode_for(DELTA, "on", False)))
    assert got == (made.features, None, True, False, "on", "off")


# ---- the mode_for table ----

def test_no_scope_is_live_and_a_kill_still_wins(bench):
    assert cp.mode_for(HOIST, "on", False) == "on"
    assert cp.mode_for(HOIST, "shadow", False) == "shadow"
    assert cp.mode_for(HOIST, "on", True) == "off"
    assert cp.pinned(HOIST) is False


def test_a_scope_without_a_plan_is_live(bench):
    assert bench.run({"model": "m"}, S, lambda plan: (plan, cp.mode_for(HOIST, "on", False))) == (None, "on")


def test_kill_is_off_and_marks_the_plan_straight(bench):
    bench.on(HOIST)
    bench.run(convo(), S)
    got = bench.run(convo(1), S, lambda plan: (cp.mode_for(HOIST, "on", True), plan.broken))
    assert got == ("off", "straight")
    assert rows(bench)[0]["broken"] == "straight"


@pytest.mark.parametrize("headers,env", [
    ({"x-cheaper-layers-off": "all"}, {}),
    ({"x-cheaper-layers-off": "hoist"}, {}),
    ({}, {"CHEAPER_LAYERS_DISABLE": "1"}),
], ids=["header_all", "header_names_a_planned_feature", "switch"])
def test_the_switch_and_an_opt_out_break_a_running_conversation(bench, headers, env):
    bench.on(HOIST)
    bench.run(convo(), S)
    for k, v in env.items():
        bench.monkeypatch.setenv(k, v)
    assert bench.run(convo(1), {**S, **headers}).broken == "straight"


def test_an_opt_out_from_a_feature_that_is_not_planned_breaks_nothing(bench):
    bench.on(HOIST)
    bench.run(convo(), S)
    got = bench.run(convo(1), {**S, "x-cheaper-layers-off": "delta"},
                    lambda plan: (cp.mode_for(DELTA, "on", True), plan.broken))
    assert got == ("off", None)


@pytest.mark.parametrize("live,answer", [("on", "shadow"), ("shadow", "shadow"), ("off", "off")])
def test_an_observe_plan_never_acts(bench, live, answer):
    bench.mode("observe")
    got = bench.run(convo(), S, lambda plan: [cp.mode_for(f, live, False) for f in (HOIST, BUDGET, DELTA)])
    assert got == [answer] * 3


def test_a_broken_plan_turns_off_only_byte_changing_features(bench):
    bench.on(HOIST)

    def inside(plan):
        cp.broken("deadline")
        cp.broken("straight")
        return (plan.broken, cp.mode_for(HOIST, "on", False), cp.mode_for(DELTA, "shadow", False),
                cp.mode_for(BUDGET, "on", False), cp.mode_for(BUDGET, "shadow", False))

    assert bench.run(convo(), S, inside) == ("deadline", "off", "off", "on", "shadow")
    assert rows(bench)[0]["broken"] == "deadline"


def test_in_the_plan_is_on_whatever_live_says(bench):
    bench.on(HOIST)
    bench.run(convo(), S)

    def inside(plan):
        plan.features[BUDGET] = "00000000"                   # a trial on a feature that changes no text (T095)
        return [cp.mode_for(f, live, False) for f in (HOIST, BUDGET) for live in ("off", "shadow", "on")]

    assert bench.run(convo(1), S, inside) == ["on"] * 6


@pytest.mark.parametrize("live", ["off", "shadow", "on"])
def test_not_byte_changing_is_live_and_not_planned_is_off_when_on(bench, live):
    got = bench.run(convo(), S, lambda plan: (cp.mode_for(BUDGET, live, False), cp.mode_for(HOIST, live, False),
                                              cp.mode_for(DELTA, live, False)))
    held = "off" if live == "on" else live
    assert got == (live, held, held)


def test_byte_changing_by_zones_missing_row_and_changed_module(bench):
    assert [cp.byte_changing(f) for f in (HOIST, BUDGET, DELTA, "trim")] == [True, False, True, True]
    (bench.modules / "output_budget.py").write_text("# v2\n")
    cp.reset()
    assert cp.byte_changing(BUDGET) is True
    bench.zones_file.write_text("not json")
    assert cp.byte_changing(BUDGET) is True


# ---- trim ----

def test_trim_config_follows_the_same_table(bench):
    on, off = layers.TrimConfig(enabled=True), layers.TrimConfig(enabled=False)
    assert cp.trim_config(on) is on                                              # no scope
    bench.monkeypatch.setenv("CHEAPER_LAYER_TRIM", "1")
    bench.run(convo(), S)
    bench.monkeypatch.delenv("CHEAPER_LAYER_TRIM")
    assert bench.run(convo(1), S, lambda plan: cp.trim_config(off).enabled) is True     # in the plan
    assert bench.run(convo(first="late one", answers=1), S, lambda plan: cp.trim_config(on).enabled) is False
    got = bench.run(convo(2), {**S, "x-cheaper-layers-off": "trim"}, lambda p: (cp.trim_config(on).enabled, p.broken))
    assert got == (False, "straight")


# ---- refusals ----

def test_a_refusal_of_an_edited_conversation_suspends_its_features(bench):
    bench.on(HOIST)
    bench.run(convo(), S)
    bench.run(convo(1), S, status=400)                       # seen by the wrapper, not called by the test
    assert cp.counts() == {"active": 0, "late": 0, "broken": {"refused": 1}, "refused": 1}
    assert rows(bench)[0]["broken"] == "refused"
    assert bench.run(convo(first="new one"), S).features == {}
    bench.restart()
    assert bench.run(convo(first="after restart"), S).features == {}
    bench.zones(run="run-0")                                 # an older lab run clears nothing
    assert bench.run(convo(first="after an older run"), S).features == {}
    bench.zones(run="run-2")
    assert list(bench.run(convo(first="after a newer lab run"), S).features) == [HOIST]


def test_a_refusal_of_an_unedited_conversation_is_not_counted(bench):
    bench.run(convo(), S, status=400)
    assert cp.counts() == {"active": 0, "late": 0, "broken": {}, "refused": 0}
    bench.on(HOIST)
    assert list(bench.run(convo(first="new one"), S).features) == [HOIST]


@pytest.mark.parametrize("cause", ["missed_turn", "updated"])
def test_a_refusal_with_a_known_cause_suspends_nobody(bench, cause):
    bench.on(HOIST)
    bench.run(convo(), S)
    if cause == "updated":
        (bench.modules / "hoist.py").write_text("# hoist v2\n")
        bench.restart()
        bench.zones()
    bench.run(convo(1 if cause == "updated" else 3), S, status=400)
    assert cp.counts()["refused"] == 1
    assert list(bench.run(convo(first="new one"), S).features) == [HOIST]


# ---- has_edits, limits, a full disk ----

def test_has_edits_is_by_session_and_agent_and_ends_when_broken(bench):
    bench.on(HOIST)
    bench.run(convo(), S)
    assert cp.has_edits(S) is True
    assert cp.has_edits({**S, "x-claude-code-agent-id": "a"}) is False
    assert cp.has_edits({"x-claude-code-session-id": "another"}) is False
    bench.run(convo(3), S)
    assert cp.has_edits(S) is False


def test_the_limits_are_those_of_the_store_list():
    (entry,) = [s for s in json.loads(STORES.read_text())["stores"] if s["id"] == "plans"]
    assert cp.MAX_ROWS == entry["limit"]["rows"] == 20000
    assert cp.MAX_AGE_MS == entry["limit"]["age_days"] * DAY == 7 * DAY


def test_the_row_limit_drops_the_least_recently_used(bench):
    bench.monkeypatch.setattr(cp, "MAX_ROWS", 3)
    made = []
    for n in range(5):
        bench.now += 1
        made.append(bench.run(convo(first=f"c{n}"), S).key)
    assert [r["key"] for r in rows(bench)] == made[-3:]
    assert len(cp._plans) == 3


def test_a_plan_unused_for_7_days_is_gone(bench):
    bench.on(HOIST)
    old = bench.run(convo(), S)
    bench.now += 6 * DAY
    assert bench.run(convo(1), S).origin == "first_request"     # used, so it stays another 7 days
    bench.now += 6 * DAY
    assert bench.run(convo(2), S).features == old.features
    bench.now += 7 * DAY + 1
    plan = bench.run(convo(3), S)
    assert (plan.origin, plan.features) == ("late", {})
    bench.run(convo(first="another"), S)
    bench.restart()
    bench.now += 7 * DAY + 1
    bench.run(convo(first="a third"), S)
    assert len(rows(bench)) == 1


@pytest.mark.parametrize("broken_file", ["directory", "garbage"])
def test_when_the_file_cannot_be_written_plans_stay_in_memory_and_it_is_said_once(bench, caplog, broken_file):
    if broken_file == "directory":
        bench.db.mkdir()
    else:
        bench.db.write_bytes(b"this is not a database" * 100)
    bench.on(HOIST)
    bench.run(convo(), S)
    got = bench.run(convo(1), S, lambda plan: (plan.features != {}, plan.broken, cp.mode_for(HOIST, "on", False)))
    assert got == (True, None, "on")
    assert len([r for r in caplog.records if r.name == "cheaper.plans"]) == 1


def test_a_fault_inside_begin_leaves_the_request_unedited(bench):
    bench.on(HOIST)
    bench.monkeypatch.setattr(cp, "_key", lambda *a: 1 / 0)
    got = bench.run(convo(), S, lambda plan: (plan.features, cp.mode_for(HOIST, "on", False)))
    assert got == ({}, "off")


def test_each_feature_has_the_module_the_lab_digests(bench):
    """edit_zones.json is written with `static_facts.module_of`; another name would make every row look changed."""
    import importlib.util

    import features
    import layer_catalog

    path = Path(__file__).resolve().parents[4] / "scripts" / "scorecard" / "static_facts.py"
    spec = importlib.util.spec_from_file_location("static_facts_for_plan", path)
    facts = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(facts)
    ids = [f.id for f in features.FEATURES if f.id not in ("terminate_shadow", "grok_effort", "meta_fallback")]
    assert len(ids) > 200
    assert {f: cp._module_name(f) for f in ids} == {f: facts.module_of(f, layer_catalog) for f in ids}


def test_the_default_files_are_in_the_cheaper_folder(monkeypatch, tmp_path):
    monkeypatch.setenv("CHEAPER_FEATURES_FILE", str(tmp_path / "features.json"))
    monkeypatch.setattr(cp, "PATH", None)
    monkeypatch.setattr(route_mode, "PATH", None)
    assert cp.plans_path() == str(tmp_path / "plans.db")
    assert route_mode.connect_path() == str(tmp_path / "connect.json")


# ---- route_mode ----

@pytest.mark.parametrize("content,expected", [
    (None, "save"),
    ('{"v":1,"claude":{"mode":"observe"}}', "observe"),
    ('{"v":1,"claude":{"mode":"save"}}', "save"),
    ('{"v":1}', "save"),
    ('{"v":1,"claude":{"mode":"other"}}', "observe"),
    ('{"v":1,"claude":{}}', "observe"),
    ('{"v":1,"claude":"x"}', "observe"),
    ("not json", "observe"),
    ("[1]", "observe"),
])
def test_route_mode(bench, content, expected):
    if content is not None:
        bench.connect.write_text(content)
    assert route_mode.current() == expected


def test_route_mode_reads_at_most_once_a_second(bench):
    clock = [50.0]
    bench.monkeypatch.setattr(route_mode, "_now", lambda: clock[0])
    bench.connect.write_text('{"claude":{"mode":"observe"}}')
    assert route_mode.current() == "observe"
    bench.connect.write_text('{"claude":{"mode":"save"}}')
    clock[0] += 0.99
    assert route_mode.current() == "observe"
    clock[0] += 0.02
    assert route_mode.current() == "save"


@pytest.mark.parametrize("feature, module", [("hoist", "hoist"), ("delta", "delta_context")])
def test_a_change_to_the_shared_engine_stales_the_row(tmp_path, monkeypatch, feature, module):
    """The marker is written in cache_prefix.py, so hashing the thin module alone would keep a stale row current."""
    (tmp_path / "cache_prefix.py").write_text("MARK = 1\n")
    (tmp_path / f"{module}.py").write_text("import cache_prefix as cp\n")
    zones = tmp_path / "edit_zones.json"
    monkeypatch.setattr(cp, "MODULE_DIR", str(tmp_path))
    monkeypatch.setattr(cp, "ZONES_PATH", str(zones))
    cp.reset()
    zones.write_text(json.dumps({feature: {"zones": ["cache_marks"], "stateful": True, "run": "r",
                                           "module_sha": cp._module_sha(feature)}}))
    assert not cp.byte_changing(feature)
    (tmp_path / "cache_prefix.py").write_text("MARK = 2\n")
    cp.reset()                                              # a digest is read once per process
    assert cp.byte_changing(feature)


def test_an_unparsable_module_has_no_digest_and_is_byte_changing(tmp_path, monkeypatch):
    (tmp_path / "hoist.py").write_text("def (:\n")
    monkeypatch.setattr(cp, "MODULE_DIR", str(tmp_path))
    cp.reset()
    assert cp._module_sha("hoist") is None and cp.byte_changing("hoist")
    cp.reset()
