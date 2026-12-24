"""midstream_cap: an observer that gates a request and records the sentinel's result. It never cuts.

What these pin: every request-side guard (each is a test with a positive control, so a guard that stops
firing fails here); that off is a true no-op; that `on` is exactly `shadow`; that a row always stores
`tokens_avoided = 0` (nothing was cut, so no saving exists); that no sentinel result means no row; and that
nothing an observer does can reach the proxied request.
"""

import copy

import pytest

import layer_kit as lk
import midstream_cap as mc

SHADOW = {"CHEAPER_LAYER_MIDSTREAM_CAP": "shadow"}
ON = {"CHEAPER_LAYER_MIDSTREAM_CAP": "on"}
FIRE = {"status": "would_fire", "reason": "fence_closed_and_tail_stable", "fences": 2, "chars_total": 4000,
        "fire_char": 3200, "chars_after": 800, "tokens_after_est": 200, "output_tokens": 1000}


def body(text="Please summarize this report.", **kw):
    b = {"model": "claude-x", "max_tokens": 4096, "stream": True,
         "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


class Rows:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


_FIRED = object()      # "the sentinel fired": distinct from None, which is "no usage object at all"


def run(b, env=SHADOW, usage=_FIRED, **kw):
    sink, rows = lk.MemorySink(), Rows()
    ctx = mc.pre_forward(b, sink=sink, env=env, session="s", **kw)
    mc.post_usage(ctx, {"shadow_terminate": FIRE} if usage is _FIRED else usage, sink=sink,
                  record_event=rows, model="m", request_id="req_1")
    return ctx, sink, rows


def test_the_positive_control_a_tool_free_streamed_summarize_turn_is_watched_and_recorded():
    ctx, sink, rows = run(body())
    assert ctx.plan.eligible and ctx.plan.task_class == "summarize"
    assert [e.action for e in sink.events] == ["watch", "observe:would_fire", "recorded"]
    (layer, kw), = rows.rows
    assert layer == "midstream_cap" and kw["basis"] == "shadow_estimate"
    assert kw["request_id"] == "req_1" and kw["session"] == "s" and kw["model"] == "m"


@pytest.mark.parametrize("text,cls", [("Please summarize this report.", "summarize"),
                                      ("fix the crash in my parser", "code_fix"),
                                      ("write a function that parses dates", "code_gen")])
def test_the_three_eligible_classes_are_watched(text, cls):
    assert mc.plan_cap(body(text)) == mc.CapPlan(True, "ok", cls)


@pytest.mark.parametrize("text", ["explain how a mutex works", "review this design", "hello there"])
def test_long_form_and_unknown_classes_are_skipped(text):
    p = mc.plan_cap(body(text))
    assert not p.eligible and p.reason == "class_long_form_or_unknown"


@pytest.mark.parametrize("change,reason", [
    ({"stream": False}, "not_streaming"),
    ({"tools": [{"name": "t", "input_schema": {"type": "object"}}]}, "has_tools"),
    ({"thinking": {"type": "enabled", "budget_tokens": 1024}}, "thinking"),
    ({"thinking": {"type": "adaptive"}}, "thinking"),
])
def test_each_request_guard_skips_with_its_own_reason(change, reason):
    p = mc.plan_cap(body(**change))
    assert not p.eligible and p.reason == reason
    _, sink, rows = run(body(**change))
    assert [e.action for e in sink.events] == ["skip:" + reason] and rows.rows == []


def test_disabled_thinking_and_an_empty_tools_list_do_not_skip():
    assert mc.plan_cap(body(thinking={"type": "disabled"}, tools=[])).eligible


def test_a_tool_result_turn_a_missing_user_turn_and_a_bad_shape_are_skipped():
    tr = body()
    tr["messages"][0]["content"] = [{"type": "tool_result", "tool_use_id": "t", "content": "x"},
                                    {"type": "text", "text": "summarize"}]
    assert mc.plan_cap(tr).reason == "tool_result_turn"
    assert mc.plan_cap(body(messages=[{"role": "assistant", "content": "hi"}])).reason == "no_user_turn"
    assert mc.plan_cap("not a dict").reason == "shape"
    assert mc.plan_cap({"model": "m", "messages": "no"}).reason == "shape"


def test_another_provider_is_skipped():
    ctx, sink, rows = run(body(), provider="openai")
    assert [e.action for e in sink.events] == ["skip:provider"] and rows.rows == []


def test_off_is_a_true_no_op(monkeypatch):
    monkeypatch.setattr(mc, "plan_cap", lambda b: (_ for _ in ()).throw(AssertionError("analysed")))
    sink, rows = lk.MemorySink(), Rows()
    assert mc.pre_forward(body(), sink=sink, env={}) is None
    mc.post_usage(None, {"shadow_terminate": FIRE}, sink=sink, record_event=rows)
    assert sink.events == [] and rows.rows == []


def test_the_kill_switches_turn_it_off_per_request_and_for_the_process():
    sink = lk.MemorySink()
    assert mc.pre_forward(body(), headers={"x-cheaper-layers-off": "midstream_cap"}, sink=sink, env=SHADOW) is None
    assert mc.pre_forward(body(), headers={"x-cheaper-layers-off": "all"}, sink=sink, env=SHADOW) is None
    assert mc.pre_forward(body(), sink=sink, env={**SHADOW, "CHEAPER_LAYERS_DISABLE": "1"}) is None
    assert mc.pre_forward(body(), headers={"x-cheaper-layers-off": "budget"}, sink=sink, env=SHADOW) is not None
    assert [e for e in sink.events if e.action != "watch"] == []


def test_a_row_always_stores_zero_avoided_and_keeps_the_hypothetical_in_detail():
    _, _, rows = run(body())
    (_, kw), = rows.rows
    assert kw["tokens_avoided"] == 0 and kw["tokens_spent"] == 0
    d = kw["detail"]
    assert d["status"] == "would_fire" and d["tokens_after_est"] == 200 and d["chars_after"] == 800
    assert d["tokens_after_basis"] == "chars_after_div_4" and d["task_class"] == "summarize"
    assert FIRE["status"] == "would_fire" and "task_class" not in FIRE      # the sentinel's dict is not mutated


def test_no_sentinel_result_means_no_row_and_a_counted_skip():
    for usage in ({}, {"shadow_terminate": None}, {"shadow_terminate": "x"}, None):
        _, sink, rows = run(body(), usage=usage)
        assert rows.rows == [] and sink.events[-1].action == "skip:no_sentinel"


def test_on_behaves_exactly_like_shadow_and_never_returns_or_edits_a_body():
    b = body()
    before = copy.deepcopy(b)
    (c1, s1, r1), (c2, s2, r2) = run(b, env=SHADOW), run(b, env=ON)
    assert b == before
    assert [e.action for e in s1.events] == [e.action for e in s2.events]
    d1, d2 = r1.rows[0][1]["detail"], r2.rows[0][1]["detail"]
    assert (d1.pop("mode"), d2.pop("mode")) == ("shadow", "on") and d1 == d2
    assert {k: v for k, v in r1.rows[0][1].items() if k != "detail"} == \
        {k: v for k, v in r2.rows[0][1].items() if k != "detail"}
    assert not hasattr(mc, "should_cut") and not hasattr(mc, "apply_cap")      # there is no cut to turn on


def test_a_failing_ledger_write_is_counted_and_never_raised():
    def boom(*a, **k):
        raise RuntimeError("db locked")
    ctx = mc.pre_forward(body(), env=SHADOW)
    sink = lk.MemorySink()
    mc.post_usage(ctx, {"shadow_terminate": FIRE}, sink=sink, record_event=boom)
    assert [e.action for e in sink.events] == ["observe:would_fire", "record_error"]


def test_a_failing_sink_and_a_failing_classifier_never_reach_the_request(monkeypatch):
    class Bad:
        def record(self, ev):
            raise RuntimeError("sink down")
    ctx = mc.pre_forward(body(), sink=Bad(), env=SHADOW)
    mc.post_usage(ctx, {"shadow_terminate": FIRE}, sink=Bad(), record_event=Rows())
    monkeypatch.setattr(mc.tc, "classify", lambda b: (_ for _ in ()).throw(ValueError("x")))
    ctx = mc.pre_forward(body(), sink=lk.MemorySink(), env=SHADOW)
    assert ctx is not None and ctx.plan.reason == "error:ValueError" and not ctx.plan.eligible


def test_an_assistant_prefill_after_the_user_turn_is_skipped():
    b = body(messages=[{"role": "user", "content": "write a function that parses dates"},
                       {"role": "assistant", "content": "```python"}])
    assert mc.plan_cap(b).reason == "no_user_turn"      # the prefill would invert the fence count


def test_without_a_ledger_callback_nothing_is_recorded_and_nothing_errors():
    ctx = mc.pre_forward(body(), env=SHADOW)
    sink = lk.MemorySink()
    mc.post_usage(ctx, {"shadow_terminate": FIRE}, sink=sink, record_event=None)
    assert [e.action for e in sink.events] == ["observe:would_fire"]       # no record_error: None was never called


def test_the_registry_row_is_live_wired_off_by_default_and_honest_about_the_sentinel():
    import features as F
    f = F.BY_ID["midstream_cap"]
    assert f.states == F.SHADOW_ONLY and f.env == "CHEAPER_LAYER_MIDSTREAM_CAP" and f.default == "off"
    assert f.live is True and f.wired is True and f.tier is None
    assert "TERMINATE_SHADOW" in f.proof and "unverified" in f.proof
    assert f.id in lk.LAYERS
