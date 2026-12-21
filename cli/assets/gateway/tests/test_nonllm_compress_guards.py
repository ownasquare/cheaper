"""nonllm_compress: every stand-down and every refusal, one named test each."""

import copy

import layer_kit as lk
import nonllm_compress as nc
import pytest
from nonllm_fixtures import CHECKED_MODEL, UNCHECKED_MODEL, big, conv, fresh_states, result_text, step

ON = {"CHEAPER_LAYER_NONLLM_COMPRESS": "on"}
SHADOW = {"CHEAPER_LAYER_NONLLM_COMPRESS": "shadow"}


@pytest.fixture(autouse=True)
def states(monkeypatch):
    return fresh_states(monkeypatch)


class Sink:
    def __init__(self):
        self.events = []

    def record(self, ev):
        self.events.append(ev)


def run(body, env=ON, headers=None, **kw):
    sink = Sink()
    out, ctx = nc.pre_forward(body, headers=headers, sink=sink, env=env, model=body.get("model"), **kw)
    return out, ctx, sink


def shortened(out, mi=2):
    return "cheaper nonllm_compress" in result_text(out, mi)


@pytest.mark.parametrize("model", ["claude-opus-4-8", "claude-sonnet-4-5", "claude-haiku-4-5-20251001",
                                   "claude-opus-5", "claude-sonnet-5", "claude-3-5-sonnet-20241022",
                                   "claude-3-opus-20240229", "claude-sonnet-4-20250514",
                                   "claude-3-7-sonnet-20250219", "claude-3-5-haiku-latest",
                                   "claude-opus-4-1-20250805"])
def test_models_that_do_not_run_the_prefix_check_are_not_checked(model):
    assert nc.prefix_check_applies(model) is False


@pytest.mark.parametrize("model", ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2",
                                   "claude-fable-5-1", "claude-mythos-5-1", "claude-future-9", "gpt-5", "", None,
                                   "claude-opus-5-5[1m]", "claude-haiku-5", "claude-opus-5-1",
                                   "claude-sonnet-5-5-20261201", "anthropic.claude-sonnet-5-5-v1:0"])
def test_every_other_model_and_every_unknown_id_counts_as_checked_fail_closed(model):
    assert nc.prefix_check_applies(model) is True


def test_a_checked_model_stands_down_by_default_and_the_reason_is_counted():
    out, ctx, sink = run(conv(step("t1"), model=CHECKED_MODEL))
    assert out["messages"][2]["content"][0]["content"] == big(tag="t1") and ctx.plan.reason == "thinking_checked_model"
    assert sink.events[0].action == "skip:thinking_checked_model" and nc.ON_STATE.tool_stats() == {}


def test_a_checked_model_may_be_shortened_only_when_thinking_is_explicitly_disabled_and_no_thinking_block_exists():
    b = conv(step("t1"), model=CHECKED_MODEL, thinking={"type": "disabled"})
    assert shortened(run(b)[0])
    adaptive = conv(step("t1"), model=CHECKED_MODEL, thinking={"type": "adaptive"})
    assert not shortened(run(adaptive)[0])
    absent = conv(step("t1"), model=CHECKED_MODEL)                       # absent means adaptive on these models
    assert not shortened(run(absent)[0])
    with_block = conv(step("t1"), model=CHECKED_MODEL, thinking={"type": "disabled"})
    with_block["messages"][1]["content"].insert(0, {"type": "thinking", "thinking": "", "signature": "s"})
    assert not shortened(run(with_block)[0])


def test_a_context_management_edit_on_the_body_stands_down_the_whole_layer():
    out, ctx, _ = run(conv(step("t1"), context_management={"edits": []}))
    assert ctx.plan.reason == "context_management" and not shortened(out)


def test_a_non_anthropic_family_and_a_non_messages_body_are_skipped():
    out, ctx, _ = run(conv(step("t1")), provider="openai")
    assert ctx.plan.reason == "provider" and not shortened(out)
    for bad in ({"model": "m"}, {"messages": "x", "model": "m"}, [], "x", None):
        out, ctx = nc.pre_forward(bad, sink=None, env=ON, model="claude-opus-4-8")
        assert out is bad and ctx.plan.reason == "shape"


def test_off_is_a_true_noop_no_state_no_event_no_context():
    b = conv(step("t1"))
    out, ctx, sink = run(b, env={})
    assert out is b and ctx is None and sink.events == [] and nc.ON_STATE.tool_stats() == {}


@pytest.mark.parametrize("env,headers", [({"CHEAPER_LAYERS_DISABLE": "1", **ON}, None),
                                          (ON, {"x-cheaper-layers-off": "nonllm_compress"}),
                                          (ON, {"x-cheaper-layers-off": "all"})])
def test_both_kill_switches_win_over_the_mode(env, headers):
    b = conv(step("t1"))
    out, ctx, sink = run(b, env=env, headers=headers)
    assert out is b and ctx is None and sink.events == []


def test_the_layer_is_registered_and_off_by_default():
    assert "nonllm_compress" in lk.LAYERS and lk.layer_mode("nonllm_compress", env={}) == "off"


@pytest.mark.parametrize("name", ["Read", "Edit", "MultiEdit", "Write", "NotebookEdit", "TodoWrite"])
def test_full_fidelity_tools_are_never_shortened(name):
    out, ctx, _ = run(conv(step("t1", name=name)))
    assert not shortened(out) and ctx.plan.exempt == 1


def test_the_operator_can_add_a_tool_to_the_full_fidelity_list_but_not_remove_a_default():
    env = {**ON, nc.FULL_TOOLS_ENV: "Bash, Grep"}
    assert not shortened(run(conv(step("t1", name="Bash")), env=env)[0])
    assert shortened(run(conv(step("t2", name="Glob")), env=env)[0])
    assert {"Read", "Edit", "Write"} <= nc.full_tools({nc.FULL_TOOLS_ENV: "Bash"})


def test_an_error_result_is_never_shortened():
    assert not shortened(run(conv(step("t1", is_error=True)))[0])


def test_a_result_under_the_floor_is_never_shortened():
    assert not shortened(run(conv(step("t1", text="x\n" * 1999)))[0])


def test_a_result_with_an_image_block_or_a_cache_marked_inner_block_is_never_shortened():
    b = conv(step("t1"))
    b["messages"][2]["content"][0]["content"] = [{"type": "text", "text": big()}, {"type": "image", "source": {}}]
    assert run(b)[0] is b
    c = conv(step("t1"))
    c["messages"][2]["content"][0]["content"] = [{"type": "text", "text": big(), "cache_control": {"type": "ephemeral"}}]
    assert run(c)[0] is c


def test_a_result_with_no_matching_tool_use_is_left_alone_because_its_tool_is_unknown():
    b = conv(step("t1"))
    del b["messages"][1]
    assert run(b)[0] is b


def test_a_fault_inside_the_layer_is_swallowed_counted_and_the_body_is_untouched(monkeypatch):
    monkeypatch.setattr(nc, "plan_request", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    b = conv(step("t1"))
    out, ctx, sink = run(b)
    assert out is b and ctx.plan.reason == "error:RuntimeError" and sink.events[0].action.startswith("skip:error")


def test_the_callers_body_is_never_mutated():
    b = conv(step("t1"), step("t2"))
    before = copy.deepcopy(b)
    out, _, _ = run(b)
    assert b == before and out is not b and shortened(out, 4)


def test_the_marker_never_tells_the_model_to_repeat_a_call_that_may_not_be_safe_to_repeat():
    out = run(conv(step("t1")))[0]
    text = result_text(out, 2)
    assert "If running the same call again is safe" in text and "narrower read-only command" in text
    assert text.count("Re-run the same call") == 0


def test_more_tool_result_text_than_the_scan_limit_is_a_counted_stand_down(monkeypatch):
    monkeypatch.setattr(nc, "MAX_SCAN_CHARS", 1000)
    out, ctx, sink = run(conv(step("t1")))
    assert ctx.plan.reason == "too_large" and sink.events[0].action == "skip:too_large" and not shortened(out)


def test_when_nothing_is_eligible_the_action_says_so_not_ok():
    out, ctx, sink = run(conv(step("t1", text="short")))
    assert sink.events[0].action == "skip:nothing_eligible"


def test_a_redacted_thinking_block_alone_also_blocks_a_thinking_disabled_checked_model():
    b = conv(step("t1"), model=CHECKED_MODEL, thinking={"type": "disabled"})
    b["messages"][1]["content"].insert(0, {"type": "redacted_thinking", "data": "x"})
    assert not shortened(run(b)[0])
