"""temp_adapt: a shadow-first, write-gated temperature planner.

The negative properties matter most: the layer must stand down on every model, API version and
request shape the provider would answer with a 400, must never overwrite a caller's own value,
and must not write at all unless explicitly allowed.
"""

import time

import pytest

import layer_kit as lk
import task_class as tc
import temp_adapt as ta

H = {"anthropic-version": "2023-06-01"}
SHADOW = {"CHEAPER_LAYER_TEMP_ADAPT": "shadow"}
ON = {"CHEAPER_LAYER_TEMP_ADAPT": "on"}
SUM = "Summarize this report. Return only valid JSON."
GEN = "Write a function that parses a CSV line. Return exactly the code in one ```python block."
POEM = "Write a short poem about autumn."


def body(text=SUM, model="claude-haiku-4-5", **kw):
    b = {"model": model, "max_tokens": 1024, "system": "be helpful",
         "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


def run(b, env=SHADOW, headers=H, **kw):
    sink = lk.MemorySink()
    out, ctx = ta.pre_forward(b, env=env, headers=headers, sink=sink, **kw)
    return out, ctx, sink


def test_spec_a_code_generation_request_gets_a_reduced_temperature_when_the_stance_allows_it():
    b = body(GEN)
    out, ctx, sink = run(b, env=ON, allow_write=True, allow_critical=True)
    assert out is not b and out["temperature"] == 0.7
    assert ctx.applied and sink.events[0].action == "apply"
    assert sink.events[0].detail["task_class"] == tc.CODE_GEN
    assert "temperature" not in b                      # the caller's own object is untouched


def test_spec_a_creative_writing_request_does_not_get_one():
    b = body(POEM)
    out, ctx, sink = run(b, env=ON, allow_write=True, allow_critical=True)
    assert out is b and "temperature" not in out and not ctx.applied
    assert sink.events[0].action == "skip:not_deterministic"


def test_default_stance_leaves_code_generation_alone_and_counts_what_it_withheld():
    out, ctx, sink = run(body(GEN), env=ON, allow_write=True)
    assert "temperature" not in out
    ev = sink.events[0]
    assert ev.action == "skip:critical_class" and ev.detail["critical_withheld"] is True
    assert ev.detail["signals"] == ["code_fence", "exact"]


def test_on_without_allow_write_behaves_as_shadow_and_says_so():
    b = body()
    out, ctx, sink = run(b, env=ON)
    assert out is b and not ctx.applied
    ev = sink.events[0]
    assert ev.action == "shadow" and ev.reason == "write_disabled" and ev.detail["target"] == 0.7


def test_shadow_decides_and_records_but_never_changes_the_body_even_when_allowed():
    b = body()
    out, ctx, sink = run(b, env=SHADOW, allow_write=True)
    assert out is b and not ctx.applied and sink.events[0].action == "shadow"


def test_off_by_default_returns_the_same_object_and_records_nothing():
    b = body()
    out, ctx, sink = run(b, env={})
    assert out is b and ctx is None and sink.events == []
@pytest.mark.parametrize("model", [
    "claude-opus-4-6", "claude-sonnet-4-6", "claude-opus-4-5", "claude-haiku-4-5",
    "claude-haiku-4-5-20251001", "claude-opus-4-5-20251101"])
def test_the_four_models_the_docs_table_lists_are_eligible(model):
    assert ta.plan_temp(body(model=model), headers=H).apply is True


@pytest.mark.parametrize("model", [
    "claude-opus-4-7", "claude-opus-4-8", "claude-sonnet-5", "claude-sonnet-5-5", "claude-haiku-5-5",
    "claude-opus-5-5", "claude-fable-5-2", "claude-mythos-preview",        # only 1, or none
    "claude-sonnet-4-5", "claude-opus-4-1", "claude-3-5-haiku",            # priced, not in the table
    "claude-opus-4-60", "claude-haiku-4-5[1m]", "anthropic.claude-opus-4-5", "x-claude-opus-4-5", ""])
def test_every_other_model_is_unsupported_because_the_provider_would_answer_400_or_it_is_unverified(model):
    plan = ta.plan_temp(body(model=model), headers=H)
    assert (plan.apply, plan.reason) == (False, "model_unsupported")


@pytest.mark.parametrize("hdrs", [{}, {"anthropic-version": "2026-10-21"}, {"anthropic-version": "2024-01-01"},
                                  {"anthropic-version": ""}])
def test_only_api_version_2023_06_01_is_eligible(hdrs):
    plan = ta.plan_temp(body(), headers=hdrs)
    assert (plan.apply, plan.reason) == (False, "api_version")


def test_the_version_header_is_read_case_insensitively():
    assert ta.plan_temp(body(), headers={"Anthropic-Version": "2023-06-01"}).apply is True


@pytest.mark.parametrize("thinking, ok", [
    ({"type": "adaptive"}, False), ({"type": "enabled", "budget_tokens": 2048}, False),
    ({"type": "disabled"}, True), (None, True)])
def test_thinking_on_stands_down_because_the_provider_accepts_only_1_with_thinking(thinking, ok):
    b = body()
    if thinking is not None:
        b["thinking"] = thinking
    plan = ta.plan_temp(b, headers=H)
    assert plan.apply is ok and (ok or plan.reason == "thinking_on")


@pytest.mark.parametrize("val", [0.2, 0.0, 1.0, None])
def test_the_callers_own_temperature_always_wins_even_zero_and_null(val):
    b = body(temperature=val)
    out, ctx, sink = run(b, env=ON, allow_write=True)
    assert out is b and out["temperature"] == val
    assert sink.events[0].action == "skip:caller_temperature"


def test_apply_temp_never_overwrites_a_value_even_if_handed_an_applying_plan():
    plan = ta.TempPlan(True, "ok", tc.SUMMARIZE, ("exact",), 0.7)
    b = body(temperature=0.2)
    assert ta.apply_temp(b, plan) is b and b["temperature"] == 0.2


def test_top_p_present_stands_down_because_both_together_is_a_400():
    assert ta.plan_temp(body(top_p=0.9), headers=H).reason == "top_p_present"


def test_top_k_alone_does_not_block():
    assert ta.plan_temp(body(top_k=40), headers=H).apply is True


def test_provider_shape_and_missing_user_turn_are_skipped():
    assert ta.plan_temp(body(), provider="openai", headers=H).reason == "provider"
    assert ta.plan_temp({"messages": "x"}, headers=H).reason == "shape"
    assert ta.plan_temp("not a body", headers=H).reason == "shape"
    assert ta.plan_temp(body(messages=[{"role": "assistant", "content": "hi"}]), headers=H).reason \
        == "no_user_turn"


def test_messages_system_and_tools_are_the_same_objects_so_the_cached_prefix_is_untouched():
    tools = [{"name": "t", "input_schema": {"type": "object"}}]
    b = body(tools=tools, system=[{"type": "text", "text": "S", "cache_control": {"type": "ephemeral"}}])
    out, ctx, _ = run(b, env=ON, allow_write=True)
    assert ctx.applied
    for k in ("messages", "system", "tools"):
        assert out[k] is b[k]
    assert out["max_tokens"] == 1024 and out["model"] == b["model"]


def test_the_target_is_the_provider_default_less_the_reduction_and_never_below_zero(monkeypatch):
    assert ta.target_temperature() == 0.7
    monkeypatch.setattr(ta, "REDUCTION", 5.0)
    assert ta.target_temperature() == 0.0
    plan = ta.plan_temp(body(), headers=H)
    assert plan.apply and plan.target == 0.0
@pytest.mark.parametrize("text, expected", [
    ("Fix nothing. ```py\nx = 1\n```", ("code_fence",)),
    ("Please answer in JSON schema form.", ("json_schema",)),
    ("Reply with JSON only.", ("json_schema",)),
    ("Copy it verbatim and word-for-word.", ("exact",)),
    ("Give the exact answer, deterministically.", ("exact",)),
    (POEM, ()),
    ("", ())])
def test_signals_report_the_three_cues_from_the_spec(text, expected):
    assert ta.deterministic_signals(body(text)) == expected


def test_a_structured_output_format_is_a_cue_and_a_tool_result_turn_has_none():
    b = body(POEM, output_config={"format": {"type": "json_schema", "schema": {}}})
    assert ta.deterministic_signals(b) == ("output_format",)
    tr = body([{"type": "tool_result", "tool_use_id": "t", "content": "exactly ```x```"}])
    assert ta.deterministic_signals(tr) == ()


def test_signals_only_read_the_head_and_tail_of_a_huge_turn():
    big = "x" * 200_000 + " exactly "
    assert ta.deterministic_signals(body(big)) == ("exact",)
    mid = "a" * 4100 + " exactly " + "b" * 4100            # the cue sits in the unread middle
    assert ta.deterministic_signals(body(mid)) == ()


def test_a_cue_with_no_class_match_is_still_eligible_but_a_critical_class_is_not():
    plan = ta.plan_temp(body("Output JSON please."), headers=H)
    assert plan.apply and plan.task_class == tc.DEFAULT
    assert ta.plan_temp(body(GEN), headers=H).reason == "critical_class"
    assert ta.plan_temp(body(GEN), headers=H, allow_critical=True).apply is True


def test_kill_switches_global_disable_header_and_a_typo_all_mean_off():
    b = body()
    assert run(b, env={"CHEAPER_LAYERS_DISABLE": "1", **ON})[1] is None
    assert run(b, env=ON, headers={**H, "x-cheaper-layers-off": "temp_adapt"})[1] is None
    assert run(b, env=ON, headers={**H, "x-cheaper-layers-off": "all"})[1] is None
    assert run(b, env={"CHEAPER_LAYER_TEMP_ADAPT": "oon"})[1] is None
    assert run(b, env=ON, headers={**H, "x-cheaper-layers-off": "budget"})[1] is not None


def test_mode_for_delegates_to_layer_kit_once_the_name_is_registered(monkeypatch):
    assert ta.mode_for(None, ON) == "on" and ta.mode_for(None, {}) == "off"
    monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (ta.LAYER,))
    assert ta.mode_for(None, ON) == "on" and ta.mode_for(None, SHADOW) == "shadow"
    assert ta.mode_for({"x-cheaper-layers-off": "temp_adapt"}, ON) == "off"


def test_a_layer_fault_never_reaches_the_request(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(ta, "plan_temp", boom)
    b = body()
    out, ctx, sink = run(b, env=ON, allow_write=True)
    assert out is b and sink.events[0].action == "skip:error:RuntimeError"


def test_a_sink_that_raises_does_not_break_the_call():
    class Bad:
        def record(self, ev):
            raise OSError("disk")
    out, ctx = ta.pre_forward(body(), env=ON, headers=H, sink=Bad(), allow_write=True)
    assert ctx.applied and out["temperature"] == 0.7


def test_every_event_carries_no_estimate_because_the_effect_is_unmeasured():
    sink = lk.MemorySink()
    for b in (body(), body(POEM), body(model="claude-opus-4-8")):
        out, ctx = ta.pre_forward(b, env=ON, headers=H, sink=sink, allow_write=True)
        ta.post_usage(ctx, {"output_tokens": 100}, sink=sink)
    assert sink.events and all(e.est_tokens_avoided is None and e.est_basis is None for e in sink.events)
def test_post_usage_records_only_provider_reported_output_tokens_for_calls_it_would_change():
    for env, allow, applied in ((ON, True, True), (SHADOW, False, False)):
        out, ctx, sink = run(body(), env=env, allow_write=allow)
        ta.post_usage(ctx, {"output_tokens": 321, "input_tokens": 9}, stop_reason="end_turn", sink=sink)
        obs = sink.events[-1]
        assert obs.action == "observe" and obs.observed == {"output_tokens": 321, "stop_reason": "end_turn"}
        assert obs.detail["applied"] is applied


@pytest.mark.parametrize("usage", [None, {}, {"output_tokens": None}, {"output_tokens": "9"},
                                   {"output_tokens": True}])
def test_post_usage_unknown_output_is_none_never_zero(usage):
    _, ctx, sink = run(body())
    ta.post_usage(ctx, usage, sink=sink)
    assert sink.events[-1].observed["output_tokens"] is None


def test_post_usage_ignores_off_and_skipped_calls():
    sink = lk.MemorySink()
    ta.post_usage(None, {"output_tokens": 5}, sink=sink)
    _, ctx, sink2 = run(body(POEM))
    ta.post_usage(ctx, {"output_tokens": 5}, sink=sink2)
    assert sink.events == [] and [e.action for e in sink2.events] == ["skip:not_deterministic"]


def _obs(applied, out, cls=tc.SUMMARIZE, layer=ta.LAYER):
    return lk.LayerEvent(layer, "on" if applied else "shadow", "observe", applied,
                         observed={"output_tokens": out}, detail={"task_class": cls, "applied": applied})


def test_compare_groups_withholds_a_difference_until_both_groups_are_big_enough():
    ev = [_obs(True, 100)] * 29 + [_obs(False, 200)] * 30
    assert ta.compare_groups(ev)[tc.SUMMARIZE]["delta_mean_out"] is None
    full = ta.compare_groups(ev + [_obs(True, 100)])[tc.SUMMARIZE]
    assert full["delta_mean_out"] == -100 and full["n_on"] == 30 and full["out_sum_shadow"] == 6000


def test_compare_groups_skips_unknown_outputs_and_other_layers_and_keeps_classes_apart():
    ev = [_obs(True, None), _obs(True, 50, layer="budget"), _obs(True, 70, cls="explain")]
    res = ta.compare_groups(ev)
    assert list(res) == ["explain"] and res["explain"]["n_on"] == 1 and res["explain"]["mean_out_shadow"] is None


def test_summarize_counts_skips_would_apply_and_what_the_critical_stance_withholds():
    sink = lk.MemorySink()
    for b, env in ((body(), SHADOW), (body(), ON), (body(POEM), SHADOW), (body(GEN), SHADOW),
                   (body(model="claude-opus-4-8"), SHADOW), (body(temperature=0.1), SHADOW)):
        ta.pre_forward(b, env=env, headers=H, sink=sink)
    s = ta.summarize(sink.events)
    assert s["decisions"] == 6 and s["critical_withheld"] == 1
    assert s["would_apply_by_class"] == {tc.SUMMARIZE: 2}
    assert s["skips"] == {"not_deterministic": 1, "critical_class": 1, "model_unsupported": 1,
                          "caller_temperature": 1}


def test_p95_overhead_on_a_large_conversation_is_far_inside_the_200ms_budget():
    msgs = []
    for i in range(400):
        msgs += [{"role": "user", "content": f"turn {i} " + "lorem ipsum " * 200},
                 {"role": "assistant", "content": "ok " * 200}]
    msgs.append({"role": "user", "content": SUM + " " + "z" * 50_000})
    b = body(messages=msgs)
    times = []
    for _ in range(40):
        t0 = time.perf_counter()
        ta.pre_forward(b, env=ON, headers=H, sink=lk.MemorySink())
        times.append((time.perf_counter() - t0) * 1000)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS / 10
