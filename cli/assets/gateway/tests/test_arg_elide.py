"""arg_elide: a shadow library that proposes dropping never-used optional tool parameters.

The floor is the spec's own test (an unused optional argument is omitted from the proposal, a used
one is kept, required and user-named ones never go, every elision is logged). The rest pin what
makes the layer honest on this wire: it never edits a request, it prices the cache break a change
of the set causes, it stores no tool or parameter name, and it reads usage from the body alone.
"""

import copy
import json
import sqlite3

import pytest

import arg_elide as ae
import layer_kit as lk

SHADOW = {"CHEAPER_LAYER_ARG_ELIDE": "shadow"}
ON = {"CHEAPER_LAYER_ARG_ELIDE": "on"}
USAGE = {"status": 200, "usage_source": "body", "request_id": "req_1", "input_tokens": 120,
         "cache_read": 50000, "cache_create_5m": 0, "cache_create_1h": 0}


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    """`layer_mode` answers `off` for a name that is not in `LAYERS`; the registration is its own
    last commit, so the tests register the name for themselves (and still pass once it is there)."""
    if "arg_elide" not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + ("arg_elide",))
    ae.COUNTERS.reset()
    yield


def tool(name, props, required=(), **extra):
    return {"name": name, "description": "d", "input_schema": {
        "type": "object", "properties": props, "required": list(required)}, **extra}


BASH = tool("Bash", {"command": {"type": "string"}, "timeout": {"type": "number", "description": "ms"},
                     "run_in_background": {"type": "boolean", "description": "run it in the background"},
                     "description": {"type": "string", "description": "what the command does"}},
            ["command"])
READ = tool("Read", {"file_path": {"type": "string"}, "offset": {"type": "number"},
                     "limit": {"type": "number"}}, ["file_path"])


def hist(n, tools=None, inputs=None, text=lambda i: f"step {i}", name="Bash", **top):
    """The body a client sends on its (n+1)th call: a user turn, then n rounds of a Bash call and
    the user turn that carries its result (and a line of the user's own text). Roles alternate."""
    msgs = [{"role": "user", "content": [{"type": "text", "text": text(0)}]}]
    for i in range(n):
        inp = inputs(i) if inputs else {"command": "ls"}
        msgs += [{"role": "assistant", "content": [{"type": "tool_use", "id": f"t{i}", "name": name,
                                                    "input": inp}]},
                 {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}",
                                               "content": "ok"}, {"type": "text", "text": text(i + 1)}]}]
    body = {"model": "claude-x", "max_tokens": 1024, "tools": tools or [BASH, READ], "messages": msgs}
    body.update(top)
    return body


def elided(body, **kw):
    return ae.analyze(body, **kw).plan.elided


# ------------------------------------------------------------------------ the spec floor


def test_an_unused_optional_is_proposed_and_a_used_one_is_kept():
    b = hist(10, inputs=lambda i: {"command": "ls", "timeout": 5} if i == 4 else {"command": "ls"})
    assert elided(b) == {"Bash": ("description", "run_in_background")}


def test_a_required_parameter_is_never_proposed_even_when_no_call_used_it():
    b = hist(10, inputs=lambda i: {})
    got = elided(b)["Bash"]
    assert "command" not in got and set(got) == {"timeout", "run_in_background", "description"}


def test_a_parameter_the_user_named_is_kept():
    b = hist(10, text=lambda i: "please use run_in_background" if i == 2 else f"step {i}")
    assert elided(b) == {"Bash": ("description", "timeout")}


def test_the_user_naming_it_is_case_insensitive_and_a_tool_result_never_counts():
    b = hist(10, text=lambda i: "Set TIMEOUT low" if i == 1 else f"step {i}")
    assert "timeout" not in elided(b)["Bash"]
    b = hist(10)
    b["messages"][2]["content"][0]["content"] = "mention run_in_background and timeout here"
    assert set(elided(b)["Bash"]) == {"description", "run_in_background", "timeout"}


def test_the_tool_choice_tool_is_left_alone():
    b = hist(10, tool_choice={"type": "tool", "name": "Bash"})
    assert elided(b) == {}
    assert ae.analyze(b).plan.skipped == {"tool_choice": 1}


def test_every_elision_is_logged_by_hash_and_counter_and_never_by_name():
    sink = []
    b = hist(10)
    out, hd, done = ae.shadow(b, {}, req_headers={}, session="s", model="m", env=SHADOW,
                              record_event=lambda layer, **kw: sink.append((layer, kw)))
    done(USAGE)
    layer, kw = sink[0]
    assert layer == "arg_elide" and kw["detail"]["n_el"] == 3 and len(kw["detail"]["top"]) == 3
    assert ae.COUNTERS.snapshot()["params_proposed"] == 3
    assert ae.COUNTERS.snapshot()["recorded"] == 1
    blob = json.dumps(kw)
    for secret in ("Bash", "timeout", "run_in_background", "description", "tool_use", "step "):
        assert secret not in blob


def test_the_evidence_floor_is_a_minimum_number_of_calls():
    assert elided(hist(7)) == {} and ae.analyze(hist(8)).plan.n_elided == 3
    assert elided(hist(3), min_calls=3) != {}
    assert ae.analyze(hist(8), env={ae.ENV_MIN_CALLS: "9"}).plan.n_elided == 0
    assert ae._min_calls(1) == 2 and ae._min_calls(10**6) == 200 and ae._min_calls("x") == 8


# ------------------------------------------------------------------------ the proposal


def test_the_proposal_drops_only_the_elided_keeps_the_rest_and_never_edits_the_body():
    b = hist(10)
    before = copy.deepcopy(b)
    new = ae.propose(b, ae.analyze(b).plan)
    assert b == before
    assert list(new[0]["input_schema"]["properties"]) == ["command"]
    assert new[0]["input_schema"]["required"] == ["command"] and new[0]["name"] == "Bash"
    assert new[1] is b["tools"][1]                    # an untouched tool is the caller's own object
    assert ae.propose(b, ae.analyze(hist(3)).plan) is None


def test_the_remaining_properties_keep_their_order():
    t = tool("T", {"a": {"type": "string"}, "b": {"type": "string"}, "c": {"type": "string"},
                   "d": {"type": "string"}}, ["a"])
    b = hist(9, tools=[t], name="T", inputs=lambda i: {"a": 1, "c": 1})
    new = ae.propose(b, ae.analyze(b).plan)
    assert list(new[0]["input_schema"]["properties"]) == ["a", "c"]


@pytest.mark.parametrize("mut,why", [
    (lambda t: t.update(strict=True), "strict"),
    (lambda t: t.update(type="bash_20250124"), "server_tool"),
    (lambda t: t["input_schema"].update(anyOf=[{"required": ["timeout"]}]), "combinators"),
    (lambda t: t["input_schema"].update({"$ref": "#/defs/x"}), "combinators"),
    (lambda t: t["input_schema"]["properties"].update(x={"$ref": "#/properties/timeout"}), "unsafe_schema"),
    (lambda t: t["input_schema"].update(required="command"), "bad_required"),
    (lambda t: t["input_schema"].update(properties={}), "no_properties"),
])
def test_a_tool_the_layer_cannot_prove_safe_is_left_alone(mut, why):
    t = copy.deepcopy(BASH)
    mut(t)
    a = ae.analyze(hist(10, tools=[t, READ]))
    assert a.plan.elided == {} and a.plan.skipped.get(why) == 1


@pytest.mark.parametrize("mut,why", [
    (lambda b: b["tools"].append({"name": "S", "defer_loading": True, "input_schema": {}}), "client_defers"),
    (lambda b: b["tools"].append({"type": "tool_search_tool_bm25_20251119", "name": "ts"}), "client_defers"),
    (lambda b: b.update(tools=[]), "no_tools"),
    (lambda b: b.update(tools="x"), "no_tools"),
    (lambda b: b.pop("tools"), "no_tools"),
    (lambda b: b.update(messages="x"), "no_messages"),
])
def test_a_request_the_layer_must_not_touch_is_skipped_whole(mut, why):
    b = hist(10, tools=[copy.deepcopy(BASH)])
    mut(b)
    a = ae.analyze(b)
    assert a.plan.skip == why and a.plan.n_elided == 0


def test_two_tools_with_one_name_are_both_left_alone():
    a = ae.analyze(hist(10, tools=[copy.deepcopy(BASH), copy.deepcopy(BASH)]))
    assert a.plan.elided == {} and a.plan.skipped.get("dup_name") == 1


def test_a_call_with_a_non_object_input_removes_the_tools_evidence():
    b = hist(10)
    b["messages"][1]["content"][0]["input"] = "oops"
    assert elided(b) == {}


def test_an_oversized_history_is_skipped_not_guessed(monkeypatch):
    monkeypatch.setattr(ae, "MAX_USER_CHARS", 50)
    assert ae.analyze(hist(10, text=lambda i: "x" * 20)).plan.skip == "too_large"
    monkeypatch.undo()
    monkeypatch.setattr(ae, "MAX_BLOCKS", 5)
    assert ae.analyze(hist(10)).plan.skip == "too_large"
    monkeypatch.undo()
    monkeypatch.setattr(ae, "MAX_MESSAGES", 5)
    assert ae.analyze(hist(10)).plan.skip == "too_large"


# ------------------------------------------------------- the cache break: a change of the set


def test_changed_is_true_only_on_the_turn_the_proposed_set_moves():
    seq = [ae.analyze(hist(n)) for n in range(1, 14)]
    flags = [a.changed for a in seq]
    assert flags.count(True) == 1 and flags[7] is True        # the 8th call crosses the floor
    assert seq[-1].breaks == 1 and seq[0].breaks == 0


def test_a_late_use_restores_the_parameter_and_counts_as_regret():
    b = hist(12, inputs=lambda i: {"command": "ls", "timeout": 1} if i == 10 else {"command": "ls"})
    a = ae.analyze(b)
    assert a.plan.elided == {"Bash": ("description", "run_in_background")}
    assert (a.breaks, a.restores, a.regret) == (2, 1, 1)


def test_changed_agrees_with_recomputing_the_previous_request():
    inputs = lambda i: {"command": "ls", "timeout": 1} if i == 10 else {"command": "ls"}  # noqa: E731
    for n in range(2, 15):
        cur, prev = ae.analyze(hist(n, inputs=inputs)), ae.analyze(hist(n - 1, inputs=inputs))
        assert cur.changed == (cur.plan.elided != prev.plan.elided), n


def test_a_long_history_is_evaluated_at_its_last_two_requests_only(monkeypatch):
    monkeypatch.setattr(ae, "MAX_REPLAY_STEPS", 3)
    a = ae.analyze(hist(8))
    assert a.breaks is None and a.changed is True and a.steps == 1
    assert ae.analyze(hist(10)).changed is False


def test_the_analysis_is_a_pure_function_of_the_body():
    b = hist(11)
    before = copy.deepcopy(b)
    first = ae.analyze(b)
    assert ae.analyze(b) == first and b == before


# ------------------------------------------------------------------------ the accounting


def test_estimate_known_answers_for_every_class_of_call():
    e = ae.estimate(1000, False, {"cache_read": 80000, "input_tokens": 50})
    assert (e.klass, e.gross, e.brk, e.net, e.avoided, e.spent, e.input_total) == (
        "read", 100, 0, 100, 100, 0, 80050)
    e = ae.estimate(1000, True, {"cache_read": 80000, "input_tokens": 50})
    assert (e.brk, e.net, e.avoided, e.spent) == (92000, -91900, 0, 91900)      # (1.25 - 0.1) x 80000
    assert ae.estimate(1000, True, {"cache_read": 80000, "cache_create_1h": 10}).brk == 152000  # (2 - 0.1)
    e = ae.estimate(1000, True, {"cache_read": 0, "cache_create_5m": 9000})
    assert (e.klass, e.gross, e.brk) == ("write5m", 1250, 0)                  # no cache to lose
    assert ae.estimate(1000, False, {"cache_read": 0}).gross == 1000          # uncached input
    assert ae.estimate(1000, False, {"cache_read": 0, "cache_create_1h": 5}).klass == "write1h"


@pytest.mark.parametrize("u", [None, "x", {}, {"input_tokens": 5}, {"cache_read": True},
                               {"cache_read": -1}, {"cache_read": "9"}])
def test_an_unreported_cache_read_is_unknown_never_zero(u):
    assert ae.estimate(1000, True, u) is None


def test_calls_to_repay_known_answers():
    assert ae.calls_to_repay(300, 100000) == 3834           # ceil(1.15 x 100000 / (0.1 x 300))
    assert ae.calls_to_repay(1000, 80000, 2.0) == 1520
    assert ae.calls_to_repay(0, 5) is None and ae.calls_to_repay(5, 0) is None


def test_the_live_shape_puts_a_net_loss_in_spent_and_the_shadow_shape_puts_zero():
    loss = ae.estimate(1000, True, {"cache_read": 80000})
    gain = ae.estimate(1000, False, {"cache_read": 80000})
    kw = dict(model="m", request_id="r", session="s", detail={})
    live_loss = ae.record_kwargs(loss, live=True, **kw)
    assert (live_loss["tokens_avoided"], live_loss["tokens_spent"]) == (0, 91900)
    live_gain = ae.record_kwargs(gain, live=True, **kw)
    assert (live_gain["tokens_avoided"], live_gain["tokens_spent"], live_gain["basis"]) == (
        100, 0, "net_cache_estimate")
    for est in (loss, gain):
        sh = ae.record_kwargs(est, live=False, **kw)
        assert (sh["tokens_avoided"], sh["tokens_spent"], sh["basis"]) == (0, 0, "shadow_estimate")


def test_summarise_details_reads_rows_back_and_counts_the_unreadable():
    rows = [{"v": 1, "net": -50, "gross": 10, "brk": 60, "el_tok": 100, "inp": 1000, "changed": True},
            json.dumps({"v": 1, "net": 20, "gross": 20, "brk": 0, "el_tok": 100, "inp": 1000, "regret": 1}),
            "{broken", {"v": 2, "net": 1}, 7]
    s = ae.summarise_details(rows)
    assert (s["rows"], s["unreadable"], s["net"], s["net_loss_rows"], s["changed_rows"],
            s["regret_rows"], s["input_tokens"]) == (2, 3, -30, 1, 1, 1, 2000)
    assert s["share_of_input_in_rows"] == -0.015


# ------------------------------------------------------------------------ the seam shape


def run(b, env=SHADOW, headers=None, usage=USAGE, **kw):
    sink = []
    h = {"h": 1}
    out, hd, done = ae.shadow(b, h, req_headers=headers or {}, session="s", model="claude-opus-4-8",
                              env=env, record_event=lambda layer, **k: sink.append((layer, k)), **kw)
    if usage is not None:
        done(usage)
    return out, hd, h, sink


def test_off_by_default_does_no_work_and_returns_the_same_objects():
    b = hist(10)
    out, hd, h, sink = run(b, env={})
    assert out is b and hd is h and sink == [] and ae.COUNTERS.snapshot() == {}


def test_shadow_and_on_never_change_the_request_and_on_is_counted_as_shadow():
    for env in (SHADOW, ON):
        b = hist(10)
        before = copy.deepcopy(b)
        out, hd, h, sink = run(b, env)
        assert out is b and hd is h and b == before and len(sink) == 1
    assert ae.COUNTERS.snapshot()["mode.on"] == 1 and ae.COUNTERS.snapshot()["mode.shadow"] == 1


def test_a_family_other_than_anthropic_is_left_alone():
    out, hd, h, sink = run(hist(10), family="openai")
    assert sink == [] and ae.COUNTERS.snapshot() == {}


@pytest.mark.parametrize("env,headers", [
    ({**SHADOW, "CHEAPER_LAYERS_DISABLE": "1"}, {}),
    (SHADOW, {"x-cheaper-layers-off": "all"}),
    (SHADOW, {"x-cheaper-layers-off": "arg_elide"}),
    (SHADOW, {"x-cheaper-layers-off": "hoist, arg_elide"}),
    ({"CHEAPER_LAYER_ARG_ELIDE": "bogus"}, {}),
])
def test_every_kill_switch_stops_the_layer_before_any_work(env, headers):
    out, hd, h, sink = run(hist(10), env, headers)
    assert sink == [] and ae.COUNTERS.snapshot() == {}


def test_a_kill_header_for_another_layer_does_not_stop_it():
    out, hd, h, sink = run(hist(10), SHADOW, {"x-cheaper-layers-off": "hoist"})
    assert len(sink) == 1


def test_a_shadow_row_writes_zero_in_both_columns_and_the_net_in_detail():
    out, hd, h, sink = run(hist(8))                    # the 8th call: the set moves this turn
    layer, kw = sink[0]
    assert layer == "arg_elide" and kw["basis"] == "shadow_estimate" and kw["token_class"] == "in_tok"
    assert (kw["tokens_avoided"], kw["tokens_spent"]) == (0, 0)
    assert (kw["request_id"], kw["session"], kw["model"]) == ("req_1", "s", "claude-opus-4-8")
    d = kw["detail"]
    assert d["changed"] is True and d["brk"] == 57500 and d["net"] == d["gross"] - 57500 < 0
    assert d["klass"] == "read" and d["repay"] > 1000 and d["inp"] == 50120


def test_a_steady_turn_records_a_small_gain_and_no_break():
    out, hd, h, sink = run(hist(12))
    d = sink[0][1]["detail"]
    assert d["changed"] is False and d["brk"] == 0 and d["net"] == d["gross"] > 0
    assert ae.COUNTERS.snapshot()["class.read"] == 1


def test_a_change_on_a_cold_cache_costs_nothing_and_is_counted_as_a_write_call():
    cold = {**USAGE, "cache_read": 0, "cache_create_5m": 9000}
    out, hd, h, sink = run(hist(8), usage=cold)         # the set moves, but the prefix is rewritten anyway
    d = sink[0][1]["detail"]
    assert d["changed"] is True and d["brk"] == 0 and d["klass"] == "write5m" and d["net"] == d["gross"] > 0
    assert ae.COUNTERS.snapshot()["class.write5m"] == 1


@pytest.mark.parametrize("u", [None, {}, {"status": 500, "usage_source": "body", "cache_read": 5},
                               {"status": 200, "usage_source": "estimate", "cache_read": 5},
                               {"status": 200, "usage_source": "body"}, "x"])
def test_unreported_usage_records_nothing_and_is_counted(u):
    b = hist(10)
    out, hd, done = ae.shadow(b, {}, req_headers={}, env=SHADOW, record_event=lambda *a, **k: 1 / 0)
    done(u)
    assert ae.COUNTERS.snapshot()["usage_unreported"] == 1 and "record_error" not in ae.COUNTERS.snapshot()


def _thinking_in_history(b):
    b["messages"][1]["content"].insert(0, {"type": "thinking", "thinking": "", "signature": "x"})


@pytest.mark.parametrize("name,mut", [
    ("thinking", _thinking_in_history),
    ("thinking", lambda b: b.update(thinking={"type": "enabled", "budget_tokens": 1024})),
    ("context_management", lambda b: b.update(context_management={"edits": []})),
])
def test_a_request_a_live_edit_must_stand_down_on_is_counted_and_not_recorded(name, mut):
    b = hist(10)
    mut(b)
    out, hd, h, sink = run(b)
    snap = ae.COUNTERS.snapshot()
    assert sink == [] and snap["blocked." + name] == 1
    assert snap["elidable_blocked_tokens_est_sum"] > 0 and "elidable_tokens_est_sum" not in snap


@pytest.mark.parametrize("b", [
    None, [], "x", {}, {"tools": 5}, {"tools": [1, None, "x"], "messages": [None, 5, {"role": "user"}]},
    {"tools": [{"name": ["x"], "input_schema": {"properties": {"p": 1}}}], "messages": []},
    {"tools": [{"name": "t", "input_schema": {"properties": {"p": {}}, "required": [1]}}],
     "messages": [{"role": "assistant", "content": [{"type": "tool_use", "name": "t", "input": {}}]}] * 9},
    {"tools": [{"name": "t", "input_schema": {"properties": {"p": {}}}}], "tool_choice": 7,
     "messages": [{"role": "user", "content": 5}, {"role": "assistant", "content": "x"}]},
])
def test_garbage_in_never_raises_and_the_same_object_comes_back(b):
    out, hd, h, sink = run(b, usage=None)
    assert out is b
    hd2 = ae.shadow(b, {}, req_headers=None, env=SHADOW, record_event=None)[2]
    hd2(USAGE)
    hd2("not a mapping")


def test_a_failing_ledger_never_reaches_the_caller():
    def boom(*a, **k):
        raise RuntimeError("ledger down")
    out, hd, done = ae.shadow(hist(10), {}, req_headers={}, env=SHADOW, record_event=boom)
    done(USAGE)
    assert ae.COUNTERS.snapshot()["record_error"] == 1


def test_detail_stays_under_the_ledger_cut_and_holds_no_names():
    tools = [tool(f"secret_tool_{i}", {f"secret_param_{j}": {"type": "string"} for j in range(40)},
                  ["secret_param_0"]) for i in range(30)]
    out, hd, h, sink = run(hist(10, tools=tools, name="secret_tool_3"))
    detail = sink[0][1]["detail"]
    blob = json.dumps(detail, sort_keys=True, separators=(",", ":"))
    assert len(blob) < ae.DETAIL_MAX_CHARS and "secret_" not in blob
    assert detail["n_el"] == 39 and len(detail["top"]) == ae.DETAIL_TOP


def test_through_the_real_ledger_a_shadow_row_adds_nothing_to_layer_savings(tmp_path):
    from metrics import Metrics
    m = Metrics(str(tmp_path / "metrics.db"))
    out, hd, done = ae.shadow(hist(8), {}, req_headers={}, session="s", model="claude-opus-4-8",
                              env=SHADOW, record_event=m.record_layer_event)
    done(USAGE)
    s = m.layer_summary()["layers"]["arg_elide"]
    assert (s["events"], s["tokens_avoided"], s["tokens_spent"]) == (1, 0, 0)
    assert s["dollars_avoided"] in (None, 0, 0.0)
    c = sqlite3.connect(m.db_path)
    try:
        (detail,) = c.execute("SELECT detail FROM layer_events WHERE layer = 'arg_elide'").fetchone()
    finally:
        c.close()
    d = json.loads(detail)                              # whole, not cut at the ledger's 2000 characters
    r = ae.summarise_details([detail])
    assert r["rows"] == 1 and r["net"] == d["net"] < 0 and r["net_loss_rows"] == 1


def test_p95_overhead_on_a_large_history_is_under_the_critical_path_budget():
    tools = [tool(f"t{i}", {f"p{j}": {"type": "string", "description": "x" * 80} for j in range(15)},
                  ["p0"]) for i in range(60)]
    b = hist(300, tools=tools, name="t7")               # 601 messages, 301 user turns, 900 properties
    ms = []
    for _ in range(15):
        with lk.timed() as t:
            a = ae.analyze(b)
        ms.append(t.ms)
    assert a.plan.n_elided == 14 and a.steps == 301
    assert lk.p95(ms) < lk.LATENCY_BUDGET_MS


# ------------------------------------------------------- real tool definitions (this session's own)

_BASH_DESC = ("Clear, concise description of what this command does in active voice. Never use words "
              "like \"complex\" or \"risk\" in the description - just describe what it does.\n\nSay what "
              "the command does in plain words: do not echo the command's text, its flags, or file paths "
              "- the user reads this description, often without seeing the command.\n\nFor simple "
              "commands (git, npm, standard CLI tools), keep it brief (5-10 words):\n- ls \u2192 \"List "
              "files in current directory\"\n- git status \u2192 \"Show working tree status\"\n- npm "
              "install \u2192 \"Install package dependencies\"\n\nFor commands that are harder to parse "
              "at a glance (piped commands, obscure flags, etc.), add enough context to clarify what it "
              "does:\n- find . -name \"*.tmp\" -exec rm {} \\; \u2192 \"Find and delete all .tmp files "
              "recursively\"\n- git reset --hard origin/main \u2192 \"Discard all local changes and match "
              "remote main\"\n- curl -s url | jq '.data[]' \u2192 \"Fetch JSON from URL and extract data "
              "array elements\"")
SESSION_TOOLS = [
    tool("Bash", {
        "command": {"description": "The command to execute", "type": "string"},
        "dangerouslyDisableSandbox": {"description": "Set this to true to dangerously override sandbox "
                                      "mode and run commands without sandboxing.", "type": "boolean"},
        "description": {"description": _BASH_DESC, "type": "string"},
        "run_in_background": {"description": "Set this to true to run this command in the background.",
                              "type": "boolean"},
        "timeout": {"description": "Optional timeout in milliseconds (max 600000 for a foreground "
                    "command)", "type": "number"}}, ["command"]),
    tool("Read", {
        "allow_large": {"description": "Set to true to read a text file, or a line range of one, that is "
                        "over the usual size limits, up to what still fits in your context. Only use this "
                        "when you genuinely need all of it or the user asked for the whole file; otherwise "
                        "read it in parts with offset and limit, or search it.", "type": "boolean"},
        "file_path": {"description": "The absolute path to the file to read", "type": "string"},
        "limit": {"description": "The number of lines to read. Only provide if the file is too large to "
                  "read at once.", "exclusiveMinimum": 0, "maximum": 9007199254740991, "type": "integer"},
        "offset": {"description": "The line number to start reading from. Only provide if the file is too "
                   "large to read at once", "maximum": 9007199254740991, "minimum": 0, "type": "integer"},
        "pages": {"description": "Page range for PDF files (e.g., \"1-5\", \"3\", \"10-20\"). Only "
                  "applicable to PDF files. Maximum 20 pages per request.", "type": "string"}},
         ["file_path"]),
    tool("Edit", {
        "file_path": {"description": "The absolute path to the file to modify", "type": "string"},
        "new_string": {"description": "The text to replace it with (must be different from old_string)",
                       "type": "string"},
        "old_string": {"description": "The text to replace", "type": "string"},
        "replace_all": {"default": False, "description": "Replace all occurrences of old_string "
                        "(default false)", "type": "boolean"}}, ["file_path", "old_string", "new_string"]),
    tool("Write", {
        "content": {"description": "The content to write to the file", "type": "string"},
        "file_path": {"description": "The absolute path to the file to write (must be absolute, not "
                      "relative)", "type": "string"}}, ["file_path", "content"]),
]


def session_body(rounds):
    """Each of the four tools called `rounds` times with required arguments only."""
    calls = [("Bash", {"command": "x"}), ("Read", {"file_path": "/a"}),
             ("Edit", {"file_path": "/a", "old_string": "a", "new_string": "b"}),
             ("Write", {"file_path": "/a", "content": "c"})]
    msgs, n = [{"role": "user", "content": [{"type": "text", "text": "go"}]}], 0
    for _ in range(rounds):
        for name, inp in calls:
            msgs += [{"role": "assistant", "content": [{"type": "tool_use", "id": f"t{n}", "name": name,
                                                        "input": inp}]},
                     {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{n}",
                                                   "content": "ok"}]}]
            n += 1
    return {"model": "claude-x", "max_tokens": 1024, "tools": copy.deepcopy(SESSION_TOOLS),
            "messages": msgs}


def test_this_sessions_own_four_tools_have_nine_optional_parameters_worth_a_few_hundred_tokens():
    p = ae.analyze(session_body(9)).plan
    assert (p.n_eligible, p.n_candidates, p.n_elided) == (4, 9, 9) and "Write" not in p.elided
    assert 300 <= p.est_tokens <= 800
    assert p.est_tokens <= p.candidate_tokens <= p.tools_tokens
    assert ae.analyze(session_body(7)).plan.n_elided == 0


def test_the_repay_horizon_grows_with_the_prefix_and_shrinks_with_the_saving():
    assert ae.calls_to_repay(500, 200000) > ae.calls_to_repay(500, 50000)
    assert ae.calls_to_repay(2000, 50000) < ae.calls_to_repay(500, 50000)
    assert ae.calls_to_repay(500, 50000, 2.0) > ae.calls_to_repay(500, 50000, 1.25)
