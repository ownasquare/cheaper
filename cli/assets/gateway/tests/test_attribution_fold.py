"""The fold of `call_attr` rows into per-feature counts. Known answers are counted by hand from the rows below."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import attribution_codec as codec  # noqa: E402
import attribution_fold as fold  # noqa: E402

T0 = 1_700_000_000.0          # 2023-11-14 22:13:20 UTC, tzo 0


def row(entries, *, ts=T0, status=200, us="body", harness="claude-code", model="claude-sonnet-4-5", effort="high",
        chat="aaaaaaaaaaaa", in_tok=100, out_tok=10, fallback=0, layers=None, nlayers=None):
    text, _ = codec.encode(entries)
    return {"ts": ts, "tzo": 0, "status": status, "usage_source": us, "harness": harness, "model_srv": model,
            "effort_raw": effort, "effort": effort, "chat": chat, "in_tok": in_tok, "out_tok": out_tok, "cache_read": 0, "cache_c5": 0,
            "cache_c1": 0, "fallback": fallback, "layers": text if layers is None else layers,
            "nlayers": len(entries) if nlayers is None else nlayers}


def PLUMB(reason, layer=None):
    return {"no_session": fold.PLUMBING, "nothing_to_strip": fold.WORKLOAD}.get(reason)

ROWS = [
    # call 1: hoist applied (est 800, booked), delta stood down for a plumbing reason, budget had nothing to change
    row([("hoist", "o", "A", None, 800, 0.4, "$"), ("delta", "s", "S", "no_session", None, None, None),
         ("budget", "o", "N", None, None, None, None)]),
    # call 2: hoist ran and found nothing, delta stood down again, budget silent (on but no event)
    row([("hoist", "o", "N", None, None, None, None), ("delta", "s", "S", "no_session", None, None, None),
         ("budget", "o", "M", None, None, None, None)], ts=T0 + 5, in_tok=50, out_tok=5),
    # call 3: a FAILED call: exposure counts, estimates and spend do not
    row([("hoist", "o", "A", None, 999, None, None), ("delta", "s", "O", None, 300, None, None)],
        ts=T0 + 9, status=500, in_tok=None, out_tok=None),
    # call 4: served by a fallback after the stage ran -> excluded everywhere
    row([("hoist", "o", "A", None, 5000, None, "$")], fallback=1),
    # call 5: a truncated record (the true count is 4, only 1 decoded) -> excluded everywhere
    row([("hoist", "o", "A", None, 5000, None, "$")], nlayers=4),
    # call 6: a corrupt record -> counted, never read as a quiet feature
    row([], layers="this is not a record", nlayers=1),
]


def cells():
    out = fold.fold_rows(ROWS, skip_class=PLUMB)
    return out["cells"], out["totals"]


def test_hoist_known_answers():
    cs, _ = cells()
    h = fold.feature_total(cs, "hoist")
    assert (h.seen_on, h.seen_shadow) == (3, 0)
    assert (h.A, h.N, h.A_est, h.booked_A, h.A_not_ok) == (2, 1, 1, 1, 1), \
        "the failed applied call is counted apart: it is never expected to have booked a ledger row"
    assert h.est_on["in_tok"] == 800, "the failed call's 999 is exposure only, never an estimate"
    assert h.n_ok == 2 and h.in_tok == 150 and h.out_tok == 15
    assert (h.ov_n, round(h.ov_sum, 1)) == (1, 0.4) and fold.overhead_quantile(h.ov_hist, 0.95) == 0.5
    assert (h.booked_save, h.booked_loss, h.booked_zero) == (1, 0, 0)


def test_delta_stand_downs_are_split_by_reason_class():
    cs, _ = cells()
    d = fold.feature_total(cs, "delta")
    assert (d.seen_on, d.seen_shadow) == (0, 3)
    assert (d.S_plumb, d.S_work, d.S_unclass, d.O_est) == (2, 0, 0, 1)
    assert d.skip == {"plumbing:no_session": 2}
    assert d.est_sh["in_tok"] == 0, "a failed call's would-save is not counted"


def test_an_unknown_skip_reason_can_only_block_never_count_as_nothing_to_do():
    out = fold.fold_rows(ROWS[:2])                         # no classifier at all
    d = fold.feature_total(out["cells"], "delta")
    assert (d.S_plumb, d.S_work, d.S_unclass) == (0, 0, 2)


def test_silent_and_nothing_to_do_are_different_outcomes():
    cs, _ = cells()
    b = fold.feature_total(cs, "budget")
    assert (b.seen_on, b.N, b.M, b.A) == (2, 1, 1, 0)


def test_excluded_calls_are_counted_in_the_totals_and_in_no_feature():
    cs, tot = cells()
    assert tot["calls"] == 6 and tot["considered"] == 3
    assert (tot["fallback"], tot["truncated"], tot["corrupt"]) == (1, 1, 1)
    assert fold.feature_total(cs, "hoist").seen == 3, "the three excluded calls name hoist and must not be counted"
    assert tot["first_ts"] == T0 and tot["last_ts"] == T0 + 9


def test_the_identity_holds_for_every_cell():
    cs, _ = cells()
    assert cs, "an empty fold would pass the identity vacuously"
    assert all(fold.identity_ok(c) for c in cs.values())


def test_strata_split_by_harness_model_effort_and_day():
    rows = [row([("hoist", "o", "A", None, 10, None, "$")], harness="codex", model="gpt-5", effort="low"),
            row([("hoist", "o", "N", None, None, None, None)], ts=T0 + 86400 * 2)]
    out = fold.fold_rows(rows)["cells"]
    assert len(out) == 2
    assert fold.feature_total(out, "hoist", harness="codex").A == 1
    assert fold.feature_total(out, "hoist", model="gpt-5", effort="low").seen == 1
    assert fold.feature_total(out, "hoist", day_from="2023-11-16").N == 1
    assert fold.days_with_calls(out, "hoist") == 2
    assert fold.feature_total(out, "hoist", harness="unknown").seen == 0


def test_overhead_quantile_known_answers():
    h = [0] * (len(fold.OV_BUCKETS) + 1)
    assert fold.overhead_quantile(h, 0.5) is None
    h[2] = 90          # up to 0.5 ms
    h[7] = 10          # up to 20 ms
    assert fold.overhead_quantile(h, 0.5) == 0.5 and fold.overhead_quantile(h, 0.95) == 20.0


# ---- the design critic's findings ---------------------------------------------------------------------------------
def test_booking_defect_numerator_counts_only_calls_that_could_have_booked():
    """100 applied calls, 30 of them 429 or 502 (never bookable by design), every ok call booked: nothing is missing."""
    rows = []
    for i in range(100):
        bad = i < 30
        rows.append(row([("hoist", "o", "A", None, 100, None, None if bad else "$")], ts=T0 + i,
                        status=502 if bad else 200, us="estimate" if bad else "body"))
    h = fold.feature_total(fold.fold_rows(rows)["cells"], "hoist")
    assert (h.A, h.A_not_ok, h.A_est, h.booked_A) == (100, 30, 70, 70)
    assert (h.A_est - h.booked_A) / h.A_est == 0, "the booking-gap share must be zero, not 30%"


def test_an_unmapped_action_is_counted_as_silent_and_as_unknown_never_as_nothing_to_do():
    rows = [row([("watcher", "o", "M", "unmapped_action", None, None, None)])]
    out = fold.fold_rows(rows)
    c = fold.feature_total(out["cells"], "watcher")
    assert (c.M, c.U, c.N, c.seen) == (1, 1, 0, 1) and out["totals"]["unknown_actions"] == 1
    assert fold.identity_ok(c)


def test_a_would_apply_marker_without_an_estimate_is_a_would_apply():
    rows = [row([("a", "s", "O", None, 0, None, None), ("b", "s", "O", None, None, None, None)])]
    cs = fold.fold_rows(rows)["cells"]
    assert (fold.feature_total(cs, "a").O_est, fold.feature_total(cs, "a").O_zero) == (1, 0)
    assert (fold.feature_total(cs, "b").O_est, fold.feature_total(cs, "b").O_zero) == (0, 1)


def test_the_chat_is_the_unit_header_chats_and_inferred_bursts():
    rows = [row([("x", "o", "N", None, None, None, None)], ts=T0 + i, chat="aaaaaaaaaaaa") for i in range(5)]
    rows += [row([("x", "o", "A", None, 10, None, "$")], ts=T0 + 100 + i, chat=None, harness="codex") for i in range(3)]
    rows += [row([("x", "o", "N", None, None, None, None)], ts=T0 + 100 + 5000, chat=None, harness="codex")]
    c = fold.feature_total(fold.fold_rows(rows)["cells"], "x")
    assert c.seen == 9 and len(c.chats) == 3, "one header chat, two inferred bursts (a 5000 s gap splits them)"
    assert len(c.elig_chats) == 3 and len(c.fired_chats) == 1, "only the burst where it applied fired"
    keys = fold.chat_keys(rows)
    assert keys[:5] == ["aaaaaaaaaaaa"] * 5 and keys[5] == keys[6] == keys[7] and keys[8] != keys[5]
    assert keys[5].startswith("~codex")


def test_plumbing_and_unclassified_stand_downs_are_never_eligible_chats():
    rows = [row([("x", "o", "S", "no_session", None, None, None)], chat="c1" + "0" * 10),
            row([("x", "o", "S", "nothing_to_strip", None, None, None)], chat="c2" + "0" * 10),
            row([("x", "o", "E", "error", None, None, None)], chat="c3" + "0" * 10)]
    c = fold.feature_total(fold.fold_rows(rows, skip_class=PLUMB)["cells"], "x")
    assert (c.S_plumb, c.S_work, c.E) == (1, 1, 1)
    assert c.elig_chats == {"c2" + "0" * 10}, "only the workload stand-down is an eligible chat"


def test_a_row_from_another_codec_version_is_excluded_and_counted():
    rows = [row([("x", "o", "N", None, None, None, None)])]
    rows[0]["v"] = 99
    out = fold.fold_rows(rows)
    assert out["totals"]["stale_codec"] == 1 and out["cells"] == {}


def test_the_cache_break_groups_split_applied_from_other_ok_calls():
    rows = [row([("x", "o", "A", None, 5, None, "$")], in_tok=100) for _ in range(2)]
    rows += [row([("x", "o", "N", None, None, None, None)], in_tok=100) for _ in range(3)]
    for r in rows[:2]:
        r["cache_read"] = 0                           # the applied calls read nothing from cache
    for r in rows[2:]:
        r["cache_read"] = 300                         # the others read 300 of 400 input tokens
    c = fold.feature_total(fold.fold_rows(rows)["cells"], "x")
    assert (c.ap_n, c.ap_cr, c.ap_in) == (2, 0, 200) and (c.ot_n, c.ot_cr, c.ot_in) == (3, 900, 1200)


def test_active_days_ignore_one_call_days():
    rows = [row([("x", "o", "N", None, None, None, None)], ts=T0 + i) for i in range(6)]
    rows += [row([("x", "o", "N", None, None, None, None)], ts=T0 + 86400 * d) for d in (1, 2, 3)]
    cs = fold.fold_rows(rows)["cells"]
    assert fold.days_with_calls(cs, "x") == 4
    assert fold.days_with_calls(cs, "x", min_calls=5) == 1, "three one-call days are not active days"
