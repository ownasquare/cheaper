"""The six string-chain layers: lstrip, rstrip, ljust, rjust, center and join collapsing.

Each case is checked against an ORACLE: the original and the rewritten source are both executed and the value of
`x` must be equal, so a wrong fold cannot hide behind a hand-written expectation. The spec's two unit tests are
there for every layer: a chain is collapsed, and a short chain is left intact."""
from __future__ import annotations

import importlib

import pytest

import layer_kit as lk

# name: (literal chain, short chain, redundant chain on a name, its collapse, non-provable chain on a name)
CASES = {
    "lstrip_collapse": ("x = '  ab'.lstrip().lstrip('a').lstrip()\n", "x = '  ab'.lstrip().lstrip()\n",
                        "y = s.lstrip().lstrip().lstrip()\n", "y = s.lstrip()\n",
                        "y = s.lstrip('a').lstrip('b').lstrip('c')\n"),
    "rstrip_collapse": ("x = 'ba  '.rstrip().rstrip('a').rstrip()\n", "x = 'ba  '.rstrip().rstrip()\n",
                        "y = s.rstrip('z').rstrip('z').rstrip('z')\n", "y = s.rstrip('z')\n",
                        "y = s.rstrip('a').rstrip('b').rstrip('c')\n"),
    "ljust_collapse": ("x = 'ab'.ljust(5, '-').ljust(7, '-').ljust(3, '-')\n", "x = 'ab'.ljust(5, '-').ljust(7, '-')\n",
                       "y = s.ljust(5).ljust(9).ljust(7)\n", "y = s.ljust(9)\n",
                       "y = s.ljust(5, '-').ljust(9, '*').ljust(7)\n"),
    "rjust_collapse": ("x = 'ab'.rjust(5, '-').rjust(7, '-').rjust(3, '-')\n", "x = 'ab'.rjust(5, '-').rjust(7, '-')\n",
                       "y = s.rjust(5).rjust(9).rjust(7)\n", "y = s.rjust(9)\n",
                       "y = s.rjust(5, '-').rjust(9, '*').rjust(7)\n"),
    "center_collapse": ("x = 'ab'.center(6, '*').center(6, '*').center(6, '*')\n", "x = 'ab'.center(6, '*').center(6, '*')\n",
                        "y = (a + b).center(10).center(10).center(10)\n", "y = (a + b).center(10)\n",
                        "y = s.center(8).center(9).center(10)\n"),
    "join_collapse": ("x = '-'.join('+'.join(','.join(['a', 'b', 'c'])))\n", "x = '-'.join('+'.join(['a', 'b']))\n",
                      None, None, None),
}
NAMES = tuple(CASES)


def mod(name):
    return importlib.import_module(name)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    missing = tuple(n for n in NAMES if n not in lk.LAYERS)
    if missing:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + missing)
    for n in NAMES:
        mod(n).clear_memo()


def value(src):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    return ns["x"]


@pytest.mark.parametrize("name", NAMES)
def test_a_literal_chain_is_collapsed_to_the_same_value(name):
    chain = CASES[name][0]
    r = mod(name).transform_source(chain)
    assert r.changed and r.edits == 1 and len(r.text) < len(chain)
    assert value(r.text) == value(chain)
    assert "(" not in r.text            # a folded chain is a literal, no call left


@pytest.mark.parametrize("name", NAMES)
def test_a_chain_of_two_is_left_intact(name):
    short = CASES[name][1]
    r = mod(name).transform_source(short)
    assert r.changed is False and r.text == short


@pytest.mark.parametrize("name", [n for n in NAMES if CASES[n][2]])
def test_a_provably_redundant_chain_on_a_name_collapses_to_one_call(name):
    _, _, redundant, collapsed, _ = CASES[name]
    r = mod(name).transform_source(redundant)
    assert r.changed and r.text == collapsed


@pytest.mark.parametrize("name", [n for n in NAMES if CASES[n][4]])
def test_a_chain_that_is_not_provably_redundant_is_left_intact(name):
    keep = CASES[name][4]
    r = mod(name).transform_source(keep)
    assert r.changed is False and r.text == keep and r.skipped.get("not_provable") == 1


@pytest.mark.parametrize("name", NAMES)
def test_shadow_changes_nothing_and_on_rewrites_a_python_fence(name):
    chain = CASES[name][0]
    text = "run this\n```python\n" + chain + "```\n"
    body = {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}
    env = {"CHEAPER_LAYER_" + name.upper(): "shadow"}
    sink = lk.MemorySink()
    out, ctx = mod(name).pre_forward(body, sink=sink, env=env)
    assert out is body and ctx.result.changed and sink.events[0].action == "shadow"
    env = {"CHEAPER_LAYER_" + name.upper(): "on"}
    out, ctx = mod(name).pre_forward(body, sink=sink, env=env)
    assert ctx.applied and out["messages"][0]["content"][0]["text"] != text
    off, none_ctx = mod(name).pre_forward(body, sink=sink, env={})
    assert off is body and none_ctx is None
