"""external_memory: the spec's acceptance test, and the rule that visible text is not paid for twice.

A decision recorded three turns earlier is still injected when the current request names the same
file or symbol. The source turn is gone from the body (the client compacted its history), which is
the case the layer exists for.
"""

import pytest

import external_memory as em
from memory_fixtures import (CHATTER, EARLY, ON, U, body, compacted, last_event, memory_block, register, run)


@pytest.fixture(autouse=True)
def _registered(monkeypatch):
    register(monkeypatch)
    yield
    em.reset_default_store()


def test_a_decision_three_turns_earlier_is_injected_when_the_request_names_the_same_file():
    st = em.RamStore()
    run(body([*EARLY, U("go on")]), store=st)                                   # the decision is read
    for extra in range(3):                                                         # three more turns
        run(body([*EARLY, *CHATTER[: 2 * (extra + 1)], U("go on")]), store=st)
    out, ctx, sink, _ = run(compacted("Now update the eviction in cache_prefix.py please"), store=st)
    block = memory_block(out)
    assert ctx.applied and block and "I decided to use an LRU in cache_prefix.py" in block
    assert "Decisions:" in block


def test_the_same_decision_is_injected_when_the_request_names_the_symbol_only():
    st = em.RamStore()
    run(body([*EARLY, U("go on")]), store=st)
    out, ctx, sink, _ = run(compacted("why does evict_lru return None?"), store=st)
    assert "I decided to use an LRU" in (memory_block(out) or "")


def test_an_unrelated_request_gets_no_decision():
    st = em.RamStore()
    run(body([*EARLY, U("go on")]), store=st)
    out, ctx, sink, _ = run(compacted("pick a nicer colour for the footer"), store=st)
    assert "LRU" not in (memory_block(out) or "")


def test_a_directive_comes_back_whatever_the_request_names():
    st = em.RamStore()
    run(body([*EARLY, U("go on")]), store=st)
    out, ctx, sink, _ = run(compacted("pick a nicer colour for the footer"), store=st)
    block = memory_block(out)
    assert block and "Never touch src/billing.py" in block and last_event(sink).detail["pinned_complete"] is True


def test_records_still_visible_are_not_paid_for_twice():
    b = body([*EARLY, *CHATTER, U("update evict_lru in cache_prefix.py")])
    out, ctx, sink, st = run(b)
    assert out is b and last_event(sink).action == "skip:nothing_hidden"


def test_the_operator_can_ask_for_visible_records_too():
    b = body([*EARLY, *CHATTER, U("update evict_lru in cache_prefix.py")])
    out, ctx, sink, st = run(b, env={**ON, "CHEAPER_MEMORY_INJECT": "always"})
    assert "I decided to use an LRU" in (memory_block(out) or "")
