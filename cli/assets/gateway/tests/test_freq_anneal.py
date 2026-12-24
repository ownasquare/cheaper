"""freq_anneal against its spec (concat set, section 3). Docs: docs/infra-savings/2026-12-21-freq-anneal.md.

The shared engine is covered by test_sampling_plan_layers.py; these are this layer's own guarantees.
"""

import json

import pytest

import freq_anneal as fa
import layer_kit as lk
import more_layers

H = {"anthropic-version": "2023-06-01"}
NAME = "CHEAPER_LAYER_FREQ_ANNEAL"


def body(turns, last="Write a short poem about autumn.", **kw):
    msgs = []
    for i in range(turns - 1):
        msgs += [{"role": "user", "content": "turn %d" % i}, {"role": "assistant", "content": "ok"}]
    msgs.append({"role": "user", "content": last})
    b = {"model": "claude-haiku-4-5", "max_tokens": 512, "messages": msgs}
    b.update(kw)
    return b


def plan(turns, **env):
    return fa.plan(body(turns), {"CHEAPER_FREQ_ANNEAL_%s" % k: str(v) for k, v in env.items()})


def test_short_session_keeps_its_penalty_and_each_later_turn_adds_one_step():
    for turns in (1, 6):
        p = plan(turns)
        assert not p.apply and p.would_set is None and p.reason == "below_threshold", turns
    assert [plan(t).would_set for t in (7, 8, 9)] == [0.03, 0.06, 0.09]
    assert plan(8, TURNS=7).would_set == 0.03            # the threshold is configurable


@pytest.mark.parametrize("cfg", [{}, {"CAP": 2}, {"STEP": 5}, {"CAP": 2, "STEP": 5}, {"CAP": 2, "BASELINE": 0.99}])
def test_no_configuration_plans_a_penalty_above_one(cfg):
    p = plan(60, **cfg)
    assert p.apply and p.would_set == 1.0 and p.detail["bound"] == 1.0, p


def test_a_lower_cap_holds_and_a_value_at_or_above_one_is_not_moved():
    assert plan(60, CAP=0.5).would_set == 0.5
    for base in (1.0, 1.5):
        p = plan(60, CAP=2, BASELINE=base)
        assert not p.apply and p.reason == "at_bound" and p.would_set is None, base


@pytest.mark.parametrize("mode", ["shadow", "on"])
def test_the_request_is_unchanged_byte_for_byte_and_the_original_stays_for_retry(mode):
    b = body(9)
    before = json.dumps(b)
    sink = lk.MemorySink()
    out, ctx = fa.pre_forward(b, env={NAME: mode}, headers=H, sink=sink, allow_write=True)
    assert out is b and json.dumps(out) == before and not ctx.applied
    assert fa.retry_body(ctx) is b
    ev = sink.events[0]
    assert ev.layer == "freq_anneal" and ev.detail["would_set"] == 0.09 and ev.detail["to"] is None
    assert ev.est_tokens_avoided is None


def test_the_callers_value_and_code_requests_are_left_alone():
    p = fa.plan(body(9, frequency_penalty=0.4), {})
    assert p.reason == "client_value" and p.would_set is None
    code = "Write a function that parses a CSV line. Return exactly the code in one ```python block."
    p = fa.plan(body(9, last=code), {})
    assert not p.apply and p.reason == "critical_class"


def through_the_stage(env, headers=H):
    """apply_more as app.py calls it; returns what left it and every counter and ledger row it made."""
    b, rows = body(9), []
    before = more_layers.COUNTERS.snapshot()
    out, _, done = more_layers.apply_more(
        b, dict(headers), req_headers=headers, session="s", model="claude-haiku-4-5",
        record_event=lambda *a, **k: rows.append((a, k)), env=env)
    done({"input_tokens": 100, "output_tokens": 10})
    after = more_layers.COUNTERS.snapshot()
    grew = {k for k, v in after.items() if v != before.get(k)}
    return b, out, rows, grew


def test_the_gateway_stage_records_it_under_its_own_name_and_books_no_saving():
    for mode in ("shadow", "on"):
        b, out, rows, grew = through_the_stage({NAME: mode})
        assert out is b and json.dumps(out) == json.dumps(body(9)), mode
        assert "freq_anneal.shadow" in grew and rows == [], (mode, grew, rows)


@pytest.mark.parametrize("env,headers", [
    ({}, H),
    ({NAME: "off"}, H),
    ({NAME: "on", "CHEAPER_LAYERS_DISABLE": "1"}, H),
    ({NAME: "on"}, dict(H, **{"x-cheaper-layers-off": "freq_anneal"})),
])
def test_every_kill_switch_stops_the_layer_in_the_gateway_stage(env, headers):
    b, out, rows, grew = through_the_stage(env, headers)
    assert out is b and rows == [] and not [k for k in grew if k.startswith("freq_anneal")], grew


def test_the_layer_stays_far_inside_the_latency_budget_on_a_long_session():
    b = body(9)
    b["messages"] = [{"role": "user", "content": "x" * 3000}, {"role": "assistant", "content": "y" * 3000}] * 200 \
        + b["messages"]
    ms = []
    for _ in range(40):
        with lk.timed() as t:
            fa.pre_forward(b, env={NAME: "shadow"}, headers=H, sink=lk.MemorySink())
        ms.append(t.ms)
    assert sorted(ms)[37] < 200.0, sorted(ms)[-5:]
