"""Owner's rstrip-set spec section 6, on `if_else_simplify`: each acceptance criterion has a test that goes red when
its guardrail is removed. Doc: docs/infra-savings/2026-12-21-if-else-simplify.md."""
from __future__ import annotations

import sqlite3
import time

import pytest

import dead_branch
import if_else_simplify as ie
import layer_kit as lk
import metrics
import more_layers as ml

KEY = "CHEAPER_LAYER_IF_ELSE_SIMPLIFY"
ON = {KEY: "on"}
MARK = "# secret-marker-7f3a"


def constant(pad=40, mark=MARK):
    return f"{mark}\n# {'padding ' * pad}\nif True:\n    x = 1\nelse:\n    x = 2\n"


def fence(src):
    return "run this\n```python\n" + src + "```\n"


def body_of(text):
    return {"model": "claude-sonnet-5-5", "max_tokens": 64,
            "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


@pytest.fixture(autouse=True)
def _clean():
    ie.clear_memo()
    dead_branch.clear_memo()
    yield
    ie.clear_memo()


def test_a_constant_condition_keeps_only_the_taken_branch():
    r = ie.transform_source(constant())
    assert r.changed and r.text == constant().split("if True:")[0] + "x = 1\n"


@pytest.mark.parametrize("cond", ["flag", "check()", "a.b", "x > 1", "(y := 1)"])
def test_a_non_constant_condition_is_left_intact(cond):
    src = constant().replace("if True:", f"if {cond}:")
    r = ie.transform_source(src)
    assert r.changed is False and r.text == src and "short_block" not in r.skipped


def exact(n):
    """A qualifying block of exactly n characters."""
    tail = "if True:\n    x = 1\nelse:\n    x = 2\n"
    return "#" + "a" * (n - len(tail) - 2) + "\n" + tail


def test_the_floor_is_210_characters_which_is_60_tokens_at_chars_over_3_5():
    assert len(exact(209)) == 209 and len(exact(210)) == 210
    assert ie.cl.est_tokens_saved(209) < 60 <= ie.cl.est_tokens_saved(210) == 60
    assert ie.transform_source(exact(209)).skipped == {"short_block": 1}
    assert ie.transform_source(exact(210)).changed is True


def test_the_floor_is_applied_to_the_block_not_the_message():
    text = "word " * 500 + fence(exact(209))
    r = ie.process_text(text)
    assert r.changed is False and r.text == text and r.skipped == {"short_block": 1}


def test_the_original_block_is_kept_and_returned():
    src = constant()
    r = ie.process_text(fence(src))
    block = r.text.split("```python\n")[1][:-4]
    assert r.changed and block != src and ie.original(block) == src
    ie.clear_memo()
    assert ie.original(block) is None


def test_the_original_store_is_bounded(monkeypatch):
    monkeypatch.setattr(ie, "ORIGINALS_MAX", 2)
    made = [ie.transform_source(constant(mark=f"# n{i}")) for i in range(3)]
    assert ie.original(made[0].text) is None
    assert ie.original(made[2].text) == constant(mark="# n2")


def test_no_source_text_reaches_an_event():
    sink = lk.MemorySink()
    ie.pre_forward(body_of(fence(constant())), sink=sink, env=ON)
    assert sink.events and MARK not in repr(sink.events)


def run_stage(tmp_path, text, env, headers=None):
    ledger = metrics.Metrics(str(tmp_path / "ledger.db"))
    body = body_of(text)
    out, _, done = ml.apply_more(body, {}, req_headers=headers or {}, session="s1", model=body["model"],
                                 record_event=ledger.record_layer_event, env=env)
    done({"status": 200, "usage_source": "body", "request_id": "r1", "input_tokens": 9, "output_tokens": 2})
    with sqlite3.connect(tmp_path / "ledger.db") as c:
        rows = c.execute("SELECT layer, tokens_avoided, detail FROM layer_events").fetchall()
        routing = c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
    return body, out, rows, routing


def test_tokens_saved_are_logged_under_this_layer_apart_from_routing(tmp_path):
    body, out, rows, routing = run_stage(tmp_path, fence(constant()), ON)
    assert out != body and routing == 0 and [r[0] for r in rows] == ["if_else_simplify"]
    assert rows[0][1] > 0 and MARK not in rows[0][2]


@pytest.mark.parametrize("env,headers", [
    ({}, None),
    ({KEY: "off"}, None),
    ({KEY: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None),
    (ON, {"x-cheaper-layers-off": "if_else_simplify"}),
    (ON, {"x-cheaper-layers-off": "all"}),
])
def test_every_kill_switch_leaves_the_request_alone(tmp_path, env, headers):
    body, out, rows, _ = run_stage(tmp_path, fence(constant()), env, headers)
    assert out == body and rows == []


def test_shadow_changes_nothing_and_books_nothing(tmp_path):
    body, out, rows, _ = run_stage(tmp_path, fence(constant()), {KEY: "shadow"})
    assert out == body and rows == []


def test_with_dead_branch_on_too_one_construct_is_rewritten_once(tmp_path):
    # A false `if` with no else is the one shape both layers take. Padded past dead_branch's 525-character floor.
    text = fence("# " + "padding " * 80 + "\ndef f(x):\n    if False:\n        raise ValueError\n    return x\n")
    assert ie.transform_source(text.split("```python\n")[1][:-4]).changed
    assert dead_branch.transform_source(text.split("```python\n")[1][:-4]).changed
    ie.clear_memo(), dead_branch.clear_memo()
    both = {KEY: "on", "CHEAPER_LAYER_DEAD_BRANCH": "on"}
    body, out, rows, _ = run_stage(tmp_path, text, both)
    assert out != body and len(rows) == 1
    assert "if False" not in out["messages"][0]["content"][0]["text"]


def worst_block():
    head = "def f(x):\n" + "    x = x + 1  # filler filler filler filler filler\n" * 900
    ifs = "".join(f"    if True:\n        x = {i}\n    else:\n        x = 0\n" for i in range(40))
    return head + ifs + "    return x\n"


def test_the_worst_block_adds_no_more_than_200_ms():
    src = worst_block()
    assert 40_000 < len(src) <= ie.cl.MAX_SOURCE_CHARS
    times = []
    for _ in range(5):
        ie.clear_memo()
        t = time.perf_counter()
        ie.process_text(fence(src))
        times.append((time.perf_counter() - t) * 1000)
    assert sorted(times)[-1] <= 200, times
