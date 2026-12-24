"""Owner's rstrip-set spec section 6, on `if_else_simplify`: each acceptance criterion has a test that goes red when
its guardrail is removed. Doc: docs/infra-savings/2026-12-21-if-else-simplify.md."""
from __future__ import annotations

import sqlite3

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


def test_two_blocks_with_one_rewrite_never_return_the_wrong_original():
    a, b = constant(), constant().replace("x = 2", "x = 3")
    ra, rb = ie.transform_source(a), ie.transform_source(b)
    assert ra.changed and ra.text == rb.text
    assert ie.original(ra.text) is None
    ie.transform_source(a)
    assert ie.original(ra.text) is None


def test_the_original_store_is_bounded_by_characters(monkeypatch):
    monkeypatch.setattr(ie, "ORIGINALS_CHARS", len(constant(mark="# n0")) + 1)
    first, second = ie.transform_source(constant(mark="# n0")), ie.transform_source(constant(mark="# n1"))
    assert ie.original(first.text) is None and ie.original(second.text) == constant(mark="# n1")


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


def test_the_event_and_the_row_carry_the_estimate_and_its_basis(tmp_path):
    sink = lk.MemorySink()
    ie.pre_forward(body_of(fence(constant())), sink=sink, env=ON)
    ev = sink.events[-1]
    assert (ev.layer, ev.action, ev.est_basis) == (ie.LAYER, "apply", "chars_over_3.5_no_tokenizer")
    assert ev.est_tokens_avoided == ie.cl.est_tokens_saved(ie.transform_source(constant()).chars_removed) > 0
    run_stage(tmp_path, fence(constant()), ON)
    with sqlite3.connect(tmp_path / "ledger.db") as c:
        assert c.execute("SELECT basis, tokens_avoided FROM layer_events").fetchall() == [
            (ev.est_basis, ev.est_tokens_avoided)]


def test_two_shadow_layers_estimate_the_same_construct_and_book_nothing(tmp_path):
    text = fence("# " + "padding " * 80 + "\ndef f(x):\n    if False:\n        raise ValueError\n    return x\n")
    for mod, key in ((ie, KEY), (dead_branch, "CHEAPER_LAYER_DEAD_BRANCH")):
        sink = lk.MemorySink()
        mod.pre_forward(body_of(text), sink=sink, env={key: "shadow"})
        assert sink.events[-1].est_tokens_avoided > 0
    ie.clear_memo(), dead_branch.clear_memo()
    body, out, rows, _ = run_stage(tmp_path, text, {KEY: "shadow", "CHEAPER_LAYER_DEAD_BRANCH": "shadow"})
    assert out == body and rows == []


def timed_cold(text, runs=40):
    """p95 of cold `pre_forward` calls, measured the way the kit and the sibling layers measure it."""
    times = []
    for _ in range(runs):
        ie.clear_memo()
        with lk.timed() as t:
            ie.pre_forward(body_of(text), env=ON)
        times.append(t.ms)
    return lk.p95(times)


def statements(n=80):
    return "".join(f"v{i} = compute(v, {i})  # filler filler filler\n" for i in range(n))


def test_a_cold_request_of_many_blocks_stays_under_200_ms_at_p95():
    body = many([statements() + constant(mark=f"# n{i}") for i in range(25)])
    assert len(body["messages"][0]["content"]) == 25 and ie.process_body(body)[1].edits == 25
    assert timed_cold_body(body) < lk.LATENCY_BUDGET_MS


def many(blocks):
    """One user message with a text block per source."""
    content = [{"type": "text", "text": fence(b)} for b in blocks]
    return {**body_of(""), "messages": [{"role": "user", "content": content}]}


def timed_cold_body(body, runs=40):   # 40 samples, so p95 is a percentile: under 20 it is the single slowest run
    times = []
    for _ in range(runs):
        ie.clear_memo()
        with lk.timed() as t:
            ie.pre_forward(body, env=ON)
        times.append(t.ms)
    return lk.p95(times)


def padded(chars, ifs, body="    if 1:\n        x = {i}\n"):
    """A function of about `chars` characters holding `ifs` constant `if`s."""
    tail = "".join(body.format(i=i) for i in range(ifs)) + "    return x\n"
    line = "    x = x + 1  # filler filler filler filler filler\n"
    return "def f(x):\n" + line * ((chars - len(tail)) // len(line)) + tail


@pytest.mark.parametrize("chars,ifs", [(4_800, 40), (59_000, 2)])
def test_the_most_work_that_is_still_rewritten_stays_under_200_ms(chars, ifs):
    src = padded(chars, ifs)
    assert 0.85 * ie.WORK_MAX < len(src) * (ifs + 1) <= ie.WORK_MAX
    assert ie.transform_source(src).edits == ifs, "the edit path must have run"
    assert ie.process_body(body_of(fence(src)))[1].edits == ifs, "the request budget admits one such block"
    assert timed_cold(fence(src)) < lk.LATENCY_BUDGET_MS


@pytest.mark.parametrize("body", ["    if 1:\n        x = {i}\n", "    if 1: x = {i}\n"])
def test_a_block_over_the_work_bound_is_left_whole_and_quickly(body):
    src = padded(48_000, 40, body)
    r = ie.transform_source(src)
    assert r.changed is False and r.text == src and r.skipped == {"work_bound": 1}
    assert timed_cold(fence(src)) < lk.LATENCY_BUDGET_MS


def test_a_cold_request_of_900k_characters_stays_under_200_ms_at_p95():
    body = many([statements(1100) + constant(mark=f"# n{i}") for i in range(16)])
    agg = ie.process_body(body)[1]
    assert sum(len(b["text"]) for b in body["messages"][0]["content"]) > 750_000
    assert agg.edits >= 1 and agg.skipped["request_budget"] >= 10, agg.skipped
    assert timed_cold_body(body) < lk.LATENCY_BUDGET_MS


def test_appending_a_block_never_changes_what_earlier_blocks_got():
    blocks = [statements(1100) + constant(mark=f"# n{i}") for i in range(6)]
    short, _ = ie.process_body(many(blocks[:4]))
    ie.clear_memo()
    ie.process_body(many(blocks[4:]))          # seen first on another request: must not be cached as refused
    long, _ = ie.process_body(many(blocks))
    assert long["messages"][0]["content"][:4] == short["messages"][0]["content"]


@pytest.mark.parametrize("extra", [
    {"system": "if (ready) go\nif \"x\" then\n" * 2000},
    {"messages": [{"role": "user", "content": "if not (this) is prose\n" * 7000 + fence(constant())}]},
])
def test_prose_never_spends_the_request_budget(extra):
    body = {**body_of(fence(constant())), **extra}
    agg = ie.process_body(body)[1]
    assert agg.edits >= 1 and "request_budget" not in agg.skipped, agg.skipped
