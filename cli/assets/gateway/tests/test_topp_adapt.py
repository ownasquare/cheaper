"""topp_adapt: a SHADOW-ONLY, write-gated top-p planner. The properties worth pinning are the negative ones:
a caller's own sampling field is never touched, `top_p` never lands beside a `temperature`, nothing is written
unless a caller passes `allow_write=True`, and no estimate is ever claimed.
"""

import copy
import json

import pytest

import layer_kit as lk
import task_class as tc
import topp_adapt as ta

V = {"anthropic-version": "2023-06-01"}
SHADOW = {"CHEAPER_LAYER_TOPP_ADAPT": "shadow"}
ON = {"CHEAPER_LAYER_TOPP_ADAPT": "on"}
DET = "Reply with JSON exactly matching this schema."        # cues: json_schema, exact
OPEN = "Write me a short poem about autumn."                 # no cue
LEGAL = ("claude-opus-4-6", "claude-sonnet-4-6", "claude-opus-4-5", "claude-haiku-4-5",
         "claude-haiku-4-5-20251001", "claude-opus-4-5-20251101")


def body(text=DET, model="claude-haiku-4-5", **kw):
    b = {"model": model, "max_tokens": 1000, "system": "be brief", "tools": [{"name": "t"}],
         "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


def run(b, env=ON, headers=V, **kw):
    sink = lk.MemorySink()
    out, ctx = ta.pre_forward(b, env=env, headers=headers, sink=sink, **kw)
    return out, ctx, sink


@pytest.mark.parametrize("text,cue", [
    ("Here:\n```py\nx=1\n```", "code_fence"), ("Follow this JSON schema.", "json_schema"),
    ("Respond with JSON only.", "json_schema"), ("Copy it verbatim.", "exact"),
    ("Be deterministic.", "exact")])
def test_each_cue_is_reported(text, cue):
    assert cue in ta.deterministic_cues(body(text))


def test_structured_output_format_is_a_cue_and_open_ended_text_has_none():
    assert "output_format" in ta.deterministic_cues(body(OPEN, output_config={"format": {"type": "json"}}))
    assert ta.deterministic_cues(body(OPEN)) == ()


@pytest.mark.parametrize("bad", [None, [], "x", {}, {"messages": "no"}, {"messages": [{"role": "user", "content": 3}]}])
def test_the_classifier_never_raises(bad):
    assert ta.deterministic_cues(bad) == ()


def test_a_deterministic_request_gets_the_reduced_top_p_and_an_open_one_does_not():
    plan = ta.plan_topp(body(DET), headers=V)
    assert plan.apply and plan.reason == "ok" and plan.target == 0.84
    assert ta.apply_topp(body(DET), plan)["top_p"] == 0.84
    out, _, _ = run(body(OPEN), allow_write=True)
    assert "top_p" not in out and ta.plan_topp(body(OPEN), headers=V).reason == "not_deterministic"


def test_target_is_default_less_the_reduction_and_never_below_the_floor(monkeypatch):
    assert ta.target_top_p() == pytest.approx(0.84)
    assert ta.target_top_p() == pytest.approx(ta.PROVIDER_DEFAULT - ta.REDUCTION)
    monkeypatch.setattr(ta, "REDUCTION", 0.9)
    assert ta.target_top_p() == ta.MIN_TOP_P == 0.5


@pytest.mark.parametrize("model", LEGAL)
def test_the_four_legacy_models_and_their_dated_ids_are_eligible(model):
    assert ta.plan_topp(body(model=model), headers=V).apply


@pytest.mark.parametrize("model", [
    "claude-sonnet-4-5", "claude-opus-4-7", "claude-opus-4-8", "claude-sonnet-5", "claude-sonnet-5-5",
    "claude-haiku-5-5", "claude-opus-5-5", "claude-fable-5-2", "claude-3-5-haiku", "gpt-4o", "claude-haiku-4-5x",
    "xclaude-haiku-4-5"])
def test_every_other_model_stands_down(model):
    assert ta.plan_topp(body(model=model), headers=V).reason == "model_unsupported"


@pytest.mark.parametrize("headers", [None, {}, {"anthropic-version": ""}, {"anthropic-version": "2026-10-21"},
                                     {"anthropic-version": "2023-06-02"}])
def test_only_the_exact_legacy_api_version_is_eligible(headers):
    assert ta.plan_topp(body(), headers=headers).reason == "api_version"


@pytest.mark.parametrize("thinking", [{"type": "enabled", "budget_tokens": 2048}, {"type": "adaptive"}])
def test_thinking_stands_down_because_the_band_is_95_to_1(thinking):
    assert ta.plan_topp(body(thinking=thinking), headers=V).reason == "thinking_on"
    assert ta.plan_topp(body(thinking={"type": "disabled"}), headers=V).apply


@pytest.mark.parametrize("value", [0.9, 1.0, 0.0, None])
def test_a_callers_top_p_always_wins_including_null(value):
    b = body(top_p=value)
    assert ta.plan_topp(b, headers=V).reason == "caller_top_p"
    out, _, _ = run(b, allow_write=True)
    assert out is b and out["top_p"] == value


@pytest.mark.parametrize("value", [0.2, 1, None])
def test_top_p_is_never_added_beside_a_temperature(value):
    b = body(temperature=value)
    assert ta.plan_topp(b, headers=V).reason == "caller_temperature"
    out, _, _ = run(b, allow_write=True)
    assert out is b and "top_p" not in out


def test_a_temperature_stage_claim_stands_the_layer_down():
    assert ta.plan_topp(body(), headers=V, temperature_planned=True).reason == "temperature_planned"


def test_at_most_one_sampling_field_is_ever_created():
    for tp in (False, True):
        for extra in ({}, {"top_p": 0.9}, {"temperature": 0.3}, {"top_p": 0.9, "temperature": 0.3}):
            b = body(**extra)
            out, _, _ = run(b, allow_write=True, temperature_planned=tp)
            both = "top_p" in out and "temperature" in out
            assert not both or ("top_p" in b and "temperature" in b), (tp, extra)


def test_provider_shape_and_turn_stand_downs():
    assert ta.plan_topp(body(), provider="openai", headers=V).reason == "provider"
    assert ta.plan_topp({"model": "claude-haiku-4-5"}, headers=V).reason == "shape"
    assert ta.plan_topp(body(messages=[{"role": "assistant", "content": "hi"}]), headers=V).reason == "no_user_turn"


def test_a_critical_class_is_withheld_unless_allowed():
    text = "Fix this bug and return JSON exactly."
    assert tc.classify(body(text)).name in tc.CRITICAL
    plan = ta.plan_topp(body(text), headers=V)
    assert plan.reason == "critical_class" and plan.critical_withheld and not plan.apply
    assert ta.plan_topp(body(text), headers=V, allow_critical=True).apply


# ----------------------------------------------------------------- the write gate

def test_nothing_is_written_unless_a_caller_passes_allow_write():
    for env in (SHADOW, ON):
        b = body()
        out, ctx, sink = run(b, env=env)
        assert out is b and "top_p" not in out and ctx.plan.apply and not ctx.applied
    out, _, _ = run(body(), env=SHADOW, allow_write=True)
    assert "top_p" not in out                                  # shadow never writes, even when allowed
    out, ctx, sink = run(body(), env=ON, allow_write=True)
    assert out["top_p"] == 0.84 and ctx.applied and sink.events[0].action == "apply"


def test_on_without_allow_write_says_so_in_the_event():
    _, _, sink = run(body())
    assert sink.events[0].reason == "write_disabled" and sink.events[0].detail["write_enabled"] is False
    assert sink.events[0].applied is False


def test_the_write_copies_the_top_level_only_and_leaves_the_callers_body_alone():
    b = body()
    before = copy.deepcopy(b)
    out, _, _ = run(b, allow_write=True)
    assert out is not b and b == before and "top_p" not in b
    for k in ("messages", "system", "tools", "max_tokens", "model"):
        assert out[k] is b[k]                                  # the cached prefix objects are untouched


@pytest.mark.parametrize("extra", [{"top_p": 0.9}, {"top_p": None}, {"temperature": 0.2}, {"temperature": None}])
def test_apply_topp_refuses_to_overwrite_or_add_beside_a_callers_field(extra):
    b = body(**extra)
    plan = ta.ToppPlan(True, "ok", target=0.84)                # a plan that claims it may apply
    assert ta.apply_topp(b, plan) is b
    assert ta.apply_topp(body(), ta.ToppPlan(False, "x", target=0.84)).get("top_p") is None


# ------------------------------------------------------------------- kill switches

def test_off_by_default_and_a_typo_is_off():
    b = body()
    for env in ({}, {"CHEAPER_LAYER_TOPP_ADAPT": "off"}, {"CHEAPER_LAYER_TOPP_ADAPT": "yes please"}):
        out, ctx, sink = run(b, env=env, allow_write=True)
        assert out is b and ctx is None and sink.events == []


def test_the_global_disable_beats_the_layer_env():
    out, ctx, sink = run(body(), env={**ON, "CHEAPER_LAYERS_DISABLE": "1"}, allow_write=True)
    assert ctx is None and "top_p" not in out and sink.events == []
    assert ta.mode_for(None, {**ON, "CHEAPER_LAYERS_DISABLE": "0"}) == "on"


@pytest.mark.parametrize("kill,off", [("all", True), ("topp_adapt", True), ("budget,TOPP_ADAPT", True),
                                      ("budget", False), ("", False)])
def test_the_per_request_header_kills_this_layer_only_when_it_names_it(kill, off):
    headers = {**V, lk.KILL_HEADER: kill}
    out, ctx, sink = run(body(), env=ON, headers=headers, allow_write=True)
    assert (ctx is None) == off and (("top_p" in out) is not off)


def test_the_header_name_is_case_insensitive_for_a_header_object():
    class H:
        def __init__(self, d): self.d = d
        def get(self, k): return self.d.get(k.lower())
        def items(self): return self.d.items()
    h = H({"anthropic-version": "2023-06-01", "x-cheaper-layers-off": "ALL"})
    assert ta.mode_for(h, ON) == "off"


# --------------------------------------------------------------- never raises, never claims

def test_a_failing_classifier_or_sink_never_reaches_the_request():
    def boom(_):
        raise RuntimeError("x")

    class BadSink:
        def record(self, ev):
            raise OSError("disk")
    b = body()
    out, ctx, sink = run(b, allow_write=True, cues_fn=boom)
    assert out is b and sink.events[0].action.startswith("skip:error:RuntimeError")
    out, ctx = ta.pre_forward(b, env=ON, headers=V, sink=BadSink(), allow_write=True)
    assert out["top_p"] == 0.84
    for bad in (None, [], "x", {"messages": None}):
        assert ta.pre_forward(bad, env=ON, headers=V, sink=lk.MemorySink())[0] is bad


def test_no_estimate_is_ever_claimed_and_no_prompt_text_is_kept():
    secret = "SECRET-PROMPT-TEXT-91"
    _, ctx, sink = run(body(DET + " " + secret), allow_write=True)
    ta.post_usage(ctx, {"output_tokens": 77}, stop_reason="end_turn", sink=sink)
    assert len(sink.events) == 2
    for e in sink.events:
        d = e.to_dict()
        assert d["est_tokens_avoided"] is None and d["est_basis"] is None
        assert secret not in json.dumps(d)


def test_classifier_can_be_swapped_without_changing_the_planner():
    assert ta.plan_topp(body(OPEN), headers=V, cues_fn=lambda b: ("x",)).apply
    assert not ta.plan_topp(body(DET), headers=V, cues_fn=lambda b: ()).apply


# ------------------------------------------------------- the census and its arms

def test_post_usage_records_only_for_a_request_the_layer_would_change():
    _, ctx, sink = run(body())
    ta.post_usage(ctx, {"output_tokens": 120}, sink=sink)
    _, ctx2, sink2 = run(body(OPEN))
    ta.post_usage(ctx2, {"output_tokens": 999}, sink=sink2)
    ta.post_usage(None, {"output_tokens": 5}, sink=sink2)
    assert [e.action for e in sink.events] == ["shadow", "observe"]
    assert [e.action for e in sink2.events] == ["skip:not_deterministic"]


def test_summarize_counts_decisions_reasons_arms_and_ignores_other_layers():
    sink = lk.MemorySink()
    for b, h in ((body(), V), (body(), V), (body(OPEN), V), (body(model="claude-opus-5-5"), V),
                 (body("Fix this bug, return JSON exactly."), V), (body(), None)):
        _, ctx = ta.pre_forward(b, env=ON, headers=h, sink=sink)
        ta.post_usage(ctx, {"output_tokens": 10}, sink=sink)
    ta.post_usage(ta.ToppCtx("on", ta.ToppPlan(True, "ok"), "", True), {"output_tokens": True}, sink=sink)
    lk.emit(sink, lk.LayerEvent("budget", "on", "apply", True))
    lk.emit(sink, lk.LayerEvent(ta.LAYER, "on", "observe", True, observed={"output_tokens": True},
                                detail={"applied": True, "task_class": "default"}))   # hand-built: bool
    s = ta.summarize(sink.events)
    assert s["decisions"] == 6 and s["would_apply_by_class"] == {"default": 2}
    assert s["skips"] == {"not_deterministic": 1, "model_unsupported": 1, "critical_class": 1, "api_version": 1}
    assert s["critical_withheld"] == 1
    assert s["observed_by_arm"] == {"on": {"n": 0, "out_sum": 0}, "shadow": {"n": 2, "out_sum": 20}}


def test_a_non_integer_output_count_is_unknown_not_zero():
    _, ctx, sink = run(body())
    ta.post_usage(ctx, {"output_tokens": "9"}, sink=sink)
    ta.post_usage(ctx, None, sink=sink)
    ta.post_usage(ctx, {"output_tokens": True}, sink=sink)     # a bool is an int in Python, not a count
    assert [e.observed["output_tokens"] for e in sink.events[1:]] == [None, None, None]
    assert ta.summarize(sink.events)["observed_by_arm"]["shadow"] == {"n": 0, "out_sum": 0}


def test_p95_overhead_on_a_long_conversation_is_far_under_the_budget():
    msgs = [{"role": "user" if i % 2 == 0 else "assistant", "content": "x" * 1500} for i in range(800)]
    msgs.append({"role": "user", "content": DET})
    b = body(messages=msgs)
    times = []
    for _ in range(200):
        _, _, sink = run(b, env=SHADOW)
        times.append(sink.events[0].overhead_ms)
    assert lk.p95(times) < 20.0 < lk.LATENCY_BUDGET_MS
