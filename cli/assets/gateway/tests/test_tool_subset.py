"""Tests for the tool-schema subsetting layer (`tool_subset.py`), which is SHADOW-ONLY.

The layer decides which tools it WOULD keep and what that would be worth net of the cache break a
change of the set causes. It never changes a request, so the first group below proves that: the
body that goes in is the body that comes out, in every mode and for every kind of garbage.

World used throughout: eleven custom tools in a fixed client order. Six are in the static always-on
list (Bash Read Edit Write Grep Glob). The first user message "please fix the failing notebook
cell" overlaps only NotebookEdit, so the base is {NotebookEdit}, the kept set is the six plus
NotebookEdit, and WebFetch WebSearch Agent deploy_service are what would be dropped. Each tool is
padded so a dropped tool is about 400 estimated tokens (1,600 characters at 4 per token).
"""

from __future__ import annotations

import copy
import json
import time

import pytest

import layer_kit as lk
import tool_subset as ts


@pytest.fixture(autouse=True)
def _layer_is_known(monkeypatch):
    """`layer_mode` answers 'off' for a name not in `layer_kit.LAYERS`; the wiring change adds it."""
    if ts.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + (ts.LAYER,))


ENV = {"CHEAPER_LAYER_TOOL_SUBSET": "shadow", "CHEAPER_TOOL_SUBSET_MIN_DROP": "0"}
NB = "please fix the failing notebook cell"
PAD = "lorem ipsum dolor sit amet " * 56          # about 1,500 characters


def tool(name, purpose, **extra):
    return {"name": name, "description": (purpose + " " * 240)[:240] + PAD,
            "input_schema": {"type": "object", "properties": {}}, **extra}


def world():
    return [tool("Bash", "Run shell commands."), tool("Read", "Read a file."),
            tool("Edit", "Edit a file."), tool("Write", "Write a file."),
            tool("Grep", "Grep a pattern."), tool("Glob", "Glob paths."),
            tool("WebFetch", "Fetch a URL."), tool("WebSearch", "Search the web."),
            tool("NotebookEdit", "Edit Jupyter notebook cells."),
            tool("Agent", "Launch a subagent."), tool("deploy_service", "Deploy a service.")]


def body(first=NB, more=(), tools=None, **kw):
    msgs = [{"role": "user", "content": first}] + list(more)
    return {"model": "claude-sonnet-5-5", "max_tokens": 1024, "messages": msgs,
            "tools": world() if tools is None else tools, **kw}


def used(name, tid="t1"):
    return [{"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": name,
                                               "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid,
                                          "content": "ok"}]}]


def run(b, *, session="s1", reg=None, headers=None, env=None, now=1000.0, provider="anthropic"):
    reg = ts.Registry() if reg is None else reg
    sink = lk.MemorySink()
    out, ctx = ts.pre_forward(b, provider=provider, headers=headers, session=session, sink=sink,
                              env=ENV if env is None else env, now=now, registry=reg)
    return out, ctx, sink, reg


def folded(sink):
    store = {}

    def bump(name, n=1):
        store[name] = store.get(name, 0) + n
    for ev in sink.events:
        ts.count(ev, bump)
    return store


# --------------------------------------------------------------------------------------
# it never changes a request, and it never raises
# --------------------------------------------------------------------------------------

@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_the_callers_own_body_comes_back_untouched(mode):
    b = body()
    before = copy.deepcopy(b)
    out, ctx, _s, _r = run(b, env={**ENV, "CHEAPER_LAYER_TOOL_SUBSET": mode})
    assert out is b
    assert b == before
    assert ctx.decision.reason == "ok"
    assert ctx.decision.dropped          # it WOULD have dropped something; it did not


def test_on_is_treated_as_shadow_and_says_so():
    _o, ctx, sink, _r = run(body(), env={**ENV, "CHEAPER_LAYER_TOOL_SUBSET": "on"})
    ev = sink.events[0]
    assert ev.applied is False and ev.action == "shadow"
    assert ev.detail["counters"]["on_ignored"] == 1 and ev.detail["on_requested"] is True


def test_off_is_the_default_and_does_no_work():
    b = body()
    out, ctx, sink, reg = run(b, env={})
    assert out is b and ctx is None
    assert sink.events == [] and len(reg) == 0


def test_the_kill_switches_turn_it_off():
    for env, headers in (({**ENV, "CHEAPER_LAYERS_DISABLE": "1"}, None),
                         (ENV, {"x-cheaper-layers-off": "tool_subset"}),
                         (ENV, {"x-cheaper-layers-off": "all"})):
        out, ctx, sink, reg = run(body(), env=env, headers=headers)
        assert ctx is None and sink.events == [] and len(reg) == 0


GARBAGE = [None, 5, "x", [], {}, {"model": "m"}, {"model": "m", "messages": "x"},
           {"model": "m", "messages": [], "tools": "x"},
           {"model": "m", "messages": [], "tools": []},
           {"model": "m", "messages": [None, 5, {"role": "user", "content": 5}],
            "tools": [None, 5, "x", {"name": 5}, {"name": ""}, {}, {"name": "a" * 500}]},
           {"model": "m", "messages": [{"role": "user", "content": [None, {"type": "tool_use"},
                                                                     {"type": "tool_reference"}]}],
            "tools": [{"name": "A"}], "tool_choice": ["not", "a", "dict"]},
           {"model": "m", "messages": [{"role": "user", "content": "hi"}],
            "tools": [{"name": "A", "input_schema": {1, 2}}], "tool_choice": {"type": "tool"}}]


@pytest.mark.parametrize("b", GARBAGE)
def test_a_malformed_body_never_raises_and_comes_back_as_it_was(b):
    out, ctx, sink, _r = run(b, session="s1")
    assert out is b
    assert all(e.applied is False for e in sink.events)


def test_a_fault_inside_the_decision_is_counted_and_the_body_is_untouched(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(ts, "decide", boom)
    b = body()
    out, ctx, sink, _r = run(b)
    assert out is b and ctx.decision.reason == "error:RuntimeError"
    assert sink.events[0].action == "skip:error:RuntimeError"


def test_a_non_anthropic_provider_is_skipped():
    _o, ctx, sink, _r = run(body(), provider="openai")
    assert ctx.decision.reason == "provider"


def test_without_a_session_nothing_is_decided_or_remembered():
    _o, ctx, sink, reg = run(body(), session="")
    assert ctx.decision.reason == "no_session" and ctx.decision.dropped == ()
    assert len(reg) == 0
    assert sink.events[0].action == "skip:no_session"


# --------------------------------------------------------------------------------------
# who can be dropped at all
# --------------------------------------------------------------------------------------

def test_only_plain_custom_tools_are_candidates():
    assert ts.is_candidate(tool("A", "x"))
    assert ts.is_candidate(tool("A", "x", type="custom"))
    assert not ts.is_candidate({"type": "web_search_20250305", "name": "web_search"})
    assert not ts.is_candidate({"type": "mcp_toolset", "mcp_server_name": "m"})
    assert not ts.is_candidate({"type": "computer_toolset_20260801", "name": "computer"})
    assert not ts.is_candidate(tool("A", "x", defer_loading=True))
    assert not ts.is_candidate(tool("A", "x", cache_control={"type": "ephemeral"}))
    assert not ts.is_candidate({"description": "no name"})
    assert not ts.is_candidate({"name": ""}) and not ts.is_candidate("A") and not ts.is_candidate(None)


def test_a_provider_tool_and_the_breakpoint_tool_are_never_dropped():
    tools = world() + [{"type": "web_search_20250305", "name": "web_search"},
                       tool("Last", "Fetch a URL.", cache_control={"type": "ephemeral"})]
    _o, ctx, _s, _r = run(body(tools=tools))
    d = ctx.decision
    assert d.reason == "ok"
    assert "web_search" not in d.dropped and "Last" not in d.dropped
    assert d.n_tools == 13 and d.n_candidates == 11


def test_a_client_that_already_defers_is_left_alone():
    for extra in (tool("Late", "x", defer_loading=True),
                  {"type": "tool_search_tool_regex_20251119", "name": "tool_search_tool_regex"}):
        _o, ctx, sink, _r = run(body(tools=world() + [extra]))
        assert ctx.decision.reason == "client_defers" and ctx.decision.dropped == ()
    assert sink.events[0].detail["counters"]["search_tool_requests"] == 1


# --------------------------------------------------------------------------------------
# the keep-set: what is never dropped
# --------------------------------------------------------------------------------------

def test_the_first_turn_keeps_the_scored_tool_and_the_always_on_six():
    _o, ctx, _s, _r = run(body())
    d = ctx.decision
    assert set(d.kept) == {"Bash", "Read", "Edit", "Write", "Grep", "Glob", "NotebookEdit"}
    assert set(d.dropped) == {"WebFetch", "WebSearch", "Agent", "deploy_service"}


def test_a_tool_used_in_history_is_never_dropped():
    first = run(body())
    assert "deploy_service" in first[1].decision.dropped
    _o, ctx, _s, _r = run(body(more=used("deploy_service")), reg=first[3])
    assert "deploy_service" in ctx.decision.kept
    assert "deploy_service" not in ctx.decision.dropped


def test_a_tool_used_two_turns_ago_is_still_kept():
    more = used("Agent", "a") + used("WebFetch", "b")
    _o, ctx, _s, _r = run(body(more=more))
    assert {"Agent", "WebFetch"} <= set(ctx.decision.kept)


def test_a_tool_named_by_a_tool_reference_is_kept():
    more = [{"role": "assistant", "content": [{"type": "text", "text": "searching"}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "x", "content": [
                {"type": "tool_reference", "tool_name": "WebSearch"}]}]}]
    _o, ctx, _s, _r = run(body(more=more))
    assert "WebSearch" in ctx.decision.kept and "WebSearch" not in ctx.decision.dropped


def test_the_tool_named_in_tool_choice_is_kept():
    _o, ctx, _s, _r = run(body(tool_choice={"type": "tool", "name": "deploy_service"}))
    assert "deploy_service" in ctx.decision.kept
    for tc in ({"type": "any"}, {"type": "auto"}, {"type": "none"}, "auto", None):
        _o, ctx2, _s, _r = run(body(tool_choice=tc))
        assert "deploy_service" not in ctx2.decision.kept


def test_tools_in_the_always_header_are_kept():
    _o, ctx, _s, _r = run(body(), headers={"x-cheaper-always-tools": "Agent, WebFetch ,,"})
    assert {"Agent", "WebFetch"} <= set(ctx.decision.kept)
    assert "WebSearch" in ctx.decision.dropped


def test_the_always_header_is_bounded():
    many = ",".join("t%d" % i for i in range(500))
    assert len(ts.always_header({"x-cheaper-always-tools": many})) == ts.MAX_ALWAYS_NAMES
    assert ts.always_header({"x-cheaper-always-tools": "x" * 500}) == set()
    assert ts.always_header(None) == set()


def test_the_static_always_on_tools_are_kept_even_with_no_overlap():
    rel = (frozenset({"deploy_service"}), {})
    out = ts.pre_forward(body(NB), session="s1", env=ENV, registry=ts.Registry(),
                         sink=lk.MemorySink(), now=1.0, relevance=rel)
    assert "deploy_service" in out[1].decision.kept


def test_kept_tools_stay_in_the_clients_own_order_not_score_order():
    tools = [tool("Zeta", "notebook"), tool("Alpha", "notebook cell notebook cell"),
             tool("Bash", "x")] + [tool("pad%d" % i, "nothing") for i in range(8)]
    _o, ctx, _s, _r = run(body(tools=tools))
    kept = ctx.decision.kept
    assert kept.index("Zeta") < kept.index("Alpha") < kept.index("Bash")


# --------------------------------------------------------------------------------------
# the scorer
# --------------------------------------------------------------------------------------

def test_the_name_the_description_and_the_map_each_add_to_the_score():
    rw = frozenset(ts._words("notebook cell"))
    kw = {"notebookedit": frozenset({"notebook", "cell"})}
    t = tool("NotebookEdit", "Edit Jupyter notebook cells.")
    # name word notebook x3, description word notebook x1, map notebook and cell x4 each
    assert ts.score_tool(rw, t, kw) == 3 + 1 + 8
    assert ts.score_tool(rw, t, {}) == 3 + 1
    assert ts.score_tool(frozenset({"zzz"}), t, kw) == 0


def test_camel_case_and_underscores_split_into_words():
    assert ts._words("NotebookEdit deploy_service") == ["notebook", "edit", "deploy", "service"]


def test_the_top_k_by_score_wins_and_ties_go_to_the_clients_order():
    tools = [tool("aa", "x"), tool("bb", "match"), tool("cc", "match"), tool("dd", "other")]
    assert ts.derive_base(tools, "match", 2, {}) == {"bb", "cc"}
    assert ts.derive_base(tools, "match", 1, {}) == {"bb"}
    # a heavier hit outranks an earlier tool
    kw = {"dd": frozenset({"match"})}
    assert ts.derive_base(tools, "match", 1, kw) == {"dd"}


def test_no_overlap_is_no_basis_and_nothing_is_dropped():
    _o, ctx, sink, _r = run(body("zzz qqq"))
    assert ctx.decision.reason == "no_signal" and ctx.decision.dropped == ()
    assert sink.events[0].action == "skip:no_signal"


def test_the_always_on_tools_do_not_use_up_the_k_slots():
    kw = {"bash": frozenset({"notebook"}), "notebookedit": frozenset({"notebook"})}
    tools = [tool("Bash", "x"), tool("NotebookEdit", "y")]
    assert ts.derive_base(tools, "notebook", 1, kw, frozenset({"bash"})) == {"NotebookEdit"}


def test_k_is_clamped_to_its_range():
    for raw, want in (("0", ts.K_MIN), ("-3", ts.K_MIN), ("99", ts.K_MAX), ("x", ts.DEFAULT_K),
                      ("5", 5)):
        assert ts._int_env({"CHEAPER_TOOL_SUBSET_K": raw}, ts.ENV_K, ts.DEFAULT_K,
                           ts.K_MIN, ts.K_MAX) == want


def test_a_drop_below_the_minimum_is_not_worth_a_change():
    small = [{"name": "Bash", "description": "x", "input_schema": {"type": "object"}},
             {"name": "NotebookEdit", "description": "notebook cell", "input_schema": {}},
             {"name": "tiny", "description": "d", "input_schema": {"type": "object"}}]
    env = {**ENV, "CHEAPER_TOOL_SUBSET_MIN_DROP": "1000"}
    _o, ctx, _s, _r = run(body(tools=small), env=env)
    assert ctx.decision.reason == "below_min_drop"


def test_the_default_minimum_lets_a_real_drop_through():
    _o, ctx, _s, _r = run(body(), env={"CHEAPER_LAYER_TOOL_SUBSET": "shadow"})
    assert ctx.decision.reason == "ok"
    assert ctx.decision.drop_tokens_est >= ts.DEFAULT_MIN_DROP_TOKENS


# --------------------------------------------------------------------------------------
# sticky: the same input gives the same set on every turn
# --------------------------------------------------------------------------------------

def test_the_set_is_identical_on_the_next_turn_whatever_the_new_text_says():
    r1 = run(body())
    more = used("NotebookEdit") + [{"role": "assistant", "content": "done"},
                                   {"role": "user", "content": "now deploy the service"}]
    # the later user text names deploy_service, which must NOT change the sticky base
    r2 = run(body(more=more), reg=r1[3])
    assert r2[1].decision.keep_digest == r1[1].decision.keep_digest
    assert r2[1].decision.changed is False and r2[1].decision.miss_reasons == ()
    assert "deploy_service" in r2[1].decision.dropped


def test_the_same_set_is_rederived_after_a_restart():
    r1 = run(body())
    r2 = run(body(), reg=ts.Registry())                      # the registry was lost
    assert r2[1].decision.kept == r1[1].decision.kept
    assert r2[1].decision.keep_digest == r1[1].decision.keep_digest


def test_the_base_does_not_follow_the_latest_text_even_with_no_registry_entry():
    """Without the registry's pin only the derivation keeps the set stable: it must read the FIRST
    user message, so a later message that names another tool cannot move the base."""
    r1 = run(body())
    more = used("NotebookEdit") + [{"role": "assistant", "content": "done"},
                                   {"role": "user", "content": "now deploy the service"}]
    r2 = run(body(more=more), reg=ts.Registry())          # a fresh registry: nothing to replay
    assert r2[1].decision.keep_digest == r1[1].decision.keep_digest
    assert "deploy_service" in r2[1].decision.dropped


def test_no_registry_entry_with_a_non_empty_history_still_keeps_what_was_used():
    b2 = body(more=used("deploy_service") + [{"role": "assistant", "content": "ok"},
                                              {"role": "user", "content": "go on"}])
    _o, ctx, _s, _r = run(b2)                                # fresh registry, no previous turn
    d = ctx.decision
    assert "deploy_service" in d.kept and "NotebookEdit" in d.kept
    assert d.changed is False                                # nothing to compare with
    assert d.miss_reasons == ("history_use",)                # first sight of a needed non-base tool


def test_a_compacted_conversation_keeps_the_pinned_base():
    r1 = run(body())
    compacted = body("summary of the earlier work: the user asked about fetching a url")
    r2 = run(compacted, reg=r1[3])
    assert r2[1].decision.keep_digest == r1[1].decision.keep_digest
    # with no registry entry the same compacted text would pick another base
    r3 = run(compacted, reg=ts.Registry())
    assert r3[1].decision.keep_digest != r1[1].decision.keep_digest


def test_sub_agent_calls_in_one_session_do_not_look_like_a_changing_tool_set():
    reg = ts.Registry()
    main = run(body(), reg=reg)
    sub = run(body(tools=world()[:7]), reg=reg)              # another tools array, same session
    back = run(body(), reg=reg)
    assert main[1].decision.new_digest is True and sub[1].decision.new_digest is True
    assert back[1].decision.new_digest is False
    assert len(reg) == 2                                     # one entry per (session, digest)
    assert back[1].decision.changed is False


def test_the_digest_ignores_the_breakpoint_and_sees_a_changed_definition():
    a, b, c = world(), world(), world()
    b[-1]["cache_control"] = {"type": "ephemeral"}
    c[0]["description"] += " edited"
    assert ts.tools_digest(a) == ts.tools_digest(b)
    assert ts.tools_digest(a) != ts.tools_digest(c)


# --------------------------------------------------------------------------------------
# misses and changes are counted apart
# --------------------------------------------------------------------------------------

def test_a_needed_tool_outside_the_base_is_a_miss_and_a_change():
    r1 = run(body())
    r2 = run(body(more=used("deploy_service")), reg=r1[3])
    d = r2[1].decision
    assert d.changed is True and d.miss_reasons == ("history_use",)
    c = folded(r2[2])
    assert c["tool_subset.changed"] == 1 and c["tool_subset.miss"] == 1
    assert c["tool_subset.miss.history_use"] == 1


def test_a_change_that_is_not_a_miss_is_not_counted_as_one():
    r1 = run(body())
    r2 = run(body(), reg=r1[3], headers={"x-cheaper-always-tools": "Agent"})
    assert r2[1].decision.changed is True and r2[1].decision.miss_reasons == ()
    c = folded(r2[2])
    assert c["tool_subset.changed"] == 1 and "tool_subset.miss" not in c


def test_a_forced_tool_outside_the_base_is_a_tool_choice_miss():
    r1 = run(body())
    r2 = run(body(tool_choice={"type": "tool", "name": "WebFetch"}), reg=r1[3])
    assert r2[1].decision.miss_reasons == ("tool_choice",)


def test_the_same_need_is_counted_once_not_on_every_later_turn():
    r1 = run(body())
    r2 = run(body(more=used("deploy_service")), reg=r1[3])
    r3 = run(body(more=used("deploy_service") + used("deploy_service", "t2")), reg=r2[3])
    assert r2[1].decision.miss_reasons == ("history_use",)
    assert r3[1].decision.miss_reasons == () and r3[1].decision.changed is False


# --------------------------------------------------------------------------------------
# the accounting: net of the cache break
# --------------------------------------------------------------------------------------

USAGE = {"input_tokens": 100, "cache_read": 10000, "cache_create_5m": 0, "cache_create_1h": 0}


def test_a_warm_unchanged_turn_saves_the_dropped_tokens_at_the_read_rate():
    est = ts.net_estimate(4000, False, USAGE)
    assert est == {"gross": 400, "loss": 0, "net": 400, "input_total": 10100}


def test_the_turn_the_set_changes_is_charged_the_write_premium_and_claims_no_saving():
    est = ts.net_estimate(4000, True, USAGE)
    assert est["gross"] == 0 and est["loss"] == 11500 and est["net"] == -11500
    # a 1-hour cache writes at 2x: the break costs (2.0 - 0.1) x 10,000
    est1h = ts.net_estimate(4000, True, {**USAGE, "cache_create_1h": 500})
    assert est1h["loss"] == 19000


def test_a_cold_turn_values_the_dropped_tokens_at_the_write_rate():
    cold = {"cache_read": 0, "cache_create_5m": 8000, "cache_create_1h": 0, "input_tokens": 50}
    assert ts.net_estimate(4000, False, cold)["gross"] == 5000
    cold1h = {"cache_read": 0, "cache_create_5m": 0, "cache_create_1h": 8000, "input_tokens": 50}
    assert ts.net_estimate(4000, False, cold1h)["gross"] == 8000


def test_a_turn_with_no_cache_values_them_as_fresh_input_capped_by_the_call():
    assert ts.net_estimate(4000, False, {"cache_read": 0, "input_tokens": 3000})["gross"] == 3000


@pytest.mark.parametrize("usage", [{}, {"input_tokens": 5}, {"cache_read": 5},
                                    {"cache_read": True, "input_tokens": 5},
                                    {"cache_read": -1, "input_tokens": 5},
                                    {"cache_read": "9", "input_tokens": 5}])
def test_an_unreported_or_malformed_usage_is_unknown_not_zero(usage):
    assert ts.net_estimate(4000, False, usage) is None


def test_post_usage_charges_the_changed_turn_in_the_counters():
    r1 = run(body())
    ts.post_usage(r1[1], USAGE, sink=r1[2])
    c1 = folded(r1[2])
    assert c1["tool_subset.shadow_gross_est_sum"] == ts.net_estimate(
        r1[1].decision.drop_tokens_est, False, USAGE)["gross"]
    assert "tool_subset.shadow_breaks" not in c1
    r2 = run(body(more=used("deploy_service")), reg=r1[3])
    ts.post_usage(r2[1], USAGE, sink=r2[2])
    c2 = folded(r2[2])
    assert c2["tool_subset.shadow_breaks"] == 1
    assert c2["tool_subset.shadow_loss_est_sum"] == 11500
    assert c2["tool_subset.shadow_net_neg_est_sum"] == 11500
    assert "tool_subset.shadow_gross_est_sum" not in c2      # a break claims no saving


FLOOR = {**ENV, "CHEAPER_TOOL_SUBSET_MIN_DROP": "1500"}


def test_a_drop_that_falls_below_the_floor_after_acting_is_a_break_and_is_charged():
    """Turn 1 would drop four tools (above the floor); turn 2's history needs two of them, so the
    drop is under the floor and the layer would send the client's full set: the tool block changes."""
    r1 = run(body(), env=FLOOR)
    assert r1[1].decision.reason == "ok" and r1[1].decision.changed is False
    more = used("Agent", "a") + used("WebFetch", "b")
    r2 = run(body(more=more), reg=r1[3], env=FLOOR)
    assert r2[1].decision.reason == "below_min_drop" and r2[1].decision.changed is True
    ts.post_usage(r2[1], USAGE, sink=r2[2])
    c = folded(r2[2])
    assert c["tool_subset.shadow_breaks"] == 1 and c["tool_subset.shadow_loss_est_sum"] == 11500
    assert "tool_subset.shadow_gross_est_sum" not in c


def test_two_turns_that_both_send_the_full_set_are_not_a_break():
    r1 = run(body("zzz qqq"), env=FLOOR)                 # no basis: the full set both times
    r2 = run(body("zzz qqq", more=used("Agent")), reg=r1[3], env=FLOOR)
    assert r1[1].decision.reason == r2[1].decision.reason == "no_signal"
    assert r2[1].decision.changed is False
    ts.post_usage(r2[1], USAGE, sink=r2[2])
    assert "tool_subset.shadow_breaks" not in folded(r2[2])


def test_a_subset_that_starts_mid_conversation_is_a_break():
    """The full set was sent while the drop was under the floor; once it clears the floor the tool
    block would change, which is a break too."""
    more = used("Agent", "a") + used("WebFetch", "b")
    r1 = run(body(more=more), env=FLOOR)                 # two droppable tools: below the floor
    assert r1[1].decision.reason == "below_min_drop"
    r2 = run(body(more=more), reg=r1[3], env={**ENV, "CHEAPER_TOOL_SUBSET_MIN_DROP": "0"})
    assert r2[1].decision.reason == "ok" and r2[1].decision.changed is True


def test_the_measured_share_is_taken_over_the_same_requests():
    r1 = run(body())
    ts.post_usage(r1[1], USAGE, sink=r1[2])
    ts.post_usage(r1[1], {"input_tokens": 5}, sink=r1[2])     # no cache split: not in the ratio
    c = folded(r1[2])
    assert c["tool_subset.input_tokens_with_usage_sum"] == 10100
    assert c["tool_subset.tools_tokens_est_with_usage_sum"] == r1[1].decision.tools_tokens_est
    assert c["tool_subset.usage_requests"] == 1


def test_no_context_or_bad_usage_records_nothing_and_does_not_raise():
    sink = lk.MemorySink()
    ts.post_usage(None, USAGE, sink=sink)
    r = run(body())
    ts.post_usage(r[1], None, sink=sink)
    ts.post_usage(r[1], "not a mapping", sink=sink)
    assert sink.events == []


def test_a_skipped_request_with_tools_still_feeds_the_measurement():
    r = run(body(tools=world() + [tool("Late", "x", defer_loading=True)]))
    c = folded(r[2])
    assert c["tool_subset.requests"] == 1 and c["tool_subset.deferred_sum"] == 1
    ts.post_usage(r[1], USAGE, sink=r[2])
    c = folded(r[2])
    assert c["tool_subset.usage_requests"] == 1
    assert "tool_subset.shadow_gross_est_sum" not in c


def test_the_estimate_names_its_basis_and_is_never_a_saving_row():
    r = run(body())
    ts.post_usage(r[1], USAGE, sink=r[2])
    ev = [e for e in r[2].events if e.action == "observe"][0]
    assert ev.est_basis == ts.EST_BASIS and ev.est_tokens_avoided is None and ev.applied is False


# --------------------------------------------------------------------------------------
# privacy, the data file, and the clock
# --------------------------------------------------------------------------------------

def test_no_tool_name_and_no_prompt_text_reaches_an_event():
    secret = "zebra-quokka-prompt"
    r = run(body(first=NB + " " + secret, more=used("deploy_service")))
    ts.post_usage(r[1], USAGE, sink=r[2])
    text = json.dumps([e.to_dict() for e in r[2].events])
    for needle in (secret, "NotebookEdit", "deploy_service", "WebFetch", "notebook"):
        assert needle not in text


def test_the_shipped_relevance_file_loads_and_lists_the_always_on_tools():
    always, kws = ts.load_relevance()
    assert {"bash", "read", "edit"} <= always
    assert "notebookedit" in kws and "notebook" in kws["notebookedit"]


def test_a_missing_or_corrupt_relevance_file_gives_no_data_not_an_error(tmp_path):
    assert ts.load_relevance(str(tmp_path / "nope.json")) == (frozenset(), {})
    bad = tmp_path / "bad.json"
    bad.write_text("{not json")
    assert ts.load_relevance(str(bad)) == (frozenset(), {})
    odd = tmp_path / "odd.json"
    odd.write_text(json.dumps({"always": "bash", "keywords": {"A": "x", "B": [1, "z"]}}))
    assert ts.load_relevance(str(odd)) == (frozenset(), {"b": frozenset({"z"})})


def test_the_relevance_file_is_reread_when_it_changes(tmp_path):
    p = tmp_path / "rel.json"
    p.write_text(json.dumps({"always": ["a"], "keywords": {}}))
    assert ts.load_relevance(str(p))[0] == {"a"}
    time.sleep(0.01)
    p.write_text(json.dumps({"always": ["b"], "keywords": {}}))
    assert ts.load_relevance(str(p))[0] == {"b"}


def test_a_large_request_is_decided_well_inside_the_latency_budget():
    tools = [tool("t%d" % i, "purpose %d" % i) for i in range(150)]
    b = body(tools=tools, more=used("t7") * 40)
    times = []
    for _ in range(20):
        t0 = time.perf_counter()
        run(b)
        times.append((time.perf_counter() - t0) * 1000.0)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS
