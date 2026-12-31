"""The scorecard's decision rule and waiting budget (spec 002, T051). The rule is described in docs/scorecard/decision-rule.md."""

import builtins
import copy
from datetime import date, timedelta

import pytest

import feature_verdict
import limits
import scorecard

SHIPPED = limits.load()
TODAY = date(2027, 1, 15)
LIGHT = ("light_wait_ms", "light_cpu_ms", "light_mem_mb")
COST = ("f_cpu_ms", "f_mem_kept_mb", "f_mem_growth_mb_per_1k")


def acting(*ids):
    """The shipped limits with these ones no longer `proposed`."""
    out = copy.deepcopy(SHIPPED)
    for i in ids:
        out["limits"][i]["status"] = "design"
    return out


def changed_limit(limit_id, **fields):
    out = copy.deepcopy(SHIPPED)
    out["limits"][limit_id].update(fields)
    return out


def without(limit_id):
    out = copy.deepcopy(SHIPPED)
    del out["limits"][limit_id]
    return out


ALL = acting(*COST, *LIGHT)

VALUES = {
    1: {"missing_input": None, "every_shape": False, "by_own_code": False},
    2: {"refused": 0, "changed": 0},
    4: {"p95_ms": 10, "mean_ms": 4},
    5: {"mean_ms": 2},
    6: {"kept_mb": 0.5, "growth_mb_per_1k": 0.1},
    7: {"has_store": False},
    8: {"has_process": False},
    12: {"share_lo": 0.02, "share_hi": 0.03, "tokens_counted": True, "usd_basis": "billed", "eligible_calls": 400,
         "eligible_chats": 25, "ok_calls": 400, "days": 5, "active_days": 4, "family_share_hi": None,
         "same_text_as": None, "read_by": None},
}


def make(**top):
    """A row that is decided `keep`. A test changes one thing."""
    dims = [{"id": i, "state": "pass", "value": copy.deepcopy(VALUES.get(i, {})), "basis": "lab",
             "correctable": None, "how": None, "judged_by": None} for i in range(1, 13)]
    row = {"feature": "f1", "name": "F1", "kind": "saver", "evidence_step": "tried", "dimensions": dims,
           "missing_from": None, "repair": {"tried": False, "dimension": None, "module_sha": None},
           "locked": False, "stale": False}
    row.update(top)
    return row


def dim(row, i):
    return row["dimensions"][i - 1]


def put(row, i, state=None, **value):
    if state:
        dim(row, i)["state"] = state
    dim(row, i)["value"].update(value)
    return row


def run(row, table=SHIPPED, today=TODAY):
    return scorecard.decide(row, table, today)


# ---- small edits used by the pair table
def never_acts(r):
    return put(r, 1, "fail", every_shape=True)


def needs_input(r):
    return put(r, 1, "fail", missing_input="a session id")


def unsafe(r):
    return put(r, 2, "fail")


def bad_answers(r):
    return put(r, 3, "fail")


def slow(r):
    return put(r, 4, "fail", p95_ms=150)


def negligible(r):
    return put(r, 12, share_lo=0.0001, share_hi=0.0005)


def copy_of_kept(r):
    return put(r, 12, same_text_as="other")


def no_repair_left(r):
    r["dimensions"][6].update(state="fail", correctable="no", how="the file is the saving", judged_by="reviewer")
    return r


def apply(*edits):
    row = make()
    for edit in edits:
        row = edit(row)
    return row


def test_a_complete_row_is_kept():
    got = run(make())
    assert (got["decision"], got["rule"], got["missing"], got["hold_until"], got["locked"]) == \
        ("keep", 8, [], None, False)
    assert set(got) == {"decision", "rule", "reason", "missing", "hold_until", "locked"}


# ------------------------------------------------------------------------------------------------ each rule
@pytest.mark.parametrize("edits, decision, rule", [
    ((no_repair_left,), "remove", 1),
    ((never_acts,), "remove", 2),
    ((negligible,), "remove", 3),
    ((unsafe,), "fix", 4),
    ((needs_input,), "fix", 5),
    ((bad_answers,), "fix", 6),
    ((slow,), "fix", 7),
    ((), "keep", 8),
    ((lambda r: put(r, 3, "not_measured"),), "hold", 9),
])
def test_each_rule(edits, decision, rule):
    got = run(apply(*edits))
    assert (got["decision"], got["rule"]) == (decision, rule), got["reason"]
    assert got["reason"]


# Every pair of rules that one row can meet. Pairs that cannot meet are listed in docs/scorecard/decision-rule.md:
# 2 with 5 (a missing input is there or it is not), and 8 with 1, 2, 4, 5, 6, 7 (8 needs rows 1 to 11 passed).
@pytest.mark.parametrize("edits, rule", [
    ((no_repair_left, never_acts), 1),
    ((no_repair_left, negligible), 1),
    ((no_repair_left, unsafe), 1),
    ((no_repair_left, needs_input), 1),
    ((no_repair_left, bad_answers), 1),
    ((no_repair_left, slow), 1),
    ((never_acts, negligible), 2),
    ((never_acts, unsafe), 2),
    ((never_acts, bad_answers), 2),
    ((never_acts, slow), 2),
    ((negligible, unsafe), 3),
    ((negligible, needs_input), 3),
    ((negligible, bad_answers), 3),
    ((negligible, slow), 3),
    ((copy_of_kept,), 3),  # with 8: a large saving does not save a copy
    ((unsafe, needs_input), 4),
    ((unsafe, bad_answers), 4),
    ((unsafe, slow), 4),
    ((needs_input, bad_answers), 5),
    ((needs_input, slow), 5),
    ((bad_answers, slow), 6),
])
def test_pairs_first_match_wins(edits, rule):
    assert run(apply(*edits))["rule"] == rule


# ------------------------------------------------------------------------------------------------ rule 1
def repaired(dimension, *edits):
    row = apply(*edits)
    row["repair"] = {"tried": True, "dimension": dimension, "module_sha": "abcd1234"}
    return row


def test_a_second_failure_after_a_repair():
    assert run(repaired(4, slow))["rule"] == 1
    assert run(repaired(2, unsafe))["rule"] == 1


def test_a_repair_of_another_dimension_is_not_a_second_failure():
    assert run(repaired(5, slow))["rule"] == 7


def test_a_repair_not_yet_tried_is_not_a_second_failure():
    row = repaired(4, slow)
    row["repair"]["tried"] = False
    assert run(row)["rule"] == 7


def test_a_repair_over_a_proposed_limit_is_not_a_failure():
    row = repaired(5, lambda r: put(r, 5, "fail", mean_ms=50))
    assert run(row)["rule"] == 8


@pytest.mark.parametrize("lack", ["how", "judged_by"])
def test_not_correctable_needs_a_reason_and_a_judge(lack):
    row = apply(no_repair_left)
    dim(row, 7)[lack] = ""
    assert run(row)["rule"] == 7


def test_not_correctable_on_a_dimension_that_passes_says_nothing():
    row = make()
    dim(row, 7).update(correctable="no", how="x", judged_by="y")
    assert run(row)["rule"] == 8


# ------------------------------------------------------------------------------------------------ rules 2 and 5
def test_cannot_act_in_every_shape_or_by_its_own_code():
    assert run(put(make(), 1, "fail", every_shape=True))["rule"] == 2
    assert run(put(make(), 1, "fail", by_own_code=True))["rule"] == 2


def test_never_acted_but_not_shown_in_every_shape_waits():
    got = run(put(make(), 1, "fail"))
    assert (got["decision"], got["rule"]) == ("hold", 9)
    assert any("never acted" in m for m in got["missing"])


def test_a_missing_input_is_not_cannot_act():
    assert run(put(make(), 1, "fail", every_shape=True, missing_input="a session id"))["rule"] == 5


# ------------------------------------------------------------------------------------------------ rule 3
def test_watching_is_enough_to_end_a_feature():
    assert run(apply(negligible, lambda r: dict(r, evidence_step="watched")))["rule"] == 3


def test_a_lab_only_row_is_not_ended_on_a_share_of_spend():
    assert run(apply(negligible, lambda r: dict(r, evidence_step="none")))["rule"] == 9
    row = put(make(evidence_step="none"), 12, family_share_hi=0.0005)
    assert run(row)["rule"] == 9


@pytest.mark.parametrize("key, least", [("eligible_calls", 300), ("eligible_chats", 20), ("ok_calls", 300),
                                        ("days", 3), ("active_days", 3)])
def test_each_sample_size_of_the_verdict_policy(key, least):
    low = put(apply(negligible), 12, **{key: least - 1})
    assert run(low)["rule"] == 9
    assert run(put(apply(negligible), 12, **{key: least}))["rule"] == 3
    assert run(put(make(), 12, **{key: least - 1}))["decision"] == "hold"  # nor kept
    family = put(make(), 12, family_share_hi=0.0005, **{key: least - 1})
    assert run(family)["rule"] == 9


def test_adds_under_the_threshold_to_its_family():
    assert run(put(make(), 12, family_share_hi=0.0005))["rule"] == 3
    assert run(put(make(), 12, family_share_hi=0.001))["rule"] == 8


def test_the_lab_alone_may_end_a_copy_of_a_kept_feature():
    assert run(put(make(evidence_step="none"), 12, "not_measured", same_text_as="other"))["rule"] == 3
    assert run(put(make(), 12, same_text_as="f1"))["rule"] == 8  # itself is not another feature


def test_the_generous_bound_decides_removal_and_the_careful_one_keeps():
    assert run(put(make(), 12, share_lo=0.0001, share_hi=0.001))["rule"] == 9
    straddling = run(put(make(), 12, share_lo=0.0005, share_hi=0.002))
    assert (straddling["decision"], straddling["rule"]) == ("hold", 9)


def test_an_environment_override_of_the_policy_changes_nothing(monkeypatch):
    monkeypatch.setenv("CHEAPER_ATTR_POLICY_MIN_ELIG", "1")
    assert run(put(apply(negligible), 12, eligible_calls=5))["rule"] == 9


# ------------------------------------------------------------------------------------------------ what fails
@pytest.mark.parametrize("dimension, key, limit_id, over, at_fails", [
    (4, "p95_ms", "f_wait_p95_ms", 100.1, True),
    (5, "mean_ms", "f_cpu_ms", 20.1, False),
    (6, "kept_mb", "f_mem_kept_mb", 10.1, False),
    (6, "growth_mb_per_1k", "f_mem_growth_mb_per_1k", 0.51, False),
])
def test_figure_limits_and_their_boundaries(dimension, key, limit_id, over, at_fails):
    table = acting(*COST)
    hard = table["limits"][limit_id]["hard"]
    assert run(put(make(), dimension, **{key: over}), table)["rule"] == 7
    at = run(put(make(), dimension, **{key: hard}), table)
    assert at["rule"] == (7 if at_fails else 8), at["reason"]


def test_a_reported_fail_under_the_limit_is_judged_again():
    assert run(put(make(), 4, "fail", p95_ms=50))["rule"] == 8


def test_a_proposed_limit_never_fails_a_row():
    row = put(put(make(), 5, "fail", mean_ms=500), 6, "fail", kept_mb=500, growth_mb_per_1k=50)
    got = run(row)
    assert (got["decision"], got["rule"]) == ("keep", 8)
    assert "proposed" in got["reason"] and "500 ms" in got["reason"]


def test_a_limit_that_is_absent_cannot_judge_and_cannot_keep():
    got = run(make(), without("f_wait_p95_ms"))
    assert (got["decision"], got["rule"]) == ("hold", 9)
    assert any("dimension 4" in m for m in got["missing"])


def test_a_figure_that_is_absent_is_not_measured():
    row = make()
    del dim(row, 4)["value"]["p95_ms"]
    assert any("dimension 4" in m for m in run(row)["missing"])


@pytest.mark.parametrize("dimension", [7, 8, 9, 10, 11])
def test_rules_without_a_figure(dimension):
    assert run(put(make(), dimension, "fail"))["rule"] == 7


@pytest.mark.parametrize("dimension", range(1, 12))
def test_not_measured_never_fails_and_stops_keep(dimension):
    got = run(put(make(), dimension, "not_measured"))
    assert (got["decision"], got["rule"]) == ("hold", 9)
    assert any("dimension %d " % dimension in m for m in got["missing"])


@pytest.mark.parametrize("dimension", range(1, 12))
def test_not_applicable_counts_as_passed(dimension):
    assert run(put(make(), dimension, "not_applicable"))["decision"] == "keep"


def test_savings_cannot_be_declared_not_applicable():
    assert run(put(make(), 12, "not_applicable"))["decision"] == "hold"


def test_a_row_without_dimensions_is_held_and_nothing_raises():
    got = run({"feature": "f1"})
    assert (got["decision"], got["rule"], got["locked"]) == ("hold", 9, False)
    assert len(got["missing"]) >= 11


# ------------------------------------------------------------------------------------------------ rule 8
def test_compared_is_named():
    got = run(make(evidence_step="compared"))
    assert got["decision"] == "keep" and "compared" in got["reason"]
    assert "tried" in run(make())["reason"]


@pytest.mark.parametrize("kind, feature, step", [
    *[(kind, feature, step) for kind, feature in [("saver", "f1"), ("observer", "f1"), ("saver", "plugin_savings_line"),
                                                  ("saver", "cheaper")] for step in ("none", "nonsense")],
    ("saver", "f1", "watched"), ("saver", "cheaper", "watched"),
])
def test_a_lab_only_row_or_a_watched_saver_is_never_kept(kind, feature, step):
    row = put(make(kind=kind, feature=feature, evidence_step=step), 12, read_by=["a decision"])
    if feature == "cheaper":
        put(row, 5, idle_pct=0, busy_pct=0)
        put(row, 6, total_mb=1)
    got = run(row)
    assert (got["decision"], got["rule"]) == ("hold", 9), got["reason"]


@pytest.mark.parametrize("edit", [
    lambda r: put(r, 12, tokens_counted=False),
    lambda r: put(r, 12, usd_basis=None),
    lambda r: put(r, 12, share_lo=None),
    lambda r: put(r, 12, share_lo=0.02, share_hi=0.01),
    lambda r: put(r, 12, "fail"),
    lambda r: put(r, 12, "not_measured"),
    lambda r: dict(r, stale=True),
])
def test_what_else_stops_keep(edit):
    assert run(edit(make()))["decision"] == "hold"


def mid(**top):
    """Saves between 0.1% and 1% of spend."""
    return put(make(**top), 12, share_lo=0.001, share_hi=0.005)


def test_between_the_two_shares_a_light_feature_is_kept():
    assert run(mid(), ALL)["rule"] == 8


@pytest.mark.parametrize("dimension, key, heavy", [(4, "p95_ms", 20), (5, "mean_ms", 5), (6, "kept_mb", 1)])
def test_light_is_strictly_under(dimension, key, heavy):
    assert run(put(mid(), dimension, **{key: heavy}), ALL)["rule"] == 7
    assert run(put(mid(), dimension, **{key: heavy - 0.1}), ALL)["rule"] == 8


@pytest.mark.parametrize("dimension, key", [(7, "has_store"), (8, "has_process")])
def test_a_store_or_a_process_is_not_light_without_any_figure(dimension, key):
    assert run(put(mid(), dimension, **{key: True}))["rule"] == 7
    assert run(put(mid(), dimension, **{key: None}))["rule"] == 9


def test_not_light_by_a_proposed_limit_is_kept_with_a_warning():
    got = run(put(mid(), 4, p95_ms=30))
    assert got["decision"] == "keep"
    assert "not light" in got["reason"] and "proposed" in got["reason"]


def test_one_per_cent_is_enough_without_being_light():
    row = put(put(make(), 12, share_lo=0.01), 4, p95_ms=30)
    assert run(row, ALL)["rule"] == 8


def test_light_of_says_what_build_writes_into_the_row():
    assert scorecard.light_of(make(), ALL) == (True, False)
    assert scorecard.light_of(put(make(), 4, p95_ms=30), ALL) == (False, True)
    assert scorecard.light_of(put(make(), 4, p95_ms=30), SHIPPED) == (False, False)
    assert scorecard.light_of(put(make(), 5, "not_measured"), ALL) == (None, False)


# ------------------------------------------------------------------------------------------------ hold and time
def held(missing_from, **top):
    return put(make(missing_from=missing_from, **top), 3, "not_measured")


def test_a_hold_ends_thirty_days_after_the_evidence_could_be_collected():
    got = run(held("2026-12-16"))
    assert (got["decision"], got["hold_until"]) == ("hold", "2027-01-15")  # today is the last day
    after = run(held("2026-12-16"), today=TODAY + timedelta(days=1))
    assert (after["decision"], after["rule"], after["hold_until"]) == ("remove", "hold_ended", None)


@pytest.mark.parametrize("missing_from", [None, "", "soon", 20261216])
def test_time_that_does_not_run(missing_from):
    got = run(held(missing_from), today=TODAY + timedelta(days=90))
    assert (got["decision"], got["rule"], got["hold_until"]) == ("hold", 9, None)
    assert "does not run" in got["reason"]


def test_dates_may_be_dates_or_text():
    assert run(held(date(2026, 12, 16)), today="2027-01-16")["rule"] == "hold_ended"
    with pytest.raises(ValueError):
        run(make(), today=None)


# ------------------------------------------------------------------------------------------------ observers
def observer(read_by=("a kept feature",), **top):
    row = make(kind="observer", **top)
    return put(row, 12, "not_applicable", read_by=None if read_by is None else list(read_by), share_lo=None,
               share_hi=None)


def test_an_observer_nobody_reads_goes():
    got = run(observer(read_by=()))
    assert (got["decision"], got["rule"]) == ("remove", "observer")


def test_a_read_and_light_observer_with_real_evidence_is_kept():
    assert run(observer())["rule"] == 8


def test_a_read_and_light_observer_from_the_lab_waits_without_an_end():
    got = run(observer(evidence_step="none", missing_from="2026-01-01"))
    assert (got["decision"], got["rule"], got["hold_until"]) == ("hold", 9, None)


@pytest.mark.parametrize("step", ["watched", "tried", "compared"])
def test_watching_is_enough_to_keep_a_row_that_removes_no_text(step):
    savings_line = put(make(feature="plugin_savings_line", evidence_step=step), 12, "not_applicable", share_lo=None,
                       share_hi=None)
    for row in (observer(evidence_step=step), savings_line):
        got = run(row)
        assert (got["decision"], got["rule"], got["missing"]) == ("keep", 8, []), got["reason"]
        assert step in got["reason"]


def test_a_watched_observer_still_needs_its_reader_and_its_lightness():
    assert run(observer(read_by=None, evidence_step="watched"))["decision"] == "hold"
    assert run(put(observer(evidence_step="watched"), 7, has_store=None))["decision"] == "hold"


def test_the_hold_of_a_lab_only_observer_asks_for_watching():
    got = run(observer(evidence_step="none"))
    assert got["missing"] == ["real use, evidence step watched or higher"]
    assert "does not run" in got["reason"]


def test_an_observer_that_is_not_light():
    assert run(put(observer(), 7, has_store=True))["rule"] == "observer"
    assert run(put(observer(), 4, p95_ms=30), ALL)["rule"] == "observer"
    proposed = run(put(observer(), 4, p95_ms=30))
    assert proposed["decision"] == "keep" and "proposed" in proposed["reason"]


def test_an_observer_whose_readers_are_not_known_waits():
    got = run(observer(read_by=None))
    assert got["rule"] == 9 and any("reads" in m for m in got["missing"])


def test_an_observer_is_not_judged_on_savings_and_follows_the_other_rules():
    assert run(put(observer(), 12, share_hi=0.0001, same_text_as="other"))["rule"] == 8
    assert run(unsafe(observer()))["rule"] == 4
    assert run(unsafe(observer(read_by=())))["rule"] == "observer"
    assert run(never_acts(observer(read_by=())))["rule"] == 2


# ------------------------------------------------------------------------------------------------ the extra rows
def test_the_extra_rows_are_the_contracts():
    assert [r.feature for r in scorecard.EXTRA_ROWS] == [
        "model_router", "plugin_routing_advice", "plugin_savings_line", "plugin_reminders", "plugin_compact_guide",
        "plugin_limit_tool_calls", "plugin_limit_tool_output", "plugin_limit_session_tokens", "cheaper"]
    assert all(r.name and r.kind in ("saver", "observer") and r.family for r in scorecard.EXTRA_ROWS)


def test_only_the_savings_line_skips_savings():
    row = put(make(feature="plugin_savings_line"), 12, "not_applicable", share_lo=None, share_hi=None,
              same_text_as="other")
    assert run(row)["rule"] == 8
    lab = run(dict(row, evidence_step="none", missing_from="2026-01-01"))
    assert (lab["decision"], lab["hold_until"]) == ("hold", None)
    other = put(make(feature="plugin_reminders"), 12, "not_applicable", share_lo=None, share_hi=None)
    assert run(other)["decision"] == "hold"


def product(**top):
    row = make(feature="cheaper", **top)
    put(row, 4, p95_ms=150)
    put(row, 5, idle_pct=0.5, busy_pct=5)
    put(row, 6, total_mb=200, growth_mb_per_1k=0.5)
    return row


def test_the_product_row_is_judged_on_the_product_limits():
    assert run(product())["rule"] == 8  # 150 ms fails a feature, not the product
    assert run(put(product(), 4, p95_ms=200))["rule"] == 8
    assert run(put(product(), 4, p95_ms=201))["rule"] == 7
    assert run(put(product(), 6, total_mb=900), acting("mem_total_mb"))["rule"] == 7


def test_the_product_row_has_no_test_of_lightness():
    row = put(put(product(), 12, share_lo=0.001), 7, has_store=True)
    assert run(row)["rule"] == 8


@pytest.mark.parametrize("edit, rule", [
    (lambda r: put(r, 4, p95_ms=300) or r, 7),
    (never_acts, 9),
    (negligible, 9),
    (copy_of_kept, 8),  # no copy rule for the whole product
    (lambda r: dict(put(r, 3, "not_measured"), missing_from="2026-01-01"), 9),
])
def test_the_product_row_is_never_a_removal_candidate(edit, rule):
    row = edit(product())
    row["repair"] = {"tried": True, "dimension": 4, "module_sha": "abcd1234"}
    got = run(row)
    assert got["decision"] != "remove"
    assert got["rule"] == rule, got["reason"]


# ------------------------------------------------------------------------------------------------ the lock
@pytest.mark.parametrize("edits, rule", [((no_repair_left, unsafe), 1), ((unsafe, never_acts), 2),
                                         ((unsafe, negligible), 3), ((unsafe,), 4)])
def test_a_safety_failure_locks_whatever_the_rule(edits, rule):
    row = apply(*edits)
    got = run(row)
    assert (got["rule"], got["locked"]) == (rule, True)
    assert scorecard.is_locked(row) is True
    assert scorecard.lock_reason(row)


@pytest.mark.parametrize("value", [{"refused": 1}, {"changed": 2}, {"restart": {"refused": 0, "changed": 1}}])
def test_any_refusal_or_change_is_a_safety_failure_whatever_the_state_says(value):
    row = put(make(), 2, **value)
    assert run(row)["locked"] is True and run(row)["rule"] == 4


def test_locked_until_it_passes():
    assert scorecard.is_locked(put(make(locked=True), 2, "not_measured")) is True
    assert scorecard.is_locked({"feature": "f1", "locked": True}) is True
    assert scorecard.is_locked(make(locked=True)) is False
    assert scorecard.is_locked(put(make(), 2, "not_measured")) is False
    assert scorecard.is_locked(None) is False
    assert scorecard.lock_reason(make()) is None


def test_other_failures_do_not_lock():
    assert run(apply(slow))["locked"] is False


# ------------------------------------------------------------------------------------------------ publishing
def test_no_figure_from_real_use_is_written_into_a_reason():
    use = {"eligible_calls": 4321, "eligible_chats": 87, "ok_calls": 4444, "days": 63, "active_days": 59}
    rows = [put(make(), 12, share_lo=0.0234, share_hi=0.0345, **use),
            put(make(), 12, share_lo=0.000123, share_hi=0.000456, **use),
            put(make(missing_from="2026-12-16"), 12, "not_measured", share_lo=0.0007, share_hi=0.0021, **use)]
    for row in rows:
        reason = run(row)["reason"]
        for figure in ("4321", "4,321", "87", "4444", "63", "59", "2.34", "0.0234", "3.45", "0.0123", "0.0456",
                       "0.07", "0.21", "2026", "2027"):
            assert figure not in reason, reason
    timed = put(make(), 5, mean_ms=176)  # over a proposed limit, so the reason carries a warning
    dim(timed, 5)["basis"] = "real"
    warned = run(timed)["reason"]
    assert "proposed" in warned and "176" not in warned


# ------------------------------------------------------------------------------------------------ waiting budget
def kept(feature, mean_ms, share_lo):
    row = put(put(make(feature=feature), 4, mean_ms=mean_ms), 12, share_lo=share_lo, share_hi=0.5)
    return {**row, **run(row)}


def fit(rows, table=SHIPPED):
    return {r["feature"]: r["decision"] for r in scorecard.fit_budget(rows, table)}


def test_one_feature_too_many():
    rows = [kept("a", 90, 0.03), kept("b", 80, 0.02), kept("c", 50, 0.05)]
    before = copy.deepcopy(rows)
    assert [r["decision"] for r in rows] == ["keep"] * 3
    out = scorecard.fit_budget(rows, SHIPPED)
    assert [r["decision"] for r in out] == ["keep", "hold", "keep"]
    assert rows == before  # the input is not changed
    assert (out[1]["rule"], out[1]["hold_until"]) == (9, None)
    assert "200 ms" in out[1]["reason"] and "per millisecond" in out[1]["reason"]
    assert out[1]["missing"]


def test_it_goes_on_until_the_budget_fits():
    rows = [kept("a", 150, 0.03), kept("b", 150, 0.02), kept("c", 150, 0.05)]
    assert fit(rows) == {"a": "hold", "b": "hold", "c": "keep"}


def test_exactly_the_budget_fits():
    assert fit([kept("a", 120, 0.03), kept("b", 80, 0.02)]) == {"a": "keep", "b": "keep"}


@pytest.mark.parametrize("table", [changed_limit("wait_p95_ms", status="proposed"), without("wait_p95_ms"), {}])
def test_a_budget_that_does_not_act_changes_nothing(table):
    assert fit([kept("a", 190, 0.03), kept("b", 190, 0.02)], table) == {"a": "keep", "b": "keep"}


def test_only_kept_features_count():
    fixed = {**make(feature="x"), "decision": "fix", "rule": 7}
    hooks = {**kept("plugin_reminders", 500, 0.03)}
    whole = {**kept("a", 500, 0.02), "feature": "cheaper"}
    assert fit([kept("a", 150, 0.03), fixed, hooks, whole]) == \
        {"a": "keep", "x": "fix", "plugin_reminders": "keep", "cheaper": "keep"}


def test_no_waiting_is_never_taken_out_and_unknown_waiting_cannot_stay():
    free = kept("free", 0, 0.001)
    heavy = kept("heavy", 250, 0.03)
    assert fit([free, heavy]) == {"free": "keep", "heavy": "hold"}
    unknown = kept("u", 4, 0.03)
    dim(unknown, 4)["value"] = {}
    assert fit([unknown]) == {"u": "hold"}


def test_the_order_of_the_rows_does_not_matter():
    rows = [kept("b", 150, 0.03), kept("a", 150, 0.03)]
    assert fit(rows) == fit(list(reversed(rows)))
    assert sorted(fit(rows).values()) == ["hold", "keep"]


# ------------------------------------------------------------------------------------------------ purity
def test_decide_reads_nothing_changes_nothing_and_leaves_the_policy(monkeypatch):
    row = apply(slow)
    before_row, before_limits = copy.deepcopy(row), copy.deepcopy(SHIPPED)
    policy = (feature_verdict.POLICY_V, dict(feature_verdict.THRESHOLDS))

    def refuse(*_a, **_k):
        raise AssertionError("decide opened a file")

    monkeypatch.setattr(builtins, "open", refuse)
    first = run(row)
    assert run(row) == first
    scorecard.fit_budget([kept("a", 500, 0.03)], SHIPPED)
    monkeypatch.undo()
    assert row == before_row and SHIPPED == before_limits
    assert (feature_verdict.POLICY_V, feature_verdict.THRESHOLDS) == policy


def test_the_inner_table_of_the_limits_is_accepted_too():
    assert run(make(), SHIPPED["limits"])["decision"] == "keep"
