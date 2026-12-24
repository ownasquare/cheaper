"""nonllm_compress: one decision per block, kept; the re-issue miss signal; the shadow control."""

import json

import nonllm_compress as nc
import pytest
from nonllm_fixtures import CANARY, UNCHECKED_MODEL, big, conv, fresh_states, result_text, step

ON = {"CHEAPER_LAYER_NONLLM_COMPRESS": "on"}
SHADOW = {"CHEAPER_LAYER_NONLLM_COMPRESS": "shadow"}


@pytest.fixture(autouse=True)
def states(monkeypatch):
    return fresh_states(monkeypatch)


def run(body, env=ON, sink=None, session=""):
    return nc.pre_forward(body, sink=sink, env=env, model=body.get("model"), session=session)


def short(body, mi):
    return "cheaper nonllm_compress" in result_text(body, mi)


def commit(st, key, compressed, tool="Bash", call=None, miss=False):
    p = nc.Plan("ok")
    p.puts.append((key, compressed, 100, True, tool))
    if call:
        p.calls_add.append(call)
    if miss:
        p.miss_tools.append(tool)
    return st.commit(p)


def test_a_result_is_shortened_when_it_first_arrives_in_the_last_user_message_only():
    out, ctx = run(conv(step("t1"), step("t2")))
    assert short(out, 4) and not short(out, 2), "t1 was first seen in the history: never decided"
    assert (ctx.plan.n_new, ctx.plan.n_hist) == (1, 0)


def test_consecutive_turns_that_share_a_history_give_byte_identical_prefixes():
    outs, sent = [], []
    for k in range(1, 6):
        out, _ = run(conv(*[step(f"t{i}") for i in range(1, k + 1)]))
        outs.append(out)
        sent.append(json.dumps(out["messages"], sort_keys=True))
    for k in range(1, 5):
        prev = outs[k - 1]["messages"]
        assert json.dumps(outs[k]["messages"][:len(prev)], sort_keys=True) == sent[k - 1], f"turn {k + 1}"
    assert all(short(outs[-1], 2 * i) for i in range(1, 6)), "every decided block stays shortened"


def test_a_block_decided_whole_stays_whole_on_every_later_turn():
    run(conv(step("t1", name="Read")))
    out, _ = run(conv(step("t1", name="Read"), step("t2")))
    assert not short(out, 2) and short(out, 4)


def test_changing_the_full_fidelity_list_later_does_not_flip_a_block_already_shortened():
    run(conv(step("t1")))
    out, _ = run(conv(step("t1"), step("t2")), env={**ON, nc.FULL_TOOLS_ENV: "Bash"})
    assert short(out, 2), "t1 was shortened before the operator's change"
    assert not short(out, 4), "t2 is decided now, under the new list"


def test_a_block_first_seen_in_the_history_is_never_shortened_even_after_a_state_loss(monkeypatch):
    run(conv(step("t1")))
    fresh_states(monkeypatch)                                 # the process restarted: the ledger is gone
    out, _ = run(conv(step("t1"), step("t2")))
    assert not short(out, 2) and short(out, 4)


def test_changed_text_under_a_known_id_is_not_treated_as_the_decided_block():
    run(conv(step("t1")))
    out, _ = run(conv(step("t1", text=big(tag="other")), step("t2")))
    assert not short(out, 2)


def test_two_conversations_that_reuse_an_id_with_different_output_never_share_a_decision():
    run(conv(step("call_1", text=big(tag="A"))))                      # conversation A shortens call_1
    run(conv(step("call_1", text=big(tag="B"))))                      # conversation B reuses the id
    out, _ = run(conv(step("call_1", text=big(tag="A")), step("call_2", text=big(tag="A2"))))
    assert short(out, 2), "A's earlier block is still shortened: B's decision did not overwrite it"


def test_a_block_keeps_the_output_shape_it_was_decided_in_even_if_the_client_changes_the_shape():
    b = conv(step("t1"))
    first, _ = run(b)
    assert isinstance(first["messages"][2]["content"][0]["content"], str)
    again = conv(step("t1"), step("t2"))
    again["messages"][2]["content"][0]["content"] = [{"type": "text", "text": big(tag="t1")}]
    out, _ = run(again)
    assert out["messages"][2]["content"][0]["content"] == first["messages"][2]["content"][0]["content"]


def test_a_decision_is_committed_only_after_the_body_was_built(monkeypatch):
    real = nc.apply_changes
    monkeypatch.setattr(nc, "apply_changes", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    b = conv(step("t1"))
    out, ctx = run(b)
    assert out is b and ctx.plan.reason == "error:RuntimeError" and len(nc.ON_STATE._ledger) == 0
    monkeypatch.setattr(nc, "apply_changes", real)
    out2, _ = run(conv(step("t1"), step("t2")))
    assert not short(out2, 2), "t1 went out whole once, so it must stay whole"


def test_a_result_whose_call_repeats_a_shortened_one_is_served_whole_and_counted_once():
    run(conv(step("a", inp={"command": "npm test"})))
    out, ctx = run(conv(step("a", inp={"command": "npm test"}), step("b", inp={"command": "npm test"})))
    assert short(out, 2) and not short(out, 4), "the re-run result is passed through whole"
    assert ctx.plan.misses == 1 and nc.ON_STATE.tool_stats()["Bash"] == {"compressed": 1, "misses": 1, "disabled": False}
    out2, ctx2 = run(conv(step("a", inp={"command": "npm test"}), step("b", inp={"command": "npm test"}),
                          step("c", inp={"command": "npm test"})))
    assert not short(out2, 4) and not short(out2, 6) and ctx2.plan.misses == 0
    assert nc.ON_STATE.tool_stats()["Bash"]["misses"] == 1, "one shortened result, one miss, however often it is repeated"


def test_two_identical_calls_in_one_request_are_not_a_miss_of_each_other():
    two = conv([step("a", inp={"command": "ls"})[0], step("b", inp={"command": "ls"})[0],
                {"role": "user", "content": [step("a", inp={"command": "ls"})[1]["content"][0],
                                             step("b", inp={"command": "ls"})[1]["content"][0]]}])
    out, ctx = run(two)
    assert ctx.plan.n_new == 2 and ctx.plan.misses == 0


def test_the_same_command_in_two_different_conversations_is_not_a_miss():
    run(conv(step("a", inp={"command": "git status"})), session="A")
    other = conv(step("b", inp={"command": "git status"}))
    other["messages"][0] = {"role": "user", "content": "a different conversation"}
    out, ctx = run(other, session="B")
    assert ctx.plan.misses == 0 and short(out, 2)


def test_the_same_tool_with_a_different_input_is_not_a_miss():
    run(conv(step("a", inp={"command": "one"})))
    out, ctx = run(conv(step("a", inp={"command": "one"}), step("b", inp={"command": "two"})))
    assert short(out, 4) and ctx.plan.misses == 0


@pytest.mark.parametrize("compressed,misses,disabled", [(20, 3, True), (20, 2, False), (20, 0, False),
                                                        (19, 19, False), (100, 11, True), (100, 10, False)])
def test_a_tool_switches_off_above_ten_percent_misses_and_only_after_a_minimum_sample(compressed, misses, disabled):
    st = nc.State()
    for i in range(compressed):
        commit(st, f"k{i}", True)
    for i in range(misses):
        commit(st, f"m{i}", False, miss=True)
    assert st.disabled("Bash") is disabled and st.tool_stats()["Bash"]["disabled"] is disabled


def test_the_switch_off_is_reported_once_and_a_tool_can_be_reset_by_the_operator():
    st = nc.State()
    for i in range(20):
        commit(st, f"k{i}", True)
    assert commit(st, "m0", False, miss=True) == [] and commit(st, "m1", False, miss=True) == []
    assert commit(st, "m2", False, miss=True) == ["Bash"] and commit(st, "m3", False, miss=True) == []
    st.reset_tool("Bash")
    assert st.disabled("Bash") is False and st.tool_stats() == {}


def test_old_history_cannot_pin_a_tools_rate_because_the_counts_halve_past_a_limit():
    st = nc.State()
    for i in range(nc.FORGET_AT + 1):
        commit(st, f"k{i}", True)
    assert st.tool_stats()["Bash"]["compressed"] == (nc.FORGET_AT + 1) // 2


def test_a_disabled_tool_is_exempt_for_new_blocks_and_the_event_counts_it(monkeypatch):
    for i in range(20):
        commit(nc.ON_STATE, f"old{i}", True)
    for i in range(3):
        commit(nc.ON_STATE, f"miss{i}", False, miss=True)
    out, ctx = run(conv(step("t1")))
    assert not short(out, 2) and ctx.plan.exempt == 1


def test_a_switch_off_is_carried_on_the_event_for_the_counters():
    class Sink:
        events = []

        def record(self, ev):
            self.events.append(ev)

    for i in range(20):
        commit(nc.ON_STATE, f"old{i}", True)
    for i in range(2):
        commit(nc.ON_STATE, f"miss{i}", False, miss=True)
    run(conv(step("a", inp={"command": "x"})))
    s = Sink()
    nc.pre_forward(conv(step("a", inp={"command": "x"}), step("b", inp={"command": "x"})), sink=s, env=ON, model=UNCHECKED_MODEL)
    assert s.events[0].detail["disabled_now"] == ["Bash"] and s.events[0].detail["sums"]["tools_disabled"] == 1


def test_shadow_never_changes_the_body_and_keeps_its_own_state():
    b = conv(step("t1"), step("t2"))
    out, ctx = run(b, env=SHADOW)
    assert out is b and ctx.plan.n_new == 1 and not ctx.applied
    assert nc.ON_STATE.tool_stats() == {} and nc.SHADOW_STATE.tool_stats()["Bash"]["compressed"] == 1


def test_the_state_holds_digests_names_and_counts_never_the_text_or_an_input():
    run(conv(step("t1", text=big(error_at=300), inp={"command": f"echo {CANARY}"})))
    assert len(nc.ON_STATE._ledger) == 1 and len(nc.ON_STATE._calls) == 1, "something was decided and recorded"
    dumped = repr(nc.ON_STATE._ledger) + repr(nc.ON_STATE._calls) + repr(nc.ON_STATE._stats)
    assert CANARY not in dumped and "filler" not in dumped and "echo" not in dumped and "t1" not in dumped


def test_state_is_bounded_in_entries_in_key_size_and_in_tool_names_and_evictions_are_counted():
    st = nc.State(cap=3, calls_cap=2, stats_cap=2)
    for i in range(5):
        commit(st, f"i{i}", True, tool=f"T{i}", call=("s", "T", f"k{i}"))
    assert st.get("i0") is None and st.get("i4") is not None and len(st._ledger) == 3
    assert len(st._calls) == 2 and st.evictions == 2 + 3
    assert st.admits("T0") and not st.admits("brand-new-tool")
    run(conv(step("x" * 200000, text=big())))
    assert len(nc.ON_STATE._ledger) == 1
    assert all(len(k) == 32 for k in nc.ON_STATE._ledger), "a 200 KB id still costs a 16-byte digest"


def test_a_tool_name_over_sixty_four_characters_is_never_decided():
    out, ctx = run(conv(step("t1", name="N" * 65)))
    assert not short(out, 2) and nc.ON_STATE.tool_stats() == {}


def test_more_tool_text_than_the_scan_limit_stands_the_layer_down_for_that_request(monkeypatch):
    monkeypatch.setattr(nc, "MAX_SCAN_CHARS", 10000)
    out, ctx = run(conv(step("t1"), step("t2")))
    assert ctx.plan.reason == "too_large" and not short(out, 4) and nc.ON_STATE._ledger == {}


def test_a_list_of_text_blocks_becomes_one_text_block_and_a_str_stays_a_str():
    b = conv(step("t1"))
    half = big().split("\n")
    b["messages"][2]["content"][0]["content"] = [{"type": "text", "text": "\n".join(half[:300])},
                                                 {"type": "text", "text": "\n".join(half[300:])}]
    c = run(b)[0]["messages"][2]["content"][0]["content"]
    assert isinstance(c, list) and len(c) == 1 and "cheaper nonllm_compress" in c[0]["text"]
    assert isinstance(run(conv(step("t2")))[0]["messages"][2]["content"][0]["content"], str)


def test_an_inner_block_with_extra_keys_such_as_citations_is_left_alone():
    b = conv(step("t1"))
    b["messages"][2]["content"][0]["content"] = [{"type": "text", "text": big(), "citations": [{"x": 1}]}]
    assert run(b)[0] is b


def test_the_blocks_other_keys_and_every_other_message_survive_untouched():
    b = conv(step("t1", cache_control={"type": "ephemeral"}), system=[{"type": "text", "text": "s"}], tools=[{"name": "x"}])
    out, _ = run(b)
    blk = out["messages"][2]["content"][0]
    assert blk["cache_control"] == {"type": "ephemeral"} and blk["tool_use_id"] == "t1" and blk["type"] == "tool_result"
    assert out["system"] is b["system"] and out["tools"] is b["tools"]
    assert out["messages"][0] is b["messages"][0] and out["messages"][1] is b["messages"][1]


def _two_text_blocks():
    half = big().split("\n")
    return [{"type": "text", "text": "\n".join(half[:300])}, {"type": "text", "text": "\n".join(half[300:])}]


def test_a_list_shaped_result_is_re_sent_in_the_same_list_shape_byte_for_byte():
    b = conv(step("t1"))
    b["messages"][2]["content"][0]["content"] = _two_text_blocks()
    first, _ = run(b)
    again = conv(step("t1"), step("t2"))
    again["messages"][2]["content"][0]["content"] = _two_text_blocks()
    out, _ = run(again)
    assert isinstance(out["messages"][2]["content"][0]["content"], list)
    assert json.dumps(out["messages"][2], sort_keys=True) == json.dumps(first["messages"][2], sort_keys=True)


def test_several_results_in_one_user_message_after_a_text_block_are_each_shortened():
    a, b = step("a"), step("b")
    msg = {"role": "user", "content": [{"type": "text", "text": "note"}, a[1]["content"][0], b[1]["content"][0]]}
    out, ctx = run(conv([a[0], b[0], msg]))
    assert ctx.plan.n_new == 2 and out["messages"][3]["content"][0] == {"type": "text", "text": "note"}
    assert "cheaper nonllm_compress" in result_text(out, 3, 1) and "cheaper nonllm_compress" in result_text(out, 3, 2)


def test_a_tool_that_is_switched_off_later_keeps_its_earlier_shortened_blocks():
    run(conv(step("t1")))
    for i in range(20):
        commit(nc.ON_STATE, f"o{i}", True)
    for i in range(3):
        commit(nc.ON_STATE, f"m{i}", False, miss=True)
    assert nc.ON_STATE.disabled("Bash")
    out, _ = run(conv(step("t1"), step("t2")))
    assert short(out, 2) and not short(out, 4)


def test_identical_output_under_a_new_id_for_the_same_call_is_a_miss_not_a_second_shortening():
    same = big(tag="same")
    run(conv(step("a", inp={"command": "npm test"}, text=same)))
    out, ctx = run(conv(step("a", inp={"command": "npm test"}, text=same),
                        step("b", inp={"command": "npm test"}, text=same)))
    assert short(out, 2) and not short(out, 4) and ctx.plan.misses == 1


def test_the_same_command_in_another_session_is_not_a_miss():
    run(conv(step("a", inp={"command": "git status"})), session="A")
    out, ctx = run(conv(step("b", inp={"command": "git status"})), session="B")
    assert ctx.plan.misses == 0 and short(out, 2)


def test_the_same_command_in_the_same_session_after_a_different_first_message_is_not_a_miss():
    run(conv(step("a", inp={"command": "git status"})), session="A")
    other = conv(step("b", inp={"command": "git status"}))
    other["messages"][0] = {"role": "user", "content": "a different conversation"}
    out, ctx = run(other, session="A")
    assert ctx.plan.misses == 0 and short(out, 2)


def test_a_new_tool_is_not_decided_once_the_tool_table_is_full(monkeypatch):
    st = nc.State(stats_cap=1)
    monkeypatch.setattr(nc, "ON_STATE", st)
    commit(st, "k0", True, tool="Bash")
    out, _ = run(conv(step("t1", name="Grep")))
    assert not short(out, 2) and "Grep" not in st.tool_stats()


def test_reading_a_decision_keeps_it_from_being_evicted_first():
    st = nc.State(cap=2)
    commit(st, "a", True)
    commit(st, "b", True)
    assert st.get("a") is not None
    commit(st, "c", True)
    assert st.get("b") is None and st.get("a") is not None and st.get("c") is not None


def test_a_decided_block_that_can_no_longer_be_shortened_is_counted_unstable_not_hidden(monkeypatch):
    run(conv(step("t1")))
    monkeypatch.setattr(nc.nt, "compress_text", lambda text: None)
    out, ctx = run(conv(step("t1"), step("t2")))
    assert ctx.plan.unstable == 1 and not short(out, 2)


def test_an_explicit_is_error_false_is_still_shortened():
    assert short(run(conv(step("t1", is_error=False)))[0], 2)


@pytest.mark.parametrize("bad", [None, ["x"], 12])
def test_a_missing_or_non_string_tool_use_id_is_skipped_without_an_error(bad):
    b = conv(step("t1"), step("t2"))
    b["messages"][4]["content"][0]["tool_use_id"] = bad
    out, ctx = run(b)
    assert ctx.plan.reason == "ok" and out is b and not short(out, 4)


def test_exactly_four_thousand_characters_is_shortened_and_one_fewer_is_not():
    assert short(run(conv(step("t1", text="x\n" * 2000)))[0], 2)
    assert not short(run(conv(step("t2", text="x\n" * 1999 + "y")))[0], 2)


def test_a_sixty_four_character_tool_name_is_accepted():
    out, _ = run(conv(step("t1", name="N" * 64)))
    assert short(out, 2) and nc.ON_STATE.tool_stats()["N" * 64]["compressed"] == 1


def test_a_list_shaped_result_counts_toward_the_scan_limit(monkeypatch):
    monkeypatch.setattr(nc, "MAX_SCAN_CHARS", 10000)
    b = conv(step("t1"))
    b["messages"][2]["content"][0]["content"] = [{"type": "text", "text": big()}]
    out, ctx = run(b)
    assert ctx.plan.reason == "too_large" and out is b


def test_forgetting_halves_the_misses_with_the_compressed_count_so_the_rate_is_kept():
    st = nc.State()
    for i in range(nc.FORGET_AT):
        commit(st, f"k{i}", True)
    for i in range(nc.FORGET_AT // 10):
        commit(st, f"m{i}", False, miss=True)
    commit(st, "last", True)
    assert st.tool_stats()["Bash"] == {"compressed": (nc.FORGET_AT + 1) // 2,
                                       "misses": (nc.FORGET_AT // 10) // 2, "disabled": False}


def test_an_under_floor_result_of_an_exempt_tool_leaves_no_trace_in_the_ledger():
    run(conv(step("t1", name="Read", text="short")))
    assert len(nc.ON_STATE._ledger) == 0


def test_many_threads_committing_to_one_state_stay_bounded_and_raise_nothing():
    import threading
    st, errors = nc.State(cap=50), []

    def work(n):
        try:
            for i in range(200):
                commit(st, f"{n}-{i}", i % 2 == 0, tool=f"T{n}")
        except BaseException as exc:                      # noqa: BLE001
            errors.append(exc)

    ts = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert errors == [] and len(st._ledger) == 50 and st.evictions == 8 * 200 - 50
