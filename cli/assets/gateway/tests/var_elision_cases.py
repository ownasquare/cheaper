"""Behavioural cases for var_elision, shared by test_var_elision.py (run against the real module) and
test_var_elision_mutation.py (run against deliberately broken copies, which must fail at least one). Not a test module.

Each `case_*` takes the module under test as `ve` and raises AssertionError when the behaviour is wrong. A request
`convo(texts)` is what a client sends after len(texts) tool calls; `convo(texts + [x])` EXTENDS `convo(texts)`.
Message indices: 0 the user turn, then step i is the assistant call at 1 + 2i and its result at 2 + 2i.
"""

import copy
import json

import layer_kit as lk

ON = {"CHEAPER_LAYER_VAR_ELISION": "on"}
SHADOW = {"CHEAPER_LAYER_VAR_ELISION": "shadow"}


def state(tag="v", n=40):
    return json.dumps({f"key{i}": f"{tag}-" + "x" * 30 for i in range(n)})


def listing(tag="v", n=40):
    return "\n".join(f"VAR_{i} = {tag}_" + "y" * 24 for i in range(n))


def prose(tag="p", n=60):
    return " ".join(f"{tag}word{i}" for i in range(n * 5))


def asst(i, name="Bash", **inp):
    return {"role": "assistant", "content": [
        {"type": "tool_use", "id": f"t{i}", "name": name, "input": inp or {"cmd": f"c{i}"}}]}


def res(i, text, **kw):
    return {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": text, **kw}]}


def convo(texts, first="go", **extra):
    msgs = [{"role": "user", "content": first}]
    for i, t in enumerate(texts):
        msgs += [asst(i), res(i, t)]
    b = {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": msgs}
    b.update(extra)
    return b


def run(ve, b, env=ON, session="s", headers=None):
    sink = lk.MemorySink()
    out, ctx = ve.pre_forward(b, session=session, sink=sink, env=env, headers=headers)
    return out, ctx, sink


def at(out, i):
    return out["messages"][i]["content"][0]["content"]


def case_unchanged_block_is_elided(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]))
    out, ctx, sink = run(ve, convo([S, S]))
    mk = at(out, 4)
    assert mk.startswith(ve.MARKER_STEM) and "tool call t0 above" in mk
    assert ctx.applied and sink.events[-1].action == "apply"
    assert sink.events[-1].est_tokens_avoided and sink.events[-1].est_basis == ve.BASIS


def case_changed_block_is_sent_in_full(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]))
    b = convo([S, S.replace("v-x", "v-y", 1)])             # one character differs
    out, ctx, sink = run(ve, b)
    assert out is b and not ctx.applied and sink.events[-1].reason == "no_duplicates"


def case_first_occurrence_is_kept(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]))
    b = convo([S, S, S])
    out, ctx, _ = run(ve, b)
    assert at(out, 2) == S and out["messages"][2] is b["messages"][2]
    assert at(out, 4).startswith(ve.MARKER_STEM) and at(out, 6).startswith(ve.MARKER_STEM)


def case_earlier_turns_are_never_touched(ve):
    ve.reset()
    S = state()
    b = convo([S, S, S])                      # the first call the layer sees: only the newest message is eligible
    out, ctx, _ = run(ve, b)
    assert out["messages"][2] is b["messages"][2] and out["messages"][4] is b["messages"][4]
    assert len(ctx.plan.scan.elisions) == 1 and at(out, 6).startswith(ve.MARKER_STEM)
    assert "tool call t1 above" in at(out, 6)                # points at the nearest earlier FULL copy


def case_replay_is_byte_stable_and_the_reference_is_refreshed(ve):
    ve.reset()
    S = state()
    prev, out = None, None
    for k in range(1, 9):
        out, _, _ = run(ve, convo([S] * k))
        if prev is not None:      # what the provider cached on the last call is exactly the start of this one
            assert json.dumps(out["messages"][:len(prev)]) == json.dumps(prev)
        prev = out["messages"]
    shape = "".join("F" if at(out, 2 + 2 * i) == S else "E" for i in range(8))
    assert shape == "FEEEFEEE", shape                       # MAX_ELISIONS_PER_REF = 3, then a fresh full copy


def case_a_far_reference_is_replaced_by_a_full_copy(ve):
    def hist(filler):
        msgs = convo([state()])["messages"]
        for i in range(filler):
            msgs.append({"role": "user" if i % 2 == 0 else "assistant", "content": f"filler {i}"})
        msgs += [asst(1), res(1, state())]
        return {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": msgs}

    ve.reset()
    run(ve, convo([state()]))
    out, ctx, _ = run(ve, hist(ve.MAX_REF_GAP - 6))
    assert ctx.applied
    ve.reset()
    run(ve, convo([state()]))
    far = hist(ve.MAX_REF_GAP + 4)
    out, ctx, _ = run(ve, far)
    assert out is far and not ctx.applied and not ctx.plan.scan.elisions


def case_volatile_marker_in_the_text(ve):
    ve.reset()
    S = json.dumps({"note": "cheaper:volatile", **json.loads(state())})   # still valid JSON, so only the marker stops it
    run(ve, convo([S]))
    b = convo([S, S])
    out, ctx, _ = run(ve, b)
    assert out is b and not ctx.applied
    ve.reset()
    plain = S.replace("cheaper:volatile", "plain")                        # control: the same block without the marker
    run(ve, convo([plain]))
    assert run(ve, convo([plain, plain]))[1].applied


def case_volatile_header_all(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]), headers={"x-cheaper-volatile": "all"})
    b = convo([S, S])
    out, ctx, sink = run(ve, b, headers={"x-cheaper-volatile": "all"})
    assert out is b and sink.events[-1].reason == "volatile_all"


def case_volatile_header_names_a_tool(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]), headers={"x-cheaper-volatile": "bash"})
    b = convo([S, S])
    out, ctx, _ = run(ve, b, headers={"x-cheaper-volatile": "Bash"})       # the producing tool is Bash
    assert out is b and not ctx.applied
    ve.reset()
    run(ve, convo([S]), headers={"x-cheaper-volatile": "Read"})
    out, ctx, _ = run(ve, convo([S, S]), headers={"x-cheaper-volatile": "Read"})
    assert ctx.applied                                                      # another tool is volatile, not this one


def case_a_tool_name_that_cannot_be_resolved_fails_closed(ve):
    ve.reset()
    S = state()

    def bare(k):                                  # tool results with no matching tool_use in the history
        msgs = [{"role": "user", "content": "go"}] + [res(i, S) for i in range(k)]
        return {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": msgs}

    run(ve, bare(1), headers={"x-cheaper-volatile": "Read"})
    b = bare(2)
    out, ctx, _ = run(ve, b, headers={"x-cheaper-volatile": "Read"})
    assert out is b and not ctx.applied
    ve.reset()
    run(ve, bare(1))
    out, ctx, _ = run(ve, bare(2))
    assert ctx.applied                            # control: without the header the same history elides


def case_thinking_requested_blocks_the_start(ve):
    ve.reset()
    S, th = state(), {"type": "enabled", "budget_tokens": 1024}
    run(ve, convo([S], thinking=th))
    b = convo([S, S], thinking=th)
    out, ctx, _ = run(ve, b)
    assert out is b and ctx.plan.blocked_by == "thinking"
    s = ve.snapshot()
    assert s["blocked.thinking.requests"] == 1 and s["blocked.thinking.would_elide_net_tokens"] > 0


def case_thinking_that_appears_after_the_start_keeps_replaying(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]))
    assert run(ve, convo([S, S]))[1].applied
    b = convo([S, S, S])
    b["messages"][5]["content"].insert(0, {"type": "thinking", "thinking": "t", "signature": "s"})
    out, ctx, _ = run(ve, b)
    assert ctx.applied and at(out, 4).startswith(ve.MARKER_STEM) and at(out, 6).startswith(ve.MARKER_STEM)
    ve.reset()                                    # the same history in a session that has not started: blocked
    b2 = convo([S, S, S])
    b2["messages"][5]["content"].insert(0, {"type": "thinking", "thinking": "t", "signature": "s"})
    out, ctx, _ = run(ve, b2)
    assert out is b2 and ctx.plan.blocked_by == "thinking"


def case_context_management_blocks(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]))
    b = convo([S, S], context_management={"edits": [{"type": "clear_tool_uses_20250919"}]})
    out, ctx, _ = run(ve, b)
    assert out is b and ctx.plan.blocked_by == "context_management"


def case_shadow_changes_nothing_and_counts(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]), env=SHADOW)
    b = convo([S, S, S])
    snap = copy.deepcopy(b)
    out, ctx, sink = run(ve, b, env=SHADOW)
    assert out is b and b == snap and not ctx.applied
    ev = sink.events[-1]
    assert ev.action == "shadow" and ev.est_tokens_avoided is None and ev.detail["elisions"] == 2
    s = ve.snapshot()
    assert s["would_elide"] == 2 and s["would_elide_net_tokens"] > 0 and "elided" not in s


def case_shadow_and_on_make_the_same_decisions(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]), env=SHADOW, session="a")
    run(ve, convo([S]), env=ON, session="b")
    _, c1, _ = run(ve, convo([S, S, S]), env=SHADOW, session="a")
    _, c2, _ = run(ve, convo([S, S, S]), env=ON, session="b")
    assert c1.plan.scan.elisions and c1.plan.scan.elisions == c2.plan.scan.elisions


def case_prose_is_counted_but_not_elided_by_default(ve):
    ve.reset()
    P = prose()
    run(ve, convo([P]))
    b = convo([P, P])
    out, ctx, _ = run(ve, b)
    assert out is b and not ctx.applied and ve.snapshot()["dup.other.blocks"] == 1
    ve.reset()
    env = {**ON, ve.KINDS_ENV: "other"}
    run(ve, convo([P]), env=env)
    out, ctx, _ = run(ve, convo([P, P]), env=env)
    assert ctx.applied                                      # the owner can widen `kinds`


def case_a_name_value_listing_is_elided(ve):
    ve.reset()
    L = listing()
    run(ve, convo([L]))
    out, ctx, _ = run(ve, convo([L, L]))
    assert ctx.applied and ctx.plan.scan.elisions[0].kind == "listing"


def case_a_small_block_is_never_elided(ve):
    ve.reset()
    S = state(n=3)
    run(ve, convo([S]))
    b = convo([S, S])
    out, ctx, _ = run(ve, b)
    assert out is b and ve.snapshot()["candidates"] == 0


def case_errors_cache_control_and_images_are_never_elided(ve):
    S = state()
    for edit in (lambda blk: blk.update(is_error=True),
                 lambda blk: blk.update(cache_control={"type": "ephemeral"}),
                 lambda blk: blk.update(content=[{"type": "text", "text": S}, {"type": "image", "source": {}}])):
        ve.reset()
        run(ve, convo([S]))
        b = convo([S, S])
        edit(b["messages"][4]["content"][0])
        out, ctx, _ = run(ve, b)
        assert out is b and not ctx.applied


def case_a_text_block_list_equals_a_string(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]))
    b = convo([S, S])
    b["messages"][4]["content"][0]["content"] = [{"type": "text", "text": S}]
    out, ctx, _ = run(ve, b)
    assert ctx.applied and at(out, 4).startswith(ve.MARKER_STEM)
    assert out["messages"][4]["content"][0]["tool_use_id"] == "t1"      # the pairing with the tool_use is kept


def case_off_no_session_and_other_providers_change_nothing(ve):
    ve.reset()
    S = state()
    b = convo([S, S])
    out, ctx = ve.pre_forward(b, session="s", env={})
    assert out is b and ctx is None and not ve._SESS
    out, ctx, sink = run(ve, b, session="")
    assert out is b and sink.events[-1].reason == "no_session" and not ve._SESS
    out, ctx = ve.pre_forward(b, provider="openai", session="s", env=ON)
    assert out is b and not ve._SESS


def case_a_history_that_is_not_an_extension_starts_a_new_epoch(ve):
    ve.reset()
    S = state()
    run(ve, convo([S, S]))                                   # n = 5, watermark 4
    b = convo([S])                                           # fewer messages: a compaction
    out, ctx, _ = run(ve, b)
    assert not ctx.plan.extension and ctx.plan.watermark == 2 and out is b
    out, ctx, _ = run(ve, convo([S, S], first="a different first message"))
    assert not ctx.plan.extension and ctx.plan.watermark == 4


def case_two_lineages_with_one_session_id_keep_their_own_watermark(ve):
    ve.reset()
    S = state()
    run(ve, convo([S], first="A"))
    run(ve, convo([S], first="B"))
    out, ctx, _ = run(ve, convo([S, S], first="A"))
    assert ctx.plan.extension and ctx.plan.watermark == 2 and ctx.applied


def case_a_repeated_producing_call_is_counted(ve):
    def hist(cmds):
        msgs = [{"role": "user", "content": "go"}]
        for i, c in enumerate(cmds):
            msgs += [asst(i, "Bash", cmd=c), res(i, S)]
        return {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": msgs}

    S = state()
    ve.reset()
    for cmds in (["env"], ["env", "env"], ["env", "env", "env"]):
        run(ve, hist(cmds))
    s = ve.snapshot()
    assert s["ask_again"] == 1 and s["ask_checked"] == 1 and s["ask_again_rate"] == 1.0
    ve.reset()
    for cmds in (["env"], ["env", "env"], ["env", "env", "ls"]):
        run(ve, hist(cmds))
    assert ve.snapshot()["ask_again"] == 0                     # a different call is not a re-ask


def case_parallel_results_in_one_message(ve):
    ve.reset()
    S = state()
    uses = [{"type": "tool_use", "id": f"t{i}", "name": "Bash", "input": {"cmd": f"c{i}"}} for i in (0, 1)]
    results = [{"type": "tool_result", "tool_use_id": f"t{i}", "content": S} for i in (0, 1)]
    b = {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": [
        {"role": "user", "content": "go"}, {"role": "assistant", "content": uses},
        {"role": "user", "content": results}]}
    out, ctx, _ = run(ve, b)
    blocks = out["messages"][2]["content"]
    assert blocks[0]["content"] == S and blocks[1]["content"].startswith(ve.MARKER_STEM)
    assert "tool call t0 above" in blocks[1]["content"] and blocks[1]["tool_use_id"] == "t1"


def case_only_a_first_time_elision_is_credited(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]))
    _, _, s2 = run(ve, convo([S, S]))
    _, _, s3 = run(ve, convo([S, S, S]))
    e2, e3 = s2.events[-1], s3.events[-1]
    assert e3.detail["elisions"] == 2 and e3.detail["new"] == 1       # one replayed, one new
    assert e2.est_tokens_avoided and e2.est_tokens_avoided == e3.est_tokens_avoided


def case_scan_is_pure_and_the_input_is_never_mutated(ve):
    S = state()
    b = convo([S, S, S])
    snap = copy.deepcopy(b)
    calls = ve.calls_by_id(b["messages"])
    one = ve.scan(b["messages"], 4, 0, ve.DEFAULT_KINDS, frozenset(), calls)
    two = ve.scan(b["messages"], 4, 0, ve.DEFAULT_KINDS, frozenset(), calls)
    assert one.elisions and one.elisions == two.elisions and b == snap
    for env in (ON, SHADOW):
        ve.reset()
        run(ve, convo([S]), env=env)
        b = convo([S, S, S])
        b["system"] = "sys"
        snap = copy.deepcopy(b)
        out, _, _ = run(ve, b, env=env)
        assert b == snap and out["system"] is b["system"] and out["messages"][0] is b["messages"][0]


def case_a_fault_leaves_the_body_alone(ve):
    ve.reset()
    S = state()
    b = convo([S, S])
    original = ve.scan
    ve.scan = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
    try:
        out, ctx, sink = run(ve, b)
    finally:
        ve.scan = original
    assert out is b and sink.events[-1].reason.startswith("error:") and ve.snapshot()["error"] == 1


def case_a_slow_scan_stands_down(ve):
    ve.reset()
    b = convo([state(str(i)) for i in range(40)])             # 40 distinct candidates: the deadline is read every 32
    old, ve.DEADLINE_MS = ve.DEADLINE_MS, -1000.0
    try:
        out, ctx, sink = run(ve, b)
    finally:
        ve.DEADLINE_MS = old
    assert out is b and sink.events[-1].reason == "deadline"


def case_the_marker_is_small_and_stable(ve):
    S = state()
    m = ve.marker("t0", S, 500)
    assert m == ve.marker("t0", S, 500) and m.startswith(ve.MARKER_STEM)
    assert lk.est_tokens(len(m)) < ve.MIN_BLOCK_TOKENS // 4


def case_events_hold_counts_and_never_text(ve):
    ve.reset()
    S = state()
    run(ve, convo([S]))
    out, ctx, sink = run(ve, convo([S, S]))
    wire = json.dumps([e.to_dict() for e in sink.events])
    assert "key7" not in wire and "xxxxxxxx" not in wire and ve.MARKER_STEM not in wire
    ve.post_usage(ctx, {"input_tokens": 10, "cache_read": 5, "cache_create_5m": 7}, sink=sink)
    wire = json.dumps([e.to_dict() for e in sink.events])
    assert "key7" not in wire
    s = ve.snapshot()
    assert s["usage.input_tokens"] == 10 and s["usage.would_elide_new_net_tokens"] > 0
    assert s["would_elide_share_of_tail"] == s["usage.would_elide_new_net_tokens"] / 17


CASES = [v for k, v in sorted(globals().items()) if k.startswith("case_")]
