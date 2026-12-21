"""parallelism_throttle, part 2: the in-flight observer, shadow and on, the controller entry point.

Part 1 is test_parallelism_throttle.py. Everything here pins that the layer observes and
advises and never delays, drops, edits or leaks.
"""

import ast
import json
import threading
import time

import pytest

import layer_kit as lk
import parallelism_throttle as pt

SHADOW = {"CHEAPER_LAYER_PARALLELISM_THROTTLE": "shadow"}
ON = {"CHEAPER_LAYER_PARALLELISM_THROTTLE": "on"}
BODY = {"model": "m", "messages": [{"role": "user", "content": "hello"}]}


@pytest.fixture(autouse=True)
def _layer_is_known(monkeypatch):
    if pt.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (pt.LAYER,))
    pt.tracker().reset()
    yield
    pt.tracker().reset()


def fire(mode_env, *, session="s1", sink=None, tr=None, **kw):
    sink = sink if sink is not None else lk.MemorySink()
    tr = tr if tr is not None else pt.InFlight()
    body, ctx = pt.pre_forward(BODY, session=session, sink=sink, env=mode_env, in_flight=tr, **kw)
    return body, ctx, sink, tr


# ---- the in-flight table -------------------------------------------------------------------

def test_in_flight_counts_enter_and_leave_per_session():
    tr = pt.InFlight()
    n1, t1 = tr.enter("a")
    n2, t2 = tr.enter("a")
    n3, t3 = tr.enter("b")
    assert (n1, n2, n3) == (1, 2, 1)
    assert (tr.count("a"), tr.count("b"), tr.sessions()) == (2, 1, 2)
    tr.leave(t1)
    assert tr.count("a") == 1
    tr.leave(t1)                       # idempotent
    tr.leave(None)                     # garbage is harmless
    tr.leave(("never-seen", 99))
    assert tr.count("a") == 1
    tr.leave(t2)
    assert (tr.count("a"), tr.sessions()) == (0, 1)
    assert tr.peak("a") == 2 and tr.peak("b") == 1
    tr.leave(t3)
    assert tr.sessions() == 0          # a session with nothing in flight is deleted


def test_the_anonymous_session_is_one_bucket():
    tr = pt.InFlight()
    assert tr.enter("")[0] == 1 and tr.enter("")[0] == 2


def test_an_entry_that_never_completed_goes_stale_and_stops_counting():
    now = [1000.0]
    tr = pt.InFlight(stale_s=60.0, clock=lambda: now[0])
    tr.enter("s")                      # a call whose on_complete never fires
    now[0] += 59.0
    assert tr.enter("s")[0] == 2       # still within the window
    now[0] += 61.0
    n, _ = tr.enter("s")               # both earlier entries are now older than 60 s
    assert n == 1 and tr.stale_dropped == 2


def test_the_tables_are_bounded():
    tr = pt.InFlight(max_sessions=10, max_per_session=3)
    for i in range(50):
        tr.enter(f"s{i}")
    assert tr.sessions() == 10 and tr.sessions_evicted == 40
    for _ in range(20):
        tr.enter("one")
    assert tr.count("one") == 3 and tr.overflow_dropped == 17
    assert len(tr._peak) <= 10


def test_the_table_is_thread_safe():
    tr = pt.InFlight()

    def work():
        for _ in range(200):
            _n, tok = tr.enter("shared")
            tr.leave(tok)

    threads = [threading.Thread(target=work) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert tr.entered == 1600 and tr.count("shared") == 0 and tr.sessions() == 0
    assert 1 <= tr.peak("shared") <= 8


# ---- shadow and on: observe, never act -----------------------------------------------------

def test_off_by_default_touches_nothing():
    sink, tr = lk.MemorySink(), pt.InFlight()
    body, ctx = pt.pre_forward(BODY, session="s", sink=sink, env={}, in_flight=tr)
    assert body is BODY and ctx is None and sink.events == [] and tr.entered == 0


def test_shadow_records_the_call_number_and_changes_nothing():
    sink, tr = lk.MemorySink(), pt.InFlight()
    b1, _c1, _, _ = fire(SHADOW, sink=sink, tr=tr)
    b2, _c2, _, _ = fire(SHADOW, sink=sink, tr=tr)
    assert b1 is BODY and b2 is BODY
    assert [e.action for e in sink.events] == ["observe", "parallel"]
    assert [e.detail["in_flight"] for e in sink.events] == [1, 2]
    assert all(e.applied is False and e.mode == "shadow" and e.est_tokens_avoided is None
               for e in sink.events)


def test_shadow_says_which_call_it_would_have_held_back_and_still_does_not_hold_it():
    sink, tr = lk.MemorySink(), pt.InFlight()
    for _ in range(3):
        fire(SHADOW, sink=sink, tr=tr, remaining=100, total=1000)          # 10% left
    assert [e.action for e in sink.events] == ["observe", "would_throttle", "would_throttle"]
    last = sink.events[-1]
    assert last.detail["advised"] == 1 and last.detail["base"] == 4 and last.detail["in_flight"] == 3
    assert last.detail["remaining_frac"] == 0.1 and last.detail["budget_from"] == "arg"
    assert last.reason == "lowered" and tr.count("s1") == 3                # all three are in flight


def test_with_a_high_budget_the_same_traffic_is_all_within_the_advised_width():
    sink, tr = lk.MemorySink(), pt.InFlight()
    for _ in range(4):
        fire(SHADOW, sink=sink, tr=tr, remaining=900, total=1000)
    assert [e.action for e in sink.events] == ["observe", "parallel", "parallel", "parallel"]
    assert {e.reason for e in sink.events} == {"held"}
    fire(SHADOW, sink=sink, tr=tr, remaining=900, total=1000)              # a fifth exceeds the base
    assert sink.events[-1].action == "would_throttle"


def test_an_unknown_budget_is_recorded_as_unknown_and_advises_the_base():
    _b, _c, sink, _t = fire(SHADOW)
    e = sink.events[0]
    assert e.reason == "budget_unknown" and e.detail["advised"] == 4
    assert e.detail["remaining_frac"] is None and e.detail["budget_from"] is None


def test_the_user_budget_in_headers_drives_the_observer():
    h = {pt.BUDGET_HEADER: "1000", pt.REMAINING_HEADER: "100"}
    _b, _c, sink, _t = fire(SHADOW, headers=h)
    assert sink.events[0].detail["advised"] == 1 and sink.events[0].detail["budget_from"] == "header"


def test_a_completed_call_frees_its_slot():
    sink, tr = lk.MemorySink(), pt.InFlight()
    _b, c1, _, _ = fire(SHADOW, sink=sink, tr=tr)
    pt.post_usage(c1, {"status": 200})
    pt.post_usage(c1)                  # twice is harmless
    pt.post_usage(None)
    pt.post_usage(object())
    fire(SHADOW, sink=sink, tr=tr)
    assert [e.action for e in sink.events] == ["observe", "observe"]
    assert tr.count("s1") == 1


def test_sessions_do_not_share_a_count_and_the_anonymous_one_is_flagged():
    sink, tr = lk.MemorySink(), pt.InFlight()
    for s in ("a", "b", ""):
        fire(SHADOW, session=s, sink=sink, tr=tr)
    assert [e.detail["in_flight"] for e in sink.events] == [1, 1, 1]
    assert [e.detail["session_known"] for e in sink.events] == [True, True, False]


def test_on_observes_exactly_like_shadow():
    s_sink, o_sink = lk.MemorySink(), lk.MemorySink()
    s_tr, o_tr = pt.InFlight(), pt.InFlight()
    for _ in range(3):
        fire(SHADOW, sink=s_sink, tr=s_tr, remaining=100, total=1000)
        fire(ON, sink=o_sink, tr=o_tr, remaining=100, total=1000)
    assert [e.action for e in s_sink.events] == [e.action for e in o_sink.events]
    assert all(e.applied is False and e.mode == "on" for e in o_sink.events)


def test_it_never_sleeps_and_never_edits_the_request(monkeypatch):
    def no_sleep(*_a, **_k):
        raise AssertionError("an advisory layer must never sleep")
    monkeypatch.setattr(time, "sleep", no_sleep)
    headers = {"x-api-key": "sk-ant-SECRET-1", pt.BUDGET_HEADER: "1000"}
    before = json.dumps(BODY, sort_keys=True), dict(headers)
    for _ in range(5):
        body, _c, _s, _t = fire(ON, headers=headers, remaining=50, total=1000)
    assert body is BODY and (json.dumps(BODY, sort_keys=True), dict(headers)) == before


def test_the_module_imports_no_network_client_and_has_no_sleep_call():
    tree = ast.parse(open(pt.__file__, encoding="utf-8").read())
    imported = {n.names[0].name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import)}
    imported |= {n.module.split(".")[0] for n in ast.walk(tree)
                 if isinstance(n, ast.ImportFrom) and n.module}
    assert imported and imported.isdisjoint(
        {"httpx", "requests", "aiohttp", "urllib", "socket", "http", "asyncio", "subprocess"})
    calls = {getattr(n.func, "attr", getattr(n.func, "id", "")) for n in ast.walk(tree)
             if isinstance(n, ast.Call)}
    assert calls and "sleep" not in calls and "create_task" not in calls


def test_no_credential_or_prompt_text_reaches_an_event():
    secret = "sk-ant-api03-TOPSECRET-77"
    body = {"model": "m", "messages": [{"role": "user", "content": "PROMPT-TEXT-9f3a " + secret}]}
    sink, tr = lk.MemorySink(), pt.InFlight()
    headers = {"x-api-key": secret, "authorization": "Bearer " + secret,
               pt.REMAINING_HEADER: "10", pt.BUDGET_HEADER: "1000"}
    for _ in range(2):
        pt.pre_forward(body, session="sess-1", sink=sink, env=SHADOW, headers=headers, in_flight=tr)
    assert len(sink.events) == 2
    blob = json.dumps([e.to_dict() for e in sink.events])
    assert secret not in blob and "PROMPT-TEXT-9f3a" not in blob and "Bearer" not in blob
    assert set(sink.events[0].detail) == {"advised", "base", "overridden", "session_known",
                                          "remaining_frac", "budget_from", "in_flight"}


def test_the_kill_switches_beat_the_mode():
    assert fire(ON, headers={"x-cheaper-layers-off": "parallelism_throttle"})[1] is None
    assert fire({**ON, "CHEAPER_LAYERS_DISABLE": "1"})[1] is None
    assert fire({"CHEAPER_LAYER_PARALLELISM_THROTTLE": "bogus"})[1] is None
    assert fire(ON)[1] is not None                       # positive control: the same call, no kill


def test_a_non_anthropic_provider_is_not_observed():
    _b, ctx = pt.pre_forward(BODY, provider="openai", session="s", env=ON, in_flight=pt.InFlight())
    assert ctx is None


def test_a_fault_in_the_tracker_never_reaches_the_request_and_is_counted():
    class Broken(pt.InFlight):
        def enter(self, session):
            raise RuntimeError("boom")
    sink = lk.MemorySink()
    body, ctx = pt.pre_forward(BODY, session="s", sink=sink, env=SHADOW, in_flight=Broken())
    assert body is BODY and ctx is None
    assert [e.action for e in sink.events] == ["skip:error"] and sink.events[0].reason == "RuntimeError"


def test_a_fault_after_the_slot_was_taken_still_hands_back_the_ctx_to_release(monkeypatch):
    tr = pt.InFlight()

    def boom(*_a, **_k):
        raise ValueError("x")
    monkeypatch.setattr(pt, "_detail", boom)
    body, ctx = pt.pre_forward(BODY, session="s", sink=lk.MemorySink(), env=SHADOW, in_flight=tr)
    assert body is BODY and ctx is not None and tr.count("s") == 1
    pt.post_usage(ctx)
    assert tr.count("s") == 0


def test_a_failing_sink_is_swallowed():
    class Bad:
        def record(self, ev):
            raise OSError("disk")
    _b, ctx, _s, _t = fire(SHADOW, sink=Bad())
    assert ctx is not None


# ---- the controller entry point ------------------------------------------------------------

def test_advised_concurrency_is_silent_and_untouched_when_off():
    sink = lk.MemorySink()
    assert pt.advised_concurrency(4, sink=sink, env={}, remaining=1, total=1000) == 4
    assert sink.events == []


def test_advised_concurrency_in_shadow_reports_the_width_and_returns_the_base():
    sink = lk.MemorySink()
    assert pt.advised_concurrency(4, sink=sink, env=SHADOW, remaining=100, total=1000) == 4
    e = sink.events[0]
    assert (e.action, e.applied, e.detail["advised"], e.detail["base"]) == ("advise", False, 1, 4)


def test_advised_concurrency_in_on_returns_the_advice():
    sink = lk.MemorySink()
    assert pt.advised_concurrency(4, sink=sink, env=ON, remaining=100, total=1000) == 1
    assert sink.events[0].applied is True
    sink2 = lk.MemorySink()
    assert pt.advised_concurrency(4, sink=sink2, env=ON, remaining=900, total=1000) == 4
    assert sink2.events[0].applied is False              # nothing changed, so nothing applied


def test_advised_concurrency_honours_the_floor_and_the_override_header():
    assert pt.advised_concurrency(4, env=ON, remaining=0, total=1000) == 1
    assert pt.advised_concurrency(4, env=ON, remaining=0, total=1000, floor=2) == 2
    assert pt.advised_concurrency(4, env=ON, remaining=0, total=1000,
                                  headers={pt.WIDTH_HEADER: "3"}) == 3
    assert pt.advised_concurrency(4, env=SHADOW, headers={pt.WIDTH_HEADER: "3"}) == 4   # shadow never applies


def test_advised_concurrency_with_no_budget_returns_the_base_even_when_on():
    assert pt.advised_concurrency(4, env=ON) == 4
    assert pt.advised_concurrency(None, env=ON) == 4
    assert pt.advised_concurrency(6, env={**ON, pt.BASE_ENV: "9"}) == 6


def test_advised_concurrency_never_raises():
    class Hostile(dict):
        def get(self, *a, **k):
            raise RuntimeError("env exploded")
    assert pt.advised_concurrency(4, env=Hostile(ON)) == 4
    assert pt.advised_concurrency("garbage", env=ON) == 4


# ---- latency (spec section 8: p95 under 200 ms on the critical path) -----------------------

def test_the_observer_costs_far_less_than_the_latency_budget_even_when_full():
    tr = pt.InFlight()
    for i in range(pt.MAX_SESSIONS):                       # the session table is full
        for _ in range(pt.MAX_PER_SESSION):                # and so is each session's entry table
            tr.enter(f"s{i}")
    big = {"model": "m", "messages": [{"role": "user", "content": "x" * 2_000_000}]}
    times = []
    for _ in range(9):
        t0 = time.perf_counter()
        for i in range(50):
            _b, ctx = pt.pre_forward(big, session=f"s{i}", env=SHADOW, in_flight=tr,
                                     remaining=100, total=1000)
            pt.post_usage(ctx)
        times.append((time.perf_counter() - t0) * 1000.0 / 50)
    assert len(times) == 9 and lk.p95(times) < lk.LATENCY_BUDGET_MS
    assert lk.p95(times) < 5.0, "a call on a full table should take microseconds, not milliseconds"
