"""session_tool_share: the observer's counting rules, its refusals, and its ledger row.

What these pin. A duplicate is a result whose BYTES equal an earlier result's, never merely the same
call (a file can change between two reads). Only the newest user message is counted, because every
request re-sends the history. The layer never changes the request, keeps no state between requests,
writes `tokens_avoided = 0`, and cannot raise into the proxied call. Each guard below has a test that
goes red when the guard line is reverted (the mutant table is in the layer doc).
"""

import ast
import copy
import json
import os
from pathlib import Path

import pytest

import features as F
import layer_kit as lk
import more_layers as ml
import session_tool_share as sts
from metrics import Metrics

BIG = "a" * 1500
BIG2 = "b" * 1500            # the same length as BIG, different bytes
SHADOW = {"CHEAPER_LAYER_SESSION_TOOL_SHARE": "shadow"}
USAGE = {"status": 200, "usage_source": "body", "request_id": "req_1", "input_tokens": 5}
APP = Path(sts.__file__)


def agent(calls, par=()):
    """calls: [(tool_use_id, name, input, result_text)]. Each is an assistant `tool_use` then a user
    `tool_result`; the last result is the newest message. `par` adds results to that newest message."""
    msgs = [{"role": "user", "content": "go"}]
    for tid, name, inp, text in calls:
        msgs.append({"role": "assistant", "content": [
            {"type": "tool_use", "id": tid, "name": name, "input": inp}]})
        msgs.append({"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tid, "content": text}]})
    msgs[-1]["content"].extend(par)
    return {"model": "claude-sonnet-5-5", "max_tokens": 1024, "messages": msgs}


def result(tid, text, **kw):
    return {"type": "tool_result", "tool_use_id": tid, "content": text, **kw}


class Sink:
    def __init__(self):
        self.events = []

    def record(self, ev):
        self.events.append(ev)


# ---- counting ----------------------------------------------------------------------------

def test_the_same_call_with_identical_bytes_is_a_duplicate_and_a_repeat():
    o = sts.analyse(agent([("t1", "Read", {"p": "a"}, BIG), ("t2", "Read", {"p": "a"}, BIG)]))
    assert (o.reason, o.dup_n, o.dup_chars, o.repeat_call_n, o.repeat_changed_n) == ("ok", 1, 1500, 1, 0)
    assert o.dups == [{"tool": "Read", "chars": 1500, "same_call": True, "eligible": False}]


def test_the_same_call_with_different_bytes_is_not_a_duplicate_even_at_the_same_length():
    # Same length, different bytes: a length-only comparison would call this a duplicate.
    o = sts.analyse(agent([("t1", "Read", {"p": "a"}, BIG), ("t2", "Read", {"p": "a"}, BIG2)]))
    assert (o.dup_n, o.repeat_call_n, o.repeat_changed_n) == (0, 1, 1)


def test_a_different_call_with_identical_bytes_is_a_duplicate_but_not_a_repeat_call():
    o = sts.analyse(agent([("t1", "Read", {"p": "a"}, BIG), ("t2", "Grep", {"q": "z"}, BIG)]))
    assert (o.dup_n, o.repeat_call_n) == (1, 0)
    assert o.dups[0]["same_call"] is False and o.dups[0]["tool"] == "Grep"


def test_a_first_call_is_not_a_repeat_of_itself():
    o = sts.analyse(agent([("t1", "Read", {"p": "a"}, BIG)]))
    assert (o.reason, o.dup_n, o.repeat_call_n, o.analysed) == ("ok", 0, 0, 1)


def test_only_the_newest_message_is_counted_so_history_is_never_recounted():
    dup_mid = [("t1", "Read", {"p": "a"}, BIG), ("t2", "Read", {"p": "a"}, BIG)]
    assert sts.analyse(agent(dup_mid)).dup_n == 1
    # one more, unique, call: the duplicate is now history and must not be counted again
    assert sts.analyse(agent(dup_mid + [("t3", "Read", {"p": "c"}, "c" * 1500)])).dup_n == 0


def test_results_under_the_floor_are_small_not_duplicates():
    for n, expect in ((1023, 0), (1024, 1)):
        o = sts.analyse(agent([("t1", "Read", {"p": 1}, "q" * n), ("t2", "Read", {"p": 2}, "q" * n)]))
        assert o.dup_n == expect and o.small == (1 - expect), n


def test_errors_and_non_text_results_are_excluded_both_ways():
    err = agent([("t1", "Read", {"p": 1}, BIG)], par=[result("t9", BIG, is_error=True)])
    o = sts.analyse(err)
    assert (o.dup_n, o.excluded) == (0, 1)
    img = agent([("t1", "Read", {"p": 1}, BIG)], par=[
        result("t9", [{"type": "text", "text": BIG}, {"type": "image", "source": {}}])])
    assert (sts.analyse(img).dup_n, sts.analyse(img).excluded) == (0, 1)
    # an earlier error is never a reference for a later result
    hist = agent([("t1", "Read", {"p": 1}, BIG)])
    hist["messages"][2]["content"][0]["is_error"] = True
    hist["messages"].extend([{"role": "assistant", "content": [
        {"type": "tool_use", "id": "t2", "name": "Read", "input": {"p": 2}}]},
        {"role": "user", "content": [result("t2", BIG)]}])
    assert sts.analyse(hist).dup_n == 0


def test_text_blocks_and_a_plain_string_with_the_same_text_are_the_same_result():
    o = sts.analyse(agent([("t1", "Read", {"p": 1}, BIG)], par=[
        result("t2", [{"type": "text", "text": BIG[:700]}, {"type": "text", "text": BIG[700:]}])]))
    assert o.dup_n == 1


def test_parallel_results_in_the_newest_message_compare_with_each_other():
    o = sts.analyse(agent([("t1", "Read", {"p": 1}, BIG)], par=[result("t2", BIG)]))
    assert (o.results, o.dup_n) == (2, 1)
    # the first of two equal results has nothing earlier to match
    o = sts.analyse(agent([("t0", "Read", {"p": 0}, "z" * 1100)], par=[result("t1", BIG), result("t2", BIG)]))
    assert o.dup_n == 1


def test_a_result_with_no_matching_tool_use_is_analysed_and_unnamed():
    body = agent([("t1", "Read", {"p": 1}, BIG)], par=[result("orphan", BIG)])
    o = sts.analyse(body, allow=frozenset({"Read"}))
    assert o.dup_n == 1 and o.dups[0]["tool"] == "?"
    assert o.elig_n == 0 and o.dups[0]["eligible"] is False


def test_unhashable_ids_and_odd_shapes_do_not_raise():
    body = agent([("t1", "Read", {"p": 1}, BIG)])
    body["messages"][1]["content"][0]["id"] = ["not", "hashable"]
    body["messages"][2]["content"][0]["tool_use_id"] = {"x": 1}
    body["messages"].insert(1, {"role": "user", "content": None})
    body["messages"].insert(1, "not a dict")
    assert sts.analyse(body).reason == "ok"


def test_the_allowlist_only_labels_and_defaults_to_empty():
    calls = [("t1", "Read", {"p": 1}, BIG), ("t2", "Grep", {"q": 2}, BIG)]
    assert sts.analyse(agent(calls)).elig_n == 0
    o = sts.analyse(agent(calls), allow=frozenset({"Grep"}))
    assert (o.elig_n, o.elig_chars, o.dups[0]["eligible"]) == (1, 1500, True)
    assert sts.analyse(agent(calls), allow=frozenset({"Read"})).elig_n == 0
    assert sts.allowed_tools({}) == frozenset()
    assert sts.allowed_tools({sts.ALLOW_ENV: " Read, ,Grep ,x" + "y" * 90}) == {"Read", "Grep"}
    assert len(sts.allowed_tools({sts.ALLOW_ENV: ",".join(f"t{i}" for i in range(200))})) == 64


# ---- what is reported besides counts ---------------------------------------------------------

def test_thinking_is_seen_in_the_history_or_in_the_request():
    base = agent([("t1", "Read", {"p": 1}, BIG), ("t2", "Read", {"p": 1}, BIG)])
    assert sts.analyse(base).thinking is False
    th = copy.deepcopy(base)
    th["messages"][1]["content"].insert(0, {"type": "thinking", "thinking": "", "signature": "s"})
    assert sts.analyse(th).thinking is True
    assert sts.analyse(dict(base, thinking={"type": "enabled", "budget_tokens": 1024})).thinking is True


def test_cache_markers_are_reported_where_they_sit():
    base = agent([("t1", "Read", {"p": 1}, BIG)])
    o = sts.analyse(base)
    assert (o.cc_newest, o.cc_any) == (False, False)
    on_newest = copy.deepcopy(base)
    on_newest["messages"][-1]["content"][0]["cache_control"] = {"type": "ephemeral"}
    o = sts.analyse(on_newest)
    assert (o.cc_newest, o.cc_any) == (True, True)
    o = sts.analyse(dict(base, system=[{"type": "text", "text": "s",
                                        "cache_control": {"type": "ephemeral"}}]))
    assert (o.cc_newest, o.cc_any) == (False, True)
    in_history = copy.deepcopy(base)
    in_history["messages"][1]["content"][0]["cache_control"] = {"type": "ephemeral"}
    o = sts.analyse(in_history)
    assert (o.cc_newest, o.cc_any) == (False, True)


@pytest.mark.parametrize("body,reason", [
    ("not a dict", "shape"),
    ({"model": "m", "messages": []}, "no_messages"),
    ({"model": "m", "messages": [{"role": "assistant", "content": [{"type": "text", "text": "x"}]}]},
     "no_tool_result_turn"),
    ({"model": "m", "messages": [{"role": "user", "content": "plain text"}]}, "no_tool_result_turn"),
    ({"model": "m", "messages": [{"role": "user", "content": [{"type": "text", "text": "x"}]}]},
     "no_tool_result_turn"),
])
def test_what_is_not_a_tool_result_turn_is_skipped_with_a_reason(body, reason):
    assert sts.analyse(body).reason == reason


def test_a_history_past_the_work_bounds_is_skipped_not_analysed(monkeypatch):
    body = agent([("t1", "Read", {"p": 1}, BIG), ("t2", "Read", {"p": 1}, BIG)])
    monkeypatch.setattr(sts, "MAX_MESSAGES", 3)
    assert sts.analyse(body).reason == "too_large"
    monkeypatch.setattr(sts, "MAX_MESSAGES", 4000)
    monkeypatch.setattr(sts, "MAX_SCAN", 2)
    assert sts.analyse(body).reason == "too_large"


def test_the_module_keeps_no_state_between_requests():
    body = agent([("t1", "Read", {"p": 1}, BIG), ("t2", "Read", {"p": 1}, BIG)])
    assert sts.analyse(body).row_detail() == sts.analyse(body).row_detail()
    held = [n for n, v in vars(sts).items()
            if isinstance(v, (dict, list, set)) and not n.startswith("__")]
    assert held == [], "a module-level container is a map, which the feasibility doc rules out"


def test_the_module_cannot_make_a_call_or_reach_the_routing_path():
    tree = ast.parse(APP.read_text(encoding="utf-8"))
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert imported <= {"__future__", "argparse", "dataclasses", "json", "layer_kit", "os", "sqlite3",
                        "sys", "time", "typing", "urllib.parse"}, imported


# ---- pre_forward -------------------------------------------------------------------------

DUP = agent([("t1", "Read", {"p": "SECRET-PATH-7"}, BIG), ("t2", "Read", {"p": "SECRET-PATH-7"}, BIG)])


def test_pre_forward_never_changes_or_returns_the_body():
    body, before = copy.deepcopy(DUP), copy.deepcopy(DUP)
    ctx = sts.pre_forward(body, env=SHADOW, sink=Sink())
    assert body == before and isinstance(ctx, sts.Ctx)


def test_off_reads_nothing_and_emits_nothing(monkeypatch):
    calls = []          # a raising stub would be swallowed by the fault guard, so count instead
    monkeypatch.setattr(sts, "analyse", lambda *a, **k: calls.append(1))
    s = Sink()
    assert sts.pre_forward(DUP, env={}, sink=s) is None and s.events == [] and calls == []


def test_shadow_emits_one_event_carrying_the_counts():
    s = Sink()
    sts.pre_forward(DUP, env=SHADOW, sink=s, session="sess")
    assert [(e.layer, e.mode, e.action, e.applied, e.session) for e in s.events] == [
        ("session_tool_share", "shadow", "shadow", False, "sess")]
    assert s.events[0].detail["dup_n"] == 1 and s.events[0].overhead_ms is not None


def test_on_is_treated_as_shadow_and_counted_as_unsupported():
    s = Sink()
    ctx = sts.pre_forward(DUP, env={"CHEAPER_LAYER_SESSION_TOOL_SHARE": "on"}, sink=s)
    assert [e.action for e in s.events] == ["shadow", "on_unsupported"] and ctx.mode == "on"
    assert all(e.applied is False for e in s.events)


def test_the_kill_switch_header_and_the_environment_win():
    h = {"x-cheaper-layers-off": "session_tool_share"}
    assert sts.pre_forward(DUP, headers=h, env=SHADOW) is None
    assert sts.pre_forward(DUP, env={**SHADOW, "CHEAPER_LAYERS_DISABLE": "1"}) is None


def test_another_provider_is_skipped_with_a_reason():
    s = Sink()
    ctx = sts.pre_forward(DUP, provider="openai", env=SHADOW, sink=s)
    assert ctx.obs.reason == "provider" and s.events[0].action == "skip:provider"


def test_a_fault_in_the_analysis_is_counted_and_never_raised(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(sts, "analyse", boom)
    s = Sink()
    ctx = sts.pre_forward(DUP, env=SHADOW, sink=s)
    assert ctx.obs.reason == "error:RuntimeError" and s.events[0].action == "skip:error:RuntimeError"


def test_a_two_megabyte_history_is_observed_inside_the_latency_budget():
    calls = [(f"t{i}", "Read", {"p": i}, chr(97 + i % 26) * 5000 + str(i)) for i in range(400)]
    calls.append(("tz", "Read", {"p": 0}, calls[0][3]))
    body = agent(calls)
    assert len(json.dumps(body)) > 2_000_000
    ctx = sts.pre_forward(body, env=SHADOW, sink=Sink())
    assert ctx.obs.dup_n == 1 and ctx.obs.repeat_call_n == 1 and ctx.ms < lk.LATENCY_BUDGET_MS


# ---- the ledger row ----------------------------------------------------------------------

class Rec:
    def __init__(self, fail=False):
        self.rows, self.fail = [], fail

    def __call__(self, layer, **kw):
        if self.fail:
            raise RuntimeError("db is locked")
        self.rows.append((layer, kw))


def test_a_request_with_a_tool_result_gets_one_row_and_nothing_is_avoided():
    rec, s = Rec(), Sink()
    ctx = sts.pre_forward(DUP, env=SHADOW, sink=s)
    sts.post_usage(ctx, USAGE, record_event=rec, model="claude-sonnet-5-5", sink=s)
    (layer, kw), = rec.rows
    assert layer == "session_tool_share" and kw["tokens_avoided"] == 0 and kw["tokens_spent"] == 0
    assert kw["basis"] == "shadow_estimate" and kw["request_id"] == "req_1"
    assert kw["detail"]["dup_n"] == 1 and kw["detail"]["dup_tokens_est"] == 375
    assert kw["detail"]["est_basis"] == "chars_div_4"
    assert s.events[-1].action == "recorded"


def test_a_row_holds_counts_and_names_never_tool_input_or_output():
    rec = Rec()
    sts.post_usage(sts.pre_forward(DUP, env=SHADOW), USAGE, record_event=rec, model="m")
    blob = json.dumps(rec.rows[0][1])
    assert "SECRET-PATH-7" not in blob and BIG[:40] not in blob and '"Read"' in blob


def test_a_request_the_upstream_rejected_is_not_recorded():
    rec, s = Rec(), Sink()
    ctx = sts.pre_forward(DUP, env=SHADOW)
    sts.post_usage(ctx, {**USAGE, "status": 529}, record_event=rec, model="m", sink=s)
    assert rec.rows == [] and s.events[-1].action == "skip:upstream_status"


def test_off_and_skipped_requests_write_nothing():
    rec = Rec()
    sts.post_usage(None, USAGE, record_event=rec, model="m")
    sts.post_usage(sts.pre_forward({"model": "m", "messages": []}, env=SHADOW), USAGE,
                   record_event=rec, model="m")
    assert rec.rows == []


def test_a_failing_write_is_counted_and_never_raised():
    s = Sink()
    sts.post_usage(sts.pre_forward(DUP, env=SHADOW), USAGE, record_event=Rec(fail=True),
                   model="m", sink=s)
    assert s.events[-1].action == "record_error"


def test_the_row_cannot_be_totalled_as_a_saving_and_a_replay_is_one_row(tmp_path):
    m = Metrics(str(tmp_path / "m.db"))
    ctx = sts.pre_forward(DUP, env=SHADOW)
    for _ in range(2):
        sts.post_usage(ctx, USAGE, record_event=m.record_layer_event, model="claude-sonnet-5-5")
    s = m.layer_summary()["layers"]["session_tool_share"]
    assert s["events"] == 1 and s["tokens_avoided"] == 0 and s["tokens_spent"] == 0
    assert s["dollars_avoided"] is None and s["events_unpriced"] == 0


# ---- through the seam --------------------------------------------------------------------

@pytest.fixture()
def fresh():
    ml.COUNTERS.reset()
    yield
    ml.COUNTERS.reset()


def seam(body, env, rec=None, headers=None):
    rec = rec if rec is not None else Rec()
    out, h, done = ml.apply_more(body, {"x-api-key": "t"}, req_headers=headers or {}, session="s",
                                 model="m", record_event=rec, env=env)
    return out, h, done, rec


def test_through_the_seam_the_callers_body_comes_back_and_one_row_lands(fresh):
    body = copy.deepcopy(DUP)
    out, h, done, rec = seam(body, SHADOW)
    assert out is body and h == {"x-api-key": "t"} and done is not ml._noop
    done(USAGE)
    assert [r[0] for r in rec.rows] == ["session_tool_share"]
    snap = ml.COUNTERS.snapshot()
    assert snap["session_tool_share.shadow"] == 1 and snap["session_tool_share.recorded"] == 1


def test_a_usage_the_provider_did_not_report_still_records_this_layers_row(fresh):
    _, _, done, rec = seam(copy.deepcopy(DUP), SHADOW)
    done({"status": 200, "usage_source": "estimate", "request_id": "r2"})
    assert [r[0] for r in rec.rows] == ["session_tool_share"]


def test_with_this_layer_off_it_is_never_read(fresh, monkeypatch):
    monkeypatch.setattr(sts, "analyse", lambda *a, **k: (_ for _ in ()).throw(AssertionError("read")))
    out, _, done, rec = seam(copy.deepcopy(DUP), {"CHEAPER_LAYER_BUDGET": "shadow"})
    done(USAGE)
    assert rec.rows == [] and not [k for k in ml.COUNTERS.snapshot() if k.startswith("session_tool_share")]


def test_the_kill_header_through_the_seam_is_the_shared_noop(fresh):
    body = copy.deepcopy(DUP)
    out, _, done, _ = seam(body, SHADOW, headers={"x-cheaper-layers-off": "all"})
    assert out is body and done is ml._noop


def test_a_fault_in_this_stage_is_counted_and_the_request_goes_on(fresh, monkeypatch):
    monkeypatch.setattr(sts, "pre_forward", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    body = copy.deepcopy(DUP)
    out, _, done, rec = seam(body, SHADOW)
    done(USAGE)
    assert out is body and ml.COUNTERS.snapshot()["more.error"] == 1 and rec.rows == []


def test_a_failing_ledger_write_does_not_reach_the_callback_caller(fresh):
    _, _, done, _ = seam(copy.deepcopy(DUP), SHADOW, rec=Rec(fail=True))
    assert done(USAGE) is None
    assert ml.COUNTERS.snapshot()["session_tool_share.record_error"] == 1


# ---- the report --------------------------------------------------------------------------

def test_summarize_totals_counts_and_never_calls_a_share_a_saving():
    d1 = sts.analyse(DUP).row_detail()
    d2 = sts.analyse(agent([("t1", "Read", {"p": 1}, BIG)])).row_detail()
    s = sts.summarize([json.dumps(d1), d2, "{bad json", 7])
    assert (s["requests"], s["unreadable"], s["with_dup"]) == (2, 2, 1)
    assert (s["dup_n"], s["dup_chars"], s["dup_tokens_est"], s["new_chars"]) == (1, 1500, 375, 3000)
    assert s["dup_share_of_new_chars"] == 0.5
    assert s["by_tool"] == {"Read": {"n": 1, "chars": 1500}} and s["est_basis"] == "chars_div_4"
    assert sts.summarize([])["dup_share_of_new_chars"] is None


def test_the_report_is_read_only_and_reads_this_layers_rows(tmp_path, capsys):
    m = Metrics(str(tmp_path / "m.db"))
    sts.post_usage(sts.pre_forward(DUP, env=SHADOW), USAGE, record_event=m.record_layer_event, model="m")
    m.record_layer_event("hoist", tokens_avoided=5, model="m", request_id="other")
    before = os.stat(m.db_path).st_mtime_ns
    assert sts.main(["--db", m.db_path]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["requests"] == 1 and out["dup_n"] == 1
    assert os.stat(m.db_path).st_mtime_ns == before
    assert sts.main(["--db", m.db_path, "--since", "9999999999"]) == 0
    assert json.loads(capsys.readouterr().out)["requests"] == 0
    assert sts.main(["--db", str(tmp_path / "missing.db")]) == 2
    assert "OperationalError" in capsys.readouterr().err


# ---- the registry ------------------------------------------------------------------------

@pytest.fixture()
def feature_store(tmp_path, monkeypatch):
    monkeypatch.setenv(F.STORE_ENV, str(tmp_path / "features.json"))
    monkeypatch.delenv("CHEAPER_LAYER_SESSION_TOOL_SHARE", raising=False)
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.0)
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)
    yield
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None)


def test_the_feature_offers_off_and_shadow_only_and_takes_effect_on_the_next_call(feature_store):
    f = F.BY_ID["session_tool_share"]
    assert f.states == ("off", "shadow") and f.live and f.wired and f.default == "off"
    assert f.env == "CHEAPER_LAYER_SESSION_TOOL_SHARE" and f.tier is None
    assert F.set_state("session_tool_share", "on") == (False, "bad_state")
    assert lk.layer_mode("session_tool_share") == "off"
    assert F.set_state("session_tool_share", "shadow") == (True, None)
    assert lk.layer_mode("session_tool_share") == "shadow"


# ---- review findings ----------------------------------------------------------------------

def _many(n, newest_copies, same_call=False):
    calls = [(f"t{i}", "Read", {"p": 0 if same_call else i}, f"{i:04d}" + "z" * 1400) for i in range(n)]
    calls.append(("tn", "Read", {"p": 0 if same_call else -1}, calls[newest_copies][3]))
    return agent(calls)


def test_a_duplicate_of_a_recent_result_is_found_past_the_candidate_cap():
    n = sts.MAX_CANDIDATES + 6
    assert sts.analyse(_many(n, n - 1)).dup_n == 1
    o = sts.analyse(_many(n, n - 1, same_call=True))
    assert (o.repeat_call_n, o.repeat_changed_n) == (1, 0)


def test_two_identical_calls_in_one_turn_are_not_a_changed_repeat():
    body = {"model": "m", "messages": [
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": "a", "name": "Read", "input": {"p": 1}},
            {"type": "tool_use", "id": "b", "name": "Read", "input": {"p": 1}}]},
        {"role": "user", "content": [result("a", BIG), result("b", BIG)]}]}
    o = sts.analyse(body)
    assert (o.dup_n, o.repeat_call_n, o.repeat_changed_n) == (1, 1, 0)


def test_too_many_new_results_or_too_long_an_analysis_stands_down(monkeypatch):
    body = agent([("t1", "Read", {"p": 1}, BIG)], par=[result("t2", BIG)])
    monkeypatch.setattr(sts, "MAX_NEWEST", 1)
    assert sts.analyse(body).reason == "too_large"
    monkeypatch.setattr(sts, "MAX_NEWEST", 256)
    monkeypatch.setattr(sts, "DEADLINE_MS", -1.0)
    assert sts.analyse(body).reason == "too_slow"                        # in the history
    assert sts.analyse({"model": "m", "messages": [body["messages"][-1]]}).reason == "too_slow"


def test_a_stored_tool_name_is_short_and_plain():
    name = "bad name\u00e9/" + "x" * 80
    o = sts.analyse(agent([("t1", name, {"p": 1}, BIG), ("t2", name, {"p": 2}, BIG)]))
    assert o.dups[0]["tool"] == ("bad_name__" + "x" * 80)[:sts.MAX_NAME]


def test_a_result_without_an_id_never_borrows_a_name():
    body = agent([("t1", "Read", {"p": 1}, BIG)], par=[{"type": "tool_result", "content": BIG}])
    body["messages"].insert(1, {"role": "assistant", "content": [
        {"type": "tool_use", "name": "Grep", "input": {}}]})
    assert sts.analyse(body).dups[0]["tool"] == "?"


def test_a_marker_nested_in_a_result_is_a_cache_marker():
    body = agent([("t1", "Read", {"p": 1}, [{"type": "text", "text": BIG,
                                              "cache_control": {"type": "ephemeral"}}])])
    o = sts.analyse(body)
    assert (o.cc_newest, o.cc_any) == (True, True)


def test_the_summary_totals_every_field_and_ignores_junk():
    row = {"results": 2, "new_chars": 10, "dup_n": 1, "dup_chars": 5, "dup_tokens_est": 1, "elig_n": 1,
           "elig_chars": 5, "repeat_call_n": 2, "repeat_changed_n": 1, "thinking": True, "cc_newest": True,
           "dups": [{"tool": "R" * 90, "chars": 5}]}
    junk = {"results": -3, "new_chars": True, "dup_n": "7", "thinking": "yes", "cc_newest": 1}
    s = sts.summarize([row, junk])
    assert {k: s[k] for k in row if k not in ("thinking", "cc_newest", "dups")} == {
        k: v for k, v in row.items() if k not in ("thinking", "cc_newest", "dups")}
    assert (s["requests"], s["thinking_requests"], s["cc_newest_requests"]) == (2, 1, 1)
    assert s["by_tool"] == {"R" * sts.MAX_NAME: {"n": 1, "chars": 5}}


def test_the_report_reads_only_its_own_rows_and_creates_nothing(tmp_path, capsys):
    m = Metrics(str(tmp_path / "m.db"))
    sts.post_usage(sts.pre_forward(DUP, env=SHADOW), USAGE, record_event=m.record_layer_event, model="m")
    m.record_layer_event("hoist", tokens_avoided=5, model="m", request_id="o", detail={"dup_n": 9})
    assert sts.main(["--db", m.db_path]) == 0
    out = json.loads(capsys.readouterr().out)
    assert (out["requests"], out["dup_n"], out["unreadable"]) == (1, 1, 0)
    assert sts.main(["--db", str(tmp_path / "missing.db")]) == 2
    assert not (tmp_path / "missing.db").exists()


def test_a_fault_in_this_layers_callback_does_not_skip_the_rest(fresh, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(sts, "post_usage", boom)
    _, _, done, _ = seam(copy.deepcopy(DUP), SHADOW)
    done({"status": 200, "usage_source": "estimate"})
    snap = ml.COUNTERS.snapshot()
    assert snap["more.record_error"] == 1 and snap["more.usage_unreported"] == 1
