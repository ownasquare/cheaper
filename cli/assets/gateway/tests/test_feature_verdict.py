"""Known-answer, totality, wording and policy tests for feature_verdict (the Feature Evidence verdict engine).

The 33 known answers of the design prototype are ported BY VALUE (ids KA_*), then extended with a boundary table (one
row per threshold, on both sides of the line) and ladder-order rows. Every row passes the DEFAULT policy explicitly, so
an ambient CHEAPER_ATTR_POLICY_* cannot flip it. The mutation driver scripts/mutate_feature_verdict.py breaks one
threshold or ladder-order line at a time in a COPY of the module and requires the NAMED row here to go red; the
copy is loaded through CHEAPER_FV_UNDER_TEST, and the first test below proves which file was imported.
"""
from __future__ import annotations

import ast
import importlib
import importlib.util
import json
import math
import os
import random
import re
import sys

import pytest


def _load():
    path = os.environ.get("CHEAPER_FV_UNDER_TEST")
    if not path:
        return importlib.import_module("feature_verdict")
    spec = importlib.util.spec_from_file_location("feature_verdict", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["feature_verdict"] = mod
    spec.loader.exec_module(mod)
    return mod


fv = _load()
P = fv.THRESHOLDS
OK_BASE = dict(days=8, age_days=20, active_days=8, elig_chats=60)


def V(**kw):
    """The default policy, a week of evidence and, unless the case says otherwise, up to 60 eligible chats (never more
    than there are eligible calls) and one active day per calendar day."""
    d = dict(OK_BASE, **kw)
    n_elig = (d.get("seen_on", 0) + d.get("seen_shadow", 0) - d.get("S_plumb", 0) - d.get("S_unclass", 0)
              - d.get("E", 0) - d.get("M", 0))
    if "elig_chats" not in kw:
        d["elig_chats"] = min(60, max(n_elig, 0))
    if "active_days" not in kw:
        d["active_days"] = d["days"]
    return fv.verdict(d, P)


def codes(r):
    return [x["code"] for x in r["reasons"]]


def test_module_under_test_is_the_expected_file():
    want = os.environ.get("CHEAPER_FV_UNDER_TEST")
    if want:
        assert os.path.samefile(fv.__file__, want)
    else:
        assert os.path.basename(fv.__file__) == "feature_verdict.py"
    assert fv.POLICY_V == 1 and len(fv.VERDICT_CODES) == 22 and len(fv.FAMILIES) == 6


def test_module_is_pure_stdlib_and_never_builds_a_home_path():
    src = open(fv.__file__, encoding="utf-8").read()
    mods = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.Import):
            mods |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            mods.add((node.module or "").split(".")[0])
    assert mods, "the scan found no imports at all"
    assert mods <= {"__future__", "math", "os", "re", "dataclasses", "types", "typing"}, mods
    assert not re.search(r"Path\.home\(\)|expanduser\(\s*[\"']~|[\"']\.cheaper[\"']|/\.cheaper", src)


# (id, inputs, expected). Expected keys: code, action, sunset, confidence, reasons (codes that must be present).
KNOWN = [
    ("KA_299_is_collecting", dict(seen_on=299, N=299), dict(code="collecting")),
    ("KA_300_silent_inert", dict(seen_on=300, N=300),
     dict(code="silent_inert", sunset=True, action="turn_off", confidence="confirmed",
          reasons=["zero_fired", "possible_defect"])),
    ("KA_mismatch", dict(seen_on=300, S_work=300), dict(code="mismatch", sunset=True)),
    ("KA_blocked_plumbing_not_sunset", dict(seen_on=300, S_plumb=300),
     dict(code="blocked_plumbing", sunset=False, action="fix_plumbing")),
    ("KA_blocked_early_flag_at_60", dict(seen_on=60, S_plumb=60, days=1), dict(code="blocked_plumbing")),
    ("KA_shadow_would_save_try_on", dict(seen_shadow=400, O_est=400, est_would=200000, s_hi=0.03),
     dict(code="shadow_would_save", action="try_on")),
    ("KA_shadow_would_save_low_leave_off", dict(seen_shadow=400, O_est=400, est_would=1000, s_hi=0.0004),
     dict(code="shadow_would_save", action="leave_off")),
    ("KA_shadow_found_nothing", dict(seen_shadow=400, N=400), dict(code="shadow_found_nothing", sunset=True)),
    ("KA_shadow_all_would_apply_not_inert", dict(seen_shadow=400, O_est=400, est_would=500000),
     dict(code="shadow_would_save", sunset=False)),
    ("KA_observer_emitting_not_inert", dict(seen_on=400, O_zero=400, trait="observer", cls="counters_only"),
     dict(code="observer_active", sunset=False)),
    ("KA_observer_zero_emission_is_inert", dict(seen_on=400, N=400, trait="observer", cls="counters_only"),
     dict(code="silent_inert")),
    ("KA_ran_emitted_nothing_is_uninstrumented", dict(seen_on=400, M=400, trait="observer", cls="counters_only"),
     dict(code="uninstrumented", sunset=False)),
    ("KA_counters_only_applies_is_unmeasurable", dict(seen_on=400, A=200, N=200, cls="counters_only"),
     dict(code="unmeasurable")),
    ("KA_counters_only_zero_is_still_inert", dict(seen_on=400, N=400, cls="counters_only"),
     dict(code="silent_inert")),
    ("KA_booking_defect_not_sunset", dict(seen_on=100, A=50, A_est=50, booked_A=10, N=50, cls="row_blocked"),
     dict(code="booking_defect", sunset=False, action="fix_booking")),
    ("KA_net_negative_ledger", dict(seen_on=1000, A=100, A_est=100, booked_A=100, N=900, loss_rows=25,
                                    tok_avoided=1000, tok_spent=2000),
     dict(code="net_negative", sunset=True, confidence="candidate")),
    ("KA_guardrail_is_investigate", dict(seen_on=1000, A=100, A_est=100, booked_A=100, N=900,
                                         guardrail_breach=True, tok_avoided=100000),
     dict(code="net_negative", action="investigate")),
    ("KA_negligible", dict(seen_on=1000, A=50, A_est=50, booked_A=50, N=950, tok_avoided=50000, s_hi=0.0005,
                           s_lo=0.0001, n_ok=900, calibrated=True), dict(code="negligible", sunset=True)),
    ("KA_meaningful", dict(seen_on=1000, A=200, A_est=200, booked_A=200, N=800, tok_avoided=500000, s_hi=0.04,
                       s_lo=0.02, n_ok=950, p95_ms=5.0), dict(code="meaningful", action="keep", sunset=False)),
    ("KA_slow_is_tune", dict(seen_on=1000, A=200, A_est=200, booked_A=200, N=800, tok_avoided=500000, s_hi=0.04,
                             s_lo=0.02, n_ok=950, p95_ms=150.0), dict(code="tune", reasons=["reduce_overhead"])),
    ("KA_minor", dict(seen_on=1000, A=60, A_est=60, booked_A=60, N=940, tok_avoided=30000, s_hi=0.04, s_lo=0.005,
                       n_ok=950, p95_ms=5.0), dict(code="minor")),
    ("KA_applies_but_no_value_is_unmeasurable", dict(seen_on=1000, A=60, N=940, n_ok=950),
     dict(code="unmeasurable", sunset=False)),
    ("KA_shadow_unknown_fraction_collects", dict(seen_shadow=400, O_est=400, est_would=5, s_hi=None),
     dict(code="shadow_would_save", action="collect_more")),
    ("KA_few_applications_is_not_keep", dict(seen_on=400, A=10, A_est=10, booked_A=10, N=390, tok_avoided=9000),
     dict(code="collecting", reasons=["few_applications"])),
    ("KA_exposure_unknown", dict(ledger_rows=7), dict(code="exposure_unknown")),
    ("KA_never_on", dict(state_now="off"), dict(code="never_on", action="try_in_shadow")),
    ("KA_no_traffic", dict(state_now="on"), dict(code="no_traffic")),
    ("KA_not_wired", dict(cls="not_wired"), dict(code="not_wired")),
    ("KA_routing", dict(cls="routing_switch"), dict(code="routing")),
    ("KA_young_mode_is_not_sunset_candidate", dict(seen_on=300, N=300, age_days=5),
     dict(code="silent_inert", sunset=False)),
    ("KA_under_7_days_is_not_sunset_candidate", dict(seen_on=300, N=300, days=5),
     dict(code="silent_inert", sunset=False)),
    ("KA_lab_harm_overlay_on_never_on", dict(state_now="off", lab="harm"),
     dict(code="never_on", sunset=True, action="turn_off", reasons=["lab_net_negative"])),
]

_ACT = dict(A=200, A_est=200, booked_A=200, tok_avoided=500000, s_hi=0.04, s_lo=0.02, n_ok=900)   # a working acting layer
_SMALL = dict(A=50, A_est=50, booked_A=50, tok_avoided=50000, n_ok=900)


def _acting(seen_on=1000, **kw):
    d = dict(_ACT, seen_on=seen_on)
    d.update(kw)
    d["N"] = seen_on - sum(d.get(k, 0) for k in ("A", "S_plumb", "S_work", "E", "M"))
    return d


BOUNDARY = [
    # (id, inputs, expected): each threshold on both sides of its line (>= versus > is a different row)
    ("BD_flags_49_is_not_blocked", dict(seen_on=49, S_plumb=49, days=1), dict(code="collecting")),
    ("BD_flags_50_is_blocked", dict(seen_on=50, S_plumb=50, days=1), dict(code="blocked_plumbing")),
    ("BD_plumb_share_exactly_half", dict(seen_on=400, S_plumb=200, N=200), dict(code="blocked_plumbing")),
    ("BD_plumb_share_just_under", dict(seen_on=400, S_plumb=199, N=201), dict(code="collecting")),
    ("BD_err_share_exactly_5pct", dict(seen_on=400, E=20, N=380), dict(code="faulting", action="investigate")),
    ("BD_err_share_just_under", dict(seen_on=400, E=19, N=381), dict(code="silent_inert")),
    ("BD_silent_share_exactly_half", dict(seen_on=400, M=200, N=200), dict(code="uninstrumented")),
    ("BD_silent_share_just_under", dict(seen_on=400, M=199, N=201), dict(code="collecting")),
    ("BD_book_gap_exactly_20pct", dict(seen_on=100, A=10, A_est=10, booked_A=8, N=90), dict(code="booking_defect")),
    ("BD_book_gap_just_under", dict(seen_on=100, A=10, A_est=10, booked_A=9, N=90), dict(code="collecting")),
    ("BD_book_min_9_is_not_enough", dict(seen_on=100, A=9, A_est=9, booked_A=0, N=91), dict(code="collecting")),
    ("BD_min_seen_299", _acting(299, n_ok=299), dict(code="collecting")),
    ("BD_min_seen_300", _acting(300, n_ok=300), dict(code="meaningful")),
    # the MIN_DAYS gate stands on its own: it holds even when the (inconsistent) active-day count claims more days
    ("BD_min_days_2", dict(seen_on=300, N=300, days=2, active_days=3), dict(code="collecting")),
    ("BD_min_days_2_consistent", dict(seen_on=300, N=300, days=2), dict(code="collecting")),
    ("BD_min_days_3", dict(seen_on=300, N=300, days=3), dict(code="silent_inert", sunset=False)),
    ("BD_min_elig_299", dict(seen_on=300, E=1, N=299), dict(code="collecting")),
    ("BD_min_elig_300", dict(seen_on=301, E=1, N=300), dict(code="silent_inert")),
    ("BD_work_share_exactly_80pct", dict(seen_on=300, S_work=240, N=60), dict(code="mismatch")),
    ("BD_work_share_just_under", dict(seen_on=300, S_work=239, N=61), dict(code="silent_inert")),
    ("BD_fire_min_19", dict(_acting(1000, A=19, A_est=19, booked_A=19), tok_avoided=1), dict(code="collecting")),
    ("BD_fire_min_20", _acting(1000, A=20, A_est=20, booked_A=20, tok_avoided=20000, s_lo=0.005),
     dict(code="minor")),
    ("BD_loss_rows_20_spent_equals_avoided", _acting(1000, A=100, A_est=100, booked_A=100, loss_rows=20,
                                                     tok_avoided=1000, tok_spent=1000), dict(code="net_negative")),
    ("BD_loss_rows_19", _acting(1000, A=100, A_est=100, booked_A=100, loss_rows=19, tok_avoided=1000,
                                tok_spent=1000), dict(code="unmeasurable")),
    ("BD_spend_n_300", dict(_SMALL, seen_on=1000, N=950, s_hi=0.0005, s_lo=0.0001, n_ok=300),
     dict(code="negligible")),
    ("BD_spend_n_299", dict(_SMALL, seen_on=1000, N=950, s_hi=0.0005, s_lo=0.0001, n_ok=299), dict(code="minor")),
    ("BD_negligible_edge_exactly_0_1pct", dict(_SMALL, seen_on=1000, N=950, s_hi=0.001, s_lo=0.0001),
     dict(code="marginal")),
    ("BD_negligible_edge_just_under", dict(_SMALL, seen_on=1000, N=950, s_hi=0.00099, s_lo=0.0001),
     dict(code="negligible")),
    ("BD_marginal_edge_exactly_1pct", dict(_SMALL, seen_on=1000, N=950, s_hi=0.01, s_lo=0.0001),
     dict(code="minor")),
    ("BD_marginal_edge_just_under", dict(_SMALL, seen_on=1000, N=950, s_hi=0.0099, s_lo=0.0001),
     dict(code="marginal")),
    ("BD_effective_applied_100", _acting(1000, A=100, A_est=100, booked_A=100), dict(code="meaningful")),
    ("BD_effective_applied_99", _acting(1000, A=99, A_est=99, booked_A=99), dict(code="minor")),
    ("BD_effective_s_lo_exactly_1pct", _acting(1000, s_lo=0.01), dict(code="meaningful")),
    ("BD_effective_s_lo_just_under", _acting(1000, s_lo=0.0099), dict(code="minor")),
    ("BD_tune_p95_100ms", _acting(1000, p95_ms=100.0), dict(code="tune")),
    ("BD_tune_p95_99_9ms", _acting(1000, p95_ms=99.9), dict(code="meaningful")),
    ("BD_slow_flag_200ms", _acting(1000, p95_ms=200.0), dict(code="tune", reasons=["slow", "reduce_overhead"])),
    ("BD_partial_plumb_exactly_30pct", _acting(1000, S_plumb=300), dict(code="tune", reasons=["partial_plumbing"])),
    ("BD_partial_plumb_just_under", _acting(1000, S_plumb=299), dict(code="meaningful")),
    ("BD_sunset_days_7", dict(seen_on=300, N=300, days=7), dict(code="silent_inert", sunset=True)),
    ("BD_sunset_days_6", dict(seen_on=300, N=300, days=6), dict(code="silent_inert", sunset=False)),
    ("BD_sunset_age_14", dict(seen_on=300, N=300, age_days=14), dict(code="silent_inert", sunset=True)),
    ("BD_sunset_age_13", dict(seen_on=300, N=300, age_days=13), dict(code="silent_inert", sunset=False)),
    ("BD_sunset_needs_instr_v", dict(seen_on=300, N=300, instr_v=0), dict(code="silent_inert", sunset=False)),
    ("BD_min_chats_19", dict(seen_on=300, N=300, elig_chats=19), dict(code="collecting")),
    ("BD_min_chats_20", dict(seen_on=300, N=300, elig_chats=20), dict(code="silent_inert", sunset=False)),
    ("BD_min_active_days_2", dict(seen_on=300, N=300, active_days=2), dict(code="collecting")),
    ("BD_min_active_days_3", dict(seen_on=300, N=300, active_days=3), dict(code="silent_inert", sunset=False)),
    ("BD_sunset_chats_30", dict(seen_on=300, N=300, elig_chats=30), dict(code="silent_inert", sunset=True)),
    ("BD_sunset_chats_29", dict(seen_on=300, N=300, elig_chats=29), dict(code="silent_inert", sunset=False)),
    ("BD_sunset_active_days_5", dict(seen_on=300, N=300, active_days=5), dict(code="silent_inert", sunset=True)),
    ("BD_sunset_active_days_4", dict(seen_on=300, N=300, active_days=4), dict(code="silent_inert", sunset=False)),
    ("BD_negligible_uncalibrated_cannot_sunset", dict(_SMALL, seen_on=1000, N=950, s_hi=0.0005, s_lo=0.0001),
     dict(code="negligible", sunset=False, reasons=["uncalibrated"])),
    ("BD_negligible_calibrated_can_sunset", dict(_SMALL, seen_on=1000, N=950, s_hi=0.0005, s_lo=0.0001, calibrated=True),
     dict(code="negligible", sunset=True)),
    ("BD_marginal_never_sunsets_even_calibrated", dict(_SMALL, seen_on=1000, N=950, s_hi=0.005, s_lo=0.0001, calibrated=True),
     dict(code="marginal", sunset=False)),
    ("BD_unknown_actions_block_the_sunset_flag", dict(seen_on=300, N=300, unknown_actions=2),
     dict(code="silent_inert", sunset=False, reasons=["unknown_actions"])),
    ("BD_other_codec_version_blocks_the_sunset_flag", dict(seen_on=300, N=300, codec_v=2),
     dict(code="silent_inert", sunset=False, reasons=["codec_mismatch"])),
    # booking_defect is judged on ok-calls only (status 200 and provider-reported usage)
    ("BD_booking_429s_are_not_unbooked_rows_restricted_fold",
     _acting(1000, A=100, A_est=70, booked_A=70, A_not_ok=30), dict(code="meaningful")),
    ("BD_booking_429s_are_not_unbooked_rows_unrestricted_fold",
     _acting(1000, A=100, A_est=100, booked_A=70, A_not_ok=30), dict(code="meaningful")),
    ("BD_booking_defect_when_ok_calls_are_unbooked",
     _acting(1000, A=100, A_est=100, booked_A=70, A_not_ok=0), dict(code="booking_defect")),
    ("BD_booking_defect_among_ok_calls_only",
     _acting(1000, A=100, A_est=100, booked_A=50, A_not_ok=30), dict(code="booking_defect")),
]
ORDER = [
    ("OR_blocked_before_faulting", dict(seen_on=400, S_plumb=200, E=40, N=160), dict(code="blocked_plumbing")),
    ("OR_faulting_before_uninstrumented", dict(seen_on=400, E=40, M=200, N=160), dict(code="faulting")),
    ("OR_counters_only_before_few_applications", dict(seen_on=400, A=10, N=390, cls="counters_only"),
     dict(code="unmeasurable")),
    ("OR_few_applications_before_net_negative",
     dict(seen_on=1000, A=10, A_est=10, booked_A=10, N=990, loss_rows=25, tok_avoided=1000, tok_spent=2000),
     dict(code="collecting")),
    ("OR_net_negative_before_negligible",
     dict(_SMALL, seen_on=1000, N=950, loss_rows=25, tok_avoided=1000, tok_spent=2000, s_hi=0.0005),
     dict(code="net_negative")),
    ("OR_negligible_before_tune", dict(_SMALL, seen_on=1000, N=950, s_hi=0.0005, p95_ms=150.0),
     dict(code="negligible")),
    ("OR_marginal_before_tune", dict(_SMALL, seen_on=1000, N=950, s_hi=0.005, p95_ms=150.0), dict(code="marginal")),
    ("OR_observer_shadow_only_before_unknown_fraction", dict(seen_shadow=400, O_zero=400, trait="observer"),
     dict(code="observer_active")),
    ("OR_shadow_nothing_before_mismatch", dict(seen_shadow=400, S_work=400), dict(code="shadow_found_nothing")),
    ("OR_exposure_unknown_before_never_on", dict(ledger_rows=3, state_now="off"), dict(code="exposure_unknown")),
    ("OR_lab_stale_never_sunsets", dict(state_now="off", lab="stale"),
     dict(code="never_on", sunset=False, reasons=["lab_stale"])),
]
ALL_KNOWN = KNOWN + BOUNDARY + ORDER


@pytest.mark.parametrize("name,inp,want", ALL_KNOWN, ids=[k[0] for k in ALL_KNOWN])
def test_known_answer(name, inp, want):
    r = V(**inp)
    assert r["code"] == want["code"], (name, r["code"], r["label"])
    if "action" in want:
        assert r["action"] == want["action"]
    if "sunset" in want:
        assert r["sunset_candidate"] is want["sunset"], r["sunset_blockers"]
    if "confidence" in want:
        assert r["confidence"] == want["confidence"]
    for c in want.get("reasons", ()):
        assert c in codes(r), (c, codes(r))


def test_a_share_of_billed_spend_may_exceed_one_but_not_absurdly():
    big = V(**_acting(1000, s_lo=5.0, s_hi=8.0))                   # value over what was still billed can pass 100%
    assert big["code"] == "meaningful" and "bad_input" not in codes(big) and big["sunset_blockers"] == ["contributing"]
    assert "500% to 800% of API-equivalent spend (a price range; estimator error is not included)" in big["label"]
    for absurd in (1001.0, 10 ** 9, -0.1):
        r = V(**_acting(1000, s_lo=0.02, s_hi=absurd))
        assert "bad_input" in codes(r), absurd


def test_the_lab_overlay_overrides_exposure_gates_but_never_garbage_inputs():
    clean = V(seen_on=300, N=300, lab="harm", days=1, age_days=1, elig_chats=2, active_days=1)
    assert clean["sunset_candidate"] is True and clean["sunset_blockers"] == []        # collecting, yet the lab says harm
    dirty = V(seen_on=300, N=100, lab="harm")                                          # counts that do not add up
    assert dirty["sunset_candidate"] is False and dirty["sunset_blockers"] == ["bad_input"]
    assert "lab_net_negative" in codes(dirty) and "counts_inconsistent" in codes(dirty)
    assert V(cls="not_wired", lab="harm")["sunset_candidate"] is False


def test_known_answer_table_is_not_empty_and_has_unique_ids():
    ids = [k[0] for k in ALL_KNOWN]
    assert len(ids) == len(set(ids)) and len(ids) >= 85
    # 32 rows here plus test_ka_300_prints_the_exact_zero_event_bound = the prototype's 33 known-answer checks
    assert sum(1 for i in ids if i.startswith("KA_")) == 32


def test_ka_300_prints_the_exact_zero_event_bound():
    r = V(seen_on=300, N=300, elig_chats=300)                 # 300 chats: the bound is the design's 0.994%
    assert any(x["code"] == "zero_fired"
               and x["text"] == "0 of 300 eligible calls across 300 chats; under 0.99% of chats at 95%."
               for x in r["reasons"])
    assert "Never fired on 300 eligible calls across 300 chats over 8 days (under 0.99% of chats at 95%)." in r["label"]
    r = V(seen_on=300, N=300)                                 # 60 chats: the bound is taken over CHATS, so it is looser
    assert "Never fired on 300 eligible calls across 60 chats over 8 days (under 4.87% of chats at 95%)." in r["label"]
    assert any(x["code"] == "zero_fired" and x["text"] == "0 of 300 eligible calls across 60 chats; under 4.87% of chats at 95%."
               for x in r["reasons"])


@pytest.mark.parametrize("n,pct", [(20, 13.911), (50, 5.816), (100, 2.951), (200, 1.487), (299, 0.997),
                                   (300, 0.994), (500, 0.597), (1000, 0.299)])
def test_cp_zero_upper_matches_the_design_table(n, pct):
    assert abs(fv.cp_zero_upper(n) * 100 - pct) < 0.0006


def test_cp_zero_upper_is_total():
    for bad in (None, 0, -5, float("nan"), float("inf"), "x", True, [], {}, 10 ** 400):
        v = fv.cp_zero_upper(bad)
        assert isinstance(v, float) and 0.0 <= v <= 1.0
    assert fv.cp_zero_upper(0) == 1.0 and fv.cp_zero_upper(None) == 1.0


def test_sunset_blockers_name_every_missing_gate():
    r = V(seen_on=300, N=300, days=3, age_days=2, instr_v=0)
    assert r["code"] == "silent_inert" and not r["sunset_candidate"]
    assert r["sunset_blockers"] == ["min_days", "min_age", "min_active_days", "instr_v"]
    assert V(cls="not_wired")["sunset_blockers"] == ["inactive"]
    assert V(seen_on=300, S_plumb=300)["sunset_blockers"] == ["blocked"]
    assert V(seen_on=10, N=10)["sunset_blockers"] == ["waiting"]


def test_progress_is_only_on_collecting_and_has_the_four_numbers():
    r = V(seen_on=120, N=120, days=2, elig_chats=5)
    assert r["code"] == "collecting"
    assert r["progress"] == {"have_calls": 120, "need_calls": 300, "have_chats": 5, "need_chats": 20, "have_days": 2,
                             "need_days": 3}
    assert r["label"] == "Not enough evidence yet: 120/300 calls, 5/20 chats, 2/3 days."
    z = V(seen_on=400, E=10, N=390 - 100, S_plumb=100)       # zero fired, 290 eligible: waits on ELIGIBLE calls
    assert z["code"] == "collecting" and z["progress"]["need_calls"] == 300 and z["progress"]["have_calls"] == 290
    few = V(**_acting(1000, A=10, A_est=10, booked_A=10))
    assert few["code"] == "collecting" and few["progress"]["have_calls"] == 10 and few["progress"]["need_calls"] == 20
    assert few["label"] == "Not enough evidence yet: it has applied 10/20 times; 60/20 chats, 8/3 days."
    assert V(seen_on=300, N=300)["progress"] is None


def test_result_has_exactly_the_contracted_keys():
    r = V(seen_on=300, N=300)
    assert sorted(r) == sorted(["code", "family", "action", "confidence", "sunset_candidate", "sunset_blockers",
                                "reasons", "label", "progress"])
    assert all(sorted(x) == ["code", "text"] for x in r["reasons"])
    json.dumps(r)


def test_inputs_dataclass_has_the_prototype_fields_plus_instr_v():
    names = [f.name for f in fv.fields(fv.VerdictInputs)]
    want = ["cls", "trait", "state_now", "ledger_rows", "seen_on", "seen_shadow", "A", "A_est", "booked_A", "O_est",
            "O_zero", "N", "S_plumb", "S_work", "S_unclass", "E", "M", "est_would", "tok_avoided", "tok_spent",
            "loss_rows", "days", "age_days", "n_ok", "s_lo", "s_hi", "p95_ms", "guardrail_breach", "lab", "instr_v",
            "A_not_ok", "elig_chats", "active_days", "calibrated", "codec_v", "unknown_actions"]
    assert names == want and fv.VerdictInputs().instr_v == 1
    with pytest.raises(Exception):
        fv.VerdictInputs().A = 3                                 # frozen
    assert fv.verdict(fv.VerdictInputs(seen_on=300, N=300, days=8, age_days=20, elig_chats=60, active_days=8),
                      P)["code"] == "silent_inert"
    assert fv.verdict(fv.VerdictInputs(seen_on=300, N=300, days=8, age_days=20), P)["code"] == "collecting"   # no chats yet
    assert fv.verdict(fv.VerdictInputs(), P)["code"] == "no_traffic" and fv.verdict()["code"] in fv.VERDICT_CODES


# ------------------------------------------------------------------------------------------ totality and safety grids
_NAMES = ("A", "O_est", "O_zero", "N", "S_plumb", "S_work", "S_unclass", "E", "M")
_FIX = ("blocked_plumbing", "faulting", "uninstrumented", "booking_defect", "collecting", "unmeasurable")
_SHAPE_KEYS = ["code", "family", "action", "confidence", "sunset_candidate", "sunset_blockers", "reasons", "label",
               "progress"]


def _consistent_sample(rnd):
    k = rnd.choice((0, 1, 10, 49, 50, 299, 300, 301, 1000, 5000))
    roll = rnd.random()
    if roll < 0.7:
        seen_on, seen_shadow = k, 0
    elif roll < 0.85:
        seen_on, seen_shadow = 0, k
    else:
        cut = rnd.randint(0, k)
        seen_on, seen_shadow = cut, k - cut
    parts, rem = {}, k
    for name in _NAMES:
        v = rnd.randint(0, rem) if rnd.random() < 0.6 else 0
        parts[name] = v
        rem -= v
    parts["N"] += rem
    if parts["A"] > seen_on:                         # an apply needs mode on
        parts["N"] += parts["A"] - seen_on
        parts["A"] = seen_on
    a_est = rnd.randint(0, parts["A"])
    n_elig = k - parts["S_plumb"] - parts["S_unclass"] - parts["E"] - parts["M"]
    days = rnd.choice((0, 1, 2, 3, 6, 7, 30))
    return dict(
        cls=rnd.choice(fv.CLASSES), trait=rnd.choice(fv.TRAITS), state_now=rnd.choice(fv.STATES),
        ledger_rows=rnd.choice((0, 0, 5)), seen_on=seen_on, seen_shadow=seen_shadow, A_est=a_est,
        booked_A=rnd.randint(0, parts["A"]), est_would=rnd.randint(0, 10 ** 6), tok_avoided=rnd.randint(0, 10 ** 6),
        tok_spent=rnd.randint(0, 10 ** 6), loss_rows=rnd.choice((0, 5, 25)), days=days,
        age_days=rnd.choice((0, 5, 13, 14, 60)), n_ok=min(k, rnd.choice((0, 100, 300, 900))),
        s_lo=rnd.choice((None, 0.0, 0.001, 0.02)), s_hi=rnd.choice((None, 0.0005, 0.005, 0.05)),
        p95_ms=rnd.choice((None, 1.0, 99.9, 100.0, 250.0)), guardrail_breach=rnd.random() < 0.05,
        lab=rnd.choice((None, None, None, "harm", "effective", "stale")), instr_v=rnd.choice((0, 1, 1, 1)),
        A_not_ok=rnd.randint(0, parts["A"]) if rnd.random() < 0.3 else 0,
        elig_chats=min(max(n_elig, 0), rnd.choice((0, 5, 19, 20, 29, 30, 60))), active_days=min(days, rnd.choice((0, 1, 2, 3, 4, 5, 8))),
        calibrated=rnd.random() < 0.3, codec_v=rnd.choice((1, 1, 1, 2)), unknown_actions=rnd.choice((0, 0, 0, 3)), **parts)


def _structural(r):
    assert sorted(r) == sorted(_SHAPE_KEYS)
    assert r["code"] in fv.VERDICT_CODES and r["family"] == fv.FAMILY[r["code"]] and r["family"] in fv.FAMILIES
    assert r["action"] in fv.ACTIONS and r["confidence"] in fv.CONFIDENCES
    assert set(r["sunset_blockers"]) <= set(fv.BLOCKERS)
    assert r["sunset_candidate"] is (r["sunset_blockers"] == [])
    assert all(x["code"] in fv.REASON_CODES and isinstance(x["text"], str) for x in r["reasons"])
    assert isinstance(r["label"], str) and 0 < len(r["label"]) <= 320
    assert (r["progress"] is not None) == (r["code"] == "collecting")
    assert not re.search(r"sav", r["label"] + " ".join(x["text"] for x in r["reasons"]), re.I)


def test_totality_grid_valid_counts_30000_samples():
    rnd, seen_codes, n = random.Random(20261221), set(), 0
    for _ in range(30000):
        s = _consistent_sample(rnd)
        r = fv.verdict(s, P)
        n += 1
        seen_codes.add(r["code"])
        _structural(r)
        assert "counts_inconsistent" not in codes(r) and "bad_input" not in codes(r), s
        harm = s["lab"] == "harm" and r["code"] not in ("not_wired", "routing")
        if r["sunset_candidate"] and not harm:
            assert r["code"] in fv.SUNSET_CODES
            assert s["days"] >= 7 and s["age_days"] >= 14 and s["instr_v"] >= 1
            assert s["elig_chats"] >= 30 and s["active_days"] >= 5 and s["codec_v"] == 1 and s["unknown_actions"] == 0
            assert s["calibrated"] or r["code"] != "negligible"
        if r["code"] in _FIX and not harm:
            assert not r["sunset_candidate"]
        if r["code"] == "meaningful":
            assert s["A"] >= 100 and s["s_lo"] is not None and s["s_lo"] >= 0.01
        if harm:
            assert r["sunset_candidate"] and "lab_net_negative" in codes(r)
    assert n == 30000 and len(seen_codes) >= 12, seen_codes     # the grid must actually spread over the ladder


def test_every_one_of_the_22_codes_is_reachable_by_a_known_answer():
    reached = {V(**inp)["code"] for _n, inp, _w in ALL_KNOWN}
    assert reached == set(fv.VERDICT_CODES), set(fv.VERDICT_CODES) ^ reached
    assert len({fv.FAMILY[c] for c in reached}) == 6


_JUNK = [None, float("nan"), float("inf"), -float("inf"), -1, -10 ** 9, 10 ** 30, 10 ** 400, "abc", "12", "1e999",
         "nan", "  7 ", True, False, [], {}, object(), 3.7, "ZZSENT", (1, 2), b"x", 2 ** 63, 0.5, -0.0]
_FIELDS = [f.name for f in fv.fields(fv.VerdictInputs)]


def test_totality_grid_garbage_inputs_and_policies_20000_samples():
    rnd, n = random.Random(7), 0
    for i in range(20000):
        s = _consistent_sample(rnd)
        for name in rnd.sample(_FIELDS, rnd.randint(1, 6)):
            s[name] = rnd.choice(_JUNK)
        pol = rnd.choice((None, P, "x", 5, [], {}, {k: rnd.choice(_JUNK) for k in rnd.sample(list(P), 8)},
                          {k: 0 for k in P}, {k: -1 for k in P}, dict(P, MIN_ELIG=0, BOOK_MIN=0, MIN_SEEN=0)))
        r = fv.verdict(s if i % 3 else fv.VerdictInputs(**{k: v for k, v in s.items() if k in _FIELDS}), pol)
        n += 1
        _structural(r)
        json.dumps(r)
        assert "ZZSENT" not in json.dumps(r)
    assert n == 20000
    for junk in (5, "x", [1], object(), b"q"):
        assert fv.verdict(junk)["code"] in fv.VERDICT_CODES


def test_unknown_enum_strings_never_sunset_and_are_never_echoed():
    base = dict(seen_on=300, N=300)
    assert V(**base)["sunset_candidate"] is True
    for field in ("cls", "trait", "state_now", "lab"):
        r = V(**dict(base, **{field: "ZZSENT_" + field}))
        assert r["sunset_candidate"] is False and "bad_input" in r["sunset_blockers"], field
        assert "ZZSENT" not in json.dumps(r)
    r = fv.verdict({"seen_on": "ZZSENT_a", "N": "ZZSENT_b", "p95_ms": "ZZSENT_c", "s_lo": "ZZSENT_d",
                    "guardrail_breach": "ZZSENT_e", "bogus_field": "ZZSENT_f", "days": 9, "age_days": 20},
                   {"MIN_ELIG": "ZZSENT_g", "ZZSENT_h": 1})
    assert "ZZSENT" not in json.dumps(r) and r["sunset_candidate"] is False


def test_counts_that_do_not_add_up_block_the_sunset_flag_but_never_the_verdict():
    r = V(seen_on=300, N=100)                              # 100 outcomes for 300 calls
    assert r["code"] == "silent_inert" and r["sunset_candidate"] is False
    assert "counts_inconsistent" in codes(r) and "bad_input" in r["sunset_blockers"]
    assert V(seen_on=300, N=300, A_est=5)["sunset_candidate"] is False        # more estimates than applications
    assert V(seen_shadow=300, A=300)["sunset_candidate"] is False             # an apply with mode on never seen


def test_piling_on_plumbing_stand_downs_removes_the_sunset_candidacy():
    base = dict(cls="row_on_apply", seen_on=300, N=300)
    assert V(**base)["sunset_candidate"]
    for extra in (100, 200, 400, 2000):
        r = V(**dict(base, seen_on=300 + extra, S_plumb=extra))
        assert (not r["sunset_candidate"]) or extra / (300 + extra) < 0.5, (extra, r["code"])
        if extra / (300 + extra) >= 0.5:
            assert r["code"] == "blocked_plumbing"
    for field in ("E", "M", "S_unclass"):                  # errors, silence and unlisted reasons also remove it
        r = V(seen_on=700, N=300, **{field: 400})
        assert not r["sunset_candidate"] and r["code"] in ("faulting", "uninstrumented", "blocked_plumbing"), field


# ------------------------------------------------------------------------------------------------------- wording
def _all_texts():
    out = []
    for _n, inp, _w in ALL_KNOWN:
        r = V(**inp)
        out += [r["label"]] + [x["text"] for x in r["reasons"]]
    rnd = random.Random(3)
    for _ in range(3000):
        r = fv.verdict(_consistent_sample(rnd), P)
        out += [r["label"]] + [x["text"] for x in r["reasons"]]
    return out


def test_no_label_or_reason_contains_the_stem_sav_so_it_can_never_sit_beside_an_estimate():
    texts = _all_texts()
    assert len(texts) > 500 and len(set(texts)) > 40               # non-empty companion: many distinct texts
    assert [t for t in texts if re.search(r"sav", t, re.I)] == []
    templates = list(fv._LABEL.values()) + list(fv._REASON_TEXT.values())
    assert len(templates) >= 40 and [t for t in templates if re.search(r"sav", t, re.I)] == []
    assert [t for t in texts if re.search(r"[<>{}]", t)] == []     # every placeholder was filled; nothing raw leaks


def test_every_estimated_range_is_api_equivalent_and_says_it_is_a_price_range():
    texts = _all_texts()
    ranged = [t for t in texts if "Estimated reduction of" in t and "unknown share" not in t]
    assert len(ranged) >= 5
    assert all("API-equivalent spend" in t and "(a price range; estimator error is not included)" in t for t in ranged)
    assert V(**_acting(1000))["label"] == (
        "Estimated reduction of 2% to 4% of API-equivalent spend (a price range; estimator error is not included). "
        "Fires on 20% of eligible calls.")
    assert "API-equivalent" in V(**dict(_SMALL, seen_on=1000, N=950, s_hi=0.005, s_lo=0.0001))["label"]


def test_design_wording_templates_fill_with_the_documented_numbers():
    assert V(**_acting(1000, p95_ms=2.1))["label"] == (
        "Estimated reduction of 2% to 4% of API-equivalent spend (a price range; estimator error is not included). "
        "Fires on 20% of eligible calls, at most 2.1 ms added.")
    assert V(seen_shadow=400, O_est=100, N=300, s_lo=0.004, s_hi=0.049)["label"] == (
        "In shadow it would have applied on 25% of calls. Estimated reduction of 0.4% to 4.9% of API-equivalent "
        "spend (a price range; estimator error is not included). Turn on to find out.")
    assert V(state_now="off")["label"] == "Off. Turn on shadow to learn."
    assert V(seen_on=300, S_plumb=300)["label"].endswith("This says nothing about whether it works.")
    assert V(seen_on=100, A=50, A_est=50, booked_A=10, N=50, cls="row_blocked")["label"] == (
        "Applies but its value is not recorded (a defect).")
    assert V(seen_on=400, A=200, N=200, cls="counters_only")["label"] == (
        "Applies on 50% of calls but records no value, so its worth cannot be shown.")
    assert V(**_acting(1000, A=60, A_est=60, booked_A=60, tok_avoided=30000, s_lo=0.004, s_hi=0.049))["label"] == (
        "Estimated reduction of 0.4% to 4.9% of API-equivalent spend (a price range; estimator error is not included).")
    assert V(seen_on=300, S_work=300)["label"].startswith("Does not match how you use Cheaper:")
    harm = V(seen_on=300, S_work=300, lab="harm")
    assert harm["label"].startswith("A lab run found it costs more") and "not on your traffic" in harm["label"]


def test_lab_effective_is_shown_but_never_changes_the_verdict_or_its_family():
    base = V(**_acting(1000))
    lab = V(**_acting(1000), lab="effective")
    assert (lab["code"], lab["family"], lab["action"], lab["sunset_candidate"]) == \
        (base["code"], base["family"], base["action"], base["sunset_candidate"])
    hit = [x for x in lab["reasons"] if x["code"] == "lab_effective"]
    assert hit and "on lab tasks built to trigger it, not on your traffic" in hit[0]["text"]
    assert V(state_now="off", lab="effective")["family"] == "inactive"


def test_the_two_contributing_codes_and_their_family_are_renamed():
    assert fv.FAMILY["meaningful"] == fv.FAMILY["minor"] == "contributing"
    assert {"saving", "modest"}.isdisjoint(fv.VERDICT_CODES) and "working" not in fv.FAMILIES
    assert sorted(f for f in fv.FAMILIES) == sorted(["contributing", "decide", "fix_first", "unmeasured", "waiting", "inactive"])
    assert sum(1 for c in fv.VERDICT_CODES if fv.FAMILY[c] == "contributing") == 2
    assert sorted(set(fv.FAMILY.values())) == sorted(fv.FAMILIES)
    assert fv.RANKED_CODES == ("meaningful", "minor", "tune", "marginal")


def test_chat_level_counts_that_do_not_fit_the_other_counts_block_the_sunset_flag():
    assert V(seen_on=300, N=300)["sunset_candidate"] is True
    for bad in (dict(elig_chats=301), dict(active_days=9), dict(A_not_ok=1)):          # chats > calls, active > days, not-ok > applied
        r = V(seen_on=300, N=300, **bad)
        assert r["sunset_candidate"] is False and "counts_inconsistent" in codes(r), bad
    assert V(seen_on=300, N=300, calibrated="yes")["sunset_candidate"] is False        # not a bool: garbage, never "calibrated"
    assert V(seen_on=300, N=300, elig_chats=None, active_days=None)["code"] == "collecting"   # unknown chats: not enough evidence


def test_a_light_user_stays_collecting_with_a_meter_of_calls_chats_and_days():
    r = V(seen_on=900, N=900, elig_chats=12, active_days=2, days=2)
    assert r["code"] == "collecting" and r["sunset_candidate"] is False
    assert r["progress"] == {"have_calls": 900, "need_calls": 300, "have_chats": 12, "need_chats": 20, "have_days": 2,
                             "need_days": 3}
    assert r["label"] == "Not enough evidence yet: 900/300 calls, 12/20 chats, 2/3 days."
    assert sorted(r["progress"]) == ["have_calls", "have_chats", "have_days", "need_calls", "need_chats", "need_days"]


# ------------------------------------------------------------------------------------------------- policy and env
def test_every_threshold_has_a_spec_and_an_env_name():
    assert set(fv.THRESHOLDS) == set(fv._SPEC) and len(fv.THRESHOLDS) == 27
    for name, default in fv.THRESHOLDS.items():
        assert fv._coerce_threshold(name, default) == (default, None), name


def test_env_overrides_apply_when_valid_and_fall_back_when_not():
    env = {"CHEAPER_ATTR_POLICY_MIN_ELIG": "400", "CHEAPER_ATTR_POLICY_PLUMB_SHARE": "0.6",
           "CHEAPER_ATTR_POLICY_BOOK_MIN": "0", "CHEAPER_ATTR_POLICY_MIN_SEEN": "abc",
           "CHEAPER_ATTR_POLICY_ERR_SHARE": "nan", "CHEAPER_ATTR_POLICY_SPEND_N": "-3",
           "CHEAPER_ATTR_POLICY_FIRE_MIN": "2.5", "CHEAPER_ATTR_POLICY_WORK_SHARE": "2",
           "CHEAPER_ATTR_POLICY_WINDOW_DEFAULT": "30d", "CHEAPER_ATTR_POLICY_SUNSET_DAYS": "1e999",
           "CHEAPER_ATTR_POLICY_NOT_A_NAME": "9"}
    pol = fv.effective_policy(env)
    assert pol["MIN_ELIG"] == 400 and pol["PLUMB_SHARE"] == 0.6 and pol["WINDOW_DEFAULT"] == "30d"
    for kept in ("BOOK_MIN", "MIN_SEEN", "ERR_SHARE", "SPEND_N", "FIRE_MIN", "WORK_SHARE", "SUNSET_DAYS"):
        assert pol[kept] == fv.THRESHOLDS[kept], kept
    probs = {x["name"]: x["problem"] for x in fv.policy_problems(env)}
    assert probs == {"BOOK_MIN": "out_of_range", "MIN_SEEN": "not_an_integer", "ERR_SHARE": "not_a_number",
                     "SPEND_N": "not_an_integer", "FIRE_MIN": "not_an_integer", "WORK_SHARE": "out_of_range",
                     "SUNSET_DAYS": "not_an_integer"}
    assert "abc" not in json.dumps(fv.policy_problems(env))        # the bad value itself is never reported
    assert fv.policy_problems({}) == [] and fv.effective_policy({}) == fv.THRESHOLDS


def test_policy_none_reads_the_environment_and_an_explicit_policy_ignores_it(monkeypatch):
    monkeypatch.setenv("CHEAPER_ATTR_POLICY_MIN_ELIG", "400")
    assert fv.verdict(dict(OK_BASE, seen_on=300, N=300))["code"] == "collecting"
    assert fv.verdict(dict(OK_BASE, seen_on=300, N=300), P)["code"] == "silent_inert"
    monkeypatch.setenv("CHEAPER_ATTR_POLICY_MIN_ELIG", "zero")
    assert fv.verdict(dict(OK_BASE, seen_on=300, N=300))["code"] == "silent_inert"


def test_policies_that_would_divide_by_zero_are_refused_not_obeyed():
    base = dict(OK_BASE, seen_on=300, N=300)
    ref = fv.verdict(base, P)
    zero = {k: 0 for k in P}
    zero.update(BOOK_MIN=0, MIN_ELIG=0, MIN_SEEN=0, MIN_FOR_FLAGS=0, FIRE_MIN=0, SPEND_N=0, WINDOW_DEFAULT="x")
    assert fv.verdict(base, zero) == ref
    shapes = [inp for _n, inp, _w in ALL_KNOWN]
    for inp in shapes:                                           # every known shape under hostile policies: no raise
        for pol in (zero, {k: float("nan") for k in P}, {k: -1 for k in P}, {k: 10 ** 30 for k in P}):
            assert fv.verdict(dict(OK_BASE, **inp), pol)["code"] in fv.VERDICT_CODES
    relaxed = dict(P, MIN_ELIG=100, MIN_SEEN=100)
    assert fv.verdict(dict(OK_BASE, seen_on=150, N=150), relaxed)["code"] == "silent_inert"


# ----------------------------------------------------------------------------------------------------- the lenses
def _row(rid, code="minor", s_lo=0.01, s_hi=0.03, net=1000, tpm=10.0, p95=5.0, cov=0.9, risk="lossless_rewrite"):
    return dict(id=rid, code=code, s_lo=s_lo, s_hi=s_hi, net_tokens=net, tok_per_ms=tpm, p95_ms=p95,
                ov_coverage=cov, risk=risk)


def test_rank_balanced_sorts_by_s_lo_then_net_tokens_and_lists_the_rest_unranked():
    rows = [_row("a", s_lo=0.01), _row("b", s_lo=0.03), _row("c", s_lo=0.01, net=5000), _row("d", s_lo=None),
            _row("e", code="silent_inert"), _row("f", code="never_on")]
    out = fv.rank(rows, "balanced")
    assert out["profile"] == "balanced" and out["ids"] == ["b", "c", "a", "d"]
    assert out["excluded"] == [{"id": "e", "reason": "not_ranked_state", "code": "silent_inert"},
                               {"id": "f", "reason": "not_ranked_state", "code": "never_on"}]


def test_rank_speed_filters_on_overhead_and_sorts_by_tokens_per_ms():
    rows = [_row("fast", tpm=50.0), _row("quick", tpm=80.0), _row("slow", p95=25.0), _row("blind", cov=0.4),
            _row("nocov", cov=None), _row("nop95", p95=None)]
    out = fv.rank(rows, "speed")
    assert out["ids"] == ["quick", "fast"]
    assert {e["id"]: e["reason"] for e in out["excluded"]} == {
        "slow": "overhead_too_high", "blind": "overhead_unmeasured", "nocov": "overhead_unmeasured",
        "nop95": "overhead_unmeasured"}
    assert fv.rank([_row("edge", p95=20.0, cov=0.5)], "speed")["ids"] == ["edge"]


def test_rank_quality_keeps_only_observer_and_lossless_and_cost_uses_the_upper_bound():
    rows = [_row("lossless", s_lo=0.02, risk="lossless_rewrite"), _row("obs", s_lo=0.03, risk="observer"),
            _row("lossy", s_lo=0.09, risk="lossy_rewrite"), _row("shape", s_lo=0.08, risk="output_shaping")]
    out = fv.rank(rows, "quality")
    assert out["ids"] == ["obs", "lossless"]
    assert {e["id"] for e in out["excluded"]} == {"lossy", "shape"}
    assert all(e["reason"] == "quality_not_measured" for e in out["excluded"])
    cost = fv.rank([_row("x", s_lo=0.09, s_hi=0.1), _row("y", s_lo=0.01, s_hi=0.5), _row("z", s_hi=None)], "cost")
    assert cost["ids"] == ["y", "x", "z"]


def test_rank_reads_design_9_3_shaped_rows_and_survives_garbage():
    nested = {"id": "hoist", "risk": "lossless_rewrite", "verdict": {"code": "meaningful"},
              "effect": {"spend_fraction": {"lo": 0.02, "hi": 0.05}, "net_tokens": 900},
              "cost": {"overhead_ms": {"p95": 2.1, "coverage": 0.97}, "tok_per_ms": 740}}
    assert fv.rank([nested, _row("b", s_lo=0.01)], "balanced")["ids"] == ["hoist", "b"]
    assert fv.rank([nested], "speed")["ids"] == ["hoist"]
    out = fv.rank([None, 5, {"id": "ZZSENT", "code": "ZZSENT", "risk": 7, "s_lo": "ZZSENT"}, _row("ok")], "ZZSENT")
    assert out["profile"] == "balanced" and out["ids"] == ["ok"]
    assert json.dumps(out).count("ZZSENT") == 1                    # only the registry-style id, never code or risk
    assert fv.rank("nonsense")["ids"] == [] and fv.rank(None, None)["profile"] == "balanced"
    rows = [_row(str(i), s_lo=(i % 5) / 100) for i in range(40)]
    assert fv.rank(rows)["ids"] == fv.rank(list(reversed(rows)))["ids"]            # deterministic on ties
    assert not any(k in fv.rank(rows) for k in ("score", "total"))


def test_no_traffic_label_is_true_for_its_state():
    """Spec 009 T079: a feature in Shadow is not On, so its waiting sentence must not say it is."""
    shadow = fv.verdict(fv.VerdictInputs(state_now="shadow"), P)
    assert shadow["code"] == "no_traffic" and shadow["label"] == "Shadow: watching only, no calls have reached it yet."
    on = fv.verdict(fv.VerdictInputs(state_now="on"), P)
    assert on["code"] == "no_traffic" and on["label"] == "On, but no calls have reached it yet."
