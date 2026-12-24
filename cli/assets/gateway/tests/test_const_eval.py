"""const_eval: the safe pure-constant evaluator.

ORACLE tests: for every expression the evaluator claims to know, Python's own `eval` must give the same value AND
the same type (so `True` is never confused with `1`). Every expression it must refuse is listed too, so the evaluator
cannot quietly grow a name lookup, a call or an operation that raises."""
from __future__ import annotations

import ast

import pytest

import const_eval as ce

KNOWN = [
    "1", "1.5", "'a'", "True", "None", "(1, 2)", "()", "-1", "+True", "~5", "not 0", "not ''", "not (1, 2)",
    "1 + 2", "7 // 2", "7 % 3", "7 / 2", "2 ** 10", "2 ** -1", "1 << 4", "256 >> 4", "6 | 1", "6 & 3", "6 ^ 3",
    "'a' + 'b'", "'ab' * 3", "3 * 'ab'", "(1,) + (2,)", "(1, 2) * 2", "True + 1", "1 + 2 * 3 - 4",
    "1 == 1.0", "1 != 2", "1 < 2", "2 <= 2", "3 > 4", "'a' < 'b'", "(1, 2) < (1, 3)", "1 < 2 < 3", "1 < 3 < 2",
    "1 > 2 < x", "2 in (1, 2)", "'a' in 'abc'", "3 not in (1, 2)", "None is None", "None is not 1", "True is True",
    "0 or 'x'", "'' or 0", "1 and 'y'", "0 and x", "1 or x", "None or 0 or ''", "1 and 2 and 3",
    "1 if 0 else 2", "'a' if (1 < 2) else x", "x if 0 else 5", "0.1 + 0.2 == 0.3", "10 ** 20 + 1",
    "(1 if 1 else 2, 'a' * 2)", "not (1 and 0)", "1 == True", "(1, 2) == (1.0, 2.0)",
]
UNKNOWN = [
    "x", "f()", "a.b", "a[0]", "1 / 0", "1 // 0", "1 % 0", "'a' < 1", "-'a'", "~1.5", "1.5 << 2", "9 ** 9 ** 9",
    "'a' * 10 ** 9", "1 << 100000", "2 ** 5000", "'%d' % 3", "b'x'", "1j", "...", "[1]", "{1: 2}", "{1}", "f'{1}'",
    "(x for x in ())", "lambda: 1", "1 is 1", "'a' is 'a'", "x or 1", "1 and x", "x and 0", "(1, x)",
    "1 if x else 2", "1 in 2", "'a' in 1", "[] == []", "len('a')",
    "0 ** -1", "'a' + 1", "(1,) + [2]", "(-8) ** 0.5", "1 < 2 < x", "not x", "1 + x", "str(1)",
]


def node(src: str) -> ast.AST:
    return ast.parse(src, mode="eval").body


@pytest.mark.parametrize("src", KNOWN)
def test_a_known_constant_equals_what_python_computes(src):
    want = eval(compile(src, "<c>", "eval"), {"x": 0})
    got = ce.evaluate(node(src))
    assert got is not ce.UNKNOWN, src
    assert got == want and type(got) is type(want), src


@pytest.mark.parametrize("src", UNKNOWN)
def test_anything_unprovable_is_unknown(src):
    assert ce.evaluate(node(src)) is ce.UNKNOWN, src
    assert ce.truthiness(node(src)) is None and ce.is_known(node(src)) is False


def test_truthiness_is_the_python_truth_value():
    for src, want in (("0", False), ("'a'", True), ("()", False), ("(0,)", True), ("None", False), ("1 > 2", False),
                      ("not 0", True), ("0 or ''", False), ("1.0", True)):
        assert ce.truthiness(node(src)) is want, src


def test_unknown_has_no_truth_value():
    with pytest.raises(TypeError):
        bool(ce.UNKNOWN)


def test_size_and_depth_bounds_hold():
    deep = "(" * 60 + "1" + ")" * 60
    assert ce.evaluate(node("+".join(["1"] * (ce.MAX_NODES + 5)))) is ce.UNKNOWN
    assert ce.evaluate(node("not " * 40 + "1")) is ce.UNKNOWN
    assert ce.evaluate(node(deep)) == 1                     # parentheses are not nodes
    assert ce.evaluate(node("'a' * 4096")) == "a" * 4096 and ce.evaluate(node("'a' * 4097")) is ce.UNKNOWN


def test_it_never_calls_eval_or_reads_names():
    import inspect
    text = inspect.getsource(ce)
    assert "eval(" not in text.replace("evaluate(", "").replace("_ev(", "") and "exec(" not in text
    assert ce.evaluate(ast.Name(id="True", ctx=ast.Load())) is ce.UNKNOWN
    assert ce.evaluate("1") is ce.UNKNOWN and ce.evaluate(None) is ce.UNKNOWN
