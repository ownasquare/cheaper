"""prefetch_elide: a usage-rate tracker over (tool, used) events. A pure library: no caller, no call, no store.

Every test builds its own tracker with a fixed salt, and passes the mode as an argument (the layer name is not in
`layer_kit.LAYERS`, so `layer_mode` would answer "off" for it). Known answers are worked by hand in the comments.
"""

import ast
import threading

import pytest

import layer_kit as lk
import prefetch_elide as pe


def tracker(**kw):
    return pe.UsageTracker(salt=b"test-salt", **kw)


def feed(t, session, tool, outcomes):
    for o in outcomes:
        t.record(session, tool, o)


# ---- the spec's two tests, the threshold, the evidence floor --------------------------

def test_a_low_usage_tool_is_skipped_and_a_high_usage_tool_is_still_fetched():
    t = tracker()
    feed(t, "s", "low", [False] * 10)
    feed(t, "s", "high", [True] * 9 + [False])
    assert t.advise("s", "low", mode="on").action == "skip"
    a = t.advise("s", "high", mode="on")
    assert (a.action, a.reason, a.rate, a.n) == ("fetch", "usage_ok", 0.9, 10)


def test_a_rate_exactly_at_the_threshold_is_fetched_one_tenth_under_is_skipped():
    t = tracker()
    feed(t, "s", "edge", [True] * 3 + [False] * 7)       # 3 of 10 = 0.3 = THRESHOLD
    feed(t, "s", "under", [True] * 2 + [False] * 8)      # 0.2
    assert t.advise("s", "edge", mode="on").action == "fetch"
    a = t.advise("s", "under", mode="on")
    assert (a.action, a.reason) == ("skip", "below_threshold")


def test_below_the_evidence_floor_there_is_no_opinion():
    t = tracker()
    feed(t, "s", "x", [False] * 4)                       # MIN_EVENTS is 5
    a = t.advise("s", "x", mode="on")
    assert (a.action, a.reason, a.n, a.rate) == ("fetch", "insufficient_evidence", 4, None)
    t.record("s", "x", False)
    assert t.advise("s", "x", mode="on").action == "skip"


def test_an_unknown_tool_is_fetched_and_advising_creates_no_state():
    t = tracker()
    a = t.advise("never", "never", mode="on")
    assert (a.action, a.reason, a.n) == ("fetch", "insufficient_evidence", 0)
    assert t.stats()["sessions"] == 0 and t.stats()["keys"] == 0


# ---- the override, the window, isolation, what counts as an outcome -------------------

def test_the_explicit_request_wins_at_zero_usage_and_leaves_no_trace():
    t = tracker()
    feed(t, "s", "x", [False] * 10)
    for _ in range(12):
        a = t.advise("s", "x", mode="on", explicit=True)
        assert (a.action, a.reason) == ("fetch", "explicit_request")
    # the probe clock did not move: the next four ordinary calls still skip
    assert [t.advise("s", "x", mode="on").action for _ in range(4)] == ["skip"] * 4


def test_the_window_forgets_in_both_directions():
    t = tracker()
    feed(t, "s", "x", [False] * 10)
    assert t.advise("s", "x", mode="on").action == "skip"
    feed(t, "s", "x", [True] * 4)                        # last ten: 6 unused + 4 used = 0.4
    assert t.advise("s", "x", mode="on").action == "fetch"
    feed(t, "s", "x", [False] * 10)                      # a good tool turns bad
    assert t.advise("s", "x", mode="on").action == "skip"


def test_sessions_and_tools_do_not_share_a_window():
    t = tracker()
    feed(t, "s1", "x", [False] * 10)
    feed(t, "s2", "x", [True] * 10)
    feed(t, "s1", "y", [True] * 10)
    assert t.advise("s1", "x", mode="on").action == "skip"
    assert t.advise("s2", "x", mode="on").action == "fetch"
    assert t.advise("s1", "y", mode="on").action == "fetch"


def test_an_empty_session_is_never_pooled():
    t = tracker()
    assert t.record("", "x", False) is False and t.record(None, "x", False) is False
    assert t.stats()["sessions"] == 0 and t.stats()["counts"]["record.ineligible"] == 2
    a = t.advise("", "x", mode="on")
    assert (a.action, a.reason) == ("fetch", "ineligible")


def test_an_unknown_outcome_is_dropped_never_read_as_unused():
    t = tracker()
    feed(t, "s", "x", [True] * 6)
    assert not any(t.record("s", "x", None) for _ in range(20))
    a = t.advise("s", "x", mode="on")
    assert (a.action, a.n, a.rate) == ("fetch", 6, 1.0)
    assert t.stats()["counts"]["record.unknown"] == 20


def test_only_a_real_bool_is_an_outcome():
    t = tracker()
    for bad in (0, 1, "yes", "used", 0.0, [], {}, object()):
        assert t.record("s", "x", bad) is False
    assert t.stats()["counts"]["record.rejected"] == 8 and t.stats()["keys"] == 0


# ---- modes, the probe, demand ---------------------------------------------------------

def test_off_does_no_work_and_keeps_no_state():
    t, sink = tracker(), lk.MemorySink()
    feed(t, "s", "x", [False] * 10)
    before = t.stats()
    for mode in ("off", None, "", "ON", "yes", 5, ["on"]):
        a = t.advise("s", "x", mode=mode, sink=sink)
        assert (a.action, a.reason) == ("fetch", "off")
    assert t.stats() == before and sink.events == []


def test_shadow_never_skips_but_says_what_on_would_do():
    t = tracker()
    feed(t, "s", "x", [False] * 10)
    a = t.advise("s", "x", mode="shadow")
    assert (a.action, a.reason, a.would_skip) == ("fetch", "below_threshold", True)
    assert t.advise("s", "x", mode="on").action == "skip"


def test_every_fifth_would_be_skip_is_a_probe():
    t = tracker()
    feed(t, "s", "x", [False] * 10)
    seq = [t.advise("s", "x", mode="on") for _ in range(10)]
    assert [a.action for a in seq] == (["skip"] * 4 + ["fetch"]) * 2
    assert [a.probe for a in seq] == ([False] * 4 + [True]) * 2
    assert [a.would_skip for a in seq] == ([True] * 4 + [False]) * 2


def test_a_tool_that_is_never_used_is_skipped_four_calls_in_five():
    t = tracker()
    feed(t, "s", "x", [False] * 10)
    acts = []
    for _ in range(100):
        a = t.advise("s", "x", mode="on")
        acts.append(a.action)
        if a.action == "fetch":
            t.record("s", "x", False)                    # the probe is a real fetch, and it goes unused
    assert acts.count("skip") == 80


def test_without_the_probe_a_skipped_tool_never_recovers_and_with_it_does():
    def run(probe_every):
        t = tracker(probe_every=probe_every)
        feed(t, "s", "x", [False] * 10)
        fetched = 0
        for _ in range(200):                             # from now on the model would use every result
            if t.advise("s", "x", mode="on").action == "fetch":
                fetched += 1
                t.record("s", "x", True)
        return fetched
    assert run(0) == 0                                   # starved: a skip yields no evidence
    assert run(5) == 188                                 # probes at calls 5, 10, 15 reach 3 of 10; then 185 more


def test_a_recorded_outcome_restarts_the_probe_clock():
    t = tracker()
    feed(t, "s", "x", [False] * 10)
    assert [t.advise("s", "x", mode="on").action for _ in range(3)] == ["skip"] * 3
    t.record("s", "x", False)
    assert [t.advise("s", "x", mode="on").action for _ in range(5)] == ["skip"] * 4 + ["fetch"]


def test_demand_after_a_live_skip_is_regret_and_counts_as_a_use():
    t = tracker()
    feed(t, "s", "x", [False] * 10)
    assert t.advise("s", "x", mode="on").action == "skip"
    assert t.record_demand("s", "x") is True
    a = t.advise("s", "x", mode="on")
    assert (a.n, a.rate) == (10, 0.1)                    # one use entered, one unused aged out
    assert t.stats()["counts"]["demand.regret"] == 1


def test_demand_with_no_live_skip_pending_is_unmatched():
    t = tracker()
    feed(t, "s", "x", [False] * 10)
    assert t.record_demand("s", "x") is False            # nothing was skipped
    t.advise("s", "x", mode="shadow")                    # shadow skips nothing
    assert t.record_demand("s", "x") is False
    assert t.record_demand("s", "never") is False
    c = t.stats()["counts"]
    assert c["demand.unmatched"] == 3 and "demand.regret" not in c


# ---- garbage and bounds ---------------------------------------------------------------

def test_garbage_never_raises():
    t = tracker()
    junk = [None, 0, 1.5, "", "x" * 10_000, b"b", [], {}, object(), float("nan")]
    for s in junk:
        for tool in junk:
            t.record(s, tool, True)
            t.record_demand(s, tool)
            for mode in ("on", "shadow", None):
                a = t.advise(s, tool, mode=mode, explicit=s, threshold=tool, result_tokens=tool, sink=object())
                assert a.action in ("fetch", "skip")
    bad = pe.UsageTracker(threshold="x", window=-3, min_events=None, probe_every=float("nan"),
                          max_sessions=0, max_tools=0, salt=5)
    assert (bad.threshold, bad.window, bad.probe_every) == (pe.THRESHOLD, pe.WINDOW, pe.PROBE_EVERY)
    assert (bad.max_sessions, bad.max_tools) == (1, 1)


def test_memory_is_bounded_and_the_least_recently_used_session_goes_first():
    t = tracker(max_sessions=4, max_tools=3)
    for i in range(10):
        for j in range(8):
            t.record(f"s{i}", f"tool{j}", False)
    st = t.stats()
    assert st["sessions"] == 4 and 0 < st["keys"] <= 4 * 3
    t = tracker(max_sessions=2, min_events=1)
    t.record("old", "x", False)
    t.record("mid", "x", False)
    t.record("old", "x", False)                          # touching old makes mid the oldest
    t.record("new", "x", False)
    assert t.advise("old", "x", mode="on").n == 2
    assert t.advise("mid", "x", mode="on").n == 0


# ---- privacy ----------------------------------------------------------------------------

def test_no_name_reaches_an_event_a_counter_or_a_repr():
    sink, t = lk.MemorySink(), tracker()
    S, T = "SENTINEL-SESSION-9f3a", "SENTINEL-TOOL-b71c"
    feed(t, S, T, [False] * 10)
    t.record_demand(S, T)
    a = t.advise(S, T, mode="on", result_tokens=1234, sink=sink)
    assert len(sink.events) == 1 and a.action == "skip"
    blobs = [repr(a), repr(t), repr(t.stats()), repr(sink.events), repr([e.to_dict() for e in sink.events])]
    assert not any("SENTINEL" in b for b in blobs)
    ev = sink.events[0].to_dict()
    assert len(a.tool_id) == 12 and ev["detail"]["tool"] == a.tool_id and ev["session"] == a.session_id


def test_digests_depend_on_the_salt_and_are_random_by_default():
    one = pe.UsageTracker(salt=b"a").advise("s", "t", mode="on")
    two = pe.UsageTracker(salt=b"b").advise("s", "t", mode="on")
    same = pe.UsageTracker(salt=b"a").advise("s", "t", mode="on")
    assert one.tool_id == same.tool_id and one.tool_id != two.tool_id and one.session_id != two.session_id
    assert pe.UsageTracker().advise("s", "t", mode="on").tool_id != one.tool_id


def test_a_failing_sink_does_not_reach_the_caller():
    class Boom:
        def record(self, ev):
            raise RuntimeError("sink down")
    assert tracker().advise("s", "x", mode="on", sink=Boom()).action == "fetch"


def test_a_shadow_event_claims_nothing():
    sink, t = lk.MemorySink(), tracker()
    feed(t, "s", "x", [False] * 10)
    feed(t, "s", "ok", [True] * 10)
    t.advise("s", "x", mode="shadow", result_tokens=900, sink=sink)
    t.advise("s", "ok", mode="shadow", result_tokens=900, sink=sink)
    skip, fetch = sink.events
    assert (skip.layer, skip.mode, skip.action, skip.applied, skip.reason) == \
        ("prefetch_elide", "shadow", "fetch", False, "below_threshold")
    assert skip.est_tokens_avoided is None and skip.est_basis is None and skip.observed is None
    assert skip.detail["would_skip"] is True and skip.detail["hyp_gross_tokens"] == 900
    assert skip.overhead_ms is not None
    assert fetch.detail["hyp_gross_tokens"] is None      # nothing hypothetical when nothing would be skipped


# ---- kill switches: the same three as layer_kit, pinned against a registered layer -------

def _case(name, var, headers, env):
    h = {k: v.replace("NAME", name) for k, v in headers.items()} if headers is not None else None
    return h, {(var if k == "V" else k): v for k, v in env.items()}


CASES = [
    (None, {}), (None, {"V": "shadow"}), ({}, {"V": "on"}), (None, {"V": " ON "}), (None, {"V": "typo"}),
    (None, {"V": "on", "CHEAPER_LAYERS_DISABLE": "1"}), (None, {"V": "on", "CHEAPER_LAYERS_DISABLE": "YES"}),
    (None, {"V": "on", "CHEAPER_LAYERS_DISABLE": "0"}),
    ({"x-cheaper-layers-off": "all"}, {"V": "on"}), ({"X-Cheaper-Layers-Off": "NAME"}, {"V": "on"}),
    ({"x-cheaper-layers-off": "hoist, NAME"}, {"V": "shadow"}), ({"x-cheaper-layers-off": "hoist"}, {"V": "on"}),
    ({"x-cheaper-layers-off": " , "}, {"V": "on"}),
]


def test_resolve_mode_matches_layer_kit_for_a_registered_layer():
    seen = set()
    for headers, env in CASES:
        h1, e1 = _case("prefetch", "CHEAPER_LAYER_PREFETCH", headers, env)
        h2, e2 = _case("prefetch_elide", "CHEAPER_LAYER_PREFETCH_ELIDE", headers, env)
        want = lk.layer_mode("prefetch", h1, e1)
        assert pe.resolve_mode(h2, e2) == want, (headers, env)
        seen.add(want)
    assert seen == {"off", "shadow", "on"}


def test_resolve_mode_reads_the_process_environment_by_default(monkeypatch):
    monkeypatch.delenv("CHEAPER_LAYERS_DISABLE", raising=False)
    monkeypatch.setenv("CHEAPER_LAYER_PREFETCH_ELIDE", "shadow")
    assert pe.resolve_mode() == "shadow"
    monkeypatch.setenv("CHEAPER_LAYERS_DISABLE", "1")
    assert pe.resolve_mode() == "off"


# ---- the break-even, and handing it in as the threshold ---------------------------------

def test_breakeven_known_answers():
    # W = 2000 * (1.25 + 0.1 * 10) = 4500; B = 0.1 * 20000 + 100 * 5 = 2500; p* = 4500 / 7000
    assert pe.breakeven_use_rate(2000, 20000, 10) == pytest.approx(4500 / 7000)
    assert pe.breakeven_use_rate(200, 20000, 10) == pytest.approx(450 / 2950)
    assert pe.breakeven_use_rate(0, 20000, 10) == 0.0
    assert pe.breakeven_use_rate(2000, 0, 10, out_tokens=0) == 1.0
    assert pe.breakeven_use_rate(0, 0, 0, out_tokens=0) is None
    for bad in (-1, None, "3", float("inf"), float("nan"), True):
        assert pe.breakeven_use_rate(bad, 1, 1) is None


def test_breakeven_grows_with_the_result_and_falls_with_the_prefix():
    r = [pe.breakeven_use_rate(n, 20000, 10) for n in (200, 2000, 20000)]
    assert r == sorted(r) and len(set(r)) == 3
    assert pe.breakeven_use_rate(2000, 90000, 10) < pe.breakeven_use_rate(2000, 20000, 10)


def test_the_caller_can_pass_the_break_even_as_the_threshold():
    t = tracker()
    feed(t, "s", "x", [True] * 5 + [False] * 5)          # a 0.5 usage rate
    big = pe.breakeven_use_rate(2000, 20000, 10)         # 0.643: a 2,000-token result needs more than 0.5
    small = pe.breakeven_use_rate(200, 20000, 10)        # 0.153: a 200-token result pays at 0.5
    assert t.advise("s", "x", mode="on", threshold=big).action == "skip"
    assert t.advise("s", "x", mode="on", threshold=small).action == "fetch"


# ---- it cannot make a call, it is fast, it is thread-safe -------------------------------

def test_the_module_cannot_make_a_call_and_imports_nothing_of_the_request_path():
    names = set()
    for n in ast.walk(ast.parse(open(pe.__file__, encoding="utf-8").read())):
        if isinstance(n, ast.Import):
            names |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            names.add((n.module or "").split(".")[0])
    assert {"layer_kit", "hashlib", "threading"} <= names
    assert names.isdisjoint({"httpx", "requests", "urllib", "http", "socket", "subprocess", "aiohttp",
                             "asyncio", "ssl", "smtplib", "prefetch", "app", "router", "metrics", "store",
                             "features", "more_layers"})


def test_p95_overhead_is_far_under_the_budget():
    t = tracker()
    for i in range(50):
        feed(t, f"s{i}", "x", [False] * 10)
    ms = []
    for i in range(2000):
        with lk.timed() as tm:
            t.advise(f"s{i % 50}", "x", mode="on")
        ms.append(tm.ms)
    assert len(ms) == 2000 and lk.p95(ms) < lk.LATENCY_BUDGET_MS / 10


def test_concurrent_use_keeps_exact_counts():
    t, errors = tracker(), []

    def work(i):
        try:
            for _ in range(500):
                t.record(f"s{i % 3}", "x", i % 2 == 0)
                t.advise(f"s{i % 3}", "x", mode="shadow")
        except Exception as exc:                         # pragma: no cover - the test fails on it
            errors.append(exc)
    threads = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    c = t.stats()["counts"]
    assert errors == [] and c["record.used"] == 4 * 500 and c["record.unused"] == 4 * 500


def test_a_fault_inside_the_tracker_never_reaches_the_caller():
    t = tracker()

    def boom(*a, **k):
        raise RuntimeError("down")
    t._slot = boom
    assert t.advise("s", "x", mode="on").reason == "error:RuntimeError"
    assert t.record("s", "x", True) is False and t.record_demand("s", "x") is False
    assert t.stats()["counts"]["error"] == 3
