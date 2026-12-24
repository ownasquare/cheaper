"""The nine text layers (string_intern, multiline_collapse, ws_norm, comment_strip, slice_simplify, dict_norm,
split_collapse, dead_branch, import_prune).

Every rewrite is checked against an ORACLE: the original and the rewritten source are both executed and `f(x)` must give
the same outcome (value or exception type) for every input. Each layer also has the spec's second test: a construct that
does NOT qualify is left byte-identical while the transform really ran. Cases were written without a pytest run (the owner
ordered implementation first); the smoke script in the build notes calls these functions directly."""
from __future__ import annotations

import ast
import importlib

import pytest

import layer_kit as lk

PAD = "".join("def _p%d():\n    return %d\n" % (i, i) for i in range(30))   # code only: no comment, string or import
NAMES = ("string_intern", "multiline_collapse", "ws_norm", "comment_strip", "slice_simplify", "dict_norm",
         "split_collapse", "dead_branch", "import_prune")
FLOOR = {"ws_norm": 175, "comment_strip": 280, "slice_simplify": 105, "dead_branch": 525, "import_prune": 350}

# name -> [(source defining f(x), inputs)]
CASES = {
    "string_intern": [
        ('def f(x):\n    a = "the quick brown fox jumps"\n    b = "the quick brown fox jumps"\n'
         '    return a + b + x + "the quick brown fox jumps"\n', ("z",)),
        ('K = "https://example.org/a/b/c"\ndef f(x, u="https://example.org/a/b/c"):\n    return K + u + x\n', ("q",)),
        ('def f(x):\n    d = {"configuration_option_name": x}\n    return d["configuration_option_name"]\n', (1, "s")),
    ],
    "multiline_collapse": [
        ('def f(x):\n    s = ("alpha "\n         "beta "\n         "gamma")\n    return s + x\n', ("!",)),
        ('def f(x):\n    return x + """a\nb"""\n', ("!",)),
        ('def f(x):\n    return x + ("p"\n  "q")\n', ("!",)),
    ],
    "ws_norm": [
        ('def f(x):\n    a = 1   \n\n\n\n    s = """k  \n\n\n  m"""\n    return a + len(s) + x  \n', (0, 2)),
        ('def f(x):\n\n\n    y = x + 1\t\n\n\n\n    return y\n', (0, 5)),
    ],
    "comment_strip": [
        ('def f(x):\n    # explain\n    y = x + 1  # tail note\n    s = "#not a comment"\n    return y, s\n', (0, 5)),
        ('def f(x):\n    # one\n\n    # two\n    return [x,\n            # inner\n            x + 1]\n', (3,)),
    ],
    "slice_simplify": [
        ('def f(x):\n    a = [1, 2, 3, 4]\n    return a[None:3] + a[1:None] + a[0:] + a[::1] + a[:len(a)]\n', (0,)),
        ('def f(x):\n    s = "hello world"\n    return s[0:] + s[::1] + s[2:None:1]\n', (0,)),
        ('def f(x):\n    return x[None:2] if isinstance(x, str) else 0\n', ("hello", 3)),
    ],
    "dict_norm": [
        ('def f(x):\n    return list({"a": 1, "b": 2, "c": 3, "a": 4, "d": 5, "e": 6}.items()) + [x]\n', (0,)),
        ("def f(x):\n    return list({1: 'a', 2: 'b', 3: 'c', 1: 'd', 4: 'e', 2: 'f', 5: -1}.items()) + [x]\n", (0,)),
    ],
    "split_collapse": [
        ('def f(x):\n    return "alpha-beta=one,two".split("-")[1].split("=")[1].split(",")[1] + x\n', ("!",)),
        ('def f(x):\n    return "abcabc dd".split()[0].split("c")[1].split("b")[0] + x\n', ("!",)),
    ],
    "dead_branch": [
        ('def f(x):\n    if x > 1:\n        return 1\n        print("never")\n        y = 2\n    return 0\n', (0, 2)),
        ('def f(x):\n    if False:\n        z = 1\n        print(z)\n    return x\n', (0, 5)),
        ('def f(x):\n    t = 0\n    for i in range(x):\n        if i == 1:\n            continue\n'
         '            print(i, t)\n        t += i\n    return t\n', (0, 4)),
    ],
    "import_prune": [
        ('import os\nimport sys\ndef f(x):\n    return sys.maxsize > x\n', (0, 5)),
        ('from collections import OrderedDict, deque\nimport re as regex\ndef f(x):\n    return list(deque([x]))\n', (3,)),
        ('import os.path\nimport json\ndef f(x):\n    return json.dumps(x)\n', ({"a": 1},)),
    ],
}
# name -> sources that must come back byte-identical
LONG = "the very long literal text"
INTACT = {
    "string_intern": [
        'def f(x):\n    return f"{x} %s" + f"{x} %s"\n' % (LONG, LONG),
        'def f(x):\n    return "short one" + "short one" + x\n',
        'def f(x):\n    return "%s" + x\n' % LONG,
        'def f(x):\n    g = globals()\n    return "%s" + "%s" + x\n' % (LONG, LONG),
        'def f(x):\n    """%s"""\n    return "%s" + x\n' % (LONG, LONG),
        '__all__ = ["%s", "%s"]\n' % (LONG, LONG),
        'def f(x: "%s") -> "%s":\n    return x\n' % (LONG, LONG),
    ],
    "multiline_collapse": [
        'def f(x):\n    """doc\n    more"""\n    return x\n',
        'def f(x):\n    return f"""a\n{x}"""\n',
        'def f(x):\n    return x + "plain"\n',
        'def f(x):\n    return x + ("a"  # why\n         "b")\n',
    ],
    "ws_norm": [
        'def f(x):\n    y = x\n\n    return y\n',
        'def f(x):\n    s = """a  \n\n\n  b"""\n    return s\n',
        'def f(x):\n    # literal\n    y = x   \n\n\n    return y\n',
    ],
    "comment_strip": [
        'def f(x):\n    s = "# not a comment"\n    return s\n',
        'def f(x):\n    # keep this one\n    return x  # essential detail\n',
        'import os  # noqa: F401\ndef f(x: int):  # type: ignore\n    return x\n',
        'def f(x):\n    return x\n',
    ],
    "slice_simplify": [
        'def f(x):\n    return x[0:]\n',
        'def f(x):\n    a = [1, 2, 3]\n    a += [4]\n    return a[0:]\n',
        'def f(x):\n    a = [1, 2, 3]\n    return a[0::-1]\n',
        'def f(len, x):\n    a = [1, 2, 3]\n    return a[:len(a)]\n',
        'def g():\n    a = [1]\n    return a\ndef f(x):\n    return a[0:]\n',
        'def f(x):\n    return x[:3], x[1:], x[::2]\n',
    ],
    "dict_norm": [
        'def f(x):\n    return {"a": 1, "b": 2, "c": 3, "a": 4, "d": 5}\n',
        'def f(x):\n    return {"a": 1, "b": 2, "c": 3, "d": 5, "e": 6, "g": 7}\n',
        'def f(x):\n    return {"a": g(), "b": 2, "c": 3, "a": 4, "d": 5, "e": 6}\n',
        'def f(x, y):\n    return {"a": 1, "b": 2, **y, "a": 4, "d": 5, "e": 6}\n',
    ],
    "split_collapse": [
        'def f(x):\n    return x.split(":")[0].split("=")[1].split("a")[0]\n',
        'def f(x):\n    return "a:b=c".split(":")[1].split("=")[0]\n',
        'def f(x):\n    return "a:b".split(":")[5].split("=")[0].split("z")[0]\n',
        'def f(x, s):\n    return "a:b".split(s)[0].split("=")[0].split("z")[0]\n',
    ],
    "dead_branch": [
        'def f(x):\n    if x:\n        return 1\n        y = 2\n    return y\n',
        'def f(x):\n    return x\n    yield 1\n',
        'def f(x):\n    if False:\n        y = 1\n    else:\n        y = 2\n    return y\n',
        'def f(x):\n    if x > 1:\n        return 1\n    return 0\n',
        'def f(x):\n    return x; y = 1\n',
        'def f(x):\n    g = globals()\n    if False:\n        y = 1\n    return g\n',
    ],
    "import_prune": [
        'import os\nimport sys\ndef f(x):\n    return os.sep, sys.argv\n',
        'import numpy\ndef f(x):\n    return x\n',
        'from __future__ import annotations\ndef f(x):\n    return x\n',
        'from os import *\ndef f(x):\n    return x\n',
        'import os\ndef f(x: "os.PathLike"):\n    return x\n',
        'try:\n    import json\nexcept ImportError:\n    json = None\ndef f(x):\n    return x\n',
        'import os  # keep\ndef f(x):\n    return x\n',
        'import os\ndef f(x):\n    return getattr(x, os)\n',
        'import this\ndef f(x):\n    return x\n',
    ],
}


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
    for x in inputs:
        assert outcome(r.text, x) == outcome(full, x), (name, x, r.text)


@pytest.mark.parametrize("name", list(INTACT))
def test_a_non_qualifying_construct_is_left_intact(name):
    assert len(INTACT[name]) >= 2, "an emptiness check needs a non-empty companion"
    for src in INTACT[name]:
        full = PAD + src
        r = mod(name).transform_source(full)
        assert r.changed is False and r.text == full, (name, src, r.text)
        assert "short_block" not in r.skipped, "the transform must actually have run"


@pytest.mark.parametrize("name", list(FLOOR))
def test_a_block_under_the_token_floor_is_skipped(name):
    src, _ = CASES[name][0]
    assert len(src) < FLOOR[name] and mod(name).MIN_BLOCK_CHARS == FLOOR[name]
    r = mod(name).transform_source(src)
    assert r.changed is False and r.skipped.get("short_block") == 1 and r.text == src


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


def test_string_intern_defines_the_constant_before_its_first_use():
    r = mod("string_intern").transform_source('A = "https://example.com/a/very/long/path"\n'
                                              'B = "https://example.com/a/very/long/path"\n')
    assert r.text == '_S1 = "https://example.com/a/very/long/path"\nA = _S1\nB = _S1\n'


def test_dict_norm_keeps_the_first_position_and_the_last_value():
    r = mod("dict_norm").transform_source('D = {"a": 1, "b": 2, "c": 3, "a": 4, "d": 5, "e": 6, "b": 7}\n')
    assert r.text == 'D = {"a": 4, "b": 7, "c": 3, "d": 5, "e": 6}\n'
    assert list(eval(r.text[4:])) == list({"a": 1, "b": 2, "c": 3, "a": 4, "d": 5, "e": 6, "b": 7})


def test_slice_simplify_text_and_the_receiver_classes():
    r = mod("slice_simplify").transform_source(PAD + "def f(a, x):\n    b = [1, 2]\n    return a[None:5], a[0:], b[0:], b[::1]\n")
    assert r.text.endswith("return a[:5], a[0:], b[:], b[:]\n")


def test_split_collapse_folds_only_a_literal_chain_of_three():
    r = mod("split_collapse").transform_source('x = "a-b=c,d".split("-")[1].split("=")[1].split(",")[0]\n')
    assert r.text == "x = 'c'\n"
    r = mod("split_collapse").transform_source('x = u.split("-")[1].split("=")[1].split(",")[0]\n')
    assert r.changed is False and r.skipped.get("not_literal") == 1


def test_comment_strip_never_reads_a_hash_in_a_string_and_keeps_the_marked_comment():
    r = mod("comment_strip").transform_source(PAD + 'a = "x # y"  # drop me\n# keep: why\n# drop too\nb = 1\n')
    assert r.text.endswith('a = "x # y"\n# keep: why\nb = 1\n')


def test_ws_norm_text():
    r = mod("ws_norm").transform_source(PAD + "a = 1   \n\n\n\nb = '''p  \n\n\nq'''\n")
    assert r.text.endswith("a = 1\n\nb = '''p  \n\n\nq'''\n")


def test_dead_branch_and_import_prune_text():
    r = mod("dead_branch").transform_source(PAD + "def f(x):\n    if False:\n        a = 1\n    return x\n    z = 2\n")
    assert r.text.endswith("def f(x):\n    return x\n")
    r = mod("import_prune").transform_source(PAD + "import os, sys\nfrom typing import List, Dict\nprint(sys.argv, Dict)\n")
    assert r.text.endswith("import sys\nfrom typing import Dict\nprint(sys.argv, Dict)\n")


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
    out, _ = mod(name).pre_forward(body, headers={"x-cheaper-layers-off": name}, sink=sink, env={key: "on"})
    assert out is body


def test_a_tool_result_and_an_assistant_turn_are_never_read():
    src, _ = CASES["comment_strip"][0]
    text = "```python\n" + PAD + src + "```\n"
    body = {"model": "m", "max_tokens": 8, "messages": [
        {"role": "assistant", "content": [{"type": "text", "text": text}]},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t", "content": text}]}]}
    out, ctx = mod("comment_strip").pre_forward(body, env={"CHEAPER_LAYER_COMMENT_STRIP": "on"})
    assert out is body and not ctx.applied


def test_every_layer_is_registered_once_in_the_catalog_and_the_registries():
    import features
    import layer_catalog as lc
    ids = [r["id"] for r in lc.ROWS]
    for n in NAMES:
        assert ids.count(n) == 1, n
        assert lc.BY_ID[n]["kind"] == "code" and lc.BY_ID[n]["group"] == "Code text"
        assert tuple(lk.LAYERS).count(n) == 1 and sum(1 for f in features.FEATURES if f.id == n) == 1
        assert lc.BY_ID[n]["doc"] == "docs/infra-savings/2026-12-21-%s.md" % n.replace("_", "-")
    assert len(NAMES) == 9
