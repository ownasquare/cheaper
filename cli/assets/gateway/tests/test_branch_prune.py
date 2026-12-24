"""branch_prune: abandoned read-only tool rounds, decided only at a cold call and replayed after.

Every test drives the public entry `prune_branches` with a fixture conversation: a user task, six
read-only rounds nothing later names, and a 14-message protected tail. The first call of a session is
a first sight (always warm); a call GAP seconds later is past the 300 s default cache lifetime, so cold.
"""

import copy
import json

import pytest

import branch_prune as bp
import layer_kit as lk

MODEL = "claude-sonnet-5-5"
T0 = 10_000.0
GAP = 400.0
NOTE = {"type": "text", "text": "also check the other module"}


def user(text):
    return {"role": "user", "content": text}


def asst(text):
    return {"role": "assistant", "content": [{"type": "text", "text": text}]}


def rnd(i, name="Read", path=None, text=None, is_error=False, user_extra=(), asst_extra=(),
        result_id=None, cache_control=False, image=False):
    """One tool round: an assistant tool_use and the user message that answers it (about 3,400 tokens)."""
    path = path or f"src/mod_{i:03d}/file_{i:03d}.py"
    tid = f"toolu_{i:04d}"
    if text is None:
        text = "".join(f"def helper_{i}_{j}(value): return value\n" for j in range(300))
    use = {"type": "tool_use", "id": tid, "name": name, "input": {"file_path": path}}
    res = {"type": "tool_result", "tool_use_id": result_id or tid, "content": text}
    if is_error:
        res["is_error"] = True
    if cache_control:
        use["cache_control"] = {"type": "ephemeral"}
    if image:
        res["content"] = [{"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                       "data": "AAAA"}}]
    return [{"role": "assistant", "content": list(asst_extra) + [use]},
            {"role": "user", "content": [res] + list(user_extra)}]


def tail(k=7):
    out = []
    for i in range(k):
        out += [asst(f"working on step {i}"), user(f"continue {i}")]
    return out


def convo(n=6, opts=None, mid=()):
    """The task, `n` droppable rounds (`opts` maps a round index to rnd() options), `mid`, a tail."""
    msgs = [user("Fix the parser build")]
    for i in range(n):
        msgs += rnd(i, **(opts or {}).get(i, {}))
    return msgs + list(mid) + tail()


def body(msgs, **kw):
    return {"model": MODEL, "max_tokens": 1024, "messages": msgs, **kw}


def calls(msgs, *times, mode="on", cfg=None, memo=None, sink=None, session="s", **bodykw):
    """One session: the client resends a fresh copy of `msgs` at each time. [(body, out, outcome)]."""
    memo = bp.Memo() if memo is None else memo
    res = []
    for t in times:
        b = body(copy.deepcopy(msgs), **bodykw)
        out, oc = bp.prune_branches(b, mode=mode, session=session, now=t, cfg=cfg, memo=memo, sink=sink)
        res.append((b, out, oc))
    return res


def cold(msgs, **kw):
    """The second call, GAP after a first sight: the one that may decide."""
    return calls(msgs, T0, T0 + GAP, **kw)[1]


def ids(out):
    return [b["id"] for m in out["messages"] for b in bp._blocks(m) if b.get("type") == "tool_use"]


def prefix_json(out, n):
    return json.dumps(out["messages"][:n], sort_keys=True)


def test_an_abandoned_run_is_removed_at_a_cold_call():
    b, out, oc = cold(convo())
    assert out is not b and oc.applied and oc.kind == "cold_commit" and oc.reason == "ok"
    assert ids(out) == [] and len(out["messages"]) == 1 + 14          # task + tail; six rounds gone
    assert bp._valid(out["messages"]) and oc.rounds == 6
    assert out["messages"][1:] == b["messages"][13:]                  # the tail is untouched
    assert out["model"] == b["model"] and b["messages"] == convo()    # the caller's body is not edited


def test_the_marker_is_a_text_block_after_the_task_and_names_counts_only():
    b, out, oc = cold(convo())
    first = out["messages"][0]["content"]
    assert first[0] == {"type": "text", "text": "Fix the parser build"}
    assert first[1]["text"].startswith("[cheaper: omitted 6 earlier read-only tool rounds (Read x6)")
    assert "src/mod_" not in first[1]["text"] and "helper_" not in first[1]["text"]


def test_a_marker_after_tool_results_keeps_results_first():
    msgs = [user("go")] + rnd(0, name="Edit", text="ok") + sum((rnd(i) for i in range(1, 5)), []) + tail()
    b, out, oc = cold(msgs)
    assert oc.applied and ids(out) == ["toolu_0000"]
    kinds = [x["type"] for x in out["messages"][2]["content"]]
    assert kinds == ["tool_result", "text"] and bp._valid(out["messages"])


# ----------------------------------------------------------------------- still-referenced is kept


def test_a_run_a_later_edit_names_is_kept_and_the_rest_goes():
    edit = rnd(6, name="Edit", path="src/mod_002/file_002.py", text="ok")
    b, out, oc = cold(convo(mid=edit))
    assert oc.applied and "toolu_0002" in ids(out)
    assert not {"toolu_0000", "toolu_0001", "toolu_0003", "toolu_0004", "toolu_0005"} & set(ids(out))
    assert oc.protected["referenced"] == 1 and bp._valid(out["messages"])


def test_a_path_the_user_writes_later_keeps_the_round():
    msgs = convo()
    msgs[-1] = user("please also look at src/mod_004/file_004.py")
    assert "toolu_0004" in ids(cold(msgs)[1])


def test_an_identifier_the_assistant_writes_later_keeps_the_round():
    msgs = convo()
    msgs[-2] = asst("helper_3_7 looks wrong to me")
    assert "toolu_0003" in ids(cold(msgs)[1])


def test_a_later_tool_result_is_not_a_reference():
    mid = rnd(6, text="see src/mod_001/file_001.py and helper_1_1 for the rest")
    msgs = convo(mid=mid)[:-4]                 # keep the new round inside the protected tail
    b, out, oc = cold(msgs)
    assert oc.applied and "toolu_0001" not in ids(out)


def test_a_chain_of_reads_that_ends_in_an_edit_is_kept_whole():
    edit = rnd(6, name="Edit", path="src/mod_003/file_003.py", text="ok")
    first = convo(opts={3: {"text": "import src/mod_001/file_001.py\n" * 300}}, mid=edit)
    b, out, oc = cold(first)
    assert "toolu_0003" in ids(out)            # named by the edit
    assert "toolu_0001" not in ids(out)        # its own result names it, which is not a reference


# ------------------------------------------------------------------------- what is protected

PROTECT = [
    ("error", {"is_error": True}, None),
    ("error", {"text": "Error: ENOENT: no such file or directory, open 'x'"}, None),
    ("error", {"text": "log\nTraceback (most recent call last):\n  File x\n"}, None),
    ("directive", {"user_extra": [NOTE]}, None),
    ("narration", {"asst_extra": [{"type": "text", "text": "let me look"}]}, None),
    ("open_item", {"asst_extra": [{"type": "text", "text": "TODO: check the other one"}]},
     bp.Config(max_assistant_text_chars=200)),
    ("not_read_only", {"name": "Bash"}, None),
    ("client_breakpoint", {"cache_control": True}, None),
    ("binary", {"image": True}, None),
]


@pytest.mark.parametrize("reason,opts,cfg", PROTECT, ids=[p[0] + str(i) for i, p in enumerate(PROTECT)])
def test_a_protected_round_survives_and_its_neighbours_go(reason, opts, cfg):
    b, out, oc = cold(convo(opts={2: opts}), cfg=cfg)
    assert oc.applied and "toolu_0002" in ids(out)
    assert not {"toolu_0000", "toolu_0001", "toolu_0003", "toolu_0005"} & set(ids(out))
    assert oc.protected[reason] == 1 and bp._valid(out["messages"])


def test_an_unmatched_pair_is_never_dropped_and_stands_the_layer_down():
    b, out, oc = cold(convo(opts={2: {"result_id": "toolu_9999"}}))
    assert out is b and not oc.applied and oc.reason == "invalid_structure"


def test_an_open_tool_use_at_the_end_is_kept_and_the_rest_still_goes():
    open_use = {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_0900", "name": "Read",
                                                  "input": {"file_path": "README.md"}}]}
    b, out, oc = cold(convo(mid=()) + [open_use])
    assert oc.applied and ids(out) == ["toolu_0900"] and bp._valid(out["messages"])


@pytest.mark.parametrize("bad", [
    [user("a"), {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": "r"}]}],
    [user("a")] + rnd(0)[:1] + [asst("two assistants in a row")],
    [user("a"), {"role": "user", "content": [{"type": "text", "text": "t"},
                                             {"type": "tool_result", "tool_use_id": "x", "content": "r"}]}],
])
def test_the_validator_rejects_what_the_provider_would(bad):
    assert not bp._valid(bad)


# ------------------------------------------------------------------- thinking (provider prefix check)


def think(text="ok"):
    return {"role": "assistant", "content": [{"type": "thinking", "thinking": "hmm", "signature": "sig"},
                                             {"type": "text", "text": text}]}


def test_a_thinking_block_after_the_run_stands_everything_down():
    msgs = convo()
    msgs[-2] = think("working")
    b, out, oc = cold(msgs)
    assert out is b and oc.reason == "no_candidate" and oc.protected["thinking"] == 6


def test_a_thinking_block_before_the_run_does_not_matter():
    msgs = [user("Fix the build"), think(), user("go on")] + sum((rnd(i) for i in range(6)), []) + tail()
    b, out, oc = cold(msgs)
    assert oc.applied and out["messages"][1] is not None and out["messages"][1] == b["messages"][1]
    assert ids(out) == [] and bp._valid(out["messages"])


def test_a_decision_keeps_replaying_after_a_thinking_block_follows_it():
    # that thinking was produced against the pruned prefix; un-dropping the run would invalidate it
    memo, msgs = bp.Memo(), convo()
    calls(msgs, T0, T0 + GAP, memo=memo)
    b = body(msgs + [think("new turn"), user("next")])
    out, oc = bp.prune_branches(b, mode="on", session="s", now=T0 + GAP + 5, memo=memo)
    assert oc.kind == "replay" and oc.applied and out is not b


def test_a_pinned_decision_survives_a_cold_call():
    memo, msgs = bp.Memo(), convo()
    calls(msgs, T0, T0 + GAP, memo=memo)
    b = body(msgs + [think("new turn"), user("next")])
    out, oc = bp.prune_branches(b, mode="on", session="s", now=T0 + GAP + 2000.0, memo=memo)
    assert oc.cold and oc.kind == "replay" and oc.applied      # not recomputed: the thinking is bound to it


def test_a_thinking_request_gets_no_new_decision():
    b, out, oc = cold(convo(), thinking={"type": "enabled", "budget_tokens": 1024})
    assert out is b and oc.reason == "thinking_enabled" and not oc.applied


# ----------------------------------------------- when it may decide, and what a replay guarantees


def test_a_first_sight_and_a_warm_call_without_a_memo_are_the_callers_own_body():
    (b1, o1, c1), (b2, o2, c2) = calls(convo(), T0, T0 + 100.0)
    assert o1 is b1 and c1.reason == "first_call"
    assert o2 is b2 and c2.reason == "warm_no_memo" and not c2.cold and c2.gap_s == 100.0


def test_an_empty_session_and_another_provider_stand_down():
    b = body(convo())
    out, oc = bp.prune_branches(b, mode="on", session="", now=T0, memo=bp.Memo())
    assert out is b and oc.reason == "no_session"
    out, oc = bp.prune_branches(b, mode="on", session="s", now=T0, memo=bp.Memo(), family="openai")
    assert out is b and oc.reason == "provider"


def test_a_one_hour_entry_is_not_cold_after_five_minutes():
    sysblk = [{"type": "text", "text": "sys", "cache_control": {"type": "ephemeral", "ttl": "1h"}}]
    (_, _, c1), (b2, o2, c2), (b3, o3, c3) = calls(convo(), T0, T0 + GAP, T0 + GAP + 3700.0, system=sysblk)
    assert c1.lifetime_s == bp.LONG_LIFETIME_S and not c2.cold and o2 is b2
    assert c3.cold and c3.applied and c3.kind == "cold_commit"


def test_a_replay_is_byte_identical_across_turns_where_re_deciding_every_turn_is_not():
    msgs, memo = convo(), bp.Memo()
    (_, _, _), (_, out2, c2) = calls(msgs, T0, T0 + GAP, memo=memo)
    later = msgs + rnd(7, name="Edit", path="src/mod_001/file_001.py", text="ok") + tail(1)
    (b3, out3, c3), = calls(later, T0 + GAP + 10.0, memo=memo)
    n = len(out2["messages"])
    assert c3.kind == "replay" and c3.replayed == 1 and c3.applied
    assert prefix_json(out3, n) == prefix_json(out2, n)                 # the cached prefix did not move
    # the control: decide afresh on the longer history (as a layer that re-decides every turn does)
    (_, _, _), (_, naive, cn) = calls(later, T0, T0 + GAP)
    assert cn.kind == "cold_commit" and "toolu_0001" in ids(naive)       # the edit now names round 1
    assert prefix_json(naive, n) != prefix_json(out2, n)                 # so the prefix bytes changed


def test_the_same_history_gives_the_same_bytes_from_two_independent_memos():
    one, two = cold(convo())[1], cold(convo())[1]
    assert json.dumps(one, sort_keys=True) == json.dumps(two, sort_keys=True)


def test_a_client_that_changes_a_dropped_message_loses_the_decision_and_costs_one_rewrite():
    memo, msgs = bp.Memo(), convo()
    calls(msgs, T0, T0 + GAP, memo=memo)
    changed = copy.deepcopy(msgs)
    changed[4]["content"][0]["content"] += "compacted"
    b = body(changed)
    out, oc = bp.prune_branches(b, mode="on", session="s", now=T0 + GAP + 5, memo=memo)
    assert out is b and oc.mismatches == 1 and oc.reason == "warm_no_memo"


def test_a_client_that_only_moves_its_breakpoint_does_not_break_the_replay():
    memo, msgs = bp.Memo(), convo()
    msgs[0] = {"role": "user", "content": [{"type": "text", "text": "Fix the parser build"}]}
    calls(msgs, T0, T0 + GAP, memo=memo)
    moved = copy.deepcopy(msgs)
    moved[0]["content"][0]["cache_control"] = {"type": "ephemeral"}
    b = body(moved)
    out, oc = bp.prune_branches(b, mode="on", session="s", now=T0 + GAP + 5, memo=memo)
    assert oc.applied and oc.kind == "replay"


# ------------------------------------------------------------ shadow, faults and stand-downs


def test_shadow_returns_the_same_object_untouched_and_writes_no_saving_row():
    sink = lk.MemorySink()
    (_, _, _), (b, out, oc) = calls(convo(), T0, T0 + GAP, mode="shadow", sink=sink)
    assert out is b and b["messages"] == convo()                          # same object, same bytes
    assert oc.would_apply and not oc.applied and oc.avoided_tokens > 0
    assert bp.ledger_kwargs(oc, model=MODEL, session="s", request_id="r") is None
    ev = sink.events[-1]
    assert ev.action == "shadow" and ev.est_tokens_avoided is None and ev.detail["avoided_tokens"] > 0


def test_off_is_free_and_returns_no_outcome():
    b = body(convo())
    assert bp.prune_branches(b, mode="off", session="s") == (b, None)


def test_a_fault_returns_the_callers_body_and_is_counted(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(bp, "_plan", boom)
    b, out, oc = cold(convo())
    assert out is b and oc.reason == "error:RuntimeError" and oc.kind == "none" and not oc.applied


@pytest.mark.parametrize("garbage", [
    None, {}, {"model": "m"}, {"model": "m", "messages": "x"},
    {"model": "m", "messages": [None, 3, "x", {"role": 5}, {"role": "user"}, {"role": "assistant",
                                                                                "content": [1, None]}]},
])
def test_garbage_in_is_garbage_out_and_never_raises(garbage):
    memo = bp.Memo()
    for t in (T0, T0 + GAP, T0 + GAP + 1):
        out, oc = bp.prune_branches(garbage, mode="on", session="s", now=t, memo=memo)
        assert out is garbage


def test_a_request_that_already_carries_context_management_is_left_alone():
    b, out, oc = cold(convo(), context_management={"edits": []})
    assert out is b and oc.reason == "context_management"


@pytest.mark.parametrize("value", ["1", "true", "all"])
def test_the_literal_marker_header_keeps_everything(value):
    out, oc = bp.prune_branches(body(convo()), mode="on", session="s", now=T0, memo=bp.Memo(),
                                headers={"X-Cheaper-Literal": value})
    assert oc.reason == "literal"


def test_a_run_too_small_to_pay_for_its_marker_is_kept():
    b, out, oc = cold(convo(n=1, opts={0: {"text": "short result"}}))
    assert out is b and oc.reason == "no_candidate" and oc.protected["no_gain"] == 1


def test_a_call_past_its_time_budget_is_a_no_op_not_a_partial_edit():
    b, out, oc = cold(convo(), cfg=bp.Config(budget_ms=0.0))
    assert out is b and oc.reason == "over_budget" and not oc.applied


def test_a_huge_history_is_refused_before_any_work():
    b, out, oc = cold(convo(), cfg=bp.Config(max_chars=1000))
    assert out is b and oc.reason == "too_large"
    b, out, oc = cold(convo(), cfg=bp.Config(max_messages=5))
    assert out is b and oc.reason == "too_large"


def test_a_shadow_decision_is_never_replayed_once_the_layer_goes_on():
    memo, msgs = bp.Memo(), convo()
    calls(msgs, T0, T0 + GAP, mode="shadow", memo=memo)                  # shadow decided, sent nothing
    b, out, oc = calls(msgs, T0 + GAP + 5, mode="on", memo=memo)[0]
    assert out is b and oc.reason == "warm_no_memo"


# ----------------------------------------------------------------- accounting and self-protection


def test_a_cold_commit_logs_the_dropped_tokens_net_of_the_marker_as_fresh_input():
    b, out, oc = cold(convo())
    kw = bp.ledger_kwargs(oc, model=MODEL, session="s", request_id="r1")
    assert kw["token_class"] == "in_tok" and kw["basis"] == "cold_write_avoided"
    assert kw["tokens_avoided"] == oc.dropped_tokens - oc.marker_tokens > 6 * 2500
    assert kw["tokens_spent"] == 0 and kw["model"] == MODEL and "dollar" not in json.dumps(kw)


def test_a_replay_logs_the_same_tokens_as_a_cache_read():
    (_, _, c1), (_, _, c2), (b3, out3, c3) = calls(convo(), T0, T0 + GAP, T0 + GAP + 10.0)
    kw = bp.ledger_kwargs(c3, model=MODEL, session="s", request_id="r2")
    assert c3.kind == "replay" and kw["token_class"] == "cache_read" and kw["basis"] == "replay_read_avoided"
    assert kw["tokens_avoided"] == c2.avoided_tokens > 0


def test_two_replays_that_read_nothing_switch_the_session_off():
    memo, msgs = bp.Memo(), convo()
    calls(msgs, T0, T0 + GAP, memo=memo)
    for k in (10.0, 20.0):
        (_, out, oc), = calls(msgs, T0 + GAP + k, memo=memo)
        assert oc.kind == "replay"
        bp.post_usage(oc, {"cache_read": 0}, memo=memo)
    (b, out, oc), = calls(msgs, T0 + GAP + 30.0, memo=memo)
    assert out is b and oc.reason == "session_disabled"


def test_a_replay_that_reads_the_cache_resets_the_streak():
    memo, msgs = bp.Memo(), convo()
    calls(msgs, T0, T0 + GAP, memo=memo)
    for k, read in ((10.0, 0), (20.0, 5000), (30.0, 0)):
        (_, _, oc), = calls(msgs, T0 + GAP + k, memo=memo)
        bp.post_usage(oc, {"cache_read": read}, memo=memo)
    (_, out, oc), = calls(msgs, T0 + GAP + 40.0, memo=memo)
    assert oc.kind == "replay" and oc.applied


def test_a_replay_counts_a_dropped_run_the_model_asked_for_again():
    memo, msgs = bp.Memo(), convo()
    calls(msgs, T0, T0 + GAP, memo=memo)
    later = msgs + rnd(7, path="src/mod_004/file_004.py") + tail(1)
    (_, _, oc), = calls(later, T0 + GAP + 10.0, memo=memo)
    assert oc.kind == "replay" and oc.regret_runs == 1


# ----------------------------------------------------------------------- the warm path (off)


def test_a_warm_decision_needs_allow_warm_and_a_short_break_even():
    cfg = bp.Config(allow_warm=True)
    (_, _, _), (b, out, oc) = calls(convo(), T0, T0 + 100.0, cfg=cfg)
    assert oc.kind == "warm_commit" and oc.applied and not oc.cold and oc.spent_tokens >= 0
    big = rnd(6, name="Edit", text="x" * 300_000)                    # a large kept round after the run
    (_, _, _), (b, out, oc) = calls(convo(mid=big), T0, T0 + 100.0, cfg=cfg)
    assert out is b and oc.reason == "no_candidate"                    # 40+ calls to break even: refused


# --------------------------------------------------------------------- bounds and privacy


def test_the_memo_is_bounded():
    memo = bp.Memo(max_sessions=3)
    b = body(convo())
    for i in range(6):
        bp.prune_branches(b, mode="shadow", session=f"s{i}", now=T0, memo=memo)
    assert len(memo) == 3 and memo.get(bp._key(b, "s0")) is None and memo.get(bp._key(b, "s5")) is not None


def test_events_and_counters_hold_counts_never_prompt_text():
    sink = lk.MemorySink()
    bp.COUNTERS.reset()
    calls(convo(), T0, T0 + GAP, sink=sink)
    text = json.dumps([e.to_dict() for e in sink.events]) + json.dumps(bp.COUNTERS.snapshot())
    assert "src/mod_" not in text and "helper_" not in text and "Fix the parser" not in text
    assert "cheaper: omitted" not in text and bp.COUNTERS.snapshot()["cold_commit"] == 1


def test_the_pass_over_a_large_history_stays_inside_the_latency_budget():
    msgs = [user("Fix the build")] + sum((rnd(i) for i in range(60)), []) + tail()
    times = []
    # 40 samples, so p95 is a percentile: under 20 it is the single slowest run
    for k in range(40):
        (_, _, _), (b, out, oc) = calls(msgs, T0, T0 + GAP, cfg=bp.Config(budget_ms=5000.0))
        assert oc.applied and bp._valid(out["messages"])
        times.append(oc.overhead_ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS


def test_the_last_messages_are_never_dropped():
    msgs = [user("Fix the build")] + sum((rnd(i) for i in range(6)), []) + tail(2)
    b, out, oc = cold(msgs)
    assert ids(out) == ["toolu_0002", "toolu_0003", "toolu_0004", "toolu_0005"]   # inside the last 12
    assert oc.protected["recent"] == 4 and oc.rounds == 2 and bp._valid(out["messages"])


def test_a_tool_use_key_is_not_a_reference():
    # `file_path` is a key of every Read; counting it would let any later call keep every earlier one
    edit = rnd(6, name="Edit", path="docs/unrelated/notes.txt", text="ok")
    b, out, oc = cold(convo(mid=edit))
    assert ids(out) == ["toolu_0006"] and "referenced" not in oc.protected


def test_a_long_unbroken_token_is_scanned_in_linear_time():
    import time
    for text in ("x" * 40_000, "a-" * 20_000, "x" * 40_000 + ".py"):
        start = time.perf_counter()
        bp._anchors(text)
        assert time.perf_counter() - start < 1.0       # a quadratic scan of this much takes many seconds


def test_one_oversized_result_keeps_its_round():
    big = "def f_" + "y" * 10 + "(v): return v\n" * 40_000
    b, out, oc = cold(convo(opts={2: {"text": big}}))
    assert oc.applied and "toolu_0002" in ids(out) and oc.protected["oversized"] == 1



# ------------------------------------------------- findings of the independent review, each with a test


def test_a_top_level_one_hour_breakpoint_is_a_one_hour_entry():
    (_, _, c1), (b2, o2, c2) = calls(convo(), T0, T0 + GAP, cache_control={"type": "ephemeral", "ttl": "1h"})
    assert c2.lifetime_s == bp.LONG_LIFETIME_S and not c2.cold and o2 is b2


def test_a_request_that_stood_down_still_refreshes_the_clock():
    memo, msgs = bp.Memo(), convo()
    bp.prune_branches(body(msgs), mode="on", session="s", now=T0, memo=memo)                  # first sight
    b = body(copy.deepcopy(msgs))
    bp.prune_branches(b, mode="on", session="s", now=T0 + 250.0, memo=memo, headers={"x-cheaper-literal": "1"})
    c = body(copy.deepcopy(msgs))
    out, oc = bp.prune_branches(c, mode="on", session="s", now=T0 + 450.0, memo=memo)
    assert not oc.cold and out is c                          # 200 s after the literal call, not 450 s
    bp.pre_forward(body(copy.deepcopy(msgs)), env={}, session="s", now=T0 + 700.0, memo=memo)   # layer off
    out, oc = bp.prune_branches(body(copy.deepcopy(msgs)), mode="on", session="s", now=T0 + 900.0, memo=memo)
    assert not oc.cold                                       # an off request refreshed it too


def test_a_replay_never_reaches_into_the_protected_tail():
    msgs = convo()
    for rewound in (msgs[:13], msgs[:13] + [asst("hm"), user("what now")]):
        memo = bp.Memo()
        calls(msgs, T0, T0 + GAP, memo=memo)                  # the cold commit
        b = body(copy.deepcopy(rewound))
        out, oc = bp.prune_branches(b, mode="on", session="s", now=T0 + GAP + 5, memo=memo)
        assert out is b and not oc.applied and oc.mismatches == 1    # the run is now inside the last 12


def test_a_failure_after_the_plan_leaves_no_decision_behind(monkeypatch):
    memo, msgs = bp.Memo(), convo()
    monkeypatch.setattr(bp, "_apply", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("x")))
    (_, _, _), (b, out, oc) = calls(msgs, T0, T0 + GAP, memo=memo)
    assert out is b and oc.reason == "error:RuntimeError" and oc.avoided_tokens == 0 and oc.rounds == 0
    monkeypatch.undo()
    (b3, out3, c3), = calls(msgs, T0 + GAP + 10.0, memo=memo)
    assert out3 is b3 and c3.reason == "warm_no_memo"        # nothing was committed by the failed call


def test_a_side_call_in_the_same_session_does_not_erase_the_memo():
    memo, msgs = bp.Memo(), convo()
    calls(msgs, T0, T0 + GAP, memo=memo)
    side = body([user("write a title for this chat")])
    out, oc = bp.prune_branches(side, mode="on", session="s", now=T0 + GAP + 5, memo=memo)
    assert out is side and oc.reason == "first_call"
    (_, _, c3), = calls(msgs, T0 + GAP + 10.0, memo=memo)
    assert c3.kind == "replay" and c3.applied


def test_paths_match_across_prose_punctuation_and_absolute_prefixes():
    a = bp._anchors("Read /repo/src/Foo.cs and Dockerfile")
    assert a & bp._anchors("edit src/Foo.cs.") and a & bp._anchors("update the Dockerfile please")
    # an extension the file-name list does not know, so only the path anchors can match
    assert bp._anchors("see src/data.zzz.") & bp._anchors("Read src/data.zzz")          # sentence dot stripped
    assert bp._anchors("Read /repo/src/data.zzz") & bp._anchors("check src/data.zzz")   # relative names absolute
    msgs = convo(opts={2: {"path": "/repo/src/Foo.cs"}})
    msgs[-1] = user("also check src/Foo.cs.")
    assert "toolu_0002" in ids(cold(msgs)[1])


def test_the_kill_switches_reach_the_layer():
    b = body(convo())
    on = {"CHEAPER_LAYER_BRANCH_PRUNE": "on"}
    out, oc = bp.pre_forward(b, env=on, session="s", now=T0, memo=bp.Memo())
    assert oc is not None and oc.mode == "on"                           # the env selects the mode
    out, oc = bp.pre_forward(b, env={"CHEAPER_LAYER_BRANCH_PRUNE": "shadow"}, session="s", now=T0,
                             memo=bp.Memo())
    assert oc.mode == "shadow"
    for env, headers in (
        ({}, None),                                                     # off by default
        ({"CHEAPER_LAYER_BRANCH_PRUNE": "onn"}, None),                  # a typo is off, never on
        ({**on, "CHEAPER_LAYERS_DISABLE": "1"}, None),                  # the kill-all switch
        (on, {"x-cheaper-layers-off": "branch_prune"}),                 # per request, by name
        (on, {"x-cheaper-layers-off": "all"}),
    ):
        out, oc = bp.pre_forward(b, env=env, headers=headers, session="s", now=T0, memo=bp.Memo())
        assert out is b and oc is None
