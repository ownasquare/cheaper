"""pre_inject (layer 6): the shadow-only next-tool-call predictor.

What is pinned: the predictor against seeded fixtures with a KNOWN answer (never transcripts), the
injectability classes, the epoch invalidation, the outcome definitions, the break-even maths against the real
catalog by independent arithmetic, the kill switches, fail-closed behaviour, no prompt text emitted, and p95.
Accuracy on fixtures is a mechanics check, not a traffic figure.
"""

from __future__ import annotations

import json
import random

import pytest

import layer_kit as lk
import pre_inject as pi

MODEL = "claude-sonnet-5-5"
SENTINEL_PATH = "/zz-sentinel-dir/credentials-sentinel.txt"
SENTINEL_TEXT = "TOPSECRET-SENTINEL-BODY"
SHADOW = {"CHEAPER_LAYER_PRE_INJECT": "shadow"}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    if "pre_inject" not in lk.LAYERS:       # the registration commit makes this a no-op
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + ("pre_inject",))
    pi.COUNTERS.reset()
    pi.default().reset()


class Conv:
    """A Messages-API conversation built one tool turn at a time."""

    def __init__(self, **extra):
        self.msgs = [{"role": "user", "content": "start the task"}]
        self.extra, self.n = extra, 0

    def turn(self, *calls, err=False, texts=None):
        uses, results = [], []
        for j, (name, inp) in enumerate(calls):
            self.n += 1
            tid = f"toolu_{self.n}"
            uses.append({"type": "tool_use", "id": tid, "name": name, "input": inp})
            r = {"type": "tool_result", "tool_use_id": tid,
                 "content": texts[j] if texts else f"result {self.n}"}
            if err:
                r["is_error"] = True
            results.append(r)
        self.msgs.append({"role": "assistant", "content": uses})
        self.msgs.append({"role": "user", "content": results})
        return self

    def body(self, k=None):
        m = self.msgs if k is None else self.msgs[: 1 + 2 * k]
        return {"model": MODEL, "messages": [dict(x) for x in m], **self.extra}

    @property
    def turns(self):
        return (len(self.msgs) - 1) // 2


CYCLE = [("Read", {"file_path": "/p/a.py"}), ("Grep", {"pattern": "alpha"}), ("Glob", {"pattern": "*.md"})]


def cycle_conv(seed, n, q):
    """With probability q the next call is the cycle's successor; else a fresh, never-repeated read."""
    rng, c, pos, fresh = random.Random(seed), Conv(), 0, 0
    for _ in range(n):
        if rng.random() < q:
            c.turn(CYCLE[pos % 3])
            pos += 1
        else:
            fresh += 1
            c.turn(("Read", {"file_path": f"/p/noise{fresh}.py"}))
    return c


def derived_conv(seed, n, q, extra=None):
    """A Glob that names exactly one path, then (probability q) a Read of exactly that path."""
    rng, c = random.Random(seed), Conv()
    for i in range(n):
        path = f"/p/f{i}.py"
        c.turn(("Glob", {"pattern": f"g{i}"}), texts=[path + "\n"])
        inp = {"file_path": path if rng.random() < q else f"/p/other{i}.py"}
        inp.update(extra or {})
        c.turn(("Read", inp))
    return c


def run(conv):
    st, trials = pi.prequential(pi.call_log(conv.body()), max_turns=None)
    return st, trials, pi.summarize(trials)


def drive(conv, eng, env=SHADOW, upto=None, model=MODEL, **kw):
    """Call pre_forward on each growing prefix, as consecutive requests of one session would."""
    ctx = None
    for k in range(1, (upto or conv.turns) + 1):
        body = conv.body(k)
        out, ctx = eng.pre_forward(body, env=env, model=model, **kw)
        assert out is body                                  # shadow never changes the request
    return ctx


# ------------------------------------------------------------------ the predictor, known answers

def test_cycle_precision_tracks_the_generators_known_answer():
    _, _, s = run(cycle_conv(7, 900, 0.9))
    assert s["predictions"] > 300 and s["turns"] == 900     # non-empty companion: it did predict
    assert 0.85 <= s["precision_exact"] <= 0.95             # the generator's q is 0.9


def test_pure_noise_produces_no_prediction_at_all():
    _, _, s = run(cycle_conv(7, 900, 0.0))
    assert s["turns"] == 900 and s["predictions"] == 0


def test_a_weak_pattern_stays_below_the_threshold():
    _, _, weak = run(cycle_conv(7, 900, 0.4))
    _, _, strong = run(cycle_conv(7, 900, 0.9))
    assert weak["predictions"] < 0.25 * weak["turns"] < strong["predictions"]


def test_derived_rule_known_answer_and_the_exact_versus_target_gap():
    _, _, s = run(derived_conv(3, 400, 0.8))
    assert s["by_rule"]["derived"]["n"] > 250 and 0.74 <= s["precision_exact"] <= 0.86
    st, _, s2 = run(derived_conv(3, 400, 1.0, extra={"limit": 100}))
    acc = pi.rule_accuracy(st)["derived"]
    assert acc["trials"] == 400 and acc["target"] == 400 and acc["exact"] == 0
    assert s2["predictions"] == 0            # exact accuracy 0: it never clears THRESHOLD, nothing is claimed


def test_the_last_trial_scores_the_prediction_made_for_the_previous_request():
    turns = pi.call_log(cycle_conv(1, 30, 1.0).body())
    st_prev, _ = pi.prequential(turns[:-1])
    live_prev, _ = pi.live_prediction(st_prev)              # what the previous request would have predicted
    _, trials = pi.prequential(turns)
    assert live_prev is not None and trials[-1] is not None
    assert trials[-1].call.key == live_prev.call.key and trials[-1].exact


def test_the_pass_is_a_pure_function_of_the_body():
    turns = pi.call_log(cycle_conv(2, 120, 0.9).body())
    a, b = pi.prequential(turns), pi.prequential(turns)
    assert a[1] == b[1] and a[0].valid == b[0].valid and a[0].stats == b[0].stats


# ------------------------------------------------------ injectability and the epoch invalidation

def test_a_repeat_with_no_mutation_between_is_history():
    _, _, s = run(cycle_conv(1, 60, 1.0))
    assert s["predictions"] >= 40 and s["by_class"]["history"] == s["predictions"]
    assert s["injectable_exact"] == s["predictions"]


def test_a_read_after_an_edit_is_invalidated_never_history():
    c = Conv()
    for _ in range(12):
        c.turn(("Read", {"file_path": "/p/a.py"}))
        c.turn(("Edit", {"file_path": "/p/a.py", "old_string": "x", "new_string": "y"}))
    st, trials, s = run(c)
    assert pi.rule_accuracy(st)["reverify"]["exact"] >= 8            # the reverify rule itself, not only transition
    reads = [t for t in trials if t is not None and t.call.tool == "Read"]
    edits = [t for t in trials if t is not None and t.call.tool == "Edit"]
    assert len(reads) >= 8 and len(edits) >= 8                       # both kinds were predicted
    assert {t.klass for t in reads} == {"invalidated"}
    assert {t.klass for t in edits} == {"blocked_tool"}
    assert s["injectable_exact"] == 0


def test_one_mutating_call_invalidates_every_earlier_result():
    c = Conv().turn(("Read", {"file_path": "/p/a.py"})).turn(("Grep", {"pattern": "x"}))
    st, _ = pi.prequential(pi.call_log(c.body()))
    assert len(st.valid) == 2
    c.turn(("Bash", {"command": "ls"}))
    st, _ = pi.prequential(pi.call_log(c.body()))
    assert st.valid == {} and len(st.seen) == 3


def test_a_mixed_turn_holds_nothing():
    st, _ = pi.prequential(pi.call_log(Conv().turn(("Read", {"file_path": "/p/a.py"})).body()))
    assert len(st.valid) == 1                                        # the control: a pure read is held
    st, _ = pi.prequential(pi.call_log(
        Conv().turn(("Read", {"file_path": "/p/a.py"}), ("Bash", {"command": "ls"})).body()))
    assert st.valid == {} and len(st.seen) == 2


def test_an_error_result_is_never_held():
    c = Conv()
    for _ in range(14):                       # a rule needs 2 repeats, then 3 scored trials, before it speaks
        c.turn(("Read", {"file_path": "/p/a.py"}), err=True)
    st, trials, s = run(c)
    assert st.valid == {} and s["predictions"] >= 5
    assert {t.klass for t in trials if t is not None} == {"invalidated"}


def test_a_new_path_needs_execution_and_has_no_result_source():
    conv = derived_conv(3, 60, 1.0)
    _, _, s = run(conv)
    assert s["predictions"] > 30 and s["by_class"]["needs_execution"] == s["predictions"]
    eng = pi.PreInject()
    ctx = drive(conv, eng, upto=conv.turns - 1)                      # ends after a Glob turn
    assert ctx.plan.reason == "no_result_source" and ctx.plan.klass == "needs_execution"
    assert eng.shadow.rate("Read") is None       # a prediction no note could serve never fills the precision window


def test_derived_needs_exactly_one_named_path():
    two = Conv().turn(("Glob", {"pattern": "*.py"}), texts=["/p/a.py\n/p/b.py\n"])
    st, _ = pi.prequential(pi.call_log(two.body()))
    assert st._derived() is None                                     # two paths: no guess
    one = Conv().turn(("Glob", {"pattern": "*.py"}), texts=["/p/a.py\n"])
    st, _ = pi.prequential(pi.call_log(one.body()))
    assert st._derived() == pi.make_call("Read", {"file_path": "/p/a.py"})
    err = Conv().turn(("Glob", {"pattern": "*.py"}), err=True, texts=["/p/a.py\n"])
    st, _ = pi.prequential(pi.call_log(err.body()))
    assert st._derived() is None                                     # an error result names nothing


def test_a_prediction_of_a_non_allowlisted_tool_is_never_a_candidate():
    c = Conv()
    for _ in range(12):
        c.turn(("Bash", {"command": "npm test"}))
    ctx = drive(c, pi.PreInject())
    assert ctx.plan.reason == "tool_not_allowlisted" and ctx.plan.tool == "Bash"
    assert ctx.plan.action == "noop"


# ------------------------------------------------------------------------------------ the plan

def test_would_hint_only_after_the_precision_window_fills():
    eng, conv = pi.PreInject(), cycle_conv(1, 150, 1.0)
    early = drive(conv, eng, upto=10)
    assert early.plan.action == "noop" and early.plan.reason == "unproven"
    late = drive(conv, eng)
    assert late.plan.action == "would_hint" and late.plan.reason == "shadow"
    assert late.plan.precision == 1.0 and 0 < late.plan.p_star < 1


def test_on_is_the_same_as_shadow_and_never_edits():
    conv = cycle_conv(1, 150, 1.0)
    ctx = drive(conv, pi.PreInject(), env={"CHEAPER_LAYER_PRE_INJECT": "on"})
    assert ctx.plan.action == "noop" and ctx.plan.reason == "on_not_built"


def test_net_negative_and_auto_disabled_each_stand_down(monkeypatch):
    conv = cycle_conv(1, 150, 1.0)
    eng = pi.PreInject()
    assert drive(conv, eng).plan.action == "would_hint"                         # the control: it does hint
    with monkeypatch.context() as m:
        m.setattr(pi, "breakeven", lambda *a, **k: {"p_star": 2.0, "basis": "test"})   # an injection dearer than the call
        assert drive(conv, eng, upto=conv.turns).plan.reason == "net_negative"
    eng2 = pi.PreInject()
    drive(conv, eng2)
    eng2.on.disabled.update({"Read", "Grep", "Glob"})
    assert drive(conv, eng2).plan.reason == "auto_disabled"


def test_unpriced_model_is_reported_not_guessed():
    conv = cycle_conv(1, 150, 1.0)
    ctx = drive(conv, pi.PreInject(), model="no-such-model")
    assert ctx.plan.reason == "unpriced" and ctx.plan.p_star is None


def test_stand_down_reasons():
    cv = cycle_conv(1, 40, 1.0)
    for extra, reason in (({"thinking": {"type": "enabled", "budget_tokens": 1024}}, "thinking"),
                          ({"cache_control": {"type": "ephemeral"}}, "top_level_cache_control"),
                          ({"context_management": {"edits": []}}, "context_management")):
        c = cycle_conv(1, 40, 1.0)
        c.extra = extra
        _, ctx = pi.PreInject().pre_forward(c.body(), env=SHADOW, model=MODEL)
        assert ctx.plan.reason == reason, reason
    assert pi.PreInject().pre_forward(cv.body(), provider="openai", env=SHADOW)[1].plan.reason == "ineligible"
    plain = {"model": MODEL, "messages": [{"role": "user", "content": "hi"}]}
    assert pi.PreInject().pre_forward(plain, env=SHADOW)[1].plan.reason == "no_tool_history"


def test_a_turn_is_scored_once_however_often_the_request_repeats():
    eng, b = pi.PreInject(), cycle_conv(1, 40, 1.0).body()
    _, c1 = eng.pre_forward(b, env=SHADOW)
    _, c2 = eng.pre_forward(b, env=SHADOW)
    assert c1.counted and not c2.counted
    assert pi.COUNTERS.snapshot().get("scored.history.hit") == 1


# --------------------------------------------------------------- kill switches and fail-closed

def test_kill_switches():
    b, sink, eng = cycle_conv(1, 30, 1.0).body(), lk.MemorySink(), pi.PreInject()
    assert eng.pre_forward(b, env={}, sink=sink)[1] is None                      # default off
    assert eng.pre_forward(b, env={"CHEAPER_LAYER_PRE_INJECT": "maybe"}, sink=sink)[1] is None
    assert eng.pre_forward(b, env={**SHADOW, "CHEAPER_LAYERS_DISABLE": "1"}, sink=sink)[1] is None
    for v in ("pre_inject", "all", "x, pre_inject"):
        assert eng.pre_forward(b, headers={"x-cheaper-layers-off": v}, env=SHADOW, sink=sink)[1] is None
    assert sink.events == []                                                     # off emits nothing
    assert eng.pre_forward(b, headers={"x-cheaper-layers-off": "hoist"}, env=SHADOW, sink=sink)[1] is not None
    assert len(sink.events) == 1


_BAD = [None, {}, {"model": MODEL}, {"model": MODEL, "messages": None},
        {"model": MODEL, "messages": [None, 3, "x", {"role": "assistant", "content": [None, {"type": "tool_use"}]}]},
        {"model": MODEL, "messages": [
            {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": ["x"], "input": {"a": object()}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "a", "content": None}]}]}]


@pytest.mark.parametrize("bad", _BAD)
def test_garbage_never_raises_and_is_returned_unchanged(bad):
    out, _ = pi.PreInject().pre_forward(bad, env=SHADOW)
    assert out is bad


def test_a_fault_is_counted_and_the_body_is_untouched(monkeypatch):
    def boom(_b):
        raise RuntimeError("x")
    monkeypatch.setattr(pi, "call_log", boom)
    b = cycle_conv(1, 20, 1.0).body()
    out, ctx = pi.PreInject().pre_forward(b, env=SHADOW)
    assert out is b and ctx.plan.reason == "error:RuntimeError"


def test_a_pass_past_the_time_budget_is_a_no_op(monkeypatch):
    monkeypatch.setattr(pi, "BUDGET_MS", -1.0)
    b = cycle_conv(1, 80, 1.0).body()
    out, ctx = pi.PreInject().pre_forward(b, env=SHADOW)
    assert out is b and ctx.plan.reason == "budget_exceeded" and not ctx.counted


def test_no_prompt_text_reaches_an_event_or_a_row():
    c = Conv()
    for _ in range(12):
        c.turn(("Read", {"file_path": SENTINEL_PATH}), texts=[SENTINEL_TEXT])
    sink, rows, eng = lk.MemorySink(), [], pi.PreInject()
    for k in range(1, 13):
        eng.pre_forward(c.body(k), env=SHADOW, sink=sink, model=MODEL,
                        record_event=lambda layer, **kw: rows.append((layer, kw)))
    blob = json.dumps([e.to_dict() for e in sink.events] + rows, default=str).lower()
    assert len(sink.events) == 12 and rows                    # non-empty companions: it did emit and record
    assert "sentinel" not in blob and "credentials" not in blob
    assert all(r[0] == "pre_inject" and r[1]["tokens_avoided"] == 0 and r[1]["tokens_spent"] == 0
               and r[1]["basis"] == "shadow_estimate" for r in rows)
    live = pi.live_prediction(pi.prequential(pi.call_log(c.body()))[0])[0]
    assert SENTINEL_PATH not in repr(live)


def test_p95_is_under_the_spec_budget_on_a_two_hundred_turn_body():
    body, eng, ts = cycle_conv(5, 200, 0.9).body(), pi.PreInject(), []
    for _ in range(20):
        with lk.timed() as t:
            eng.pre_forward(body, env=SHADOW, model=MODEL)
        ts.append(t.ms)
    assert len(ts) == 20 and lk.p95(ts) < lk.LATENCY_BUDGET_MS


# ------------------------------------------------------------------------ the shared contract

def test_a_real_ledger_row_has_no_tokens_and_no_dollars(tmp_path):
    from metrics import Metrics
    m, conv, eng = Metrics(str(tmp_path / "metrics.db")), cycle_conv(1, 40, 1.0), pi.PreInject()
    for k in range(1, conv.turns + 1):
        eng.pre_forward(conv.body(k), env=SHADOW, model=MODEL, request_id=f"r{k}", session="s1",
                        record_event=m.record_layer_event)
    row = m.layer_summary()["layers"]["pre_inject"]
    assert row["events"] >= 20                                        # non-empty companion: rows were written
    assert row["tokens_avoided"] == 0 and row["tokens_spent"] == 0 and row["calls_avoided"] == 0
    assert row["dollars_avoided"] in (None, 0, 0.0) and row["events_unpriced"] == 0


def test_registered_as_a_wired_observer_the_admin_switch_accepts():
    import features
    assert "pre_inject" in lk.LAYERS
    f = features.BY_ID["pre_inject"]
    assert f.env == "CHEAPER_LAYER_PRE_INJECT" and f.default == "off" and f.states == features.MODES
    assert f.wired is True and f.live is True and f.tier is None
    import layer_catalog as lc
    assert "pre_inject" in lc.ADOPTED          # the generic stage runs it; no switch is flipped here (that would write the store)


def test_the_shared_contract_with_elide_and_tool_result_reuse():
    assert pi.ALLOWLIST == {"Read", "Glob", "Grep"}
    a = pi.call_key("Read", {"file_path": "/a", "limit": 5})
    assert a == pi.call_key("Read", {"limit": 5, "file_path": "/a"}) and a.startswith("Read:")
    assert a != pi.call_key("Read", {"file_path": "/a"}) and a != pi.call_key("Grep", {"file_path": "/a", "limit": 5})


# ------------------------------------------------------------------------------- the outcomes

def test_outcome_of_reads_only_the_next_turn():
    p = pi.make_call("Read", {"file_path": "/p/a.py"})
    same = pi.make_call("Read", {"file_path": "/p/a.py"})
    other_args = pi.make_call("Read", {"file_path": "/p/a.py", "offset": 50})
    other = pi.make_call("Grep", {"pattern": "x"})
    assert pi.outcome_of(p, [other, same]) == "redundant"
    assert pi.outcome_of(p, [other_args]) == "overridden"
    assert pi.outcome_of(p, [other]) == "absent" and pi.outcome_of(p, []) == "absent"


def test_on_tracker_latches_above_ten_percent_and_not_at_or_below():
    t = pi.OnTracker()
    for i in range(30):
        t.record("Read", "redundant" if i < 4 else "absent")
    assert "Read" in t.disabled
    for _ in range(60):
        t.record("Read", "absent")
    assert "Read" in t.disabled                                  # latched: a rolled window does not re-enable
    ok = pi.OnTracker()
    for i in range(30):
        ok.record("Read", "overridden" if i < 2 else "absent")
    assert not ok.disabled
    few = pi.OnTracker()
    for _ in range(10):
        few.record("Read", "redundant")
    assert not few.disabled                                      # under MIN_WINDOW: no verdict yet
    few.reset()
    assert not few.disabled


def test_avoided_rate_needs_both_groups_and_can_be_negative():
    assert pi.avoided_rate(pi.Group(10, 0), pi.Group(100, 70)) is None
    assert pi.avoided_rate(pi.Group(100, 20), pi.Group(100, 70)) == pytest.approx(0.5)
    assert pi.avoided_rate(pi.Group(100, 80), pi.Group(100, 70)) == pytest.approx(-0.1)


# ----------------------------------------------------------------------- the catalog arithmetic

def test_breakeven_with_a_fixed_rate_card():
    def cost(model, in_tok=0, out_tok=0, cache_read=0, cache_create_5m=0, **_):
        return None if model == "unknown" else in_tok * 1 + cache_read * 0.1 + cache_create_5m * 1.25 + out_tok * 5

    be = pi.breakeven("m", prefix_tokens=1000, result_tokens=200, note_tokens=40, out_tokens=100, cost_fn=cost)
    assert be["avoided_usd"] == pytest.approx(1000 * 0.1 + 200 * 1.25 + 100 * 5)
    assert be["injected_usd"] == pytest.approx(40) and be["p_star"] == pytest.approx(40 / 850)
    sh = pi.breakeven("m", prefix_tokens=1000, result_tokens=200, note_tokens=40, out_tokens=100,
                      shift_tokens=300, cost_fn=cost)
    assert sh["injected_usd"] == pytest.approx(40 + 300 * (1.25 - 0.1))
    assert pi.breakeven("unknown", prefix_tokens=1, result_tokens=1, cost_fn=cost)["p_star"] is None


def test_breakeven_matches_the_real_catalog_by_independent_arithmetic():
    import pricing
    for m in ("claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-4-5"):
        e = pricing.resolve_model(m)
        assert e is not None, m
        P, R, O, N = 50_000, 2_000, pi.OUT_TOKENS, pi.POINTER_TOKENS
        avoided = (P * e["cacheRead"] + R * e["cacheWrite"] + O * e["out"]) / 1e6
        injected = N * e["in"] / 1e6
        be = pi.breakeven(m, prefix_tokens=P, result_tokens=R)
        assert be["avoided_usd"] == pytest.approx(avoided) and be["injected_usd"] == pytest.approx(injected)
        assert be["p_star"] == pytest.approx(injected / avoided) and 0 < be["p_star"] < 0.05
        shifted = pi.breakeven(m, prefix_tokens=P, result_tokens=R, shift_tokens=R)
        assert shifted["p_star"] > 10 * be["p_star"]            # a top-level cache_control makes it far worse
