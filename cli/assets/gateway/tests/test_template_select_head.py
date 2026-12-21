"""template_select: head slots are pinned per session, because a head change rewrites the cache.

A head variant is chosen once, at a conversation's first call, and frozen. These tests drive the
selector directly; the request-level behaviour is in test_template_select_apply.py.
"""

import task_class as tc
from template_select_fixtures import CLS, hadopt, hdraw, head_selector, hfeed, status


def test_a_head_slot_without_a_session_is_never_changed():
    s = head_selector()
    ch = s.choose(s.head_t, CLS, "k", session="", conversation_start=True)
    assert (ch.level, ch.reason, ch.ticket) == ("full", "no_session", None)


def test_a_session_first_seen_mid_conversation_is_pinned_to_full_for_good():
    s = head_selector()
    hadopt(s)
    first = hdraw(s, "late", start=False)
    assert (first.level, first.reason) == ("full", "mid_conversation") and first.ticket is None
    again = hdraw(s, "late", start=True)               # even if a later call looks like a start
    assert (again.level, again.reason) == ("full", "pinned_full")


def test_a_head_variant_is_chosen_at_the_conversation_start_and_frozen_for_the_session():
    s = head_selector()
    hadopt(s)
    s.arm.u = 0.5
    first = hdraw(s, "s1", start=True)
    assert (first.level, first.reason) == ("medium", "adopted") and first.ticket.level == "medium"
    s.arm.u = 0.05                                      # the arm would now say holdout
    for _ in range(3):
        nxt = hdraw(s, "s1", start=False)
        assert (nxt.level, nxt.reason) == ("medium", "pinned")


def test_a_pin_chosen_as_full_by_the_arm_is_a_ticketed_control():
    s = head_selector()
    hadopt(s)
    s.arm.u = 0.05
    first = hdraw(s, "ctl", start=True)
    assert (first.level, first.reason) == ("full", "holdout") and first.ticket.level == "full"
    nxt = hdraw(s, "ctl", start=False)
    assert (nxt.level, nxt.reason) == ("full", "pinned") and nxt.ticket.level == "full"


def test_a_later_critical_turn_keeps_the_pinned_head_because_a_flip_would_cost_more_than_it_saves():
    s = head_selector()
    hadopt(s)
    assert hdraw(s, "s1").level == "medium"
    crit = s.choose(s.head_t, tc.CODE_FIX, "s1", session="s1", conversation_start=False)
    assert (crit.level, crit.reason) == ("medium", "pinned")
    assert hdraw(s, "s1", start=False).level == "medium"


def test_a_critical_first_turn_is_never_pinned_to_a_shorter_head():
    s = head_selector()
    hadopt(s)
    ch = hdraw(s, "c1", cls=tc.CODE_FIX)
    assert (ch.level, ch.reason, ch.ticket) == ("full", "class_not_eligible", None)
    assert ("c1", s.head_t.id) not in s._pins
    late = hdraw(s, "c1", start=False)                          # an eligible turn later: not a start
    assert (late.level, late.reason) == ("full", "mid_conversation")


def test_a_retired_pinned_rung_swaps_to_full_at_once_and_says_so():
    s = head_selector()
    hadopt(s)
    hdraw(s, "s1")
    hfeed(s, "medium", 0, 6)
    assert status(s, "medium", t=s.head_t) == "retired"
    ch = hdraw(s, "s1", start=False)
    assert (ch.level, ch.reason, ch.switch) == ("full", "pin_retired", True)
    nxt = hdraw(s, "s1", start=False)
    assert (nxt.level, nxt.reason, nxt.switch) == ("full", "pinned", False)


def test_a_retired_pin_waits_while_thinking_blocks_are_in_the_history():
    s = head_selector()
    hadopt(s)
    hdraw(s, "s1")
    hfeed(s, "medium", 0, 6)
    ch = hdraw(s, "s1", start=False, has_thinking=True)
    assert (ch.level, ch.reason, ch.switch) == ("medium", "pin_kept_thinking", False)
    assert hdraw(s, "s1", start=False, has_thinking=False).reason == "pin_retired"


def test_a_cell_forced_to_full_releases_pinned_sessions_the_same_way():
    s = head_selector()
    hadopt(s)
    hdraw(s, "s1")
    s.set_force_full(s.head_t.id, CLS, True)
    assert hdraw(s, "s1", start=False).reason == "pin_retired"


def test_shadow_never_pins_never_serves_and_reports_what_it_would_have_done():
    s = head_selector()
    hadopt(s)
    ch = hdraw(s, "s1", shadow=True)
    assert (ch.level, ch.would) == ("full", "medium") and ch.ticket.level == "full"
    assert ("s1", s.head_t.id) not in s._pins
    assert hdraw(s, "s1", start=True).level == "medium"      # the real choice is still free to pin


def test_shadow_on_a_pinned_session_reports_the_pinned_level_as_what_would_be_served():
    s = head_selector()
    hadopt(s)
    hdraw(s, "s1")
    ch = hdraw(s, "s1", start=False, shadow=True)
    assert (ch.level, ch.would, ch.reason) == ("full", "medium", "pinned")


def test_pins_are_bounded_and_an_evicted_session_is_treated_as_new():
    s = head_selector()
    s._max_pins = 3
    hadopt(s)
    for i in range(5):
        hdraw(s, f"sess{i}")
    assert len(s._pins) == 3
    assert hdraw(s, "sess0", start=False).reason == "mid_conversation"    # evicted: not a start
