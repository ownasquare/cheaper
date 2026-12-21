"""The twelve constant-condition layers (if_else, while_else, for_else, try, finally, match, match_const, with,
with_else, ternary_flat, ternary_to_if, await).

Every rewrite is checked against an ORACLE: the original and the rewritten source are both executed and `f(x)` must give
the same outcome (value or exception type) for every input, so a wrong rewrite cannot hide behind a hand-written
expectation. Each layer also has the spec's second test: a construct that does NOT qualify is left byte-identical.
Cases are written without a pytest run (the owner ordered implementation first)."""
from __future__ import annotations

import ast
import importlib
import sys
import textwrap

import pytest

import const_branch as cb
import const_rules as cr
import layer_kit as lk

PAD = "# " + "padding " * 40 + "\n"                      # pushes a small case over every min_block_chars
D = textwrap.dedent
HAS_MATCH = sys.version_info >= (3, 10)
NULL = "from contextlib import nullcontext\n"

# name -> [(source defining f(x), inputs)]
CASES = {
    "if_else_simplify": [
        (D("""\
            def f(x):
                if 2 > 1:
                    # taken
                    y = x + 1
                else:
                    y = x - 1
                return y
            """), (0, 5)),
        (D("""\
            def f(x):
                if 0:
                    y = 1
                elif x > 1:
                    y = 2
                else:
                    y = 3
                return y
            """), (0, 2)),
        (D('''\
            def f(x):
                if "a" and 1:
                    s = """a
              b"""
                else:
                    s = ""
                return s + str(x)
            '''), (1,)),
        (D("""\
            def f(x):
                if 0:
                    return 1
                return x
            """), (3,)),
    ],
    "while_else_simplify": [
        (D("""\
            def f(x):
                n = 0
                while 0:
                    n += 1
                else:
                    n = x * 2
                return n
            """), (1, 4)),
        (D("""\
            def f(x):
                while True:
                    if x > 5:
                        return x
                    x += 1
                else:
                    return -1
            """), (0, 9)),
    ],
    "for_else_simplify": [
        (D("""\
            def f(x):
                n = 0
                for i in ():
                    n += i
                else:
                    n = x + 1
                return n
            """), (1, 2)),
        (D("""\
            def f(x):
                for c in '':
                    x = c
                else:
                    x += 1
                return x
            """), (1,)),
    ],
    "try_simplify": [
        (D("""\
            def f(x):
                try:
                    a = 1
                    b = 'q'
                except ValueError:
                    a = 2
                return a + x
            """), (0, 3)),
    ],
    "finally_simplify": [
        (D("""\
            def f(x):
                try:
                    y = x + 1
                    return y
                finally:
                    pass
            """), (0, 4)),
        (D("""\
            def f(x):
                try:
                    return int(x)
                except ValueError:
                    return -1
                finally:
                    pass
            """), ("1", "a")),
    ],
}
MATCH_SRC = D("""\
    def f(x):
        match 2:
            case 1:
                y = x
            case 2:
                y = x + 10
            case _:
                y = 0
        return y
    """)
MATCH_OR = D("""\
    def f(x):
        match 'b':
            case 'a' | 'b':
                y = x * 3
            case _:
                y = 0
        return y
    """)
if HAS_MATCH:
    CASES["match_simplify"] = [(MATCH_SRC, (1, 2))]
    CASES["match_const_simplify"] = [(MATCH_SRC, (1, 2)), (MATCH_OR, (1, 2))]
CASES["with_simplify"] = [
    (NULL + D("""\
        def f(x):
            with nullcontext():
                y = x + 1
            return y
        """), (0, 2)),
    ("import contextlib\n" + D("""\
        def f(x):
            with contextlib.nullcontext():
                y = x + 1
            return y
        """), (0, 2)),
]
CASES["with_else_simplify"] = [
    (NULL + D("""\
        def f(x):
            if 1:
                with nullcontext():
                    y = x + 1
            else:
                y = 0
            return y
        """), (0, 2)),
]
CASES["ternary_flat"] = [
    (D("""\
        def f(x):
            return (x + 1) if 2 > 1 else (x - 1)
        """), (0, 5)),
    (D("""\
        def f(x):
            y = (x if 0 else 5) * 2
            return y + (x or 1 if 1 else 9)
        """), (0, 5)),
]
# name -> sources that must come back byte-identical
INTACT = {
    "if_else_simplify": ["def f(x):\n    if x > 1:\n        y = 1\n    else:\n        y = 2\n    return y\n",
                         "def f(x):\n    if 0:\n        y = 1\n    return y\n",          # y would stop being a local
                         "def f(x):\n    if 1: y = 1\n    else: y = 2\n    return y\n"],  # one-line bodies
    "while_else_simplify": ["def f(x):\n    while x:\n        x -= 1\n    else:\n        x = 9\n    return x\n",
                            "def f(x):\n    while True:\n        x += 1\n        if x > 3:\n            break\n    else:\n        x = 100\n    return x\n"],
    "for_else_simplify": ["def f(x):\n    for i in (1,):\n        x += i\n    else:\n        x += 1\n    return x\n",
                          "def f(x):\n    for i in x:\n        pass\n    else:\n        x = 1\n    return x\n",
                          "def f(x):\n    for i in ():\n        pass\n    else:\n        pass\n    return i\n"],
    "try_simplify": ["def f(x):\n    try:\n        a = int(x)\n    except ValueError:\n        a = 2\n    return a\n",
                     "def f(x):\n    try:\n        a = 1\n    except ValueError:\n        a = 2\n    else:\n        a = 3\n    return a\n",
                     "def f(x):\n    try:\n        a = 1 / 0\n    except ZeroDivisionError:\n        a = 2\n    return a\n"],
    "finally_simplify": ["def f(x):\n    try:\n        return 1\n    finally:\n        cleanup()\n",
                         "def f(x):\n    try:\n        return 1\n    finally:\n        z = 2\n"],
    "with_simplify": ["def f(x):\n    with nullcontext():\n        y = 1\n    return y\n",           # name not proven
                      NULL + "def f(x):\n    with nullcontext() as c:\n        y = c\n    return y\n",
                      NULL + "def f(x):\n    with nullcontext(x):\n        y = 1\n    return y\n",
                      "def f(x):\n    with open(x):\n        y = 1\n    return y\n"],
    "with_else_simplify": [NULL + "def f(x):\n    if x:\n        with nullcontext():\n            y = 1\n    return y\n",
                           NULL + "def f(x):\n    if 1:\n        y = 1\n    return y\n"],
    "ternary_flat": ["def f(x):\n    return x if x > 1 else 0\n", "def f(x):\n    return f'{1 if 1 else 2}'\n"],
    "ternary_to_if": ["def f(c, a, b):\n    return a if c else b\n"],
    "await_simplify": ["async def g(x):\n    return await x\n"],
}
if HAS_MATCH:
    INTACT["match_simplify"] = ["def f(x):\n    match x:\n        case 1:\n            return 1\n    return 0\n",
                                "def f(x):\n    match 2:\n        case y:\n            return y\n",
                                "def f(x):\n    match 'b':\n        case 'a' | 'b':\n            return 1\n    return 0\n"]
    INTACT["match_const_simplify"] = ["def f(x):\n    match x:\n        case 1:\n            return 1\n    return 0\n",
                                      "def f(x):\n    match 2:\n        case 2 if x:\n            return 1\n    return 0\n",
                                      "def f(x):\n    match (1, 2):\n        case [a, b]:\n            return a\n    return 0\n"]
NAMES = tuple(CASES) + ("ternary_to_if", "await_simplify")


def mod(name):
    return importlib.import_module(name)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    missing = tuple(n for n in NAMES if n not in lk.LAYERS)
    if missing:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + missing)
    for n in NAMES:
        mod(n).clear_memo()


def outcome(src, arg):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    try:
        return ("ok", ns["f"](arg))
    except Exception as e:                                  # an exception type is part of the behaviour
        return ("raise", type(e).__name__)


PAIRS = [(n, i) for n in CASES for i in range(len(CASES[n]))]


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_qualifying_construct_is_simplified_and_behaves_the_same(name, i):
    src, inputs = CASES[name][i]
    full = PAD + src
    r = mod(name).transform_source(full)
    assert r.changed and r.edits >= 1 and len(r.text) < len(full), (name, r.skipped)
    ast.parse(r.text)
    assert r.text.startswith(PAD)
    for x in inputs:
        assert outcome(r.text, x) == outcome(full, x), (name, x, r.text)


@pytest.mark.parametrize("name", list(INTACT))
def test_a_non_qualifying_construct_is_left_intact(name):
    for src in INTACT[name]:
        full = PAD + src
        r = mod(name).transform_source(full)
        assert r.changed is False and r.text == full, (name, src, r.text)
        assert "short_block" not in r.skipped, "the transform must actually have run"


@pytest.mark.parametrize("name", list(CASES))
def test_a_block_under_the_token_floor_is_skipped(name):
    src, _ = CASES[name][0]
    r = mod(name).transform_source(src)
    assert r.changed is False and r.skipped.get("short_block") == 1 and r.text == src


def test_exact_text_of_the_taken_branch_and_its_comment():
    r = mod("if_else_simplify").transform_source(PAD + CASES["if_else_simplify"][0][0])
    assert r.text == PAD + "def f(x):\n    # taken\n    y = x + 1\n    return y\n"
    r = mod("while_else_simplify").transform_source(PAD + CASES["while_else_simplify"][1][0])
    assert r.text == PAD + "def f(x):\n    while True:\n        if x > 5:\n            return x\n        x += 1\n"
    r = mod("finally_simplify").transform_source(PAD + CASES["finally_simplify"][1][0])
    assert "finally" not in r.text and "except ValueError" in r.text
    r = mod("ternary_flat").transform_source(PAD + CASES["ternary_flat"][0][0])
    assert r.text.endswith("return x + 1\n")


def test_a_multiline_string_inside_the_taken_branch_keeps_its_value():
    src, _ = CASES["if_else_simplify"][2]
    r = mod("if_else_simplify").transform_source(PAD + src)
    assert outcome(r.text, 7) == ("ok", "a\n  b7")


def test_the_rewrite_is_idempotent_and_nested_constants_collapse_in_one_call():
    nested = "def f(x):\n    if 1:\n        if 0:\n            x = 5\n        else:\n            x += 1\n    return x\n"
    r = mod("if_else_simplify").transform_source(PAD + nested)
    assert r.text == PAD + "def f(x):\n    x += 1\n    return x\n" and r.edits == 2
    assert mod("if_else_simplify").transform_source(r.text).changed is False


def test_a_decorated_taken_statement_and_a_class_body_survive():
    src = "class C:\n    if 1:\n        @staticmethod\n        def g(x):\n            return x + 1\n    else:\n        pass\n"
    r = mod("if_else_simplify").transform_source(PAD + src)
    assert r.changed and "@staticmethod\n    def g(x):\n        return x + 1\n" in r.text


def test_a_break_in_an_inner_loop_does_not_block_the_while_else_drop():
    src = ("def f(x):\n    while True:\n        for i in range(3):\n            if i == x:\n                break\n"
           "        else:\n            x += 1\n        x += 1\n        if x > 5:\n            return x\n    else:\n        return -1\n")
    r = mod("while_else_simplify").transform_source(PAD + src)
    assert r.changed and r.text.rstrip().endswith("return x") and "return -1" not in r.text
    assert outcome(r.text, 0) == outcome(PAD + src, 0)


def test_match_simplify_and_match_const_simplify_differ_only_in_the_or_form():
    if not HAS_MATCH:
        return
    full = PAD + MATCH_OR
    a, b = mod("match_simplify").transform_source(full), mod("match_const_simplify").transform_source(full)
    assert a.changed is False and a.skipped.get("unsupported_pattern") == 1
    assert b.changed and outcome(b.text, 2) == outcome(full, 2) == ("ok", 6)


def test_a_match_with_no_matching_literal_case_is_removed():
    if not HAS_MATCH:
        return
    src = "def f(x):\n    match 9:\n        case 1:\n            x = 1\n        case 2:\n            x = 2\n    return x\n"
    r = mod("match_simplify").transform_source(PAD + src)
    assert r.changed and outcome(r.text, 5) == outcome(PAD + src, 5) == ("ok", 5) and "match" not in r.text


def test_ternary_to_if_is_correct_when_forced_and_counts_not_shorter_otherwise():
    forced = cb.make_transform(cr.make_ternary_to_if_rule(False))
    chain = "def f(x):\n    y = 1 if x == 0 else 2 if x == 1 else 3\n    return y\n"
    for src in ("def f(x):\n    return x + 1 if x > 2 else x - 1\n", chain):
        new, edits, _ = forced(src)
        assert edits == 1 and "if" in new and "\n    else:" in new
        for x in (0, 1, 3):
            assert outcome(new, x) == outcome(src, x)
    r = mod("ternary_to_if").transform_source(PAD + chain)
    assert r.changed is False and r.skipped.get("not_shorter") == 1


def test_await_of_a_constant_is_measured_and_never_rewritten():
    src = PAD + "async def g(x):\n    await 1\n    await (2 + 3)\n    await x\n"
    r = mod("await_simplify").transform_source(src)
    assert r.changed is False and r.text == src and r.skipped == {"measured_await_const": 2}


def _body(text):
    return {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


@pytest.mark.parametrize("name", list(CASES))
def test_shadow_off_on_and_the_literal_header_through_pre_forward(name):
    src, _ = CASES[name][0]
    text = "run this\n```python\n" + PAD + src + "```\n"
    body, key = _body(text), "CHEAPER_LAYER_" + name.upper()
    sink = lk.MemorySink()
    out, ctx = mod(name).pre_forward(body, sink=sink, env={key: "shadow"})
    assert out is body and ctx.result.changed and sink.events[-1].action == "shadow"
    out, ctx = mod(name).pre_forward(body, sink=sink, env={key: "on"})
    assert ctx.applied and out["messages"][0]["content"][0]["text"] != text
    out, none_ctx = mod(name).pre_forward(body, sink=sink, env={})
    assert out is body and none_ctx is None
    out, _ = mod(name).pre_forward(body, headers={"x-cheaper-literal": "1"}, sink=sink, env={key: "on"})
    assert out is body and sink.events[-1].action.startswith("skip")
    plain = _body("```text\n" + PAD + src + "```\n")
    out, ctx = mod(name).pre_forward(plain, sink=sink, env={key: "on"})
    assert out is plain and not ctx.applied
