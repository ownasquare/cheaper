"""while_else_simplify against the owner's join-collapse spec, section 6 and sections 7 and 8.

The spec's named test (a constant while-else is simplified, a non-constant one is left intact), the 70-token floor, the
`while(` spelling, the per-block work bound, the kill switches and the logged saving. The engine behaviour (break rules,
scope effects, exact-span proof) is covered by test_const_branch_layers.py."""
from __future__ import annotations

import json

import pytest

import layer_kit as lk
import while_else_simplify as w

# Comment padding that clears the floor and holds neither "while" nor a construct.
PAD = "# " + "x" * 260 + "\n"
CONSTANT = "def f(x):\n    while 0:\n        x += 1\n    else:\n        x = x * 2\n    return x\n"
NOT_CONSTANT = "def f(x):\n    while x > 0:\n        x -= 1\n    else:\n        x = 9\n    return x\n"
KEY = "CHEAPER_LAYER_WHILE_ELSE_SIMPLIFY"
NAME = "while_else_simplify"


@pytest.fixture(autouse=True)
def _fresh():
    w.clear_memo()


def _run(src, arg):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    return ns["f"](arg)


def _fence(code):
    return "look\n```python\n" + code + "```\n"


def _body(code):
    return {"model": "m", "max_tokens": 8,
            "messages": [{"role": "user", "content": [{"type": "text", "text": _fence(code)}]}]}


def test_a_constant_while_else_is_simplified_and_a_non_constant_one_is_left_intact():
    src = PAD + CONSTANT
    r = w.transform_source(src)
    assert r.changed and "while" not in r.text and "else" not in r.text and "x += 1" not in r.text
    for x in (0, 3):
        assert _run(r.text, x) == _run(src, x)
    keep = PAD + NOT_CONSTANT
    r = w.transform_source(keep)
    assert r.changed is False and r.text == keep and "short_block" not in r.skipped


@pytest.mark.parametrize("cond", ["x", "f()", "x == 0", "len(()) == 0", "not x"])
def test_every_non_constant_condition_is_left_intact(cond):
    src = PAD + "def g(x, f):\n    while %s:\n        x -= 1\n    else:\n        x = 9\n    return x\n" % cond
    r = w.transform_source(src)
    assert r.changed is False and r.text == src


def _exactly(n):
    """A block of exactly `n` characters holding one constant while-else."""
    core = "while 0:\n    a = 1\nelse:\n    a = 2\n"
    return "#" + "x" * (n - len(core) - 2) + "\n" + core


def test_the_floor_is_70_estimated_tokens():
    assert w.MIN_BLOCK_CHARS == 245 and int(245 / 3.5) == 70
    under, at = _exactly(244), _exactly(245)
    assert (len(under), len(at)) == (244, 245)
    r = w.transform_source(under)
    assert r.changed is False and r.skipped.get("short_block") == 1
    assert w.transform_source(at).changed is True


@pytest.mark.parametrize("head", ["while(0):", "while (0):", "while\t0:"])
def test_every_spelling_of_the_keyword_passes_the_needle(head):
    code = PAD + CONSTANT.replace("while 0:", head)
    text = _fence(code)
    r = w.process_text(text)          # process_text runs the needle check; transform_source does not
    assert r.changed and "while" not in r.text, head


def test_a_block_over_the_work_bound_is_left_whole():
    one = "def g%d(x):\n    while 0:\n        x += 1\n    else:\n        x = 2\n    return x\n"
    many = "".join(one % i for i in range(40)) + "# " + "y" * 4000 + "\n"
    assert 40 * len(many) > w.MAX_WORK_CHARS
    r = w.transform_source(many)
    assert r.changed is False and r.text == many and r.skipped == {"work_bound": 1}
    few = "".join(one % i for i in range(3))
    r = w.transform_source(PAD + few)
    assert r.changed and r.edits == 3


def test_the_layer_is_registered_and_on_applies():
    assert NAME in lk.LAYERS          # an unregistered layer reads as off and would pass every kill-switch check below
    body = _body(PAD + CONSTANT)
    out, ctx = w.pre_forward(body, env={KEY: "on"})
    assert ctx.applied and out is not body and "while" not in out["messages"][0]["content"][0]["text"]


@pytest.mark.parametrize("env,headers", [
    ({KEY: "off"}, None),
    ({}, None),
    ({KEY: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None),
    ({KEY: "on"}, {"x-cheaper-layers-off": NAME}),
    ({KEY: "on"}, {"x-cheaper-layers-off": "all"}),
])
def test_every_kill_switch_returns_the_callers_body(env, headers):
    body = _body(PAD + CONSTANT)
    sink = lk.MemorySink()
    out, ctx = w.pre_forward(body, env=env, headers=headers, sink=sink)
    assert out is body and ctx is None and sink.events == []


def test_a_header_naming_another_layer_does_not_switch_this_one_off():
    body = _body(PAD + CONSTANT)
    out, ctx = w.pre_forward(body, env={KEY: "on"}, headers={"x-cheaper-layers-off": "if_else_simplify"})
    assert ctx.applied and out is not body


def test_a_simplification_is_logged_with_an_estimate_and_no_source_text():
    sink = lk.MemorySink()
    w.pre_forward(_body(PAD + CONSTANT), env={KEY: "on"}, sink=sink)
    assert len(sink.events) == 1
    ev = sink.events[0]
    assert ev.layer == NAME and ev.applied and ev.action == "apply"
    assert ev.est_tokens_avoided == int(ev.detail["chars_removed"] / 3.5) > 0 and ev.est_basis
    logged = json.dumps(ev.to_dict())
    assert "def f(x)" not in logged and "x * 2" not in logged
