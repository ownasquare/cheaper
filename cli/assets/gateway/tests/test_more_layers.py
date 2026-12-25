"""more_layers.apply_more: the adapter in the seam's own shape, without the HTTP route."""

import cache_prefix as cp
import delta_context
import hoist
import more_layers as ml
import prefetch
import pytest
from layer_fixtures import blk, system_blocks, tool, turns

HEAD = dict(system=system_blocks(3000))
HDRS = {"x-api-key": "t", "anthropic-version": "2023-06-01"}
ALL_ON = {"CHEAPER_LAYER_HOIST": "on", "CHEAPER_LAYER_DELTA": "on",
          "CHEAPER_LAYER_BUDGET": "on", "CHEAPER_LAYER_PREFETCH": "shadow"}
USAGE = {"status": 200, "usage_source": "body", "request_id": "req_1", "input_tokens": 50,
         "output_tokens": 10, "cache_read": 3000, "cache_create_5m": 400, "cache_create_1h": 0}


class Rows:
    def __init__(self):
        self.rows = []

    def __call__(self, layer, **kw):
        self.rows.append((layer, kw))


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for mod in (hoist, delta_context, prefetch):
        monkeypatch.setattr(mod, "_DEFAULT", None)
    ml.COUNTERS.reset()
    yield
    ml.COUNTERS.reset()


def call(body, env, rows=None, headers=None, session="s", **kw):
    rows = rows if rows is not None else Rows()
    out, h, done = ml.apply_more(body, HDRS, req_headers=headers or {}, session=session, model="m",
                                 record_event=rows, env=env, **kw)
    return out, h, done, rows


def two(prev, cur, env):
    call(prev, env)
    return call(cur, env)


def test_every_layer_off_is_a_true_noop_with_no_analysis_and_no_counters(monkeypatch):
    monkeypatch.setattr(cp, "analyze", lambda b: (_ for _ in ()).throw(AssertionError("analysed")))
    b = turns(3, **HEAD)
    out, h, done, rows = call(b, {})
    assert out is b and h is HDRS and done(USAGE) is None
    assert done is ml._noop, "off must return the shared no-op, not a per-request closure"
    assert ml.COUNTERS.snapshot() == {} and rows.rows == []


def test_cascade_and_decompose_are_not_part_of_this_seam():
    b = turns(3, **HEAD)
    out, h, done, rows = call(b, {"CHEAPER_LAYER_CASCADE": "on", "CHEAPER_LAYER_DECOMPOSE": "on"})
    assert out is b and ml.COUNTERS.snapshot() == {}


def test_another_provider_family_and_a_bad_body_are_untouched():
    b = turns(3, **HEAD)
    assert call(b, ALL_ON, family="openai")[0] is b
    assert call("not a dict", ALL_ON)[0] == "not a dict"
    assert ml.COUNTERS.snapshot() == {}


def test_the_upstream_headers_are_always_the_callers_own_object():
    for env in ({}, ALL_ON):
        assert call(turns(3, **HEAD), env)[1] is HDRS


def test_budget_hints_a_tool_free_summarize_turn_and_writes_no_ledger_row():
    b = {"model": "claude-haiku-4-5", "max_tokens": 4096, "messages": [{"role": "user", "content": "Please summarize this."}]}
    out, h, done, rows = call(b, {"CHEAPER_LAYER_BUDGET": "on"})
    assert out["messages"][0]["content"].startswith("Please summarize this.\n\nKeep your answer concise")
    assert out["max_tokens"] == 4096 and b["messages"][0]["content"] == "Please summarize this."
    done(USAGE)
    assert ml.COUNTERS.snapshot() == {"budget.apply": 1, "budget.observe": 1,
                                      "budget.out_n.on.summarize": 1, "budget.out_sum.on.summarize": 10}
    assert rows.rows == []                                    # no saving is claimed


def test_budget_keeps_a_count_and_a_sum_of_reported_output_per_group_and_class():
    b = {"model": "claude-haiku-4-5", "max_tokens": 4096, "messages": [{"role": "user", "content": "Please summarize this."}]}
    for env, group in (({"CHEAPER_LAYER_BUDGET": "on"}, "on"), ({"CHEAPER_LAYER_BUDGET": "shadow"}, "shadow")):
        ml.COUNTERS.reset()
        for out_tokens in (10, 30):
            _, _, done, _ = call(b, env)
            done({**USAGE, "output_tokens": out_tokens})
        snap = ml.COUNTERS.snapshot()
        assert snap[f"budget.out_n.{group}.summarize"] == 2
        assert snap[f"budget.out_sum.{group}.summarize"] == 40       # the two means are one division away
    ml.COUNTERS.reset()
    _, _, done, _ = call(b, {"CHEAPER_LAYER_BUDGET": "on"})
    done({**USAGE, "output_tokens": None})
    assert not any(k.startswith("budget.out_") for k in ml.COUNTERS.snapshot()), "unknown stays unknown"


def test_two_cache_layers_mark_the_second_call_and_one_row_is_written_to_the_later_layer():
    env = {"CHEAPER_LAYER_HOIST": "on", "CHEAPER_LAYER_DELTA": "on"}
    out, h, done, rows = two(turns(3, **HEAD), turns(4, **HEAD), env)
    assert cp.count_breakpoints(out) == 2
    done(USAGE)
    (layer, kw), = rows.rows
    assert layer == "delta"                                   # one cache read, credited once
    assert kw["tokens_avoided"] == 2750 and kw["tokens_spent"] == 0   # claude-sonnet-5-5: catalog read ratio 0.05
    assert kw["token_class"] == "in_tok" and kw["basis"] == "net_cache_estimate"
    assert kw["request_id"] == "req_1" and kw["session"] == "s" and kw["model"] == "m"
    assert kw["detail"]["observed"]["cache_read"] == 3000 and kw["detail"]["marked"] is True
    snap = ml.COUNTERS.snapshot()
    assert snap["delta.recorded"] == 1 and snap["hoist.observe_shared"] == 1


def test_hoist_alone_writes_its_own_row():
    out, h, done, rows = two(turns(3, **HEAD), turns(4, **HEAD), {"CHEAPER_LAYER_HOIST": "on"})
    done(USAGE)
    assert [layer for layer, _ in rows.rows] == ["hoist"]


def test_a_net_loss_is_spend_not_a_negative_saving():
    out, h, done, rows = two(turns(3, **HEAD), turns(4, **HEAD), {"CHEAPER_LAYER_DELTA": "on"})
    done({**USAGE, "cache_read": 0, "cache_create_5m": 4000})
    (_, kw), = rows.rows
    assert kw["tokens_avoided"] == 0 and kw["tokens_spent"] == 1000


@pytest.mark.parametrize("usage", [
    {**USAGE, "usage_source": "estimate"}, {**USAGE, "status": 429}, {}, None, "x"])
def test_unreported_or_failed_calls_write_nothing(usage):
    out, h, done, rows = two(turns(3, **HEAD), turns(4, **HEAD), {"CHEAPER_LAYER_DELTA": "on"})
    done(usage)
    assert rows.rows == [] and ml.COUNTERS.snapshot().get("more.usage_unreported") == 1


def test_a_shadow_pair_records_the_control_group_with_no_estimate_and_no_row():
    out, h, done, rows = two(turns(3, **HEAD), turns(4, **HEAD),
                             {"CHEAPER_LAYER_HOIST": "shadow", "CHEAPER_LAYER_DELTA": "shadow"})
    assert cp.count_breakpoints(out) == 0
    done(USAGE)
    assert rows.rows == [] and ml.COUNTERS.snapshot()["delta.observe"] == 1


def test_a_failing_ledger_write_is_counted_and_never_raised():
    def boom(layer, **kw):
        raise RuntimeError("ledger down")
    out, h, done, _ = two(turns(3, **HEAD), turns(4, **HEAD), {"CHEAPER_LAYER_DELTA": "on"})
    out, h, done = ml.apply_more(turns(5, **HEAD), HDRS, req_headers={}, session="s", model="m",
                                 record_event=boom, env={"CHEAPER_LAYER_DELTA": "on"})
    done(USAGE)
    assert ml.COUNTERS.snapshot().get("more.record_error", 0) == 1
