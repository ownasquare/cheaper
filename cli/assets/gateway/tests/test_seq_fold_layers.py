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
    # @@NEXT-CASE@@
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
