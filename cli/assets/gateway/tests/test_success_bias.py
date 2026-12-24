"""Known-answer tests for `success_bias.py`: the statistics, the labels, the replay, the guards.

Every expected number is derived by hand in the comment beside it (the Wilson interval for 45 of 50
is a textbook value), not copied from the module's output. Each guard has a test that goes red when
the guard line is removed (`scripts/success_bias_mutants.py` runs that check).
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import success_bias as sb  # noqa: E402

KEY = ("anthropic", "explain", "cheap-m", "dear-m")


# ---------------------------------------------------------------------------- statistics

def test_wilson_matches_the_textbook_value_for_45_of_50():
    lo, hi = sb.wilson(45, 50, 1.96)
    assert (round(lo, 3), round(hi, 3)) == (0.786, 0.957)      # standard Wilson 95 % for 0.9, n=50


def test_wilson_with_no_data_says_nothing():
    assert sb.wilson(0, 0, 1.96) == (0.0, 1.0)


def test_newcombe_difference_for_equal_rates_is_symmetric_and_wide_at_n50():
    d, lo, hi = sb.newcombe_diff(45, 50, 45, 50, 1.96)
    # sqrt(0.1136^2 + 0.0565^2) = 0.1269: the owner's "within 3 %" is far inside this interval.
    assert d == 0.0 and round(hi, 3) == 0.127 and round(lo, 3) == -0.127
    assert hi > 4 * 0.03


def test_newcombe_with_an_empty_arm_is_uninformative():
    assert sb.newcombe_diff(0, 0, 5, 10, 1.96) == (0.0, -1.0, 1.0)


def test_newcombe_orientation_cheap_better_gives_positive_difference():
    d, lo, hi = sb.newcombe_diff(95, 100, 85, 100, 1.96)
    assert d == pytest.approx(0.10) and lo < d < hi


# --------------------------------------------------------------------- the literal trigger

def test_spec_trigger_fires_at_step_99_for_identical_streams():
    # Rolling-50 comparison starts at step 50 and must then hold 50 steps in a row: 50 + 49.
    assert sb.spec_trigger([1] * 200, [1] * 200) == 99


def test_spec_trigger_never_fires_when_the_cheap_tier_always_fails():
    assert sb.spec_trigger([0] * 300, [1] * 300) is None


def test_spec_trigger_one_sided_accepts_a_better_cheap_tier_two_sided_does_not():
    cheap, dear = [1] * 300, [1, 0] * 150                       # cheap 100 %, dear 50 %
    assert sb.spec_trigger(cheap, dear) == 99
    assert sb.spec_trigger(cheap, dear, two_sided=True) is None


# ------------------------------------------------------------------------------- the arms

def test_arm_label_round_trips_and_foreign_labels_parse_to_none():
    assert sb.parse_arm(sb.arm_label("bias", "h", "s")) == ("bias", "h", "s")
    assert sb.parse_arm(sb.arm_label("ctrl", "h", "s")) == ("ctrl", "h", "s")
    for bad in (None, "", "x", "bias:", "bias:a", "other:a>b", "bias:a>b>c", "bias:a:b>c",
                ":a>b", "bias:>b", "bias:a>", 7):
        assert sb.parse_arm(bad) is None, bad


def test_unit_is_deterministic_in_range_and_uniform_enough():
    assert sb.unit("c1", "cell") == sb.unit("c1", "cell")
    assert sb.unit("c1", "cell") != sb.unit("c1", "other")
    draws = [sb.unit(f"conv-{i}", "cell") for i in range(20000)]
    assert all(0.0 <= u < 1.0 for u in draws)
    assert abs(sum(u < 0.5 for u in draws) / len(draws) - 0.5) < 0.02
    assert abs(sum(u < 0.05 for u in draws) / len(draws) - 0.05) < 0.01


# ---------------------------------------------------------------------------- the outcome

@pytest.mark.parametrize("sim,status,tau,want", [
    (0.5, 200, 0.8, True),          # dissimilar next turn: moved on
    (0.8, 200, 0.8, False),         # at tau counts as a re-ask (>=)
    (0.95, 200, 0.8, False),
    (None, 200, 0.8, None),         # no next turn: censored, NEVER a success
    (None, None, 0.8, None),
    (0.1, 500, 0.8, False),         # a non-2xx turn failed whatever followed
    (None, 429, 0.8, False),
    (0.1, 200, None, None),         # no validated tau: no label at all
    (float("nan"), 200, 0.8, None),
    ("junk", 200, 0.8, None),
])
def test_outcome_labels(sim, status, tau, want):
    assert sb.outcome(sim, status, tau) is want


def _row(i, arm, ok, conv=None, model=None, ts=None, key=KEY):
    kind, cheap, base = sb.parse_arm(arm)
    return {"id": i, "ts": float(i if ts is None else ts), "conv": conv or f"c{i}",
            "family": key[0], "task_class": key[1], "model": model or (cheap if kind == "bias" else base),
            "sim_next": 0.1 if ok else 0.9, "status": 200, "arm": arm}


BIAS, CTRL = sb.arm_label("bias", "cheap-m", "dear-m"), sb.arm_label("ctrl", "cheap-m", "dear-m")


def test_to_obs_keeps_only_labelled_rows_whose_model_matches_the_arm():
    good = sb.to_obs(_row(1, BIAS, True), 0.8)
    assert good and good.kind == "bias" and good.success and good.key == KEY
    assert sb.to_obs({**_row(1, BIAS, True), "arm": None}, 0.8) is None        # observational row
    assert sb.to_obs({**_row(1, BIAS, True), "arm": "bias:bogus"}, 0.8) is None
    assert sb.to_obs(_row(1, BIAS, True, model="dear-m"), 0.8) is None         # served another model
    assert sb.to_obs({**_row(1, BIAS, True), "sim_next": None}, 0.8) is None   # censored
    assert sb.to_obs(_row(1, BIAS, True), None) is None                        # no validated tau


def test_dedupe_keeps_the_first_labelled_turn_per_conversation_and_arm():
    rows = [_row(1, BIAS, True, conv="A", ts=10), _row(2, BIAS, False, conv="A", ts=20),
            _row(3, BIAS, True, conv="B", ts=30), _row(4, CTRL, True, conv="A", ts=40)]
    out = sb.dedupe(sb.to_obs(r, 0.8) for r in rows)
    assert [(o.conv, o.kind, o.success) for o in out] == [
        ("A", "bias", True), ("B", "bias", True), ("A", "ctrl", True)]


# --------------------------------------------------------------------------------- replay

# A comfortable margin and a short horizon so a few hundred rows move the state; the shipped
# defaults need about a thousand per arm (see the simulation) and are pinned separately below.
FAST = sb.Params(margin=0.10, window=50, z=1.645, min_n=50, horizon=200, step=0.10, decay=0.05,
                 cap=0.50, tau=0.8)


def stream(n, cheap, dear, base=0):
    """`n` interleaved bias/ctrl rows, each its own conversation. `cheap`/`dear` are
    (successes, out_of): success iff i % out_of < successes, so the rate is exact."""
    rows = []
    for i in range(n):
        j = base + i
        rows.append(_row(2 * j, BIAS, (i % cheap[1]) < cheap[0]))
        rows.append(_row(2 * j + 1, CTRL, (i % dear[1]) < dear[0]))
    return rows


def verdicts(rows, params):
    obs = sb.dedupe(o for o in (sb.to_obs(r, params.tau) for r in rows) if o)
    return [lk.verdict for lk in sb.fold_cell(obs, KEY, params)[2]]


def test_at_the_owners_fifty_the_shipped_rule_cannot_say_anything_useful():
    # 95 % vs 95 % at n=50 PER ARM: the 99.5 % one-sided bound is about -0.17, nowhere near -0.03.
    # A look fires on the 50th cheaper-arm row, so the control's 50 rows have to be in first.
    p = sb.Params(tau=0.8)
    ctrl = [_row(i, CTRL, (i % 20) < 19) for i in range(50)]
    bias = [_row(50 + i, BIAS, (i % 20) < 19) for i in range(50)]
    assert verdicts(ctrl + bias, p) == ["inconclusive"]
    # Interleaved, the 50th cheaper row arrives beside only 49 control rows: the look is refused, not decided.
    assert verdicts(stream(50, (19, 20), (19, 20)), p) == ["insufficient"]


def test_shipped_defaults_need_about_a_thousand_per_arm_at_equal_rates():
    p = sb.Params(tau=0.8)
    v = verdicts(stream(1000, (19, 20), (19, 20)), p)            # 95 % each, a look per 50
    assert v[9] == "inconclusive"        # n=500: bound is about -0.037, still outside -0.03
    assert v[-1] == "pass"               # n=1000: about -0.026
    assert "pass" not in v[:10]


def test_bias_steps_up_one_step_per_passing_look_and_never_past_the_cap():
    st, changes, _ = sb.fold_cell(
        sb.dedupe(sb.to_obs(r, 0.8) for r in stream(600, (19, 20), (19, 20))), KEY, FAST)
    assert [round(c.new, 2) for c in changes] == [0.1, 0.2, 0.3, 0.4, 0.5]
    assert st.bias == 0.5 and st.bias <= FAST.cap and st.last_pass_ts is not None


def test_a_cheap_tier_that_gets_worse_is_reset_to_zero_not_decayed():
    good = stream(400, (19, 20), (19, 20))
    bad = stream(400, (3, 5), (19, 20), base=400)               # cheap falls to 60 %, dear stays 95 %
    obs = sb.dedupe(sb.to_obs(r, 0.8) for r in good + bad)
    st, changes, looks = sb.fold_cell(obs, KEY, FAST)
    assert max(c.new for c in changes) > 0.0 and st.bias == 0.0
    assert changes[-1].look.verdict == "diverged" and changes[-1].new == 0.0


def test_an_inconclusive_look_decays_the_bias_by_the_decay_step():
    good = stream(300, (19, 20), (19, 20))
    murky = stream(300, (17, 20), (19, 20), base=300)           # 85 % vs 95 %: diff -0.10, upper > -0.10
    obs = sb.dedupe(sb.to_obs(r, 0.8) for r in good + murky)
    _, changes, _ = sb.fold_cell(obs, KEY, FAST)
    drops = [round(a.new - a.old, 2) for a in changes if a.look.verdict == "inconclusive"]
    assert drops and all(d == -0.05 for d in drops)


def test_too_little_evidence_changes_nothing():
    p = sb.Params(**{**FAST.__dict__, "min_n": 500})
    st, changes, looks = sb.fold_cell(
        sb.dedupe(sb.to_obs(r, 0.8) for r in stream(150, (19, 20), (19, 20))), KEY, p)
    assert [lk.verdict for lk in looks] == ["insufficient"] * 3
    assert st.bias == 0.0 and changes == []


def test_old_evidence_ages_out_of_the_horizon():
    # 400 perfect cheap outcomes then 200 failures: with horizon 200 only the failures remain.
    rows = stream(400, (1, 1), (1, 1)) + stream(200, (0, 1), (1, 1), base=400)
    assert verdicts(rows, FAST)[-1] == "diverged"
    # The verdict alone stays "diverged" without trimming (400 of 600 is still far behind), so read the window.
    obs = sb.dedupe(sb.to_obs(r, 0.8) for r in rows)
    last = sb.fold_cell(obs, KEY, FAST)[2][-1]
    assert (last.n_cheap, last.p_cheap) == (FAST.horizon, 0.0)


def test_effective_bias_is_zero_once_no_look_has_passed_for_stale_days():
    st = sb.State()
    st.cells[KEY] = sb.CellState(bias=0.4, last_pass_ts=1000.0)
    day = 86400.0
    assert st.effective(KEY, 1000.0 + 13 * day, FAST) == 0.4
    assert st.effective(KEY, 1000.0 + 15 * day, FAST) == 0.0
    assert st.effective(("x", "y", "z", "w"), 1000.0, FAST) == 0.0
    st.cells[KEY] = sb.CellState(bias=0.9, last_pass_ts=1000.0)
    assert st.effective(KEY, 1000.0, FAST) == FAST.cap          # never above the cap


def test_without_a_validated_tau_the_state_is_empty_even_if_every_label_were_positive(monkeypatch):
    monkeypatch.setattr(sb, "outcome", lambda *a, **k: True)
    st = sb.replay(stream(600, (19, 20), (19, 20)), sb.Params(**{**FAST.__dict__, "tau": None}))
    assert st.cells == {} and st.changes == [] and st.n_obs == 0 and st.n_rows == 1200


def test_unlabelled_rows_are_never_evidence():
    rows = [{**r, "arm": None} for r in stream(600, (19, 20), (19, 20))]
    st = sb.replay(rows, FAST)
    assert st.cells == {} and st.n_rows == 0


def test_a_conversation_is_one_observation_per_arm_however_many_turns_it_has():
    rows = [_row(i, BIAS if i % 2 else CTRL, True, conv="same", ts=i) for i in range(1, 400)]
    st = sb.replay(rows, FAST)
    assert st.n_obs == 2


def test_tau_from_the_environment_is_validated():
    assert sb.params_from_env({"CHEAPER_SUCCESS_BIAS_TAU": "0.8"}).tau == 0.8
    for bad in ("", "nope", "0", "-1", "1.5", "nan"):
        assert sb.params_from_env({"CHEAPER_SUCCESS_BIAS_TAU": bad}).tau is None, bad
    assert sb.params_from_env({}).tau is None


# ------------------------------------------------------------------------------- routing

import layer_kit as lk  # noqa: E402
import learning_store as ls  # noqa: E402
from router import Decision  # noqa: E402

MODELS = {"haiku": "H", "sonnet": "S", "opus": "O"}
TEXT = "Explain how a hash map handles collisions and describe the difference between chaining and open addressing"


def body_n(i, text=TEXT):
    return {"model": "O", "messages": [{"role": "user", "content": f"{text} (ref {i})"}]}


def make_decide(base_tier="sonnet", hard=False, calls=None, raise_on_probe=False):
    def fn(bias_tier=None):
        if calls is not None:
            calls.append(bias_tier)
        if bias_tier and raise_on_probe:
            raise RuntimeError("probe failed")
        if bias_tier and not hard:
            return Decision(tier=bias_tier, model=MODELS[bias_tier], reason="advice")
        return Decision(tier=base_tier, model=MODELS[base_tier] if base_tier else "O", reason="base")
    return fn


def armed_env(tmp_path, **extra):
    return {"CHEAPER_LAYER_SUCCESS_BIAS": "on", "CHEAPER_SUCCESS_BIAS_TAU": "0.8",
            "ROUTER_LEARNING": "record", "CHEAPER_LEARNING_DB": str(tmp_path / "learning.db"), **extra}


def run(body, env, decide_fn=None, **kw):
    return sb.route(body, decide_fn=decide_fn or make_decide(), models=MODELS, env=env, now=1_000_000.0, **kw)


def test_off_by_default_costs_one_decide_call_and_touches_nothing(tmp_path):
    calls = []
    d, plan = run(body_n(1), {"CHEAPER_LEARNING_DB": str(tmp_path / "l.db")}, make_decide(calls=calls))
    assert (d.tier, plan, calls) == ("sonnet", None, [None])
    assert not (tmp_path / "l.db").exists()


def test_the_per_request_kill_header_wins_over_an_on_environment(tmp_path):
    calls = []
    d, plan = run(body_n(1), armed_env(tmp_path), make_decide(calls=calls),
                  headers={"x-cheaper-layers-off": "success_bias"})
    assert (d.tier, plan, calls) == ("sonnet", None, [None])
    d, plan = run(body_n(1), armed_env(tmp_path, CHEAPER_LAYERS_DISABLE="1"), make_decide())
    assert plan is None


def test_shadow_never_changes_a_decision_and_never_writes_a_label(tmp_path):
    env = {"CHEAPER_LAYER_SUCCESS_BIAS": "shadow", "CHEAPER_LEARNING_DB": str(tmp_path / "l.db")}
    plans = [run(body_n(i), env) for i in range(300)]
    assert all(d.tier == "sonnet" and p.reason == "shadow" and p.arm is None and not p.applied
               for d, p in plans)
    assert {p.kind for _, p in plans} == {"bias", "ctrl"}          # it still says what it would do
    assert not (tmp_path / "l.db").exists()


def test_on_without_a_validated_tau_serves_the_base_and_says_why(tmp_path):
    env = armed_env(tmp_path)
    del env["CHEAPER_SUCCESS_BIAS_TAU"]
    out = [run(body_n(i), env) for i in range(100)]
    assert all(d.tier == "sonnet" and p.reason == "proxy_not_validated" and p.arm is None
               for d, p in out)


def test_on_without_the_learning_store_serves_the_base(tmp_path):
    env = armed_env(tmp_path)
    del env["ROUTER_LEARNING"]
    out = [run(body_n(i), env) for i in range(100)]
    assert all(d.tier == "sonnet" and p.reason == "no_learning_store" and p.arm is None
               for d, p in out)


def test_armed_moves_about_the_explore_share_and_labels_both_arms(tmp_path):
    env = armed_env(tmp_path)
    out = [run(body_n(i), env) for i in range(600)]
    bias = [(d, p) for d, p in out if p.kind == "bias"]
    assert 15 <= len(bias) <= 45                       # 5 % of 600 = 30, +-3 sd
    for d, p in out:
        assert p.eligible and p.fraction == sb.Params().explore and p.bias == 0.0
        assert sb.parse_arm(p.arm) == (p.kind, "H", "S")
        assert (d.tier, p.applied) == (("haiku", True) if p.kind == "bias" else ("sonnet", False))
        assert p.served_model == d.model and p.base_model == "S" and p.cheap_model == "H"


def test_the_same_conversation_always_lands_in_the_same_arm(tmp_path):
    env = armed_env(tmp_path)
    first = [run(body_n(i), env)[1].kind for i in range(80)]
    assert first == [run(body_n(i), env)[1].kind for i in range(80)]


def test_every_hop_of_a_tool_loop_keeps_the_arm_of_the_turn_that_started_it(tmp_path):
    env = armed_env(tmp_path)
    for i in range(120):
        b = body_n(i)
        hop = {"model": "O", "messages": b["messages"] + [
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "x", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}]}
        a, c = run(b, env)[1], run(hop, env)[1]
        assert (a.eligible, a.kind, a.task_class) == (c.eligible, c.kind, c.task_class) and c.eligible


@pytest.mark.parametrize("label,body,kw,decide_kw,reason", [
    ("code_fix", body_n(1, "Fix the crash in the parser when the input is empty"), {}, {}, "critical_class"),
    ("code_gen", body_n(1, "Write a function that parses the config file and returns a dict"), {}, {}, "critical_class"),
    ("default", body_n(1, "hello there"), {}, {}, "default_class"),
    ("haiku base", body_n(1), {}, {"base_tier": "haiku"}, "no_step_down"),
    ("passthrough", body_n(1), {}, {"base_tier": None}, "no_step_down"),
    ("not anthropic", body_n(1), {"family": "openai"}, {}, "family"),
    ("not messages", {"model": "O", "prompt": "x"}, {}, {}, "shape"),
    ("decide declined", body_n(1), {}, {"hard": True}, "decide_declined"),
])
def test_ineligible_requests_get_the_base_decision_and_a_named_reason(tmp_path, label, body, kw, decide_kw, reason):
    calls = []
    d, plan = run(body, armed_env(tmp_path), make_decide(calls=calls, **decide_kw), **kw)
    assert d.reason == "base" and plan.eligible is False and plan.reason == reason, label
    assert sb.COUNTERS.get("skip:" + reason, 0) >= 1
    if reason != "decide_declined":
        assert calls == [None]            # no probe was even built


def test_a_tier_with_no_cheaper_model_configured_is_skipped(tmp_path):
    d, plan = sb.route(body_n(1), decide_fn=make_decide(), models={"sonnet": "S", "opus": "O"},
                       env=armed_env(tmp_path), now=1.0)
    assert plan.reason == "no_cheaper_model" and d.tier == "sonnet"


def test_a_fault_in_the_layer_serves_the_base_and_is_counted(tmp_path):
    before = sb.COUNTERS["errors"]
    d, plan = run(body_n(1), armed_env(tmp_path), make_decide(raise_on_probe=True))
    assert (d.reason, plan) == ("base", None) and sb.COUNTERS["errors"] == before + 1


def test_a_fault_in_decide_itself_is_not_swallowed(tmp_path):
    def boom(bias_tier=None):
        raise ValueError("decide broke")
    with pytest.raises(ValueError):
        run(body_n(1), armed_env(tmp_path), boom)


def _insert(path, rows):
    import sqlite3
    st = ls.LearningStore(path)
    with sqlite3.connect(path) as c:
        for r in rows:
            c.execute("INSERT INTO turns (conv, turn_idx, family, model, tier, task_class, ts, sim_next, "
                      "status, arm) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (r["conv"], r["id"], r["family"], r["model"], "x", r["task_class"], r["ts"],
                       r["sim_next"], r["status"], r["arm"]))
    return st


def test_a_passed_look_raises_the_share_moved_and_the_cap_still_leaves_a_control(tmp_path):
    key = ("anthropic", "explain", "H", "S")
    rows = [{**r, "ts": 900_000.0 + r["id"], "family": "anthropic", "task_class": "explain"}
            for r in stream(600, (19, 20), (19, 20)) if True]
    for r in rows:                                      # relabel onto the router's own model ids
        r["arm"] = sb.arm_label(sb.parse_arm(r["arm"])[0], "H", "S")
        r["model"] = "H" if r["arm"].startswith("bias") else "S"
    _insert(str(tmp_path / "learning.db"), rows)
    fast = sb.Params(**{**FAST.__dict__, "tau": 0.8})
    out = [run(body_n(i), armed_env(tmp_path), params=fast) for i in range(600)]
    assert all(p.bias == 0.5 and p.fraction == 0.5 for _, p in out)
    moved = sum(p.applied for _, p in out)
    assert 250 <= moved <= 350 and moved < 600           # about half; a control arm always remains
    assert sb.get_state(str(tmp_path / "learning.db"), fast, now=1_000_000.0).effective(key, 1_000_000.0, fast) == 0.5


def test_changes_are_logged_once_with_stable_ids():
    st = sb.replay(stream(600, (19, 20), (19, 20)), FAST)
    got = []
    rec = lambda layer, **kw: got.append((layer, kw))        # noqa: E731
    sb._emitted.clear()
    assert sb.emit_changes(st, rec) == len(st.changes) == 5
    assert sb.emit_changes(st, rec) == 0                     # a repeat writes nothing
    assert len({kw["request_id"] for _, kw in got}) == 5 and all(l == sb.LAYER for l, _ in got)
    assert got[0][1]["detail"]["new"] == 0.1 and got[0][1]["basis"] == "bias_change"
    sb._emitted.clear()


def test_get_state_caches_rebuilds_and_survives_an_unreadable_store(tmp_path, monkeypatch):
    p = str(tmp_path / "learning.db")
    _insert(p, [])
    calls = []
    real = sb.load_rows
    monkeypatch.setattr(sb, "load_rows", lambda *a, **k: calls.append(1) or real(*a, **k))
    params = sb.Params(tau=0.8)
    sb._cache.clear()
    a = sb.get_state(p, params, now=100.0)
    assert sb.get_state(p, params, now=130.0) is a and len(calls) == 1      # inside the ttl
    assert sb.get_state(p, params, now=200.0) is not a and len(calls) == 2  # past it
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"this is not a database" * 50)
    before = sb.COUNTERS["errors"]
    st = sb.get_state(str(bad), params, now=100.0)
    assert st.cells == {} and st.error and sb.COUNTERS["errors"] == before + 1
    assert sb.get_state(str(tmp_path / "missing.db"), params, now=100.0).cells == {}


# --------------------------------------------------------------------------------- ledger

USAGE = {"input_tokens": 1000, "output_tokens": 500, "cache_read": 2000, "usage_source": "body",
         "request_id": "req_1", "status": 200}


@pytest.fixture()
def flat_prices(monkeypatch):
    """S costs 4 per token, H costs 1, every token class alike, so a delta is hand-computable."""
    import pricing
    rates = {"S": 4.0, "H": 1.0}

    def fake(model, in_tok=0, out_tok=0, cache_read=0, cache_create_5m=0, cache_create_1h=0, at=None, **kw):
        r = rates.get(model)
        return None if r is None else r * (in_tok + out_tok + cache_read + cache_create_5m + cache_create_1h)
    monkeypatch.setattr(pricing, "cost_of_model", fake)


def _plan(**kw):
    base = dict(mode="on", eligible=True, applied=True, reason="ok", task_class="explain", kind="bias",
                cheap_model="H", base_model="S", served_model="H", fraction=0.05, arm="bias:H>S")
    return sb.Plan(**{**base, **kw})


def test_price_delta_is_the_same_provider_usage_at_the_base_price_minus_the_served_price(flat_prices):
    # (1000 + 500 + 2000) tokens: base 4 x 3500 = 14000, served 1 x 3500 = 3500.
    assert sb.price_delta(USAGE, "H", "S") == 10500.0


def test_price_delta_is_none_without_provider_usage_or_a_price(flat_prices):
    assert sb.price_delta({**USAGE, "usage_source": "estimate"}, "H", "S") is None
    assert sb.price_delta({k: v for k, v in USAGE.items() if k != "usage_source"}, "H", "S") is None
    assert sb.price_delta({**USAGE, "input_tokens": None}, "H", "S") is None
    assert sb.price_delta(USAGE, "H", "unpriced-model") is None
    assert sb.price_delta(None, "H", "S") is None


def test_an_applied_request_writes_one_row_with_no_token_saving_and_a_labelled_dollar_estimate(flat_prices):
    got = []
    sb.post_usage(_plan(), USAGE, record_event=lambda layer, **kw: got.append((layer, kw)), session="s1")
    (layer, kw), = got
    d = kw["detail"]
    assert layer == "success_bias" and kw["tokens_avoided"] == 0 and kw["tokens_spent"] == 0
    assert kw["basis"] == "gross_price_delta" and kw["request_id"] == "req_1" and kw["session"] == "s1"
    assert d["est_dollars_avoided"] == 10500.0 and d["counterfactual_model"] == "S"
    assert d["in_routing_savings"] is True      # a subset of the routing figure, never an addition
    assert d["est_basis"] == sb.EST_BASIS_TEXT and d["applied"] is True and d["kind"] == "bias"


def test_estimate_unknown_is_stored_unknown_not_zero(flat_prices):
    got = []
    sb.post_usage(_plan(), {**USAGE, "usage_source": "estimate"}, record_event=lambda l, **kw: got.append(kw))
    assert got[0]["detail"]["est_dollars_avoided"] is None and "est_basis" not in got[0]["detail"]


def test_control_and_shadow_rows_claim_no_saving(flat_prices):
    got = []
    rec = lambda layer, **kw: got.append(kw)                       # noqa: E731
    sb.post_usage(_plan(applied=False, kind="ctrl", served_model="S", reason="control_arm"), USAGE, record_event=rec)
    sb.post_usage(_plan(mode="shadow", applied=False, reason="shadow", arm=None, served_model="S"), USAGE, record_event=rec)
    assert [kw["basis"] for kw in got] == ["control", "shadow"]
    assert all("est_dollars_avoided" not in kw["detail"] for kw in got)
    assert all("in_routing_savings" not in kw["detail"] for kw in got)
    assert got[1]["detail"]["hypothetical"] is True


def test_nothing_is_written_for_an_ineligible_request_or_a_missing_plan():
    got = []
    rec = lambda layer, **kw: got.append(kw)                       # noqa: E731
    sb.post_usage(None, USAGE, record_event=rec)
    sb.post_usage(sb.Plan("on", False, False, "critical_class"), USAGE, record_event=rec)
    assert got == []


def test_a_failing_ledger_never_reaches_the_request():
    def boom(*a, **k):
        raise RuntimeError("db locked")
    before = sb.COUNTERS["errors"]
    sb.post_usage(_plan(), USAGE, record_event=boom)
    assert sb.COUNTERS["errors"] == before + 1


def test_the_real_ledger_stores_zero_tokens_and_leaves_the_dollar_column_null(tmp_path, flat_prices):
    import metrics
    m = metrics.Metrics(str(tmp_path / "m.db")) if hasattr(metrics, "Metrics") else None
    sb.post_usage(_plan(), USAGE, record_event=m.record_layer_event)
    row = m.layer_summary()["layers"]["success_bias"]
    assert row["events"] == 1 and row["tokens_avoided"] == 0 and row["dollars_avoided"] is None
    assert row["events_unpriced"] == 0           # zero tokens: not counted as an unpriced saving


# ------------------------------------------------------------------------------ latency

def test_the_eligible_path_stays_far_inside_the_latency_budget(tmp_path):
    env = armed_env(tmp_path)
    ms = [run(body_n(i), env)[1].overhead_ms for i in range(200)]
    assert lk.p95(ms) < lk.LATENCY_BUDGET_MS / 10          # a tenth of the 200 ms allowance


def test_rebuilding_the_state_from_ten_thousand_rows_fits_the_budget():
    import time
    rows = stream(5000, (19, 20), (19, 20))
    t = time.perf_counter()
    sb.replay(rows, sb.Params(tau=0.8))
    assert (time.perf_counter() - t) * 1000.0 < lk.LATENCY_BUDGET_MS * 5   # 1 s, a CI-safe bound
