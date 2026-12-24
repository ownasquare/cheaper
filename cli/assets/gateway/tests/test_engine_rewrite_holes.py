"""Wrong-rewrite holes in the shared engines `local_bind` and `expr_util.is_builtin`.

A rewrite must never change what the code does. Every "left alone" case has a partner that does rewrite, so an empty
or broken transform cannot pass. Docs: docs/infra-savings/2026-12-21-local-bind-engine.md, "Holes closed".
"""
from __future__ import annotations

import ast

import pytest

import attr_collapse
import dict_expand
import expr_util
import list_expand
import method_collapse
import pure_collapse
import sub_collapse

# kind -> (module, repeated expression)
KINDS = {
    "pure": (pure_collapse, "len(data.customer_account_records)"),
    "attr": (attr_collapse, "data.settings.timeout_seconds"),
    "sub": (sub_collapse, 'data["customer_account_identifier"]'),
    "method": (method_collapse, 'data.replace("alpha-beta-gamma", "delta")'),
}


def fn(*lines, args="data, alias=None, client=None, frame=None"):
    return "def f(%s):\n" % args + "".join("    %s\n" % x for x in lines)


def reads(e, *between, head=(), first=None):
    return fn(*head, first or "a = %s" % e, *between, "b = %s" % e, "c = %s" % e, "d = %s" % e, "return b, c, d")


def left_alone(kind, src):
    mod = KINDS[kind][0]
    mod.clear_memo()
    r = mod.transform_source(src)
    assert not r.changed and r.text == src, r.text


def rewritten(kind, src):
    mod = KINDS[kind][0]
    mod.clear_memo()
    r = mod.transform_source(src)
    assert r.changed and ":=" in r.text, r.skipped


@pytest.mark.parametrize("kind", KINDS)
def test_the_plain_case_is_rewritten(kind):
    e = KINDS[kind][1]
    rewritten(kind, reads(e))


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("head,between", [
    (("alias = data",), "alias |= {1: 2}"),
    (("alias = data",), "alias += [2]"),
    ((), "alias += frame"),                      # a parameter may be the same object
])
def test_an_in_place_change_through_an_alias_blocks_it(kind, head, between):
    left_alone(kind, reads(KINDS[kind][1], between, head=head))


@pytest.mark.parametrize("kind", KINDS)
def test_a_running_total_bound_to_a_literal_still_rewrites(kind):
    rewritten(kind, reads(KINDS[kind][1], "total += 1", head=("total = 0",)))


@pytest.mark.parametrize("kind", KINDS)
def test_get_on_another_object_blocks_it(kind):
    left_alone(kind, reads(KINDS[kind][1], 'x = client.get("/refresh")'))


@pytest.mark.parametrize("kind,between", [
    ("sub", 'x = data.get("j")'), ("method", 'x = data.get("j")'),
])
def test_get_on_the_object_being_read_still_rewrites(kind, between):
    rewritten(kind, reads(KINDS[kind][1], between))


@pytest.mark.parametrize("kind", KINDS)
def test_an_inplace_keyword_blocks_it(kind):
    left_alone(kind, reads(KINDS[kind][1], 'x = frame.replace("a", "b", inplace=True)'))
    rewritten(kind, reads(KINDS[kind][1], 'x = frame.replace("a", "b")'))


@pytest.mark.parametrize("kind", KINDS)
def test_a_first_copy_in_an_assert_is_left_alone(kind):
    """`python -O` removes the assert, so the short name would never be bound."""
    e = KINDS[kind][1]
    left_alone(kind, reads(e, first="assert %s" % e))
    rewritten(kind, reads(e, "assert %s" % e))


@pytest.mark.parametrize("kind", KINDS)
def test_a_first_copy_in_a_local_annotation_is_left_alone(kind):
    """A local's annotation is never evaluated."""
    e = KINDS[kind][1]
    left_alone(kind, reads(e, first="x: %s = 1" % e))
    rewritten(kind, reads(e, first="x: int = %s" % e))


@pytest.mark.parametrize("head", ["from helpers import *\n", "import math\nfrom helpers import *\n"])
def test_a_star_import_means_no_bare_name_call_is_known_pure(head):
    e = "math.sqrt(data.customer_account_total)" if "math" in head else "len(data.customer_account_records)"
    left_alone("pure", head + reads(e))
    rewritten("pure", head.replace("from helpers import *\n", "") + reads(e))


EXPAND = {
    "list": (list_expand, "x = [i * 2 for i in range(3)]\n"),
    "dict": (dict_expand, "x = {k: 0 for k in range(3)}\n"),
}


@pytest.mark.parametrize("name", EXPAND)
def test_a_star_import_blocks_the_expansion_that_relies_on_range(name):
    mod, line = EXPAND[name]
    mod.clear_memo()
    assert mod.transform_source(line).changed
    src = "from helpers import *\n" + line
    r = mod.transform_source(src)
    assert not r.changed and r.text == src, r.text


@pytest.mark.parametrize("name", ["range", "sum", "any"])
def test_no_name_is_provably_builtin_after_a_star_import(name):
    assert expr_util.is_builtin(ast.parse("x = 1"), name)
    assert not expr_util.is_builtin(ast.parse("from helpers import *"), name)
