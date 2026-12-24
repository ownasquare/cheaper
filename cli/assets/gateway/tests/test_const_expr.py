"""Known-answer tests of const_expr. The shared engine tests are in test_repeat_text_layers.py."""
from __future__ import annotations

import pytest

import code_layer as cl
import const_expr as ce
import layer_kit as lk

EXPR = "60 * 60 * 24 * 365 * 100 * 1000 * 1000 * 1000 * 1000"
ON = {"CHEAPER_LAYER_CONST_EXPR": "on"}


def fence(src):
    return "```python\n" + src + "```\n"


def copies(n, fmt="SECONDS_%d = %s\n"):
    return "".join(fence(fmt % (i, EXPR)) for i in range(n))


def body_of(text):
    return {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


def run(text, env=ON, headers=None):
    ce.clear_memo()
    sink = lk.MemorySink()
    out, ctx = ce.pre_forward(body_of(text), env=env, headers=headers, sink=sink)
    return out["messages"][0]["content"][0]["text"], ctx, sink


def test_the_fourth_copy_becomes_exactly_this_reference_and_the_first_three_stay():
    out, _, _ = run(copies(4))
    assert out == copies(3) + fence("SECONDS_3 = ...  # same value as SECONDS_0 above\n")


@pytest.mark.parametrize("text", [
    copies(3),                                                           # under the threshold
    "".join(fence("x%d = base * %s\n" % (i, EXPR)) for i in range(6)),   # holds a name: not a constant
    "".join(fence("x%d = use(%s)\n" % (i, EXPR)) for i in range(6)),     # inside a call: the line does not end there
    "".join(fence('x%d = f"{%s}"\n' % (i, EXPR)) for i in range(6)),     # inside an f-string
])
def test_cases_that_must_be_left_alone(text):
    assert run(text)[0] == text


@pytest.mark.parametrize("rebind", [
    "SECONDS_0 = 5\n", "SECONDS_0 += 1\n", "SECONDS_0: int = 5\n", "for SECONDS_0 in range(3):\n    pass\n",
    "def SECONDS_0():\n    return 1\n", "class SECONDS_0:\n    pass\n", "import os as SECONDS_0\n",
    "def f(SECONDS_0):\n    return 1\n", "print(SECONDS_0 := 5)\n", "del SECONDS_0\n",
])
def test_a_name_bound_to_something_else_is_never_quoted(rebind):
    text = copies(3) + fence(rebind) + fence("LATER = %s\n" % EXPR)
    assert run(text)[0] == text


def test_a_rebinding_in_a_text_with_no_operator_still_counts():
    body = {"model": "m", "max_tokens": 8, "system": copies(3), "messages": [
        {"role": "user", "content": fence("SECONDS_0 = 5\n")}, {"role": "user", "content": fence("LATER = %s\n" % EXPR)}]}
    ce.clear_memo()
    assert ce.process_body(body)[0] == body


def test_the_same_name_bound_to_the_same_expression_is_still_shortened():
    out, _, _ = run("".join(fence("T = %s\n" % EXPR) for _ in range(5)))
    assert out.count("T = ...  # same value as T above\n") == 2 and out.count(EXPR) == 3


def test_a_rebinding_after_the_copy_does_not_change_the_earlier_rewrite():
    head, _, _ = run(copies(4))
    assert run(copies(4) + fence("SECONDS_0 = 5\n"))[0] == head + fence("SECONDS_0 = 5\n")


def test_expressions_are_compared_and_never_evaluated():
    bad = "1 / 0 * 1000 * 1000 * 1000 * 1000 * 1000 * 1000"   # evaluating it would raise ZeroDivisionError
    text = "".join(fence("Z%d = %s\n" % (i, bad)) for i in range(4))
    out, ctx, _ = run(text)
    assert ctx.applied and "Z3 = ...  # same value as Z0 above\n" in out


@pytest.mark.parametrize("env, headers", [
    ({}, None),
    ({"CHEAPER_LAYER_CONST_EXPR": "off"}, None),
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None),
    (ON, {"x-cheaper-layers-off": "const_expr"}),
    (ON, {"x-cheaper-literal": "1"}),
])
def test_every_kill_switch_leaves_the_request_alone(env, headers):
    assert run(copies(6), env=env, headers=headers)[0] == copies(6)


def test_the_saving_is_booked_under_its_own_name_net_of_the_reference_text():
    out, _, sink = run(copies(4))
    ev = sink.events[-1]
    removed = len(copies(4)) - len(out)
    assert removed == len(EXPR) - len("...  # same value as SECONDS_0 above")
    assert (ev.layer, ev.action, ev.detail["chars_removed"]) == ("const_expr", "apply", removed)
    assert ev.est_tokens_avoided == cl.est_tokens_saved(removed)


def test_only_the_leading_blocks_that_fit_the_work_budget_are_read():
    filler = fence("y = 1\n" + "# pad\n" * (ce.MAX_REQUEST_CHARS // 6))
    head, _, _ = run(copies(4))
    out, ctx, _ = run(copies(4) + filler + fence("LATER = %s\n" % EXPR))
    assert out == head + filler + fence("LATER = %s\n" % EXPR), "earlier output is the same, later blocks stay full"
    assert ctx.result.skipped["request_budget"] == 2
