"""The quota stage in `more_layers.apply_more`: one soft-stop hint at most, after budget, and a 429 is seen.

What these pin: with every layer off nothing changes; in `shadow` the decision is recorded and the body is
the caller's own object; in `on` a low-headroom request without tools gets exactly one hint, never beside
the budget layer's; a request with tools never does; a 429 reaches the tracker even though the completion
callback's own guard is 200-only; and a fault in this stage cannot touch the others.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest  # noqa: E402

import more_layers as ml  # noqa: E402
import quota_scheduler as qs  # noqa: E402
from layer_fixtures import tool, turns  # noqa: E402

MODEL = "claude-sonnet-5-5"
LOW = {"anthropic-ratelimit-output-tokens-limit": "400000", "anthropic-ratelimit-output-tokens-remaining": "30000"}
CRIT = {"anthropic-ratelimit-output-tokens-limit": "400000", "anthropic-ratelimit-output-tokens-remaining": "4000"}
# thinking off: `budget` stands down on a model that can think unasked (output_budget.py)
BODY = {"model": MODEL, "max_tokens": 1024, "thinking": {"type": "disabled"}, "messages": [{"role": "user", "content": "Explain how the cache works"}]}
HINT = qs.SOFT_STOP_STEM
BUDGET = "Keep your answer concise"
DONE = {"status": 200, "usage_source": "body", "request_id": "req_1", "input_tokens": 10, "output_tokens": 20}


class Rec:
    def __init__(self):
        self.calls = []

    def __call__(self, layer, **kw):
        self.calls.append((layer, kw))
        return True


@pytest.fixture(autouse=True)
def clean():
    qs.TRACKER.reset()
    ml.COUNTERS.reset()
    yield
    qs.TRACKER.reset()


def run(body=BODY, *, env, headers=None):
    rec = Rec()
    out, _h, done = ml.apply_more(body, {}, req_headers=headers or {}, session="s1", model=MODEL,
                                  record_event=rec, env=env)
    return out, done, rec


def last_text(body):
    c = body["messages"][-1]["content"]
    return c if isinstance(c, str) else " ".join(b.get("text", "") for b in c if isinstance(b, dict))


def test_with_every_layer_off_nothing_changes_and_the_callers_objects_come_back():
    out, done, rec = run(env={})
    assert out is BODY and done is ml._noop and rec.calls == [] and ml.COUNTERS.snapshot() == {}


def test_shadow_records_the_decision_and_one_row_and_leaves_the_body_alone():
    qs.TRACKER.observe(LOW, status=200, key=MODEL)
    out, done, rec = run(env={"CHEAPER_LAYER_QUOTA": "shadow"})
    assert out is BODY and ml.COUNTERS.snapshot() == {"quota.shadow": 1}
    done(DONE)
    [(layer, kw)] = rec.calls
    assert layer == "quota" and kw["tokens_avoided"] == 0 and kw["request_id"] == "req_1"
    assert kw["detail"]["decision"] == "soft_stop" and kw["detail"]["reason"].startswith("low_headroom")


def test_on_adds_exactly_one_hint_to_a_tool_free_request_when_headroom_is_low():
    qs.TRACKER.observe(LOW, status=200, key=MODEL)
    out, _, _ = run(env={"CHEAPER_LAYER_QUOTA": "on"})
    assert out is not BODY and last_text(out).count(HINT) == 1 and BODY["messages"][0]["content"].count(HINT) == 0
    assert ml.COUNTERS.snapshot() == {"quota.apply": 1}


def test_on_never_stacks_the_hint_beside_the_budget_layers_and_budget_still_runs_first():
    qs.TRACKER.observe(LOW, status=200, key=MODEL)
    out, _, _ = run(env={"CHEAPER_LAYER_QUOTA": "on", "CHEAPER_LAYER_BUDGET": "on"})
    text = last_text(out)
    assert text.count(BUDGET) == 1 and text.count(HINT) == 0
    assert ml.COUNTERS.snapshot().get("quota.shadow") == 1       # recorded as seen, not applied


def test_a_429_reaches_the_tracker_even_though_the_completion_guard_is_200_only():
    _, done, _ = run(env={"CHEAPER_LAYER_QUOTA": "shadow"})
    done({"status": 429, "rate_headers": {"retry-after": "7"}, "request_id": "req_429"})
    got = qs.TRACKER.snapshot(MODEL)
    assert got.known and got.exhausted and got.retry_after_s == 7.0
    assert ml.COUNTERS.snapshot().get("more.usage_unreported") == 1      # the 200-only guard still did its job


def test_a_request_with_tools_is_never_hinted_even_at_critical_headroom():
    qs.TRACKER.observe(CRIT, status=200, key=MODEL)
    body = turns(1, tools=[tool()])
    out, _, _ = run(body, env={"CHEAPER_LAYER_QUOTA": "on"})
    assert out is body                                    # downgrade is the decision, and it is not ours to apply


def test_the_hint_is_the_last_block_of_the_last_user_turn_and_the_earlier_turns_are_untouched():
    qs.TRACKER.observe(LOW, status=200, key=MODEL)
    body = turns(2, chunk=200, model="claude-haiku-4-5")     # a model the hint may act on (output_budget.thinking_skip)
    out, _, _ = run(body, env={"CHEAPER_LAYER_QUOTA": "on"})
    assert out["messages"][-1]["content"][-1] == {"type": "text", "text": qs.SOFT_STOP_HINT}
    assert all(a is b for a, b in zip(out["messages"][:-1], body["messages"][:-1]))
    assert out["messages"][-1]["content"][:-1] == body["messages"][-1]["content"]


def test_a_fault_in_the_quota_stage_leaves_the_other_stages_working(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("quota stage down")
    monkeypatch.setattr(qs, "pre_forward", boom)
    out, _, _ = run(env={"CHEAPER_LAYER_QUOTA": "on", "CHEAPER_LAYER_BUDGET": "on"})
    assert last_text(out).count(BUDGET) == 1 and ml.COUNTERS.snapshot().get("more.error") == 1


def test_a_fault_in_the_quota_completion_is_counted_and_the_rest_still_records(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("tracker down")
    _, done, _ = run(env={"CHEAPER_LAYER_QUOTA": "shadow", "CHEAPER_LAYER_BUDGET": "on"})
    monkeypatch.setattr(qs, "observe_response", boom)
    done(DONE)
    assert ml.COUNTERS.snapshot().get("more.record_error") == 1
    assert ml.COUNTERS.snapshot().get("budget.observe") == 1
