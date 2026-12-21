"""Tests for the tool-traffic layers: tool_batch, default_elide, incremental_tools, tool_compress,
result_fingerprint, fragment_cache, skeleton_reuse, request_collapse, model_race (shadow recorders and
libraries) and result_hash (a body rewrite). Every expected number is derived by hand from the fixture.
No pytest fixtures: a plain stub runner can call every test_ function."""

import copy
import json

import default_elide as m_de
import fragment_cache as m_fc
import incremental_tools as m_it
import layer_catalog
import layer_kit as lk
import model_race as m_mr
import request_collapse as m_rc
import result_fingerprint as m_rf
import result_hash as m_rh
import skeleton_reuse as m_sr
import tool_batch as m_tb
import tool_compress as m_tc
import tool_layer_core as core

MODEL = "claude-sonnet-4-5"


def use(i, name, inp):
    return {"type": "tool_use", "id": i, "name": name, "input": inp}


def res(i, text, **kw):
    return {"type": "tool_result", "tool_use_id": i, "content": text, **kw}


def conv(turns, system=None, tools=None, human="please do the task", dangling=None, model=MODEL):
    """turns: [(id, name, input, result text)]. Each call is its own assistant turn, each result its own user turn."""
    msgs = [{"role": "user", "content": human}]
    for i, name, inp, text in turns:
        msgs.append({"role": "assistant", "content": [use(i, name, inp)]})
        msgs.append({"role": "user", "content": [res(i, text)]})
    if dangling:
        msgs.append({"role": "assistant", "content": [dangling]})
    b = {"model": model, "max_tokens": 64, "messages": msgs}
    if system is not None:
        b["system"] = system
    if tools:
        b["tools"] = tools
    return b


def run(mod, body, mode="shadow", **kw):
    sink = lk.MemorySink()
    env = {"CHEAPER_LAYER_" + mod.LAYER.upper(): mode}
    out, ctx = mod.pre_forward(body, sink=sink, env=env, model=MODEL, session="s1", **kw)
    return out, ctx, sink.by_layer(mod.LAYER)


def para(tag, n=8):
    return " ".join("%s%03d" % (tag, i) for i in range(n * 4)) + "."      # ~ 4*n words, well over 40 tokens


SHADOW_MODS = (m_tb, m_de, m_it, m_tc, m_rf, m_fc, m_sr, m_rc, m_mr)


def test_catalog_rows_exist_once_in_group_tools():
    ids = [m.LAYER for m in SHADOW_MODS] + ["result_hash"]
    for i in ids:
        assert layer_catalog.NAMES.count(i) == 1 and i in lk.LAYERS
        assert layer_catalog.BY_ID[i]["group"] == "Tools"
        assert layer_catalog.load(i) is not None
    assert layer_catalog.BY_ID["result_hash"]["kind"] == "code"
    assert all(layer_catalog.BY_ID[m.LAYER]["kind"] == "advise" for m in SHADOW_MODS)


def test_off_reads_nothing_and_returns_the_same_body():
    b = conv([("a", "Bash", {"c": "ls"}, "x")])
    for m in SHADOW_MODS + (m_rh,):
        out, ctx, evs = run(m, b, mode="off")
        assert out is b and ctx is None and evs == []


def test_every_shadow_recorder_returns_the_callers_body_in_shadow_and_on():
    b = conv([("a", "Bash", {"c": "ls"}, "x" * 9000), ("b", "Bash", {"c": "ls"}, "x" * 9000)])
    snap = copy.deepcopy(b)
    for m in SHADOW_MODS:
        for mode in ("shadow", "on"):
            out, ctx, evs = run(m, b, mode=mode)
            assert out is b and b == snap, m.LAYER
            assert ctx.mode == mode and ctx.applied is False
            assert len(evs) == 1 and evs[0].applied is False and evs[0].est_tokens_avoided is None


def test_non_anthropic_and_malformed_bodies_are_skipped_not_raised():
    for m in SHADOW_MODS:
        out, ctx = m.pre_forward({"no": "messages"}, env={"CHEAPER_LAYER_" + m.LAYER.upper(): "shadow"})
        assert ctx.result.reason == "shape" and ctx.result.would == 0
        out, ctx = m.pre_forward(conv([]), provider="openai", env={"CHEAPER_LAYER_" + m.LAYER.upper(): "shadow"})
        assert ctx.result.reason == "shape"


def test_walk_protects_cache_control_errors_unresolved_orphans_and_never_reads_user_text():
    b = conv([("a", "Bash", {"c": "1"}, "t1"), ("b", "Bash", {"c": "2"}, "t2")], dangling=use("z", "Bash", {"c": "3"}))
    b["messages"][2]["content"][0]["cache_control"] = {"type": "ephemeral"}
    b["messages"][4]["content"][0]["is_error"] = True
    b["messages"].insert(1, {"role": "user", "content": [res("ghost", "orphan text")]})
    recs = core.walk(b)
    why = {(r.kind, r.id): r.protected for r in recs}
    assert why[("tool_use", "z")] == "unresolved" and why[("tool_result", "ghost")] == "orphan"
    assert why[("tool_result", "a")] == "cache_control"
    assert [r.protected for r in recs if r.kind == "tool_result" and r.id == "b"] == ["error"]
    assert all(r.kind in ("tool_use", "tool_result") for r in recs) and len(recs) >= 5


def test_tool_batch_handles_independent_pairs_and_leaves_dependent_ones():
    seq = []
    for k in range(2):
        seq += [("a%d" % k, "search", {"q": "alpha%d" % k}, "found nothing relevant"),
                ("b%d" % k, "fetch", {"id": "zz%d99" % k}, "page body")]
    _o, ctx, evs = run(m_tb, conv(seq))
    # pairs (search,fetch) x2 are independent, support 2 -> 2 turns; (fetch,search) is seen once -> not batchable
    assert ctx.result.would == 2 and evs[0].action == "shadow"
    dep = [("a0", "search", {"q": "x"}, "the id is zz999 here"), ("b0", "fetch", {"id": "zz999"}, "p"),
           ("a1", "search", {"q": "y"}, "the id is zz888 here"), ("b1", "fetch", {"id": "zz888"}, "p")]
    _o, ctx, evs = run(m_tb, conv(dep))
    assert ctx.result.would == 0 and ctx.result.detail["dependent_pairs"] >= 2 and evs[0].action.startswith("skip")


def test_tool_batch_never_pairs_a_call_with_an_unresolved_one():
    seq = [("a0", "search", {"q": "p0"}, "r0"), ("b0", "fetch", {"id": "k0001"}, "r"),
           ("a1", "search", {"q": "p1"}, "r1")]
    b = conv(seq, dangling=use("b1", "fetch", {"id": "k0002"}))
    assert m_tb.batchable(core.walk(b), 1).get(("search", "fetch")) == [1, 0]     # the dangling call is not paired


TOOLS = [{"name": "fetch", "input_schema": {"properties": {"limit": {"default": 10}, "q": {"default": "a"}},
                                              "required": ["q"]}}]


def test_default_elide_handles_an_always_default_argument_and_leaves_required_and_varying():
    calls = [("c%d" % i, "fetch", {"limit": 10, "q": "w%d" % i}, "r") for i in range(3)]
    _o, ctx, _e = run(m_de, conv(calls, tools=TOOLS))
    assert ctx.result.would == 1 and ctx.result.est_tokens > 0                    # `limit` only; `q` is required
    varying = calls[:2] + [("c9", "fetch", {"limit": 5, "q": "z"}, "r")]
    assert run(m_de, conv(varying, tools=TOOLS))[1].result.would == 0
    assert run(m_de, conv(calls[:2], tools=TOOLS))[1].result.would == 0           # under MIN_CALLS


def test_incremental_tools_handles_a_big_result_and_leaves_small_atomic_and_missing_tools():
    big = "row %d of a long table of output\n" * 1
    text = "".join("row %04d of a long table of output\n" % i for i in range(300))   # ~11k chars, ~3.2k tokens
    _o, ctx, _e = run(m_it, conv([("a", "Bash", {"command": "ls -la"}, text)]))
    assert ctx.result.would == 1 and ctx.result.est_tokens > 2900
    assert run(m_it, conv([("a", "Bash", {"command": "ls"}, "short")]))[1].result.would == 0
    assert run(m_it, conv([("a", "Edit", {"file_path": "f"}, text)]))[1].result.would == 0     # atomic tool
    man = m_it.manifest(json.dumps({"k1": 1, "k2": [1, 2]}), {"file_path": "/x/y.json"})
    assert man["shape"] == "json_object" and man["keys"] == ["k1", "k2"] and man["path"] == "/x/y.json"


def test_incremental_tools_disables_a_tool_above_ten_percent_re_asks():
    text = "".join("row %04d of a long table of output\n" % i for i in range(300))
    turns = []
    for k in range(5):                      # five results of one tool; the same call is repeated after each
        turns += [("a%d" % k, "Bash", {"command": "ls %d" % k}, text), ("r%d" % k, "Bash", {"command": "ls %d" % k}, "x")]
    rates = m_it.miss_rates(core.walk(conv(turns)), "", 5)
    assert rates["Bash"]["results"] == 5 and rates["Bash"]["misses"] == 5 and rates["Bash"]["disabled"] is True
    assert run(m_it, conv(turns))[1].result.would == 0


def test_tool_compress_reduces_a_long_list_and_leaves_short_and_full_fidelity_results():
    arr = json.dumps([{"i": i, "name": "item-%03d" % i} for i in range(200)])
    red = m_tc.reduce(arr)
    kept = json.loads(red[0])
    assert red[1] == "json_array" and len(kept) == 11 and kept[5] == {"_cheaper": "190 of 200 items omitted"}
    _o, ctx, _e = run(m_tc, conv([("a", "Glob", {"pattern": "*"}, arr)]))
    assert ctx.result.would == 1 and ctx.result.detail["kinds"] == {"json_array": 1}
    assert run(m_tc, conv([("a", "Read", {"file_path": "f"}, arr)]))[1].result.would == 0       # full fidelity
    assert run(m_tc, conv([("a", "Glob", {"pattern": "*"}, "[1,2,3]")]))[1].result.would == 0   # under 200 tokens


def test_tool_compress_keeps_log_error_lines_and_object_keys():
    log = "\n".join("INFO step %d ok" % i for i in range(300))
    log = log.replace("INFO step 150 ok", "ERROR step 150 failed")
    out, kind = m_tc.reduce(log)
    assert kind == "log" and "ERROR step 150 failed" in out and "[... " in out and "INFO step 100 ok" not in out
    obj = json.dumps({"id": 7, "blob": "z" * 3000, "tags": ["a"] * 100})
    out, kind = m_tc.reduce(obj)
    d = json.loads(out)
    assert kind == "json_object" and d["id"] == 7 and d["blob"].startswith("<str, 30") and set(d) == {"id", "blob", "tags"}


def test_result_fingerprint_handles_a_stable_repeat_and_leaves_a_changing_result():
    t = "stable output line " * 30
    _o, ctx, _e = run(m_rf, conv([("a", "Grep", {"p": "x"}, t), ("b", "Grep", {"p": "x"}, t)]))
    assert ctx.result.would == 1 and ctx.result.detail["nondeterministic_calls"] == 0
    _o, ctx, _e = run(m_rf, conv([("a", "Grep", {"p": "x"}, t), ("b", "Grep", {"p": "x"}, t + "changed")]))
    assert ctx.result.would == 0 and ctx.result.detail["nondeterministic_calls"] == 1
    assert run(m_rf, conv([("a", "Grep", {"p": "x"}, t), ("b", "Grep", {"p": "y"}, t)]))[1].result.would == 0


def test_fragment_cache_handles_a_repeated_fragment_and_leaves_distinct_and_short_ones():
    p = para("w")
    both = conv([("a", "Bash", {"c": "1"}, "intro\n\n" + p), ("b", "Bash", {"c": "2"}, p + "\n\noutro")])
    _o, ctx, _e = run(m_fc, both)
    assert ctx.result.would == 1 and ctx.result.est_tokens > 0
    assert run(m_fc, conv([("a", "Bash", {"c": "1"}, p), ("b", "Bash", {"c": "2"}, para("v"))]))[1].result.would == 0
    assert run(m_fc, conv([("a", "Bash", {"c": "1"}, "tiny frag\n\nok"), ("b", "Bash", {"c": "2"}, "tiny frag")]))[1].result.would == 0


def test_fragment_cache_never_reads_a_user_directive():
    p = para("u")
    b = conv([("a", "Bash", {"c": "1"}, p)], human=p + "\n\n" + p)
    assert run(m_fc, b)[1].result.would == 0                     # only the tool_result copy is readable


def test_skeleton_reuse_counts_blocks_identical_to_the_previous_request_of_the_session():
    store = m_sr.SessionStore()
    system = [{"type": "text", "text": "You are a careful assistant. " * 20}]
    tools = [{"name": "t1", "description": "d " * 150, "input_schema": {"type": "object"}}]
    b = conv([("a", "Bash", {"c": "1"}, "r")], system=system, tools=tools)
    _o, ctx, evs = run(m_sr, b, store=store)
    assert ctx.result.reason == "first_request" and evs[0].action.startswith("skip")
    _o, ctx, _e = run(m_sr, b, store=store)
    assert ctx.result.would == 2 and ctx.result.detail["blocks_total"] == 2          # system block + tool
    b2 = conv([("a", "Bash", {"c": "1"}, "r")], system=[{"type": "text", "text": "different " * 40}], tools=tools)
    assert run(m_sr, b2, store=store)[1].result.would == 1                         # only the tool is unchanged


def test_skeleton_reuse_skips_cache_control_blocks_and_needs_a_session():
    store = m_sr.SessionStore()
    system = [{"type": "text", "text": "x " * 300, "cache_control": {"type": "ephemeral"}}]
    b = conv([], system=system)
    run(m_sr, b, store=store)
    assert run(m_sr, b, store=store)[1].result.would == 0
    out, ctx = m_sr.pre_forward(b, session="", env={"CHEAPER_LAYER_SKELETON_REUSE": "shadow"}, store=store)
    assert ctx.result.reason == "no_session"
    s = m_sr.SessionStore(max_sessions=2)
    for k in ("a", "b", "c"):
        s.seen_and_update(k, ["d"])
    assert s.seen_and_update("a", ["d"]) is None                                    # "a" was evicted


def test_request_collapse_joins_an_identical_request_inside_500ms_only():
    c = m_rc.Collapser()
    b = conv([("a", "Bash", {"c": "1"}, "r")])
    b2 = {**b, "metadata": {"user_id": "someone-else"}}                              # metadata is not part of the fingerprint
    assert m_rc.fingerprint(b) == m_rc.fingerprint(b2) != m_rc.fingerprint(conv([("a", "Bash", {"c": "2"}, "r")]))
    assert run(m_rc, b, collapser=c, now_ms=0.0)[1].result.detail["verdict"] == "lead"
    assert run(m_rc, b2, collapser=c, now_ms=500.0)[1].result.would == 1             # exactly on the window edge
    assert c.begin("zz", 0)[0] == "lead" and c.begin("zz", 501)[0] == "lead" and c.begin("zz", 600)[0] == "join"


def test_request_collapse_leaves_latency_sensitive_and_empty_requests():
    c = m_rc.Collapser()
    b = conv([("a", "Bash", {"c": "1"}, "r")])
    run(m_rc, b, collapser=c, now_ms=0.0)
    _o, ctx, evs = run(m_rc, b, collapser=c, now_ms=10.0, headers={"x-cheaper-latency-sensitive": "1"})
    assert ctx.result.reason == "ineligible:latency_sensitive" and evs[0].action.startswith("skip")
    assert m_rc.eligible({"messages": []})[1] == "no_messages"
    assert m_rc.eligible({**b, "service_tier": "priority"})[1] == "latency_sensitive"
    lead = c.begin("k", 0)[1]
    c.finish("k", lead)
    assert c.begin("k", 1)[0] == "lead"                                              # a finished lead is gone


def test_model_race_cost_model_matches_the_hand_computed_values():
    # c_full 1, U input 10, U output 20, pass rate 1, cancelled after half its answer
    assert m_mr.race_cost(1, 10, 20, 1.0, 0.5) == 21 and m_mr.net_vs_up(1, 10, 20, 1.0, 0.5) == 9
    assert m_mr.net_vs_up(1, 10, 20, 0.0, 0.5) == -1                                  # a failed check only costs C
    assert abs(m_mr.break_even_p(1, 20, 0.5) - 0.1) < 1e-12 and m_mr.break_even_p(1, 20, 1.0) is None
    assert m_mr.cancel_plan(True, 0.5)["cancel"] == "next_tier" and m_mr.cancel_plan(False, 0.5)["cancel"] is None


def test_model_race_ledger_disables_a_class_above_a_20_percent_overrun():
    led = m_mr.RaceLedger(window=50, min_sample=10)
    for _ in range(9):
        led.record("explain", 130, 100)
    assert led.overrun("explain") is None and not led.disabled("explain")            # under the sample floor
    led.record("explain", 130, 100)
    assert abs(led.overrun("explain") - 0.3) < 1e-9 and led.disabled("explain")
    for _ in range(10):
        led.record("review", 120, 100)
    assert abs(led.overrun("review") - 0.2) < 1e-9 and not led.disabled("review")    # exactly 20 percent is allowed


def test_model_race_eligibility_and_quality_check():
    ex = conv([], human="walk me through how this cache works")
    _o, ctx, _e = run(m_mr, ex)
    assert ctx.result.would == 1 and ctx.result.detail["task_class"] == "explain"
    assert run(m_mr, conv([], human="write a function that parses dates"))[1].result.reason.startswith("ineligible")
    assert run(m_mr, ex, headers={"x-cheaper-no-race": "1"})[1].result.reason == "ineligible:latency_sensitive"
    assert m_mr.eligible("code_fix", 100)[0] and not m_mr.eligible("code_fix", 5000)[0]
    led = m_mr.RaceLedger(min_sample=1)
    led.record("explain", 200, 100)
    assert run(m_mr, ex, ledger=led)[1].result.reason == "class_disabled_overrun"
    q = m_mr.default_quality_check
    assert q("a complete answer that is long enough", {"stop_reason": "end_turn"})
    assert not q("a cut answer that is long enough", {"stop_reason": "max_tokens"}) and not q("short", {})
    assert not q("an answer with an open fence ``` code", {})


DUP = "".join("duplicated tool output row %04d with padding\n" % i for i in range(20))      # ~900 chars, ~260 tokens


def rh(body, mode="on", state=None, model=MODEL):
    sink = lk.MemorySink()
    out, ctx = m_rh.pre_forward(body, sink=sink, env={"CHEAPER_LAYER_RESULT_HASH": mode}, model=model,
                                session="s1", state=state or m_rh.State())
    return out, ctx, sink.by_layer("result_hash")


def block(body, mi):
    return body["messages"][mi]["content"][0]


def test_result_hash_replaces_an_identical_later_result_with_a_back_reference():
    b = conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP)])
    snap = copy.deepcopy(b)
    out, ctx, evs = rh(b)
    assert b == snap and out is not b and ctx.applied
    assert block(out, 2)["content"] == DUP                                              # the first stays in full
    assert block(out, 4)["content"] == m_rh.reference_text("u1", len(DUP))
    assert evs[0].action == "apply" and evs[0].est_tokens_avoided > 200 and evs[0].est_basis == m_rh.BASIS


def test_result_hash_reproduces_the_decision_byte_for_byte_on_the_next_turn():
    st = m_rh.State()
    t2 = conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP)])
    out2, _c, _e = rh(t2, state=st)
    t3 = conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP), ("u3", "Bash", {"c": "pwd"}, "ok")])
    out3, ctx3, evs3 = rh(t3, state=st)                                              # the client re-sends the ORIGINAL history
    assert json.dumps(block(out2, 4), sort_keys=True) == json.dumps(block(out3, 4), sort_keys=True)
    assert block(out3, 6)["content"] == "ok" and ctx3.plan.n_hist == 1 and ctx3.plan.n_new == 0
    assert evs3[0].est_tokens_avoided > 0
    again, _c, _e = rh(t3, state=st)
    assert json.dumps(again, sort_keys=True) == json.dumps(out3, sort_keys=True)


def test_result_hash_keeps_the_list_shape_of_a_block_content():
    b = conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP)])
    b["messages"][4]["content"][0]["content"] = [{"type": "text", "text": DUP}]
    out, ctx, _e = rh(b)
    assert block(out, 4)["content"] == [{"type": "text", "text": m_rh.reference_text("u1", len(DUP))}]


def test_result_hash_leaves_short_distinct_error_cache_control_and_history_results():
    short = "tiny output " * 5
    for b in (conv([("u1", "Bash", {"c": "a"}, short), ("u2", "Bash", {"c": "b"}, short)]),
              conv([("u1", "Bash", {"c": "a"}, DUP), ("u2", "Bash", {"c": "b"}, DUP + "x")])):
        out, ctx, evs = rh(b)
        assert out is b and evs[0].action.startswith("skip")
    for key, val in (("is_error", True), ("cache_control", {"type": "ephemeral"})):
        b = conv([("u1", "Bash", {"c": "a"}, DUP), ("u2", "Bash", {"c": "b"}, DUP)])
        b["messages"][4]["content"][0][key] = val
        assert rh(b)[0] is b
    # the duplicate is in HISTORY (not the last user message): never decided
    h = conv([("u1", "Bash", {"c": "a"}, DUP), ("u2", "Bash", {"c": "b"}, DUP), ("u3", "Bash", {"c": "c"}, "ok")])
    assert rh(h)[0] is h


def test_result_hash_shadow_decides_but_never_changes_the_body_and_off_is_inert():
    b = conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP)])
    out, ctx, evs = rh(b, mode="shadow")
    assert out is b and not ctx.applied and evs[0].action == "shadow" and evs[0].est_tokens_avoided is None
    assert evs[0].detail["sums"]["est_tokens_would_avoid"] > 200
    assert rh(b, mode="off")[1] is None


def test_result_hash_stands_down_on_a_thinking_checked_model_and_context_management():
    b = conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP)], model="claude-sonnet-5-5")
    out, ctx, evs = rh(b, model="claude-sonnet-5-5")
    assert out is b and ctx.plan.reason == "thinking_checked_model"
    b2 = {**conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP)]), "context_management": {"edits": []}}
    assert rh(b2)[1].plan.reason == "context_management"


def test_result_hash_sends_full_text_when_the_referenced_result_is_gone():
    st = m_rh.State()
    rh(conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP)]), state=st)
    gone = conv([("u2", "Bash", {"c": "ls -a"}, DUP), ("u3", "Bash", {"c": "pwd"}, "ok")])   # u1 was trimmed away
    out, ctx, _e = rh(gone, state=st)
    assert out is gone and ctx.plan.unstable == 1


def test_result_hash_counts_a_re_ask_as_a_miss_and_disables_the_tool_above_ten_percent():
    st = m_rh.State()
    rh(conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP)]), state=st)
    t3 = conv([("u1", "Bash", {"c": "ls"}, DUP), ("u2", "Bash", {"c": "ls -a"}, DUP), ("u3", "Bash", {"c": "ls -a"}, "ok")])
    _o, ctx, _e = rh(t3, state=st)
    assert len(ctx.plan.misses) == 1 and st._stats["Bash"] == [1, 1]
    rh(t3, state=st)
    assert st._stats["Bash"] == [1, 1]                                                # a miss is counted once
    st._stats["Bash"] = [20, 3]
    assert st.disabled("Bash")
    off = conv([("u1", "Bash", {"c": "x"}, DUP + "q"), ("u2", "Bash", {"c": "y"}, DUP + "q")])
    out, ctx, _e = rh(off, state=st)
    assert out is off and ctx.plan.exempt == 1                                        # no new reference for a disabled tool
