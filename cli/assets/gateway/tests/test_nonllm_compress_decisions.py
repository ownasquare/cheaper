"""nonllm_compress: one decision per block, kept; the re-issue miss signal; the shadow control."""

import json

import nonllm_compress as nc
import nonllm_text as nt
import pytest
from nonllm_fixtures import CANARY, UNCHECKED_MODEL, big, conv, fresh_states, result_text, step

ON = {"CHEAPER_LAYER_NONLLM_COMPRESS": "on"}
SHADOW = {"CHEAPER_LAYER_NONLLM_COMPRESS": "shadow"}


@pytest.fixture(autouse=True)
def states(monkeypatch):
    return fresh_states(monkeypatch)


def run(body, env=ON, sink=None):
    return nc.pre_forward(body, sink=sink, env=env, model=body.get("model"))


def short(body, mi):
    return "cheaper nonllm_compress" in result_text(body, mi)


def test_a_result_is_shortened_when_it_first_arrives_in_the_last_user_message_only():
    out, ctx = run(conv(step("t1"), step("t2")))
    assert short(out, 4) and not short(out, 2), "t1 was first seen in the history: never decided"
    assert (ctx.plan.n_new, ctx.plan.n_hist) == (1, 0)


def test_consecutive_turns_that_share_a_history_give_byte_identical_prefixes():
    outs, sent = [], []
    for k in range(1, 6):
        body = conv(*[step(f"t{i}") for i in range(1, k + 1)])
        out, _ = run(body)
        outs.append(out)
        sent.append(json.dumps(out["messages"], sort_keys=True))
    for k in range(1, 5):
        prev = outs[k - 1]["messages"]
        assert json.dumps(outs[k]["messages"][:len(prev)], sort_keys=True) == sent[k - 1], f"turn {k + 1}"
    assert all(short(outs[-1], 2 * i) for i in range(1, 6)), "every decided block stays shortened"


def test_a_block_decided_whole_stays_whole_on_every_later_turn():
    run(conv(step("t1", name="Read")))                       # full-fidelity tool: decided and recorded whole
    out, ctx = run(conv(step("t1", name="Read"), step("t2")))
    assert not short(out, 2) and short(out, 4)


def test_changing_the_full_fidelity_list_later_does_not_flip_a_block_already_shortened():
    run(conv(step("t1")))
    env = {**ON, nc.FULL_TOOLS_ENV: "Bash"}
    out, ctx = run(conv(step("t1"), step("t2")), env=env)
    assert short(out, 2), "t1 was shortened before the operator's change"
    assert not short(out, 4), "t2 is decided now, under the new list"


def test_a_block_first_seen_in_the_history_is_never_shortened_even_after_a_restart_style_state_loss(monkeypatch):
    run(conv(step("t1")))
    fresh_states(monkeypatch)                                 # the process restarted: the ledger is gone
    out, _ = run(conv(step("t1"), step("t2")))
    assert not short(out, 2) and short(out, 4)


def test_changed_text_under_a_known_id_is_not_treated_as_the_decided_block():
    run(conv(step("t1")))
    out, _ = run(conv(step("t1", text=big(tag="other")), step("t2")))
    assert not short(out, 2)


def test_a_result_whose_call_repeats_a_shortened_one_is_served_whole_and_counted_as_a_miss():
    run(conv(step("a", inp={"command": "npm test"})))
    out, ctx = run(conv(step("a", inp={"command": "npm test"}), step("b", inp={"command": "npm test"})))
    assert short(out, 2) and not short(out, 4), "the re-run result is passed through whole"
    assert ctx.plan.misses == 1 and nc.ON_STATE.tool_stats()["Bash"] == {"compressed": 1, "misses": 1, "disabled": False}
    out2, ctx2 = run(conv(step("a", inp={"command": "npm test"}), step("b", inp={"command": "npm test"}), step("c")))
    assert not short(out2, 4) and short(out2, 6) and ctx2.plan.misses == 0, "a miss is counted once, not per request"


def test_the_same_tool_with_a_different_input_is_not_a_miss():
    run(conv(step("a", inp={"command": "one"})))
    out, ctx = run(conv(step("a", inp={"command": "one"}), step("b", inp={"command": "two"})))
    assert short(out, 4) and ctx.plan.misses == 0


@pytest.mark.parametrize("compressed,misses,disabled", [(20, 3, True), (20, 2, False), (20, 0, False),
                                                        (19, 19, False), (100, 11, True), (100, 10, False)])
def test_a_tool_switches_off_above_ten_percent_misses_and_only_after_a_minimum_sample(compressed, misses, disabled):
    st = nc.State()
    for i in range(compressed):
        st.put(f"i{i}", "d", True, 100, "Bash", f"k{i}")
    for _ in range(misses):
        st.miss("Bash")
    assert st.disabled("Bash") is disabled and st.tool_stats()["Bash"]["disabled"] is disabled


def test_a_disabled_tool_is_exempt_for_new_blocks_while_blocks_already_shortened_stay_shortened(monkeypatch):
    st = nc.ON_STATE
    for i in range(20):
        st.put(f"old{i}", "d", True, 10, "Bash", f"k{i}")
    for _ in range(3):
        st.miss("Bash")
    run(conv(step("t1")))                                      # shortened? no: the tool is disabled
    out, ctx = run(conv(step("t1"), step("t2")))
    assert not short(out, 2) and not short(out, 4) and ctx.plan.exempt >= 1


def test_shadow_never_changes_the_body_and_keeps_its_own_state():
    b = conv(step("t1"), step("t2"))
    out, ctx = run(b, env=SHADOW)
    assert out is b and ctx.plan.n_new == 1 and not ctx.applied
    assert nc.ON_STATE.tool_stats() == {} and nc.SHADOW_STATE.tool_stats()["Bash"]["compressed"] == 1


def test_the_state_holds_ids_digests_names_and_counts_never_the_text():
    run(conv(step("t1", text=big(error_at=300))))
    dumped = repr(nc.ON_STATE._ledger) + repr(nc.ON_STATE._calls) + repr(nc.ON_STATE._stats)
    assert CANARY not in dumped and "filler" not in dumped


def test_the_ledger_is_bounded_and_evicts_the_oldest_first():
    st = nc.State(cap=3)
    for i in range(5):
        st.put(f"i{i}", "d", False, 0, "Bash")
    assert st.get("i0") is None and st.get("i1") is None and st.get("i4") is not None


def test_a_list_of_text_blocks_becomes_one_text_block_and_a_str_stays_a_str():
    b = conv(step("t1"))
    half = big().split("\n")
    b["messages"][2]["content"][0]["content"] = [{"type": "text", "text": "\n".join(half[:300])},
                                                 {"type": "text", "text": "\n".join(half[300:])}]
    out, _ = run(b)
    c = out["messages"][2]["content"][0]["content"]
    assert isinstance(c, list) and len(c) == 1 and c[0]["type"] == "text" and "cheaper nonllm_compress" in c[0]["text"]
    assert isinstance(run(conv(step("t2")))[0]["messages"][2]["content"][0]["content"], str)


def test_the_blocks_other_keys_and_every_other_message_survive_untouched():
    b = conv(step("t1", cache_control={"type": "ephemeral"}), system=[{"type": "text", "text": "s"}], tools=[{"name": "x"}])
    out, _ = run(b)
    blk = out["messages"][2]["content"][0]
    assert blk["cache_control"] == {"type": "ephemeral"} and blk["tool_use_id"] == "t1" and blk["type"] == "tool_result"
    assert out["system"] is b["system"] and out["tools"] is b["tools"]
    assert out["messages"][0] is b["messages"][0] and out["messages"][1] is b["messages"][1]
    assert UNCHECKED_MODEL == out["model"]
