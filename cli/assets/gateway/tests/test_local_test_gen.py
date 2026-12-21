"""local_test_gen: a simple test request is answered locally; anything doubtful goes to the model."""

import json
import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import layer_kit as lk  # noqa: E402
import local_test_gen as g  # noqa: E402
import pytest  # noqa: E402

REGISTERED = g.LAYER in lk.LAYERS          # captured at import, before the fixture below can patch it
ON = {"CHEAPER_LAYER_LOCAL_TEST_GEN": "on"}
SHADOW = {"CHEAPER_LAYER_LOCAL_TEST_GEN": "shadow"}
EQ = "Write an assert that add(2, 3) equals 5."
BV = "Give me the boundary values for f(n: int) where 1 <= n <= 100"


def body(text=EQ, **kw):
    b = {"model": "claude-sonnet-4-6", "max_tokens": 1024, "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    """Until the name is in layer_kit.LAYERS (the last commit of the PR) layer_mode says off."""
    if g.LAYER not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + (g.LAYER,))
    g.COUNTERS.reset()


def code_of(answer):
    assert answer.startswith("```python\n") and answer.endswith("\n```")
    return answer[len("```python\n"):-len("\n```")]


def gen(text):
    spec = g.detect(text)
    assert spec is not None, text
    return code_of(g.generate(spec))


# ---------------------------------------------------------------- the generated text is real

def test_a_simple_equality_assert_is_generated_locally():
    spec = g.detect(EQ)
    assert (spec.pattern, spec.style, spec.func) == ("equality_assert", "assert", "add")
    assert g.generate(spec) == "```python\nassert add(2, 3) == 5\n```"


def test_the_generated_assert_passes_when_run_and_fails_for_a_wrong_function():
    code = gen(EQ)
    exec(code, {"add": lambda a, b: a + b})                       # passes
    with pytest.raises(AssertionError):
        exec(code, {"add": lambda a, b: a - b})                   # the test can fail


def test_strings_lists_dicts_none_and_bools_round_trip():
    cases = [('slugify("Hello World") returns "hello-world"', {"slugify": lambda s: s.lower().replace(" ", "-")}),
             ("first([1, 2, 3]) equals 1", {"first": lambda xs: xs[0]}),
             ("keys({'a': 1}) == ['a']", {"keys": lambda d: list(d)}),
             ("noop() returns None", {"noop": lambda: None}),
             ("ok(True) is True", {"ok": lambda x: x}),
             ("neg(5) equals -5", {"neg": lambda x: -x}),
             ("pair(1) returns (1, 2)", {"pair": lambda x: (x, 2)})]
    for tail, env in cases:
        exec(gen("Write an assert that " + tail), env)


def test_none_true_and_false_are_compared_with_is():
    assert gen("Write an assert that noop() returns None") == "assert noop() is None"
    assert gen("Write an assert that ok(1) returns True") == "assert ok(1) is True"
    assert gen("Write an assert that ok(0) returns False") == "assert ok(0) is False"
    assert "self.assertIsNone(noop())" in gen("Write a unittest test that noop() returns None")
    assert "self.assertIs(ok(1), True)" in gen("Write a unittest test that ok(1) returns True")


def test_pytest_style_defines_a_test_function_that_runs():
    code = gen("Write a pytest test checking that add(2, 3) returns 5")
    env = {"add": lambda a, b: a + b}
    exec(code, env)
    env["test_add"]()
    bad = {"add": lambda a, b: 0}
    exec(code, bad)
    with pytest.raises(AssertionError):
        bad["test_add"]()


def test_unittest_style_runs_under_unittest_and_can_fail():
    code = gen("Write a unittest test that add(2, 3) equals 5")
    for fn, ok in ((lambda a, b: a + b, True), (lambda a, b: 0, False)):
        env = {"add": fn, "__name__": "gen"}
        exec(code, env)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(env["TestAdd"])
        res = unittest.TestResult()
        suite.run(res)
        assert res.wasSuccessful() is ok and res.testsRun == 1


def test_a_dotted_target_keeps_its_path_and_names_the_test_from_it():
    assert gen("Write a pytest test checking that math_utils.add(1, 2) equals 3") == (
        "def test_math_utils_add():\n    assert math_utils.add(1, 2) == 3")


def run_bv(text):
    env = {}
    exec(gen(text), env)
    return {k: v for k, v in env.items() if k.endswith("_values")}


def test_boundary_values_for_a_bounded_int():
    assert run_bv(BV) == {"n_values": [0, 1, 2, 99, 100, 101]}


def test_boundary_values_edge_ranges_and_several_parameters():
    assert run_bv("list the boundary values for g(x: int) where -3 <= x <= -3") == {"x_values": [-4, -3, -2]}
    assert run_bv("What are the boundary values for h(a: int, b: int) where 0 <= a <= 1 and 5 <= b <= 9?") == {
        "a_values": [-1, 0, 1, 2], "b_values": [4, 5, 6, 8, 9, 10]}


def test_boundary_values_mark_what_is_out_of_range():
    assert "# 0 and 101 are out of range" in gen(BV)


UNSUPPORTED = [
    "Write an assert that add(2, 3) equals 5 and explain why.",
    "Write an assert that add(2, 3) equals 5. Then write one for sub(3, 2).",
    "Hi! Write an assert that add(2, 3) equals 5",
    "Write an assert that add(2, 3) equals 5 using pytest",
    "Write an assert that add(a, b) equals 5",
    "Write an assert that add(1 + 1, 3) equals 5",
    "Write an assert that add(2, 3) equals total",
    "Write an assert that add(2, 3) equals 2 + 3",
    "Write an assert that add(2, 3) equals 5, 6",
    "Write an assert that f(lambda: 1) equals 1",
    "Write an assert that f(__import__('os')) equals 1",
    "Write an assert that f(*xs) equals 1",
    "Write an assert that f(**kw) equals 1",
    "Write an assert that f([x for x in range(3)]) equals 1",
    "Write an assert that f({1, 2}) equals 1",
    "Write an assert that f(1).g(2) equals 3",
    "Write an assert that f(0.1) equals 0.3",
    "Write an assert that f(1) equals 2.5",
    "Write an assert that f(1e3) equals 5",
    "Write an assert that add(2, 3) does not equal 6",
    "Write an assert that add(2, 3) != 6",
    "Write a test that add(2, 3) raises ValueError",
    "Write a Jest test that add(2, 3) equals 5",
    "Write a JavaScript test that add(2, 3) equals 5",
    "Explain why add(2, 3) equals 5",
    "Write the function add so that add(2, 3) equals 5",
    "Give me the boundary values for f(n: str) where 1 <= n <= 100",
    "Give me the boundary values for f(n: int) where n > 0",
    "Give me the boundary values for f(n: int)",
    "Give me the boundary values for f(n: int, m: int) where 1 <= n <= 100",
    "Give me the boundary values for f(n: int) where 100 <= n <= 1",
    "Give me boundary test cases for f(n: int) where 1 <= n <= 100",
    "Write tests for f(n: int) where 1 <= n <= 100",
    "Give me the boundary values for f(n: float) where 1 <= n <= 100",
    "", "   ", "Write an assert", "Write an assert that (",
    "Write an assert that add(2, 3 equals 5",
]


@pytest.mark.parametrize("text", UNSUPPORTED)
def test_unsupported_and_ambiguous_requests_fall_through(text):
    assert g.detect(text) is None
    assert g.plan(body(text)).answer is None


def test_the_detector_can_say_yes_and_no_about_one_shape():
    assert g.detect("Write an assert that add(2, 3) equals 5") is not None
    assert g.detect("Write an assert that add(2, 3) equals 5 and explain why") is None


# ------------------------------------------------------------------------------ the gates

GATED = [
    ("tools", dict(tools=[{"name": "t", "input_schema": {"type": "object"}}]), "unknown_field"),
    ("empty tools", dict(tools=[]), "unknown_field"),
    ("tool_choice", dict(tool_choice={"type": "auto"}), "unknown_field"),
    ("thinking", dict(thinking={"type": "enabled", "budget_tokens": 1024}), "unknown_field"),
    ("stop_sequences", dict(stop_sequences=["END"]), "unknown_field"),
    ("output_config", dict(output_config={"format": {"type": "json_schema"}}), "unknown_field"),
    ("context_management", dict(context_management={"edits": []}), "unknown_field"),
    ("long system", dict(system="You are a careful engineer. " * 20), "system"),
    ("format system", dict(system="You are a helpful assistant. Reply in JSON."), "system"),
    ("persona with a format word", dict(system="You are a json only assistant"), "system"),
    ("block system", dict(system=[{"type": "text", "text": "A" * 90}]), "system"),
    ("small max_tokens", dict(max_tokens=3), "max_tokens"),
    ("bool max_tokens", dict(max_tokens=True), "max_tokens"),
    ("no max_tokens", dict(max_tokens=None), "max_tokens"),
    ("bad stream", dict(stream="yes"), "shape"),
]


@pytest.mark.parametrize("label,extra,reason", GATED, ids=[x[0] for x in GATED])
def test_any_doubt_in_the_request_refuses_even_when_the_text_matches(label, extra, reason):
    p = g.plan(body(**extra))
    assert (p.answer, p.pattern, p.reason) == (None, "equality_assert", reason)


def test_a_persona_line_alone_is_allowed():
    for system in ("You are a helpful assistant.", [{"type": "text", "text": "You are a coding assistant"}]):
        assert g.plan(body(system=system)).reason == "ok"


def test_history_and_non_text_content_refuse():
    two = body()
    two["messages"] = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "yo"},
                       {"role": "user", "content": EQ}]
    assert g.plan(two).reason == "history"
    img = body()
    img["messages"][0]["content"] = [{"type": "text", "text": EQ}, {"type": "image", "source": {}}]
    assert g.plan(img).reason == "content_block"
    tr = body()
    tr["messages"][0]["content"] = [{"type": "tool_result", "tool_use_id": "t1", "content": EQ}]
    assert g.plan(tr).answer is None                                    # no user text at all: no match
    both = body()
    both["messages"][0]["content"] = [{"type": "text", "text": EQ},
                                      {"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]
    assert (g.plan(both).pattern, g.plan(both).reason) == ("equality_assert", "tool_result")
    ok = body()
    ok["messages"][0]["content"] = [{"type": "text", "text": EQ, "cache_control": {"type": "ephemeral"}}]
    assert g.plan(ok).reason == "ok"


def test_detection_reads_the_last_user_turn_only():
    first_only = body()
    first_only["messages"] = [{"role": "user", "content": EQ}, {"role": "assistant", "content": "ok"},
                              {"role": "user", "content": "Thanks, now explain it."}]
    assert (g.plan(first_only).reason, g.plan(first_only).pattern) == ("no_match", None)
    last_only = body()
    last_only["messages"] = [{"role": "user", "content": "Hi"}, {"role": "assistant", "content": "Hello"},
                             {"role": "user", "content": EQ}]
    p = g.plan(last_only)
    assert (p.pattern, p.reason) == ("equality_assert", "history")      # matched, then refused by a gate


def test_a_long_prompt_is_refused_before_any_pattern_runs():
    p = g.plan(body("Write an assert that add(2, 3) equals 5. " + "x" * g.MAX_PROMPT_CHARS))
    assert (p.reason, p.pattern) == ("too_long", None)


def test_stream_and_max_tokens_are_read_from_the_request():
    ok = g.plan(body(stream=True, max_tokens=64))
    assert ok.reason == "ok" and ok.stream is True and ok.model == "claude-sonnet-4-6"
    need = lk.est_tokens(len(ok.answer))
    assert g.plan(body(max_tokens=need - 1)).reason == "max_tokens"
    assert g.plan(body(max_tokens=need)).reason == "ok"


# ------------------------------------------------------------------- modes and counters

class Rows:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


def test_off_is_the_default_and_nothing_runs_or_is_counted():
    rows = Rows()
    assert g.answer(body(), env={}, record_event=rows) is None
    assert g.COUNTERS.snapshot() == {} and rows.rows == []


def test_shadow_only_counts_and_never_answers_or_writes():
    rows = Rows()
    assert g.answer(body(), env=SHADOW, record_event=rows) is None
    assert g.answer(body("Tell me a joke"), env=SHADOW, record_event=rows) is None
    assert g.answer(body(tools=[{"name": "t"}]), env=SHADOW, record_event=rows) is None
    assert g.COUNTERS.snapshot() == {
        "local_test_gen.examined": 3, "local_test_gen.matched.equality_assert": 2,
        "local_test_gen.would_answer": 1, "local_test_gen.refused.no_match": 1,
        "local_test_gen.refused.unknown_field": 1}
    assert rows.rows == []


def test_on_answers_counts_and_records_one_row():
    rows = Rows()
    r = g.answer(body(), env=ON, record_event=rows, session="s1", msg_id="msg_fixed")
    assert r is not None and r.status == 200 and r.pattern == "equality_assert"
    snap = g.COUNTERS.snapshot()
    assert (snap["local_test_gen.answered"], snap["local_test_gen.recorded"]) == (1, 1)
    (layer, kw), = rows.rows
    assert layer == "local_test_gen" and kw["calls_avoided"] == 1 and kw["tokens_spent"] == 0
    assert kw["model"] is None and kw["basis"] == g.BASIS and kw["session"] == "s1"
    assert kw["tokens_avoided"] == len(EQ) // 4 + len(g.plan(body()).answer) // 4 > 0
    assert set(kw["detail"]) == {"pattern", "est_in_tokens", "est_out_tokens", "stream"}


def test_the_kill_switches_win():
    assert g.answer(body(), env={**ON, "CHEAPER_LAYERS_DISABLE": "1"}) is None
    assert g.answer(body(), env=ON, req_headers={"x-cheaper-layers-off": "local_test_gen"}) is None
    assert g.answer(body(), env=ON, req_headers={"x-cheaper-layers-off": "all"}) is None
    assert g.answer(body(), env=ON, req_headers={"x-cheaper-layers-off": "budget"}) is not None


def test_only_the_anthropic_family_and_dict_bodies_are_considered():
    assert g.answer(body(), env=ON, family="openai") is None
    assert g.answer("not a dict", env=ON) is None and g.answer(None, env=ON) is None
    assert g.COUNTERS.snapshot() == {}


def test_a_refusal_changes_nothing_about_the_request_object():
    b = body(tools=[{"name": "t"}])
    before = json.dumps(b, sort_keys=True)
    assert g.answer(b, env=ON) is None
    assert json.dumps(b, sort_keys=True) == before


# ----------------------------------------------------------------------- the wire shapes

def parse_sse(raw: bytes):
    events = []
    for chunk in raw.decode("utf-8").split("\n\n"):
        if not chunk:
            continue
        lines = chunk.split("\n")
        assert lines[0].startswith("event: ") and lines[1].startswith("data: ") and len(lines) == 2
        data = json.loads(lines[1][len("data: "):])
        assert data["type"] == lines[0][len("event: "):]
        events.append(data)
    return events


def test_non_streamed_reply_is_a_valid_messages_response():
    r = g.answer(body(), env=ON, msg_id="msg_x")
    assert (r.status, r.media_type, r.stream) == (200, "application/json", False)
    j = json.loads(r.content)
    assert j == {"id": "msg_x", "type": "message", "role": "assistant", "model": "claude-sonnet-4-6",
                 "content": [{"type": "text", "text": g.plan(body()).answer}], "stop_reason": "end_turn",
                 "stop_sequence": None, "usage": {"input_tokens": r.est_in_tokens, "output_tokens": r.est_out_tokens,
                                                  "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}}


def test_streamed_reply_follows_the_documented_event_order():
    r = g.answer(body(BV, stream=True), env=ON, msg_id="msg_y")
    assert (r.media_type, r.stream) == ("text/event-stream", True)
    ev = parse_sse(r.content)
    kinds = [e["type"] for e in ev]
    assert kinds[:3] == ["message_start", "content_block_start", "ping"]
    assert kinds[-3:] == ["content_block_stop", "message_delta", "message_stop"]
    deltas = [e for e in ev if e["type"] == "content_block_delta"]
    assert deltas and all(d["delta"]["type"] == "text_delta" and d["index"] == 0 for d in deltas)
    assert "".join(d["delta"]["text"] for d in deltas) == g.plan(body(BV)).answer
    start = ev[0]["message"]
    assert (start["content"], start["stop_reason"], start["model"]) == ([], None, "claude-sonnet-4-6")
    assert ev[-2]["delta"] == {"stop_reason": "end_turn", "stop_sequence": None}
    assert ev[-2]["usage"]["output_tokens"] == r.est_out_tokens


def test_a_long_answer_streams_in_chunks_that_rejoin_exactly():
    text = "x" * (g.STREAM_CHUNK * 2 + 5)
    ev = parse_sse(g.build_sse(text, "m", 1, 2, "msg_c"))
    deltas = [e["delta"]["text"] for e in ev if e["type"] == "content_block_delta"]
    assert len(deltas) == 3 and "".join(deltas) == text


def test_the_gateways_own_stream_reader_accepts_the_stream_and_reads_the_usage():
    import app as app_module                      # the real consumer of an SSE body
    r = g.answer(body(stream=True), env=ON, msg_id="msg_z")
    sniffer = app_module._SseUsageSniffer()
    sniffer.feed(r.content)
    assert sniffer.saw_body and sniffer.message_id == "msg_z"
    assert sniffer.usage["output_tokens"] == r.est_out_tokens
    assert sniffer.usage["input_tokens"] == r.est_in_tokens


def test_the_reply_says_who_answered_and_that_usage_is_an_estimate():
    r = g.answer(body(), env=ON)
    assert r.headers[g.ANSWERED_BY_HEADER] == "local_test_gen" and r.headers["x-cheaper-usage"] == "estimated"


def test_ids_are_fresh_per_reply_and_the_rest_is_deterministic():
    a, b = g.answer(body(), env=ON), g.answer(body(), env=ON)
    assert json.loads(a.content)["id"] != json.loads(b.content)["id"]
    x, y = g.answer(body(), env=ON, msg_id="m"), g.answer(body(), env=ON, msg_id="m")
    assert x.content == y.content


# ------------------------------------------------------- privacy, failure, latency

SENTINEL = "zq9-sentinel-7"


def test_no_prompt_text_reaches_a_counter_an_event_or_a_header():
    rows = Rows()
    text = f'Write an assert that tag("{SENTINEL}") equals "{SENTINEL}-out"'
    r = g.answer(body(text), env=ON, record_event=rows, session="s")
    assert SENTINEL in r.content.decode()                     # the caller's own answer carries it
    seen = json.dumps([g.COUNTERS.snapshot(), rows.rows, r.headers, g.REASONS])
    assert SENTINEL not in seen and "tag" not in seen
    for text in (f"Tell me about {SENTINEL}", f"Write an assert that f(1.5) equals {SENTINEL}"):
        g.answer(body(text), env=SHADOW)
    assert SENTINEL not in json.dumps(g.COUNTERS.snapshot())


def test_counter_keys_are_a_closed_set():
    for t in ("x", EQ, BV, "Write an assert that f(0.5) equals 1"):
        g.answer(body(t), env=SHADOW)
    for k in g.COUNTERS.snapshot():
        tail = k.split(".", 1)[1]
        assert tail in ("examined", "would_answer", "matched.equality_assert", "matched.boundary_values") \
            or tail.startswith("refused.") and tail[len("refused."):] in g.REASONS, k


def test_a_failing_record_callback_still_returns_the_answer_and_is_counted():
    def boom(*a, **kw):
        raise RuntimeError("ledger down")
    assert g.answer(body(), env=ON, record_event=boom) is not None
    assert g.COUNTERS.snapshot()["local_test_gen.record_error"] == 1


@pytest.mark.parametrize("bad", [None, 5, "x", [], {}, {"messages": 3}, {"model": "m", "messages": [None]},
                                 {"model": "m", "messages": [{"role": "user", "content": 7}]},
                                 {"model": 1, "messages": []},
                                 {"model": "m", "max_tokens": 9, "messages": [{"role": "user", "content": None}]}])
def test_malformed_input_never_raises_and_answers_nothing(bad):
    assert g.plan(bad).answer is None
    assert g.answer(bad, env=ON) is None


def test_a_fault_inside_the_planner_is_caught_counted_and_answers_nothing(monkeypatch):
    monkeypatch.setattr(g, "plan", lambda b: 1 / 0)
    assert g.answer(body(), env=ON) is None
    assert g.COUNTERS.snapshot() == {"local_test_gen.error": 1}


ADVERSARIAL = [
    " " * 399, "Write an assert that " + "(" * 370, "Write an assert that f(" + "'" * 370,
    "Write an assert that f(" + "[" * 200 + "]" * 150, "Write a " + "simple " * 55 + "assert that f(1) equals 1",
    "Write an assert that f(" + "1," * 180 + ") equals 1", "Give me the boundary values for f(" + "n: int, " * 40,
    "Write an assert that f(\"" + "\\" * 380,
]


def test_latency_p95_is_far_under_the_budget_and_adversarial_input_is_bounded():
    typical = [body(t) for t in (EQ, BV, "Tell me a joke", "Write a unittest test that add(2, 3) equals 5")]
    laps = []
    for _ in range(50):
        for b in typical:
            with lk.timed() as t:
                g.answer(b, env=ON)
            laps.append(t.ms)
    p95 = lk.p95(laps)
    print(f"local_test_gen p95 {p95:.3f} ms over {len(laps)} calls")
    assert len(laps) == 200 and p95 < lk.LATENCY_BUDGET_MS
    for text in ADVERSARIAL:
        with lk.timed() as t:
            assert g.plan(body(text)).answer is None
        assert t.ms < lk.LATENCY_BUDGET_MS, (text[:30], t.ms)


def test_a_huge_conversation_is_refused_without_scanning_it_into_a_pattern():
    big = {"model": "m", "max_tokens": 64, "messages": [{"role": "user", "content": "x" * 3_000_000}]}
    with lk.timed() as t:
        assert g.plan(big).reason == "too_long"
    assert t.ms < lk.LATENCY_BUDGET_MS


def test_the_name_is_a_registered_layer_with_a_kill_switch():
    assert REGISTERED, "local_test_gen must be in layer_kit.LAYERS (checked before the fixture patches it)"
    assert lk.layer_mode(g.LAYER, env={}) == "off"
    assert lk.layer_mode(g.LAYER, env=ON) == "on" and lk.layer_mode(g.LAYER, env=SHADOW) == "shadow"

