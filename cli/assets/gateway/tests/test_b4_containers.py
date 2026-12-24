"""Batch 4, containers family: 20 layers on `container_fold`.

Every case is checked against an ORACLE: the original and the rewritten source are both executed and the container `x`
(or every surviving name) must be equal, so a wrong fold cannot hide behind a hand-written expectation. Per layer: a run is
collapsed, a run of two is left intact, `# keep` leaves it alone, a statement between the calls splits it, and
shadow/on/off go through `pre_forward`. The extra tests cover the merge, dead-drop, keep-one, constant and copy forms."""
from __future__ import annotations

import importlib

import pytest

import layer_kit as lk

DQ = "from collections import deque\n"
CT = "from collections import Counter\n"
# Statement-run layers: line 0 (after any import) binds `x`, exactly three ops follow.
CASES = {
    "sort_collapse": ("x = [3, 1, 2]\nx.sort()\nx.sort()\nx.sort()\n",
                      "x = [3, 1, 2]\nx.sort(reverse=True)\nx.sort()\nx.sort(reverse=True)\n"),
    "extend_iter_collapse": ("x = []\nx.extend([0, 1])\nx.extend([0, 1])\nx.extend([0, 1])\n",
                             "x = ['a']\nx.extend('bc')\nx.extend('bc')\nx.extend('bc')\n"),
    "list_extend_collapse": ("x = []\nx.extend([1, 2])\nx.extend((3,))\nx.extend([4])\n",),
    "list_pop_collapse": ("x = [1, 2, 3, 4, 5]\nx.pop()\nx.pop()\nx.pop(0)\n",),
    "set_update_collapse": ("x = {1}\nx.update([2, 3])\nx.update({4})\nx.update((5,))\n",),
    "set_union_collapse": ("x = {1}\nx |= {2}\nx |= {3}\nx |= {4}\n",
                           "x = {1}\nx = x | {2}\nx = x.union([3])\nx = x | {4}\n"),
    "set_intersection_collapse": ("x = {1, 2, 3, 4}\nx &= {2, 3, 4}\nx &= {3, 4}\nx &= {4, 5}\n",
                                  "x = {1, 2, 3}\nx.intersection_update([2, 3])\nx = x.intersection({3})\nx = x & {3, 9}\n"),
    "set_difference_collapse": ("x = {1, 2, 3, 4, 5}\nx -= {1}\nx -= {2}\nx -= {3}\n",
                                "x = {1, 2, 3, 4}\nx.difference_update([1])\nx = x - {2}\nx = x.difference((3,))\n"),
    "set_symdiff_collapse": ("x = {1, 2}\nx ^= {2, 3}\nx ^= {3, 4}\nx ^= {4, 5}\n",),
    "popitem_collapse": ("x = {'a': 1, 'b': 2, 'c': 3, 'd': 4}\nx.popitem()\nx.popitem()\nx.popitem()\n",),
    "deque_clear_collapse": (DQ + "x = deque([1, 2])\nx.clear()\nx.clear()\nx.clear()\n",),
    "deque_appendleft_collapse": (DQ + "x = deque([9])\nx.appendleft(1)\nx.appendleft(2)\nx.appendleft(3)\n",),
    "deque_append_collapse": (DQ + "x = deque()\nx.append(1)\nx.append(2)\nx.append(3)\n",),
    "deque_rotate_collapse": (DQ + "x = deque([1, 2, 3, 4, 5])\nx.rotate(1)\nx.rotate(1)\nx.rotate(2)\n",),
    "deque_popleft_collapse": (DQ + "x = deque([1, 2, 3, 4, 5])\nx.popleft()\nx.popleft()\nx.popleft()\n",),
    "counter_update_collapse": (CT + "x = Counter()\nx.update('aab')\nx.update(['b', 'c'])\nx.update({'a': 2})\n",),
}
ONE = {n: v[0] for n, v in CASES.items()}
ONE["index_collapse"] = "xs = ['a', 'b', 'c']\np = xs.index('c')\nq = xs.index('c')\nr = xs.index('c')\n"
ONE["count_collapse"] = "xs = [1, 2, 2, 3]\na = xs.count(2)\nb = xs.count(2)\nc = xs.count(2)\n"
ONE["dict_get_collapse"] = "d = {'a': 1, 'b': 'x'}\np = d.get('a')\nq = d.get('a')\nr = d.get('a')\n"
ONE["copy_collapse"] = "a = [1, [2]]\nb = a.copy()\nc = b.copy()\nd = c.copy()\n"
NAMES = tuple(ONE)
PAIRS = [(n, i) for n in CASES for i in range(len(CASES[n]))]


def mod(name):
    return importlib.import_module(name)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    missing = tuple(n for n in NAMES if n not in lk.LAYERS)
    if missing:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + missing)
    for n in NAMES:
        mod(n).clear_memo()


def state(src):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    return {k: v for k, v in ns.items() if not k.startswith("__") and not isinstance(v, type)}


def x_of(src):
    return state(src)["x"]


def left(name, src):
    r = mod(name).transform_source(src)
    assert r.changed is False and r.text == src
    return r


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_run_is_collapsed_to_the_same_value(name, i):
    src = CASES[name][i]
    r = mod(name).transform_source(src)
    assert r.changed and r.edits == 1 and len(r.text) < len(src)
    assert x_of(r.text) == x_of(src)
    assert type(x_of(r.text)) is type(x_of(src))


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_run_of_two_is_left_intact(name, i):
    left(name, "".join(CASES[name][i].splitlines(True)[:-1]))


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_keep_comment_leaves_the_run_alone(name, i):
    lines = CASES[name][i].splitlines()
    lines[-1] += "  # keep"
    src = "\n".join(lines) + "\n"
    r = left(name, src)
    assert r.skipped.get("keep") == 1


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_statement_between_the_calls_splits_the_run(name, i):
    lines = CASES[name][i].splitlines()
    src = "\n".join(lines[:-2] + ["y = len(x)"] + lines[-2:]) + "\n"
    left(name, src)


@pytest.mark.parametrize("name", NAMES)
def test_shadow_changes_nothing_and_on_rewrites_a_python_fence(name):
    src = ONE[name]
    text = "run this\n```python\n" + src + "```\n"
    body = {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}
    sink = lk.MemorySink()
    env = "CHEAPER_LAYER_" + name.upper()
    out, ctx = mod(name).pre_forward(body, sink=sink, env={env: "shadow"})
    assert out is body and ctx.result.changed and sink.events[0].action == "shadow"
    assert sink.events[0].est_tokens_avoided > 0
    out, ctx = mod(name).pre_forward(body, sink=sink, env={env: "on"})
    assert ctx.applied and out["messages"][0]["content"][0]["text"] != text
    off, none_ctx = mod(name).pre_forward(body, sink=sink, env={})
    assert off is body and none_ctx is None
    plain = {**body, "messages": [{"role": "user", "content": src}]}      # no python fence: never guessed at
    same, _ = mod(name).pre_forward(plain, sink=sink, env={env: "on"})
    assert same is plain


def test_a_nested_block_keeps_its_indentation():
    src = "def f():\n    x = [3, 1, 2]\n    x.sort()\n    x.sort()\n    x.sort()\n    return x\n"
    r = mod("sort_collapse").transform_source(src)
    assert r.text == "def f():\n    x = [1, 2, 3]\n    return x\n"


def test_a_set_literal_is_rendered_in_a_stable_order():
    r = mod("set_update_collapse").transform_source("x = set()\nx.update('b')\nx.update('c')\nx.update('a')\n")
    assert r.text == "x = {'a', 'b', 'c'}\n"


def test_a_run_that_would_raise_is_left_alone():
    left("popitem_collapse", "x = {'a': 1, 'b': 2}\nx.popitem()\nx.popitem()\nx.popitem()\n")
    left("list_pop_collapse", "x = [1]\nx.pop()\nx.pop()\nx.pop()\n")
    left("sort_collapse", "x = [1, 'a']\nx.sort()\nx.sort()\nx.sort()\n")


def test_a_deque_not_imported_from_collections_is_not_trusted():
    left("deque_clear_collapse", "x = deque([1])\nx.clear()\nx.clear()\nx.clear()\n")
    left("deque_clear_collapse", "import queue as deque\nx = deque([1])\nx.clear()\nx.clear()\nx.clear()\n")
    left("counter_update_collapse", "x = Counter()\nx.update('a')\nx.update('b')\nx.update('c')\n")


def test_dead_deque_operations_before_the_last_clear_are_dropped():
    src = DQ + "x = deque([9])\nx.append(1)\nx.clear()\nx.append(2)\nx.clear()\nx.clear()\nx.append(7)\n"
    r = mod("deque_clear_collapse").transform_source(src)
    assert r.text == DQ + "x = deque([9])\nx.clear()\nx.append(7)\n"
    assert x_of(r.text) == x_of(src)


# (layer, source) pairs where the container is bound earlier but NOT directly above the run: the ops merge into one.
MERGES = (
    ("list_extend_collapse", "x = [0]\nprint(x)\nx.extend([1])\nx.extend([2])\nx.extend([3, 4])\n", "x.extend([1, 2, 3, 4])"),
    ("extend_iter_collapse", "x = [0]\nprint(x)\n" + "x.extend([1, 2, 3, 4, 5, 6])\n" * 3, "x.extend([1, 2, 3, 4, 5, 6] * 3)"),
    ("set_update_collapse", "x = {0}\nprint(x)\nx.update([1])\nx.update({2})\nx.update((3,))\n", "x.update({1, 2, 3})"),
    ("set_union_collapse", "x = {0}\nprint(x)\nx |= {1}\nx |= {2}\nx |= {3}\n", "x |= {1, 2, 3}"),
    ("set_intersection_collapse", "x = {1, 2, 3, 4, 5}\nprint(x)\nx &= {2, 3, 4, 5}\nx &= {3, 4, 5}\nx &= {4, 5}\n", "x &= {4, 5}"),
    ("set_difference_collapse", "x = {1, 2, 3, 4, 5}\nprint(x)\nx.difference_update([1])\nx.difference_update([2])\nx.difference_update([3])\n",
     "x.difference_update({1, 2, 3})"),
    ("set_symdiff_collapse", "x = {1, 2}\nprint(x)\nx ^= {2, 3}\nx ^= {3, 4}\nx ^= {4, 5}\n", "x ^= {2, 5}"),
    ("deque_append_collapse", DQ + "x = deque([0])\nprint(x)\nx.append(1)\nx.append(2)\nx.append(3)\n", "x.extend([1, 2, 3])"),
    ("deque_appendleft_collapse", DQ + "x = deque([0])\nprint(x)\nx.appendleft(1)\nx.appendleft(2)\nx.appendleft(3)\n",
     "x.extendleft([1, 2, 3])"),
    ("counter_update_collapse", CT + "x = Counter('zz')\nprint(x)\nx.update('ab')\nx.update('ab')\nx.update({'a': 3})\n",
     "x.update({'a': 5, 'b': 2})"),
)


@pytest.mark.parametrize("name,src,expect", MERGES)
def test_consecutive_ops_on_a_proven_container_merge_into_one(name, src, expect):
    r = mod(name).transform_source(src)
    assert r.changed and r.edits == 1 and expect in r.text and len(r.text) < len(src)
    assert x_of(r.text) == x_of(src) and type(x_of(r.text)) is type(x_of(src))


@pytest.mark.parametrize("name,src,expect", MERGES)
def test_a_receiver_that_is_not_provably_that_container_is_left_alone(name, src, expect):
    head, _, tail = src.partition("print(x)\n")
    lines = tail.splitlines()
    param = head.split("x = ")[0] + "def f(x):\n" + "".join("    " + ln + "\n" for ln in lines) + "    return x\n"
    left(name, param)


def test_a_rebinding_form_keeps_its_rebinding_when_merged():
    src = "x = {0}\nalias = x\nx = x | {1}\nx = x | {2}\nx = x | {3}\n"
    r = mod("set_union_collapse").transform_source(src)
    assert "x = x | {1, 2, 3}" in r.text and state(r.text)["alias"] == {0} == state(src)["alias"]


def test_identical_sorts_on_a_closed_world_list_keep_one():
    src = "x = [3, 1, 2]\nx.append(0)\nx.sort()\nx.sort()\nx.sort()\ny = x.index(2)\n"
    r = mod("sort_collapse").transform_source(src)
    assert r.text.count(".sort()") == 1 and state(r.text) == state(src)
    left("sort_collapse", "x = [3, 1, 2]\nprint(x)\nx.sort()\nx.sort()\nx.sort()\n")        # x escapes: not closed
    left("sort_collapse", "def f(x):\n    x.sort()\n    x.sort()\n    x.sort()\n")


@pytest.mark.parametrize("name", ("index_collapse", "count_collapse", "dict_get_collapse"))
def test_a_repeated_constant_read_is_replaced_by_its_value(name):
    src = ONE[name]
    r = mod(name).transform_source(src)
    assert r.changed and r.edits == 3 and len(r.text) < len(src)
    assert state(r.text) == state(src)
    left(name, "".join(src.splitlines(True)[:-1]))                      # only two reads


def test_a_constant_read_that_cannot_be_inlined_is_left_alone():
    left("index_collapse", "xs = ['a']\np = xs.index('z')\nq = xs.index('z')\nr = xs.index('z')\n")     # absent: raises
    left("index_collapse", "xs = ['a', 'b']\nxs.append('c')\np = xs.index('b')\nq = xs.index('b')\nr = xs.index('b')\n")
    left("dict_get_collapse", "d = {'a': 1}\np = d.get('z')\nq = d.get('z')\nr = d.get('z')\n")          # missing key
    left("dict_get_collapse", "d = {'a': [1]}\np = d.get('a')\nq = d.get('a')\nr = d.get('a')\n")        # mutable value
    left("count_collapse", "def f(xs):\n    return xs.count(1) + xs.count(1) + xs.count(1)\n")
    left("index_collapse", "xs = [1, 2]\np = xs.index(2)\nq = xs.index(2)\nr = xs.index(2)\nxs = [2, 1]\n")


def test_a_missing_dict_key_with_a_literal_default_is_inlined():
    src = "d = {'a': 1}\np = d.get('z', 0)\nq = d.get('z', 0)\nr = d.get('z', 0)\n"
    r = mod("dict_get_collapse").transform_source(src)
    assert r.changed and state(r.text) == state(src) and "p = 0" in r.text


def test_a_replacement_that_changes_precedence_is_dropped_by_the_ast_check():
    src = "xs = [5, 6]\np = xs.index(6).bit_length()\nq = xs.index(6).bit_length()\nr = xs.index(6).bit_length()\n"
    left("index_collapse", src)


def test_a_copy_chain_keeps_only_the_last_copy():
    src = "a = [1, [2]]\nb = a.copy()\nc = b.copy()\nd = c.copy()\n"
    r = mod("copy_collapse").transform_source(src)
    assert r.text == "a = [1, [2]]\nd = a.copy()\n"
    s0, s1 = state(src), state(r.text)
    assert s1["d"] == s0["d"] and s1["d"] is not s1["a"] and s1["d"][1] is s1["a"][1]


def test_a_copy_chain_with_a_used_intermediate_or_unproven_source_is_left_alone():
    left("copy_collapse", "a = {1: 2}\nb = a.copy()\nc = b.copy()\nd = c.copy()\nprint(b)\n")
    left("copy_collapse", "def f(a):\n    b = a.copy()\n    c = b.copy()\n    d = c.copy()\n    return d\n")
    left("copy_collapse", "a = {1: 2}\nb = a.copy()\nc = b.copy()\n")
    r = mod("copy_collapse").transform_source("a = {1: 2}\nb = a.copy()\nc = b.copy()\nd = c.copy()\n")
    assert r.text == "a = {1: 2}\nd = a.copy()\n"
