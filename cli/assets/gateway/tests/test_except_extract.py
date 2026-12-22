"""except_extract: a shadow scanner that never rewrites a request.

What is pinned, with expected values computed by hand from the fixture text:
  * a handler's identity is its ast.dump with the exception-name binding normalized, so three
    copies that differ only in `as e` / `as err` / `as exc` are one handler, and a real difference
    (one literal) is a different one;
  * only multi-line handlers count, a non-Python or unparseable block is `[]`, never an exception;
  * edits are exact-span replacements: every byte outside a replaced body is untouched, the first
    copy stays, and the result parses (and a copy below three, or a body shorter than the pointer,
    is never touched);
  * `scan_request` returns the caller's own body object in every mode, is off by default, and obeys
    the three kill switches the same way `layer_kit.layer_mode` does;
  * the event carries counts and sizes only, never a line of the scanned text.
"""

from __future__ import annotations

import ast
import json
import random

import pytest

import except_extract as ex
from ci_budget import latency_budget_ms
import layer_kit as lk

SHADOW = {"CHEAPER_LAYER_EXCEPT_EXTRACT": "shadow"}


def _copy(name: str, call: str) -> str:
    return (f"    try:\n        a.{call}()\n    except ValueError as {name}:\n"
            f'        log.warning("step failed: %s", {name})\n'
            f'        metrics.bump("step_failed", reason=str({name}))\n'
            f'        return {{"ok": False, "error": str({name}), "retry": True}}\n')


THREE = "def f(a):\n" + _copy("e", "go") + _copy("err", "stop") + _copy("exc", "done")
POINTER = "pass  # same body as the first identical handler above"


def test_the_pointer_is_a_comment_on_a_pass_and_not_a_call():
    assert ex.pointer() == POINTER and len(POINTER) == 54
    assert "(" not in ex.pointer()                      # there is no shared function to call
    assert ex.pointer(7) == "pass  # same body as the handler at line 7"


def test_the_exception_name_does_not_change_a_handlers_identity():
    hs = ex.find_handlers(THREE)
    assert len(hs) == 3
    assert len({h.ident for h in hs}) == 1
    assert len({h.text_ident for h in hs}) == 3         # the bodies DO differ as text
    assert [h.body_chars for h in hs] == [145, 151, 151]


def test_a_real_difference_is_a_different_handler():
    other = THREE.replace('"retry": True', '"retry": False', 1)
    ids = [h.ident for h in ex.find_handlers(other)]
    assert ids[0] != ids[1] and ids[1] == ids[2]


def test_a_different_exception_type_is_a_different_handler():
    other = THREE.replace("except ValueError as err", "except KeyError as err")
    ids = [h.ident for h in ex.find_handlers(other)]
    assert ids[0] == ids[2] and ids[1] != ids[0]


def test_a_rebinding_inside_the_body_keeps_the_real_name():
    src = ("def f():\n    try:\n        g()\n    except E as e:\n        k = lambda e: e\n        return k(1)\n")
    def handler(text):
        return [n for n in ast.walk(ast.parse(text)) if isinstance(n, ast.ExceptHandler)][0]

    assert ex._only_names(handler(src), "e") is False   # `lambda e` binds the same identifier
    assert ex._only_names(handler(src.replace("k = lambda e: e", "k = str(e)")), "e") is True


def test_one_line_handlers_and_unparseable_text_yield_nothing():
    assert ex.find_handlers("try:\n    a()\nexcept E: pass\n") == []
    for junk in ("def (:", "except", "", None, 12, b"except", "x" * 50, "a\rexcept:\r  b\n"):
        assert ex.find_handlers(junk) == []
    assert ex.find_handlers("except" * 1 + "x" * (ex.MAX_SOURCE_CHARS + 1)) == []


def test_offsets_are_bytes_so_multibyte_text_before_a_handler_is_safe():
    src = '# caf\u00e9 \u2192 \u65e5\u672c\nS = "\u00e9\u00e9"\n' + THREE
    out = ex.apply_plan(src, ex.plan(src))
    assert out is not None and out.count(POINTER) == 2
    assert out.startswith('# caf\u00e9 \u2192 \u65e5\u672c\nS = "\u00e9\u00e9"\n')


def test_three_identical_handlers_leave_the_first_and_shorten_the_rest():
    p = ex.plan(THREE)
    assert (p.handlers, len(p.groups), len(p.edits)) == (3, 1, 2)
    assert p.groups[0].copies == 3 and p.groups[0].text_same == 1 and p.groups[0].body_chars == 145
    assert p.chars_saved == 2 * (151 - 54) == 194
    out = ex.apply_plan(THREE, p)
    assert out == "def f(a):\n" + _copy("e", "go") + _swap(_copy("err", "stop")) + _swap(_copy("exc", "done"))
    ast.parse(out)


def _swap(copy_text: str) -> str:
    head, _, _ = copy_text.partition("        log.warning")
    return head + "        " + POINTER + "\n"


def test_bytes_outside_a_replaced_body_are_untouched_including_comments():
    src = THREE.replace("    try:\n        a.stop", "    # keep me\n\n    try:\n        a.stop")
    src = src.replace('"retry": True}\n    try:\n        a.done', '"retry": True}  # trailing\n    try:\n        a.done')
    out = ex.apply_plan(src, ex.plan(src))
    assert out is not None and "    # keep me\n\n    try:\n        a.stop" in out
    assert POINTER + "  # trailing\n" in out             # a comment after the span survives, after the pointer
    assert out.count("\n    try:\n        a.done") == 1


def test_two_copies_are_never_touched_and_neither_is_a_short_body():
    two = "def f(a):\n" + _copy("e", "go") + _copy("e", "stop")
    assert ex.plan(two).edits == () and ex.plan(two).groups == ()
    short = "def f(a):\n" + "".join(
        f"    try:\n        a.{c}()\n    except E as e:\n        log.warning(e)\n        raise\n" for c in "xyz")
    assert ex.plan(short).edits == ()                    # a body under 80 chars is not worth the pointer
    assert len(ex.plan(short, min_body_chars=1).groups) == 1
    assert ex.plan(short, min_body_chars=1).edits == ()  # and at 24 chars it would LOSE against 54
    assert ex.plan(THREE, min_copies=4).edits == ()


def test_a_unique_handler_is_sent_in_full():
    uniq = THREE.replace('"retry": True', '"retry": False', 1).replace('"retry": True', '"retry": None', 1)
    p = ex.plan(uniq)
    assert p.edits == () and p.groups == () and ex.apply_plan(uniq, p) == uniq
    assert ex.apply_plan("def (:", ex.plan("def (:")) == "def (:"      # nothing to replace, nothing parsed


def test_an_edit_that_would_break_the_syntax_is_refused():
    broken = ex.Plan(1, (), ((0, 5, "(("),), 0)
    assert ex.apply_plan("x = 1\n", broken) is None                  # fail closed: send the original
    assert ex.apply_plan(None, broken) is None


def test_random_mixes_of_copies_always_yield_valid_disjoint_edits():
    rng = random.Random(7)
    names = ["e", "err", "exc", "boom"]
    for _ in range(60):
        kinds = [rng.choice(["go", "stop", "done"]) for _ in range(rng.randint(0, 7))]
        src = "def f(a):\n    pass\n" + "".join(
            _copy(rng.choice(names), k) if rng.random() < 0.7 else _copy("e", k).replace("True", "False")
            for k in kinds)
        p = ex.plan(src)
        spans = [(a, b) for a, b, _ in p.edits]
        assert all(x[1] <= y[0] for x, y in zip(spans, spans[1:]))
        out = ex.apply_plan(src, p)
        assert out is not None
        ast.parse(out)
        if not p.edits:
            assert out == src
        else:
            assert len(out) == len(src) - p.chars_saved


def test_numbered_file_views_are_stripped_and_unnumbered_text_is_left_alone():
    numbered = "\n".join(f"{i + 1}\t{ln}" for i, ln in enumerate(THREE.split("\n")))
    clean, first = ex.strip_line_numbers(numbered)
    assert clean == THREE and first == 1
    arrow = "\n".join(f"{i + 40:>6}\u2192{ln}" for i, ln in enumerate(THREE.split("\n")))
    assert ex.strip_line_numbers(arrow) == (THREE, 40)
    for plain in (THREE, "", "7 not tabbed\n8\tcode", "1\tfine\nbroken line"):
        assert ex.strip_line_numbers(plain) == (plain, None)


def test_a_pointer_can_name_the_line_of_the_first_copy_in_a_numbered_view():
    p = ex.plan(THREE, first_line_no=100)
    out = ex.apply_plan(THREE, p)
    assert out is not None and out.count("pass  # same body as the handler at line 103") == 2


# ------------------------------------------------------------------------------- the request scan

def req(*messages, system=None):
    b = {"model": "claude-x", "max_tokens": 1000, "messages": list(messages)}
    if system is not None:
        b["system"] = system
    return b


def user(*texts):
    return {"role": "user", "content": [{"type": "text", "text": t} for t in texts]}


def test_a_first_copy_in_a_file_view_and_later_copies_in_text_are_one_group():
    first = "def f(a):\n" + _copy("e", "go")
    view = "\n".join(f"{i + 1}\t{ln}" for i, ln in enumerate(first.split("\n")))
    body = req({"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": view}]},
               user("def g(a):\n" + _copy("err", "stop") + _copy("exc", "done")))
    s = ex.scan(body)
    assert (s.groups, s.copies, s.replaceable, s.reason) == (1, 3, 2, "")
    assert s.by_source == (("user_text", 2),)
    assert s.chars_saved == 2 * (151 - 54) and s.est_tokens_saveable == lk.est_tokens(194)
    assert (s.top_copies, s.top_body_chars) == (3, 145)


def test_assistant_text_is_never_scanned_and_a_system_block_is():
    assert ex.scan(req({"role": "assistant", "content": THREE})).reason == "no_text"
    s = ex.scan(req(user("hello"), system=[{"type": "text", "text": THREE}]))
    assert s.groups == 1 and s.by_source == (("system", 2),)


def test_a_later_tool_use_that_quotes_a_replaced_body_is_counted():
    quoted = _copy("err", "stop").split("ValueError as err:\n", 1)[1]
    body = req(user(THREE),
               {"role": "assistant", "content": [{"type": "tool_use", "id": "t", "name": "Edit",
                                                  "input": {"old_string": quoted, "new_string": "x"}}]},
               user("ok"))
    assert ex.scan(body).quote_back == 1
    assert ex.scan(req(user(THREE))).quote_back == 0


def test_the_scan_is_bounded_and_never_raises_on_junk():
    many = req(*[user("# except except except\nx = 1") for _ in range(ex.MAX_BLOCKS + 5)])
    assert ex.scan(many).reason == "truncated"
    for junk in (None, 3, "s", [], {}, {"messages": None}, {"messages": [None, 4, {"role": "user"}]},
                 {"messages": [{"role": "user", "content": [None, {"type": "tool_result", "content": 5}]}]}):
        assert isinstance(ex.scan(junk), ex.Scan)


# ------------------------------------------------------------------- mode, kill switches, the event

def test_the_layer_is_off_by_default_and_a_typo_is_off():
    assert ex.mode(None, {}) == "off"
    assert ex.mode(None, {"CHEAPER_LAYER_EXCEPT_EXTRACT": "shdow"}) == "off"
    assert ex.mode(None, SHADOW) == "shadow"
    assert ex.mode(None, {"CHEAPER_LAYER_EXCEPT_EXTRACT": " ON "}) == "on"


def test_the_three_kill_switches():
    on = {"CHEAPER_LAYER_EXCEPT_EXTRACT": "on"}
    assert ex.mode(None, {**on, "CHEAPER_LAYERS_DISABLE": "1"}) == "off"
    assert ex.mode({"x-cheaper-layers-off": "all"}, on) == "off"
    assert ex.mode({"X-Cheaper-Layers-Off": "hoist, except_extract"}, on) == "off"
    assert ex.mode({"x-cheaper-layers-off": "hoist"}, on) == "on"      # another layer's switch


def test_mode_agrees_with_layer_kit_once_the_name_is_registered(monkeypatch):
    envs = [{}, SHADOW, {"CHEAPER_LAYER_EXCEPT_EXTRACT": "on"}, {"CHEAPER_LAYER_EXCEPT_EXTRACT": "x"},
            {**SHADOW, "CHEAPER_LAYERS_DISABLE": "true"}]
    heads = [None, {"x-cheaper-layers-off": "all"}, {"x-cheaper-layers-off": "except_extract"},
             {"x-cheaper-layers-off": "other"}]
    before = [[ex.mode(h, e) for h in heads] for e in envs]
    monkeypatch.setattr(lk, "LAYERS", lk.LAYERS + (ex.LAYER,))
    assert [[lk.layer_mode(ex.LAYER, h, e) for h in heads] for e in envs] == before
    assert [[ex.mode(h, e) for h in heads] for e in envs] == before


def test_off_costs_one_environment_read_and_returns_the_same_body():
    body = req(user(THREE))
    sink = lk.MemorySink()
    out, s = ex.scan_request(body, env={}, sink=sink)
    assert out is body and s is None and sink.events == []


@pytest.mark.parametrize("m", ["shadow", "on"])
def test_shadow_and_on_both_return_the_callers_own_untouched_body(m):
    body = req(user(THREE))
    snapshot = json.dumps(body, sort_keys=True)
    sink = lk.MemorySink()
    out, s = ex.scan_request(body, env={"CHEAPER_LAYER_EXCEPT_EXTRACT": m}, sink=sink, session="s1")
    assert out is body and json.dumps(body, sort_keys=True) == snapshot
    assert s is not None and s.replaceable == 2
    (ev,) = sink.events
    assert (ev.layer, ev.mode, ev.action, ev.applied, ev.reason, ev.session) == (
        "except_extract", m, "shadow", False, "repeat", "s1")
    assert ev.est_tokens_avoided is None                # nothing was avoided: it only measured
    assert ev.detail["replaceable"] == 2 and ev.detail["on_is_shadow"] is (m == "on")


def test_the_event_and_counters_carry_numbers_and_never_a_line_of_the_text():
    sink = lk.MemorySink()
    ex.COUNTERS.reset()
    ex.scan_request(req(user(THREE)), env=SHADOW, sink=sink)
    blob = json.dumps(sink.events[0].to_dict()) + json.dumps(ex.COUNTERS.snapshot())
    for needle in ("step failed", "metrics", "retry", "ValueError", "log.warning"):
        assert needle not in blob
    snap = ex.COUNTERS.snapshot()
    assert (snap["requests"], snap["with_repeat"], snap["replaceable"], snap["chars_saveable"]) == (1, 1, 2, 194)


def test_no_repeat_is_a_skip_event_and_not_an_error():
    sink = lk.MemorySink()
    ex.scan_request(req(user("# except except except\nx = 1")), env=SHADOW, sink=sink)   # passes the word gate
    assert (sink.events[0].action, sink.events[0].reason) == ("skip:no_repeat", "no_repeat")


def _many_small_handlers(n: int) -> str:
    return "".join(f"def f{i}(a):\n    try:\n        a.go({i})\n    except E as e:\n"
                   f"        log.warning('x{i} %s', e)\n        return {i}\n" for i in range(n))


def test_a_request_with_fewer_than_three_except_words_is_never_parsed():
    s = ex.scan(req(user("def f():\n    try:\n        g()\n    except E:\n        h()\n        k()\n")))
    assert (s.reason, s.handlers, s.groups) == ("few_except", 0, 0)
    sink = lk.MemorySink()
    ex.scan_request(req(user("x = 1")), env=SHADOW, sink=sink)
    assert sink.events[0].action == "skip:few_except"


def test_handlers_under_the_size_floor_are_not_hashed_and_cannot_group():
    assert [h.ident for h in ex.find_handlers(THREE, 200)] == ["", "", ""]
    assert [bool(h.ident) for h in ex.find_handlers(THREE, 146)] == [False, True, True]
    assert all(h.ident for h in ex.find_handlers(THREE))             # the default floor hashes all three


def test_the_scan_stops_starting_blocks_when_its_time_is_spent(monkeypatch):
    monkeypatch.setattr(ex, "SCAN_BUDGET_MS", -1.0)
    s = ex.scan(req(user(THREE), user(THREE)))
    assert (s.reason, s.blocks, s.groups) == ("truncated", 0, 0)


def test_p95_added_latency_is_under_the_budget_on_large_blocks_and_on_many_blocks():
    big = _many_small_handlers(1500) + "def g(a):\n" + _copy("e", "go") + _copy("e", "stop") + _copy("e", "done")
    assert 130_000 < len(big) < ex.MAX_SOURCE_CHARS
    many = req(user(*[_many_small_handlers(60) + THREE for _ in range(40)]))
    for body in (req(user(big)), many):
        times = []
        for _ in range(15):
            with lk.timed() as t:
                _, s = ex.scan_request(body, env=SHADOW)
            times.append(t.ms)
        assert s.replaceable >= 2
        assert lk.p95(times) < latency_budget_ms(), lk.p95(times)     # spec 8; measured 55 and 101 ms at load 17
