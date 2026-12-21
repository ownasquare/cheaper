"""Batch-4 strings family: 24 layers over the `str_fold` engine.

Every rewrite is checked against an ORACLE: the original and the rewritten source are both executed and the value
bound to `x` must be equal and print the same (`repr`), so a wrong fold cannot hide behind a hand-written expectation.
Per layer: the construct is handled, the guarded or short case is left intact, and shadow/on/off through `pre_forward`.
Written, not yet run: the owner ordered every layer implemented before any test run."""
from __future__ import annotations

import importlib

import pytest

import layer_kit as lk

C3 = "alpha,beta,gamma"


def three(expr: str) -> str:
    return "x = [%s, %s, %s]\n" % (expr, expr, expr)


def two(expr: str) -> str:
    return "x = [%s, %s]\n" % (expr, expr)


def chain(s: str, call: str, n: int = 3) -> str:
    return "x = %r%s\n" % (s, call * n)


# id: (triggering source, guarded or short source)
CASES = {
    "zfill_collapse": (chain("-7", ".zfill(4)").replace(".zfill(4).zfill(4)", ".zfill(4).zfill(6)"),
                       "x = '-7'.zfill(4).zfill(6)\n"),
    "capitalize_collapse": (chain("hELLO wORLD", ".capitalize()"), "x = 'hELLO'.capitalize().capitalize()\n"),
    "title_collapse": (chain("hello wORLD", ".title()"), "x = 'hello'.title().title()\n"),
    "swapcase_collapse": (chain("Hello \u00df", ".swapcase()"), "x = 'Hello'.swapcase().swapcase()\n"),
    "casefold_collapse": (chain("HeLLo \u00df", ".casefold()"), "x = 'HeLLo'.casefold().casefold()\n"),
    "upper_collapse": (chain("Stra\u00dfe", ".upper()"), "x = 'Strasse'.upper().upper()\n"),
    "lower_collapse": (chain("STRASSE \u0130", ".lower()"), "x = 'STRASSE'.lower().lower()\n"),
    "expandtabs_collapse": ("x = 'a\\tb\\tc'.expandtabs(4).expandtabs(8).expandtabs()\n",
                            "x = 'a\\tb'.expandtabs(4).expandtabs(8)\n"),
    "translate_collapse": ("x = 'hello world'.translate({104: 'j'}).translate({101: 'a'}).translate({111: None})\n",
                           "x = 'hello'.translate({104: 'j'}).translate({101: 'a'})\n"),
    "maketrans_collapse": ("x = 'hello world'.translate(str.maketrans('h', 'j')).translate(str.maketrans('e', 'a'))"
                           ".translate(str.maketrans('', '', 'o'))\n",
                           "x = 'hello'.translate(str.maketrans('h', 'j')).translate(str.maketrans('e', 'a'))\n"),
    "startswith_collapse": (three("'hello world'.startswith('he')"), two("'hello world'.startswith('he')")),
    "endswith_collapse": (three("'hello world'.endswith(('ld', 'xx'))"), two("'hello world'.endswith('ld')")),
    "string_count_collapse": (three("'banana split'.count('a')"), two("'banana split'.count('a')")),
    "string_index_collapse": (three("'banana split'.index('n')"), two("'banana split'.index('n')")),
    "rfind_collapse": (three("'banana split'.rfind('z')"), two("'banana split'.rfind('z')")),
    "rindex_collapse": (three("'banana split'.rindex('a')"), two("'banana split'.rindex('a')")),
    "partition_collapse": (three("'alpha=beta'.partition('=')"), two("'alpha=beta'.partition('=')")),
    "rpartition_collapse": (three("'alpha=beta=gamma'.rpartition('=')"), two("'alpha=beta=gamma'.rpartition('=')")),
    "rsplit_collapse": (three("'%s'.rsplit(',')" % C3), two("'%s'.rsplit(',')" % C3)),
    "splitlines_collapse": (three("'alpha\\nbeta\\r\\ngamma\\x0bdelta'.splitlines(True)"),
                            two("'alpha\\nbeta'.splitlines()")),
    "bytes_split_collapse": (three("b'%s'.split(b',')" % C3), two("b'%s'.split(b',')" % C3)),
    "bytes_decode_collapse": (three("b'alpha beta'.decode('utf-8')"), two("b'alpha beta'.decode('utf-8')")),
    "array_byteswap_collapse": ("import array\na = array.array('H', [1, 2, 3])\na.byteswap()\na.byteswap()\na.byteswap()\n"
                                "x = a.tolist()\n",
                                "import array\na = array.array('H', [1, 2, 3])\na.byteswap()\na.byteswap()\nx = a.tolist()\n"),
    "memoryview_release_collapse": ("m = memoryview(b'abc')\nm.release()\nm.release()\nm.release()\nx = m.released\n",
                                    "m = memoryview(b'abc')\nm.release()\nm.release()\nx = m.released\n"),
}
NAMES = tuple(CASES)
assert len(NAMES) == 24


def mod(name):
    return importlib.import_module(name)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    missing = tuple(n for n in NAMES if n not in lk.LAYERS)
    if missing:
        monkeypatch.setattr(lk, "LAYERS", tuple(lk.LAYERS) + missing)
    for n in NAMES:
        mod(n).clear_memo()


def value(src):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    return ns["x"]


def same(a, b):
    return a == b and repr(a) == repr(b) and type(a) is type(b)


def fence(src):
    return "run this\n```python\n" + src + "```\n"


def body_of(text):
    return {"model": "m", "max_tokens": 8, "messages": [{"role": "user", "content": [{"type": "text", "text": text}]}]}


@pytest.mark.parametrize("name", NAMES)
def test_the_construct_is_handled_and_the_value_is_the_same(name):
    src = CASES[name][0]
    r = mod(name).transform_source(src)
    assert r.changed and r.edits >= 1 and len(r.text) < len(src), r.skipped
    assert same(value(r.text), value(src))


@pytest.mark.parametrize("name", NAMES)
def test_the_short_or_guarded_case_is_left_intact(name):
    src = CASES[name][1]
    r = mod(name).transform_source(src)
    assert r.changed is False and r.text == src


@pytest.mark.parametrize("name", NAMES)
def test_shadow_changes_nothing_and_on_rewrites_a_python_fence(name):
    text = fence(CASES[name][0])
    body = body_of(text)
    sink = lk.MemorySink()
    out, ctx = mod(name).pre_forward(body, sink=sink, env={"CHEAPER_LAYER_" + name.upper(): "shadow"})
    assert out is body and ctx.result.changed and sink.events[0].action == "shadow"
    assert sink.events[0].est_tokens_avoided and sink.events[0].est_basis
    out, ctx = mod(name).pre_forward(body, sink=sink, env={"CHEAPER_LAYER_" + name.upper(): "on"})
    assert ctx.applied and out["messages"][0]["content"][0]["text"] != text
    off, none_ctx = mod(name).pre_forward(body, sink=sink, env={})
    assert off is body and none_ctx is None


@pytest.mark.parametrize("name", NAMES)
def test_text_outside_a_python_fence_is_never_touched(name):
    body = body_of(CASES[name][0])
    out, ctx = mod(name).pre_forward(body, env={"CHEAPER_LAYER_" + name.upper(): "on"})
    assert out is body and not ctx.result.changed


def test_the_catalog_rows_exist_and_have_docs():
    import os
    import rows_b4_strings as rows
    ids = [r["id"] for r in rows.ROWS]
    assert sorted(ids) == sorted(NAMES)
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".."))
    for r in rows.ROWS:
        assert r["kind"] == "code" and r["group"] == "Code text"
        assert os.path.exists(os.path.join(root, r["doc"])), r["doc"]


# ---- layer-specific guarantees ----
def run(name, src):
    return mod(name).transform_source(src)


def test_zfill_on_a_name_keeps_only_the_widest_call():
    r = run("zfill_collapse", "y = s.zfill(4).zfill(9).zfill(6)\n")
    assert r.changed and r.text == "y = s.zfill(9)\n"
    for s in ("7", "-7", "+12", "", "abcdefghijkl"):
        assert same(eval("s.zfill(4).zfill(9).zfill(6)", {"s": s}), eval("s.zfill(9)", {"s": s}))


def test_zfill_with_a_non_literal_width_is_not_provable():
    r = run("zfill_collapse", "y = s.zfill(n).zfill(9).zfill(6)\n")
    assert r.changed is False and r.skipped.get("not_provable") == 1


def test_expandtabs_on_a_name_keeps_the_first_call():
    r = run("expandtabs_collapse", "y = s.expandtabs(4).expandtabs(8).expandtabs()\n")
    assert r.changed and r.text == "y = s.expandtabs(4)\n"
    for s in ("a\tb\tc", "\t\tx\n\ty", "no tabs"):
        assert same(s.expandtabs(4).expandtabs(8).expandtabs(), s.expandtabs(4))


@pytest.mark.parametrize("name,call", [("upper_collapse", "upper"), ("lower_collapse", "lower"),
                                       ("casefold_collapse", "casefold"), ("capitalize_collapse", "capitalize"),
                                       ("title_collapse", "title"), ("swapcase_collapse", "swapcase")])
def test_case_chains_on_a_name_are_measure_only(name, call):
    src = "y = s.%s().%s().%s()\n" % (call, call, call)
    r = run(name, src)
    assert r.changed is False and r.text == src and r.skipped.get("not_literal") == 1


def test_swapcase_twice_is_not_the_identity_so_it_is_never_collapsed():
    assert "\u00df".swapcase().swapcase() != "\u00df"
    assert run("swapcase_collapse", "y = s.swapcase().swapcase().swapcase()\n").changed is False


def test_a_real_comment_inside_the_chain_leaves_it_alone():
    src = "x = ('ab'.upper()  # keep\n     .upper().upper())\n"
    r = run("upper_collapse", src)
    assert r.changed is False and r.skipped.get("comment") == 1


def test_a_hash_inside_a_string_is_not_a_comment():
    r = run("upper_collapse", "x = 'a#b'.upper().upper().upper()\n")
    assert r.changed and value(r.text) == "A#B"


def test_translate_with_a_non_literal_table_is_left_alone():
    r = run("translate_collapse", "x = 'abc'.translate(t).translate(u).translate(v)\n")
    assert r.changed is False and r.skipped.get("not_provable") == 1


def test_maketrans_repeats_are_counted_but_never_rewritten():
    src = "a = str.maketrans('ab', 'cd')\nb = str.maketrans('ab', 'cd')\nc = str.maketrans('ab', 'cd')\n"
    r = run("maketrans_collapse", src)
    assert r.changed is False and r.text == src and r.skipped.get("repeated_maketrans") == 1


def test_a_negative_integer_value_is_parenthesised():
    expr = "'banana split'.rfind('z') ** 2"
    src = three(expr)
    r = run("rfind_collapse", "x = ['banana split'.rfind('z') ** 2, 'banana split'.rfind('z') ** 2, "
                              "'banana split'.rfind('z') ** 2]\n")
    assert r.changed and "(-1)" in r.text and same(value(r.text), value(src))


def test_an_attribute_on_an_integer_value_is_parenthesised():
    src = three("'banana split'.count('a').bit_length()")
    r = run("string_count_collapse", src)
    assert r.changed and "(3).bit_length()" in r.text and same(value(r.text), value(src))


@pytest.mark.parametrize("name,src", [
    ("string_index_collapse", "f = lambda: ['abc'.index('z'), 'abc'.index('z'), 'abc'.index('z')]\n"),
    ("rindex_collapse", "f = lambda: ['abc'.rindex('z'), 'abc'.rindex('z'), 'abc'.rindex('z')]\n"),
    ("bytes_decode_collapse", "f = lambda: [b'\\xff'.decode('utf-8'), b'\\xff'.decode('utf-8'), b'\\xff'.decode('utf-8')]\n"),
    ("partition_collapse", "f = lambda: ['abc'.partition(''), 'abc'.partition(''), 'abc'.partition('')]\n"),
])
def test_a_call_that_would_raise_is_left_alone(name, src):
    r = run(name, src)
    assert r.changed is False and r.text == src and r.skipped.get("would_raise_or_unsupported") == 3


def test_a_decode_with_an_unlisted_encoding_is_left_alone():
    src = three("b'alpha beta'.decode('utf-16')")
    assert run("bytes_decode_collapse", src).changed is False


def test_a_call_inside_an_fstring_is_never_edited():
    src = "x = f\"{'hello world'.startswith('he')}{'hello world'.startswith('he')}{'hello world'.startswith('he')}\"\n"
    r = run("startswith_collapse", src)
    assert r.changed is False and r.skipped.get("fstring") == 3


def test_different_calls_do_not_add_up_to_a_run():
    src = "x = ['hello world'.startswith('he'), 'hello world'.startswith('ho'), 'hello world'.startswith('hi')]\n"
    r = run("startswith_collapse", src)
    assert r.changed is False and r.skipped.get("short_run") == 3


def test_splitlines_uses_the_full_separator_set():
    src = three("'alpha\\u2028beta\\x1cgamma\\x85delta'.splitlines()")
    r = run("splitlines_collapse", src)
    assert r.changed and same(value(r.text), value(src)) and len(value(r.text)[0]) == 4


def test_four_byteswaps_are_removed_and_the_array_is_the_same():
    head = "import array\na = array.array('I', [1, 2, 3])\n"
    src = head + "a.byteswap()\n" * 4 + "x = a.tolist()\n"
    r = run("array_byteswap_collapse", src)
    assert r.changed and r.edits == 4 and "byteswap" not in r.text and same(value(r.text), value(src))


def test_byteswap_on_a_name_that_is_not_an_array_is_left_alone():
    src = "a = make()\na.byteswap()\na.byteswap()\na.byteswap()\n"
    r = run("array_byteswap_collapse", src)
    assert r.changed is False and r.skipped.get("not_provable") == 1


def test_byteswap_run_with_a_comment_between_is_left_alone():
    src = "import array\na = array.array('H', [1])\na.byteswap()\n# keep\na.byteswap()\na.byteswap()\n"
    r = run("array_byteswap_collapse", src)
    assert r.changed is False


def test_release_on_a_lock_is_never_collapsed():
    src = "lock = make()\nlock.release()\nlock.release()\nlock.release()\n"
    r = run("memoryview_release_collapse", src)
    assert r.changed is False and r.skipped.get("not_provable") == 1


def test_a_release_run_inside_a_function_keeps_one_and_the_body_valid():
    src = "def f(b):\n    m = memoryview(b)\n    m.release()\n    m.release()\n    m.release()\n    return m.released\n"
    r = run("memoryview_release_collapse", src)
    assert r.changed and r.text.count("m.release()") == 1 and r.edits == 2
    ns: dict = {}
    exec(r.text, ns)
    assert ns["f"](b"ab") is True


def test_every_family_module_reports_its_own_layer_name():
    for n in NAMES:
        assert mod(n).LAYER == n
