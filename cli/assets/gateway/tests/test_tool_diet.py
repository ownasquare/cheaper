"""tool_diet: the request-side decision, every safety rule one named test (see the design doc, sec 4)."""

import json
import os

import layer_kit as lk
import more_layers as ml
import pytest
import tool_diet as td
from layer_fixtures import blk, tool, turns

DC = "mcp__plugin_desktop-commander_desktop-commander__"
DCX = "mcp__Desktop_Commander__"
CD = "mcp__chrome-devtools__"
FREE = {"CHEAPER_TOOL_DIET_MIN_DROP": "0"}            # most tests do not care about the size gate
ON = {**FREE, "CHEAPER_LAYER_TOOL_DIET": "on"}
SHADOW = {**FREE, "CHEAPER_LAYER_TOOL_DIET": "shadow"}


def big(name, chars=4200):
    """A tool whose definition is about 1,000 tokens at the layer's 4 chars per token."""
    return {"name": name, "description": "d" * chars,
            "input_schema": {"type": "object", "properties": {}}}


def conv(*texts, tools=None, extra=None):
    """A conversation: each text is one user turn, with a short assistant answer between."""
    msgs = []
    for i, t in enumerate(texts):
        if i:
            msgs.append({"role": "assistant", "content": [blk("ok")]})
        msgs.append({"role": "user", "content": [blk(t)]})
    b = {"model": "claude-sonnet-5-5", "max_tokens": 64, "messages": msgs}
    b["tools"] = tools if tools is not None else [tool("Bash"), tool("Read"), big(DC + "read_file"),
                                                  big(DC + "start_process"), big(CD + "take_snapshot")]
    b.update(extra or {})
    return b


def names(body):
    return [t["name"] for t in body["tools"]]


def run(body, env=SHADOW, headers=None):
    sink = lk.MemorySink()
    out, ctx = td.pre_forward(body, headers=headers, sink=sink, env=env)
    return out, ctx, sink


# ----------------------------------------------------------------------------- the registry


def test_the_shipped_registry_names_both_heavy_servers_and_both_desktop_commander_variants():
    servers = td.load_servers()
    ids = [s.id for s in servers]
    assert len(ids) == len(set(ids)) >= 3
    assert {"chrome-devtools", "desktop-commander-plugin", "desktop-commander-extension"} <= set(ids)
    assert all(s.prefixes and s.mentions for s in servers)


def test_a_missing_or_broken_registry_means_no_servers_and_a_request_that_is_left_alone(tmp_path):
    assert td.load_servers(str(tmp_path / "absent.json")) == ()
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert td.load_servers(str(bad)) == ()
    odd = tmp_path / "odd.json"
    odd.write_text(json.dumps({"servers": [{"id": 5}, "x", {"id": "a", "tool_prefixes": [""]},
                                           {"id": "ok", "tool_prefixes": ["mcp__ok__"], "mentions": [" Ok "]}]}))
    assert [(s.id, s.mentions) for s in td.load_servers(str(odd))] == [("ok", ("ok",))]


def test_server_of_is_a_prefix_match_and_nothing_else():
    s = td.load_servers()
    assert td.server_of(DC + "read_file", s) == "desktop-commander-plugin"
    assert td.server_of(DCX + "read_file", s) == "desktop-commander-extension"
    assert td.server_of("Bash", s) is None and td.server_of("", s) is None and td.server_of(None, s) is None
    assert td.server_of("x" + DC + "read_file", s) is None, "a prefix, not a substring"


# ------------------------------------------------------------------------- what is dropped


def test_with_no_evidence_it_would_drop_exactly_the_family_tools_in_the_clients_order():
    d = td.decide(conv("fix the failing test"), None, FREE, td.load_servers())
    assert d.reason == "ok" and d.blocked == ()
    assert d.drop == (DC + "read_file", DC + "start_process", CD + "take_snapshot")
    assert d.dropped == ("chrome-devtools", "desktop-commander-plugin") and d.kept == ()
    assert d.drop_tokens_est >= 3000 and d.n_family == 3 and d.n_tools == 5


def test_a_request_with_no_family_tool_or_no_tools_is_not_this_layers_business():
    s = td.load_servers()
    assert td.decide(conv("hi", tools=[tool("Bash")]), None, FREE, s).reason == "no_family_tools"
    assert td.decide(conv("hi", tools=[]), None, FREE, s).reason == "no_tools"
    assert td.decide("not a body", None, FREE, s).reason == "shape"
    assert td.decide(conv("hi"), None, FREE, ()).reason == "no_registry"


def test_a_tool_the_client_already_defers_is_not_a_candidate_and_is_counted_as_deferred():
    deferred = {**big(DC + "read_file"), "defer_loading": True}
    d = td.decide(conv("hi", tools=[tool("Bash"), deferred]), None, FREE, td.load_servers())
    assert d.reason == "no_candidates" and d.n_deferred_family == 1 and d.n_candidates == 0


def test_the_cache_breakpoint_tool_and_provider_tools_are_never_candidates():
    marked = {**big(DC + "read_file"), "cache_control": {"type": "ephemeral"}}
    typed = {**big(DC + "start_process"), "type": "bash_20250124"}
    d = td.decide(conv("hi", tools=[tool("Bash"), marked, typed, big(CD + "take_snapshot")]),
                  None, FREE, td.load_servers())
    assert d.drop == (CD + "take_snapshot",)


# --------------------------------------------------------------- what keeps a family (each a rule)


def _used(name):
    return [{"role": "user", "content": [blk("go")]},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "t1", "name": name, "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "done"}]}]


def test_a_tool_use_in_history_keeps_the_whole_family_not_just_that_tool():
    b = conv("x")
    b["messages"] = _used(DC + "read_file")
    d = td.decide(b, None, FREE, td.load_servers())
    assert d.kept == ("desktop-commander-plugin",) and d.dropped == ("chrome-devtools",)
    assert d.drop == (CD + "take_snapshot",), "start_process stays: one tool used keeps its server"


def test_a_tool_reference_in_a_tool_result_keeps_the_family():
    b = conv("x")
    b["messages"] = [{"role": "user", "content": [blk("go")]},
                     {"role": "assistant", "content": [blk("searching")]},
                     {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": [
                         {"type": "tool_reference", "tool_name": CD + "take_snapshot"}]}]}]
    assert td.decide(b, None, FREE, td.load_servers()).kept == ("chrome-devtools",)


def test_a_forced_tool_choice_keeps_the_family():
    b = conv("x", extra={"tool_choice": {"type": "tool", "name": CD + "take_snapshot"}})
    assert td.decide(b, None, FREE, td.load_servers()).kept == ("chrome-devtools",)
    b2 = conv("x", extra={"tool_choice": {"type": "auto"}})
    assert td.decide(b2, None, FREE, td.load_servers()).kept == ()


def test_the_always_header_keeps_a_family_by_tool_name_or_by_registry_id():
    s = td.load_servers()
    by_name = td.decide(conv("x"), {td.ALWAYS_HEADER: CD + "take_snapshot"}, FREE, s)
    by_id = td.decide(conv("x"), {td.ALWAYS_HEADER: "desktop-commander-plugin, nope"}, FREE, s)
    assert by_name.kept == ("chrome-devtools",) and by_id.kept == ("desktop-commander-plugin",)


@pytest.mark.parametrize("text,family", [
    ("please use Desktop Commander to run it", "desktop-commander-plugin"),
    ("open chrome devtools and look at the network tab", "chrome-devtools"),
    ("run a LIGHTHOUSE audit", "chrome-devtools"),
])
def test_a_person_naming_a_server_keeps_it_case_insensitively(text, family):
    assert family in td.decide(conv(text), None, FREE, td.load_servers()).kept


def test_a_mention_inside_a_system_reminder_a_tool_result_or_an_assistant_turn_keeps_nothing():
    remind = "<system-reminder>\nDeferred tools: desktop commander, chrome devtools\n</system-reminder>"
    b = conv("fix the bug " + remind)
    b["messages"] += [{"role": "assistant", "content": [blk("I could use desktop commander here")]},
                      {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t",
                                                    "content": "see chrome devtools docs"}]}]
    d = td.decide(b, None, FREE, td.load_servers())
    assert d.kept == () and d.reason == "ok"


# ----------------------------------------------------------------- applying, and when it stands down


def test_on_returns_a_new_body_without_the_dropped_tools_and_never_mutates_the_input():
    b = conv("fix the bug")
    before = json.dumps(b, sort_keys=True)
    out, ctx, sink = run(b, ON)
    assert out is not b and names(out) == ["Bash", "Read"]
    assert json.dumps(b, sort_keys=True) == before, "the caller's body must be untouched"
    assert out["messages"] is b["messages"] and out["model"] == b["model"]
    assert out["tools"][0] is b["tools"][0], "kept tools are the caller's own objects, in its order"
    assert ctx.applied and sink.events[0].action == "apply"


def test_shadow_and_off_return_the_callers_own_object_and_shadow_says_what_it_would_do():
    b = conv("fix the bug")
    out, ctx, sink = run(b, SHADOW)
    assert out is b and not ctx.applied and sink.events[0].action == "shadow"
    assert sink.events[0].detail["would_drop_tokens_est"] >= 3000
    out2, ctx2, sink2 = run(b, {**FREE, "CHEAPER_LAYER_TOOL_DIET": "off"})
    assert out2 is b and ctx2 is None and sink2.events == []


def test_the_default_mode_is_shadow_a_typo_is_off_and_the_kill_switches_win():
    assert lk.layer_mode("tool_diet", env={}) == "shadow"
    assert lk.layer_mode("tool_diet", env={"CHEAPER_LAYER_TOOL_DIET": "off"}) == "off"
    assert lk.layer_mode("tool_diet", env={"CHEAPER_LAYERS_DISABLE": "1"}) == "off"
    assert lk.layer_mode("tool_diet", {"x-cheaper-layers-off": "tool_diet"}, {}) == "off"
    assert lk.layer_mode("tool_diet", env={"CHEAPER_LAYER_TOOL_DIET": "shadow"}) == "shadow"
    assert lk.layer_mode("tool_diet", env={"CHEAPER_LAYER_TOOL_DIET": "shado"}) == "off"
    assert lk.layer_mode("tool_diet", env={**ON, "CHEAPER_LAYERS_DISABLE": "1"}) == "off"
    assert lk.layer_mode("tool_diet", {"x-cheaper-layers-off": "tool_diet"}, ON) == "off"
    assert lk.layer_mode("tool_diet", {"x-cheaper-layers-off": "all"}, ON) == "off"
    out, ctx = td.pre_forward(conv("fix the bug"), sink=lk.MemorySink(), env={"CHEAPER_LAYER_TOOL_DIET": "off"})
    assert ctx is None, "switched off, the layer does nothing at all"


def test_it_is_registered_as_an_adopted_catalog_layer_and_a_wired_feature():
    import features as F
    import layer_catalog as lc

    assert "tool_diet" in lc.ADOPTED_DIRECT and "tool_diet" in lc.NEW_NAMES and "tool_diet" in lk.LAYERS
    assert lc.load("tool_diet") is td and "tool_diet" not in lc.BOOKED_NAMES, "it books its own row"
    f = F.BY_ID["tool_diet"]
    assert f.wired and f.live and f.env == "CHEAPER_LAYER_TOOL_DIET" and f.default == "shadow"
    assert os.path.exists(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", f.docs))


@pytest.mark.parametrize("thinking", [{"type": "enabled", "budget_tokens": 1024}, {"type": "adaptive"}])
def test_on_stands_down_when_thinking_is_requested_but_shadow_still_counts_the_would_be_drop(thinking):
    b = conv("fix the bug", extra={"thinking": thinking})
    out, ctx, sink = run(b, ON)
    assert out is b and not ctx.applied
    assert sink.events[0].action == "skip:blocked" and ctx.decision.blocked == ("thinking_requested",)
    assert sink.events[0].detail["sums"]["blocked.thinking_requested"] == 1
    assert sink.events[0].detail["sums"]["blocked_tokens_est"] >= 3000


@pytest.mark.parametrize("kind", ["thinking", "redacted_thinking"])
def test_on_stands_down_when_a_thinking_block_is_in_history(kind):
    b = conv("fix the bug", "and again")
    b["messages"][1] = {"role": "assistant", "content": [{"type": kind, "thinking": "..", "signature": "s"},
                                                         blk("ok")]}
    out, ctx, _ = run(b, ON)
    assert out is b and ctx.decision.blocked == ("thinking_history",)


def test_on_never_leaves_a_request_with_no_tools_at_all():
    only = [big(DC + "read_file"), big(CD + "take_snapshot")]
    b = conv("fix the bug", tools=only)
    out, ctx, sink = run(b, ON)
    assert out is b and ctx.decision.blocked == ("would_empty",) and sink.events[0].action == "skip:blocked"


def test_the_size_gate_leaves_small_drops_alone_and_the_env_value_moves_it():
    small = conv("hi", tools=[tool("Bash"), big(DC + "read_file", chars=200)])
    assert td.decide(small, None, {}, td.load_servers()).reason == "below_min_drop"
    assert td.decide(small, None, {"CHEAPER_TOOL_DIET_MIN_DROP": "10"}, td.load_servers()).reason == "ok"
    assert td.decide(small, None, {"CHEAPER_TOOL_DIET_MIN_DROP": "junk"}, td.load_servers()).reason == "below_min_drop"


# ---------------------------------------------------------- the cache break a widening causes


def test_widened_is_true_only_on_the_request_where_new_evidence_keeps_a_dropped_family():
    s = td.load_servers()
    first = conv("fix the bug")
    second = conv("fix the bug", "now use chrome devtools on it")
    third = conv("fix the bug", "now use chrome devtools on it", "thanks, and again")
    assert td.decide(first, None, FREE, s).widened is False
    d2 = td.decide(second, None, FREE, s)
    assert d2.widened is True and d2.kept == ("chrome-devtools",)
    assert td.decide(third, None, FREE, s).widened is False, "the break happens once, not every turn"
    named_first = conv("use chrome devtools", "and more")
    assert td.decide(named_first, None, FREE, s).widened is False


def test_the_same_conversation_gets_the_same_drop_on_every_turn_so_the_prefix_is_stable():
    s = td.load_servers()
    drops = [td.decide(conv(*["fix the bug"] + ["more"] * k), None, FREE, s).drop for k in range(5)]
    assert len(set(drops)) == 1 and drops[0]


# ------------------------------------------------------------------------------- fail open


def test_a_hostile_body_never_raises_and_is_returned_unchanged():
    for b in [{"model": "m", "messages": [], "tools": [None, 5, "x", {"name": 7}, {"name": DC + "x"}]},
              {"model": "m", "messages": "nope", "tools": [big(DC + "a")]},
              {"model": "m", "messages": [None, 3, {"role": "user", "content": 9}], "tools": [big(DC + "a")]},
              {"model": 3, "messages": [], "tools": [big(DC + "a")]}, [], None, "x"]:
        out, _ctx = td.pre_forward(b, sink=lk.MemorySink(), env=SHADOW)
        assert out is b, "shadow never replaces the caller's body"


def test_a_fault_in_the_decision_leaves_the_body_alone_and_is_counted(monkeypatch):
    monkeypatch.setattr(td, "decide", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    b = conv("fix the bug")
    out, ctx, sink = run(b, ON)
    assert out is b and not ctx.applied and sink.events[0].action.startswith("skip:error")
    assert sink.events[0].detail["sums"] == {"errors": 1}


def test_a_sink_that_raises_cannot_break_the_request():
    class Boom:
        def record(self, ev):
            raise RuntimeError("sink down")

    out, ctx = td.pre_forward(conv("x"), sink=Boom(), env=ON)
    assert names(out) == ["Bash", "Read"]


def test_another_provider_is_untouched():
    b = conv("x")
    out, ctx = td.pre_forward(b, provider="openai", sink=lk.MemorySink(), env=ON)
    assert out is b and ctx is None


# ------------------------------------------------------------------------------ the accounting


def test_net_estimate_values_the_dropped_tokens_at_the_calls_own_cache_class():
    warm = td.net_estimate(1000, False, {"input_tokens": 5, "cache_read": 50000})
    assert warm == {"gross": 100, "loss": 0, "net": 100, "input_total": 50005}
    cold = td.net_estimate(1000, False, {"input_tokens": 5, "cache_read": 0, "cache_create_5m": 9000})
    assert cold["gross"] == 1250 and cold["net"] == 1250
    cold1h = td.net_estimate(1000, False, {"input_tokens": 5, "cache_read": 0, "cache_create_1h": 9000})
    assert cold1h["gross"] == 2000
    none = td.net_estimate(1000, False, {"input_tokens": 700, "cache_read": 0})
    assert none["gross"] == 700, "never more than the call's own input"


def test_a_widening_request_claims_no_saving_and_is_charged_the_cache_rewrite_it_caused():
    est = td.net_estimate(1000, True, {"input_tokens": 5, "cache_read": 0, "cache_create_5m": 40000})
    assert est["gross"] == 0 and est["loss"] == int(round(1.15 * 40000)) and est["net"] == -est["loss"]


def test_an_unreported_cache_split_is_unknown_never_a_guess():
    assert td.net_estimate(1000, False, {"input_tokens": 5}) is None
    assert td.net_estimate(1000, False, {"input_tokens": True, "cache_read": 3}) is None


class Rows:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


USAGE = {"status": 200, "usage_source": "body", "request_id": "r1", "input_tokens": 50,
         "output_tokens": 10, "cache_read": 30000, "cache_create_5m": 400, "cache_create_1h": 0}


@pytest.fixture(autouse=True)
def fresh_counters():
    ml.COUNTERS.reset()
    yield
    ml.COUNTERS.reset()


def seam(body, env, usage=USAGE):
    rows = Rows()
    out, h, done = ml.apply_more(body, {"x-api-key": "k"}, req_headers={}, session="s", model="m",
                                 record_event=rows, env=env)
    done(usage)
    return out, rows


def test_through_the_seam_on_writes_one_net_estimate_row_and_shadow_writes_none():
    out, rows = seam(conv("fix the bug"), ON)
    assert names(out) == ["Bash", "Read"] and len(rows.rows) == 1
    layer, kw = rows.rows[0]
    assert layer == "tool_diet" and kw["token_class"] == "in_tok" and kw["basis"] == ml.BASIS
    assert kw["tokens_avoided"] > 0 and kw["tokens_spent"] == 0
    snap = ml.COUNTERS.snapshot()
    assert snap["tool_diet.apply"] == 1 and snap["tool_diet.sum.applied_tokens_est"] >= 3000
    ml.COUNTERS.reset()
    out2, rows2 = seam(conv("fix the bug"), SHADOW)
    assert len(out2["tools"]) == 5 and rows2.rows == []
    snap2 = ml.COUNTERS.snapshot()
    assert snap2["tool_diet.shadow"] == 1 and snap2["tool_diet.sum.would_drop_tokens_est"] >= 3000
    assert snap2["tool_diet.sum.input_tokens_with_usage"] == 30450, "tool share is measured on the same requests"


def test_a_widening_request_through_the_seam_is_a_spent_row_not_a_negative_avoided_one():
    body = conv("fix the bug", "now use chrome devtools on it", tools=[
        tool("Bash"), big(DC + "read_file"), big(CD + "take_snapshot")])
    out, rows = seam(body, ON, {**USAGE, "cache_read": 0, "cache_create_5m": 40000})
    layer, kw = rows.rows[0]
    assert names(out) == ["Bash", CD + "take_snapshot"] and kw["tokens_avoided"] == 0 and kw["tokens_spent"] > 0
    assert ml.COUNTERS.snapshot()["tool_diet.sum.widened"] == 1


def test_with_no_switch_set_the_seam_only_watches():
    b, rows = conv("fix the bug"), Rows()
    out, h, done = ml.apply_more(b, {}, req_headers={}, session="s", model="m", record_event=rows, env={})
    done(USAGE)
    assert out is b and names(out) == names(conv("fix the bug")) and rows.rows == []
    snap = ml.COUNTERS.snapshot()
    assert snap["tool_diet.shadow"] == 1 and snap["tool_diet.sum.would_drop_tools"] == 3
    assert "tool_diet.apply" not in snap


@pytest.mark.parametrize("profile", [None, "speed", "balanced", "quality"])
def test_the_default_and_every_profile_send_every_tool_and_record_what_it_would_drop(profile, tmp_path, monkeypatch):
    """The real effective environment (stored choice and profile), not a hand-made one. The last two lines are the
    control: the same body IS trimmed once a person opts in, so the untouched result above is not vacuous."""
    import features as F
    monkeypatch.setenv(F.STORE_ENV, str(tmp_path / "features.json"))
    for k in list(os.environ):
        if k.startswith("CHEAPER_LAYER") or k == "CHEAPER_LAYERS_DISABLE":
            monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(F, "CACHE_TTL_S", 0.0)
    F._CACHE.update(path=None, at=0.0, overrides={}, error=None, profile=None, members={}, overlay={})
    if profile:
        assert F.apply_profile(profile)[:2] == (True, None)
    b, rows = conv("fix the bug"), Rows()
    sent = json.dumps(b["tools"], sort_keys=True)
    out, h, done = ml.apply_more(b, {}, req_headers={}, session="s", model="m", record_event=rows, env=None)
    done(USAGE)
    assert json.dumps(out["tools"], sort_keys=True) == sent and rows.rows == []
    snap = ml.COUNTERS.snapshot()
    assert snap["tool_diet.shadow"] == 1 and snap["tool_diet.sum.would_drop_tools"] == 3
    assert snap["tool_diet.sum.would_drop_tokens_est"] >= 3000
    assert F.set_state("tool_diet", "on") == (True, None)
    out2, h, done = ml.apply_more(conv("fix the bug"), {}, req_headers={}, session="s", model="m", record_event=rows, env=None)
    assert names(out2) == ["Bash", "Read"]


def test_switched_off_the_seam_is_the_shared_noop_even_for_a_request_full_of_family_tools():
    b = conv("fix the bug")
    out, h, done = ml.apply_more(b, {}, req_headers={}, session="s", model="m", record_event=Rows(),
                                 env={"CHEAPER_LAYER_TOOL_DIET": "off"})
    assert out is b and done is ml._noop and ml.COUNTERS.snapshot() == {}


@pytest.mark.parametrize("headers,env", [
    ({}, {"CHEAPER_LAYER_TOOL_DIET": "off"}), ({}, {"CHEAPER_LAYERS_DISABLE": "1"}),
    ({"x-cheaper-layers-off": "tool_diet"}, {}), ({"x-cheaper-layers-off": "all"}, {})])
def test_each_switch_leaves_a_request_full_of_family_tools_untouched(headers, env):
    b = conv("fix the bug")
    out, h, done = ml.apply_more(b, {}, req_headers=headers, session="s", model="m", record_event=Rows(), env=env)
    assert out is b and done is ml._noop and ml.COUNTERS.snapshot() == {}


@pytest.mark.parametrize("tools", [None, [], [tool("Bash")], ["junk"], "junk"])
@pytest.mark.parametrize("env", [{}, {"CHEAPER_LAYER_TOOL_DIET": "on"}])
def test_with_no_helper_tool_the_default_costs_one_look_and_changes_nothing(tools, env, monkeypatch):
    monkeypatch.setattr(td, "pre_forward", lambda *a, **k: (_ for _ in ()).throw(AssertionError("the layer ran")))
    b = conv("fix the bug", tools=[tool("Bash")])
    b["tools"] = tools
    rows = Rows()
    out, h, done = ml.apply_more(b, {}, req_headers={}, session="s", model="m", record_event=rows, env=env)
    done(USAGE)
    assert out is b and done is ml._noop and ml.COUNTERS.snapshot() == {} and rows.rows == []


def test_applies_is_true_only_for_a_registry_family_tool():
    assert td.applies(conv("x")) is True
    assert td.applies(conv("x", tools=[tool("Bash")])) is False
    assert td.applies(None) is False and td.applies({"tools": None}) is False


def test_in_shadow_a_request_with_tools_but_no_family_tool_counts_nothing_and_books_nothing():
    b = turns(2, tools=[tool("Bash")])
    out, rows = seam(b, SHADOW)
    assert out is b and rows.rows == []
    assert not [k for k in ml.COUNTERS.snapshot() if k.startswith("tool_diet.")]


def test_the_per_request_header_switches_the_layer_off_for_that_request_only():
    rows = Rows()
    out, h, done = ml.apply_more(conv("x"), {}, req_headers={"x-cheaper-layers-off": "tool_diet"},
                                 session="s", model="m", record_event=rows, env=ON)
    assert len(out["tools"]) == 5


# ------------------------------------------------------------------------------ the latency


def test_the_decision_on_a_big_request_is_far_inside_the_two_hundred_ms_budget():
    tools = [tool(f"Tool{i}") for i in range(150)] + [big(DC + f"t{i}") for i in range(30)]
    b = conv("fix the bug", tools=tools)
    for i in range(300):
        b["messages"] += [{"role": "assistant", "content": [blk("a" * 400)]},
                          {"role": "user", "content": [blk("u" * 400)]}]
    times = []
    for _ in range(30):
        with lk.timed() as t:
            td.decide(b, None, FREE, td.load_servers())
        times.append(t.ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS / 4, lk.p95(times)


def test_a_history_the_layer_could_not_read_stands_on_down_never_reads_as_no_evidence(monkeypatch):
    monkeypatch.setattr(td, "MAX_BLOCKS", 10)
    b = conv(*["fix the bug"] * 30)               # more blocks than the work bound allows to be read
    d = td.decide(b, None, FREE, td.load_servers())
    assert d.reason == "ok" and "history_truncated" in d.blocked
    assert "thinking_history" in d.blocked, "an unread history is treated as holding thinking"
    out, ctx, sink = run(b, ON)
    assert out is b and not ctx.applied and sink.events[0].action == "skip:blocked"
    assert sink.events[0].detail["sums"]["blocked.history_truncated"] == 1


def test_a_deeply_nested_history_is_reported_as_truncated():
    inner = {"type": "tool_reference", "tool_name": CD + "take_snapshot"}
    for _ in range(8):
        inner = {"type": "tool_result", "content": [inner]}
    b = conv("x")
    b["messages"] = [{"role": "user", "content": [blk("go")]}, {"role": "user", "content": [inner]}]
    d = td.decide(b, None, FREE, td.load_servers())
    assert "history_truncated" in d.blocked, "the reference past the depth bound was not seen, and that is said"


def test_user_text_longer_than_the_scan_bound_is_reported_as_truncated(monkeypatch):
    monkeypatch.setattr(td, "MAX_TEXT_CHARS", 100)
    b = conv("a" * 80, "b" * 80, "use chrome devtools please")      # the mention sits past the bound
    assert td.human_text(b["messages"])[1] is True
    assert "history_truncated" in td.decide(b, None, FREE, td.load_servers()).blocked
    assert td.human_text(conv("short")["messages"])[1] is False


def test_a_ledger_writer_that_raises_is_counted_and_never_reaches_the_request():
    def boom(layer, **kw):
        raise RuntimeError("ledger down")

    out, h, done = ml.apply_more(conv("fix the bug"), {}, req_headers={}, session="s", model="m",
                                 record_event=boom, env=ON)
    assert names(out) == ["Bash", "Read"]
    done(USAGE)
    snap = ml.COUNTERS.snapshot()
    assert snap["tool_diet.sum.record_errors"] == 1 and "tool_diet.sum.recorded" not in snap


def test_a_failed_or_unreported_call_books_no_row():
    for usage in ({**USAGE, "status": 500}, {**USAGE, "usage_source": "estimate"}):
        out, rows = seam(conv("fix the bug"), ON, usage)
        assert names(out) == ["Bash", "Read"] and rows.rows == [], usage


def test_post_usage_books_exactly_the_hand_computed_net_and_names_its_basis():
    # 3 dropped tools: 2 x big(DC) + 1 x big(CD). The call read 30,000 cached tokens, so the gross is
    # 0.1 x the dropped tokens (all fit inside the cached read) and nothing was widened: net = gross.
    rows = Rows()
    _out, ctx, _sink = run(conv("fix the bug"), ON)
    td.post_usage(ctx, {k: USAGE[k] for k in ("input_tokens", "output_tokens", "cache_read",
                                              "cache_create_5m", "cache_create_1h")},
                  record_event=rows, model="m", request_id="r9")
    want = int(round(0.1 * ctx.decision.drop_tokens_est))
    assert ctx.decision.drop_tokens_est == sum(td.est_tokens_of(t) for t in conv("x")["tools"][2:])
    assert rows.rows == [("tool_diet", {"tokens_avoided": want, "tokens_spent": 0, "model": "m",
                                        "token_class": "in_tok", "request_id": "r9", "session": "",
                                        "basis": "net_cache_estimate",
                                        "detail": {"gross": want, "loss": 0, "widened": False,
                                                   "dropped": ["chrome-devtools", "desktop-commander-plugin"],
                                                   "drop_tokens_est": ctx.decision.drop_tokens_est}})]
    rows2 = Rows()
    _o, sctx, _s = run(conv("fix the bug"), SHADOW)
    td.post_usage(sctx, USAGE, record_event=rows2, model="m", request_id="r9")
    assert rows2.rows == [], "shadow never books"


def test_the_registry_file_reads_the_same_through_python_and_through_the_cli():
    """The two halves share ONE file. Feed the real file through `load_servers` (Python) and through
    `loadRegistry` (cli/src/tool_diet.js, Node) and require the same server ids, in the same order."""
    import shutil
    import subprocess

    node = shutil.which("node")
    assert node, "node is required: the CLI half of this layer is JavaScript"
    js = os.path.normpath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "src", "tool_diet.js"))
    script = ("const t=require(process.argv[1]);const r=t.loadRegistry(process.argv[2]);"
              "process.stdout.write(JSON.stringify({error:r.error,ids:r.servers.map(s=>s.id),"
              "keys:r.servers.map(s=>s.claudeCode&&s.claudeCode.key),kinds:r.servers.map(s=>s.claudeCode&&s.claudeCode.kind)}))")
    got = json.loads(subprocess.run([node, "-e", script, js, td.REGISTRY_FILE], capture_output=True,
                                    text=True, timeout=30, check=True).stdout)
    py_ids = [s.id for s in td.load_servers(td.REGISTRY_FILE)]
    assert got["error"] is None and got["ids"] == py_ids == [
        "chrome-devtools", "desktop-commander-plugin", "desktop-commander-extension"]
    raw = json.load(open(td.REGISTRY_FILE, encoding="utf-8"))
    assert got["keys"] == [s["claude_code"]["key"] for s in raw["servers"]]
    assert got["kinds"] == ["enabledPlugins", "app-managed", "app-managed"], "only one is a settings switch"


def test_the_diet_and_the_sibling_subset_observer_run_together_and_keep_their_own_counters():
    env = {**ON, "CHEAPER_LAYER_TOOL_SUBSET": "shadow"}
    out, rows = seam(conv("fix the bug"), env)
    assert names(out) == ["Bash", "Read"], "the diet edited the request"
    snap = ml.COUNTERS.snapshot()
    assert snap["tool_diet.apply"] == 1
    assert any(k.startswith("tool_subset.") for k in snap), "the observer counted the same request"
    assert [layer for layer, _kw in rows.rows] == ["tool_diet"], "the observer writes no ledger row"


def test_a_fault_in_the_cache_stage_keeps_the_diets_edit(monkeypatch):
    import cache_prefix as cp

    monkeypatch.setattr(cp, "run_cache_layers", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("cache down")))
    env = {**ON, "CHEAPER_LAYER_HOIST": "on"}
    out, rows = seam(conv("fix the bug"), env)
    assert names(out) == ["Bash", "Read"], "the diet's edit must survive a failure in the later stage"
    assert ml.COUNTERS.snapshot()["more.error"] == 1
