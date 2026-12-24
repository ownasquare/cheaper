"""structured_output: a structured-form instruction and one stop marker, behind an explicit opt-in.

The properties worth pinning are the negative ones: nothing happens without the header, nothing
touches `max_tokens`, `system`, `tools` or an earlier message, and every request the layer could
damage is refused with a named reason. The contract tests (field present, prose absent) run on
SCRIPTED response text: they prove the validator, not what a model does.
"""

import json
import os
import stat

import pytest

import layer_kit as lk
import structured_output as so

REGISTERED_AT_IMPORT = so.LAYER in lk.LAYERS
ON = {"CHEAPER_LAYER_STRUCTURED_OUTPUT": "on"}
SHADOW = {"CHEAPER_LAYER_STRUCTURED_OUTPUT": "shadow"}
H = {"x-cheaper-structured": "json"}
M = so.MARKERS["json"]
TEXT = "Extract the names of the people from this text: Ann met Bob in Paris."


@pytest.fixture(autouse=True)
def registered(monkeypatch):
    """Keeps the file independent of whether the LAYERS registration commit has landed."""
    if not REGISTERED_AT_IMPORT:
        monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (so.LAYER,))


def body(text=TEXT, **kw):
    b = {"model": "claude-x", "max_tokens": 4096, "system": "be helpful",
         "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


def run(b, env=ON, headers=H, ledger=None, **kw):
    kw.setdefault("holdout_every", 0)
    sink = lk.MemorySink()
    out, ctx = so.pre_forward(b, headers=headers, env=env, sink=sink,
                              ledger=ledger or so.Ledger(), **kw)
    return out, ctx, sink


def test_the_layer_name_is_registered_in_layer_kit():
    assert REGISTERED_AT_IMPORT


def test_off_by_default_returns_the_same_object_and_records_nothing():
    b = body()
    out, ctx, sink = run(b, env={})
    assert out is b and ctx is None and sink.events == []


def test_the_header_appends_one_instruction_to_the_last_user_turn_and_sets_one_stop_sequence():
    b = body()
    out, ctx, sink = run(b)
    assert out is not b and ctx.applied
    assert out["messages"][0]["content"] == TEXT + "\n\n" + so.instruction_text("json")
    assert out["stop_sequences"] == [M]
    assert b["messages"][0]["content"] == TEXT and "stop_sequences" not in b   # input untouched
    ev = sink.events[0]
    assert ev.action == "apply" and ev.applied and ev.detail["kind"] == "extract"
    assert ev.detail["source"] == "header" and ev.est_tokens_avoided is None


def test_max_tokens_system_and_earlier_messages_are_never_touched():
    b = body(system=[{"type": "text", "text": "S", "cache_control": {"type": "ephemeral"}}])
    b["messages"] = [{"role": "user", "content": "Classify this ticket as JSON: refund please"},
                     {"role": "assistant", "content": "{}"},
                     {"role": "user", "content": TEXT}]
    out, ctx, _ = run(b)
    assert ctx.applied
    assert out["max_tokens"] == 4096 and out["system"] is b["system"] and out["model"] == b["model"]
    assert out["messages"][0] is b["messages"][0] and out["messages"][1] is b["messages"][1]
    assert out["messages"][2] is not b["messages"][2]


def test_list_content_gets_an_appended_block_and_keeps_the_clients_own_block_object():
    b = body()
    b["messages"][0]["content"] = [
        {"type": "text", "text": TEXT, "cache_control": {"type": "ephemeral"}}]
    out, ctx, _ = run(b)
    blocks = out["messages"][0]["content"]
    assert ctx.applied and len(blocks) == 2 and blocks[0] is b["messages"][0]["content"][0]
    assert blocks[1] == {"type": "text", "text": so.instruction_text("json")}
    assert len(b["messages"][0]["content"]) == 1


@pytest.mark.parametrize("form", ["json", "xml", "code"])
def test_each_form_gets_its_own_marker_and_instruction(form):
    out, ctx, _ = run(body(), headers={"x-cheaper-structured": form})
    assert out["stop_sequences"] == [so.MARKERS[form]]
    assert so.MARKERS[form] in out["messages"][0]["content"]


def test_without_the_header_nothing_changes_even_when_the_text_asks_for_json():
    for text, reason in ((TEXT, "no_opt_in"),
                         ("Extract the names as JSON from: Ann met Bob.", "no_opt_in_text_declared")):
        b = body(text)
        out, ctx, sink = run(b, headers={})
        assert out is b and ctx.applied is False
        assert sink.events[0].action == "skip:" + reason
    assert sink.events[0].detail["text_signal"] == "json"


def test_an_unparseable_header_is_ignored_not_obeyed_and_off_skips():
    b = body()
    out, _, sink = run(b, headers={"x-cheaper-structured": "yaml"})
    assert out is b and sink.events[0].action == "skip:no_opt_in"
    out, _, sink = run(b, headers={"x-cheaper-structured": "off"})
    assert out is b and sink.events[0].action == "skip:override_off"


def test_shadow_decides_and_records_but_never_changes_the_body():
    b = body()
    out, ctx, sink = run(b, env=SHADOW)
    assert out is b and ctx.applied is False and ctx.plan.apply is True
    assert sink.events[0].action == "shadow" and sink.events[0].applied is False


@pytest.mark.parametrize("mk,reason", [
    (lambda: body(tools=[{"name": "t", "input_schema": {}}]), "has_tools"),
    (lambda: body(tool_choice={"type": "any"}, tools=[{"name": "t", "input_schema": {}}]), "has_tools"),
    (lambda: body(thinking={"type": "enabled", "budget_tokens": 1024}), "thinking"),
    (lambda: body(thinking={"type": "adaptive"}), "thinking"),
    (lambda: body(stop_sequences=["END"]), "client_stop_sequences"),
    (lambda: body(output_config={"format": {"type": "json_schema", "schema": {}}}), "already_structured"),
    (lambda: body(output_format={"type": "json_schema", "schema": {}}), "already_structured"),
    (lambda: body(cache_control={"type": "ephemeral"}), "automatic_cache_control"),
])
def test_it_stands_down_and_says_why(mk, reason):
    b = mk()
    for headers in (H, {"x-cheaper-structured": "force-json"}):    # force never beats a hard stand-down
        out, ctx, sink = run(b, headers=headers)
        assert out is b and ctx.applied is False
        assert sink.events[0].action == "skip:" + reason


def test_a_tool_result_turn_and_an_assistant_prefill_are_skipped():
    b = body()
    b["messages"] = [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": "ok"},
        {"type": "text", "text": TEXT}]}]
    out, _, sink = run(b)
    assert out is b and sink.events[0].action == "skip:tool_result_turn"
    b = body()
    b["messages"].append({"role": "assistant", "content": "{"})
    out, _, sink = run(b)
    assert out is b and sink.events[0].action == "skip:assistant_prefill"


def test_disabled_thinking_and_an_empty_stop_list_are_not_stand_downs():
    out, ctx, _ = run(body(thinking={"type": "disabled"}, stop_sequences=[]))
    assert ctx.applied and out["stop_sequences"] == [M]


def test_other_providers_are_refused_because_no_other_stop_field_was_verified():
    for prov, reason in (("openai", "family_unverified"), ("google", "family_unverified"),
                         ("meta", "provider")):
        b = body()
        out, ctx, sink = run(b, provider=prov)
        assert out is b and sink.events[0].action == "skip:" + reason
    assert so.STOP_FIELDS["anthropic"].verified and so.STOP_FIELDS["anthropic"].name == "stop_sequences"
    assert all(not f.verified for k, f in so.STOP_FIELDS.items() if k != "anthropic")


@pytest.mark.parametrize("text", [
    "Explain how this works and answer as JSON",
    "Review my plan and return JSON",
    "Summarize this article as JSON",
    "Brainstorm product names and reply in JSON",
])
def test_open_ended_text_is_never_forced_unless_the_header_says_force(text):
    b = body(text)
    out, _, sink = run(b)
    assert out is b and sink.events[0].action == "skip:open_ended"
    out, ctx, _ = run(b, headers={"x-cheaper-structured": "force-json"})
    assert ctx.applied and out["stop_sequences"] == [M]


@pytest.mark.parametrize("text,form", [
    ("Fix this crash and return JSON: boom", "json"),
    ("Write a function that parses dates. Return only the code.", "code"),
])
def test_correctness_critical_classes_are_refused_unless_forced(text, form):
    b = body(text)
    out, _, sink = run(b, headers={"x-cheaper-structured": form})
    assert out is b and sink.events[0].action == "skip:critical_class"
    out, ctx, _ = run(b, headers={"x-cheaper-structured": "force-" + form})
    assert ctx.applied


@pytest.mark.parametrize("text,kind", [
    ("Extract the dates from this email", "extract"),
    ("Classify the sentiment of this review", "classify"),
    ("Return only the code, no prose", "code_extract"),
    ("Convert this table to the target schema", "structured_other"),
])
def test_kind_is_a_keyword_report(text, kind):
    assert so.classify_kind(text) == kind


# ----------------------------------------------------------------- the 15 % fallback


def led(ok, fail, **kw):
    ledger = so.Ledger(**kw)
    for _ in range(ok):
        ledger.record("anthropic", "extract", True)
    for _ in range(fail):
        ledger.record("anthropic", "extract", False)
    return ledger


def test_exactly_fifteen_percent_is_kept_and_more_than_fifteen_falls_back():
    out, ctx, _ = run(body(), ledger=led(17, 3))                  # 3 of 20 = 15 %
    assert ctx.applied and "stop_sequences" in out
    b = body()
    out, ctx, sink = run(b, ledger=led(16, 4))                    # 4 of 20 = 20 %
    assert out is b and sink.events[0].action == "skip:fallback_free_text"


def test_too_few_outcomes_cannot_trip_the_fallback():
    out, ctx, _ = run(body(), ledger=led(0, 19))                  # 19 of 19 failed, below MIN_SAMPLES
    assert ctx.applied


def test_a_refused_cell_still_lets_every_nth_request_through_as_a_probe():
    ledger = led(0, 20, probe_every=5)
    seen = [run(body(), ledger=ledger)[1] for _ in range(10)]
    assert [c.applied for c in seen] == [False] * 4 + [True] + [False] * 4 + [True]
    assert seen[4].plan.probe is True and seen[3].plan.probe is False


def test_force_overrides_the_fallback_and_one_kind_does_not_poison_another():
    out, ctx, _ = run(body(), headers={"x-cheaper-structured": "force-json"}, ledger=led(0, 30))
    assert ctx.applied
    out, ctx, _ = run(body("Classify the sentiment of this comment as JSON: great"),
                      ledger=led(0, 30))                           # the failing cell is `extract`
    assert ctx.applied and ctx.plan.kind == "classify"


def test_the_window_forgets_old_failures_so_a_cell_can_recover():
    ledger = led(0, 30, window=30)
    assert ledger.decision("anthropic", "extract", tick=False) == (False, "fallback")
    for _ in range(30):
        ledger.record("anthropic", "extract", True)
    assert ledger.decision("anthropic", "extract") == (True, "ok")


def test_shadow_never_consumes_a_probe_slot_or_the_holdout_counter():
    ledger = led(0, 20, probe_every=2)
    for _ in range(6):
        run(body(), env=SHADOW, ledger=ledger, holdout_every=2)
    assert ledger._skipped == {} and ledger._eligible == 0


# ------------------------------------------------------------------ the control group


def test_in_on_mode_every_nth_eligible_request_is_the_control_group():
    ledger = so.Ledger()
    got = [run(body(), ledger=ledger, holdout_every=3) for _ in range(6)]
    assert [c.applied for _, c, _ in got] == [True, True, False, True, True, False]
    assert got[2][2].events[0].action == "skip:holdout" and got[2][1].plan.control is True
    assert got[2][0]["messages"][0]["content"] == TEXT                # the control is unchanged


def test_force_is_never_held_out_and_shadow_holds_nothing_out():
    ledger = so.Ledger()
    assert all(run(body(), headers={"x-cheaper-structured": "force-json"}, ledger=ledger,
                   holdout_every=2)[1].applied for _ in range(6))
    for _, ctx, _ in [run(body(), env=SHADOW, ledger=so.Ledger(), holdout_every=2) for _ in range(6)]:
        assert ctx.plan.apply and not ctx.plan.control


# ----------------------------------------------- the contract: field present, prose absent


def test_a_required_field_is_present_and_extraneous_prose_is_absent():
    good = '{"name": "Ann", "age": 3}' + M
    assert so.check_output(good, "json", M, required=("name", "age")).status == "ok"
    assert so.check_output('{"name": "Ann", "age": 3}', "json", M).status == "ok"   # marker not echoed
    for text, reason in (
            ('Here is the JSON:\n{"name": "Ann", "age": 3}', "prose_before"),
            ('{"name": "Ann", "age": 3}\nHope this helps!', "prose_after"),
            ('```json\n{"name": "Ann", "age": 3}\n```', "fenced"),
            ('{"name": "Ann"}', "missing_field:age"),
            ('{"name": }', "invalid_json"),
            ('{"name": "Ann", "age": 3}' + M + " and more", "marker_inside"),
            ("   ", "empty")):
        r = so.check_output(text, "json", M, required=("name", "age"))
        assert (r.status, r.reason) == ("fail", reason), text


def test_xml_and_code_contracts():
    assert so.check_output("<r><name>Ann</name></r><END_XML>", "xml", so.MARKERS["xml"],
                           required=("name",)).status == "ok"
    for text, reason in (("Sure! <r/>", "prose_before"), ("<r><a></r>", "invalid_xml"),
                         ("<!DOCTYPE r [<!ENTITY x 'y'>]><r/>", "unsafe_xml"),
                         ("<r><b/></r>", "missing_field:name")):
        r = so.check_output(text, "xml", so.MARKERS["xml"], required=("name",))
        assert (r.status, r.reason) == ("fail", reason), text
    cm = so.MARKERS["code"]
    assert so.check_output("```python\nprint(1)\n```" + cm, "code", cm).status == "ok"
    assert so.check_output("Here:\n```python\nprint(1)\n```", "code", cm).reason == "prose_outside"
    assert so.check_output("print(1)", "code", cm).reason == "no_fence"


@pytest.mark.parametrize("stop", ["max_tokens", "refusal", "model_context_window_exceeded"])
def test_a_response_cut_by_something_else_is_neutral_not_a_failure(stop):
    r = so.check_output('{"name": "A', "json", M, stop_reason=stop)
    assert r.status == "neutral" and r.reason == stop


def sse(parts, stop_reason="stop_sequence", block="text"):
    p = so.ResponseProbe()
    p.feed_event({"type": "message_start", "message": {}})
    p.feed_event({"type": "content_block_start", "content_block": {"type": block}})
    for t in parts:
        p.feed_event({"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}})
    p.feed_event({"type": "message_delta", "delta": {"stop_reason": stop_reason, "stop_sequence": M}})
    return p


def test_the_probe_reads_a_stream_and_a_buffered_body_without_touching_them():
    p = sse(['{"name":', ' "Ann"}'])
    assert p.stop_reason == "stop_sequence" and p.outcome("json", required=("name",)).status == "ok"
    assert sse(["Sure: ", '{"a": 1}']).outcome("json").reason == "prose_before"
    assert sse(['{"a": 1}'], block="tool_use").outcome("json").reason == "non_text_block"
    assert sse(['{"a"'], stop_reason="max_tokens").outcome("json").status == "neutral"
    b = so.ResponseProbe()
    b.feed_body({"content": [{"type": "text", "text": '{"a": 1}'}], "stop_reason": "end_turn"})
    assert b.outcome("json").status == "ok"
    assert so.ResponseProbe().outcome("json").reason == "no_response"
    cap = sse(["x" * (so.CAPTURE_CAP + 1)])
    assert cap.capped and cap.outcome("json").reason == "capture_cap"
    g = so.ResponseProbe()
    g.feed_event(None)
    assert g.unsafe and g.outcome("json").status == "neutral"


# ----------------------------------------------------- observation and the measured groups


def test_post_usage_records_provider_reported_tokens_and_feeds_the_ledger_for_forced_calls():
    ledger = so.Ledger()
    out, ctx, sink = run(body(), ledger=ledger)
    so.post_usage(ctx, {"output_tokens": 42, "input_tokens": 9},
                  outcome=so.Outcome("ok", "ok", "stop_sequence"), sink=sink)
    ev = sink.events[-1]
    assert ev.action == "observe" and ev.observed == {"output_tokens": 42, "stop_reason": "stop_sequence"}
    assert ev.detail["group"] == "forced" and ev.detail["conformance"] == "ok"
    assert ledger.stats("anthropic", "extract") == {"n": 1, "fails": 0, "rate": 0.0}
    so.post_usage(ctx, {}, outcome=so.Outcome("fail", "prose_after"), sink=sink)
    so.post_usage(ctx, {"output_tokens": True}, outcome=so.Outcome("neutral", "max_tokens"), sink=sink)
    assert sink.events[-1].observed["output_tokens"] is None            # unknown stays unknown
    assert ledger.stats("anthropic", "extract")["n"] == 2               # neutral is not recorded


def test_control_calls_are_measured_but_never_feed_the_ledger_and_skipped_calls_record_nothing():
    ledger = so.Ledger()
    _, ctx, sink = run(body(), ledger=ledger, holdout_every=2)
    _, ctx, sink = run(body(), ledger=ledger, holdout_every=2)           # the 2nd is the holdout
    so.post_usage(ctx, {"output_tokens": 7}, outcome=so.Outcome("fail", "x"), sink=sink)
    assert sink.events[-1].detail["group"] == "control" and ledger.stats("anthropic", "extract")["n"] == 0
    _, ctx, sink = run(body(), env=SHADOW)
    so.post_usage(ctx, {"output_tokens": 7}, sink=sink)
    assert sink.events[-1].detail["group"] == "control"
    _, ctx, sink = run(body(), headers={})
    n = len(sink.events)
    so.post_usage(ctx, {"output_tokens": 7}, sink=sink)
    so.post_usage(None, {"output_tokens": 7}, sink=sink)
    assert len(sink.events) == n


def _obs(group, out, kind="extract"):
    return lk.LayerEvent(so.LAYER, "on", "observe", group == "forced",
                         observed={"output_tokens": out}, detail={"group": group, "kind": kind})


def test_the_difference_is_withheld_until_both_groups_are_big_enough_then_estimated_with_a_basis():
    ev = [_obs("forced", 100)] * 30 + [_obs("control", 150)] * 29
    assert so.compare_groups(ev)["extract"]["delta_mean_out"] is None
    ev.append(_obs("control", 150))
    g = so.compare_groups(ev)
    assert g["extract"]["delta_mean_out"] == -50 and g["extract"]["n_forced"] == 30
    est = so.est_savings(g)
    assert est["est_tokens_avoided"] == 1500 and est["est_dollars_avoided"] is None
    assert est["basis"] == so.BASIS
    assert so.est_savings(g, out_price_per_mtok=15.0)["est_dollars_avoided"] == pytest.approx(0.0225)
    worse = so.est_savings(so.compare_groups([_obs("forced", 200)] * 30 + [_obs("control", 150)] * 30))
    assert worse["est_tokens_avoided"] == 0 and worse["est_tokens_spent"] == 1500


def test_unmeasured_and_foreign_events_are_ignored_by_the_comparison():
    ev = [_obs("forced", None), _obs("forced", True), _obs("forced", 5)]
    ev.append(lk.LayerEvent("budget", "on", "observe", True, observed={"output_tokens": 9},
                            detail={"group": "forced", "kind": "extract"}))
    assert so.compare_groups(ev, min_group=1)["extract"]["n_forced"] == 1


# ----------------------------------------------------------- safety, latency, determinism


def test_p95_overhead_on_a_very_large_request_is_far_under_the_200_ms_budget():
    import time
    msgs = [{"role": "user" if i % 2 == 0 else "assistant", "content": "turn %d" % i}
            for i in range(2001)]
    msgs[-1] = {"role": "user", "content": "x " * 750_000 + " Extract the names from this text."}
    big = body(messages=msgs)
    walls, inner = [], []
    for _ in range(25):
        sink = lk.MemorySink()
        t0 = time.perf_counter()
        out, ctx = so.pre_forward(big, headers=H, env=ON, sink=sink, ledger=so.Ledger(),
                                  holdout_every=0)
        walls.append((time.perf_counter() - t0) * 1000.0)
        inner.append(sink.events[0].overhead_ms)
        assert ctx.applied and out["messages"][0] is big["messages"][0]
    assert lk.p95(walls) < lk.LATENCY_BUDGET_MS and lk.p95(inner) < lk.LATENCY_BUDGET_MS


@pytest.mark.parametrize("bad", [
    None, [], "x", 5, {}, {"model": "m"}, {"model": "m", "messages": "x"},
    {"model": "m", "messages": [None]}, {"model": "m", "messages": [{"role": "user"}]},
    {"model": "m", "messages": [{"role": "assistant", "content": "a"}]},
])
def test_garbage_bodies_come_back_unchanged_and_never_raise(bad):
    out, _, _ = run(bad)
    assert out is bad


def test_content_that_cannot_take_a_block_is_reported_not_applied():
    b = body()
    b["messages"][0]["content"] = 5
    out, ctx, sink = run(b)
    assert out is b and ctx.applied is False and sink.events[0].action == "skip:no_usable_content"


@pytest.mark.parametrize("env,headers", [
    ({}, H),
    ({"CHEAPER_LAYER_STRUCTURED_OUTPUT": "yes"}, H),
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, H),
    (ON, {**H, "x-cheaper-layers-off": "structured_output"}),
    (ON, {**H, "x-cheaper-layers-off": "all"}),
])
def test_every_kill_switch_turns_it_off_and_a_typo_is_off(env, headers):
    b = body()
    out, ctx, sink = run(b, env=env, headers=headers)
    assert out is b and ctx is None and sink.events == []


def test_the_same_input_gives_the_same_output_and_a_second_pass_is_a_no_op():
    a, _, _ = run(body())
    b, _, _ = run(body())
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    again, _, sink = run(a)
    assert again is a and sink.events[0].action == "skip:client_stop_sequences"
    text = TEXT + "\n\n" + so.instruction_text("json")
    same, _, sink = run(body(text))
    assert same["messages"][0]["content"] == text and sink.events[0].action == "skip:already_applied"


def test_ledger_round_trips_with_counts_only_and_a_bad_file_means_a_fresh_ledger(tmp_path):
    ledger = led(5, 2)
    p = str(tmp_path / "structured.json")
    assert ledger.save(p) and stat.S_IMODE(os.stat(p).st_mode) == 0o600
    doc = json.load(open(p, encoding="utf-8"))
    assert doc == {"v": 1, "cells": {"anthropic|extract": [1, 1, 1, 1, 1, 0, 0]}}
    assert so.Ledger.load(p).stats("anthropic", "extract") == ledger.stats("anthropic", "extract")
    open(p, "w").write("{not json")
    assert so.Ledger.load(p).stats("anthropic", "extract")["n"] == 0
    assert so.Ledger.from_dict({"v": 1, "cells": {"anthropic|nonsense": [0]}}).stats(
        "anthropic", "nonsense")["n"] == 0
    assert ledger.save(str(tmp_path / "missing" / "x.json")) is False


def test_the_module_imports_no_routing_code_and_never_writes_max_tokens():
    src = open(so.__file__, encoding="utf-8").read()
    for banned in ("import router", "import app", "fingerprints", 'body["max_tokens"]',
                   'new["max_tokens"]', "import output_budget"):
        assert banned not in src, banned


# ------------------------------------- the generic stage (layer_catalog.ADOPTED_DIRECT) runs the layer


def _stage(env, headers, b):
    """The same call `messages()` makes: `more_layers.apply_more`, then the completion callback."""
    import more_layers as ml
    ml.COUNTERS.reset()
    out, _h, done = ml.apply_more(b, {}, req_headers=headers, session="s", model="claude-sonnet-4-6",
                                  record_event=lambda *a, **k: None, family="anthropic", env=env)
    done({"status": 200, "usage_source": "body", "output_tokens": 9, "input_tokens": 3, "request_id": "r"})
    snap = ml.COUNTERS.snapshot()
    ml.COUNTERS.reset()
    return out, snap


def test_the_generic_stage_runs_the_layer_with_the_header_and_the_switch():
    b = body()
    out, snap = _stage(ON, H, b)
    assert out is not b and out["stop_sequences"] == [M]
    assert out["messages"][0]["content"] == TEXT + "\n\n" + so.instruction_text("json")
    assert snap["structured_output.apply"] == 1 and snap["structured_output.observe"] == 1


def test_the_generic_stage_leaves_a_request_without_the_header_alone():
    b = body()
    out, snap = _stage(ON, {}, b)
    assert out is b and snap["structured_output.skip:no_opt_in"] == 1


def test_the_generic_stage_in_shadow_changes_nothing_and_off_runs_nothing():
    b = body()
    out, snap = _stage(SHADOW, H, b)
    assert out is b and snap["structured_output.shadow"] == 1
    out, snap = _stage({}, H, b)
    assert out is b and not any(k.startswith("structured_output") for k in snap)


def test_the_feature_row_says_it_runs_and_that_the_fallback_is_not_fed():
    import features
    f = next(x for x in features.FEATURES if x.id == "structured_output")
    assert f.wired is True and "generic layer stage" in f.proof
    assert "fallback to free text never triggers" in f.proof and "no caller" not in f.proof
