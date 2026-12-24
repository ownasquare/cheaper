"""temp_anneal against the owner spec (2026-12-21-gen-set-spec.md §3, §7, §8).

The schedule and the 0.1 floor, the retry body, the skips, the four off switches, booking, failure modes and
privacy. Doc: docs/infra-savings/2026-12-21-temp-anneal.md.
"""

import pytest

import layer_catalog as lc
import layer_kit as lk
import more_layers as ml
import temp_anneal as ta

H = {"anthropic-version": "2023-06-01"}
JSON = "Return exactly valid JSON."
FLOOR = "CHEAPER_TEMP_ANNEAL_FLOOR"
SHADOW = {"CHEAPER_LAYER_TEMP_ANNEAL": "shadow"}
ON = {"CHEAPER_LAYER_TEMP_ANNEAL": "on"}


def body(turns, text=JSON, model="claude-haiku-4-5", **kw):
    msgs = []
    for i in range(turns - 1):
        msgs += [{"role": "user", "content": "turn %d" % i}, {"role": "assistant", "content": "ok"}]
    msgs.append({"role": "user", "content": text})
    return dict({"model": model, "max_tokens": 512, "messages": msgs}, **kw)


def forward(b, env=SHADOW, headers=H, **kw):
    sink = lk.MemorySink()
    out, ctx = ta.pre_forward(b, env=env, headers=headers, sink=sink, session="s", **kw)
    return out, ctx, sink.events


# ----------------------------------------------------------- §3.2 and §3.3, the schedule


@pytest.mark.parametrize("turns,want", [(6, None), (7, 0.98), (9, 0.94), (51, 0.1), (60, 0.1)])
@pytest.mark.parametrize("env", [SHADOW, ON], ids=["shadow", "on"])
def test_schedule_and_every_step_is_logged_without_changing_the_request(turns, want, env):
    b = body(turns)
    assert ta.plan(b, env).would_set == want
    out, ctx, events = forward(b, env=env)
    assert out is b and "temperature" not in b
    assert len(events) == 1 and events[0].detail["would_set"] == want
    if want is None:
        assert events[0].action == "skip:below_threshold"
    else:
        assert events[0].action == "shadow" and events[0].detail["steps"] == turns - 6


def test_messages_that_hold_only_tool_results_are_not_turns():
    b = body(7)
    ret = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "r"}]}
    six = dict(body(6), messages=body(6)["messages"] + [ret] * 5)
    assert ta.plan(six, SHADOW).reason == "below_threshold"
    assert ta.plan(b, SHADOW).would_set == 0.98


@pytest.mark.parametrize("floor", ["0", "-1", "0.05"])
def test_a_configured_floor_under_the_spec_floor_is_read_as_the_spec_floor(floor):
    env = dict(SHADOW, **{FLOOR: floor})
    b = body(60)
    assert ta.plan(b, env).would_set == 0.1
    _, _, events = forward(b, env=env)
    assert events[0].detail["would_set"] == 0.1 and events[0].detail["bound"] == 0.1


@pytest.mark.parametrize("turns,want", [(6, None), (7, 0.98), (9, 0.94), (51, 0.1), (52, 0.1)])
def test_a_zero_floor_changes_nothing_for_short_sessions_and_holds_from_turn_52(turns, want):
    """Unfloored, 1 - 0.02 * (turns - 6) first falls under 0.1 at turn 52 (0.08)."""
    env = dict(SHADOW, **{FLOOR: "0"})
    assert ta.plan(body(turns), env).would_set == want
    assert forward(body(turns), env=env)[2][0].detail["would_set"] == want


@pytest.mark.parametrize("extra", [{}, {FLOOR: "0"}], ids=["default-floor", "zero-floor"])
def test_a_baseline_already_under_the_floor_is_not_moved(extra):
    env = dict(SHADOW, CHEAPER_TEMP_ANNEAL_BASELINE="0.05", **extra)
    p = ta.plan(body(60), env)
    assert p.reason == "at_bound" and p.would_set is None
    assert forward(body(60), env=env)[2][0].action == "skip:at_bound"


def test_the_floor_holds_on_a_write():
    env = dict(ON, **{FLOOR: "0"})
    out, ctx, _ = forward(body(60), env=env, allow_write=True)
    assert out["temperature"] == 0.1


def test_the_floor_holds_when_the_environment_is_not_passed_in(monkeypatch):
    monkeypatch.setenv("CHEAPER_LAYER_TEMP_ANNEAL", "shadow")
    monkeypatch.setenv(FLOOR, "0")
    b = body(60)
    assert ta.plan(b).would_set == 0.1
    sink = lk.MemorySink()
    ta.pre_forward(b, headers=H, sink=sink)
    assert sink.events[0].detail["would_set"] == 0.1


def test_the_floor_holds_through_the_stage_that_calls_the_layer():
    sink = lk.MemorySink()
    b = body(60)
    out, ctx = lc.call_layer(lc.load("temp_anneal"), b, provider="anthropic", headers=H, session="s",
                             sink=sink, env=dict(SHADOW, **{FLOOR: "0"}), model=b["model"],
                             record_event=lambda *a, **k: None)
    assert out is b and ctx is not None and sink.events[0].detail["would_set"] == 0.1


def test_a_higher_floor_still_works_and_a_typo_falls_back_to_the_spec_floor():
    assert ta.plan(body(60), dict(SHADOW, **{FLOOR: "0.5"})).would_set == 0.5
    assert ta.plan(body(60), dict(SHADOW, **{FLOOR: "low"})).would_set == 0.1
    assert ta.plan(body(60), dict(SHADOW, **{FLOOR: "-inf"})).would_set == 0.1


# ----------------------------------------------------------- retry and skips


@pytest.mark.parametrize("env,write", [(SHADOW, False), (ON, True)], ids=["shadow", "written"])
def test_the_original_body_stays_available_for_retry(env, write):
    b = body(9)
    out, ctx, _ = forward(b, env=env, allow_write=write)
    assert (out is not b) == write
    assert ta.retry_body(ctx) is b and "temperature" not in b


@pytest.mark.parametrize("mine", [0.0, 0.7])
def test_a_client_temperature_is_left_alone(mine):
    b = body(60, temperature=mine)
    out, _, events = forward(b, env=ON, allow_write=True)
    assert out is b and events[0].action == "skip:client_value"
    assert ta.plan(body(60), ON).apply


@pytest.mark.parametrize("text,cls", [("Fix the crash in the parser.", "code_fix"),
                                      ("Write a function that parses a CSV line.", "code_gen")])
def test_code_requests_are_withheld(text, cls):
    b = body(60, text=text)
    out, _, events = forward(b, env=ON, allow_write=True)
    assert out is b and events[0].action == "skip:critical_class"
    assert events[0].detail["task_class"] == cls and events[0].detail["critical_withheld"] is True


# ----------------------------------------------------------- §8 kill switches, §7 booking


@pytest.mark.parametrize("env,headers", [
    ({}, H),
    ({"CHEAPER_LAYER_TEMP_ANNEAL": "off"}, H),
    (dict(SHADOW, CHEAPER_LAYERS_DISABLE="1"), H),
    (SHADOW, dict(H, **{"x-cheaper-layers-off": "temp_anneal"})),
    (dict(SHADOW, **{FLOOR: "0"}), dict(H, **{"x-cheaper-layers-off": "temp_anneal"})),
], ids=["unset", "off", "disable-all", "header", "header-with-low-floor"])
def test_every_off_switch_returns_the_callers_body_and_records_nothing(env, headers):
    b = body(9)
    out, ctx, events = forward(b, env=env, headers=headers)
    assert out is b and ctx is None and events == []
    assert forward(b)[2]                                     # the same body does record when in shadow


def test_a_successful_call_books_no_saving_row():
    rows = []
    before = ml.COUNTERS.snapshot().get("temp_anneal.shadow", 0)
    b = body(9)
    out, _, done = ml.apply_more(b, H, req_headers={}, session="s", model=b["model"],
                                 record_event=lambda *a, **k: rows.append((a, k)), env=ON)
    done({"status": 200, "usage_source": "body", "input_tokens": 10, "output_tokens": 5, "request_id": "r"})
    assert out is b and rows == []
    assert ml.COUNTERS.snapshot()["temp_anneal.shadow"] == before + 1      # the layer did run


# ----------------------------------------------------------- failure modes and privacy


@pytest.mark.parametrize("junk", [None, "x", {}, {"messages": 3, "model": 4}],
                         ids=["none", "str", "empty", "wrong-types"])
def test_a_body_of_the_wrong_shape_comes_back_unchanged_with_a_counted_skip(junk):
    out, ctx, events = forward(junk, env=dict(SHADOW, **{FLOOR: "0"}))
    assert out is junk and events[0].action == "skip:shape"


@pytest.mark.parametrize("text", ["MARKER-77 summarise this", "Fix the crash MARKER-77"])
def test_no_prompt_text_reaches_an_event(text):
    b = body(60, text=text, system="MARKER-77")
    _, ctx, events = forward(b, env=ON)
    ta.post_usage(ctx, {"output_tokens": 3}, sink=(sink := lk.MemorySink()))
    events = events + sink.events
    assert events and "MARKER-77" not in repr(events)
