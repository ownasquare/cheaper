"""template_select: what a request looks like on the way through `begin().head()` and `.tail()`."""

import copy

import layer_kit as lk
import pytest
import template_select as ts
from layer_fixtures import blk, tool
from template_select_fixtures import (CLS, HEAD_MEDIUM, HEAD_SHA, HEAD_TEXT, cell, feed, make, trial)

M = "claude-sonnet-5-5"
KEY = "CHEAPER_LAYER_TEMPLATE_SELECT"
ON, SHADOW = {KEY: "on"}, {KEY: "shadow"}
FIRST = "Explain how a B-tree splits a node."
HINT = "Keep your answer concise: aim for no more than about 800 tokens."
VARIANT = "Be concise: about 800 tokens."
DESC = "Look something up. " * 40
TOOL_SHA = ts.sha256_text(DESC)
TOOL_ID = f"tool:lookup:{TOOL_SHA[:16]}"
TOOL_SHORT = "Look something up."


class Rows:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


def reg():
    ok = lambda t: {"text": t, "approved_by": "owner"}          # noqa: E731
    return ts.Registry.from_document({"version": 1,
        "tail": [{"template": "budget_hint", "variants": {"medium": ok("Be concise: about {target} tokens.")}}],
        "system": [{"full_sha256": HEAD_SHA, "variants": {"medium": ok(HEAD_MEDIUM)}}],
        "tool": [{"name": "lookup", "full_sha256": TOOL_SHA, "variants": {"medium": ok(TOOL_SHORT)}}]})


def adopted(u=0.5):
    """A selector whose tail, system and tool templates have each adopted `medium`."""
    s = make(registry=reg(), u=u)
    for t in (s.registry.tail["budget_hint"], next(iter(s.registry.system.values())),
              s.registry.tool[("lookup", TOOL_SHA)]):
        s.choose(t, CLS, "warm", session="warm", conversation_start=True)
        feed(s, "full", 100, 100, t=t)
        feed(s, "medium", 52, 52, t=t)
    return s


def handle(s=None, env=ON, headers=None, session="s1", rows=None, sink=None):
    rows = rows if rows is not None else Rows()
    sink = sink if sink is not None else lk.MemorySink()
    h = ts.begin(headers or {}, session=session, model=M, record_event=rows, env=env,
                 selector=s or adopted(), sink=sink)
    return h, rows, sink


def tail_body(content=None):
    return {"model": M, "max_tokens": 1024,
            "messages": [{"role": "user", "content": content if content is not None
                          else FIRST + "\n\n" + HINT}]}


def head_body(system=HEAD_TEXT, tools=None, messages=None):
    b = {"model": M, "max_tokens": 1024, "system": system,
         "messages": messages or [{"role": "user", "content": FIRST}]}
    if tools is not None:
        b["tools"] = tools
    return b


def lookup_tool(**extra):
    return {"name": "lookup", "description": DESC, "input_schema": {"type": "object", "properties": {}},
            **extra}


# ----------------------------------------------------------------------------- off and mode


def test_off_the_wrong_family_and_a_missing_flag_hand_back_the_shared_noop():
    for kw in ({"env": {}}, {"env": {KEY: "maybe"}}, {"env": ON, "family": "openai"}):
        h = ts.begin({}, session="s", model=M, record_event=Rows(), selector=adopted(), **kw)
        assert h is ts.OFF
    b = tail_body()
    assert ts.OFF.head(b) is b and ts.OFF.tail(b) is b and ts.OFF.complete({}) is None
    assert ts.OFF.served == () and ts.OFF.tickets == ()


@pytest.mark.parametrize("env,headers,want", [
    ({}, {}, "off"), ({KEY: "on"}, {}, "on"), ({KEY: "shadow"}, {}, "shadow"), ({KEY: " ON "}, {}, "on"),
    ({KEY: "maybe"}, {}, "off"), ({KEY: "on", "CHEAPER_LAYERS_DISABLE": "1"}, {}, "off"),
    ({KEY: "on"}, {lk.KILL_HEADER: "template_select"}, "off"), ({KEY: "on"}, {lk.KILL_HEADER: "all"}, "off"),
    ({KEY: "on"}, {lk.KILL_HEADER: "hoist"}, "on"), ({KEY: "on"}, {lk.KILL_HEADER: "hoist, template_select"}, "off"),
])
def test_mode_is_the_same_rule_before_and_after_the_name_is_registered(monkeypatch, env, headers, want):
    monkeypatch.setattr(lk, "LAYERS", tuple(x for x in lk.LAYERS if x != ts.LAYER))
    assert ts.mode(headers, env) == want                     # not registered: its own copy of the rules
    monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (ts.LAYER,))
    assert ts.mode(headers, env) == lk.layer_mode(ts.LAYER, headers, env) == want


# ----------------------------------------------------------------------------- tail


def test_the_tail_variant_replaces_the_hint_and_nothing_else():
    h, rows, sink = handle()
    body = tail_body()
    before = copy.deepcopy(body)
    out = h.tail(body)
    assert body == before and out is not body
    content = out["messages"][0]["content"]
    assert content == FIRST + "\n\n" + VARIANT
    assert out["model"] == body["model"] and out["max_tokens"] == 1024
    est = int((len(HINT) - len(VARIANT)) / 4.0)
    assert h.served == [("tail", "budget_hint", "medium", est, False)] and est > 0
    ev = sink.events[0]
    assert (ev.action, ev.applied, ev.est_tokens_avoided, ev.est_basis) == ("apply", True, est, ts.EST_BASIS_TAIL)
    assert len(h.tickets) == 1 and h.tickets[0].level == "medium"


def test_the_target_number_survives_whatever_it_is():
    h, _, _ = handle()
    out = h.tail(tail_body(FIRST + "\n\nKeep your answer concise: aim for no more than about 1200 tokens."))
    assert out["messages"][0]["content"].endswith("Be concise: about 1200 tokens.")


def test_a_tail_variant_in_a_block_list_changes_only_the_last_text_block():
    first = blk(FIRST)
    h, _, _ = handle()
    out = h.tail(tail_body([first, blk(HINT)]))
    blocks = out["messages"][0]["content"]
    assert blocks[0] is first and blocks[1] == blk(VARIANT)


@pytest.mark.parametrize("content", [
    FIRST,                                                          # no hint
    FIRST + "\n\n" + HINT + " Thanks.",                             # the hint is not last
    HINT + "\n\n" + FIRST,                                          # the hint is first
    [blk(HINT), {"type": "tool_result", "tool_use_id": "t", "content": "x"}],   # last block is not text
    "Keep your answer concise: aim for no more than about many tokens.",        # not a number
])
def test_without_the_exact_anchor_at_the_end_the_body_is_returned_as_is(content):
    h, _, sink = handle()
    b = tail_body(content)
    assert h.tail(b) is b and sink.events == [] and h.served == []


def test_the_hint_in_an_earlier_turn_is_left_alone():
    h, _, _ = handle()
    b = {"model": M, "messages": [{"role": "user", "content": FIRST + "\n\n" + HINT},
                                  {"role": "assistant", "content": "ok"},
                                  {"role": "user", "content": "Explain how a heap works."}]}
    assert h.tail(b) is b


def test_an_empty_registry_costs_nothing_and_records_nothing():
    h, _, sink = handle(s=make(registry=ts.Registry()))
    b, hb = tail_body(), head_body()
    assert h.tail(b) is b and h.head(hb) is hb and sink.events == []


def test_shadow_serves_full_and_reports_what_it_would_have_saved():
    h, rows, sink = handle(env=SHADOW)
    b = tail_body()
    assert h.tail(b) is b and h.served == []
    ev = sink.events[0]
    assert (ev.action, ev.applied) == ("shadow", False)
    assert ev.est_tokens_avoided == int((len(HINT) - len(VARIANT)) / 4.0) and ev.est_basis
    h.complete({"status": 200, "usage_source": "body"})
    assert rows.rows == []


def test_the_users_force_full_header_and_env_win_over_an_adopted_variant():
    for headers, env in (({ts.FORCE_HEADER: "full"}, ON), ({}, {**ON, ts.FORCE_ENV: "1"})):
        h, _, sink = handle(headers=headers, env=env)
        b = tail_body()
        assert h.tail(b) is b and h.served == []
        assert sink.events[0].reason == "forced_full"
    h, _, _ = handle(headers={ts.FORCE_HEADER: "medium"})              # only `full` means anything
    assert h.tail(tail_body()) is not None and h.served != []


def test_a_head_variant_that_is_not_shorter_is_not_served_and_is_not_counted_against_it():
    longer = {"text": HEAD_TEXT + " Really.", "approved_by": "owner"}      # a head's length is unknown at load
    r = ts.Registry.from_document({"version": 1, "system": [
        {"full_sha256": HEAD_SHA, "variants": {"medium": longer}}]})
    s = make(registry=r)
    t = next(iter(r.system.values()))
    s.choose(t, CLS, "warm", session="warm", conversation_start=True)
    feed(s, "full", 100, 100, t=t)
    feed(s, "medium", 52, 52, t=t)
    h, _, _ = handle(s=s)
    b = head_body()
    assert h.head(b) is b and h.tickets == []
    assert cell(s, t=t)["censored"] == 1


# ----------------------------------------------------------------------------- head


def test_a_string_system_prompt_is_replaced_at_the_conversation_start():
    h, _, _ = handle()
    body = head_body()
    before = copy.deepcopy(body)
    out = h.head(body)
    assert body == before and out["system"] == HEAD_MEDIUM and out["messages"] is body["messages"]
    est = int((len(HEAD_TEXT) - len(HEAD_MEDIUM)) / 4.0)
    assert h.served == [("system", f"system:{HEAD_SHA[:16]}", "medium", est, False)]


def test_a_system_block_keeps_its_cache_control_and_the_other_blocks_are_the_same_objects():
    other = blk("Other instructions.")
    sys_block = {"type": "text", "text": HEAD_TEXT, "cache_control": {"type": "ephemeral"}}
    h, _, _ = handle()
    out = h.head(head_body(system=[sys_block, other]))
    assert out["system"][0] == {"type": "text", "text": HEAD_MEDIUM, "cache_control": {"type": "ephemeral"}}
    assert out["system"][1] is other


def test_only_a_tool_description_changes_never_its_name_schema_or_cache_control():
    t0 = lookup_tool(cache_control={"type": "ephemeral"})
    spare = tool("other")
    h, _, _ = handle()
    out = h.head(head_body(system="x", tools=[spare, t0]))
    assert out["tools"][0] is spare
    new = out["tools"][1]
    assert new["description"] == TOOL_SHORT and new["name"] == "lookup"
    assert new["input_schema"] is t0["input_schema"] and new["cache_control"] == {"type": "ephemeral"}
    assert t0["description"] == DESC                                       # the caller's tool is untouched
    assert out["system"] == "x"


def test_a_tool_with_the_same_description_under_another_name_is_not_touched():
    h, _, _ = handle()
    imposter = {**lookup_tool(), "name": "other_tool"}
    b = head_body(system="x", tools=[imposter])
    assert h.head(b) is b


def test_the_variant_is_frozen_for_the_session_and_a_session_first_seen_late_stays_full():
    s = adopted()
    h1, _, _ = handle(s=s, session="a")
    assert h1.head(head_body())["system"] == HEAD_MEDIUM
    later = head_body(messages=[{"role": "user", "content": FIRST}, {"role": "assistant", "content": "ok"},
                                {"role": "user", "content": "And a heap?"}])
    h2, _, _ = handle(s=s, session="a")
    assert h2.head(later)["system"] == HEAD_MEDIUM                          # pinned
    h3, _, _ = handle(s=s, session="b")
    b = h3.head(later)
    assert b is later and b["system"] == HEAD_TEXT                          # first seen mid-conversation


@pytest.mark.parametrize("body", [
    head_body(system=HEAD_TEXT + "!"),                                        # a different hash
    head_body(messages=[{"role": "user", "content": "Fix this bug: it crashes on start."}]),   # critical
    head_body(messages=[{"role": "user", "content": FIRST}, {"role": "assistant", "content": "ok"},
                        {"role": "user", "content": "more"}]),               # mid-conversation
])
def test_a_head_that_is_unknown_critical_or_mid_conversation_is_left_alone(body):
    h, _, _ = handle()
    assert h.head(body) is body


def test_a_request_without_a_session_is_never_given_a_head_variant():
    h, _, _ = handle(session="")
    b = head_body()
    assert h.head(b) is b


def test_a_retired_pin_goes_back_to_full_and_pays_the_switch_unless_thinking_is_in_play():
    s = adopted()
    h1, _, _ = handle(s=s, session="a")
    h1.head(head_body())
    t = next(iter(s.registry.system.values()))
    feed(s, "medium", 0, 6, t=t)
    thinking = {"role": "assistant", "content": [{"type": "thinking", "thinking": "x", "signature": "s"},
                                                 blk("ok")]}
    mid = [{"role": "user", "content": FIRST}, thinking, {"role": "user", "content": "more"}]
    h2, _, _ = handle(s=s, session="a")
    assert h2.head(head_body(messages=mid))["system"] == HEAD_MEDIUM       # kept under thinking
    h3, rows, _ = handle(s=s, session="a")
    out = h3.head(head_body(messages=mid[:1] + [{"role": "assistant", "content": "ok"},
                                                {"role": "user", "content": "more"}]))
    assert out["system"] == HEAD_TEXT
    assert h3.served == [("system", t.id, "full", 0, True)]
    h3.complete({"status": 200, "usage_source": "body", "request_id": "r", "cache_create_5m": 1000,
                 "cache_create_1h": 100})
    (layer, kw), = rows.rows
    assert kw["tokens_avoided"] == 0 and kw["tokens_spent"] == round(1.15 * 1000 + 1.9 * 100)
    assert kw["token_class"] == "cache_read" and kw["basis"] == ts.BASIS_HEAD


# ----------------------------------------------------------------------------- never raises


@pytest.mark.parametrize("body", [None, [], "x", 5, {}, {"messages": "no"}, {"messages": [None]},
                                  {"messages": [{"role": "user", "content": None}]},
                                  {"system": 5, "tools": "x", "messages": [{"role": "user", "content": "a"}]},
                                  {"system": [None, 3], "tools": [None, {"description": 5}],
                                   "messages": [{"role": "user", "content": "a"}]}])
def test_a_body_of_any_shape_is_returned_untouched_and_nothing_raises(body):
    h, _, _ = handle()
    assert h.head(body) == body and h.tail(body) == body


def test_a_fault_inside_the_selector_costs_the_saving_and_nothing_else(monkeypatch):
    s = adopted()
    monkeypatch.setattr(s, "choose", lambda *a, **k: 1 / 0)
    ts.COUNTERS.reset()
    h, _, _ = handle(s=s)
    b = tail_body()
    assert h.tail(b) is b and h.head(head_body()) is not None
    assert ts.COUNTERS.snapshot()["template_select.error"] == 2
    assert ts.begin({}, session="s", model=M, record_event=None, env=None, selector=object()) is not None
