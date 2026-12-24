"""The fifteen expression-folding layers (const_fold, bool_simplify, paren_reduce, fmt_simplify, format_collapse,
incr_collapse, concat_collapse, fstring_simplify, tuple_expand, gen_expand, list_expand, dict_expand, lambda_simplify,
cf_flatten, num_compress).

Every rewrite is checked against an ORACLE: the original and the rewritten source are both executed and `f(x)` must give
the same outcome (value or exception type) for every input, so a wrong rewrite cannot hide behind a hand-written
expectation. Each layer also has the spec's second test: a construct that does NOT qualify is left byte-identical (and
the transform really ran). Cases are written without a pytest run (the owner ordered implementation first)."""
from __future__ import annotations

import ast
import importlib
import textwrap

import pytest

import layer_kit as lk

PAD = "# " + "padding " * 48 + "\n"                      # pushes a small case over every min_block_chars (350)
D = textwrap.dedent

# name -> [(source defining f(x), inputs)]
CASES = {
    "const_fold": [
        ("def f(x):\n    return x + 2 ** 10 * 3 + (7 // 2)\n", (0, 5)),
        ("def f(x):\n    return str(x) + 'a' * 0 + 'bc'\n", (1,)),
        ("def f(x):\n    return (1 < 2 and 'y' or 'n') + str(x)\n", (1,)),
    ],
    "bool_simplify": [
        ("def f(x):\n    if True and x > 1:\n        return 1\n    return 0\n", (0, 2)),
        ("def f(x):\n    return (0 and x.foo) or 'z'\n", (1,)),                    # x.foo must never run
        ("def f(x):\n    return x or (1 == 2 and 5)\n", (0, 3)),
    ],
    "paren_reduce": [
        ("def f(x):\n    y = (x * 2) + 1\n    z = (y)\n    return (z, (x))\n", (3,)),
        ("def f(x):\n    return ((x + 1) * 2) - (x - 1)\n", (0, 4)),
        ("def f(x):\n    if (x > 1):\n        return not(x)\n    return (x)\n", (0, 2)),
    ],
    "fmt_simplify": [
        ("def f(x):\n    return 'a{}b{:>4}'.format(1, 'q') + str(x)\n", (0,)),
        ("def f(x):\n    return '%s-%d' % ('a', 3) + str(x)\n", (1,)),
    ],
    "format_collapse": [
        ("def f(x):\n    return '{}-{}'.format('{}', '{}').format(1, 2).format(3) + str(x)\n", (0,)),
        ("def f(x):\n    return ('%s' % '%d') % 5 % () + str(x)\n", (0,)),
    ],
    "incr_collapse": [
        ("def f(x):\n    n = 0\n    n += 1\n    n += 2\n    n += 3\n    return n + x\n", (0, 4)),
        ("def f(x):\n    n = 10\n    n += 100\n    n -= 7\n    n += 1\n    n += 5\n    return n * x\n", (1, 3)),
    ],
    "concat_collapse": [
        ("def f(x):\n    return 'a' + 'b' + str(x) + 'c'\n", (1,)),
        ("def f(x):\n    s = 'q'\n    return s + 'a' + 'b' + str(x)\n", (1,)),
        ("def f(x):\n    return 'a' + 'b' + 'c' + str(x)\n", (1,)),
    ],
    "fstring_simplify": [
        ("def f(x):\n    return f'v{1 + 1}-{\"a\"!r:>5}' + str(x)\n", (0,)),
        ("def f(x):\n    return f'hello' + str(x)\n", (0,)),
    ],
    "tuple_expand": [
        ("def f(x):\n    a, b, c = 1, 2, 3\n    return a + b * c + x\n", (0, 5)),
        ("def f(x):\n    p, q = 'a', -1\n    return p * 3 + str(q + x)\n", (0, 5)),
    ],
    "gen_expand": [
        ("def f(x):\n    return sum(i * 2 for i in range(5)) + x\n", (0, 5)),
        ("def f(x):\n    return '-'.join(c * 2 for c in 'abc') + str(x)\n", (0,)),
        ("def f(x):\n    return sorted(i % 3 for i in (5, 1, 7)) + [x]\n", (0,)),
    ],
    "list_expand": [
        ("def f(x):\n    return [i * i + 1 for i in range(4)] + [x]\n", (0, 5)),
        ("def f(x):\n    return [x for x in (1, 2, 3) if x > 1]\n", (0,)),
        ("def f(x):\n    return [c + c for c in 'abc'] + [x]\n", (0,)),
    ],
    "dict_expand": [
        ("def f(x):\n    d = {i: i * i for i in range(4)}\n    return list(d.items()) + [x]\n", (0, 5)),
        ("def f(x):\n    d = {i % 2: i for i in (1, 2, 3)}\n    return list(d.items()) + [x]\n", (0,)),
    ],
    "lambda_simplify": [
        ("def f(x):\n    return (lambda a, b=2: a * b + 1)(3) + x\n", (0, 5)),
        ("def f(x):\n    return (lambda: 5)() + x\n", (0, 5)),
    ],
    "cf_flatten": [
        ("def f(x, y=0):\n    if x:\n        a = 1\n    elif 0:\n        a = 2\n    elif y:\n        a = 3\n    else:\n        a = 4\n    return a\n", (0, 1)),
        ("def f(x):\n    if x:\n        a = 1\n    elif 1:\n        a = 2\n    elif x > 3:\n        a = 3\n    return a\n", (0, 1, 5)),
        ("def f(x):\n    if x:\n        a = 1\n    elif 2 > 1:\n        # why\n        a = 2\n    else:\n        a = 3\n    return a\n", (0, 1)),
        ("def f(x):\n    if 0:\n        a = 1\n    elif x:\n        a = 2\n    else:\n        a = 3\n    return a\n", (0, 1)),
    ],
    "num_compress": [
        ("def f(x):\n    return x * 1000000.0 + 0.0001 + 0.5 + 1500000.0\n", (0, 3)),
        ("def f(x):\n    return x + 0xFF + 0x7\n", (0, 3)),
    ],
}
# name -> sources that must come back byte-identical
INTACT = {
    "const_fold": ["def f(x):\n    return x + 1\n", "def f(x):\n    return 1 / 0 if x else 0\n",
                   "def f(x):\n    return x + 3 * 4  # keep\n", "def f(x):\n    return f'{2 ** 10}' + str(x)\n"],
    "bool_simplify": ["def f(x):\n    if x and True:\n        return 1\n    return 0\n",
                      "def f(x):\n    return x > 1 or x < 0\n"],
    "paren_reduce": ["def f(x):\n    return (x + 1) * 2\n", "def f(x):\n    return (-x) ** 2\n",
                     "def f(x):\n    y = (x)  # keep\n    return y\n", "def f(x):\n    return g((1, 2))\n"],
    "fmt_simplify": ["def f(x):\n    return '{}'.format(x)\n", "def f(x):\n    return '%s' % x\n",
                     "def f(x):\n    return '{0.real}'.format(1)\n", "def f(x):\n    return '{:n}'.format(1)\n",
                     "def f(x):\n    return '%(a)s' % x\n"],
    "format_collapse": ["def f(x):\n    return '{}'.format(1).format(2)\n",
                        "def f(x):\n    return x.format(1).format(2).format(3)\n"],
    "incr_collapse": ["def f(n):\n    n += 1\n    n += 2\n    n += 3\n    return n\n",
                      "def f(x):\n    n = 0\n    n += 1\n    n += 2\n    return n\n",
                      "def f(x):\n    n = 0.5\n    n += 1\n    n += 2\n    n += 3\n    return n\n",
                      "def f(x):\n    n = 0\n    n += 1\n    n += x\n    n += 3\n    return n\n"],
    "concat_collapse": ["def f(x):\n    return str(x) + 'a' + 'b'\n", "def f(x):\n    return 'a' + 'b'\n",
                        "def f(s):\n    return s + 'a' + 'b'\n",
                        "def f(x):\n    s = 'q'\n    s = x\n    return s + 'a' + 'b'\n"],
    "fstring_simplify": ["def f(x):\n    return f'{x}'\n", "def f(x):\n    return f'{1 + 1}{x}'\n"],
    "tuple_expand": ["def f(x):\n    a, b = x, 1\n    return a\n", "def f(x):\n    a = 1\n    b = 2\n    a, b = b, a\n    return a\n",
                     "def f(x):\n    a, b, c, d, e = 1, 2, 3, 4, 5\n    return a\n",
                     "def f(x):\n    a, b = 1, 2, 3\n    return a\n", "def f(x):\n    x.a, b = 1, 2\n    return b\n"],
    "gen_expand": ["def f(x):\n    g = (i for i in (1, 2))\n    return next(g)\n", "def f(x):\n    return sum(i for i in x)\n",
                   "def f(x):\n    return max(x, (i for i in (1, 2)))\n",
                   "def f(x):\n    return sum(i * 2 for i in range(50))\n"],
    "list_expand": ["def f(x):\n    return [str(i) for i in range(3)]\n", "def f(x):\n    return [i for i in range(100)]\n",
                    "def f(x):\n    return [i for i in x]\n",
                    "def f(x):\n    def range(n):\n        return (n, n)\n    return [i for i in range(1)]\n"],
    "dict_expand": ["def f(x):\n    return {i: str(i) for i in range(3)}\n", "def f(x):\n    return {i: i for i in range(50)}\n"],
    "lambda_simplify": ["def f(x):\n    return (lambda a: a + 1)(x)\n", "def f(x):\n    return (lambda a: a + z)(1)\n",
                        "def f(x):\n    return (lambda a: a)(*x)\n"],
    "cf_flatten": ["def f(x):\n    if x:\n        a = 1\n    elif x > 3:\n        a = 2\n    else:\n        a = 3\n    return a\n",
                   "def f(x):\n    if x: a = 1\n    elif 0:\n        a = 2\n    return a\n"],
    "num_compress": ["def f(x):\n    return x + 1.5 + 100 + 'x1000000.0'\n", "def f(x):\n    return x + 1e6\n",
                     "def f(x):\n    y = 1000000.0  # exact\n    return y + x\n"],
}
FLOOR = {"bool_simplify": 280, "paren_reduce": 210, "fstring_simplify": 140, "lambda_simplify": 105, "cf_flatten": 350}
NAMES = tuple(CASES)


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
def test_a_qualifying_construct_is_rewritten_and_behaves_the_same(name, i):
    src, inputs = CASES[name][i]
    full = PAD + src
    r = mod(name).transform_source(full)
    assert r.changed and r.edits >= 1 and len(r.text) < len(full), (name, i, r.skipped)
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


@pytest.mark.parametrize("name", list(FLOOR))
def test_a_block_under_the_token_floor_is_skipped(name):
    src, _ = CASES[name][0]
    assert len(src) < FLOOR[name]
    r = mod(name).transform_source(src)
    assert r.changed is False and r.skipped.get("short_block") == 1 and r.text == src
    assert mod(name).MIN_BLOCK_CHARS == FLOOR[name]


@pytest.mark.parametrize("name", [n for n in CASES if n not in FLOOR])
def test_a_small_block_is_still_rewritten_where_the_spec_gives_no_floor(name):
    src, inputs = CASES[name][0]
    r = mod(name).transform_source(src)
    assert r.changed and mod(name).MIN_BLOCK_CHARS == 0
    assert all(outcome(r.text, x) == outcome(src, x) for x in inputs)


@pytest.mark.parametrize("name,i", PAIRS)
def test_the_rewrite_is_idempotent(name, i):
    full = PAD + CASES[name][i][0]
    once = mod(name).transform_source(full)
    again = mod(name).transform_source(once.text)
    assert again.changed is False and again.text == once.text, (name, i)


def test_const_fold_exact_text_and_short_circuit_values():
    r = mod("const_fold").transform_source("def f(x):\n    return x + 2 ** 10 * 3 + (7 // 2)\n")
    assert r.text == "def f(x):\n    return x + 3072 + 3\n" or r.text == "def f(x):\n    return x + 3072 + (3)\n"
    r = mod("const_fold").transform_source("y = (0 or 'a') + ('b' and 'c')\n")
    assert r.text == "y = 'ac'\n"


def test_bool_simplify_resolves_only_leading_constants():
    r = mod("bool_simplify").transform_source(PAD + "def f(x):\n    return True and x\n")
    assert r.text.endswith("return x\n")
    r = mod("bool_simplify").transform_source(PAD + "def f(x, y):\n    return 1 and 0 or x or y\n")
    assert r.text.endswith("return x or y\n")


def test_paren_reduce_keeps_a_pair_that_changes_the_tree_and_drops_one_that_does_not():
    r = mod("paren_reduce").transform_source(PAD + "def f(x):\n    return (x + 1) * 2, (x * 2) + 1\n")
    assert r.text.endswith("return (x + 1) * 2, x * 2 + 1\n")
    assert mod("paren_reduce").transform_source(r.text).changed is False


def test_incr_collapse_exact_text():
    r = mod("incr_collapse").transform_source("def f():\n    n = 0\n    n += 1\n    n += 2\n    n -= 1\n    n += 7\n    return n\n")
    assert r.text == "def f():\n    n = 0\n    n += 9\n    return n\n" and r.edits == 1


def test_concat_collapse_merges_only_after_a_provable_str():
    r = mod("concat_collapse").transform_source("def f(x):\n    return 'a' + 'b' + x + 'c' + 'd'\n")
    assert r.text == "def f(x):\n    return 'ab' + x + 'c' + 'd'\n"        # 'c' + 'd' follow an unknown x: not merged


def test_tuple_expand_text_and_the_growth_refusal():
    r = mod("tuple_expand").transform_source("a, b, c = 1, 2, 3\n")
    assert r.text == "a=1;b=2;c=3\n"
    r = mod("tuple_expand").transform_source("u, v = 'xy'\n")
    assert r.changed is False and r.skipped.get("no_gain") == 1


def test_expansions_refuse_growth():
    r = mod("list_expand").transform_source("y = [x * 2 for x in (1, 2, 3)]\nz = ['abc' * 9 for _ in (1, 2)]\n")
    assert r.text == "y = [2, 4, 6]\nz = ['abc' * 9 for _ in (1, 2)]\n"      # z would get longer


def test_a_marked_line_is_left_alone_by_every_expression_layer():
    for name, src in (("const_fold", "y = 2 ** 10  # exact\n"), ("num_compress", "y = 1000000.0  # keep\n"),
                      ("fmt_simplify", "y = '{}'.format(1)  # literal\n"), ("lambda_simplify", "y = (lambda: 5)()  # symbolic\n")):
        r = mod(name).transform_source(PAD + src)
        assert r.changed is False and r.text == PAD + src, name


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


def test_every_layer_is_registered_once_in_the_catalog():
    import layer_catalog as lc
    ids = [r["id"] for r in lc.ROWS]
    for n in NAMES:
        assert ids.count(n) == 1, n
        assert lc.BY_ID[n]["kind"] == "code" and lc.BY_ID[n]["group"] == "Code text"
    assert len(NAMES) == 15


def test_const_eval_is_the_only_evaluator_the_rules_use():
    import const_eval as ce
    import expr_util as ut
    assert ut.evaluate_with(ast.parse("x * 2 + 1", mode="eval").body, {"x": 3}) == 7
    assert ut.evaluate_with(ast.parse("x * y", mode="eval").body, {"x": 3}) is ce.UNKNOWN
    assert ut.evaluate_with(ast.parse("1 / x", mode="eval").body, {"x": 0}) is ce.UNKNOWN
    assert ut.lit(float("nan")) is None and ut.lit(float("inf")) is None and ut.lit((1, "a")) == "(1, 'a')"
