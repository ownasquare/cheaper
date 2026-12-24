"""Generator set, spec section 4 (`sub_collapse`) checked against what is built.

The rule under all of these: a rewrite must return what the original returns. Every "left alone" case has a partner
that does collapse, so an empty or broken transform cannot pass. See docs/infra-savings/2026-12-21-sub-collapse.md,
"Spec conformance".
"""
from __future__ import annotations

import ast
import subprocess
import sys

import pytest

import code_layer as cl
import layer_kit as lk
import more_layers as ml
import sub_collapse

ENV = "CHEAPER_LAYER_SUB_COLLAPSE"
K = "customer_account_identifier"
E = 'data["%s"]' % K


def fn(*lines, args="data"):
    return "def f(%s):\n%s" % (args, "".join("    %s\n" % ln for ln in lines))


def three(*between, args="data", head=()):
    """Three reads in three statements, with `between` after the first."""
    return fn(*head, "a = %s" % E, *between, "b = %s" % E, "c = %s" % E, "return a, b, c", args=args)


def run(src, args):
    scope: dict = {}
    exec(src, scope)
    return scope["f"](*args())


def collapsed(src, args):
    """Assert the block is rewritten and returns the same value."""
    r = sub_collapse.transform_source(src)
    assert r.changed and r.edits == 1 and r.text.count(E) == 1 and ":=" in r.text, r.skipped
    assert run(r.text, args) == run(src, args)


def left_alone(src):
    r = sub_collapse.transform_source(src)
    assert not r.changed and r.text == src, r.text


def one():
    return ({K: 5},)


# SC1 -------------------------------------------------------------------------------------------------------------

def test_sc1_three_accesses_collapse_and_two_or_one_do_not():
    collapsed(three(), one)
    left_alone(fn("a = %s" % E, "b = %s" % E, "c = 0", "return a, b, c"))
    left_alone(fn("a = %s" % E, "b = 1", "c = 0", "return a, b, c"))


def test_sc1_three_accesses_stay_when_two_are_in_the_first_statement():
    """A later copy must sit in a later statement than the first one: evaluation order inside one statement is not
    text order, so only one copy is left to replace and that is under the threshold."""
    left_alone(fn("a = %s + %s" % (E, E), "b = %s" % E, "c = 0", "return a, b, c"))
    collapsed(fn("a = %s" % E, "b = %s + %s" % (E, E), "c = 0", "return a, b, c"), one)


# SC2 -------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("between", [
    'data["%s"] = 0' % K,            # a store to the container
    'data["other"] = 0',
    "data = {}",                     # a store to the name
    "refresh()",                     # a call not known to be pure
    'del data["%s"]' % K,
    "# mutable",
])
def test_sc2_a_mutation_between_the_copies_blocks_it(between):
    left_alone(three(between))
    collapsed(three("other = 1"), one)


def test_sc2_get_on_another_object_blocks_it_and_on_the_container_does_not():
    left_alone(three('x = client.get("/refresh")', args="data, client"))
    nested = fn('a = self.data["%s"]' % K, 'x = self.client.get("/refresh")', 'b = self.data["%s"]' % K,
                'c = self.data["%s"]' % K, "return a, b, c", args="self")
    left_alone(nested)
    collapsed(three('x = data.get("j")'), one)


def test_sc2_an_inplace_keyword_blocks_it():
    left_alone(three('x = frame.replace("a", "b", inplace=True)', args="data, frame"))
    collapsed(three('x = text.replace("a", "b")', args="data, text"), lambda: ({K: 5}, "aaa"))


# SC3 -------------------------------------------------------------------------------------------------------------

def test_sc3_a_change_through_an_alias_is_not_read_stale():
    src = three("alias = data", 'alias |= {"%s": 2}' % K)
    assert run(src, one) == (5, 2, 2), "the alias really does change the container"
    left_alone(src)


@pytest.mark.parametrize("src", [
    three('alias |= {"%s": 2}' % K, args="data, alias=None"),                    # a parameter may be the container
    three('alias |= {"%s": 2}' % K, head=("alias = data",)),                     # aliased before the first copy
    three("alias += [2]", head=("alias = 0", "alias = data")),                   # any non-literal binding
    fn("alias = data", 'alias |= {"%s": %s + 1}' % (K, E), "b = %s" % E, "c = %s" % E, "return b, c"),
])
def test_sc3_a_name_that_may_be_the_container_blocks_it(src):
    left_alone(src)


@pytest.mark.parametrize("start,step", [("0", "total += %s" % E), ("-1", "total += %s" % E), ("()", "total += (1,)")])
def test_sc3_a_running_total_still_collapses(start, step):
    collapsed(fn("total = %s" % start, "a = %s" % E, step, "b = %s" % E, "c = %s" % E, "return a, b, c, total"), one)


# wrong rewrites that leave the name unbound ---------------------------------------------------------------------

def test_a_first_copy_in_an_assert_is_left_alone():
    """`python -O` removes the assert, so the name would never be bound."""
    src = fn("assert %s" % E, "b = %s" % E, "c = %s" % E, "d = %s" % E, "return b, c, d")
    left_alone(src)
    collapsed(fn("b = %s" % E, "assert %s" % E, "c = %s" % E, "d = %s" % E, "return b, c, d"), one)


def test_python_O_runs_the_accepted_assert_case():
    src = fn("b = %s" % E, "assert %s" % E, "c = %s" % E, "d = %s" % E, "return b, c, d")
    r = sub_collapse.transform_source(src)
    assert r.changed
    code = r.text + "print(f({'%s': 5}))\n" % K
    out = subprocess.run([sys.executable, "-O", "-c", code], capture_output=True, text=True, timeout=30)
    assert out.stdout.strip() == "(5, 5, 5)", out.stderr


def test_a_first_copy_in_a_local_annotation_is_left_alone():
    """A local's annotation is never evaluated."""
    left_alone(fn("x: %s = 1" % E, "b = %s" % E, "c = %s" % E, "d = %s" % E, "return b, c, d"))
    collapsed(fn("x: int = %s" % E, "b = %s" % E, "c = %s" % E, "return x, b, c"), one)


# SC4 -------------------------------------------------------------------------------------------------------------

def test_sc4_the_first_access_is_wrapped_and_later_ones_use_the_name():
    r = sub_collapse.transform_source(three())
    assert "a = (_sc1 := %s)" % E in r.text and "b = _sc1\n" in r.text and "c = _sc1\n" in r.text
    ast.parse(r.text)


# kill switch, savings, failure modes, privacy -------------------------------------------------------------------

def body(src):
    return {"model": "claude-sonnet-4-6", "max_tokens": 8, "messages": [
        {"role": "user", "content": [{"type": "text", "text": "```python\n%s```\n" % src}]}]}


@pytest.mark.parametrize("env,headers", [
    ({}, None),
    ({ENV: "off"}, None),
    ({ENV: "on", "CHEAPER_LAYERS_DISABLE": "1"}, None),
    ({ENV: "on"}, {"x-cheaper-layers-off": "sub_collapse"}),
])
def test_every_kill_switch_leaves_the_callers_body(env, headers):
    original, sink = body(three()), lk.MemorySink()
    out, ctx = sub_collapse.pre_forward(original, headers=headers, sink=sink, env=env)
    assert out is original and ctx is None and not sink.events
    out, ctx = sub_collapse.pre_forward(original, sink=sink, env={ENV: "shadow"})
    assert out is original and sink.events[-1].action == "shadow", "positive control: shadow records"


@pytest.mark.parametrize("mode,changes,booked", [("on", True, 1), ("shadow", False, 0), ("off", False, 0)])
def test_savings_are_booked_only_when_applied_and_no_text_is_recorded(mode, changes, booked):
    marker = "zz_private_marker"
    original, rows = body(three("%s = 1" % marker)), []
    out, _, done = ml.apply_more(original, {}, req_headers={}, session="", model=original["model"],
                                 record_event=lambda layer, **kw: rows.append((layer, kw)), env={ENV: mode})
    assert (out is not original) is changes and not rows
    done({"input_tokens": 10, "output_tokens": 1, "status": 200, "usage_source": "body"})
    assert len(rows) == booked
    for layer, kw in rows:
        assert layer == "sub_collapse" and kw["tokens_avoided"] > 0 and kw["basis"] == cl.BASIS
        assert marker not in repr(kw) and K not in repr(kw)


@pytest.mark.parametrize("bad,reason", [("def f(:\n", "parse"), ("def f():\n" + " " * 60_000, "size")])
def test_bad_or_oversize_source_comes_back_unchanged_with_a_counted_skip(bad, reason):
    r = sub_collapse.transform_source(bad)
    assert not r.changed and r.text == bad and r.skipped.get(reason) == 1


@pytest.mark.parametrize("shape", [None, [], "x", {"messages": "x"}, {"messages": [None, {"role": "user"}]}])
def test_a_body_of_the_wrong_shape_comes_back_as_it_is(shape):
    out, agg = sub_collapse.process_body(shape)
    assert out is shape and not agg.changed
