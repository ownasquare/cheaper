"""more_layers, second half: order, the trim interaction, kill switches, and fail-open."""

import cache_prefix as cp
import delta_context
import hoist
import more_layers as ml
import output_budget
import prefetch
import pytest
from layer_fixtures import blk, system_blocks

CC = {"type": "ephemeral"}
ENV3 = {"CHEAPER_LAYER_HOIST": "on", "CHEAPER_LAYER_DELTA": "on", "CHEAPER_LAYER_BUDGET": "on"}
HDRS = {"x-api-key": "t"}


def conv(k, chunk=2500):
    """Every user turn asks to summarise, so the budget layer is eligible on every call."""
    msgs = []
    for i in range(k):
        msgs.append({"role": "user", "content": [blk(f"Please summarize part {i}. " + "x" * chunk)]})
        msgs.append({"role": "assistant", "content": [blk(f"a{i} " + "y" * chunk)]})
    msgs.append({"role": "user", "content": [blk(f"Please summarize part {k}. " + "x" * chunk)]})
    # Thinking off: `budget` stands down on a model that can think unasked (output_budget.py).
    return {"model": "claude-sonnet-5-5", "max_tokens": 4096, "system": system_blocks(3000), "thinking": {"type": "disabled"},
            "messages": msgs}


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    for mod in (hoist, delta_context, prefetch):
        monkeypatch.setattr(mod, "_DEFAULT", None)
    ml.COUNTERS.reset()
    seen = []
    orig = ml._Sink.record

    def spy(self, ev):
        seen.append(ev)
        return orig(self, ev)
    monkeypatch.setattr(ml._Sink, "record", spy)
    yield seen
    ml.COUNTERS.reset()


def run(body, env, headers=None, session="s"):
    return ml.apply_more(body, HDRS, req_headers=headers or {}, session=session, model="m",
                         record_event=lambda *a, **k: None, env=env)


def test_the_marker_is_on_the_clients_block_and_the_hint_follows_it_uncached():
    run(conv(3), ENV3)
    out, h, done = run(conv(4), ENV3)
    last = out["messages"][-1]["content"]
    assert len(last) == 2 and last[0]["cache_control"] == CC and last[0]["text"].startswith("Please summarize part 4.")
    assert last[1]["text"].startswith("Keep your answer concise") and "cache_control" not in last[1]
    assert out["system"][-1]["cache_control"] == CC and cp.count_breakpoints(out) == 2
    assert out["max_tokens"] == 4096


def test_our_own_hint_never_breaks_the_next_calls_stable_prefix(fresh):
    for k in (3, 4, 5):
        run(conv(k), ENV3)
    deltas = [e for e in fresh if e.layer == "delta"]
    assert [e.action for e in deltas] == ["skip:first_call", "apply", "apply"]
    assert deltas[2].detail["pure_append"] is True            # the hint did not enter any digest
    assert deltas[2].detail["stable_segments"] == 1 + 2 * 4 + 1


def test_a_trim_edit_on_the_body_keeps_the_cache_layers_out_but_not_budget():
    env = ENV3
    run(conv(3), env)
    cur = conv(4)
    cur["context_management"] = {"edits": [{"type": "clear_tool_uses_20250919"}]}
    out, h, done = run(cur, env)
    assert cp.count_breakpoints(out) == 0
    assert out["messages"][-1]["content"][-1]["text"].startswith("Keep your answer concise")
    assert ml.COUNTERS.snapshot()["more.cache_skipped_trim_active"] == 1


def test_per_request_headers_reach_the_layers_and_win_over_the_environment():
    run(conv(3), ENV3)
    out, _, _ = run(conv(4), ENV3, headers={"x-cheaper-layers-off": "budget, delta"})
    assert cp.count_breakpoints(out) == 1                      # only hoist's
    assert not out["messages"][-1]["content"][-1]["text"].startswith("Keep your answer")
    out, _, _ = run(conv(5), ENV3, headers={"x-cheaper-layers-off": "all"})
    assert out["messages"][-1]["content"][-1]["text"].startswith("Please summarize")
    out, _, _ = run(conv(6), ENV3, headers={"x-cheaper-output-budget": "off"})
    assert not out["messages"][-1]["content"][-1]["text"].startswith("Keep your answer")


def test_prefetch_only_observes_and_never_touches_the_body(fresh):
    b = conv(3)
    out, h, done = run(b, {"CHEAPER_LAYER_PREFETCH": "shadow"})
    assert out is b and h is HDRS
    assert [e.layer for e in fresh] == ["prefetch"] and fresh[0].action == "noop"


def test_a_layer_that_raises_fails_open_to_the_callers_own_objects(monkeypatch):
    monkeypatch.setattr(output_budget, "pre_forward",
                        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    b = conv(3)
    out, h, done = run(b, ENV3)
    assert out is b and h is HDRS and done({"status": 200}) is None
    assert ml.COUNTERS.snapshot()["more.error"] == 1


def test_a_fault_in_one_stage_does_not_stop_the_others(monkeypatch):
    monkeypatch.setattr(cp, "analyze", lambda b: (_ for _ in ()).throw(RuntimeError("boom")))
    b = conv(3)
    out, h, done = run(b, {"CHEAPER_LAYER_BUDGET": "on", "CHEAPER_LAYER_DELTA": "on"})
    assert out is not b and out["messages"][-1]["content"][-1]["text"].startswith("Keep your answer")
    assert cp.count_breakpoints(out) == 0 and ml.COUNTERS.snapshot()["more.error"] == 1
