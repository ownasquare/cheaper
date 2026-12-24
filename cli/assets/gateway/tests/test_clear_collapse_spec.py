"""clear_collapse against the owner's spec (rstrip set, section 4). Each test names the requirement it guards.

Rewrites are checked against an ORACLE: original and rewrite are executed and the values must be equal."""
from __future__ import annotations

import pytest

import clear_collapse as cc
import layer_kit as lk

ON = {"CHEAPER_LAYER_CLEAR_COLLAPSE": "on"}
SHADOW = {"CHEAPER_LAYER_CLEAR_COLLAPSE": "shadow"}
INTERLEAVED = "x = [9]\nx.append(1)\nx.clear()\nx.append(2)\nx.clear()\nx.clear()\nx.append(7)\n"


@pytest.fixture(autouse=True)
def _fresh():
    cc.clear_memo()


def value(src, name="x"):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    return ns[name]


def body(src):
    return {"model": "m", "max_tokens": 8,
            "messages": [{"role": "user", "content": [{"type": "text", "text": "```python\n" + src + "```\n"}]}]}


def text_of(b):
    return b["messages"][0]["content"][0]["text"]


def test_three_clears_with_pure_additions_become_one_list_construction():
    r = cc.transform_source(INTERLEAVED)
    assert r.text == "x = [7]\n"
    assert value(r.text) == value(INTERLEAVED)


def test_fewer_than_three_clears_stay():
    src = "x = [9]\nx.append(1)\nx.clear()\nx.append(2)\nx.clear()\nx.append(7)\n"
    r = cc.transform_source(src)
    assert r.changed is False and r.text == src


def test_an_alias_keeps_the_same_object():
    src = "x = [4]\ny = x\nx.append(1)\nx.clear()\nx.clear()\nx.clear()\nx.append(7)\n"
    r = cc.transform_source(src)
    assert r.changed and "x = [7]" not in r.text
    assert value(r.text, "y") == value(src, "y") == [7]


@pytest.mark.parametrize("src", [
    "x = [1]  # keep\nx.append(1)\nx.clear()\nx.clear()\nx.clear()\n",
    "# keep: filled incrementally\nx = [1]\nx.clear()\nx.clear()\nx.clear()\n",
    "x = [1]  #KEEP\ny = 0\nx.append(1)\nx.clear()\nx.clear()\nx.clear()\n",
    "x = [1]\n# keep\nx.append(1)\nx.clear()\nx.clear()\nx.clear()\n",
])
def test_a_list_marked_keep_is_skipped(src):
    r = cc.transform_source(src)
    assert r.changed is False and r.text == src and r.skipped == {"keep": 1}


@pytest.mark.parametrize("between", ["print(x)", "n = len(x)", "x.sort()", "x.append(n)", "x[0:0] = [2]", "use(x)"])
def test_a_statement_that_reads_or_changes_the_list_blocks_the_fold(between):
    src = "n = 3\nx = [1]\nx.clear()\nx.clear()\n" + between + "\nx.clear()\n"
    r = cc.transform_source(src)
    assert r.changed is False and r.text == src


def test_the_original_is_kept_in_the_local_cache():
    r = cc.transform_source(INTERLEAVED)
    assert cc.original_of(r.text) == INTERLEAVED
    assert cc.original_of("x = [8]\n") is None
    cc.clear_memo()
    assert cc.original_of(r.text) is None


@pytest.mark.parametrize("env,applied", [(SHADOW, False), (ON, True)])
def test_tokens_saved_are_logged_under_this_layer(env, applied):
    sink, sent = lk.MemorySink(), body(INTERLEAVED)
    out, _ = cc.pre_forward(sent, sink=sink, env=env)
    ev = sink.by_layer("clear_collapse")[0]
    assert ev.est_tokens_avoided > 0 and ev.est_basis and ev.applied is applied
    assert (out is not sent) is applied


@pytest.mark.parametrize("env,headers", [
    ({}, None),
    ({"CHEAPER_LAYER_CLEAR_COLLAPSE": "off"}, None),
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None),
    (ON, {"x-cheaper-layers-off": "clear_collapse"}),
    (ON, {"x-cheaper-layers-off": "all"}),
])
def test_kill_switches_return_the_callers_body(env, headers):
    sink, sent = lk.MemorySink(), body(INTERLEAVED)
    out, ctx = cc.pre_forward(sent, headers=headers, sink=sink, env=env)
    assert out is sent and ctx is None and not sink.events


def test_a_costly_block_is_skipped_rather_than_parsed_many_times():
    src = "".join("v%d = [1]\nv%d.clear()\nv%d.clear()\nv%d.clear()\n" % ((i,) * 4) for i in range(400))
    r = cc.transform_source(src)
    assert r.changed is False and r.skipped == {"too_costly": 1}


def test_original_of_returns_the_latest_original_for_a_shared_rewrite():
    other = "x = [1]\nx.clear()\nx.clear()\nx.clear()\nx.append(7)\n"
    first, second = cc.transform_source(INTERLEAVED), cc.transform_source(other)
    assert first.text == second.text == "x = [7]\n"
    assert cc.original_of(second.text) == other


def test_a_long_run_without_a_clear_is_skipped():
    src = "x = [1]\nx.clear()\nx.clear()\nx.clear()\ny = []\n" + "y.append(1)\n" * 4000
    r = cc.transform_source(src)
    assert r.changed is False and r.skipped == {"too_costly": 1}


def test_the_cap_covers_all_the_blocks_of_one_text():
    block = "".join("v%d = [1]\nv%d.clear()\nv%d.clear()\nv%d.clear()\n" % ((i,) * 4) for i in range(20))
    one = "```python\n" + block + "```\n"
    assert cc.process_text(one).changed
    r = cc.process_text(one * 3)
    assert r.changed is False and r.skipped == {"too_costly": 1}


def test_p95_added_latency_is_within_200_ms():
    """Cold memo on every run, at the largest work the cost cap lets through."""
    filler = "".join("def f%d(a):\n    return a + %d\n" % (i, i) for i in range(100))
    runs = "".join("v%d = [1]\nv%d.clear()\nv%d.clear()\nv%d.clear()\n" % ((i,) * 4) for i in range(10))
    sent = body(filler + runs)
    times = []
    for _ in range(20):
        cc.clear_memo()
        with lk.timed() as t:
            out, _ = cc.pre_forward(sent, sink=lk.MemorySink(), env=ON)
        times.append(t.ms)
    assert out is not sent                     # the work was done, not skipped
    assert lk.p95(times) <= lk.LATENCY_BUDGET_MS, times
