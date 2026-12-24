"""relevance_decay: the scorer, the keep-set, prefix stability across replays, the net arithmetic and the
kill switches. Fixtures only: no transcript and no event store is read.

The properties that matter, each with a control that would go red:
  * a recently referenced item is kept, an unreferenced one of the same age is flagged;
  * the keep-set never decays, whatever its age;
  * same input, same output; the body is never touched;
  * between cold checkpoints the decided prefix is byte-identical (and a naive every-turn scorer is NOT,
    so the instrument can tell the two apart);
  * a warm call decides nothing; a cold call commits; a replay reuses the commit.
"""

import copy
import json
import math
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import layer_kit as lk  # noqa: E402
import relevance_decay as rd  # noqa: E402
from metrics import Metrics  # noqa: E402

SECRET = "SENTINEL_PROMPT_TEXT_9f3a"
ON = {"CHEAPER_LAYER_RELEVANCE_DECAY": "on"}
SHADOW = {"CHEAPER_LAYER_RELEVANCE_DECAY": "shadow"}


def big(name: str, n: int = 40) -> str:
    return "\n".join("%s line %d: value = compute_%s(%d)  # see src/%s.py %s" % (name, k, name, k, name, SECRET)
                     for k in range(n))


def text(t): return {"type": "text", "text": t}
def use(i, **inp): return {"type": "tool_use", "id": "tu%d" % i, "name": "Read", "input": inp}
def res(i, t, **kw): return {"type": "tool_result", "tool_use_id": "tu%d" % i, "content": t, **kw}
def asst(*b): return {"role": "assistant", "content": list(b)}
def user(*b): return {"role": "user", "content": list(b)}


def conv(rounds: int, mention=None, first="Task: fix the app"):
    """A first user turn, then `rounds` read-and-answer rounds. Round r reads src/m<r>.py. `mention` maps a
    round to the file names its assistant text names again (a reference to that earlier result)."""
    msgs = [{"role": "user", "content": first}]
    for r in range(rounds):
        said = "Reading src/m%d.py." % r + "".join(" Back to src/%s.py." % n for n in (mention or {}).get(r, ()))
        msgs.append(asst(text(said), use(r, path="src/m%d.py" % r)))
        msgs.append(user(res(r, big("m%d" % r))))
    return {"model": "claude-sonnet-4-6", "messages": msgs}      # catalog read ratio 0.1


def plan(body, **kw):
    # Behaviour tests must not depend on the wall clock: a slow runner would abort the plan to an empty one.
    # The budget abort and the default-budget latency have their own tests.
    return rd.plan_decay(body, rd.DecayConfig(**{"budget_ms": 60_000.0, **kw.pop("cfg", {})}), **kw)


def by_key(p):
    return {i.key: i for i in p.items}


def result_item(p, r):
    """The tool_result of round r: user message 2r+2, block 0."""
    return by_key(p)["%d.0" % (2 * r + 2)]


# ----------------------------------------------------------------------------- scoring


def test_recent_reference_is_kept_and_unreferenced_is_flagged():
    p = plan(conv(30, mention={27: ["m0"]}))
    a, b = result_item(p, 0), result_item(p, 1)
    assert (a.reason, a.level) == ("recent", rd.KEEP) and a.age < 6      # m0 was named again at round 27
    assert (b.reason, b.level) == ("decay", rd.DIGEST) and b.age >= 25   # m1 never was
    assert b.repl_tokens < b.tokens and p.delta_tokens > 0


def test_progressive_levels_by_age():
    p = plan(conv(30))
    lv = {r: result_item(p, r).level for r in range(30)}
    assert lv[29] == lv[25] == rd.KEEP                       # young: referenced by the model's next turn
    assert lv[10] == rd.COMPRESS and lv[1] == rd.DIGEST      # middle-aged compress, old digest
    assert [lv[r] for r in range(30)] == sorted((lv[r] for r in range(30)), reverse=True)  # monotone in age


def _mut(fn, key, reason):
    return pytest.param(fn, key, reason, id=reason)


def _set(msgs, mi, bj, **kw): msgs[mi]["content"][bj].update(kw)
def _first(b): b["messages"][0]["content"] = big("task")
def _user_note(b): b["messages"][4]["content"].append(text(big("note")))
def _unanswered(b): _set(b["messages"], 6, 0, tool_use_id="other")
def _err(b): _set(b["messages"], 8, 0, is_error=True)
def _think(b): b["messages"][7]["content"].append({"type": "thinking", "thinking": "x", "signature": "s"})
def _image(b): b["messages"][10]["content"][0]["content"] = [text(big("m4")), {"type": "image", "source": {}}]
def _bp(b): _set(b["messages"], 12, 0, cache_control={"type": "ephemeral"})
def _todo(b): b["messages"][13]["content"][0]["text"] = "TODO decide the plan. " + big("m6")
def _small(b): b["messages"][14]["content"][0]["content"] = "ok"
def _blind(b):
    b["messages"][15]["content"][1] = use(7, command="ls")
    b["messages"][16]["content"][0] = res(7, "the quick brown fox " * 100)


KEEP_SET = [
    _mut(_first, "0.0", "first_user"), _mut(_user_note, "4.1", "user_text"),
    _mut(lambda b: None, "1.1", "tool_use"), _mut(_unanswered, "5.1", "open_tool_use"),
    _mut(_err, "8.0", "error_result"), _mut(_think, "7.2", "thinking"), _mut(_image, "10.0", "binary"),
    _mut(_bp, "12.0", "client_breakpoint"), _mut(_todo, "13.0", "open_marker"),
    _mut(_small, "14.0", "too_small"), _mut(_blind, "16.0", "unanchored"),
]


@pytest.mark.parametrize("mutate,key,reason", KEEP_SET)
def test_keep_set_never_decays_whatever_its_age(mutate, key, reason):
    body = conv(30)
    mutate(body)
    p = plan(body)
    it = by_key(p)[key]
    assert (it.level, it.reason) == (rd.KEEP, reason)
    assert p.counts.get("decay", 0) >= 5 and p.delta_tokens > 0     # not vacuous: its neighbours did decay
    assert rd.to_scores(p)[key] == 1.0


def test_literal_keeps_everything():
    p = plan(conv(30), literal=True)
    assert p.delta_tokens == 0 and not p.levels and set(p.counts) == {"literal"}


def test_same_input_same_output_and_the_body_is_not_touched():
    body = conv(30, mention={27: ["m0"]})
    before = copy.deepcopy(body)
    p1, p2 = plan(body), plan(copy.deepcopy(body))
    assert p1 == p2 and p1.plan_hash == p2.plan_hash and p1.plan_hash
    assert body == before                                                # pure: nothing mutated
    flipped = {"messages": body["messages"], "model": body["model"]}     # key order is not an input
    assert plan(flipped).plan_hash == p1.plan_hash


def test_a_different_checkpoint_is_a_different_plan():
    body = conv(30)
    assert plan(body, as_of_step=20).plan_hash != plan(body).plan_hash
    assert plan(body, as_of_step=20).as_of_step == 20 and plan(body).now_step == 30


# ------------------------------------------------------------------------------ "referenced"


def _ref_body(second_text=None, tool_input=None, user_text=None, result=None):
    """A short-history fixture: m0's result is old; one later message may name it."""
    msgs = [{"role": "user", "content": "Task"}, asst(text("Reading."), use(0, command="cat m0")),
            user(res(0, "\n".join("get_rows put_cols line %d %s" % (k, SECRET) for k in range(60))))]
    for r in range(1, 14):
        blocks = [text(second_text if (r == 2 and second_text) else "Working on step %d." % r),
                  use(r, **(tool_input if (r == 2 and tool_input) else {"command": "ls"}))]
        msgs += [asst(*blocks), user(*([res(r, result if (r == 2 and result) else "fine")] +
                                       ([text(user_text)] if (r == 2 and user_text) else [])))]
    return {"model": "claude-sonnet-5-5", "messages": msgs}


@pytest.mark.parametrize("kw,referenced", [
    ({}, False),
    ({"second_text": "Now back to get_rows and put_cols."}, True),          # two weak names add up to 1.0
    ({"second_text": "Only get_rows here."}, False),                        # one weak name (0.5) is not enough
    ({"tool_input": {"command": "grep get_rows put_cols"}}, True),          # the model re-using it in a call
    ({"user_text": "please check get_rows and put_cols"}, True),            # the user naming it
    ({"result": "get_rows put_cols matched in another tool's output"}, False),  # a tool result is not a reference
])
def test_what_counts_as_a_reference(kw, referenced):
    it = result_item(plan(_ref_body(**kw), cfg={"keep_last_rounds": 3}), 0)
    assert it.reason in ("recent", "kept", "decay", "no_gain"), it.reason   # it was a candidate, not exempt
    assert (it.last_ref > it.step) is referenced, (it.last_ref, it.step)


def test_decay_functions():
    exp, lin = rd.DecayConfig(), rd.DecayConfig(fn="linear", horizon=20)
    assert rd.decay_score(0, exp) == 1.0 and rd.decay_score(12, exp) == pytest.approx(0.5)
    assert rd.decay_score(24, exp) == pytest.approx(0.25)
    assert rd.decay_score(10, lin) == pytest.approx(0.5) and rd.decay_score(99, lin) == 0.0
    for cfg in (exp, lin):
        s = [rd.decay_score(a, cfg) for a in range(60)]
        assert s == sorted(s, reverse=True) and all(0.0 <= v <= 1.0 for v in s)


def test_levels_follow_the_thresholds():
    cfg = rd.DecayConfig()
    assert [rd.level_for(s, cfg) for s in (1.0, 0.5, 0.49, 0.25, 0.24, 0.0)] == [0, 0, 1, 1, 2, 2]


def test_config_from_env_fails_closed():
    d = rd.DecayConfig()
    assert rd.DecayConfig.from_env({}) == d
    bad = {"CHEAPER_DECAY_FN": "cubic", "CHEAPER_DECAY_HALF_LIFE": "nan", "CHEAPER_DECAY_KEEP_LAST": "-4",
           "CHEAPER_DECAY_COMPRESS_BELOW": "banana"}
    assert rd.DecayConfig.from_env(bad) == d
    c = rd.DecayConfig.from_env({"CHEAPER_DECAY_FN": "linear", "CHEAPER_DECAY_COMPRESS_BELOW": "0.3",
                                 "CHEAPER_DECAY_DIGEST_BELOW": "0.9", "CHEAPER_DECAY_ALLOW_WARM": "yes"})
    assert c.fn == "linear" and c.digest_below <= c.compress_below == 0.3 and c.allow_warm


# ------------------------------------------------------- cache awareness and prefix stability


def decide(body, memo, now, **kw):
    return rd.decide(body, session=kw.pop("session", "s"), memo=memo, now=now, **kw)


def test_first_call_decides_nothing_and_a_warm_call_holds():
    memo, body = rd.DecayMemo(), conv(30)
    d1, d2 = decide(body, memo, 1000.0), decide(body, memo, 1100.0)
    assert (d1.reason, d1.levels, d1.equiv) == ("first_sight", {}, 0.0)
    assert (d2.reason, d2.levels, d2.equiv) == ("warm_hold", {}, 0.0) and not d2.cold


def test_a_cold_call_commits_and_later_calls_replay_it():
    memo = rd.DecayMemo()
    decide(conv(25), memo, 0.0)
    cold = decide(conv(30), memo, 5000.0)
    assert cold.reason == "cold_checkpoint" and cold.cold and cold.levels and cold.commit_step == 30
    assert cold.delta_tokens == cold.plan.delta_tokens > 0
    assert cold.equiv == pytest.approx(1.25 * cold.delta_tokens)       # the prompt is written anyway
    nxt = decide(conv(31), memo, 5060.0)
    assert nxt.reason == "replay" and nxt.levels == cold.levels and nxt.commit_step == 30
    assert nxt.equiv == pytest.approx(0.1 * cold.delta_tokens)         # a replay is read at the cache rate


@pytest.mark.parametrize("model,read", [("claude-opus-5-6", 0.05), ("claude-fable-5-2", 0.025),
                                        ("mystery-model", 0.1)])
def test_a_replay_is_priced_at_the_served_models_catalog_read_ratio(model, read):
    memo = rd.DecayMemo()

    def at(rounds, now):
        return decide({**conv(rounds), "model": model}, memo, now)

    at(25, 0.0)
    cold, nxt = at(30, 5000.0), at(31, 5060.0)
    assert nxt.reason == "replay" and cold.delta_tokens > 0
    assert cold.equiv == pytest.approx(1.25 * cold.delta_tokens)
    assert nxt.equiv == pytest.approx(read * cold.delta_tokens)


def test_history_that_shrinks_resets_the_checkpoint():
    memo = rd.DecayMemo()
    decide(conv(25), memo, 0.0)
    decide(conv(30), memo, 5000.0)
    d = decide(conv(10), memo, 5010.0)               # the client compacted its history
    assert d.reason == "warm_hold" and d.levels == {} and memo.get("s").commit_step == 0


def test_the_cache_lifetime_is_learned_from_usage():
    five, hour = rd.DecayMemo(), rd.DecayMemo()
    for m in (five, hour):
        decide(conv(30), m, 0.0)
    five.note_usage("s", {"cache_create_5m": 900, "cache_create_1h": 0})
    hour.note_usage("s", {"cache_create_5m": 0, "cache_create_1h": 900})
    assert decide(conv(30), five, 400.0).reason == "cold_checkpoint"     # 400 s is past a 5-minute entry
    assert decide(conv(30), hour, 400.0).reason == "warm_hold"           # and inside a 1-hour one
    five.note_usage("s", {"cache_create_1h": 10})
    assert five.get("s").ttl_s == 3600.0                                   # a 1-hour write wins


def test_two_replays_that_wrote_instead_of_read_switch_the_session_off():
    memo = rd.DecayMemo()
    decide(conv(25), memo, 0.0)
    decide(conv(30), memo, 5000.0)
    for k, t in ((31, 5010.0), (32, 5020.0)):
        assert decide(conv(k), memo, t).reason == "replay"
        memo.note_usage("s", {"cache_read": 0, "cache_create_5m": 40000})
    assert decide(conv(33), memo, 5030.0).reason == "self_disabled"


def test_the_memo_holds_numbers_and_no_text():
    memo = rd.DecayMemo()
    decide(conv(25), memo, 0.0)
    decide(conv(30), memo, 5000.0)
    assert all(isinstance(v, (int, float, bool, str)) for v in vars(memo.get("s")).values())
    small = rd.DecayMemo(max_sessions=2)
    for s in ("a", "b", "c"):
        decide(conv(5), small, 0.0, session=s)
    assert len(small) == 2 and small.get("a") is None


def _warm(body, horizon=20):
    cfg, memo = rd.DecayConfig(allow_warm=True, warm_horizon_calls=horizon), rd.DecayMemo()
    decide(body, memo, 0.0, cfg=cfg)
    return decide(body, memo, 60.0, cfg=cfg)


def test_a_warm_checkpoint_pays_only_when_the_decay_is_a_big_share_of_what_follows():
    """Break-even replays N = (1.15*T - 1.25*D) / (0.1*D): about 3 when D is most of T, about 29 at 28%."""
    for body, accepted in ((conv(100), True), (_with_tail(conv(30)), False)):
        d = _warm(body)
        big_d, t = d.plan.delta_tokens, rd._tokens_from(body, d.plan.first_msg)
        assert d.warm_net == pytest.approx(0.1 * t - 1.25 * (t - big_d)) and d.warm_net < 0
        assert d.warm_breakeven == math.ceil(-d.warm_net / (0.1 * big_d))
        assert (d.reason == "warm_checkpoint") is accepted and (d.warm_breakeven <= 20) is accepted
        assert bool(d.levels) is accepted and (d.equiv == pytest.approx(d.warm_net)) is accepted
        assert d.equiv == 0.0 or d.equiv < 0                      # a warm checkpoint is booked as a loss, then repaid
    assert _warm(_with_tail(conv(30)), horizon=10 ** 6).reason == "warm_checkpoint"


def _with_tail(body):
    body = copy.deepcopy(body)
    # kept text after the decayed items, with no names in it (a name shared with the old results would count as a reference to all of them)
    body["messages"][-1]["content"].append(text("the quick brown fox jumps over the lazy dog. " * 700))
    return body


def test_prefix_is_byte_identical_across_replays_but_not_for_a_naive_scorer():
    full, memo = conv(40), rd.DecayMemo()

    def at(k):
        return {**full, "messages": full["messages"][:2 * k + 1]}
    decide(at(25), memo, 0.0)
    cold = decide(at(30), memo, 5000.0)
    base, cut = rd.reference_apply(at(30), cold)["messages"], 2 * 30 + 1
    assert cold.levels and base[:cut] != at(30)["messages"][:cut]                    # something was decided
    for k in range(31, 40):
        d = decide(at(k), memo, 5000.0 + 10 * (k - 30))
        assert d.reason == "replay"
        applied = rd.reference_apply(at(k), d)["messages"]
        assert json.dumps(applied[:cut], sort_keys=True) == json.dumps(base[:cut], sort_keys=True)
        assert applied[cut:] == at(k)["messages"][cut:]                              # new turns are never touched
    naive = []
    for k in (31, 39):                                                               # the control: score afresh
        p = rd.plan_decay(at(k))
        naive.append(json.dumps(rd.reference_apply(
            at(k), rd.DecayDecision("naive", plan=p, levels=p.levels, cfg=rd.DecayConfig()))["messages"][:cut]))
    assert naive[0] != naive[1]


# ------------------------------------------------------------------------- kill switches


def run(env=None, headers=None, sink=None, memo=None):
    """A first call, then a cold one: the call where a decision is made."""
    memo, env = memo or rd.DecayMemo(), env or ON
    rd.observe(conv(25), session="s", env=env, headers=headers, memo=memo, now=0.0)
    return rd.observe(conv(30), session="s", env=env, headers=headers, sink=sink, memo=memo, now=5000.0)


def test_off_by_default_and_before_any_analysis(monkeypatch):
    monkeypatch.setattr(rd, "decide", lambda *a, **k: pytest.fail("analysed while off"))
    assert rd.observe(conv(30), session="s", env={}) is None
    assert rd.observe(conv(30), session="s", env={"CHEAPER_LAYER_RELEVANCE_DECAY": "banana"}) is None


@pytest.mark.parametrize("env,headers", [
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None),
    (ON, {"x-cheaper-layers-off": "relevance_decay"}),
    (ON, {"x-cheaper-layers-off": "all"}),
    ({"CHEAPER_LAYER_RELEVANCE_DECAY": "ON "}, {"x-cheaper-layers-off": "budget, relevance_decay"}),
])
def test_every_kill_switch_wins(env, headers):
    assert run(env, headers) is None


def test_another_layers_header_does_not_switch_this_one_off():
    assert run(ON, {"x-cheaper-layers-off": "budget,hoist"}) is not None


def test_shadow_decides_but_never_acts_and_on_may_act():
    sh, on = run(SHADOW), run(ON)
    assert sh.levels and sh.levels == on.levels and sh.plan.plan_hash == on.plan.plan_hash
    assert (sh.act, on.act, sh.mode, on.mode) == (False, True, "shadow", "on")


def test_the_literal_header_keeps_everything():
    d = run(ON, {"x-cheaper-literal": "1"})
    assert d.levels == {} and d.act is False and set(d.plan.counts) == {"literal"}


def test_observe_never_touches_the_body_in_any_mode():
    for env in (SHADOW, ON):
        body = conv(30)
        before, memo = copy.deepcopy(body), rd.DecayMemo()
        rd.observe(conv(25), session="s", env=env, memo=memo, now=0.0)
        d = rd.observe(body, session="s", env=env, memo=memo, now=5000.0)
        assert d.levels and body == before


def test_a_bad_body_is_a_no_op_not_a_fault():
    d = rd.observe("junk", session="s", env=ON, memo=rd.DecayMemo())
    assert d is not None and d.levels == {} and d.reason == "shape"


def test_a_fault_is_swallowed_and_counted(monkeypatch):
    sink = lk.MemorySink()
    monkeypatch.setattr(rd, "decide", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    assert rd.observe(conv(30), session="s", env=ON, sink=sink) is None
    assert [e.action for e in sink.by_layer("relevance_decay")] == ["skip:error"]


# ------------------------------------------------------------ events, privacy and the ledger


def test_events_hold_counts_sizes_and_hashes_never_prompt_text():
    sink = lk.MemorySink()
    run(SHADOW, sink=sink)
    evs = sink.by_layer("relevance_decay")
    assert len(evs) == 1 and evs[0].action == "shadow" and evs[0].applied is False
    assert evs[0].est_tokens_avoided is None and evs[0].overhead_ms is not None
    dump = json.dumps(evs[0].to_dict())
    for leak in (SECRET, "src/m", "compute_", "line 1"):
        assert leak not in dump
    det = evs[0].detail
    assert det["reason"] == "cold_checkpoint" and det["delta_tokens"] > 0 and det["plan_hash"]
    assert det["counts"]["decay"] >= 5 and det["applied_items"] == len(run(SHADOW).levels)


def _rows(path):
    c = sqlite3.connect(path)
    try:
        return c.execute("SELECT layer, request_id, tokens_avoided, tokens_spent, dollars_avoided, basis "
                         "FROM layer_events ORDER BY rowid").fetchall()
    finally:
        c.close()


USAGE = {"status": 200, "usage_source": "body"}


def test_a_saving_and_a_net_loss_are_written_apart(tmp_path):
    m = Metrics(str(tmp_path / "m.db"))
    d = run(ON)
    assert rd.record_outcome(d, USAGE, record_event=m.record_layer_event, model="claude-opus-4-8",
                             session="s", request_id="r1", applied=True)
    eager = rd.DecayConfig(allow_warm=True, warm_horizon_calls=10 ** 6)
    memo = rd.DecayMemo()
    rd.observe(conv(25), session="s", env=ON, memo=memo, cfg=eager, now=0.0)
    loss = rd.observe(conv(30), session="s", env=ON, memo=memo, cfg=eager, now=60.0)
    assert loss.reason == "warm_checkpoint" and loss.equiv < 0
    assert rd.record_outcome(loss, USAGE, record_event=m.record_layer_event, model="claude-opus-4-8",
                             session="s", request_id="r2", applied=True)
    (l1, r1, a1, s1, usd1, b1), (l2, r2, a2, s2, usd2, b2) = _rows(m.db_path)
    assert (l1, r1, s1, b1) == ("relevance_decay", "r1", 0, "decay_net_estimate") and a1 == round(d.equiv) > 0
    assert (a2, s2, usd2) == (0, -round(loss.equiv), None) and s2 > 0 and usd1 > 0   # a loss is spent, not avoided


@pytest.mark.parametrize("kw", [
    {"applied": False}, {"usage": {"status": 200, "usage_source": "estimate"}},
    {"usage": {"status": 529, "usage_source": "body"}}, {"usage": None}, {"env": SHADOW},
])
def test_no_ledger_row_unless_applied_and_the_provider_reported_usage(tmp_path, kw):
    m = Metrics(str(tmp_path / "m.db"))
    d = run(kw.get("env", ON))
    ok = rd.record_outcome(d, kw.get("usage", USAGE), record_event=m.record_layer_event, model="claude-opus-4-8",
                           session="s", request_id="r", applied=kw.get("applied", True))
    assert ok is False and _rows(m.db_path) == []


def test_a_failing_ledger_never_reaches_the_caller():
    def boom(*a, **k): raise RuntimeError("db down")
    assert rd.record_outcome(run(ON), USAGE, record_event=boom, model="m", session="s", applied=True) is False
    assert rd.record_outcome(None, USAGE, record_event=boom, model="m", session="s", applied=True) is False


# --------------------------------------------------------------- bounds, replacements, latency


@pytest.mark.parametrize("cfg,why", [({"max_messages": 10}, "too_many_messages"), ({"max_chars": 1000}, "too_large"),
                                     ({"budget_ms": -1.0}, "timeout")])
def test_a_bound_makes_the_plan_a_no_op_never_a_partial_edit(cfg, why):
    p = plan(conv(30), cfg=cfg)
    assert p.aborted == why and p.items == () and p.delta_tokens == 0 and not p.levels
    memo = rd.DecayMemo()
    decide(conv(25), memo, 0.0)
    assert decide(conv(30), memo, 5000.0).levels and memo.get("s").commit_step == 30   # a checkpoint is in force
    d = decide(conv(31), memo, 5010.0, cfg=rd.DecayConfig(**cfg))                       # then a bound is hit
    assert d.reason == "abort:" + why and d.levels == {} and d.equiv == 0.0
    assert memo.get("s").commit_step == 0                    # this request went out undecayed: do not flip it back
    assert decide(conv(32), memo, 5020.0).reason == "warm_hold"


ODD = {"role": "assistant", "content": [None, {"type": "tool_result"}, {"type": "text", "text": 5},
                                        {"type": "tool_use", "input": {"a": [1, {"b": None}]}}]}


@pytest.mark.parametrize("junk", [None, [], "x", {}, {"messages": "x"}, {"model": "m", "messages": [None, 5, "s"]},
                                  {"model": "m", "messages": [ODD]}])
def test_junk_never_raises(junk):
    p = rd.plan_decay(junk)
    assert isinstance(p, rd.DecayPlan) and not p.levels
    d = rd.decide(junk, session="s", memo=rd.DecayMemo())
    assert d.levels == {} and rd.reference_apply(junk, d) is junk


def test_replacements_are_deterministic_shorter_and_keep_the_names():
    cfg, t = rd.DecayConfig(), big("alpha_mod")
    c, g = rd.compress_text(t, cfg), rd.digest_text("tool_result", t, rd.anchors(t), cfg)
    assert c == rd.compress_text(t, cfg) and g == rd.digest_text("tool_result", t, rd.anchors(t), cfg)
    assert len(g) <= cfg.digest_chars and len(g) < len(c) < len(t)
    assert c.startswith(t.split("\n")[0]) and c.endswith(t.split("\n")[-1]) and "elided by relevance decay" in c
    assert "src/alpha_mod.py" in g and "40 lines" in g


def test_a_stale_decision_never_edits_new_text():
    body = conv(30)
    d = rd.DecayDecision("replay", plan=plan(body), levels=plan(body).levels, cfg=rd.DecayConfig())
    edited = copy.deepcopy(body)
    edited["messages"][4]["content"][0]["content"] = "the client rewrote this result"
    out = rd.reference_apply(edited, d)
    assert out["messages"][4]["content"][0]["content"] == "the client rewrote this result"     # skipped
    assert out["messages"][6]["content"][0]["content"] != edited["messages"][6]["content"][0]["content"]
    assert rd.reference_apply(body, rd.DecayDecision("none")) is body


def test_to_scores_is_the_adapter_a_consumer_reads():
    p = plan(conv(30, mention={27: ["m0"]}))
    s = rd.to_scores(p)
    assert set(s) == {i.key for i in p.items} and all(0.0 <= v <= 1.0 for v in s.values())
    assert s["2.0"] == 1.0 and s["4.0"] < 0.25 and s["0.0"] == 1.0       # m0 recent, m1 old, the task text kept


def test_added_latency_stays_under_the_layer_budget_on_a_400_message_history():
    body, times = conv(200), []
    assert len(body["messages"]) == 401
    for _ in range(25):
        with lk.timed() as t:
            p = rd.plan_decay(body)
        times.append(t.ms)
    assert not p.aborted and p.delta_tokens > 0
    p95 = lk.p95(times)
    print("relevance_decay plan_decay p95 over 25 runs on 401 messages: %.1f ms (budget %.0f)" % (p95, lk.LATENCY_BUDGET_MS))
    assert p95 < lk.LATENCY_BUDGET_MS
