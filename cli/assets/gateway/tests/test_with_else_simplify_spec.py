"""Spec conformance for `with_else_simplify` (lstrip-set spec sections 6 and 8): registration, kill switches, unproven
managers, the 60-token floor, scope, the ledger row apart from routing savings, no prompt text, and latency.
Doc: docs/infra-savings/2026-12-21-with-else-simplify.md."""
from __future__ import annotations

import ast
import json
import sqlite3
import textwrap

import pytest

import layer_catalog
import layer_kit as lk
import more_layers
import with_else_simplify as ws
from metrics import Metrics

NAME = "with_else_simplify"
KEY = "CHEAPER_LAYER_WITH_ELSE_SIMPLIFY"
ON = {KEY: "on"}
MODEL = "claude-opus-4-8"
NULL = "from contextlib import nullcontext\n"
PAD = "# " + "padding " * 40 + "\n"
MARK = "SECRET_MARKER_value"


def src(test="1", manager="nullcontext()", head=NULL, extra=""):
    return head + extra + textwrap.dedent(f"""\
        def f(x):
            if {test}:
                with {manager}:
                    y = x + 1
            else:
                y = 0
            return y
        """)


def body(code, role="user"):
    text = "run this\n```python\n" + PAD + code + "```\n"
    return {"model": MODEL, "max_tokens": 8, "messages": [{"role": role, "content": [{"type": "text", "text": text}]}]}


def outcome(code, arg):
    ns: dict = {}
    exec(compile(code, "<case>", "exec"), ns)
    return ns["f"](arg)


@pytest.fixture(autouse=True)
def _clear():
    ws.clear_memo()


def test_python_has_no_with_else_statement():
    with pytest.raises(SyntaxError):
        ast.parse("with a:\n    pass\nelse:\n    pass\n")
    ast.parse("for a in b:\n    pass\nelse:\n    pass\n")        # control: an else Python does allow


def test_the_layer_is_registered_and_the_gateway_stage_knows_it():
    assert NAME in lk.LAYERS
    assert NAME in layer_catalog.RUN_NAMES and NAME in layer_catalog.CODE_NAMES
    assert lk.layer_mode(NAME, None, ON) == "on"
    assert lk.layer_mode(NAME, None, {}) == "off"


@pytest.mark.parametrize("headers,env", [
    (None, {KEY: "on", "CHEAPER_LAYERS_DISABLE": "1"}),
    ({"x-cheaper-layers-off": "all"}, ON),
    ({"X-Cheaper-Layers-Off": "other, with_else_simplify"}, ON),
    (None, {KEY: "yes"}),
    (None, {}),
])
def test_every_kill_switch_turns_the_layer_off(headers, env):
    b = body(src())
    out, ctx = ws.pre_forward(b, headers=headers, env=env)
    assert out is b and ctx is None


def test_another_layers_off_header_does_not_turn_this_one_off():
    _out, ctx = ws.pre_forward(body(src()), headers={"x-cheaper-layers-off": "with_simplify"}, env=ON)
    assert ctx is not None and ctx.applied


@pytest.mark.parametrize("code", [
    src(manager="open(x)"),
    src(manager="nullcontext() as c"),
    src(manager="nullcontext(x)"),
    src(manager="nullcontext(enter_result=x)"),
    src(head=""),                                                            # not imported from contextlib
    src(head="from mylib import nullcontext\n"),
    src(extra="nullcontext = make()\n"),                                     # rebound after the import
    src(extra="from mylib import *\n"),                                      # a star import can rebind it
    src(head="import contextlib\n", manager="contextlib.nullcontext()", extra="contextlib.nullcontext = Fake\n"),
    src(test="x"),
])
def test_an_unproven_or_non_constant_construct_is_left_intact(code):
    full = PAD + code
    r = ws.transform_source(full)
    assert r.changed is False and r.text == full, (code, r.text)
    assert "short_block" not in r.skipped and "parse" not in r.skipped


def test_a_non_constant_condition_never_inlines_its_else():
    code = PAD + ("from contextlib import nullcontext\n"
                  "def f(flag):\n    if flag:\n        a = 1\n    else:\n"
                  "        with nullcontext():\n            a = 2\n    return a\n")
    r = ws.transform_source(code)
    assert r.changed is False and r.text == code, r.text


def test_a_star_import_is_counted_as_an_unproven_name():
    assert ws.transform_source(PAD + src(extra="from mylib import *\n")).skipped.get("unproven_name") == 1


@pytest.mark.parametrize("code", [src(), src(head="import contextlib\n", manager="contextlib.nullcontext()")])
def test_a_constant_construct_is_simplified_and_behaves_the_same(code):
    r = ws.transform_source(PAD + code)
    assert r.changed and "with " not in r.text and "if 1" not in r.text and "y = 0" not in r.text
    assert outcome(r.text, 4) == outcome(PAD + code, 4) == 5


def test_a_false_condition_keeps_the_else_with_body():
    code = NULL + textwrap.dedent("""\
        def f(x):
            if 0:
                y = 100
            else:
                with nullcontext():
                    y = x + 2
            return y
        """)
    r = ws.transform_source(PAD + code)
    assert r.changed and "y = 100" not in r.text and "with " not in r.text
    assert outcome(r.text, 3) == outcome(PAD + code, 3) == 5


def test_the_floor_is_210_characters_of_the_whole_block():
    code = src()

    def sized(n):
        return "#" + "p" * (n - len(code) - 2) + "\n" + code

    assert ws.MIN_BLOCK_CHARS == 210 == len(sized(210)) and len(sized(209)) == 209
    assert ws.transform_source(sized(209)).skipped == {"short_block": 1}
    assert ws.transform_source(sized(210)).changed


def test_an_assistant_turn_and_a_tool_result_are_never_rewritten():
    b = body(src(), role="assistant")
    out, ctx = ws.pre_forward(b, env=ON)
    assert out is b and not ctx.applied
    text = b["messages"][0]["content"][0]["text"]
    tool = {"model": MODEL, "messages": [{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "t", "content": [{"type": "text", "text": text}]}]}]}
    out, ctx = ws.pre_forward(tool, env=ON)
    assert out is tool and not ctx.applied


def test_a_fault_in_the_transform_leaves_the_request_alone(monkeypatch):
    def boom(_src):
        raise RuntimeError("x")

    monkeypatch.setattr(ws._layer, "transform", boom)
    b = body(src())
    out, ctx = ws.pre_forward(b, env=ON)
    assert out is b and ctx.result.skipped.get("error") == 1


def run_stage(metrics, mode="on", status=200):
    b = body(src(extra=f"{MARK} = 1\n"))
    out, _headers, done = more_layers.apply_more(
        b, {}, req_headers={}, session="s", model=MODEL, record_event=metrics.record_layer_event, env={KEY: mode})
    done({"status": status, "usage_source": "body", "request_id": "req-1"})
    return b, out


def ledger(metrics):
    c = sqlite3.connect(metrics.db_path)
    try:
        c.row_factory = sqlite3.Row
        return [dict(r) for r in c.execute("SELECT * FROM layer_events")]
    finally:
        c.close()


def stable(summary):
    """The summary without its wall-clock fields, at any depth (timeseries.now, freshness.age_seconds)."""
    def scrub(v):
        if isinstance(v, dict):
            return {k: scrub(x) for k, x in v.items() if k not in ("generated_at", "now", "ts", "window", "age_seconds")}
        return [scrub(x) for x in v] if isinstance(v, list) else v
    return json.dumps(scrub(summary), sort_keys=True, default=str)


def test_an_applied_rewrite_books_tokens_and_dollars_apart_from_routing(tmp_path):
    m = Metrics(str(tmp_path / "m.db"))
    before = stable(m.summary())
    assert before == stable(m.summary()), "control: summary() must be stable or this proves nothing"
    b, out = run_stage(m)
    assert out is not b
    (row,) = ledger(m)
    assert row["layer"] == NAME and row["tokens_avoided"] > 0 and row["dollars_avoided"] > 0
    assert row["basis"] == "chars_over_3.5_no_tokenizer"
    totals = m.layer_summary()["layers"][NAME]
    assert totals["tokens_avoided"] == row["tokens_avoided"] and totals["dollars_avoided"] > 0
    assert stable(m.summary()) == before, "a layer row leaked into the routing savings figures"
    assert MARK not in json.dumps(row, default=str)


@pytest.mark.parametrize("mode,status", [("shadow", 200), ("on", 529)])
def test_a_shadow_or_failed_call_books_no_saving(tmp_path, mode, status):
    m = Metrics(str(tmp_path / "m.db"))
    run_stage(m, mode=mode, status=status)
    assert ledger(m) == []


def test_an_event_carries_counts_and_no_prompt_text():
    sink = lk.MemorySink()
    ws.pre_forward(body(src(extra=f"{MARK} = 1\n")), sink=sink, env=ON)
    (ev,) = sink.events
    assert ev.action == "apply" and ev.est_tokens_avoided > 0 and ev.detail["edits"] == 1
    assert MARK not in json.dumps(ev.to_dict(), default=str)


def test_p95_added_latency_on_a_large_realistic_request_is_under_the_budget():
    filler = "".join(f"def g{i}(a):\n    return a + {i}\n\n" for i in range(600))
    b = body(filler + src())
    assert len(b["messages"][0]["content"][0]["text"]) > 15_000
    times = []
    for _ in range(30):
        ws.clear_memo()                      # the cold path: a memo hit would measure nothing
        with lk.timed() as t:
            _out, ctx = ws.pre_forward(b, env=ON)
        assert ctx.applied
        times.append(t.ms)
    assert lk.p95(times) < lk.LATENCY_BUDGET_MS, lk.p95(times)
