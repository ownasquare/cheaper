"""pure_collapse against the owner's spec (class-hoist set, section 4). Doc: docs/infra-savings/2026-12-21-pure-collapse.md."""
from __future__ import annotations

import pytest

import pure_collapse as pc

CALL = "len(customer_records)"


def _fn(*lines, args="customer_records, extra"):
    return "def f(%s):\n" % args + "".join("    " + x + "\n" for x in lines)


def _run(src, *args):
    ns: dict = {}
    exec(src, ns)
    return ns["f"](*args)


@pytest.fixture(autouse=True)
def _fresh():
    pc.clear_memo()


def test_three_pure_calls_are_bound_and_the_value_is_unchanged():
    src = _fn("a = " + CALL, "b = " + CALL, "c = " + CALL, "return a, b, c")
    r = pc.transform_source(src)
    assert r.changed and r.edits == 1 and r.text.count(CALL) == 1
    assert _run(r.text, [1, 2], []) == _run(src, [1, 2], []) == (2, 2, 2)


def test_a_repeated_call_to_a_function_not_on_the_allowlist_is_left_intact():
    call = "load_customer_profile(customer_records)"
    src = _fn("a = " + call, "b = " + call, "c = " + call, "return a, b, c")
    r = pc.transform_source(src)
    assert not r.changed and r.text == src


@pytest.mark.parametrize("mutation", ["other += extra", "other *= 2"])
def test_an_in_place_operator_on_an_alias_stops_the_collapse(mutation):
    src = _fn("other = customer_records", "a = " + CALL, mutation, "b = " + CALL, "c = " + CALL, "return a, b, c")
    assert _run(src, [7], [8]) == (1, 2, 2), "the three calls really do differ, so binding them would be wrong"
    r = pc.transform_source(src)
    assert not r.changed and r.text == src and r.skipped.get("alias_augassign") == 1


def test_a_numeric_counter_step_still_allows_the_collapse():
    src = _fn("a = " + CALL, "extra += 1", "b = " + CALL, "c = " + CALL, "return a, b, c, extra")
    r = pc.transform_source(src)
    assert r.changed and r.edits == 1
    assert _run(r.text, [7], 0) == _run(src, [7], 0) == (1, 1, 1, 1)


def test_a_running_total_built_from_a_literal_does_not_stop_the_collapse():
    src = _fn("total = 0", "a = " + CALL, "total += extra", "b = " + CALL, "c = " + CALL, "return a, b, c, total")
    r = pc.transform_source(src)
    assert r.changed and r.edits == 1 and r.text.count(CALL) == 1
    assert _run(r.text, [7], 5) == _run(src, [7], 5) == (1, 1, 1, 5)
