"""mirostat_eta_adapt against spec sections 3 and 8 of docs/infra-savings/2026-12-21-lstrip-set-spec.md.

What test_sampling_plan_layers.py does not pin for this layer: the floor under an override, what the live
stage (`more_layers.apply_more`) really does, the kill switches there, stored text, critical classes,
separate savings fields, latency and imports.
"""

import ast
import json
from pathlib import Path

import pytest

import layer_kit as lk
import mirostat_eta_adapt as m
import more_layers

H = {"anthropic-version": "2023-06-01"}
JSON_ASK = "Return exactly valid JSON."
POEM = "Write a short poem about autumn."
GEN = "Write a function that parses a CSV line. Return exactly the code in one ```python block."
MODE = "CHEAPER_LAYER_MIROSTAT_ETA_ADAPT"
FLOOR = "CHEAPER_MIROSTAT_ETA_ADAPT_FLOOR"
SENTINEL = "SENTINEL-PROMPT-TEXT-12345"


def body(text=JSON_ASK, **kw):
    b = {"model": "claude-haiku-4-5", "max_tokens": 512, "messages": [{"role": "user", "content": text}]}
    b.update(kw)
    return b


def pre(b, env, **kw):
    sink = lk.MemorySink()
    out, ctx = m.pre_forward(b, env=env, headers=H, sink=sink, **kw)
    return out, ctx, sink


# ------------------------------------------------------------------ section 3.3: never below 0.01


@pytest.mark.parametrize("floor", ["0", "0.001", "-5", " 0.0 "])
def test_a_floor_override_cannot_lower_eta_below_001(floor):
    env = {MODE: "shadow", FLOOR: floor}
    assert m.plan(body(), env).would_set == 0.01
    out, ctx, sink = pre(body(), env)
    assert sink.events[0].detail["would_set"] == 0.01 and sink.events[0].detail["bound"] == 0.01


def test_a_floor_override_may_raise_the_floor():
    env = {MODE: "shadow", FLOOR: "0.05"}
    assert m.plan(body(), env).would_set == 0.05
    out, ctx, sink = pre(body(), env)
    assert sink.events[0].detail["would_set"] == 0.05


def test_the_floor_holds_when_the_process_environment_is_read(monkeypatch):
    monkeypatch.setenv(FLOOR, "0")
    monkeypatch.setenv(MODE, "shadow")
    assert m.plan(body()).would_set == 0.01
    out, ctx, sink = pre(body(), None)
    assert sink.events[0].detail["would_set"] == 0.01


def test_a_value_already_under_the_floor_is_not_raised():
    p = m.plan(body(), {"CHEAPER_MIROSTAT_ETA_ADAPT_BASELINE": "0.005"})
    assert p.reason == "at_bound" and p.would_set is None


# ------------------------------------------------------------------ the live stage


def stage(b, env, headers=H):
    """`apply_more` as app.py calls it; returns (body out, counter deltas, ledger rows, on_complete)."""
    rows = []
    before = dict(more_layers.COUNTERS.snapshot())
    out, _h, done = more_layers.apply_more(
        b, {}, req_headers=headers, session="s1", model=b["model"],
        record_event=lambda *a, **k: rows.append((a, k)), env=env)

    def delta():
        now = more_layers.COUNTERS.snapshot()
        return {k: v - before.get(k, 0) for k, v in now.items()
                if k.startswith(m.LAYER) and v != before.get(k, 0)}
    return out, delta, rows, done


USAGE = {"status": 200, "usage_source": "body", "input_tokens": 10, "output_tokens": 7}


def test_the_live_stage_writes_nothing_even_in_on():
    b = body()
    before = json.dumps(b, sort_keys=True)
    out, delta, rows, done = stage(b, {MODE: "on"})
    assert out is b and json.dumps(b, sort_keys=True) == before and "mirostat_eta" not in out
    assert delta() == {m.LAYER + ".shadow": 1}
    done(USAGE)
    assert rows == []          # no ledger row: no tokens or dollars avoided, nothing blended into routing


def test_the_live_stage_counts_an_open_ended_request_as_skipped():
    out, delta, rows, done = stage(body(POEM), {MODE: "on"})
    assert delta() == {m.LAYER + ".skip:not_deterministic": 1}


@pytest.mark.parametrize("env,headers", [
    ({}, H),
    ({MODE: "off"}, H),
    ({MODE: "on", "CHEAPER_LAYERS_DISABLE": "1"}, H),
    ({MODE: "on"}, dict(H, **{"x-cheaper-layers-off": m.LAYER})),
    ({MODE: "on"}, dict(H, **{"x-cheaper-layers-off": "all"})),
])
def test_every_kill_switch_holds_in_the_live_stage(env, headers):
    b = body()
    out, delta, rows, done = stage(b, env, headers)
    assert out is b and delta() == {} and rows == []


# ------------------------------------------------------------------ what is withheld, stored and claimed


def test_a_deterministic_code_request_is_withheld_as_critical():
    out, ctx, sink = pre(body(GEN), {MODE: "on"}, allow_write=True)
    ev = sink.events[0]
    assert ev.action == "skip:critical_class" and ev.detail["critical_withheld"] is True
    assert ev.detail["would_set"] == 0.01 and out.get("mirostat_eta") is None


def test_no_prompt_text_reaches_an_event():
    b = body(JSON_ASK + " " + SENTINEL, system="house rules " + SENTINEL)
    b["messages"] = [{"role": "user", "content": "earlier " + SENTINEL},
                     {"role": "assistant", "content": SENTINEL}] + b["messages"]
    assert SENTINEL in json.dumps(b)
    out, ctx, sink = pre(b, {MODE: "shadow"})
    m.post_usage(ctx, {"output_tokens": 3}, sink=sink)
    assert len(sink.events) == 2
    for ev in sink.events:
        assert SENTINEL not in repr(ev.to_dict())


def test_tokens_avoided_stays_unknown():
    out, ctx, sink = pre(body(), {MODE: "shadow"})
    m.post_usage(ctx, {"output_tokens": 3}, sink=sink)
    assert [e.est_tokens_avoided for e in sink.events] == [None, None]


# ------------------------------------------------------------------ section 8


def test_p95_added_latency_is_under_200_ms():
    turn = {"role": "user", "content": "x" * 5000}
    b = body()
    b["messages"] = [turn, {"role": "assistant", "content": "y" * 5000}] * 100 + b["messages"]
    sink = lk.MemorySink()
    times = []
    for _ in range(40):
        with lk.timed() as t:
            m.pre_forward(b, env={MODE: "shadow"}, headers=H, sink=sink)
        times.append(t.ms)
    assert sink.events[-1].action == "shadow"
    assert lk.p95(times) < 200.0


def test_the_module_imports_no_routing_fingerprint_or_effort_code():
    names = set()
    for node in ast.walk(ast.parse(Path(m.__file__).read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            names.add(node.module)
    assert names == {"__future__", "os", "typing", "layer_kit", "sampling_plan"}
