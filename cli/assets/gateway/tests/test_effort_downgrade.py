"""effort_downgrade: an advice-only, evidence-gated, fail-closed effort advisor on the cache-safe wire only.

Known-answer tests on a FAKE evidence callable (the real ledger does not exist yet, which is the point: the module
keeps no outcomes of its own). The spec's unit test is the first one: a previously successful low-effort class is
downgraded and a class with a recorded failure is not."""

import copy

import pytest

import effort_downgrade as ed
import layer_kit as lk
import metrics
import model_switch as ms

OPUS55, SONNET55, HAIKU55 = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"
SONNET46, FABLE5 = "claude-sonnet-4-6", "claude-fable-5"
ASK = "please explain how the retry logic in the payment module works and why it backs off"


def body(effort=None, text=ASK, **extra):
    b = {"model": OPUS55, "max_tokens": 1000, "messages": [{"role": "user", "content": text}]}
    if effort is not None:
        b["output_config"] = {"effort": effort}
    b.update(extra)
    return b


def ev(**cells):
    """A fake ledger: level -> verdict (True, False); every other level is unknown (None)."""
    return lambda cls, model, level: cells.get(level)


def adv(requested=None, session="k", cls="explain", **kw):
    kw.setdefault("model", OPUS55)
    kw.setdefault("evidence", ev(low=True))
    kw.setdefault("sessions", ed.Sessions())
    return ed.advise(cls, session, requested, **kw)


@pytest.fixture(autouse=True)
def fresh_counters():
    ed.COUNTS.clear()
    ed.STATS["faults"] = 0
    yield


def test_a_previously_successful_low_class_is_downgraded_and_a_failed_one_is_not():
    a = adv(evidence=ev(low=True))
    got = (a.action, a.target, a.effective, a.restore_to, a.wire, a.applied)
    assert got == ("downgrade", "low", "medium", "medium", "per_message", False)
    f = adv(evidence=ev(low=False))
    assert (f.action, f.reason, f.target) == ("stay", "recorded_failure", None)



def test_the_lowest_successful_level_is_the_target_and_a_failure_bars_it_and_everything_below():
    s = dict(model=SONNET55)                                    # defaults to high: low and medium are below
    assert adv(evidence=ev(low=True, medium=True), **s).target == "low"
    assert adv(evidence=ev(low=False, medium=True), **s).target == "medium"   # a failure at low leaves medium
    r = adv(evidence=ev(low=True, medium=False), **s)
    assert (r.action, r.reason) == ("stay", "recorded_failure")             # a failure at medium bars both


def test_only_levels_below_the_effective_one_are_consulted_and_with_the_canonical_model():
    asked = []
    a = adv(model="Claude-Sonnet-5-5[1m]", evidence=lambda c, m, lvl: asked.append((c, m, lvl)))
    assert asked == [("explain", SONNET55, "low"), ("explain", SONNET55, "medium")]
    assert (a.action, a.reason) == ("stay", "no_evidence")


@pytest.mark.parametrize("bad", ["yes", "True", 1, 0, object(), [True]])
def test_a_non_bool_verdict_is_unknown_never_success(bad):
    a = adv(evidence=lambda c, m, lvl: bad)
    assert (a.action, a.reason) == ("stay", "no_evidence")


def test_an_evidence_fault_or_a_missing_callable_is_unknown():
    def boom(c, m, lvl):
        raise RuntimeError("ledger down")
    assert adv(evidence=boom).reason == "no_evidence"
    assert adv(evidence=None).reason == "no_evidence"


def test_a_present_field_is_an_explicit_request_and_stands_down_by_default():
    assert (adv("high").action, adv("high").reason) == ("stay", "explicit_request")
    assert adv("low").reason == "explicit_request"


def test_policy_constant_lowers_a_level_the_client_never_changed_but_not_one_it_raised_or_varied():
    kw = dict(policy="constant", sessions=ed.Sessions(), evidence=ev(low=True, medium=True), model=SONNET55)
    assert adv("high", **kw).target == "low"                    # first sight
    assert adv("high", **kw).target == "low"                    # constant
    r = adv("xhigh", **kw)
    assert (r.reason, r.signal) == ("explicit_raise", "raised")
    assert adv("high", **kw).reason == "explicit_raise"         # latched for the conversation
    kw["sessions"] = ed.Sessions()
    adv("high", **kw)
    assert adv("medium", **kw).reason == "client_varies"        # the client lowered it itself


def test_a_field_that_appears_is_a_change_not_a_raise_and_still_explicit():
    kw = dict(sessions=ed.Sessions())
    assert adv(None, **kw).signal == "first"
    r = adv("high", **kw)
    assert (r.signal, r.reason) == ("changed", "explicit_request")



@pytest.mark.parametrize("kw, why", [
    (dict(session=""), "no_session"),
    (dict(model="claude-unknown-9"), "unknown_model"),
    (dict(model=SONNET46), "no_cache_safe_form"),
    (dict(model=FABLE5), "no_cache_safe_form"),
    (dict(model="claude-opus-4-5-20251101"), "no_cache_safe_form"),
    (dict(client_per_message=True), "client_per_message"),
    (dict(thinking_off=True), "thinking_pinned"),
    (dict(mid_tool_loop=True), "mid_tool_loop"),
])
def test_every_stand_down_reason(kw, why):
    a = adv(**kw)
    assert (a.action, a.reason, a.target, a.applied) == ("stay", why, None, False)


@pytest.mark.parametrize("cls", ["code_fix", "code_gen", "default", "unclassified", ""])
def test_critical_and_unclassified_classes_are_left_alone(cls):
    assert adv(cls=cls).reason == "ineligible_class"


def test_an_unknown_level_and_the_lowest_level_stand_down():
    assert adv("adaptive").reason == "unknown_level"
    assert adv("", policy="constant").reason == "unknown_level"
    assert adv("low", policy="constant").reason == "already_lowest"
    assert adv(model=HAIKU55).target == "low"                   # haiku defaults to medium, like opus-5-5

def test_the_defaults_and_the_wire_form_follow_the_effort_pages():
    assert ed.DEFAULT_LEVEL[OPUS55] == ed.DEFAULT_LEVEL[HAIKU55] == "medium"
    assert ed.DEFAULT_LEVEL[SONNET55] == ed.DEFAULT_LEVEL["claude-opus-5"] == ed.DEFAULT_LEVEL[SONNET46] == "high"
    assert ed.PER_MESSAGE_MODELS <= set(ed.DEFAULT_LEVEL)
    assert FABLE5 not in ed.PER_MESSAGE_MODELS and SONNET46 not in ed.PER_MESSAGE_MODELS
    assert ed.BETA_HEADER == "mid-conversation-output-config-2026-07-01"
    assert ed.LADDER == ("low", "medium", "high", "xhigh", "max")


def test_only_the_top_level_output_config_effort_is_read_and_xhigh_and_max_are_not_folded():
    assert ed.requested_effort(body("XHigH")) == "xhigh" and ed.requested_effort(body("max")) == "max"
    assert ed.requested_effort(body()) is None
    other = body(reasoning_effort="high", thinking={"type": "enabled", "budget_tokens": 9000})
    assert ed.requested_effort(other) is None
    assert ed.requested_effort({"output_config": {"effort": None}}) is None
    assert ed.requested_effort("not a dict") is None
    assert metrics.normalize_effort("xhigh") == "high"          # the reason this module has its own ladder


def test_a_client_per_message_effort_and_pinned_thinking_are_read_from_the_body():
    b = body()
    b["messages"].insert(1, {"role": "system", "content": [], "output_config": {"effort": "low"}})
    assert ed.client_uses_per_message(b) and not ed.client_uses_per_message(body())
    plain = body()
    plain["messages"].insert(1, {"role": "system", "content": "be brief"})
    assert not ed.client_uses_per_message(plain)                # a system message without output_config is not it
    assert ed.thinking_pinned(body(thinking={"type": "disabled"}))
    assert ed.thinking_pinned(body(thinking={"type": "between_tools"}))
    assert not ed.thinking_pinned(body(thinking={"type": "adaptive"})) and not ed.thinking_pinned(body())


def test_sessions_are_bounded_expire_and_hold_no_outcomes():
    s = ed.Sessions(maxlen=2, ttl_s=10.0)
    for k in ("a", "b", "c"):
        s.note(k, "high", 0.0)
    assert len(s._d) == 2 and "a" not in s._d
    assert s.note("b", "low", 5.0)["signal"] == "lowered"
    assert s.note("b", "high", 100.0)["signal"] == "first"      # expired: a new conversation
    assert set(s._d["b"]) == {"last", "n", "raised", "varied", "t"}


def test_conversations_do_not_share_state():
    kw = dict(policy="constant", sessions=ed.Sessions(), evidence=ev(low=True))
    adv("high", session="one", **kw)
    assert adv("xhigh", session="one", **kw).reason == "explicit_raise"
    assert adv("high", session="two", **kw).action == "downgrade"


def test_it_shares_model_switchs_ground_and_its_evidence_rule():
    assert tuple(ed.ELIGIBLE_CLASSES) == tuple(ms.ELIGIBLE_CLASSES)
    for v in (True, False, None, 1, 0, "yes", object()):
        assert ed._evidence(lambda c, m, lvl: v, "explain", OPUS55, "low") == \
            ms._evidence(lambda c, m: v, "explain", OPUS55)


ENV = "CHEAPER_LAYER_EFFORT_DOWNGRADE"


@pytest.mark.parametrize("env, headers, want", [
    ({}, None, "off"),
    ({ENV: "shadow"}, None, "shadow"),
    ({ENV: "on"}, None, "on"),
    ({ENV: "bogus"}, None, "off"),
    ({ENV: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None, "off"),
    ({ENV: "on"}, {"x-cheaper-layers-off": "hoist, effort_downgrade"}, "off"),
    ({ENV: "on"}, {"x-cheaper-layers-off": "all"}, "off"),
    ({ENV: "on"}, {"x-cheaper-layers-off": "hoist"}, "on"),
])
def test_resolve_mode_is_fail_closed_and_agrees_with_layer_kit_once_registered(monkeypatch, env, headers, want):
    monkeypatch.setattr(lk, "LAYERS", tuple(x for x in lk.LAYERS if x != ed.LAYER))
    assert ed.resolve_mode(headers, env) == want                # the module's own fallback, before registration
    monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (ed.LAYER,))
    assert ed.resolve_mode(headers, env) == lk.layer_mode(ed.LAYER, headers, env) == want


def run(b, mode="shadow", headers=None, session="s", **kw):
    sink = lk.MemorySink()
    kw.setdefault("model", OPUS55)
    kw.setdefault("evidence", ev(low=True))
    kw.setdefault("sessions", ed.Sessions())
    out = ed.observe_request(b, headers=headers, session=session, sink=sink, env={ENV: mode} if mode else {}, **kw)
    return out, sink.by_layer(ed.LAYER)


def test_off_is_the_default_and_records_and_counts_nothing():
    out, evs = run(body(), mode=None)
    assert out is None and evs == [] and not ed.COUNTS


def test_shadow_records_one_event_that_changes_nothing_and_claims_no_saving():
    b, h = body(), {"x-api-key": "k"}
    b0, h0 = copy.deepcopy(b), copy.deepcopy(h)
    out, evs = run(b, headers=h)
    assert (b, h) == (b0, h0)
    assert out.action == "downgrade" and len(evs) == 1
    e = evs[0]
    assert (e.action, e.applied, e.est_tokens_avoided, e.est_basis) == ("recommend:low", False, None, None)
    assert e.overhead_ms is not None and e.detail["wire"] == "per_message" and e.detail["beta"] == ed.BETA_HEADER
    assert e.detail["restore_to"] == "medium"


def test_on_gives_the_same_advice_and_still_applies_nothing():
    s, o = run(body(), mode="shadow")[0], run(body(), mode="on")[0]
    assert (s.action, s.target) == (o.action, o.target) and o.applied is False


def test_the_kill_switches_win_over_an_on_switch():
    for headers, extra in (({"x-cheaper-layers-off": "effort_downgrade"}, {}), ({"x-cheaper-layers-off": "all"}, {}),
                           (None, {"CHEAPER_LAYERS_DISABLE": "1"})):
        sink = lk.MemorySink()
        out = ed.observe_request(body(), headers=headers, session="s", sink=sink, env={ENV: "on", **extra},
                                 model=OPUS55, evidence=ev(low=True), sessions=ed.Sessions())
        assert out is None and sink.events == []


def test_other_families_and_non_dict_bodies_are_ignored():
    sink = lk.MemorySink()
    for fam, b in (("openai", body()), ("anthropic", "text"), ("anthropic", None)):
        assert ed.observe_request(b, family=fam, session="s", sink=sink, env={ENV: "on"}, model=OPUS55) is None
    assert sink.events == []


def test_the_field_and_the_signal_are_counted_so_the_reachable_traffic_is_measurable():
    s = ed.Sessions()
    run(body(), sessions=s)
    run(body("high"), sessions=s)
    run(body("high"), sessions=s)
    assert ed.COUNTS["field:absent"] == 1 and ed.COUNTS["field:present"] == 2
    assert ed.COUNTS["signal:first"] == 1 and ed.COUNTS["signal:changed"] == 1
    assert ed.COUNTS["signal:constant"] == 1


def test_a_fault_is_counted_and_the_request_is_untouched():
    b = body()
    b0 = copy.deepcopy(b)
    out = ed.observe_request(b, session="s", env={ENV: "shadow"}, model=OPUS55, sessions=object())
    assert out is None and ed.STATS["faults"] == 1 and b == b0


def test_a_failing_sink_cannot_break_the_request():
    class Bad:
        def record(self, event):
            raise OSError("disk full")
    out = ed.observe_request(body(), session="s", sink=Bad(), env={ENV: "shadow"}, model=OPUS55,
                             evidence=ev(low=True), sessions=ed.Sessions())
    assert out.action == "downgrade" and ed.STATS["faults"] == 0


def test_no_text_and_no_session_means_no_key_and_no_advice():
    assert run({"messages": []}, session="")[0].reason == "no_session"


def test_a_tool_loop_turn_and_a_thinking_off_request_stand_down_through_the_seam_call():
    loop = body()
    loop["messages"] += [
        {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": "x", "input": {}}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}]
    assert run(loop)[0].reason == "mid_tool_loop"
    assert run(body(thinking={"type": "disabled"}))[0].reason == "thinking_pinned"
    assert run(body(), model=SONNET46)[0].reason == "no_cache_safe_form"


def test_the_added_latency_is_far_under_the_200_ms_budget():
    s = ed.Sessions()
    times = [run(body("high"), sessions=s)[1][0].overhead_ms for _ in range(200)]
    assert len(times) == 200 and lk.p95(times) < lk.LATENCY_BUDGET_MS / 10
