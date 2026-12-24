"""concat_collapse, known answers: soundness of the "provably a str" rule, the spec's guardrails, logging and latency."""
from __future__ import annotations

import pytest

import concat_collapse as cc
import const_eval  # noqa: F401  (the evaluator the sibling const_fold layer shares)
import layer_kit as lk

KEY = "CHEAPER_LAYER_CONCAT_COLLAPSE"


@pytest.fixture(autouse=True)
def _fresh():
    cc.clear_memo()


def rewrite(src):
    return cc.transform_source(src)


@pytest.mark.parametrize("src,want", [
    ("y = 'a' + 'b' + 'c'\n", "y = 'abc'\n"),
    ("s = 'q'\ny = s + 'a' + 'b'\n", "s = 'q'\ny = s + 'ab'\n"),
    ("def f():\n    s = f'{1}'\n    return s + 'a' + 'b'\n", "def f():\n    s = f'{1}'\n    return s + 'ab'\n"),
    ("y = ('a' +\n     'b' +\n     'c')\n", "y = ('abc')\n"),
])
def test_a_chain_of_three_is_collapsed(src, want):
    assert rewrite(src).text == want


# `x.__add__` / `__radd__` may be anything, so a chain is only merged when every operand before it is a str.
NOT_PROVABLY_STR = [
    "def g():\n    s = 'q'\n\ndef f():\n    return s + 'a' + 'b'\n",            # `s` here is a global, not g's local
    "class C:\n    s = 'q'\n\ndef f():\n    return s + 'a' + 'b'\n",            # a class attribute is not a global
    "y = s + 'a' + 'b'\ns = 'q'\n",                                              # read before it is bound
    "if flag:\n    s = 'q'\ny = s + 'a' + 'b'\n",                                # may not be bound here
    "s = 'q'\ny = s + 'a' + 'b'\nfrom m import *\n",                             # a star import can rebind it
    "s = 'q'\ndef f(s):\n    return s + 'a' + 'b'\n",
    "s = 'q'\ns += x\ny = s + 'a' + 'b'\n",
    "s = 'q'\nfor s in xs:\n    y = s + 'a' + 'b'\n",
    "s = 'q'\ny = [s + 'a' + 'b' for s in xs]\n",
    "s = 'q'\nwith open(p) as s:\n    y = s + 'a' + 'b'\n",
    "s = 'q'\nif (s := g()):\n    y = s + 'a' + 'b'\n",
    "s = 'q'\ns, t = g()\ny = s + 'a' + 'b'\n",
    "s = 'q'\ndef g():\n    global s\n    s = 1\ny = s + 'a' + 'b'\n",
    "def f(x):\n    return str(x) + 'a' + 'b'\n",                                # a call is not provably a str
]


@pytest.mark.parametrize("src", NOT_PROVABLY_STR)
def test_an_operand_that_is_not_provably_a_str_blocks_the_merge(src):
    r = rewrite(src)
    assert r.changed is False and r.text == src and "parse" not in r.skipped


@pytest.mark.parametrize("src", [
    "y = 'a' + 'b'\n",                                   # spec: chains shorter than three are skipped
    "y = 'a' + 'b' + 'c'  # keep\n",                     # "content marked as needing the original form"
    "y = 'a' + 'b' + 'c'  # literal\n",
])
def test_a_short_or_marked_chain_is_left_intact(src):
    r = rewrite(src)
    assert r.changed is False and r.text == src


def _body():
    text = "run this\n```python\ny = 'aaaaaaaaaa' + 'bbbbbbbbbb' + 'cccccccccc'\n```\n"
    return {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


@pytest.mark.parametrize("env,headers", [
    ({}, None),                                                        # off by default
    ({KEY: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None),
    ({KEY: "on"}, {"x-cheaper-layers-off": "concat_collapse"}),
    ({KEY: "on"}, {"x-cheaper-layers-off": "all"}),
])
def test_every_kill_switch_leaves_the_request_alone(env, headers):
    body = _body()
    out, ctx = cc.pre_forward(body, headers=headers, env=env, sink=lk.MemorySink())
    assert out is body and ctx is None


def test_an_applied_collapse_is_logged_with_the_tokens_saved():
    sink, body = lk.MemorySink(), _body()
    out, ctx = cc.pre_forward(body, env={KEY: "on"}, sink=sink)
    assert ctx.applied and "'aaaaaaaaaabbbbbbbbbbcccccccccc'" in out["messages"][0]["content"][0]["text"]
    ev = sink.events[-1]
    assert (ev.layer, ev.action, ev.applied) == ("concat_collapse", "apply", True)
    removed = ev.detail["chars_removed"]
    assert removed == 10 and ev.est_tokens_avoided == int(removed / 3.5) == 2
    assert ev.est_basis == "chars_over_3.5_no_tokenizer"


def test_a_tool_result_is_never_rewritten():
    body = {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": "```python\ny = 'a' + 'b' + 'c'\n```"}]}]}
    out, ctx = cc.pre_forward(body, env={KEY: "on"}, sink=lk.MemorySink())
    assert out is body and not ctx.applied


def test_a_large_block_stays_well_under_the_latency_budget():
    lines = "".join(f"n{i} = 'x'\ny{i} = n{i} + 'a' + 'b'\n" for i in range(1500))
    assert len(lines) < 60_000
    with lk.timed() as t:
        r = rewrite(lines)
    assert r.changed and t.ms < 2000        # generous bound: catches the quadratic walk (tens of seconds)
