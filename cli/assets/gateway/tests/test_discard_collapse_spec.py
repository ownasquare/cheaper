"""discard_collapse against the owner's join-set spec, section 4 (docs/infra-savings/2026-12-21-join-set-spec.md).

The spec: three or more discards on one set collapse into one set construction when the values are pure; shorter
sequences and sets marked as needing incremental modification are skipped; the rewrite never changes meaning when the
set's earlier contents are unknown; every collapse is logged with tokens saved; the layer has a kill switch."""
from __future__ import annotations

import pytest

import discard_collapse as dc
import layer_kit as lk
import more_layers

ENV = "CHEAPER_LAYER_DISCARD_COLLAPSE"
DISCARDS = "s.discard(1)\ns.discard(2)\ns.discard(3)\n"
BOUND = "s = {1, 2, 3, 4}\n"
SOURCE = BOUND + DISCARDS
EMPTIES = "s = {1, 2, 3}\n" + DISCARDS


@pytest.fixture(autouse=True)
def _fresh_memo():
    dc.clear_memo()


def body(src=SOURCE):
    text = "run this\n```python\n" + src + "```\n"
    return {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


def left_alone(src, skipped=None):
    r = dc.transform_source(src)
    assert r.changed is False and r.text == src
    assert r.skipped == (skipped or {})


def value(src):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    return ns["s"]


def test_three_discards_collapse_to_one_construction_of_the_same_set():
    r = dc.transform_source(SOURCE)
    assert r.changed and r.text == "s = {4}\n" and value(r.text) == value(SOURCE)


def test_under_three_discards_is_left_intact():
    left_alone(BOUND + "s.discard(1)\ns.discard(2)\n", {"short_run": 1})


@pytest.mark.parametrize("src", [
    SOURCE.replace("s.discard(2)", "s.discard(2)  # keep"),
    "# keep: s is mutated one step at a time\n" + SOURCE,
    "# KEEP\n# second line\n" + SOURCE,
], ids=["inside", "above", "above-block"])
def test_a_set_marked_for_incremental_change_is_skipped(src):
    left_alone(src, {"keep": 1})


def test_a_blank_line_ends_the_comment_block_above_the_binding():
    r = dc.transform_source("# keep\n\n" + SOURCE)
    assert r.changed and r.text == "# keep\n\ns = {4}\n"


@pytest.mark.parametrize("src", [
    "s = make()\n" + DISCARDS,
    "s = set(other)\n" + DISCARDS,
    "s = {a, b, c}\n" + DISCARDS,
    "def f(s):\n    s.discard(1)\n    s.discard(2)\n    s.discard(3)\n",
    BOUND + "print(s)\n" + DISCARDS,
    BOUND + "if x:\n    s.discard(1)\n    s.discard(2)\n    s.discard(3)\n",
    "self.s = {1, 2, 3, 4}\nself.s.discard(1)\nself.s.discard(2)\nself.s.discard(3)\n",
    BOUND + "s.discard(a)\ns.discard(b)\ns.discard(c)\n",
], ids=["call", "copy", "non-literal", "parameter", "used-between", "outer-block", "attribute", "impure-arg"])
def test_unknown_earlier_contents_or_impure_values_are_never_rewritten(src):
    left_alone(src)


def test_a_discard_of_an_unknown_value_stays_after_the_folded_set():
    r = dc.transform_source("s = {1, 2, 3, 4, 5}\n" + DISCARDS + "s.discard(x)\n")
    assert r.changed and r.text == "s = {4, 5}\ns.discard(x)\n"


def test_an_emptied_set_is_written_as_the_builtin_call():
    r = dc.transform_source(EMPTIES)
    assert r.changed and r.text == "s = set()\n" and value(r.text) == set()


@pytest.mark.parametrize("src", [
    "def set():\n    return 1\n" + EMPTIES,
    "set = frozenset\n" + EMPTIES,
    "from m import *\n" + EMPTIES,
    "from m import set\n" + EMPTIES,
    "def f(set):\n    s = {1, 2, 3}\n    s.discard(1)\n    s.discard(2)\n    s.discard(3)\n",
], ids=["def", "assign", "star-import", "from-import", "parameter"])
def test_a_rebound_set_name_is_never_called_by_the_rewrite(src):
    left_alone(src, {"shadowed_set": 1})


def test_a_rebound_set_name_does_not_block_a_rewrite_that_never_calls_it():
    r = dc.transform_source("set = frozenset\n" + SOURCE)
    assert r.changed and r.text == "set = frozenset\ns = {4}\n"


def test_a_block_too_costly_to_rewrite_in_time_is_left_alone():
    left_alone(SOURCE + "y = 1\n" * 8000, {"too_costly": 1})


def test_the_layer_is_registered_and_off_by_default():
    assert dc.LAYER in lk.LAYERS
    sent = body()
    sink = lk.MemorySink()
    out, ctx = dc.pre_forward(sent, sink=sink, env={})
    assert out is sent and ctx is None and sink.events == []


@pytest.mark.parametrize("extra_env,headers", [
    ({ENV: "off"}, None),
    ({"CHEAPER_LAYERS_DISABLE": "1"}, None),
    ({}, {"x-cheaper-layers-off": "all"}),
    ({}, {"x-cheaper-layers-off": "discard_collapse"}),
], ids=["env-off", "disable-all", "header-all", "header-name"])
def test_every_kill_switch_returns_the_callers_own_body(extra_env, headers):
    sent = body()
    sink = lk.MemorySink()
    out, ctx = dc.pre_forward(sent, sink=sink, headers=headers, env={ENV: "on", **extra_env})
    assert out is sent and ctx is None and sink.events == []


@pytest.mark.parametrize("mode,applied", [("shadow", False), ("on", True)])
def test_each_collapse_is_logged_with_tokens_saved_and_no_source_text(mode, applied):
    sent = body()
    sink = lk.MemorySink()
    out, _ = dc.pre_forward(sent, sink=sink, env={ENV: mode})
    assert (out is not sent) is applied
    assert len(sink.events) == 1
    ev = sink.events[0].to_dict()
    assert ev["applied"] is applied and ev["est_tokens_avoided"] > 0 and ev["est_basis"]
    assert "discard" not in str(ev["detail"]) and "{1, 2" not in str(ev)


def test_an_applied_collapse_is_booked_under_its_own_layer_name():
    rows = []
    sink = more_layers._Sink(lambda layer, **kw: rows.append((layer, kw)), "m", "sess")
    dc.pre_forward(body(), sink=sink, env={ENV: "on"})
    sink.flush_code()
    assert [layer for layer, _ in rows] == ["discard_collapse"]
    assert rows[0][1]["tokens_avoided"] > 0
