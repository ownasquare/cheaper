"""Owner's generator-set spec section 6 (with sections 7 and 8), on `match_simplify`.

Each rule has a test, and every "left alone" assertion sits beside a case that does change.
Doc: docs/infra-savings/2026-12-21-match-simplify.md."""
from __future__ import annotations

import sqlite3
import sys

import pytest

import const_rules as cr
import layer_kit as lk
import match_const_simplify as mc
import match_simplify as ms
import metrics
import more_layers as ml

KEY = "CHEAPER_LAYER_MATCH_SIMPLIFY"
CONST_KEY = "CHEAPER_LAYER_MATCH_CONST_SIMPLIFY"
ON = {KEY: "on"}
MARK = "secret-marker-7f3a"
PAD = "# " + "padding " * 40 + "\n"
needs_match = pytest.mark.skipif(sys.version_info < (3, 10), reason="match statements need Python 3.10")

TAIL = ("def f(x):\n    match 2:\n        case 1:\n            return x - 1\n"
        "        case 2:\n            return x + 1\n        case _:\n            return 0\n")
TWO_FORMS = ("def f(x):\n    match 1:\n        case 1:\n            x += 1\n"
             "    match 2:\n        case 1 | 2:\n            x += 2\n    return x\n")


@pytest.fixture(autouse=True)
def _clean():
    ms.clear_memo()
    mc.clear_memo()
    yield
    ms.clear_memo()
    mc.clear_memo()


def exact(n, tail=TAIL):
    """A block of exactly n characters: one comment line, then `tail`."""
    return "#" + "a" * (n - len(tail) - 2) + "\n" + tail


def fence(src):
    return "run this\n```python\n" + src + "```\n"


def body_of(text):
    return {"model": "claude-sonnet-5-5", "max_tokens": 64,
            "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


def outcome(src, arg):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    try:
        return ("ok", ns["f"](arg))
    except Exception as e:
        return ("raise", type(e).__name__)


def assert_same_values(before, after, args=(0, 5, -3)):
    for x in args:
        assert outcome(after, x) == outcome(before, x), (x, after)


def one_match(cases, subject="2"):
    return PAD + f"def f(x):\n    match {subject}:\n" + cases + "    return x\n"


# ---------------------------------------------------------------- 6.3: the owner's unit test

@needs_match
def test_a_constant_match_keeps_only_the_matching_case():
    src = PAD + TAIL
    r = ms.transform_source(src)
    assert r.changed and r.edits == 1 and r.text == PAD + "def f(x):\n    return x + 1\n"
    assert_same_values(src, r.text)


@needs_match
@pytest.mark.parametrize("subject,cases,reason", [
    ("x", "        case 2:\n            x += 1\n", None),
    ("len('ab') + x", "        case 2:\n            x += 1\n", None),
    ("2", "        case y:\n            x = y\n", "unsupported_pattern"),
    ("2", "        case C.TWO:\n            x += 1\n", "unsupported_pattern"),
    ("(1, 2)", "        case [a, b]:\n            x = a\n", "unsupported_pattern"),
    ("2", "        case int():\n            x += 1\n", "unsupported_pattern"),
    ("2", "        case 1 | 2:\n            x += 1\n", "unsupported_pattern"),
    ("2", "        case 2 if x:\n            x += 1\n", "guard"),
])
def test_a_non_constant_match_is_left_intact(subject, cases, reason):
    src = one_match(cases, subject)
    r = ms.transform_source(src)
    assert r.changed is False and r.text == src
    assert r.skipped == ({reason: 1} if reason else {})


@needs_match
@pytest.mark.parametrize("cases", [
    "        case 2 if 1:\n            x += 1\n        case _:\n            x += 9\n",
    "        case 2 if 0:\n            x += 9\n        case _:\n            x += 1\n",
    "        case 2:\n            x += 1\n        case y:\n            x = y\n",
])
def test_constant_guards_are_decided_and_cases_after_the_hit_may_be_non_constant(cases):
    src = one_match(cases)
    r = ms.transform_source(src)
    assert r.changed and "match " not in r.text and "x += 1" in r.text
    assert_same_values(src, r.text)


@needs_match
def test_a_dropped_case_that_would_unbind_a_later_name_blocks_the_rewrite():
    cases = "        case 2:\n            x += 1\n        case y:\n            pass\n"
    used = one_match(cases).replace("    return x\n", "    return y\n")
    r = ms.transform_source(used)
    assert r.changed is False and r.skipped == {"scope_effect": 1}
    assert ms.transform_source(one_match(cases)).changed is True


@needs_match
def test_no_matching_literal_case_removes_the_statement():
    src = PAD + "def f(x):\n    match 9:\n        case 1:\n            return 1\n"
    r = ms.transform_source(src)
    assert r.text == PAD + "def f(x):\n    pass\n"
    assert_same_values(src, r.text)


@needs_match
def test_a_body_on_the_case_line_is_left_alone():
    src = one_match("        case 2: x += 1\n")
    r = ms.transform_source(src)
    assert r.changed is False and r.skipped == {"inline_body": 1}
    assert ms.transform_source(one_match("        case 2:\n            x += 1\n")).changed is True


@needs_match
def test_match_written_without_a_space_is_not_looked_at_in_a_request():
    src = PAD + "def f(x):\n    match(2):\n        case 2:\n            return x\n"
    assert ms.transform_source(src).changed is True
    r = ms.process_text(fence(src))
    assert r.changed is False and r.blocks == 0


# ---------------------------------------------------------------- 6.3: blocks under 80 tokens

@needs_match
def test_the_floor_is_280_characters_which_is_80_tokens_at_chars_over_3_5():
    assert len(exact(279)) == 279 and len(exact(280)) == 280
    assert ms.cl.est_tokens_saved(279) < 80 <= ms.cl.est_tokens_saved(280) == 80
    r = ms.transform_source(exact(279))
    assert r.changed is False and r.skipped == {"short_block": 1}
    assert ms.transform_source(exact(280)).changed is True


@needs_match
def test_the_floor_is_applied_to_the_code_block_not_the_match_or_the_message():
    assert len(TAIL) < 280
    text = "word " * 500 + fence(exact(279))
    r = ms.process_text(text)
    assert r.changed is False and r.text == text and r.skipped == {"short_block": 1}
    assert ms.process_text(fence(exact(280))).changed is True


# ---------------------------------------------------------------- 6.3 and 7: logged with tokens saved

def run_stage(tmp_path, text, env, headers=None, usage_source="body", name="ledger.db"):
    ledger = metrics.Metrics(str(tmp_path / name))
    body = body_of(text)
    out, _, done = ml.apply_more(body, {}, req_headers=headers or {}, session="s1", model=body["model"],
                                 record_event=ledger.record_layer_event, env=env)
    done({"status": 200, "usage_source": usage_source, "request_id": "r1", "input_tokens": 9, "output_tokens": 2})
    with sqlite3.connect(tmp_path / name) as c:
        rows = c.execute("SELECT layer, tokens_avoided, basis, detail FROM layer_events "
                         "WHERE layer LIKE 'match%' ORDER BY layer").fetchall()
        routing = c.execute("SELECT COUNT(*) FROM decisions").fetchone()[0]
    return body, out, rows, routing


def sent_text(out):
    return out["messages"][0]["content"][0]["text"]


def test_the_layer_is_registered_and_off_by_default():
    assert "match_simplify" in lk.LAYERS
    assert lk.layer_mode("match_simplify", None, {}) == "off"
    assert lk.layer_mode("match_simplify", None, ON) == "on"


@needs_match
def test_the_event_and_the_row_carry_the_tokens_saved_apart_from_routing(tmp_path):
    src = PAD + TAIL
    sink = lk.MemorySink()
    ms.pre_forward(body_of(fence(src)), sink=sink, env=ON)
    ev = sink.events[-1]
    saved = int((len(src) - len(ms.transform_source(src).text)) / 3.5)
    assert (ev.layer, ev.action, ev.est_tokens_avoided, ev.est_basis) == (
        "match_simplify", "apply", saved, "chars_over_3.5_no_tokenizer") and saved > 0
    body, out, rows, routing = run_stage(tmp_path, fence(src), ON)
    assert out != body and routing == 0
    assert [r[:3] for r in rows] == [("match_simplify", saved, ev.est_basis)]


@needs_match
def test_a_call_without_provider_reported_usage_books_nothing(tmp_path):
    body, out, rows, _ = run_stage(tmp_path, fence(PAD + TAIL), ON, usage_source="estimate")
    assert out != body and rows == []


@needs_match
def test_shadow_changes_nothing_and_books_nothing(tmp_path):
    sink = lk.MemorySink()
    body = body_of(fence(PAD + TAIL))
    out, _ = ms.pre_forward(body, sink=sink, env={KEY: "shadow"})
    assert out is body and sink.events[-1].action == "shadow" and sink.events[-1].est_tokens_avoided > 0
    body, out, rows, _ = run_stage(tmp_path, fence(PAD + TAIL), {KEY: "shadow"})
    assert out == body and rows == []


# ---------------------------------------------------------------- 8: kill switch

@needs_match
@pytest.mark.parametrize("env,headers", [
    ({}, None),
    ({KEY: "off"}, None),
    ({KEY: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None),
    (ON, {"x-cheaper-layers-off": "match_simplify"}),
    (ON, {"x-cheaper-layers-off": "all"}),
])
def test_every_kill_switch_returns_the_callers_body_with_no_event(tmp_path, env, headers):
    sink = lk.MemorySink()
    body = body_of(fence(PAD + TAIL))
    out, ctx = ms.pre_forward(body, headers=headers, sink=sink, env=env)
    assert out is body and ctx is None and sink.events == []
    body, out, rows, _ = run_stage(tmp_path, fence(PAD + TAIL), env, headers)
    assert out == body and rows == []
    out, _ = ms.pre_forward(body, sink=sink, env={KEY: "shadow"})
    assert out is body and len(sink.events) == 1


# ---------------------------------------------------------------- with match_const_simplify also on

BOTH_ON = {KEY: "on", CONST_KEY: "on"}


@needs_match
def test_with_both_on_one_match_is_edited_once_and_booked_once(tmp_path):
    src = PAD + TAIL
    body, out, rows, _ = run_stage(tmp_path, fence(src), BOTH_ON)
    assert sent_text(out) == fence(PAD + "def f(x):\n    return x + 1\n")
    assert [r[0] for r in rows] == ["match_simplify"] and '"edits":1' in rows[0][3]


@needs_match
def test_an_or_pattern_goes_only_to_match_const_simplify(tmp_path):
    src = one_match("        case 1 | 2:\n            x += 1\n")
    body, out, rows, _ = run_stage(tmp_path, fence(src), BOTH_ON)
    assert out != body and [r[0] for r in rows] == ["match_const_simplify"]


@needs_match
def test_two_different_matches_are_booked_once_each_and_never_more_than_the_text_removed(tmp_path):
    text = fence(PAD + TWO_FORMS)
    _, out, rows, _ = run_stage(tmp_path, text, BOTH_ON, name="both.db")
    assert [r[0] for r in rows] == ["match_const_simplify", "match_simplify"]
    assert "match " not in sent_text(out)
    ms.clear_memo(), mc.clear_memo()
    _, alone_out, alone, _ = run_stage(tmp_path, text, {CONST_KEY: "on"}, name="alone.db")
    assert sent_text(alone_out) == sent_text(out)
    assert sum(r[1] for r in rows) <= alone[0][1]


@needs_match
def test_the_first_edit_can_take_a_block_under_the_second_layers_floor(tmp_path):
    # Documented limit, not a double count: with both on this block keeps one match that
    # match_const_simplify alone would have removed.
    src = exact(290, TWO_FORMS)
    _, out, rows, _ = run_stage(tmp_path, fence(src), BOTH_ON, name="both.db")
    assert [r[0] for r in rows] == ["match_simplify"] and "match 2:" in sent_text(out)
    ms.clear_memo(), mc.clear_memo()
    _, alone_out, _, _ = run_stage(tmp_path, fence(src), {CONST_KEY: "on"}, name="alone.db")
    assert "match " not in sent_text(alone_out)


@needs_match
def test_two_shadow_layers_estimate_the_same_match_and_book_nothing(tmp_path):
    estimates = []
    for mod, key in ((ms, KEY), (mc, CONST_KEY)):
        sink = lk.MemorySink()
        mod.pre_forward(body_of(fence(PAD + TAIL)), sink=sink, env={key: "shadow"})
        estimates.append(sink.events[-1].est_tokens_avoided)
    assert estimates[0] == estimates[1] > 0
    body, out, rows, _ = run_stage(tmp_path, fence(PAD + TAIL), {KEY: "shadow", CONST_KEY: "shadow"})
    assert out == body and rows == []


@needs_match
def test_shadow_here_beside_const_on_books_only_the_layer_that_applied(tmp_path):
    body, out, rows, _ = run_stage(tmp_path, fence(PAD + TAIL), {KEY: "shadow", CONST_KEY: "on"})
    assert out != body and [r[0] for r in rows] == ["match_const_simplify"]


# ---------------------------------------------------------------- failure modes

@pytest.mark.parametrize("body", [None, "x", [], {}, {"model": "m"}, {"model": "m", "messages": "x"}])
def test_a_body_of_the_wrong_shape_comes_back_counted(body):
    sink = lk.MemorySink()
    out, _ = ms.pre_forward(body, sink=sink, env=ON)
    assert out is body and sink.events[-1].action == "skip:provider_or_shape"


def test_junk_inside_the_messages_comes_back_untouched():
    body = {"model": "m", "messages": [None, "x", {"role": "user", "content": [None, {"type": "text", "text": None}]}]}
    sink = lk.MemorySink()
    out, _ = ms.pre_forward(body, sink=sink, env=ON)
    assert out is body and sink.events[-1].action == "skip:none"


@pytest.mark.parametrize("src,reason", [
    (PAD + "match 2:\n  case\n", "parse"),
    ("match 2:\n    case 2:\n        x = 1\n" + "# filler\n" * 7000, "size"),
])
def test_unparsable_and_oversize_blocks_come_back_counted(src, reason):
    body = body_of(fence(src))
    sink = lk.MemorySink()
    out, _ = ms.pre_forward(body, sink=sink, env=ON)
    assert out is body and sink.events[-1].detail["skipped"] == {reason: 1}


# ---------------------------------------------------------------- privacy

@needs_match
def test_no_source_text_reaches_an_event_or_a_row(tmp_path):
    text = fence("# " + MARK + "\n" + PAD + TAIL)
    sink = lk.MemorySink()
    ms.pre_forward(body_of(text), sink=sink, env=ON)
    _, _, rows, _ = run_stage(tmp_path, text, ON)
    assert sink.events and rows and MARK not in repr(sink.events) and MARK not in repr(rows)


# ---------------------------------------------------------------- before Python 3.10

def test_without_match_support_the_source_comes_back_unchanged(monkeypatch):
    monkeypatch.setattr(cr, "_MATCH", None)
    src = PAD + TAIL
    r = ms.transform_source(src)
    assert r.changed is False and r.text == src
    body = body_of(fence(src))
    out, _ = ms.pre_forward(body, env=ON)
    assert out is body


@needs_match
def test_with_match_support_the_same_source_is_rewritten():
    assert ms.transform_source(PAD + TAIL).changed is True
