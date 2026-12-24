"""The twenty sampling-plan layers (sampling_plan.py engine, one thin module each).

Per the owner: the qualifying request gets the adjusted value and the non-qualifying one does not,
floors and caps hold, shadow/on/off go through `pre_forward`, and the caller's explicit value wins.
"""

import importlib

import pytest

import layer_catalog as lc
import layer_kit as lk
import features
import sampling_plan as sp

H = {"anthropic-version": "2023-06-01"}
JSON = "Return exactly valid JSON."
POEM = "Write a short poem about autumn."
GEN = "Write a function that parses a CSV line. Return exactly the code in one ```python block."
QUICK = "What time zone is Paris in?"
DEEP = "Analyze the trade-offs of this design and compare the options step by step."
SECRET = "SENTINEL-PROMPT-TEXT-12345"


def body(text=POEM, model="claude-haiku-4-5", turns=1, **kw):
    msgs = []
    for i in range(turns - 1):
        msgs += [{"role": "user", "content": "turn %d" % i}, {"role": "assistant", "content": "ok"}]
    msgs.append({"role": "user", "content": text})
    b = {"model": model, "max_tokens": 512, "messages": msgs}
    b.update(kw)
    return b


def mod(lid):
    return importlib.import_module(lid)


def env(lid, mode="shadow", **extra):
    e = {"CHEAPER_LAYER_" + lid.upper(): mode}
    e.update({"CHEAPER_%s_%s" % (lid.upper(), k): str(v) for k, v in extra.items()})
    return e


def run(lid, b, mode="shadow", headers=H, hp=None, **kw):
    sink = lk.MemorySink()
    e = env(lid, mode, **kw.pop("cfg", {}))
    out, ctx = mod(lid).pre_forward(b, env=e, headers=headers, sink=sink, history_provider=hp, **kw)
    return out, ctx, sink


def prov(**rec):
    return lambda kind, cls: dict(rec)


LONG = body(JSON, turns=9)       # 9 user turns: past the 6-turn anneal threshold by 3
LONGER = body(JSON, turns=26)    # past the 20-turn second threshold
# id -> (qualifying body, config env, history provider, expected value)
QUAL = {
    "mirostat_eta_adapt": (body(JSON), {}, None, 0.01),
    "eta_adapt": (body(JSON), {"BASELINE": 0.3}, None, 0.25),
    "topa_adapt": (body(JSON), {"BASELINE": 0.3}, None, 0.2),
    "topk_adapt": (body(JSON), {}, None, 20),
    "typicalp_adapt": (body(JSON), {}, None, 0.9),
    "topk_anneal": (LONG, {}, None, 25),
    "freq_anneal": (LONG, {}, None, 0.09),
    "presence_anneal": (LONG, {}, None, 0.06),
    "temp_anneal": (LONG, {}, None, 0.94),
    "topp_anneal": (LONG, {}, None, 0.97),
    "length_topp": (LONGER, {}, None, 0.98),
    "length_freq": (LONGER, {"BASELINE": 0.5}, None, 0.48),
    "length_temp": (LONGER, {}, None, 0.97),
    "rep_adapt": (body(POEM), {}, prov(rate=0.4, n=500), 1.2),
    "freq_adapt": (body(POEM), {}, prov(rate=0.4, n=500), 0.2),
    "complexity_temp": (body(QUICK), {}, None, 0.8),
}
# id -> (non-qualifying body, history provider, expected skip reason)
NONQ = {
    "mirostat_eta_adapt": (body(POEM), None, "not_deterministic"),
    "eta_adapt": (body(POEM), None, "not_deterministic"),
    "topa_adapt": (body(POEM), None, "not_deterministic"),
    "topk_adapt": (body(POEM), None, "not_deterministic"),
    "typicalp_adapt": (body(POEM), None, "not_deterministic"),
    "topk_anneal": (body(JSON, turns=6), None, "below_threshold"),
    "freq_anneal": (body(JSON, turns=6), None, "below_threshold"),
    "presence_anneal": (body(JSON, turns=6), None, "below_threshold"),
    "temp_anneal": (body(JSON, turns=6), None, "below_threshold"),
    "topp_anneal": (body(JSON, turns=6), None, "below_threshold"),
    "length_topp": (body(JSON, turns=20), None, "below_threshold"),
    "length_freq": (body(JSON, turns=20), None, "below_threshold"),
    "length_temp": (body(JSON, turns=20), None, "below_threshold"),
    "rep_adapt": (body(POEM), prov(rate=0.1, n=500), "below_rate"),
    "freq_adapt": (body(POEM), None, "no_history"),
    "complexity_temp": (body(DEEP), None, "not_low_complexity"),
}
SHAPE = ("length_prior", "stop_opt", "stop_extend", "short_answer")
ALL = tuple(QUAL) + SHAPE


# ----------------------------------------------------------- the owner's per-layer cases


@pytest.mark.parametrize("lid", sorted(QUAL))
def test_qualifying_request_gets_the_adjusted_value(lid):
    b, cfg, hp, want = QUAL[lid]
    p = mod(lid).plan(b, env(lid, **cfg), history_provider=hp)
    assert p.apply and p.reason == "ok" and p.would_set == pytest.approx(want), p
    assert p.param == mod(lid).SPEC.param


@pytest.mark.parametrize("lid", sorted(NONQ))
def test_non_qualifying_request_does_not(lid):
    b, hp, why = NONQ[lid]
    cfg = QUAL[lid][1]
    p = mod(lid).plan(b, env(lid, **cfg), history_provider=hp)
    assert not p.apply and p.would_set is None and p.reason == why, p


@pytest.mark.parametrize("lid", sorted(QUAL))
def test_explicit_client_value_wins(lid):
    b, cfg, hp, _ = QUAL[lid]
    param = mod(lid).SPEC.param
    mine = dict(b, **{param: 0.5})
    out, ctx, sink = run(lid, mine, mode="on", hp=hp, allow_write=True, cfg=cfg)
    assert out is mine and out[param] == 0.5
    ev = sink.events[0]
    assert ev.action == "skip:client_value" and ev.detail["current"] == 0.5


def test_floors_and_caps_hold():
    far = body(JSON, turns=60)
    for lid, want in (("topk_anneal", 10), ("freq_anneal", 1.0), ("presence_anneal", 1.0),
                      ("temp_anneal", 0.1), ("topp_anneal", 0.6)):
        assert mod(lid).plan(far, env(lid)).would_set == pytest.approx(want), lid
    assert mod("mirostat_eta_adapt").plan(body(JSON), env("mirostat_eta_adapt")).would_set == 0.01
    assert mod("length_topp").plan(LONGER, env("length_topp", BASELINE=0.51)).would_set == 0.5
    assert mod("length_temp").plan(LONGER, env("length_temp", BASELINE=0.06)).would_set == 0.05
    assert mod("topk_adapt").plan(body(JSON), env("topk_adapt", BASELINE=12)).would_set == 10
    assert mod("typicalp_adapt").plan(body(JSON), env("typicalp_adapt", BASELINE=0.55)).would_set == 0.5
    # already at or below the floor: nothing moves, and never UP to the floor
    p = mod("topk_adapt").plan(body(JSON), env("topk_adapt", BASELINE=10))
    assert not p.apply and p.reason == "at_bound"
    p = mod("topa_adapt").plan(body(JSON), env("topa_adapt", BASELINE=0.0))
    assert p.reason == "at_bound"
    p = mod("freq_anneal").plan(far, env("freq_anneal", BASELINE=1.0))
    assert p.reason == "at_bound"
    assert mod("rep_adapt").plan(body(POEM), env("rep_adapt"), history_provider=prov(rate=1, n=999)
                                 ).would_set == 1.2


def test_no_baseline_is_never_invented():
    p = mod("eta_adapt").plan(body(JSON), env("eta_adapt"))
    assert p.reason == "no_baseline" and p.would_set is None
    assert mod("topa_adapt").plan(body(JSON), env("topa_adapt")).reason == "no_baseline"


def test_thresholds_read_from_environment_and_typos_fall_back():
    b = body(JSON, turns=4)
    assert mod("topk_anneal").plan(b, env("topk_anneal", TURNS=2)).would_set == 30
    assert mod("topk_anneal").plan(b, env("topk_anneal", TURNS="x")).reason == "below_threshold"
    assert mod("topk_adapt").plan(body(JSON), env("topk_adapt", STEP=-5)).would_set == 35


# ----------------------------------------------------------- history-backed layers


def test_history_gates_record_no_history_and_never_invent():
    for lid in ("rep_adapt", "freq_adapt", "length_prior", "stop_extend", "short_answer"):
        b = body("Is the build green?") if lid == "short_answer" else body(POEM)
        assert mod(lid).plan(b, env(lid)).reason == "no_history", lid
    small = prov(rate=0.9, n=10)
    assert mod("rep_adapt").plan(body(POEM), env("rep_adapt"), history_provider=small).reason == \
        "history_too_small"
    assert sp.history("loop_rate", "default") is None
    bad = lambda k, c: 1 / 0
    assert sp.history("loop_rate", "default", bad) is None


def test_global_history_provider_can_be_installed_and_removed():
    sp.set_history_provider(prov(rate=0.5, n=300))
    try:
        assert mod("freq_adapt").plan(body(POEM), env("freq_adapt")).would_set == 0.2
    finally:
        sp.set_history_provider(None)
    assert mod("freq_adapt").plan(body(POEM), env("freq_adapt")).reason == "no_history"


# ----------------------------------------------------------- shadow-only output shaping


def test_length_prior_records_the_note_only_for_a_short_median():
    hp = prov(median_tokens=60, n=500)
    p = mod("length_prior").plan(body(POEM), env("length_prior"), history_provider=hp)
    assert p.apply and p.would_set["median_tokens"] == 60 and p.would_set["chars"] > 0
    long_med = prov(median_tokens=300, n=500)
    p = mod("length_prior").plan(body(POEM), env("length_prior"), history_provider=long_med)
    assert p.reason == "median_not_short"
    p = mod("length_prior").plan(body(POEM), env("length_prior", MEDIAN_MAX=400), history_provider=long_med)
    assert p.apply


def test_stop_opt_needs_a_tested_vendor_and_keeps_the_callers_list(monkeypatch):
    b = body(POEM, stop_sequences=["END"])
    monkeypatch.delitem(sp.VENDOR_STOPS, "anthropic", raising=False)
    assert mod("stop_opt").plan(b, env("stop_opt")).reason == "vendor_not_tested"
    monkeypatch.setitem(sp.VENDOR_STOPS, "anthropic", ("\n\nHuman:", "END"))
    p = mod("stop_opt").plan(b, env("stop_opt"))
    assert p.apply and p.would_set == ("END", "\n\nHuman:") and p.detail["would_add"] == ["\n\nHuman:"]
    assert mod("stop_opt").plan(body(POEM), env("stop_opt")).would_set == ("\n\nHuman:", "END")


def test_stop_extend_needs_seventy_percent():
    ok = prov(rate=0.8, n=300, stop="</answer>")
    p = mod("stop_extend").plan(body(POEM), env("stop_extend"), history_provider=ok)
    assert p.apply and p.would_set == ("</answer>",)
    p = mod("stop_extend").plan(body(POEM), env("stop_extend"),
                                history_provider=prov(rate=0.69, n=300, stop="</answer>"))
    assert p.reason == "below_rate"
    p = mod("stop_extend").plan(body(POEM, stop_sequences=["</answer>"]), env("stop_extend"),
                                history_provider=ok)
    assert p.reason == "nothing_to_add"


def test_short_answer_only_for_proven_short_query_classes():
    hp = prov(rate=0.95, n=300)
    p = mod("short_answer").plan(body("Is the build green?"), env("short_answer"), history_provider=hp)
    assert p.apply and p.detail["would_add"] == ["\n"]
    assert mod("short_answer").plan(body(POEM), env("short_answer"),
                                    history_provider=hp).reason == "not_short_class"
    p = mod("short_answer").plan(body("Is the build green?"), env("short_answer"),
                                 history_provider=prov(rate=0.5, n=300))
    assert p.reason == "below_rate"
    assert sp.short_query_class("What is the status of the deploy?") == "status"
    assert sp.short_query_class("Who is the maintainer?") == "lookup"
    assert sp.short_query_class("Write me an essay\nwith lines") is None


# ----------------------------------------------------------- modes, the write gate, the stance


def _qualifier(lid):
    """(body, history provider, config) that makes `lid` qualify."""
    if lid in QUAL:
        b, cfg, hp, _ = QUAL[lid]
        return b, hp, cfg
    return {"length_prior": (body(POEM), prov(median_tokens=60, n=500), {}),
            "stop_opt": (body(POEM), None, {}),
            "stop_extend": (body(POEM), prov(rate=0.8, n=300, stop="</a>"), {}),
            "short_answer": (body("Is the build green?"), prov(rate=0.95, n=300), {})}[lid]


@pytest.fixture(autouse=True)
def _vendor_table(monkeypatch):
    monkeypatch.setitem(sp.VENDOR_STOPS, "anthropic", ("\n\nHuman:",))


@pytest.mark.parametrize("lid", ALL)
def test_off_changes_nothing_and_records_nothing(lid):
    b, hp, cfg = _qualifier(lid)
    out, ctx, sink = run(lid, b, mode="off", hp=hp, allow_write=True, cfg=cfg)
    assert out is b and ctx is None and sink.events == []
    e = env(lid, "on")
    e["CHEAPER_LAYERS_DISABLE"] = "1"
    out, ctx = mod(lid).pre_forward(b, env=e, headers=H, history_provider=hp, allow_write=True)
    assert out is b and ctx is None
    kill = dict(H, **{"x-cheaper-layers-off": lid})
    out, ctx = mod(lid).pre_forward(b, env=env(lid, "on"), headers=kill, history_provider=hp)
    assert out is b and ctx is None


@pytest.mark.parametrize("lid", ALL)
def test_shadow_records_the_plan_and_never_changes_the_body(lid):
    b, hp, cfg = _qualifier(lid)
    before = repr(b)
    out, ctx, sink = run(lid, b, mode="shadow", hp=hp, allow_write=True, cfg=cfg)
    assert out is b and repr(b) == before and not ctx.applied
    ev = sink.events[0]
    assert ev.layer == lid and ev.action == "shadow" and ev.applied is False
    assert ev.est_tokens_avoided is None and "counterfactual" in ev.detail["est_note"]
    assert ev.detail["would_set"] is not None and ev.detail["to"] is None
    assert SECRET not in repr(ev.detail)


@pytest.mark.parametrize("lid", ALL)
def test_on_without_the_write_gate_behaves_as_shadow(lid):
    b, hp, cfg = _qualifier(lid)
    out, ctx, sink = run(lid, b, mode="on", hp=hp, cfg=cfg)          # allow_write defaults to False
    assert out is b and not ctx.applied
    assert sink.events[0].reason in ("write_disabled", "shadow_only")


@pytest.mark.parametrize("lid", ALL)
def test_unknown_mode_value_is_off(lid):
    b, hp, cfg = _qualifier(lid)
    out, ctx = mod(lid).pre_forward(b, env={"CHEAPER_LAYER_" + lid.upper(): "maybe"}, headers=H)
    assert out is b and ctx is None


@pytest.mark.parametrize("lid", ["topk_adapt", "topk_anneal", "topp_anneal", "length_topp", "temp_anneal",
                                 "length_temp", "complexity_temp"])
def test_write_happens_only_for_api_fields_through_the_gate(lid):
    b, hp, cfg = _qualifier(lid)
    want = QUAL[lid][3]
    out, ctx, sink = run(lid, b, mode="on", hp=hp, allow_write=True, cfg=cfg)
    param = mod(lid).SPEC.param
    assert out is not b and out[param] == pytest.approx(want) and param not in b
    assert out["messages"] is b["messages"]                          # the cached prefix is untouched
    ev = sink.events[0]
    assert ev.action == "apply" and ev.applied and ev.detail["from"] is None
    assert ev.detail["to"] == pytest.approx(want)
    assert mod(lid).retry_body(ctx) is b                             # the original stays available
    # each way a write would be a 400 leaves the body alone
    for bad_b, bad_h, why in ((dict(b, thinking={"type": "enabled", "budget_tokens": 1024}), H, "thinking_on"),
                              (b, {}, "api_version"),
                              (dict(b, model="claude-opus-4-7"), H, "model_unsupported")):
        out, ctx, sink = run(lid, bad_b, mode="on", headers=bad_h, hp=hp, allow_write=True, cfg=cfg)
        assert out is bad_b and sink.events[0].detail["write_blocked"] == why, (lid, why)


def test_temperature_and_top_p_are_never_written_together():
    b = body(JSON, turns=9, top_p=0.9)
    out, ctx, sink = run("temp_anneal", b, mode="on", allow_write=True)
    assert out is b and sink.events[0].detail["write_blocked"] == "top_p_present"
    b = body(JSON, turns=9, temperature=0.5)
    out, ctx, sink = run("topp_anneal", b, mode="on", allow_write=True)
    assert out is b and sink.events[0].detail["write_blocked"] == "temperature_present"


@pytest.mark.parametrize("lid", ["mirostat_eta_adapt", "typicalp_adapt", "freq_anneal", "presence_anneal",
                                 "length_freq", "rep_adapt", "freq_adapt", "eta_adapt", "topa_adapt"])
def test_fields_the_messages_api_lacks_are_never_written(lid):
    b, hp, cfg = _qualifier(lid)
    out, ctx, sink = run(lid, b, mode="on", hp=hp, allow_write=True, cfg=cfg)
    assert out is b and sink.events[0].detail["write_blocked"] == "no_api_field"
    assert sink.events[0].action == "shadow"


@pytest.mark.parametrize("lid", SHAPE)
def test_shaping_layers_have_no_write_path(lid):
    b, hp, cfg = _qualifier(lid)
    out, ctx, sink = run(lid, b, mode="on", hp=hp, allow_write=True, cfg=cfg)
    assert out is b and not ctx.applied and sink.events[0].reason == "shadow_only"
    assert "stop_sequences" not in out and "system" not in out


def test_critical_classes_are_withheld_unless_allowed():
    b = body(GEN)
    p = mod("topk_adapt").plan(b, env("topk_adapt"))
    assert not p.apply and p.reason == "critical_class" and p.critical_withheld and p.would_set == 20
    out, ctx, sink = run("topk_adapt", b, mode="on", allow_write=True)
    assert out is b and sink.events[0].action == "skip:critical_class"
    assert sink.events[0].detail["critical_withheld"] is True
    out, ctx, sink = run("topk_adapt", b, mode="on", allow_write=True, allow_critical=True)
    assert out["top_k"] == 20 and sink.events[0].action == "apply"


def test_a_fault_never_reaches_the_request():
    for junk in (None, "x", {"messages": 3, "model": 4}, {}):
        out, ctx = mod("topk_adapt").pre_forward(junk, env=env("topk_adapt", "on"), headers=H)
        assert out is junk
    out, ctx = mod("topk_adapt").pre_forward(body(JSON), provider="openai", env=env("topk_adapt"), headers=H)
    assert ctx.plan.reason == "provider"


def test_post_usage_records_output_tokens_without_a_saving():
    b, hp, cfg = _qualifier("topk_adapt")
    out, ctx, sink = run("topk_adapt", b, mode="shadow")
    mod("topk_adapt").post_usage(ctx, {"output_tokens": 42}, stop_reason="end_turn", sink=sink)
    ev = sink.events[-1]
    assert ev.action == "observe" and ev.observed["output_tokens"] == 42
    assert ev.est_tokens_avoided is None
    n = len(sink.events)
    mod("topk_adapt").post_usage(None, {"output_tokens": 1}, sink=sink)
    assert len(sink.events) == n
    s = mod("topk_adapt").summarize(sink.events)
    assert s["decisions"] == 1 and s["would_apply_by_class"] == {"default": 1}


# ----------------------------------------------------------- purity and registration


def test_turn_count_is_a_pure_function_of_the_body():
    msgs = [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "r"}]},
            {"role": "user", "content": [{"type": "text", "text": "c"}]}]
    b = {"model": "claude-haiku-4-5", "messages": msgs}
    assert sp.count_turns(b) == 2 == sp.count_turns(b)
    assert sp.facts_of(b) == sp.facts_of(b)


def test_every_layer_is_registered_once_and_is_a_plan_row():
    for lid in ALL:
        assert lk.LAYERS.count(lid) == 1, lid
        assert sum(1 for f in features.FEATURES if f.id == lid) == 1, lid
        row = lc.BY_ID[lid]
        assert row["kind"] == "plan" and row["group"] == "Sampling" and row["doc"].endswith(".md")
        assert lc.load(lid).LAYER == lid
    assert len(ALL) == 20 and len(set(ALL)) == 20
