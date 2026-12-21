"""The pure core of the infrastructure token-saving layers (layers.py).

What this pins, and why each case exists:

* EVERYTHING DEFAULTS OFF. A layer that mutates requests must need an explicit flag, so the
  default behaviour of the proxy is byte-for-byte what it was before the module existed.
* The provider-native edit is built in the shape the provider documents, and ONLY on the
  Anthropic route, ONLY when the caller has not sent its own `context_management`, ONLY when
  there are tools to clear. Each skip carries a reason, because coverage you cannot see is
  coverage you cannot trust.
* Applying the edit never mutates the caller's body or headers and never loses a beta flag the
  caller already sent. `anthropic-beta` is comma-joined; replacing it would silently switch off
  whatever else the harness had enabled.
* Reading `applied_edits` back is defensive: a malformed block is `[]`, never an exception and
  never an invented zero.
"""

import copy
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import layers  # noqa: E402
from layers import (  # noqa: E402
    BETA_CONTEXT_MANAGEMENT, EDIT_CLEAR_TOOL_USES, TrimConfig, apply_trim, build_edit,
    extract_applied_edits, merge_beta, plan_trim, trim_config_from_env, trim_tokens_cleared,
)

TOOLS_BODY = {"model": "claude-opus-4-6", "max_tokens": 8,
              "tools": [{"name": "Read", "input_schema": {"type": "object"}}],
              "messages": [{"role": "user", "content": "hi"}]}
ON = TrimConfig(enabled=True)


# ---- configuration ----------------------------------------------------------

def test_default_configuration_is_off():
    cfg = trim_config_from_env({})
    assert cfg.enabled is False
    assert cfg.mode == "conservative" and cfg.keep_tool_uses == 3


@pytest.mark.parametrize("raw,expected", [("1", True), ("true", True), ("YES", True),
                                          ("on", True), ("0", False), ("", False),
                                          ("false", False), ("enabled", False)])
def test_only_an_explicit_truthy_flag_turns_it_on(raw, expected):
    assert trim_config_from_env({"CHEAPER_LAYER_TRIM": raw}).enabled is expected


def test_aggressive_mode_keeps_one_and_an_unknown_mode_falls_back_to_conservative():
    assert trim_config_from_env({"CHEAPER_LAYER_TRIM_MODE": "aggressive"}).keep_tool_uses == 1
    cfg = trim_config_from_env({"CHEAPER_LAYER_TRIM_MODE": "reckless"})
    assert cfg.mode == "conservative" and cfg.keep_tool_uses == 3


@pytest.mark.parametrize("raw", ["abc", "-5", "0", "1e6", "", "99999999999999999999999"])
def test_a_bad_trigger_falls_back_to_the_default_not_to_an_error(raw):
    cfg = trim_config_from_env({"CHEAPER_LAYER_TRIM_TRIGGER": raw})
    assert cfg.trigger_input_tokens == layers.DEFAULT_TRIGGER_TOKENS


def test_at_least_zero_is_allowed_and_means_no_guard():
    cfg = trim_config_from_env({"CHEAPER_LAYER_TRIM_AT_LEAST": "0"})
    assert cfg.clear_at_least_tokens == 0
    assert "clear_at_least" not in build_edit(cfg)


def test_exclude_list_is_trimmed_deduplicated_and_capped():
    cfg = trim_config_from_env({
        "CHEAPER_LAYER_TRIM_EXCLUDE": " memory , web_search,, memory ," + "x" * 300})
    assert cfg.exclude_tools == ("memory", "web_search"), "dupes, blanks, over-long dropped"
    many = ",".join(f"t{i}" for i in range(200))
    assert len(trim_config_from_env({"CHEAPER_LAYER_TRIM_EXCLUDE": many}).exclude_tools) == 64


# ---- the edit ---------------------------------------------------------------

def test_edit_matches_the_providers_documented_shape():
    cfg = TrimConfig(enabled=True, trigger_input_tokens=30000, clear_at_least_tokens=5000,
                     exclude_tools=("web_search",))
    assert build_edit(cfg) == {
        "type": "clear_tool_uses_20250919",
        "trigger": {"type": "input_tokens", "value": 30000},
        "keep": {"type": "tool_uses", "value": 3},
        "clear_at_least": {"type": "input_tokens", "value": 5000},
        "exclude_tools": ["web_search"],
    }


# ---- plan_trim: every skip has a counted reason -----------------------------

def test_a_request_is_planned_only_when_every_condition_holds():
    plan = plan_trim(TOOLS_BODY, ON, family="anthropic")
    assert plan.applied and plan.reason == "applied"
    assert plan.edit["type"] == EDIT_CLEAR_TOOL_USES


@pytest.mark.parametrize("body,cfg,family,reason", [
    (TOOLS_BODY, TrimConfig(enabled=False), "anthropic", "disabled"),
    ([1, 2], ON, "anthropic", "not_a_dict"),
    (None, ON, "anthropic", "not_a_dict"),
    (TOOLS_BODY, ON, "openai", "not_anthropic"),
    (TOOLS_BODY, ON, "xai", "not_anthropic"),
    ({**TOOLS_BODY, "context_management": {"edits": []}}, ON, "anthropic",
     "caller_owns_context"),
    ({k: v for k, v in TOOLS_BODY.items() if k != "tools"}, ON, "anthropic", "no_tools"),
    ({**TOOLS_BODY, "tools": []}, ON, "anthropic", "no_tools"),
])
def test_each_skip_names_its_reason(body, cfg, family, reason):
    plan = plan_trim(body, cfg, family=family)
    assert plan.applied is False and plan.reason == reason and plan.edit is None


def test_the_callers_own_context_management_is_never_overridden():
    body = {**TOOLS_BODY, "context_management": {"edits": [{"type": "clear_thinking_20251015"}]}}
    before = copy.deepcopy(body)
    plan = plan_trim(body, ON, family="anthropic")
    new_body, _ = apply_trim(body, {}, plan)
    assert new_body is body and body == before


# ---- apply_trim -------------------------------------------------------------

def test_apply_adds_the_edit_and_the_beta_without_mutating_the_inputs():
    body, headers = copy.deepcopy(TOOLS_BODY), {"x-api-key": "k"}
    plan = plan_trim(body, ON, family="anthropic")
    new_body, new_headers = apply_trim(body, headers, plan)
    assert new_body["context_management"] == {"edits": [plan.edit]}
    assert new_headers["anthropic-beta"] == BETA_CONTEXT_MANAGEMENT
    assert "context_management" not in body, "the caller's body must not be mutated"
    assert "anthropic-beta" not in headers, "the caller's headers must not be mutated"
    # Everything else the harness sent is carried over untouched.
    assert {k: v for k, v in new_body.items() if k != "context_management"} == body


def test_apply_keeps_a_beta_flag_the_caller_already_sent():
    plan = plan_trim(TOOLS_BODY, ON, family="anthropic")
    _, h = apply_trim(TOOLS_BODY, {"anthropic-beta": "interleaved-thinking-2025-05-14"}, plan)
    assert h["anthropic-beta"] == f"interleaved-thinking-2025-05-14,{BETA_CONTEXT_MANAGEMENT}"


def test_apply_finds_the_beta_header_whatever_its_case_and_keeps_that_spelling():
    plan = plan_trim(TOOLS_BODY, ON, family="anthropic")
    _, h = apply_trim(TOOLS_BODY, {"Anthropic-Beta": "foo-2025"}, plan)
    assert h == {"Anthropic-Beta": f"foo-2025,{BETA_CONTEXT_MANAGEMENT}"}
    assert "anthropic-beta" not in h, "must not create a second, differently-cased header"


def test_an_unapplied_plan_changes_nothing():
    plan = plan_trim(TOOLS_BODY, TrimConfig(enabled=False), family="anthropic")
    new_body, new_headers = apply_trim(TOOLS_BODY, {"x-api-key": "k"}, plan)
    assert new_body is TOOLS_BODY and new_headers == {"x-api-key": "k"}


def test_merge_beta_does_not_duplicate_and_ignores_case():
    assert merge_beta(None, "a") == "a"
    assert merge_beta("", "a") == "a"
    assert merge_beta("b, c", "a") == "b,c,a"
    assert merge_beta("A,b", "a") == "A,b"


# ---- reading the provider's answer ------------------------------------------

def test_applied_edits_are_read_from_a_response_body_or_a_message_delta():
    obj = {"type": "message_delta", "usage": {"output_tokens": 9},
           "context_management": {"applied_edits": [
               {"type": EDIT_CLEAR_TOOL_USES, "cleared_tool_uses": 8,
                "cleared_input_tokens": 50000}]}}
    assert extract_applied_edits(obj) == [{
        "type": EDIT_CLEAR_TOOL_USES, "cleared_tool_uses": 8,
        "cleared_thinking_turns": 0, "cleared_input_tokens": 50000}]
    assert trim_tokens_cleared(extract_applied_edits(obj)) == 50000


@pytest.mark.parametrize("junk", [
    None, [], "x", 5, {}, {"context_management": None}, {"context_management": []},
    {"context_management": {"applied_edits": "no"}},
    {"context_management": {"applied_edits": [1, "a", None]}},
])
def test_a_malformed_block_is_an_empty_list_never_an_exception(junk):
    assert extract_applied_edits(junk) == []


@pytest.mark.parametrize("bad", [True, False, -1, "5", None, 1.5e300, float("nan")])
def test_a_cleared_count_that_is_not_a_clean_non_negative_number_reads_as_zero(bad):
    out = extract_applied_edits({"context_management": {"applied_edits": [
        {"type": EDIT_CLEAR_TOOL_USES, "cleared_input_tokens": bad}]}})
    assert out[0]["cleared_input_tokens"] == 0


def test_only_the_tool_result_strategy_counts_toward_the_trim_saving():
    edits = [{"type": "clear_thinking_20251015", "cleared_input_tokens": 15000},
             {"type": EDIT_CLEAR_TOOL_USES, "cleared_input_tokens": 700}]
    assert trim_tokens_cleared(edits) == 700, "thinking clearing is not this layer's saving"
    assert trim_tokens_cleared(None) == 0 and trim_tokens_cleared([]) == 0


def test_at_most_eight_edits_are_kept():
    many = [{"type": EDIT_CLEAR_TOOL_USES, "cleared_input_tokens": 1}] * 50
    assert len(extract_applied_edits({"context_management": {"applied_edits": many}})) == 8


# ---- apply_request: the one function a handler calls -------------------------

CLEARED_EDIT = {"type": EDIT_CLEAR_TOOL_USES, "cleared_tool_uses": 8,
                "cleared_thinking_turns": 0, "cleared_input_tokens": 50000}


@pytest.fixture()
def counters():
    layers.COUNTERS.reset()
    yield layers.COUNTERS
    layers.COUNTERS.reset()


def _call(body, cfg, events, family="anthropic", headers=None):
    return layers.apply_request(
        body, headers if headers is not None else {"x-api-key": "k"}, cfg=cfg, family=family,
        session="s1", model="claude-opus-4-8", record_event=lambda *a, **kw: events.append((a, kw)))


def test_off_returns_the_callers_own_objects_and_never_records(counters):
    events, headers = [], {"x-api-key": "k"}
    body, h, done = _call(TOOLS_BODY, TrimConfig(enabled=False), events, headers=headers)
    assert body is TOOLS_BODY and h is headers
    done({"applied_edits": [CLEARED_EDIT], "request_id": "r"})
    assert events == [] and counters.snapshot() == {"trim.disabled": 1}


def test_applied_changes_a_copy_and_records_one_event_from_the_providers_answer(counters):
    events, before = [], copy.deepcopy(TOOLS_BODY)
    body, h, done = _call(TOOLS_BODY, TrimConfig(enabled=True, exclude_tools=("memory",)), events)
    assert body["context_management"]["edits"][0]["exclude_tools"] == ["memory"]
    assert h["anthropic-beta"] == BETA_CONTEXT_MANAGEMENT
    assert TOOLS_BODY == before, "the caller's body must not be mutated"
    assert events == [], "nothing is recorded until the provider has answered"
    done({"applied_edits": [CLEARED_EDIT], "request_id": "req_1", "status": 200})
    (args, kw), = events
    assert args == ("trim",)
    assert kw["tokens_avoided"] == 50000 and kw["token_class"] == "cache_read"
    assert kw["model"] == "claude-opus-4-8" and kw["session"] == "s1"
    assert kw["request_id"] == "req_1" and kw["basis"] == "gross_cache_read"
    assert kw["detail"] == {"mode": "conservative", "keep": 3, "trigger": 100000,
                            "at_least": 20000, "excluded_tools": 1, "cleared_tool_uses": 8}
    assert counters.snapshot() == {"trim.applied": 1, "trim.recorded": 1}


@pytest.mark.parametrize("usage", [
    None, {}, {"applied_edits": []},
    {"applied_edits": [{"type": EDIT_CLEAR_TOOL_USES, "cleared_input_tokens": 0}]},
    {"applied_edits": [{"type": "clear_thinking_20251015", "cleared_input_tokens": 15000}]},
])
def test_an_edit_that_cleared_nothing_records_nothing_but_is_counted(counters, usage):
    events = []
    _, _, done = _call(TOOLS_BODY, ON, events)
    done(usage)
    assert events == []
    assert counters.snapshot() == {"trim.applied": 1, "trim.sent_nothing_cleared": 1}


def test_a_failing_ledger_write_cannot_escape_the_callback(counters):
    def boom(*a, **kw):
        raise RuntimeError("disk full")
    _, _, done = layers.apply_request(TOOLS_BODY, {}, cfg=ON, family="anthropic", session="s",
                                      model="m", record_event=boom)
    done({"applied_edits": [CLEARED_EDIT]})   # must not raise
    assert counters.snapshot() == {"trim.applied": 1, "trim.record_error": 1}


def test_a_body_that_breaks_planning_is_returned_untouched_and_counted(counters):
    class Boom(dict):
        def get(self, *a, **kw):
            raise RuntimeError("hostile mapping")
    hostile = Boom(TOOLS_BODY)
    body, _, done = _call(hostile, ON, [])
    assert body is hostile
    done({"applied_edits": [CLEARED_EDIT]})
    assert counters.snapshot() == {"trim.error": 1}


# ---- counters ---------------------------------------------------------------

def test_counters_tally_and_reset():
    c = layers.Counters()
    c.bump("trim.applied")
    c.bump("trim.skipped.disabled", 3)
    assert c.snapshot() == {"trim.applied": 1, "trim.skipped.disabled": 3}
    c.reset()
    assert c.snapshot() == {}
