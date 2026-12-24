"""code_layer: the shared engine behind the local code-text layers (fences, request walk, memo, modes).

The toy transform shortens the literal "aaaa" to "a", so every behaviour of the engine can be shown
without any layer's own rules. Layer-specific rules are tested in each layer's own file."""
from __future__ import annotations

import pytest

import code_layer as cl
import layer_kit as lk

NAME = "toy_layer"
FENCE = "intro\n```python\nv = 'aaaa'\n```\nafter\n"


def toy(src):
    n = src.count("aaaa")
    return src.replace("aaaa", "a"), n, {}


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    if NAME not in lk.LAYERS:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + (NAME,))


def make(**kw):
    return cl.CodeLayer(NAME, kw.pop("fn", toy), needles=kw.pop("needles", ("aaaa",)), **kw)


def body(text, role="user", block_type="text"):
    return {"model": "m", "max_tokens": 8,
            "messages": [{"role": role, "content": [{"type": block_type, "text": text, "content": text}]}]}


def test_python_fence_is_rewritten_and_prose_is_not():
    r = make().process_text(FENCE)
    assert r.changed and r.edits == 1 and r.chars_removed == 3
    assert r.text == "intro\n```python\nv = 'a'\n```\nafter\n"
    plain = "the word aaaa in prose\n```text\naaaa\n```\n"
    assert make().process_text(plain).changed is False


def test_only_user_and_system_text_blocks_are_read():
    layer = make()
    assert layer.process_body(body(FENCE))[1].changed is True
    assert layer.process_body(body(FENCE, role="assistant"))[1].changed is False
    tr = {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": FENCE}]}]}
    assert layer.process_body(tr)[1].changed is False
    out, agg = layer.process_body({**body("x"), "system": FENCE})
    assert agg.changed and out["system"] != FENCE


def test_untouched_body_is_the_callers_own_object():
    b = body("nothing here")
    out, agg = make().process_body(b)
    assert out is b and agg.changed is False


def test_a_fault_growth_or_invalid_output_returns_the_original():
    def boom(src):
        raise RuntimeError("x")
    assert make(fn=boom).process_text(FENCE).changed is False
    assert make(fn=lambda s: (s + "aaaa", 1, {})).process_text(FENCE).skipped.get("no_gain") == 1
    assert make(fn=lambda s: ("def (:", 1, {})).process_text(FENCE).changed is False


def test_a_short_block_is_skipped_by_min_block_chars():
    r = make(min_block_chars=500).process_text(FENCE)
    assert r.changed is False and r.skipped.get("short_block") == 1


def test_the_memo_makes_the_output_pure_and_runs_the_transform_once():
    calls = []

    def counting(src):
        calls.append(1)
        return toy(src)

    layer = make(fn=counting)
    first, second = layer.process_text(FENCE), layer.process_text(FENCE)
    assert first.text == second.text and len(calls) == 1
    layer.clear_memo()
    layer.process_text(FENCE)
    assert len(calls) == 2


def run(mode, headers=None, text=FENCE):
    sink = lk.MemorySink()
    b = body(text)
    out, ctx = make().pre_forward(b, headers=headers, sink=sink, session="s1",
                                  env={"CHEAPER_LAYER_" + NAME.upper(): mode})
    return b, out, ctx, sink.events


def test_off_reads_nothing_and_records_nothing():
    b, out, ctx, events = run("off")
    assert out is b and ctx is None and events == []


def test_shadow_records_the_estimate_but_never_changes_the_body():
    b, out, ctx, events = run("shadow")
    assert out is b and ctx.applied is False and ctx.result.changed is True
    ev = events[0]
    assert ev.action == "shadow" and ev.est_tokens_avoided == 0 and ev.est_basis == cl.BASIS
    assert ev.detail["edits"] == 1 and "aaaa" not in str(ev.detail)


def test_on_applies_and_the_event_holds_counts_not_prompt_text():
    b, out, ctx, events = run("on")
    assert ctx.applied is True and out is not b
    assert out["messages"][0]["content"][0]["text"] == "intro\n```python\nv = 'a'\n```\nafter\n"
    assert events[0].action == "apply" and events[0].detail["chars_removed"] == 3


def test_the_literal_header_and_the_kill_header_both_stop_it():
    _, out, ctx, events = run("on", headers={cl.LITERAL_HEADER: "1"})
    assert ctx.applied is False and events[0].action == "skip:literal"
    b, out, ctx, events = run("on", headers={lk.KILL_HEADER: "all"})
    assert out is b and ctx is None
