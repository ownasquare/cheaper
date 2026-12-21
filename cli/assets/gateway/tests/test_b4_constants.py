"""Batch 4, family CONSTANTS: 26 layers (control flow on constants and constant constructors).

Every rewrite is checked against an ORACLE: the original and the rewritten source are both executed and `f(x)` must give the
same outcome (type, repr of the value, or the exception type) for every input, so a wrong rewrite cannot hide behind a
hand-written expectation. Each layer also has the spec's second test: a construct that does NOT qualify is byte-identical
(and the transform really ran). Written without a pytest run: the owner ordered every layer implemented first."""
from __future__ import annotations

import ast
import importlib
import math
import textwrap

import pytest

import layer_kit as lk

PAD = "# " + "padding " * 40 + "\n"                      # pushes a small case over every min_block_chars
D = textwrap.dedent


def c(src: str, *inputs):
    return (D(src), inputs or (0,))


def expr(body: str, pre: str = ""):
    """A case whose f(x) returns one constant expression."""
    return ("%sdef f(x):\n    return %s\n" % (pre, body), (0,))


# id -> [(source defining f(x), inputs)]
CASES = {
    "if_elif_simplify": [
        c("""\
            def f(x):
                if x > 3:
                    y = 1
                elif 0:
                    y = 2
                else:
                    y = 3
                return y
            """, 1, 5),
        c("""\
            def f(x):
                if x > 3:
                    y = 1
                elif x > 1:
                    y = 2
                elif 1:
                    y = 3
                else:
                    y = 4
                return y
            """, 0, 2, 5),
        c("""\
            def f(x):
                if 0:
                    y = 1
                elif x:
                    y = 2
                else:
                    y = 3
                return y
            """, 0, 1),
    ],
    "if_const_simplify": [
        c("""\
            def f(x):
                y = 0
                if 2 > 1:
                    y = x + 1
                return y
            """, 0, 4),
        c("""\
            def f(x):
                if 0:
                    return 9
                return x
            """, 3),
    ],
    "while_const_simplify": [
        c("""\
            def f(x):
                n = x
                while 0:
                    n += 1
                return n
            """, 3),
        c("""\
            def f(x):
                n = x
                while False:
                    n += 1
                else:
                    n = n * 2
                return n
            """, 3),
    ],
    "while_true_simplify": [
        c("""\
            def f(x):
                while True:
                    x += 1
                    break
                return x
            """, 0, 4),
        c("""\
            def f(x):
                while 1:
                    y = x * 2
                    x = y
                    break
                else:
                    x = -1
                return x
            """, 1, 5),
    ],
    "try_else_simplify": [
        c("""\
            def f(x):
                try:
                    y = 1
                except ValueError:
                    y = 2
                else:
                    y = x + 1
                return y
            """, 0, 6),
    ],
}

CASES.update({
    "for_range_simplify": [
        c("""\
            def f(x):
                t = x
                for index_value in range(3):
                    t += index_value
                return t
            """, 0, 4),
        c("""\
            def f(x):
                t = x
                for index_value in range(2, 5):
                    t += index_value
                return t
            """, 1),
    ],
    "range_unroll": [
        c("""\
            def f(x):
                t = x
                for index_value in range(2):
                    t += index_value
                return t
            """, 0, 4),
        c("""\
            def f(x):
                t = x
                for index_value in range(1, 3):
                    t = t * 2 + index_value
                return t
            """, 1),
    ],
    "for_seq_simplify": [
        c("""\
            def f(x):
                t = x
                for item_value in (1, 2, 3):
                    t += item_value
                return t
            """, 0, 4),
        c("""\
            def f(x):
                s = x
                for item_value in ["a", "b"]:
                    s += item_value
                return s
            """, "z"),
    ],
    "for_else_const_simplify": [
        c("""\
            def f(x):
                t = x
                for item in (1, 2):
                    t += item
                else:
                    t *= 2
                return t
            """, 0, 3),
        c("""\
            def f(x):
                t = x
                for item in range(3):
                    t += item
                else:
                    t = t * 2
                return t
            """, 1),
        c("""\
            def f(x):
                t = x
                for item in ():
                    t += item
                else:
                    t = x * 2
                return t
            """, 5),
    ],
})
INTACT = {
    "if_elif_simplify": [D("""\
        def f(x):
            if x > 3:
                y = 1
            elif x > 1:
                y = 2
            else:
                y = 3
            return y
        """)],
    "if_const_simplify": [D("""\
        def f(x):
            if 1:
                y = 1
            else:
                y = 2
            return y + x
        """), "def f(x):\n    if x:\n        return 1\n    return 0\n"],
    "while_const_simplify": [D("""\
        def f(x):
            while True:
                x += 1
                if x > 3:
                    return x
        """), "def f(x):\n    while x < 3:\n        x += 1\n    return x\n"],
    "while_true_simplify": [D("""\
        def f(x):
            while True:
                x += 1
                if x > 3:
                    break
            return x
        """), D("""\
        def f(x):
            while True:
                x += 1
                if x < 3:
                    continue
                break
            return x
        """)],
    "try_else_simplify": [D("""\
        def f(x):
            try:
                y = x + 1
            except ValueError:
                y = 2
            else:
                y = 3
            return y
        """)],
    "for_range_simplify": ["def f(x):\n    t = x\n    for i in range(9):\n        t += i\n    return t\n",
                           "def f(x):\n    t = x\n    for i in range(2):\n        t += len(str(i))\n    return t\n"],
    "range_unroll": ["def f(x):\n    t = x\n    for i in range(2):\n        t += i\n    return t + i\n"],
    "for_seq_simplify": ["def f(x):\n    t = x\n    for i in (1, 2, 3, 4, 5, 6):\n        t += i\n    return t\n",
                         "def f(x):\n    t = x\n    for i in (x, 1):\n        t += i\n    return t\n"],
    "for_else_const_simplify": [D("""\
        def f(x):
            t = x
            for item in (1, 2):
                if t > 2:
                    break
                t += item
            else:
                t *= 2
            return t
        """), D("""\
        def f(x):
            t = 0
            for item in x:
                t += item
            else:
                t *= 2
            return t
        """)],
}

U = "12345678-1234-5678-1234-567812345678"
NT = "from collections import namedtuple\n\n\n"
CASES.update({
    "const_dict_simplify": [expr("dict()"), expr('{"a": 1, "b": 2, "a": 3}'), expr('{"k": 1, "k": 2, "j": 3, "k": 4}')],
    "const_list_simplify": [expr("list()"), expr("list([1, 2, 3])"), expr("[1, 2] + [3, 4]"), expr("[1] + [2] + [3]")],
    "const_tuple_pack": [expr("tuple([1, 2, 3])"), expr("tuple([5])"), expr("(1, 2) + (3,)"), expr("tuple()")],
    "tuple_unpack_elide": [("def f(x):\n    a, b, c = 1, 1, 1\n    return (a, b, c, x)\n", (0,)),
                           ("def f(x):\n    a, b = 'sss', 'sss'\n    return (a, b, x)\n", (0,))],
    "const_bytearray_pack": [expr('bytearray(b"")'), expr("bytearray([])"), expr("bytearray(0)")],
    "const_slice_pack": [expr('"abcdefgh"[slice(None, 5, None)]'), expr('"abcdefgh"[slice(None, None, None)]'),
                         expr('"abcdefgh"[slice(1, 5, None)]')],
    "const_frozenset_pack": [expr("frozenset([])"), expr("frozenset([1, 1, 2, 2])"), expr("frozenset(())")],
    "const_range_pack": [expr("list(range(0, 5))"), expr("list(range(2, 9, 1))"), expr("list(range(0, 6, 1))")],
    "const_namedtuple_pack": [(NT + 'def f(x):\n    P = namedtuple("P", ["x", "y"])\n    return P(1, 2)\n', (0,)),
                              (NT + 'def f(x):\n    P = namedtuple("P", ("a",), defaults=[7])\n    return P()\n', (0,))],
    "const_complex_pack": [expr("complex(1, 2)"), expr("complex(1.5, -2)"), expr("complex(3)"), expr("complex(0, 2)")],
    "const_fraction_simp": [expr("Fraction(6, 4)", "from fractions import Fraction\n\n\n"),
                            expr("Fraction(4, 2)", "from fractions import Fraction\n\n\n"),
                            expr("Fraction(2, -4)", "from fractions import Fraction\n\n\n"),
                            expr("Fraction(0, 5)", "from fractions import Fraction\n\n\n")],
    "const_decimal_simp": [expr('Decimal(" +1.50 ")', "from decimal import Decimal\n\n\n"),
                           expr('Decimal("  2.50")', "from decimal import Decimal\n\n\n"),
                           expr('Decimal( "3.0" )', "from decimal import Decimal\n\n\n")],
    "const_datetime_simp": [expr("datetime(2020, 1, 2, 0, 0, 0)", "from datetime import datetime\n\n\n"),
                            expr("datetime(2020, 1, 2, 3, 0, 0, 0)", "from datetime import datetime\n\n\n"),
                            expr("datetime(2020, 1, 2, 0, 0, 0, 0, None)", "from datetime import datetime\n\n\n"),
                            expr("datetime.datetime(2020, 1, 2, 0, 0)", "import datetime\n\n\n")],
    "const_pathlib_simp": [expr('Path("a") / "b" / "c"', "from pathlib import Path\n\n\n"),
                           expr('Path("a") / "b"', "from pathlib import Path\n\n\n"),
                           expr('PurePath("a/b") / "c.txt"', "from pathlib import PurePath\n\n\n")],
    "const_uuid_simp": [expr('UUID("urn:uuid:%s")' % U, "from uuid import UUID\n\n\n"),
                        expr('UUID("{%s}")' % U, "from uuid import UUID\n\n\n"),
                        expr('UUID(hex="%s")' % U, "from uuid import UUID\n\n\n")],
    "const_bytes_simp": [expr("bytes([104, 105])"), expr("bytes()"), expr('b"ab" + b"cd"'), expr("bytes((0, 255, 10))")],
})
IMP = {"Fraction": "from fractions import Fraction\n\n\n", "Decimal": "from decimal import Decimal\n\n\n",
       "datetime": "from datetime import datetime\n\n\n", "Path": "from pathlib import Path\n\n\n",
       "UUID": "from uuid import UUID\n\n\n"}
INTACT.update({
    "const_dict_simplify": [expr('{"a": 1, "b": 2}')[0], expr('{"a": x, "a": 2}')[0], expr("dict(a=1)")[0]],
    "const_list_simplify": [expr("list(x)")[0], expr("[x] + [x]")[0].replace("[x] + [x]", "[x] + list(x)"),
                            "list = tuple\n\n\ndef f(x):\n    return list()\n"],
    "const_tuple_pack": [expr("tuple(x)")[0], expr("(x,) + x")[0]],
    "tuple_unpack_elide": ["def f(x):\n    a, b = 1, 2\n    return a\n", "def f(x):\n    a, b = [], []\n    return a\n",
                           "def f(x):\n    a, b = 1, 1.0\n    return a\n", "def f(x):\n    a, b = x, x\n    return a\n"],
    "const_bytearray_pack": [expr('bytearray(b"a")')[0], expr("bytearray(3)")[0], expr('bytearray("")')[0]],
    "const_slice_pack": [expr("slice(1, 5, 2)")[0], expr("slice(5)")[0], expr("slice(None, None, x)")[0]],
    "const_frozenset_pack": [expr("frozenset([1, 2])")[0], expr("frozenset([x, x])")[0]],
    "const_range_pack": [expr("range(1, 5)")[0], expr("range(0, 9, 2)")[0], expr("range(2, 9, True)")[0]],
    "const_namedtuple_pack": [NT + 'def f(x):\n    return namedtuple("P", "x y")\n',
                              'def namedtuple(*a):\n    return a\n\n\ndef f(x):\n    return namedtuple("P", ["x", "y"])\n',
                              NT + 'def f(x):\n    return namedtuple("P", ["x y", "z"])\n'],
    "const_complex_pack": [expr("complex(x, 2)")[0], expr('complex("1+2j")')[0]],
    "const_fraction_simp": [IMP["Fraction"] + expr("Fraction(1, 2)")[0], IMP["Fraction"] + expr("Fraction(x, 2)")[0],
                            "class Fraction:\n    pass\n\n\n" + expr("Fraction(6, 4)")[0]],
    "const_decimal_simp": [IMP["Decimal"] + expr('Decimal("1.50")')[0], IMP["Decimal"] + expr("Decimal(1.5)")[0],
                           IMP["Decimal"] + expr('Decimal("NaN")')[0]],
    "const_datetime_simp": [IMP["datetime"] + expr("datetime(2020, 1, 2)")[0], IMP["datetime"] + expr("datetime(2020, 1, 2, 5)")[0],
                            IMP["datetime"] + expr("datetime(2020, 1, 2, 0, 0, 7)")[0]],
    "const_pathlib_simp": [IMP["Path"] + expr('Path("/a") / "b"')[0], IMP["Path"] + expr('Path("a") / "/b"')[0],
                           IMP["Path"] + expr('Path("a") / x')[0], IMP["Path"] + expr('Path("c:") / "b"')[0],
                           IMP["Path"] + expr('Path("a\\\\b") / "c"')[0]],
    "const_uuid_simp": [IMP["UUID"] + expr('UUID("%s")' % U)[0], IMP["UUID"] + expr('UUID(bytes=b"0123456789abcdef")')[0]],
    "const_bytes_simp": [expr("bytes([300])")[0], expr("bytes(x)")[0], expr("bytes([-1])")[0]],
})

TOKENS = {"if_elif_simplify": 80, "if_const_simplify": 50, "while_const_simplify": 50, "while_true_simplify": 50,
          "try_else_simplify": 70, "for_range_simplify": 50, "range_unroll": 30, "for_seq_simplify": 50,
          "for_else_const_simplify": 70, "assert_false_remove": 50, "tuple_unpack_elide": 20}
ALL = tuple(CASES) + ("assert_false_remove",)
for _n in ALL:
    TOKENS.setdefault(_n, 15)
assert len(ALL) == 26, len(ALL)


def mod(name):
    return importlib.import_module(name)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    missing = tuple(n for n in ALL if n not in lk.LAYERS)
    if missing:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + missing)
    for n in ALL:
        mod(n).clear_memo()


def outcome(src, arg):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    try:
        v = ns["f"](arg)
        return ("ok", type(v).__name__, repr(v))
    except Exception as e:                                  # an exception type is part of the behaviour
        return ("raise", type(e).__name__)


PAIRS = [(n, i) for n in CASES for i in range(len(CASES[n]))]
INTACT_PAIRS = [(n, i) for n in INTACT for i in range(len(INTACT[n]))]


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_qualifying_construct_is_simplified_and_behaves_the_same(name, i):
    src, inputs = CASES[name][i]
    full = PAD + src
    r = mod(name).transform_source(full)
    assert r.changed and r.edits >= 1 and len(r.text) < len(full), (name, src, r.skipped)
    ast.parse(r.text)
    assert r.text.startswith(PAD)
    for x in inputs:
        assert outcome(r.text, x) == outcome(full, x), (name, x, r.text)


@pytest.mark.parametrize("name,i", INTACT_PAIRS)
def test_a_non_qualifying_construct_is_left_intact(name, i):
    full = PAD + INTACT[name][i]
    r = mod(name).transform_source(full)
    assert r.changed is False and r.text == full, (name, INTACT[name][i], r.text)
    assert "short_block" not in r.skipped, "the transform must actually have run"


@pytest.mark.parametrize("name", ALL)
def test_the_token_floor_is_the_specs(name):
    chars = math.ceil(TOKENS[name] * 3.5)
    assert mod(name).MIN_BLOCK_CHARS == chars
    assert mod(name).transform_source("#" * (chars - 1)).skipped.get("short_block") == 1
    assert "short_block" not in mod(name).transform_source("#" * chars).skipped


@pytest.mark.parametrize("name,i", PAIRS)
def test_a_keep_comment_leaves_the_construct_alone(name, i):
    src, _ = CASES[name][i]
    kept = "".join(l + "  # keep\n" if l.strip() else l + "\n" for l in src.split("\n")[:-1])
    full = PAD + kept
    r = mod(name).transform_source(full)
    assert r.changed is False and r.text == full, (name, r.text)


@pytest.mark.parametrize("name", [n for n in CASES])
def test_the_rewrite_is_idempotent(name):
    src, _ = CASES[name][0]
    once = mod(name).transform_source(PAD + src)
    again = mod(name).transform_source(once.text)
    assert again.changed is False and again.text == once.text


ASSERTS = D("""\
    def f(x):
        assert False, "never"
        assert 1 == 2
        assert True
        return x
    """)


def test_assert_false_is_measured_and_never_rewritten():
    full = PAD + ASSERTS
    r = mod("assert_false_remove").transform_source(full)
    assert r.changed is False and r.text == full
    assert r.skipped.get("measured_assert_false") == 2 and r.skipped.get("measured_assert_true") == 1
    with pytest.raises(AssertionError):                     # why it is not dead code: it raises
        ns: dict = {}
        exec(compile(full, "<c>", "exec"), ns)
        ns["f"](1)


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
    out, none_ctx = mod(name).pre_forward(body, headers={"x-cheaper-layers-off": name}, sink=sink, env={key: "on"})
    assert out is body and none_ctx is None
    plain = _body("```text\n" + PAD + src + "```\n")
    out, ctx = mod(name).pre_forward(plain, sink=sink, env={key: "on"})
    assert out is plain and not ctx.applied


def test_the_measure_only_layer_changes_nothing_in_any_mode():
    text = "```python\n" + PAD + ASSERTS + "```\n"
    body, key = _body(text), "CHEAPER_LAYER_ASSERT_FALSE_REMOVE"
    for mode in ("shadow", "on"):
        out, ctx = mod("assert_false_remove").pre_forward(body, sink=lk.MemorySink(), env={key: mode})
        assert out is body and not ctx.applied


def test_every_layer_is_in_the_catalog_with_its_doc():
    import os
    import layer_catalog as lc
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    for n in ALL:
        row = lc.BY_ID[n]
        assert row["kind"] == "code" and row["group"] == "Code text" and n in lk.LAYERS
        assert os.path.exists(os.path.join(os.path.dirname(root), row["doc"])), row["doc"]


EXACT = [
    ("const_dict_simplify", expr('{"a": 1, "b": 2, "a": 3}')[0], '{"a":3,"b":2}'),
    ("const_list_simplify", expr("[1] + [2] + [3]")[0], "return [1,2,3]"),
    ("const_tuple_pack", expr("tuple([5])")[0], "return (5,)"),
    ("tuple_unpack_elide", "def f(x):\n    a, b, c = 1, 1, 1\n    return a\n", "a = b = c = 1"),
    ("const_slice_pack", expr('"abc"[slice(None, 2, None)]')[0], "[slice(2)]"),
    ("const_range_pack", expr("list(range(0, 6, 1))")[0], "list(range(6))"),
    ("const_complex_pack", expr("complex(1, 2)")[0], "return 1+2j"),
    ("const_fraction_simp", IMP["Fraction"] + expr("Fraction(6, 4)")[0], "Fraction(3,2)"),
    ("const_decimal_simp", IMP["Decimal"] + expr('Decimal(" +1.50 ")')[0], 'Decimal("1.50")'),
    ("const_pathlib_simp", IMP["Path"] + expr('Path("a") / "b" / "c"')[0], 'Path("a/b/c")'),
    ("const_bytes_simp", expr("bytes([104, 105])")[0], "return b'hi'"),
    ("const_datetime_simp", IMP["datetime"] + expr("datetime(2020, 1, 2, 0, 0, 0)")[0], "datetime(2020, 1, 2)"),
]


@pytest.mark.parametrize("name,src,want", EXACT)
def test_the_exact_text_of_the_rewrite(name, src, want):
    r = mod(name).transform_source(PAD + src)
    assert want in r.text, (name, r.text)


def test_a_decimal_exponent_is_never_normalised():
    src = IMP["Decimal"] + expr('Decimal("1.50")')[0]
    assert mod("const_decimal_simp").transform_source(PAD + src).changed is False


def test_the_if_elif_chain_keeps_the_taken_branch_text():
    r = mod("if_elif_simplify").transform_source(PAD + CASES["if_elif_simplify"][1][0])
    assert "elif 1" not in r.text and "else:\n        y = 3" in r.text and "y = 4" not in r.text


def test_the_oracle_never_evaluates_request_text(tmp_path, monkeypatch):
    """A nested call or attribute chain is not a literal shape, so it must never be executed (a sentinel file proves it)."""
    monkeypatch.chdir(tmp_path)
    src = "import pathlib\n\n\ndef f(x):\n    return [pathlib.Path('sentinel_touch').touch()] + [1]\n"
    mod("const_list_simplify").transform_source(PAD + src)
    mod("const_range_pack").transform_source(PAD + "def f(x):\n    return range(0, len(open('sentinel_touch', 'w').name))\n")
    assert not (tmp_path / "sentinel_touch").exists()


def test_a_datetime_keyword_for_a_dropped_parameter_keeps_its_error():
    src = IMP["datetime"] + "def f(x):\n    return datetime(2020, 1, 2, 0, 0, hour=3)\n"
    r = mod("const_datetime_simp").transform_source(PAD + src)
    assert r.changed is False and r.text == PAD + src
