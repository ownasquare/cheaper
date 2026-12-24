"""Spec conformance for `insert_collapse` (insert set, section 4, and the set's section 8).

`test_seq_fold_layers.py` already pins: a sequence is collapsed to the same value, a sequence of two is left
intact, a trailing `# keep`, a statement between the calls, and off / shadow / on through `pre_forward`. This file
pins the promises nothing else did. Doc: docs/infra-savings/2026-12-21-insert-collapse.md, "Spec conformance"."""
from __future__ import annotations

import ast
import json
import random
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

import insert_collapse as ic
import layer_kit as lk
import more_layers as ml

ON = {"CHEAPER_LAYER_INSERT_COLLAPSE": "on"}
SHADOW = {"CHEAPER_LAYER_INSERT_COLLAPSE": "shadow"}
SECRET = "zebra-marker-7391"
SRC = "x = []\nx.insert(0, '" + SECRET + "')\nx.insert(0, 2)\nx.insert(0, 3)\n"


def fence(src):
    return "run this\n```python\n" + src + "```\n"


PRICED = "claude-opus-4-8"       # a model test_layer_events_out_tok prices


def body(src=SRC, **extra):
    return {"model": PRICED, "max_tokens": 64, "temperature": 0.5,
            "thinking": {"type": "disabled"}, "messages": [{"role": "user", "content": fence(src)}], **extra}


@pytest.fixture(autouse=True)
def _fresh():
    ic.clear_memo()


def value(src):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    return ns["x"]


def test_insert_order_is_the_interpreters_for_negative_and_past_the_end_indexes():
    rng = random.Random(4)
    folded = 0
    for _ in range(300):
        first = [rng.randrange(9) for _ in range(rng.randrange(4))]
        calls = "".join("x.insert(%d, %d)\n" % (rng.choice((0, 0, -1, -2, 1, 2, 99, -99)), rng.randrange(100, 200))
                        for _ in range(rng.randrange(3, 8)))
        src = "x = %r\n%s" % (first, calls)
        r = ic.transform_source(src)
        assert value(r.text) == value(src), src
        folded += r.changed
    assert folded == 300


@pytest.mark.parametrize("call", ["x.insert(0, y)", "x.insert(0, f())", "x.insert(i, 1)",
                                  "x.insert(0, [y])", "x.insert(0, f'{y}')", "x.insert(True, 1)"])
def test_an_impure_argument_leaves_the_sequence_alone(call):
    src = "x = []\nx.insert(0, 1)\n" + call + "\nx.insert(0, 2)\n"
    r = ic.transform_source(src)
    assert r.changed is False and r.text == src


@pytest.mark.parametrize("head", ["x = make()\n", "x = [y]\n", "x: list = []\n", ""])
def test_a_list_whose_contents_are_not_a_literal_just_before_is_left_alone(head):
    src = head + "x.insert(0, 1)\nx.insert(0, 2)\nx.insert(0, 3)\n"
    r = ic.transform_source(src)
    assert r.changed is False and r.text == src


@pytest.mark.parametrize("line", [0, 1, 2, 3])
def test_a_keep_mark_on_any_line_of_the_list_leaves_it_alone(line):
    lines = SRC.splitlines()
    lines[line] += "  # keep"
    r = ic.transform_source("\n".join(lines) + "\n")
    assert r.changed is False and r.skipped.get("keep") == 1


def test_a_keep_mark_on_the_lines_above_the_list_leaves_it_alone():
    for head in ("# keep\n", "# Keep: built step by step\n# (order matters)\n"):
        r = ic.transform_source(head + SRC)
        assert r.changed is False and r.skipped.get("keep") == 1
    assert ic.transform_source("# keeper of the list\n" + SRC).changed           # not the word `keep`
    assert ic.transform_source("# keep\ny = 1\n" + SRC).changed                  # not directly above the list


@pytest.mark.parametrize("env,headers", [
    ({**ON, "CHEAPER_LAYERS_DISABLE": "1"}, None),
    (ON, {"x-cheaper-layers-off": "all"}),
    (ON, {"x-cheaper-layers-off": "insert_collapse"}),
    ({"CHEAPER_LAYER_INSERT_COLLAPSE": "onn"}, None),
    ({}, None),
])
def test_every_kill_switch_hands_back_the_callers_body(env, headers):
    b = body()
    sink = lk.MemorySink()
    out, ctx = ic.pre_forward(b, headers=headers, env=env, sink=sink)
    assert out is b and ctx is None and sink.events == []


def test_another_layers_off_header_does_not_switch_this_one_off():
    out, ctx = ic.pre_forward(body(), headers={"x-cheaper-layers-off": "append_collapse"}, env=ON)
    assert ctx.applied


def test_the_literal_header_skips_the_request():
    b = body()
    sink = lk.MemorySink()
    out, _ = ic.pre_forward(b, headers={"x-cheaper-literal": "1"}, env=ON, sink=sink)
    assert out is b and sink.events[0].action == "skip:literal"


def test_only_user_and_system_text_is_read_and_no_request_setting_changes():
    block = fence(SRC)
    b = body(system=[{"type": "text", "text": block}])
    b["messages"] = [
        {"role": "assistant", "content": [{"type": "text", "text": block}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": block}]},
    ]
    out, ctx = ic.pre_forward(b, env=ON)
    assert ctx.applied and out["system"][0]["text"] != block
    assert out["messages"] == b["messages"]
    assert {k: v for k, v in out.items() if k != "system"} == {k: v for k, v in b.items() if k != "system"}


def test_the_layer_is_local_and_imports_no_routing_or_network_code():
    tree = ast.parse(Path(ic.__file__).read_text())
    names = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            names.update(a.name for a in n.names)
        elif isinstance(n, ast.ImportFrom):
            names.add(n.module)
    assert names == {"__future__", "ast", "re", "code_layer", "seq_fold"}


def run_stage(env, usage):
    rows: list = []
    b = body()
    out, _h, done = ml.apply_more(b, {}, req_headers={}, session="s", model=b["model"], env=env,
                                  record_event=lambda layer, **kw: rows.append((layer, kw)))
    done(usage)
    return b, out, rows


OK = {"status": 200, "usage_source": "body", "request_id": "r1"}


def test_an_applied_collapse_is_logged_with_tokens_and_no_prompt_text():
    before = dict(ml.COUNTERS.snapshot())
    b, out, rows = run_stage(ON, OK)
    assert out["messages"] != b["messages"]
    assert [r[0] for r in rows] == ["insert_collapse"]
    kw = rows[0][1]
    assert kw["tokens_avoided"] > 0 and kw["basis"] == "chars_over_3.5_no_tokenizer"
    assert kw["request_id"] == "r1" and "dollars_avoided" not in kw       # the ledger values dollars itself
    assert SECRET not in json.dumps(kw, default=str)
    assert ml.COUNTERS.snapshot().get("insert_collapse.apply", 0) == before.get("insert_collapse.apply", 0) + 1


@pytest.mark.parametrize("env,usage", [(SHADOW, OK), (ON, {**OK, "status": 529}),
                                       (ON, {**OK, "usage_source": "estimate"})])
def test_a_shadow_or_unsuccessful_call_books_no_saving(env, usage):
    assert run_stage(env, usage)[2] == []


def test_the_events_carry_no_prompt_text():
    for env in (ON, SHADOW):
        sink = lk.MemorySink()
        ic.pre_forward(body(), env=env, sink=sink)
        assert sink.events and SECRET not in json.dumps([e.to_dict() for e in sink.events])


def test_tokens_and_dollars_are_separate_ledger_fields_under_the_layers_own_name(tmp_path):
    import metrics
    m = metrics.Metrics(str(tmp_path / "m.db"))
    b = body()
    _out, _h, done = ml.apply_more(b, {}, req_headers={}, session="s", model=b["model"], env=ON,
                                   record_event=m.record_layer_event)
    done(OK)
    row = m.layer_summary()["layers"]["insert_collapse"]
    assert row["tokens_avoided"] > 0 and row["dollars_avoided"] is not None and row["dollars_avoided"] > 0
    with closing(sqlite3.connect(str(tmp_path / "m.db"))) as c:
        assert c.execute("SELECT COUNT(*) FROM layer_events").fetchone()[0] == 1
        assert c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0] == 0      # nothing in routing's table


def many(n):
    return "".join("a%d = []\na%d.insert(0, 1)\na%d.insert(0, 2)\na%d.insert(0, 3)\n" % (i, i, i, i)
                   for i in range(n))


def test_a_block_with_too_many_sequences_is_left_alone():
    r = ic.transform_source(many(100))
    assert r.changed is False and r.skipped == {"work_bound": 1}
    assert ic.transform_source(many(15)).edits == 15


def test_p95_added_latency_of_the_largest_admitted_blocks_is_under_200_ms():
    pad = "".join("v%d = %d\n" % (i, i) for i in range(4000))[:18_000].rsplit("\n", 1)[0] + "\n"
    blocks = [pad + SRC, many(17)]
    times = []
    for src in blocks:
        for _ in range(20):
            ic.clear_memo()
            with lk.timed() as t:
                out, ctx = ic.pre_forward(body(src), env=ON)
            assert ctx.applied
            times.append(t.ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS, lk.p95(times)
