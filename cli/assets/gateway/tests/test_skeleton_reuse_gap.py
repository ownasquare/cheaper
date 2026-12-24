"""The one concrete gap a skeleton layer could have filled, pinned (not fixed).

Context: docs/infra-savings/2026-12-20-skeleton-reuse-feasibility.md. Hoist marks the end of the
HEAD (tools then system) only when the whole head repeats; delta marks the stable leading run only
when no more than half of the request changed. Neither is wrong on its own terms. Together they
leave one shape unmarked: the tools block is byte-stable and large, the system block carries a
per-call stamp, and the conversation is most of the request. Then hoist stands down with
`head_changed` and delta with `delta_over_half`, and a client that sets no breakpoint of its own
re-sends and re-pays the tools block every call.

These tests do not change either layer (both are owned elsewhere, spec section 0). They fix, in
code, what the gap IS and WHY, so the owner of delta can close it with one decision:

  * the controls show both layers mark the stable shapes they were built for;
  * `test_the_over_half_limit_is_the_only_thing_standing_in_the_way` shows lifting that one
    constant makes delta mark the tools block and nothing else;
  * the xfail states the wanted default behaviour. It is NOT strict on purpose: when the gap is
    closed it reports XPASS and does not turn the suite red (the PR #20 lesson on the board).

WHAT FLIPS WHEN THE GAP IS CLOSED, ON PURPOSE. `test_the_gap_...` and
`test_the_over_half_limit_...` pin TODAY'S behaviour and its cause (`delta_over_half`, `head_changed`
and `cp.DELTA_LIMIT`), so a fix that closes the gap turns them red. They are related to the fix, not
unrelated: the fix PR deletes them, removes the xfail marker, and keeps the two controls. Their
failure messages say so. A change that merely renames a reason string or moves `DELTA_LIMIT` will
also turn them red; that is the cost of pinning a cause, and the controls above do not have it.
"""

from __future__ import annotations

import pytest

import cache_prefix as cp
import delta_context
import hoist
import layer_kit as lk

ENV = {"CHEAPER_LAYER_HOIST": "on", "CHEAPER_LAYER_DELTA": "on"}
TOOLS, TOOL_CHARS = 12, 1500            # about 5,000 estimated tokens: over every model minimum


def make_body(system, turns):
    tools = [{"name": "t%d" % i, "description": "x" * TOOL_CHARS,
              "input_schema": {"type": "object", "properties": {}}} for i in range(TOOLS)]
    msgs = [{"role": "user" if i % 2 == 0 else "assistant",
             "content": [{"type": "text", "text": "q%d " % i + "z" * 1500}]} for i in range(turns)]
    return {"model": "claude-sonnet-5-5", "max_tokens": 1024, "tools": tools,
            "system": system, "messages": msgs}


def run(mk, calls=3):
    """Two cache layers over `calls` successive requests; returns [(body, {layer: reason})]."""
    h, d = hoist.HoistLayer(), delta_context.DeltaLayer()
    out = []
    for call in range(1, calls + 1):
        sink = lk.MemorySink()
        body, _ = cp.run_cache_layers(mk(call), [h, d], provider="anthropic", headers=None,
                                      session="s1", sink=sink, env=ENV, now=1000.0 + call)
        out.append((body, {e.layer: e.reason for e in sink.events if e.action != "observe"}))
    return out


def stamped_long(call):                  # tools stable, system stamped per call, long conversation
    return make_body("stamp %d. " % call + "s" * 3000, 20 + 2 * call)


def test_control_a_fully_stable_head_is_marked_by_both_layers():
    res = run(lambda c: make_body("s" * 3000, 20 + 2 * c))
    body, why = res[1]                                              # the second call
    assert why == {"hoist": "ok", "delta": "ok"}
    assert cp.count_breakpoints(body) == 2
    assert body["system"][-1].get("cache_control") == cp.CACHE_CONTROL          # hoist: head end
    assert body["messages"][-1]["content"][-1].get("cache_control") == cp.CACHE_CONTROL  # delta


def test_control_a_stamped_system_with_a_short_conversation_is_marked_by_delta():
    res = run(lambda c: make_body("stamp %d. " % c + "s" * 3000, 2))
    body, why = res[1]
    assert why == {"hoist": "head_changed", "delta": "ok"}
    assert body["tools"][-1].get("cache_control") == cp.CACHE_CONTROL


def test_the_gap_nothing_is_marked_when_the_stamped_system_sits_before_a_long_conversation():
    res = run(stamped_long)[1:]
    assert len(res) == 2                                        # non-empty: calls 2 and 3 ran
    for body, why in res:
        assert why == {"hoist": "head_changed", "delta": "delta_over_half"}, (
            "the gap looks closed: delete this test and the xfail marker below (see the module doc)")
        assert cp.count_breakpoints(body) == 0


def test_the_over_half_limit_is_the_only_thing_standing_in_the_way(monkeypatch):
    monkeypatch.setattr(cp, "DELTA_LIMIT", 1.0)                    # lift ONLY this constant
    body, why = run(stamped_long)[1]
    assert why == {"hoist": "head_changed", "delta": "ok"}, (
        "the cause moved: if the gap is closed another way, delete this test (see the module doc)")
    assert cp.count_breakpoints(body) == 1
    assert body["tools"][-1].get("cache_control") == cp.CACHE_CONTROL    # the stable tools block
    assert "cache_control" not in repr(body["system"])                  # not the stamped system
    assert "cache_control" not in repr(body["messages"])


@pytest.mark.xfail(strict=False, raises=AssertionError,       # only the wanted-behaviour assert may fail
                   reason="open finding: delta stands down at delta_over_half "
                   "although the stable run is a cacheable leading block; see the feasibility doc")
def test_wanted_default_a_stable_tools_block_is_marked_whatever_share_changed():
    body, _why = run(stamped_long)[1]
    assert body["tools"][-1].get("cache_control") == cp.CACHE_CONTROL
    assert "cache_control" not in repr(body["system"])      # marking the stamp is not the fix
