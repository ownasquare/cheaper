"""gen_expand checked against the gen set owner spec, sections 1, 7 and 8 (docs/infra-savings/2026-12-21-gen-set-spec.md).

The conformance table these tests back is in docs/infra-savings/2026-12-21-gen-expand.md.
"""
from __future__ import annotations

import pytest

import code_layer as cl
import gen_expand
import layer_kit as lk
import more_layers as ml

ENV = "CHEAPER_LAYER_GEN_EXPAND"
FIVE = "def f():\n    return sum(i for i in (1, 2, 3, 4, 5))\n"


@pytest.fixture(autouse=True)
def _fresh_memo():
    gen_expand.clear_memo()


def run(src):
    ns: dict = {}
    exec(compile(src, "<case>", "exec"), ns)
    return ns["f"]()


def fn(expression):
    return "def f():\n    return %s\n" % expression


def body(source):
    return {"model": "claude-sonnet-4-6", "max_tokens": 8, "messages": [
        {"role": "user", "content": [{"type": "text", "text": "```python\n%s```\n" % source}]}]}


def sent(out):
    return cl._FENCE.search(out["messages"][0]["content"][0]["text"]).group("code")


# -- GE1: the threshold, at 5 and at 6, for each kind of source -------------------------------------------------

@pytest.mark.parametrize("five,six,literal", [
    ("sum(i for i in (1, 2, 3, 4, 5))", "sum(i for i in (1, 2, 3, 4, 5, 6))", "sum([1, 2, 3, 4, 5])"),
    ("sum(i for i in [1, 2, 3, 4, 5])", "sum(i for i in [1, 2, 3, 4, 5, 6])", "sum([1, 2, 3, 4, 5])"),
    ("sum(i for i in range(5))", "sum(i for i in range(6))", "sum([0, 1, 2, 3, 4])"),
    ("sum(1 if c == 'a' else 0 for c in 'abcde')", "sum(1 if c == 'a' else 0 for c in 'abcdef')",
     "sum([1, 0, 0, 0, 0])"),
])
def test_five_elements_expand_and_six_stay(five, six, literal):
    r = gen_expand.transform_source(fn(five))
    assert r.changed and r.edits == 1 and r.text == fn(literal), r.skipped
    assert run(r.text) == run(fn(five))
    r = gen_expand.transform_source(fn(six))
    assert r.changed is False and r.text == fn(six)


def test_the_size_counted_is_the_source_not_what_the_filter_keeps():
    src = fn("sum(i for i in (1, 2, 3, 4, 5, 6) if i > 4)")
    assert gen_expand.transform_source(src).text == src
    five = fn("sum(i for i in (1, 2, 3, 4, 5) if i > 3)")
    assert gen_expand.transform_source(five).text == fn("sum([4, 5])")


@pytest.mark.parametrize("consumer", ["sum", "min", "max", "any", "all", "sorted", "list", "tuple", "set", "frozenset"])
def test_every_consumer_gets_the_same_value_from_the_list(consumer):
    src = fn(consumer + "(i * 2 for i in (3, 0, 1))")
    r = gen_expand.transform_source(src)
    assert r.changed and r.text == fn(consumer + "([6, 0, 2])")
    assert run(r.text) == run(src)


def test_a_str_join_gets_the_same_value_from_the_list():
    src = fn("'-'.join('x' if c == 'a' else 'y' for c in 'abc')")
    r = gen_expand.transform_source(src)
    assert r.changed and r.text == fn("'-'.join(['x', 'y', 'y'])")
    assert run(r.text) == run(src) == "x-y-y"


# -- GE2: content marked as needing the generator form -----------------------------------------------------------

@pytest.mark.parametrize("mark", ["keep", "exact", "symbolic", "explicit", "literal"])
def test_a_marked_line_keeps_the_generator(mark):
    marked = FIVE.replace("5))\n", "5))  # %s\n" % mark)
    r = gen_expand.transform_source(marked)
    assert r.text == marked and r.skipped.get("marked") == 1
    assert gen_expand.transform_source(FIVE).changed, "positive control: unmarked, it expands"


# -- GE3: what is narrower than "a small constant source", and why -----------------------------------------------

@pytest.mark.parametrize("src", [
    "def f():\n    g = (i for i in (1, 2, 3))\n    return next(g), list(g)\n",
    fn("max((0,), (i for i in (1, 2, 3)))"),
    fn("sum((i for i in (1, 2, 3)), 10)"),
    fn("max((i for i in (1, 2, 3)), default=0)"),
    "def sum(v):\n    return next(v)\ndef f():\n    return sum(i for i in (1, 2, 3))\n",
    "def f(sum=next):\n    return sum(i for i in (1, 2, 3))\n",
    "def range(n):\n    return (n,)\ndef f():\n    return sum(i for i in range(3))\n",
])
def test_a_generator_that_may_not_be_read_once_by_a_builtin_stays(src):
    r = gen_expand.transform_source(src)
    assert r.changed is False and r.text == src, r.text


def test_a_free_standing_generator_behaves_differently_from_a_list():
    lazy = (i for i in (1, 2, 3))
    assert list(lazy) == [1, 2, 3] and list(lazy) == []          # single use
    with pytest.raises(TypeError):
        next([1, 2, 3])                                          # and a list is not an iterator


def test_an_expansion_that_would_be_longer_is_refused():
    src = fn("'-'.join(c * 9 for c in 'abcde')")
    r = gen_expand.transform_source(src)
    assert r.text == src and r.skipped.get("no_gain") == 1


@pytest.mark.parametrize("expression", ["sum(i for i in (1, 2, 3))", "sum(i for i in range(3))"])
def test_a_star_import_keeps_a_generator_that_needs_a_builtin(expression):
    plain = fn(expression)
    starred = "from os.path import *\n" + plain
    r = gen_expand.transform_source(starred)
    assert r.changed is False and r.text == starred, r.text
    assert gen_expand.transform_source(plain).changed, "positive control"
    named = "from os.path import join\n" + plain
    assert gen_expand.transform_source(named).changed, "an import that names what it binds is provable"


def test_a_star_import_cannot_rebind_the_join_of_a_str_literal():
    starred = "from os.path import *\n" + fn("'-'.join('x' if c == 'a' else 'y' for c in 'abc')")
    r = gen_expand.transform_source(starred)
    assert r.changed and r.text.endswith(fn("'-'.join(['x', 'y', 'y'])"))
    assert run(r.text) == run(starred) == "x-y-y"


# -- R4: the bounds that keep the cost down ----------------------------------------------------------------------

def test_the_generators_own_parentheses_and_extra_ones_both_give_a_plain_list_argument():
    assert gen_expand.transform_source(fn("sum(i for i in (1, 2, 3))")).text == fn("sum([1, 2, 3])")
    assert gen_expand.transform_source(fn("sum((i for i in (1, 2, 3)))")).text == fn("sum([1, 2, 3])")


def test_a_block_over_the_generator_cap_is_left_alone_and_counted():
    def many(n):
        return "def f():\n" + "    x = sum(i for i in (1, 2, 3))\n" * n + "    return x\n"

    cap = gen_expand.MAX_GENERATORS
    r = gen_expand.transform_source(many(cap))
    assert r.edits == cap and run(r.text) == 6
    r = gen_expand.transform_source(many(cap + 1))
    assert r.text == many(cap + 1) and r.skipped == {"too_many_generators": 1}


# -- R3: kill switches -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("env,headers", [
    ({}, None),
    ({ENV: "off"}, None),
    ({ENV: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None),
    ({ENV: "on"}, {"x-cheaper-layers-off": "gen_expand"}),
    ({ENV: "on"}, {"x-cheaper-layers-off": "all"}),
])
def test_every_kill_switch_leaves_the_callers_body(env, headers):
    original, sink = body(FIVE), lk.MemorySink()
    out, ctx = gen_expand.pre_forward(original, headers=headers, sink=sink, env=env)
    assert out is original and ctx is None and not sink.events
    out, ctx = gen_expand.pre_forward(original, sink=sink, env={ENV: "shadow"})
    assert out is original and ctx.result.changed and sink.events[-1].action == "shadow"
    out, ctx = gen_expand.pre_forward(original, sink=sink, env={ENV: "on"})
    assert ctx.applied and sent(out) == fn("sum([1, 2, 3, 4, 5])")


# -- R5 and section 7: tokens saved are logged, under the layer's own name ---------------------------------------

@pytest.mark.parametrize("mode,changes,booked", [("on", True, 1), ("shadow", False, 0), ("off", False, 0)])
def test_the_gateway_stage_books_tokens_saved_only_when_it_applied(mode, changes, booked):
    original, rows = body("NOTE = 'zz-private-marker'\n" + FIVE), []
    out, _, done = ml.apply_more(original, {}, req_headers={}, session="", model=original["model"],
                                 record_event=lambda layer, **kw: rows.append((layer, kw)), env={ENV: mode})
    assert (out is not original) is changes and not rows, "nothing is booked before the call succeeds"
    done({"input_tokens": 10, "output_tokens": 1, "status": 200, "usage_source": "body"})
    assert len(rows) == booked
    for layer, kw in rows:
        assert layer == "gen_expand" and kw["tokens_avoided"] > 0 and kw["basis"] == cl.BASIS
        assert "zz-private-marker" not in repr(kw), "counts and sizes only, never prompt text"


def test_no_event_carries_prompt_text():
    sink = lk.MemorySink()
    original = body("NOTE = 'zz-private-marker'\n" + FIVE)
    for mode in ("shadow", "on"):
        gen_expand.pre_forward(original, sink=sink, env={ENV: mode})
    assert len(sink.events) == 2
    assert "zz-private-marker" not in repr(sink.events)


# -- R6: failure modes -------------------------------------------------------------------------------------------

@pytest.mark.parametrize("odd", [None, "for ", [], {}, {"messages": "for "}])
def test_a_body_of_the_wrong_shape_comes_back_unchanged(odd):
    sink = lk.MemorySink()
    out, ctx = gen_expand.pre_forward(odd, sink=sink, env={ENV: "on"})
    assert out is odd and not ctx.applied and sink.events[-1].action.startswith("skip:")


@pytest.mark.parametrize("source,why", [
    ("for i in (:\n", "parse"),
    (FIVE + "#" + "x" * 60_001 + "\n", "size"),
])
def test_a_block_that_cannot_be_read_is_skipped_and_counted(source, why):
    original = body(source)
    out, ctx = gen_expand.pre_forward(original, sink=lk.MemorySink(), env={ENV: "on"})
    assert out is original and ctx.result.skipped.get(why) == 1
