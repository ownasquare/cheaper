"""await_simplify against its spec (concat set, section 6). It is MEASURE ONLY: a Python `await <constant>` raises
TypeError, so there is no rewrite that keeps behaviour. These tests prove that premise, what is counted, what is left
alone, that the count is kept under the layer's own name, and that every switch turns it off."""
from __future__ import annotations

import asyncio
import gc

import pytest

import await_simplify as layer
import layer_kit as lk
import more_layers

KEY = "CHEAPER_LAYER_AWAIT_SIMPLIFY"
SUM = "await_simplify.sum.measured_await_const"
CONSTANTS = ["5", "-1", "1.5", "'a'", "True", "None", "(1, 2)", "2 + 3", "1 < 2", "not 0", "'a' if 1 else 'b'"]
NOT_CONSTANT = ["x", "f()", "asyncio.sleep(0)", "self.task", "tasks[0]", "asyncio.gather(f(), f())", "(yield)"]


@pytest.fixture(autouse=True)
def _fresh():
    layer.clear_memo()


def body(code: str, lang: str = "python", role: str = "user"):
    text = "look\n```" + lang + "\n" + code + "```\n"
    return {"model": "m", "max_tokens": 8, "messages": [{"role": role, "content": [{"type": "text", "text": text}]}]}


def src(expr: str) -> str:
    # bracketed: `await -1` and `await not 0` are syntax errors without them; the tree is the same
    return "async def g(x):\n    return await (" + expr + ")\n"


@pytest.mark.parametrize("expr", CONSTANTS)
def test_every_counted_constant_await_raises_in_python_so_no_rewrite_keeps_behaviour(expr):
    ns: dict = {}
    exec(src(expr), ns)
    with pytest.raises(TypeError):
        asyncio.run(ns["g"](0))
    r = layer.transform_source(src(expr))
    assert r.changed is False and r.text == src(expr) and r.skipped == {"measured_await_const": 1}


@pytest.mark.parametrize("expr", NOT_CONSTANT)
def test_a_non_constant_await_is_neither_rewritten_nor_counted(expr):
    r = layer.transform_source(src(expr))
    assert r.changed is False and r.text == src(expr) and "measured_await_const" not in r.skipped
    assert "parse" not in r.skipped and "error" not in r.skipped, "the source must really have been read"


@pytest.mark.parametrize("lang", ["js", "javascript", "ts", "typescript", ""])
def test_javascript_and_untagged_fences_are_never_read(lang):
    # `await 5` is legal JavaScript (it evaluates to 5 after a microtask turn): left alone, not counted
    sink = lk.MemorySink()
    b = body("const v = await 5\n", lang=lang)
    out, ctx = layer.pre_forward(b, sink=sink, env={KEY: "on"})
    assert out is b and ctx.result.blocks == 0 and "sums" not in sink.events[-1].detail


def stage(b, env, headers=None):
    booked = []
    before = more_layers.COUNTERS.snapshot().get(SUM, 0)
    out, _, _ = more_layers.apply_more(b, {}, req_headers=headers or {}, session="s", model="claude-opus-5",
                                       record_event=lambda *a, **k: booked.append((a, k)), env=env)
    return out, more_layers.COUNTERS.snapshot().get(SUM, 0) - before, booked


@pytest.mark.parametrize("mode", ["on", "shadow"])
def test_the_count_is_kept_under_the_layers_own_name_and_books_no_saving(mode):
    b = body(src("1") + "\n\nasync def h(x):\n    await (2 + 3)\n    await x\n")
    out, added, booked = stage(b, {KEY: mode})
    assert out is b and added == 2 and booked == []


@pytest.mark.parametrize("env,headers", [
    ({}, None),
    ({KEY: "off"}, None),
    ({KEY: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None),
    ({KEY: "on"}, {"x-cheaper-layers-off": "all"}),
    ({KEY: "on"}, {"x-cheaper-layers-off": "await_simplify"}),
])
def test_every_switch_turns_the_layer_off(env, headers):
    b = body(src("1"))
    out, added, booked = stage(b, env, headers)
    assert out is b and added == 0 and booked == []
    assert layer.pre_forward(b, headers=headers, sink=lk.MemorySink(), env=env) == (b, None)


def test_the_literal_header_skips_the_request():
    sink = lk.MemorySink()
    b = body(src("1"))
    out, _ = layer.pre_forward(b, headers={"x-cheaper-literal": "1"}, sink=sink, env={KEY: "on"})
    assert out is b and sink.events[-1].action == "skip:literal" and "sums" not in sink.events[-1].detail


def test_an_assistant_turn_is_never_read():
    sink = lk.MemorySink()
    b = body(src("1"), role="assistant")
    out, ctx = layer.pre_forward(b, sink=sink, env={KEY: "on"})
    assert out is b and ctx.result.blocks == 0


def test_overhead_p95_stays_under_the_200_ms_limit_on_a_large_body(request):
    big = "".join(f"async def f{i}(x):\n    await x\n    await {i}\n" for i in range(600))
    times = []
    # gc off while timing: the whole suite runs in one process, so a full collection over its heap lands in the samples
    gc.collect()
    gc.disable()
    request.addfinalizer(gc.enable)
    for i in range(40):
        layer.clear_memo()
        sink = lk.MemorySink()
        layer.pre_forward(body(big + f"# {i}\n"), sink=sink, env={KEY: "on"})
        assert sink.events[-1].detail["sums"] == {"measured_await_const": 600}
        times.append(sink.events[-1].overhead_ms)
    assert sorted(times)[int(len(times) * 0.95) - 1] < 200
