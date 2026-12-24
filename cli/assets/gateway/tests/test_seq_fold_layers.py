"""The ten sequence-fold layers: insert, append, add, discard, clear (list, set, dict), update, reverse and pop.

Each case is checked against an ORACLE: the original and the rewritten source are both executed and the container
`x` must be equal, so a wrong fold cannot hide behind a hand-written expectation. The spec's two unit tests are there
for every layer: a sequence is collapsed, and a short sequence is left intact. Also: `# keep` leaves a sequence alone,
a statement between the calls splits the run, and shadow/on/off go through `pre_forward`."""
from __future__ import annotations

import importlib

import pytest

import layer_kit as lk

# name: tuple of collapsible sources. The container is always `x`; line 0 binds it, the rest are the sequence.
CASES = {
    "insert_collapse": ("x = [1]\nx.insert(0, 0)\nx.insert(2, 5)\nx.insert(1, 9)\n",),
    "append_collapse": ("x = []\nx.append(1)\nx.append(2)\nx.append(3)\n",
                        "x = [[1], 'a']\nx.append((2, 'b'))\nx.append(None)\nx.append(-4)\n"),
    "set_add_collapse": ("x = set()\nx.add(1)\nx.add(2)\nx.add(3)\n",
                         "x = {'z'}\nx.add('b')\nx.add('a')\nx.add((1, 2))\n"),
    "discard_collapse": ("x = {1, 2, 3, 4}\nx.discard(1)\nx.discard(2)\nx.discard(9)\n",),
    "clear_collapse": ("x = [9]\nx.append(1)\nx.clear()\nx.append(2)\nx.clear()\nx.clear()\nx.append(7)\n",
                       "x = [1, 2]\nx.clear()\nx.clear()\nx.clear()\n",
                       "x = list(range(3))\nx.insert(0, 5)\nx.clear()\nx.extend([1, 2])\nx.clear()\nx.clear()\n"),
    "set_clear_collapse": ("x = {5}\nx.add(1)\nx.clear()\nx.add(2)\nx.clear()\nx.clear()\nx.add(7)\n",
                           "x = {1, 2}\nx.clear()\nx.clear()\nx.clear()\n"),
    "dict_update_collapse": ("x = {}\nx.update({'a': 1})\nx.update(b=2)\nx.update({'a': 3})\n",),
    "dict_clear_collapse": ("x = {'k': 0}\nx.update(a=1)\nx.clear()\nx.update(b=2)\nx.clear()\nx.clear()\nx.update(c=3)\n",
                            "x = {'a': 1}\nx.clear()\nx.clear()\nx.clear()\n"),
    "reverse_collapse": ("x = [1, 2, 3]\nx.reverse()\nx.reverse()\nx.reverse()\n",
                         "x = list(range(3))\nx.reverse()\nx.reverse()\nx.reverse()\nx.reverse()\n",
                         "x = list(range(3))\nx.reverse()\nx.reverse()\nx.reverse()\n"),
    "pop_collapse": ("x = {'a': 1, 'b': 2, 'c': 3}\nx.pop('a')\nx.pop('b')\nx.pop('z', None)\n",),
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


PAIRS = [(n, i) for n in NAMES for i in range(len(CASES[n]))]


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_sequence_is_collapsed_to_the_same_value(name, i):
    src = CASES[name][i]
    r = mod(name).transform_source(src)
    assert r.changed and r.edits == 1 and len(r.text) < len(src)
    assert value(r.text) == value(src)
    assert type(value(r.text)) is type(value(src))


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_sequence_of_two_is_left_intact(name, i):
    short = "".join(CASES[name][i].splitlines(True)[:3])
    r = mod(name).transform_source(short)
    assert r.changed is False and r.text == short


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_keep_comment_leaves_the_sequence_alone(name, i):
    lines = CASES[name][i].splitlines()
    lines[2] += "  # keep"
    src = "\n".join(lines) + "\n"
    r = mod(name).transform_source(src)
    assert r.changed is False and r.text == src and r.skipped.get("keep") == 1


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_statement_between_the_calls_splits_the_run(name, i):
    lines = CASES[name][i].splitlines()
    src = "\n".join(lines[:3] + ["y = len(x)"] + lines[3:]) + "\n"
    r = mod(name).transform_source(src)
    assert r.changed is False and r.text == src


@pytest.mark.parametrize("name,i", PAIRS)
def test_shadow_changes_nothing_and_on_rewrites_a_python_fence(name, i):
    src = CASES[name][i]
    text = "run this\n```python\n" + src + "```\n"
    body = {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}
    sink = lk.MemorySink()
    out, ctx = mod(name).pre_forward(body, sink=sink, env={"CHEAPER_LAYER_" + name.upper(): "shadow"})
    assert out is body and ctx.result.changed and sink.events[0].action == "shadow"
    assert sink.events[0].est_tokens_avoided > 0
    out, ctx = mod(name).pre_forward(body, sink=sink, env={"CHEAPER_LAYER_" + name.upper(): "on"})
    assert ctx.applied and out["messages"][0]["content"][0]["text"] != text
    off, none_ctx = mod(name).pre_forward(body, sink=sink, env={})
    assert off is body and none_ctx is None
    plain = {**body, "messages": [{"role": "user", "content": src}]}      # no python fence: never guessed at
    same, _ = mod(name).pre_forward(plain, sink=sink, env={"CHEAPER_LAYER_" + name.upper(): "on"})
    assert same is plain


def test_a_nested_block_keeps_its_indentation():
    src = "def f():\n    x = []\n    x.append(1)\n    x.append(2)\n    x.append(3)\n    return x\n"
    r = mod("append_collapse").transform_source(src)
    assert r.text == "def f():\n    x = [1, 2, 3]\n    return x\n"


def test_a_parameter_receiver_is_not_provably_a_list():
    src = "def f(x):\n    x.reverse()\n    x.reverse()\n    x.reverse()\n    return x\n"
    r = mod("reverse_collapse").transform_source(src)
    assert r.changed is False and r.text == src and r.skipped.get("not_provable") == 1


def test_a_name_rebound_elsewhere_is_not_provable():
    src = "x = [1]\nx.clear()\nx.clear()\nx.clear()\nfor x in range(2):\n    pass\n"
    src = src.replace("x = [1]\nx.clear()\nx.clear()\nx.clear()\n", "x = [1]\nx.append(0)\nx.clear()\nx.clear()\nx.clear()\n")
    r = mod("clear_collapse").transform_source(src)
    assert r.changed is False and r.text == src and r.skipped.get("not_provable") == 1


def test_a_call_that_would_raise_is_left_alone():
    src = "x = {'a': 1}\nx.pop('a')\nx.pop('b')\nx.pop('c')\n"
    r = mod("pop_collapse").transform_source(src)
    assert r.changed is False and r.text == src and r.skipped.get("would_raise") == 1


def test_an_unhashable_set_element_is_left_alone():
    src = "x = set()\nx.add([1])\nx.add(2)\nx.add(3)\n"
    r = mod("set_add_collapse").transform_source(src)
    assert r.changed is False and r.text == src


def test_a_set_literal_is_rendered_in_a_stable_order():
    src = "x = set()\nx.add('b')\nx.add('c')\nx.add('a')\n"
    r = mod("set_add_collapse").transform_source(src)
    assert r.text == "x = {'a', 'b', 'c'}\n"


def test_an_even_reverse_run_that_is_the_whole_body_is_left_alone():
    src = "x = [1, 2]\nif x:\n    x.reverse()\n    x.reverse()\n    x.reverse()\n    x.reverse()\n"
    r = mod("reverse_collapse").transform_source(src)
    assert r.changed is False and r.text == src


def test_a_rebound_container_constructor_is_not_trusted():
    src = "set = frozenset\nx = set()\nx.add(1)\nx.add(2)\nx.add(3)\n"
    r = mod("set_add_collapse").transform_source(src)
    assert r.changed is False and r.text == src


def test_dead_operations_before_the_last_clear_are_dropped_and_the_tail_is_kept():
    src = "x = [4]\ny = x\nx.append(1)\nx.clear()\nx.append(2)\nx.clear()\nx.clear()\nx.append(7)\nx.append(8)\n"
    r = mod("clear_collapse").transform_source(src)
    assert r.text == "x = [4]\ny = x\nx.clear()\nx.append(7)\nx.append(8)\n"
