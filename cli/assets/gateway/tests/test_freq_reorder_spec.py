"""Spec conformance for freq_reorder (rstrip set, section 5). Verdicts: the "Spec conformance" section of
docs/infra-savings/2026-12-21-freq-reorder.md. The layer is imported as the gateway registers it: nothing is
patched into `layer_kit.LAYERS`."""
from __future__ import annotations

import copy
import logging
import math

import pytest

import context_advice as ca
import features as F
import freq_reorder as m
import layer_kit as lk
import more_layers as ml

MODE = "CHEAPER_LAYER_FREQ_REORDER"
ON = {MODE: "on"}
LOCAL = {MODE: "on", "CHEAPER_FREQ_REORDER_LOCAL_HISTORY": "1", "CHEAPER_FREQ_REORDER_MIN_N": "2"}


@pytest.fixture(autouse=True)
def _fresh_history():
    m.LOCAL.clear()
    yield
    m.LOCAL.clear()


def words(prefix, n=30):
    return " ".join("%s%03d" % (prefix, i) for i in range(n))


SEGS = (words("sa"), words("sb"), words("sc"))


def body(segs=SEGS, first="begin work now", reply="ok", last="last question"):
    return {"model": "claude-sonnet-5-5", "max_tokens": 8,
            "system": [{"type": "text", "text": t} for t in segs],
            "messages": [{"role": "user", "content": first}, {"role": "assistant", "content": reply},
                         {"role": "user", "content": last}]}


def rates(values, segs=SEGS):
    table = {ca.sha12(t): r for t, r in zip(segs, values)}

    def provider(kind, key):
        r = table.get(key.rsplit(":", 1)[-1]) if kind == "ref_rate" else None
        return None if r is None else {"n": 100, "rate": r}
    return provider


def run(b, env=ON, **kw):
    sink = lk.MemorySink()
    out, ctx = m.pre_forward(b, headers=kw.pop("headers", None), session="s", sink=sink, env=env, **kw)
    return out, ctx, sink


def slots(ctx):
    """{source index: advised slot} of the segments the layer says would move."""
    return {i: int(why.rsplit("=", 1)[1]) for i, _, why in ctx.advice.marked}


def test_the_layer_is_registered_as_shipped_and_off_by_default():
    assert "freq_reorder" in lk.LAYERS and "freq_reorder" in F.BY_ID
    assert lk.layer_mode("freq_reorder", env={}) == "off"


def test_a_high_rate_segment_moves_forward_and_a_low_rate_one_does_not():
    _, ctx, _ = run(body(), history_provider=rates((0.1, 0.9, 0.5)))
    moved = slots(ctx)
    assert ctx.advice.detail["order"] == [1, 2, 0]
    assert moved[1] < 1                      # the most referenced segment goes forward
    assert moved[0] > 0                      # the least referenced one goes back, never forward


@pytest.mark.parametrize("marker", ["[position]", "[keep]", "[required]"])
def test_a_position_marker_anywhere_in_a_long_segment_pins_it(marker):
    pinned = words("lg", 800) + " " + marker + " " + words("lh", 400)
    assert marker not in ca._probe(pinned)                     # the engine's two-ends probe misses it
    segs = (pinned, SEGS[1], SEGS[2])
    _, ctx, _ = run(body(segs), history_provider=rates((0.9, 0.1, 0.5), segs))
    assert ctx.advice.detail["order"] == [2, 1] and 0 not in slots(ctx)


def test_the_original_order_and_prefix_cost_are_recorded_and_the_body_is_untouched():
    b = body()
    before = copy.deepcopy(b)
    out, ctx, sink = run(b, history_provider=rates((0.9, 0.1, 0.5)))
    assert out is b and b == before
    d = sink.events[0].detail
    assert d["original_order"] == [0, 1, 2] and d["order"] == [0, 2, 1]
    blocks, _ = ca.split_blocks(b, allow_system=True)
    assert d["est_prefix_tokens_invalidated"] == sum(x.tokens for x in blocks[1:])
    assert d["est_prefix_tokens_invalidated"] < sum(x.tokens for x in blocks)
    ev = sink.events[0]
    assert ev.applied is False and ev.est_tokens_avoided is None


def test_local_history_is_off_unless_opted_in():
    for _ in range(3):
        _, _, sink = run(body(), env={MODE: "on", "CHEAPER_FREQ_REORDER_MIN_N": "1"})
        assert sink.events[0].action == "skip:no_history"
    assert not m.LOCAL._seen


def test_local_history_counts_a_conversation_once_and_moves_the_referenced_segment():
    one = body(first="first conversation", reply="using sb000 sb001 now")
    for _ in range(3):                                          # a resend is the same conversation
        _, _, sink = run(one, env=LOCAL)
    assert sink.events[0].action == "skip:history_too_small"
    run(body(first="second conversation", reply="using sb002 sb003 now"), env=LOCAL)
    _, ctx, sink = run(body(first="third conversation"), env=LOCAL)
    assert ctx.advice.detail["history"] == "local_lexical_reference"
    assert ctx.advice.detail["order"] == [1, 0, 2] and slots(ctx) == {1: 0, 0: 1}


def test_local_history_is_bounded_and_holds_no_text(monkeypatch):
    monkeypatch.setattr(m, "MAX_KEYS", 2)
    monkeypatch.setattr(m, "MAX_CONVERSATIONS", 2)
    store = m.LocalHistory()
    for key in ("k1", "k2", "k3"):
        for conv in ("c1", "c2", "c3"):
            store.observe(key, conv, True)
    assert list(store._seen) == ["k2", "k3"] and list(store._seen["k3"]) == ["c2", "c3"]
    assert store("ref_rate", "k3") == {"n": 2, "rate": 1.0}
    assert store("relevance", "k3") is None and store("ref_rate", "k1") is None
    run(body(), env=LOCAL)
    held = repr(m.LOCAL._seen)
    assert m.LOCAL._seen and "sa000" not in held and "begin work" not in held


def test_a_reorder_is_logged_through_apply_more_with_no_token_saving(caplog):
    rows: list = []

    def call(b):
        return ml.apply_more(b, {}, req_headers={}, session="s", model=b["model"],
                             record_event=lambda *a, **k: rows.append((a, k)), env=LOCAL)

    for name in ("first", "second"):
        call(body(first=name + " conversation", reply="using sb000 sb001 now"))
    before = ml.COUNTERS.snapshot().get("freq_reorder.advise", 0)
    b = body(first="third conversation")
    caplog.clear()
    out, _, _ = call(b)                                         # no level is raised: it must show by default
    assert out == body(first="third conversation")
    assert ml.COUNTERS.snapshot().get("freq_reorder.advise", 0) == before + 1
    lines = [r.getMessage() for r in caplog.records
             if r.name == "cheaper.freq_reorder" and r.levelno >= logging.WARNING]
    assert len(lines) == 1 and "original=[0, 1, 2]" in lines[0] and "advised=[1, 0, 2]" in lines[0]
    assert "sb000" not in lines[0]
    assert rows == []                                           # a reorder saves nothing: no ledger row


@pytest.mark.parametrize("env, headers, action", [
    ({}, None, None),
    ({MODE: "off"}, None, None),
    ({MODE: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None, None),
    (ON, {"x-cheaper-layers-off": "freq_reorder"}, None),
    (ON, {"x-cheaper-layers-off": "all"}, None),
    (ON, {"x-cheaper-literal": "1"}, "skip:literal"),
])
def test_every_kill_switch_stops_it(env, headers, action):
    env = dict(env, CHEAPER_FREQ_REORDER_LOCAL_HISTORY="1")
    out, ctx, sink = run(body(), env=env, headers=headers, history_provider=None)
    assert [e.action for e in sink.events] == ([action] if action else [])
    assert ctx is None or ctx.advice.marked == []
    assert not m.LOCAL._seen


def test_overhead_stays_under_200ms_p95():
    segs = tuple(words("p%02d" % i, 60) for i in range(20))
    b = body(segs)
    b["messages"] = []
    for turn in range(60):
        b["messages"].append({"role": "user", "content": "topic %d %s" % (turn, words("q%02d" % turn, 40))})
        b["messages"].append({"role": "assistant", "content": words("r%02d" % turn, 120) + " " + words("p01", 5)})
    b["messages"].append({"role": "user", "content": "last question"})
    times = []
    for _ in range(40):
        with lk.timed() as t:
            run(b, env=LOCAL)
        times.append(t.ms)
    assert len(times) == 40
    ordered = sorted(times)
    assert ordered[math.ceil(0.95 * len(times)) - 1] < 200.0, "ms, sorted: %s" % [round(x) for x in ordered]
