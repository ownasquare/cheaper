"""output_budget: a length hint on tool-free requests, never a cap.

The properties worth pinning are the negative ones: the layer must leave `max_tokens`,
`system`, `tools` and every earlier message alone, and must stand down for every
request it could damage.
"""

import json
import os
import time

import pytest

import layer_kit as lk
import output_budget as ob
import task_class as tc

ON = {"CHEAPER_LAYER_BUDGET": "on"}
SHADOW = {"CHEAPER_LAYER_BUDGET": "shadow"}


def body(text="Please summarize this report.", **kw):
    # claude-haiku-4-5 does not run the provider's thinking prefix check, so the hint may act on it.
    b = {"model": "claude-haiku-4-5", "max_tokens": 4096, "system": "be helpful",
         "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


def run(b, env=ON, **kw):
    sink = lk.MemorySink()
    out, ctx = ob.pre_forward(b, env=env, sink=sink, **kw)
    return out, ctx, sink


def test_off_by_default_returns_the_same_object_and_records_nothing():
    b = body()
    out, ctx, sink = run(b, env={})
    assert out is b and ctx is None and sink.events == []


def test_on_appends_one_hint_to_the_last_user_turn_only():
    b = body()
    out, ctx, sink = run(b)
    assert out is not b
    assert out["messages"][0]["content"] == (
        "Please summarize this report.\n\n" + ob.hint_text(400))
    assert b["messages"][0]["content"] == "Please summarize this report."   # input untouched
    assert ctx.applied and sink.events[0].action == "apply"
    assert sink.events[0].detail["task_class"] == tc.SUMMARIZE
    assert sink.events[0].detail["target"] == 400


def test_max_tokens_system_and_tools_are_never_touched():
    for env in (ON, SHADOW):
        b = body(system=[{"type": "text", "text": "S", "cache_control": {"type": "ephemeral"}}])
        out, _, _ = run(b, env=env)
        assert out["max_tokens"] == 4096
        assert out["system"] is b["system"]
        assert out["model"] == b["model"]


def test_earlier_messages_are_the_same_objects_so_the_cached_prefix_is_untouched():
    b = body()
    b["messages"] = [
        {"role": "user", "content": "Explain recursion."},
        {"role": "assistant", "content": "It is when..."},
        {"role": "user", "content": "Explain closures."}]
    out, ctx, _ = run(b)
    assert ctx.applied
    assert out["messages"][0] is b["messages"][0] and out["messages"][1] is b["messages"][1]
    assert out["messages"][2] is not b["messages"][2]


def test_list_content_gets_an_appended_text_block():
    b = body()
    b["messages"][0]["content"] = [
        {"type": "text", "text": "Summarize this", "cache_control": {"type": "ephemeral"}}]
    out, ctx, _ = run(b)
    blocks = out["messages"][0]["content"]
    assert ctx.applied and len(blocks) == 2
    assert blocks[0] is b["messages"][0]["content"][0]
    assert blocks[1] == {"type": "text", "text": ob.hint_text(400)}
    assert len(b["messages"][0]["content"]) == 1


def test_shadow_decides_and_records_but_never_changes_the_body():
    b = body()
    out, ctx, sink = run(b, env=SHADOW)
    assert out is b and ctx.applied is False and ctx.plan.apply is True
    ev = sink.events[0]
    assert ev.action == "shadow" and ev.applied is False and ev.detail["target"] == 400


@pytest.mark.parametrize("mk,reason", [
    (lambda: body(tools=[{"name": "t", "input_schema": {}}]), "has_tools"),
    (lambda: body("Fix this crash"), "critical_class"),
    (lambda: body("Write a function that sorts a list"), "critical_class"),
    (lambda: body("Good morning"), "class_not_hinted"),
    (lambda: body(max_tokens=200), "client_cap_lower"),
    (lambda: body(max_tokens=400), "client_cap_lower"),
])
def test_it_stands_down_and_says_why(mk, reason):
    b = mk()
    out, ctx, sink = run(b)
    assert out is b and ctx.applied is False
    assert sink.events[0].action == "skip:" + reason


def test_a_tool_result_turn_is_skipped():
    b = body()
    b["messages"] = [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": "ok"},
        {"type": "text", "text": "summarize that"}]}]
    out, _, sink = run(b)
    assert out is b and sink.events[0].action == "skip:tool_result_turn"


def test_non_anthropic_provider_and_bad_shapes_are_skipped():
    b = body()
    out, _, sink = run(b, provider="openai")
    assert out is b and sink.events[0].action == "skip:provider"
    for bad in (None, {}, {"model": "m"}, {"messages": []}, "x"):
        out, _, sink = run(bad)
        assert out is bad and sink.events[0].action in ("skip:shape", "skip:error:AttributeError")


def test_no_user_turn_is_skipped():
    b = body()
    b["messages"] = [{"role": "assistant", "content": "hi"}]
    out, _, sink = run(b)
    assert out is b and sink.events[0].action == "skip:no_user_turn"


def test_it_is_idempotent_a_hinted_request_is_not_hinted_again():
    out1, _, _ = run(body())
    out2, ctx2, sink2 = run(out1)
    assert out2 is out1 and sink2.events[0].action == "skip:already_hinted"
    assert out2["messages"][0]["content"].count(ob._HINT_STEM) == 1


# ---- a hint the client never resends must not land in front of a signed thinking block ----------

SIGNED = {"type": "thinking", "thinking": "t", "signature": "sig"}


def _second_turn(first: dict) -> dict:
    """What a client sends next: its own turn 0, not the hinted one, then the reply and a new turn."""
    return {**first, "messages": first["messages"] + [
        {"role": "assistant", "content": [dict(SIGNED), {"type": "text", "text": "Yes."}]},
        {"role": "user", "content": "Explain closures."}]}


@pytest.mark.parametrize("thinking", [{"type": "enabled", "budget_tokens": 1024}, {"type": "adaptive"}])
@pytest.mark.parametrize("model", ["claude-haiku-4-5", "claude-haiku-5-5"])
def test_a_thinking_conversation_sends_every_earlier_turn_as_the_client_wrote_it(thinking, model):
    first = body("Explain recursion.", thinking=thinking, model=model)
    out1, _, sink1 = run(first)
    out2, _, sink2 = run(_second_turn(first))
    assert out1 is first and sink1.events[0].action == "skip:thinking"
    assert out2["messages"][0] == out1["messages"][0]
    assert sink2.events[0].action == "skip:thinking"


def test_thinking_blocks_in_history_stand_down_even_when_thinking_is_now_off():
    b = _second_turn(body("Explain recursion.", thinking={"type": "disabled"}))
    out, _, sink = run(b)
    assert out is b and sink.events[0].action == "skip:thinking"


@pytest.mark.parametrize("model", ["claude-haiku-5-5", "claude-opus-5-5", "claude-x"])
def test_a_model_that_can_think_unasked_stands_down_unless_thinking_is_disabled(model):
    b = body(model=model)
    out, _, sink = run(b)
    assert out is b and sink.events[0].action == "skip:thinking_checked_model"
    _, ctx, _ = run(body(model=model, thinking={"type": "disabled"}))
    assert ctx.applied


@pytest.mark.parametrize("env", [ON, SHADOW])
def test_thinking_stands_down_in_shadow_too_and_the_header_override_cannot_lift_it(env):
    b = body(thinking={"type": "adaptive"})
    out, ctx, sink = run(b, env=env, headers={"x-cheaper-output-budget": "300"})
    assert out is b and ctx.plan.apply is False and sink.events[0].action == "skip:thinking"


# ---- kill switch ---------------------------------------------------------------------

def test_header_kills_the_layer_for_one_request():
    b = body()
    out, ctx, sink = run(b, headers={"x-cheaper-layers-off": "budget"})
    assert out is b and ctx is None and sink.events == []
    out, ctx, _ = run(b, headers={"x-cheaper-layers-off": "hoist"})
    assert ctx.applied                          # another layer's name does not kill this one


def test_global_disable_and_a_typo_both_mean_off():
    b = body()
    assert run(b, env={**ON, "CHEAPER_LAYERS_DISABLE": "1"})[1] is None
    assert run(b, env={"CHEAPER_LAYER_BUDGET": "yes"})[1] is None


def test_override_off_skips_one_request():
    out, ctx, sink = run(body(), headers={"x-cheaper-output-budget": "off"})
    assert ctx.applied is False and sink.events[0].action == "skip:override_off"


def test_override_number_sets_the_target_for_any_class():
    out, ctx, sink = run(body("Good morning"), headers={"x-cheaper-output-budget": "300"})
    assert ctx.applied and out["messages"][0]["content"].endswith(ob.hint_text(300))
    out, ctx, _ = run(body("Fix this crash"), headers={"x-cheaper-output-budget": "300"})
    assert ctx.applied                          # an explicit override is the caller's word


@pytest.mark.parametrize("raw", ["abc", "49", "8001", "-5", "", "1e3"])
def test_an_invalid_override_is_ignored_not_obeyed(raw):
    out, ctx, sink = run(body("Good morning"), headers={"x-cheaper-output-budget": raw})
    assert ctx.applied is False and sink.events[0].action == "skip:class_not_hinted"


def test_override_never_bypasses_tools_or_provider():
    h = {"x-cheaper-output-budget": "300"}
    assert run(body(tools=[{"name": "t"}]), headers=h)[0]["messages"][0]["content"] == \
        "Please summarize this report."
    assert run(body(), headers=h, provider="openai")[1].applied is False


# ---- the budget map ------------------------------------------------------------------

def test_shipped_map_matches_the_spec_and_is_inside_the_package_glob():
    budgets, hint_classes = ob.load_budgets()
    assert budgets == {"summarize": 400, "explain": 800, "code_fix": 1200,
                       "code_gen": 2000, "review": 600, "default": 1000}
    assert set(hint_classes) == {tc.SUMMARIZE, tc.EXPLAIN, tc.REVIEW}
    here = os.path.dirname(os.path.abspath(__file__))
    app_dir = os.path.normpath(os.path.join(here, "..", "app"))
    assert os.path.dirname(ob.BUDGET_FILE) == app_dir
    pkg = json.load(open(os.path.join(here, "..", "..", "..", "package.json")))
    assert "assets/gateway/app/*.json" in pkg["files"]


def test_a_missing_or_corrupt_file_falls_back_to_defaults(tmp_path):
    assert ob.load_budgets(str(tmp_path / "nope.json"))[0] == ob.DEFAULT_BUDGETS
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert ob.load_budgets(str(bad))[0] == ob.DEFAULT_BUDGETS


def test_bad_entries_fall_back_individually(tmp_path):
    p = tmp_path / "b.json"
    p.write_text(json.dumps({"budgets": {
        "summarize": 250, "explain": 10, "review": True, "code_fix": "1200",
        "default": 99999, "bogus": 500}}))
    got = ob.load_budgets(str(p))[0]
    assert got["summarize"] == 250                   # valid, honoured
    assert got["explain"] == 800 and got["review"] == 600       # out of range / bool
    assert got["code_fix"] == 1200 and got["default"] == 1000   # str / out of range
    assert "bogus" not in got


def test_a_critical_class_in_hint_classes_is_stripped(tmp_path):
    p = tmp_path / "b.json"
    p.write_text(json.dumps({"hint_classes": ["summarize", "code_fix", "code_gen", "nope"]}))
    assert ob.load_budgets(str(p))[1] == (tc.SUMMARIZE,)


def test_the_map_is_cached_by_mtime_and_reloaded_on_change(tmp_path):
    p = tmp_path / "b.json"
    p.write_text(json.dumps({"budgets": {"summarize": 111}}))
    assert ob.load_budgets(str(p))[0]["summarize"] == 111
    p.write_text(json.dumps({"budgets": {"summarize": 222}}))
    os.utime(p, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
    assert ob.load_budgets(str(p))[0]["summarize"] == 222


def test_injected_budgets_change_the_target():
    out, ctx, sink = run(body(), budgets={"summarize": 123}, hint_classes=(tc.SUMMARIZE,))
    assert out["messages"][0]["content"].endswith(ob.hint_text(123))


# ---- measurement ---------------------------------------------------------------------

def test_post_usage_records_only_provider_reported_output_tokens():
    _, ctx, _ = run(body())
    sink = lk.MemorySink()
    ob.post_usage(ctx, {"output_tokens": 321, "input_tokens": 9}, stop_reason="end_turn", sink=sink)
    ev = sink.events[0]
    assert ev.observed == {"output_tokens": 321, "stop_reason": "end_turn"}
    assert ev.est_tokens_avoided is None and ev.detail["hinted"] is True


def test_post_usage_unknown_output_is_none_never_zero():
    _, ctx, _ = run(body())
    sink = lk.MemorySink()
    ob.post_usage(ctx, {"output_tokens": None}, sink=sink)
    ob.post_usage(ctx, None, sink=sink)
    assert [e.observed["output_tokens"] for e in sink.events] == [None, None]


def test_post_usage_ignores_off_and_skipped_calls():
    sink = lk.MemorySink()
    ob.post_usage(None, {"output_tokens": 5}, sink=sink)
    _, ctx, _ = run(body("Fix this crash"))
    ob.post_usage(ctx, {"output_tokens": 5}, sink=sink)
    assert sink.events == []


def _obs(hinted, out, cls=tc.SUMMARIZE):
    return lk.LayerEvent("budget", "on" if hinted else "shadow", "observe", hinted,
                         observed={"output_tokens": out},
                         detail={"task_class": cls, "hinted": hinted})


def test_compare_groups_withholds_a_difference_until_both_groups_are_big_enough():
    ev = [_obs(True, 300)] * 29 + [_obs(False, 500)] * 40
    r = ob.compare_groups(ev)[tc.SUMMARIZE]
    assert r["n_on"] == 29 and r["n_shadow"] == 40 and r["delta_mean_out"] is None
    ev.append(_obs(True, 300))
    r = ob.compare_groups(ev)[tc.SUMMARIZE]
    assert r["delta_mean_out"] == -200 and r["mean_out_on"] == 300 and r["mean_out_shadow"] == 500


def test_compare_groups_skips_unknown_outputs_and_other_layers():
    ev = [_obs(True, None), _obs(True, 100),
          lk.LayerEvent("hoist", "on", "observe", True, observed={"output_tokens": 1})]
    r = ob.compare_groups(ev, min_group=1)
    assert r[tc.SUMMARIZE]["n_on"] == 1 and list(r) == [tc.SUMMARIZE]


# ---- robustness and latency ----------------------------------------------------------

def test_a_layer_fault_never_reaches_the_request(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(ob, "plan_budget", boom)
    b = body()
    out, ctx, sink = run(b)
    assert out is b and sink.events[0].action == "skip:error:RuntimeError"


def test_a_sink_that_raises_does_not_break_the_call():
    class Boom:
        def record(self, ev):
            raise OSError("full")
    out, ctx = ob.pre_forward(body(), env=ON, sink=Boom())
    assert ctx.applied is True


def test_p95_overhead_on_a_large_conversation_is_far_inside_the_200ms_budget():
    big = body()
    big["messages"] = [{"role": "user" if i % 2 == 0 else "assistant",
                        "content": "lorem ipsum " * 400} for i in range(399)]
    big["messages"].append({"role": "user", "content": "Please summarize all of the above."})
    assert sum(len(m["content"]) for m in big["messages"]) > 1_900_000
    times = []
    for _ in range(25):
        sink = lk.MemorySink()
        ob.pre_forward(big, env=ON, sink=sink)
        times.append(sink.events[0].overhead_ms)
    assert len(times) == 25 and lk.p95(times) < lk.LATENCY_BUDGET_MS / 4
