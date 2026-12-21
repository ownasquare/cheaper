"""prefetch: the predictor, the auto-disable, and above all the refusal to fire."""

import ast
import os

import pytest

import layer_kit as lk
import prefetch as pf
import task_class as tc

ON = {"CHEAPER_LAYER_PREFETCH": "on"}
SHADOW = {"CHEAPER_LAYER_PREFETCH": "shadow"}
KEYED = {**ON, pf.MANAGED_KEY_ENV: "managed-key-SECRET-9f3a"}

TEXT = {tc.SUMMARIZE: "Please summarize this", tc.EXPLAIN: "Explain how this works",
        tc.REVIEW: "Please review the change", tc.CODE_FIX: "Fix the crash",
        tc.CODE_GEN: "Write a function that parses dates"}


def req(cls):
    return {"model": "m", "messages": [{"role": "user", "content": TEXT[cls]}]}


def feed(model, session, seq):
    for c in seq:
        model.observe(session, c)


# ---- predictor -----------------------------------------------------------------------

def test_bigram_prediction_and_confidence():
    m = pf.TransitionModel()
    # after EXPLAIN: SUMMARIZE x4, REVIEW x1  -> 0.8
    for _ in range(4):
        feed(m, "a", [tc.EXPLAIN, tc.SUMMARIZE])
    feed(m, "a", [tc.EXPLAIN, tc.REVIEW])
    feed(m, "b", [tc.EXPLAIN])
    p = m.predict("b")
    assert p == pf.Prediction(tc.SUMMARIZE, 0.8, 5)


def test_a_bigram_seen_once_is_not_a_prediction():
    m = pf.TransitionModel()
    feed(m, "a", [tc.EXPLAIN, tc.SUMMARIZE, tc.EXPLAIN])
    assert m.predict("a") is None                 # support 1 < MIN_SUPPORT, though confidence is 1.0
    assert m.predict("a", min_support=1) == pf.Prediction(tc.SUMMARIZE, 1.0, 1)


def test_counts_are_global_but_history_is_per_session():
    m = pf.TransitionModel()
    for i in range(6):
        feed(m, f"s{i}", [tc.REVIEW, tc.EXPLAIN])
    feed(m, "new", [tc.REVIEW])
    assert m.predict("new").next_class == tc.EXPLAIN        # learned from other sessions
    assert m.predict("never-seen") is None


def test_default_and_unknown_classes_are_ignored():
    m = pf.TransitionModel()
    feed(m, "a", [tc.EXPLAIN, tc.DEFAULT, "nonsense", tc.SUMMARIZE])
    assert list(m._hist["a"]) == [tc.SUMMARIZE]  # order-1 history holds only the last real class
    assert m._counts[(tc.EXPLAIN,)][tc.SUMMARIZE] == 1      # default did not break adjacency


def test_order_two_needs_two_classes_of_history():
    m = pf.TransitionModel(order=2)
    for i in range(6):
        feed(m, f"s{i}", [tc.CODE_FIX, tc.EXPLAIN, tc.REVIEW])
    feed(m, "x", [tc.CODE_FIX])
    assert m.predict("x") is None
    feed(m, "x", [tc.EXPLAIN])
    assert m.predict("x").next_class == tc.REVIEW
    with pytest.raises(ValueError):
        pf.TransitionModel(order=3)


def test_session_table_is_bounded():
    m = pf.TransitionModel(max_sessions=10)
    for i in range(50):
        m.observe(f"s{i}", tc.EXPLAIN)
    assert len(m._hist) == 10


def test_ties_break_deterministically():
    m = pf.TransitionModel()
    for _ in range(3):
        feed(m, "a", [tc.EXPLAIN, tc.REVIEW])
        feed(m, "a", [tc.EXPLAIN, tc.SUMMARIZE])
    feed(m, "z", [tc.EXPLAIN])
    assert m.predict("z").next_class == tc.REVIEW           # alphabetical among equals


# ---- tracker -------------------------------------------------------------------------

def test_auto_disable_trips_above_seventy_percent_over_a_full_window():
    t = pf.PrefetchTracker()
    for i in range(49):
        t.record(False)
    assert t.disabled is False and t.n == 49                # window not full: never trips
    t.record(False)
    assert t.disabled is True and t.miss_rate == 1.0


def test_exactly_seventy_percent_does_not_trip_but_seventy_two_does():
    t = pf.PrefetchTracker()
    for i in range(50):
        t.record(i < 15)                                    # 35 misses = 70 %
    assert t.disabled is False and t.miss_rate == 0.7
    t2 = pf.PrefetchTracker()
    for i in range(50):
        t2.record(i < 14)                                   # 36 misses = 72 %
    assert t2.disabled is True


def test_disable_latches_even_after_hits_roll_the_window_over():
    t = pf.PrefetchTracker()
    for _ in range(50):
        t.record(False)
    assert t.disabled
    for _ in range(100):
        t.record(True)
    assert t.miss_rate == 0.0 and t.disabled is True
    t.reset()
    assert t.disabled is False and t.n == 0


def test_the_window_rolls_old_results_out():
    t = pf.PrefetchTracker()
    for _ in range(40):
        t.record(True)
    for _ in range(10):
        t.record(False)
    assert t.n == 50 and t.miss_rate == 0.2
    for _ in range(10):
        t.record(True)                  # drops 10 old HITS, so the 10 misses are still inside
    assert t.n == 50 and t.miss_rate == 0.2
    for _ in range(40):
        t.record(True)                  # now the 10 misses roll out too
    assert t.n == 50 and t.miss_rate == 0.0


def test_sunk_cost_is_per_session_and_unknown_spend_is_counted_not_guessed():
    t = pf.PrefetchTracker()
    t.record(False, "s1", 300)
    t.record(False, "s1", 200)
    t.record(False, "s2", None)
    assert t.sunk_tokens("s1") == 500 and t.sunk_tokens("s2") == 0 and t.sunk_unknown == 1


# ---- the plan and its guards ---------------------------------------------------------

def primed():
    """A Prefetcher whose model strongly predicts SUMMARIZE after EXPLAIN."""
    p = pf.Prefetcher()
    for i in range(8):
        feed(p.model, f"seed{i}", [tc.EXPLAIN, tc.SUMMARIZE])
    return p


def go(p, cls, session="s", env=ON, **kw):
    sink = lk.MemorySink()
    body = req(cls)
    out, ctx = p.pre_forward(body, session=session, sink=sink, env=env, **kw)
    assert out is body                                  # the layer never edits a request
    return ctx, sink


def test_off_by_default_does_nothing_at_all():
    p = primed()
    ctx, sink = go(p, tc.EXPLAIN, env={})
    assert ctx is None and sink.events == [] and p.tracker.n == 0
    assert "s" not in p.model._hist


def test_on_without_a_managed_key_is_a_noop_by_the_specs_own_rule():
    p = primed()
    ctx, sink = go(p, tc.EXPLAIN, env=ON)
    assert ctx.plan.action == "noop" and ctx.plan.reason == "no_managed_key"
    assert ctx.plan.predicted == tc.SUMMARIZE and ctx.plan.confidence == 1.0
    assert sink.events[0].action == "noop"


def test_it_fires_only_when_every_guard_passes():
    p = primed()
    ctx, sink = go(p, tc.EXPLAIN, env=KEYED)
    assert ctx.plan == pf.PrefetchPlan("fire", "ok", tc.SUMMARIZE, 1.0, 8,
                                       pf.SPECULATIVE_TIER, pf.SPECULATIVE_MAX_OUTPUT)
    assert sink.events[0].action == "fire" and sink.events[0].applied is False


def test_shadow_never_fires_even_with_a_key():
    p = primed()
    ctx, _ = go(p, tc.EXPLAIN, env={**SHADOW, pf.MANAGED_KEY_ENV: "k"})
    assert ctx.plan.action == "noop" and ctx.plan.reason == "shadow"


def test_a_blank_managed_key_counts_as_absent():
    assert pf.managed_key_present({pf.MANAGED_KEY_ENV: "   "}) is False
    assert pf.managed_key_present({}) is False


def test_each_guard_blocks_on_its_own():
    # below threshold
    p = pf.Prefetcher(threshold=0.9)
    for i in range(6):
        feed(p.model, f"a{i}", [tc.EXPLAIN, tc.SUMMARIZE])
    for i in range(3):
        feed(p.model, f"b{i}", [tc.EXPLAIN, tc.REVIEW])
    assert go(p, tc.EXPLAIN, env=KEYED)[0].plan.reason == "below_threshold"
    # critical predicted class
    q = pf.Prefetcher()
    for i in range(8):
        feed(q.model, f"c{i}", [tc.EXPLAIN, tc.CODE_FIX])
    assert go(q, tc.EXPLAIN, env=KEYED)[0].plan.reason == "critical_class"
    # no prediction yet
    assert go(pf.Prefetcher(), tc.EXPLAIN, env=KEYED)[0].plan.reason == "no_prediction"
    # auto-disabled
    r = primed()
    for _ in range(50):
        r.tracker.record(False)
    assert go(r, tc.EXPLAIN, env=KEYED)[0].plan.reason == "auto_disabled"
    # per-session sunk-cost budget
    s = primed()
    s.tracker.record(False, "s", pf.SESSION_SUNK_CAP)
    assert go(s, tc.EXPLAIN, env=KEYED)[0].plan.reason == "session_budget"


def test_kill_header_and_global_disable_turn_it_off_per_request():
    p = primed()
    assert go(p, tc.EXPLAIN, env=KEYED, headers={"x-cheaper-layers-off": "prefetch"})[0] is None
    assert go(p, tc.EXPLAIN, env={**KEYED, "CHEAPER_LAYERS_DISABLE": "1"})[0] is None
    assert go(p, tc.EXPLAIN, env={"CHEAPER_LAYER_PREFETCH": "maybe"})[0] is None


def test_ineligible_requests_are_noops_and_do_not_learn():
    p = primed()
    ctx, _ = go(p, tc.EXPLAIN, session="", env=KEYED)             # no session id
    assert ctx.plan.reason == "ineligible"
    ctx, _ = go(p, tc.EXPLAIN, env=KEYED, provider="openai")
    assert ctx.plan.reason == "ineligible"
    out, ctx = p.pre_forward({"nope": 1}, session="s", env=KEYED)
    assert ctx.plan.reason == "ineligible"
    assert "s" not in p.model._hist


def test_a_default_class_request_is_a_noop_and_does_not_resolve_a_prediction():
    p = primed()
    go(p, tc.EXPLAIN, env=ON)                                      # leaves a pending prediction
    out, ctx = p.pre_forward({"model": "m", "messages": [
        {"role": "user", "content": "Good morning"}]}, session="s", env=ON)
    assert ctx.plan.reason == "class_default" and p.tracker.n == 0


def test_shadow_scores_its_own_predictions_against_what_arrived_next():
    p = primed()
    go(p, tc.EXPLAIN, env=SHADOW)            # predicts SUMMARIZE
    go(p, tc.SUMMARIZE, env=SHADOW)          # hit
    go(p, tc.EXPLAIN, env=SHADOW)            # predicts SUMMARIZE again
    go(p, tc.REVIEW, env=SHADOW)             # miss
    assert p.tracker.n == 2 and p.tracker.miss_rate == 0.5


def test_a_plan_error_never_reaches_the_request(monkeypatch):
    p = primed()
    monkeypatch.setattr(pf.tc, "classify", lambda b: (_ for _ in ()).throw(RuntimeError("x")))
    ctx, sink = go(p, tc.EXPLAIN, env=KEYED)
    assert ctx.plan.reason == "error:RuntimeError"


# ---- credentials and the network -----------------------------------------------------

def _walk_text(*objs):
    return " ".join(repr(o) for o in objs)


def test_no_credential_is_ever_stored_or_emitted():
    p = primed()
    hdrs = {"authorization": "Bearer caller-token-SECRET-1", "x-api-key": "sk-caller-SECRET-2"}
    ctx, sink = go(p, tc.EXPLAIN, env=KEYED, headers=hdrs)
    blob = _walk_text(ctx, [e.to_dict() for e in sink.events], p.model._counts, p.model._hist,
                      p._pending, p.tracker.__dict__)
    for secret in ("caller-token-SECRET-1", "sk-caller-SECRET-2", "managed-key-SECRET-9f3a"):
        assert secret not in blob


def test_the_module_imports_no_network_client():
    src = open(pf.__file__, encoding="utf-8").read()
    mods = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            mods.add(node.module.split(".")[0])
    assert mods, "the import scan found nothing, so it proved nothing"
    assert not mods & {"httpx", "requests", "urllib", "http", "socket", "aiohttp", "asyncio",
                       "ssl", "subprocess", "app"}


def test_overhead_stays_far_inside_the_budget():
    p = primed()
    times = []
    for i in range(200):
        sink = lk.MemorySink()
        p.pre_forward(req(tc.EXPLAIN), session=f"s{i % 50}", sink=sink, env=KEYED)
        times.append(sink.events[0].overhead_ms)
    assert len(times) == 200 and lk.p95(times) < lk.LATENCY_BUDGET_MS / 4


def test_module_level_pre_forward_uses_a_shared_default():
    assert pf.default() is pf.default()
    out, ctx = pf.pre_forward(req(tc.EXPLAIN), session="mod", env={})
    assert ctx is None
