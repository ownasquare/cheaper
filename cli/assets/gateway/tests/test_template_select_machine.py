"""template_select: the selection state machine, one test per transition."""

import pytest
import task_class as tc
import template_select as ts
from template_select_fixtures import CLS, cell, draw, feed, make, status, tail_registry, tmpl, trial

# ----------------------------------------------------------------------------- full -> trial


def test_a_new_cell_starts_on_full_and_needs_twenty_successes():
    s = make()
    ch = draw(s)
    assert (ch.level, ch.reason) == ("full", "warming:0/20") and ch.ticket is not None
    feed(s, "full", 19, 19)
    assert cell(s)["phase"] == "full" and draw(s).reason == "warming:19/20"
    assert all(v["status"] == "locked" for v in cell(s)["variants"].values())
    feed(s, "full", 1, 1)
    assert cell(s)["phase"] == "trial"
    assert status(s, "medium") == "candidate" and status(s, "short") == "locked"


def test_only_successes_count_toward_the_twenty():
    s = make()
    draw(s)
    feed(s, "full", 19, 69)                  # 19 successes among 69 outcomes
    assert cell(s)["phase"] == "full"
    feed(s, "full", 1, 1)
    assert cell(s)["phase"] == "trial"


def test_the_threshold_is_the_policys_not_a_literal_twenty():
    s = make(ts.Policy(eligible_after=3))
    draw(s)
    feed(s, "full", 2, 2)
    assert cell(s)["phase"] == "full"
    feed(s, "full", 1, 1)
    assert cell(s)["phase"] == "trial"


# ----------------------------------------------------------------------------- serving in a trial


def test_a_trial_cell_routes_by_its_arm_slice():
    s = trial(make())
    s.arm.u = 0.05
    ch = draw(s)
    assert (ch.level, ch.reason) == ("full", "holdout")
    s.arm.u = 0.15
    ch = draw(s)
    assert (ch.level, ch.reason) == ("medium", "explore") and ch.variant.level == "medium"
    assert ch.ticket.level == "medium"
    s.arm.u = 0.5
    ch = draw(s)
    assert (ch.level, ch.reason) == ("full", "no_adopted")


def test_the_real_arm_splits_traffic_by_the_policys_shares_and_is_deterministic():
    s = trial(ts.Selector(tail_registry()))
    reasons = [s.choose(tmpl(s), CLS, f"key{i}").reason for i in range(4000)]
    holdout, explore = reasons.count("holdout") / 4000, reasons.count("explore") / 4000
    assert 0.075 < holdout < 0.125 and 0.17 < explore < 0.23
    assert [s.choose(tmpl(s), CLS, f"key{i}").reason for i in range(50)] == reasons[:50]


# ----------------------------------------------------------------------------- candidate -> adopted


def test_a_rung_is_adopted_only_on_enough_evidence_and_the_next_rung_unlocks():
    s = trial(make())
    feed(s, "medium", 51, 51)                # Wilson lower bound 0.9496 < 1.0 - 0.05
    assert status(s, "medium") == "candidate" and status(s, "short") == "locked"
    feed(s, "medium", 1, 1)                  # 52 of 52: 0.9505 >= 0.95
    assert status(s, "medium") == "adopted" and status(s, "short") == "candidate"
    s.arm.u = 0.5
    ch = draw(s)
    assert (ch.level, ch.reason) == ("medium", "adopted")
    s.arm.u = 0.15
    ch = draw(s)
    assert (ch.level, ch.reason) == ("short", "explore")     # the next rung is explored


def test_adoption_has_a_sample_floor_even_on_point_estimates():
    s = trial(make(ts.Policy(adopt_z=0.0)))
    feed(s, "medium", 19, 19)
    assert status(s, "medium") == "candidate"
    feed(s, "medium", 1, 1)                  # the 20th observation, exactly the floor
    assert status(s, "medium") == "adopted"


def test_the_spec_literal_policy_adopts_on_the_first_success():
    s = trial(make(ts.Policy.spec_literal()))
    feed(s, "medium", 1, 1)
    assert status(s, "medium") == "adopted"


def test_the_shortest_adopted_rung_is_served():
    s = trial(make())
    feed(s, "medium", 52, 52)
    feed(s, "short", 52, 52)
    assert status(s, "medium") == status(s, "short") == "adopted"
    ch = draw(s)
    assert (ch.level, ch.reason) == ("short", "adopted")


def test_rungs_are_tried_one_at_a_time():
    s = trial(make())
    seen = []
    for lv, ok, n in (("medium", 30, 30), ("medium", 22, 22), ("short", 52, 52)):
        feed(s, lv, ok, n)
        seen.append([v["status"] for v in cell(s)["variants"].values()])
    assert all(row.count("candidate") <= 1 for row in seen)
    assert seen[0] == ["candidate", "locked"] and seen[1] == ["adopted", "candidate"]
    assert seen[2] == ["adopted", "adopted"]


def test_a_registry_with_one_rung_tries_that_rung_first():
    s = make(levels=("short",))
    draw(s)
    feed(s, "full", 20, 20)
    assert list(cell(s)["variants"]) == ["short"] and status(s, "short") == "candidate"


# ----------------------------------------------------------------------------- retirement


def test_a_drop_of_exactly_the_tolerance_is_kept_and_more_than_it_is_retired():
    s = trial(make())
    feed(s, "medium", 19, 20)                # 95.0% vs 100.0%: a drop of exactly 5 points
    assert status(s, "medium") == "candidate"
    feed(s, "medium", 0, 1)                  # 19 of 21 = 90.5%
    assert status(s, "medium") == "retired"


def test_retirement_waits_for_retire_min_n_observations_by_default():
    s = trial(make())
    feed(s, "medium", 0, 4)
    assert status(s, "medium") == "candidate"
    feed(s, "medium", 0, 1)
    assert status(s, "medium") == "retired"


def test_under_the_spec_literal_policy_one_failure_retires_at_once():
    s = trial(make(ts.Policy.spec_literal()))
    feed(s, "medium", 0, 1)
    assert status(s, "medium") == "retired"


def test_retirement_is_sticky_and_locks_the_deeper_rung():
    s = trial(make())
    feed(s, "medium", 0, 5)
    assert status(s, "medium") == "retired" and status(s, "short") == "locked"
    feed(s, "medium", 200, 200)              # a later run of successes does not bring it back
    assert status(s, "medium") == "retired"
    for u in (0.05, 0.15, 0.5):
        s.arm.u = u
        assert draw(s).level == "full"
    assert cell(s)["variants"]["short"]["uses"] == 0


def test_an_adopted_rung_that_degrades_is_retired_and_traffic_falls_back_to_full():
    s = trial(make())
    feed(s, "medium", 52, 52)
    assert status(s, "medium") == "adopted"
    feed(s, "medium", 0, 6)                  # 52 of 58 = 89.7%
    assert status(s, "medium") == "retired" and status(s, "short") == "locked"
    s.arm.u = 0.5
    assert draw(s).level == "full"


def test_a_full_outcome_can_retire_a_rung_too():
    s = make()
    draw(s)
    feed(s, "full", 90, 100)                 # a 90% baseline
    feed(s, "medium", 18, 20)                # 90%: equal, kept
    assert status(s, "medium") == "candidate"
    feed(s, "full", 100, 100)                # full 190 of 200 = 95%: medium is 5 points off, kept
    assert status(s, "medium") == "candidate"
    feed(s, "full", 50, 50)                  # full 240 of 250 = 96%: medium is 6 points off
    assert status(s, "medium") == "retired"


# ----------------------------------------------------------------------------- the user, classes, drafts


def test_forced_full_serves_full_without_a_ticket_or_a_cell():
    s = make()
    ch = draw(s, forced=True)
    assert (ch.level, ch.reason, ch.ticket) == ("full", "forced_full", None)
    assert s.report()["cells"] == []
    assert s.record_outcome(ch.ticket, True) is False


def test_a_cell_can_be_forced_to_full_and_released():
    s = trial(make())
    s.arm.u = 0.5
    feed(s, "medium", 52, 52)
    assert draw(s).level == "medium"
    assert s.set_force_full(tmpl(s).id, CLS, True) is True
    ch = draw(s)
    assert (ch.level, ch.reason) == ("full", "cell_forced_full")
    s.set_force_full(tmpl(s).id, CLS, False)
    assert draw(s).level == "medium"
    assert s.set_force_full("no-such-template", CLS) is False


@pytest.mark.parametrize("cls", [tc.CODE_FIX, tc.CODE_GEN, tc.DEFAULT, "something-else"])
def test_critical_default_and_unknown_classes_are_never_shortened_and_get_no_cell(cls):
    s = make()
    ch = draw(s, cls=cls)
    assert (ch.level, ch.reason, ch.ticket) == ("full", "class_not_eligible", None)
    assert s.report()["cells"] == []


def test_a_policy_can_never_make_a_critical_class_eligible():
    p = ts.Policy(eligible_classes=("code_fix", "explain", "code_gen", "default", "review"))
    assert p.eligible_classes == ("explain", "review")


def test_a_draft_variant_is_never_served_and_a_template_without_approved_rungs_is_a_noop():
    t = ts.Template("x", "tail", full_fmt="aaaa", variants={"short": ts.Variant("short", "a", "")})
    assert t.ladder() == ()
    s = make()
    ch = s.choose(t, CLS, "k")
    assert (ch.level, ch.reason) == ("full", "no_variants")
    assert s.report()["cells"] == []
