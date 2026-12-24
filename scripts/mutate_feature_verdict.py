#!/usr/bin/env python3
"""Mutation driver for the verdict engine (policy v1) and the three modules beside it (valuation, classes, harness).

Each mutant edits ONE threshold, comparison, ladder-order, rate, class or pattern line in a COPY of one module under
cli/assets/gateway/app/ (its data file copied beside it), loads that copy into the module's own test file through an
environment variable (CHEAPER_FV_UNDER_TEST, CHEAPER_UNDER_TEST_<MODULE>), and requires the NAMED test to go red. The original file is never touched: its sha256 is
read before and after and must match. Per mutant it checks that

  * the anchor occurs exactly once in the original and the mutated text differs (sha256 differs);
  * pytest really imported the copy (the module-identity test is part of every run and must pass);
  * the run exits 1 with tests collected (exit 2, 4 or 5 is a broken mutant, never a kill) and the named test
    is among the FAILED lines.

Before any mutant it runs the pristine copy through every named test and requires them all green, so a red can only
come from the mutation. Run from anywhere: python3 scripts/mutate_feature_verdict.py [--check-anchors] [--only ID]
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
GW = os.path.join(ROOT, "cli", "assets", "gateway")

# (id, anchor in the original, replacement, named test id). The anchor must occur exactly once.
VERDICT_MUTANTS = [
    ("min_elig_up", '"MIN_ELIG": 300,', '"MIN_ELIG": 400,', "KA_300_silent_inert"),
    ("min_seen_down", '"MIN_SEEN": 300,', '"MIN_SEEN": 200,', "BD_min_seen_299"),
    ("min_days_down", '"MIN_DAYS": 3,', '"MIN_DAYS": 1,', "BD_min_days_2"),
    ("sunset_days_down", '"SUNSET_DAYS": 7,', '"SUNSET_DAYS": 3,', "BD_sunset_days_6"),
    ("sunset_age_down", '"SUNSET_AGE_DAYS": 14,', '"SUNSET_AGE_DAYS": 5,', "BD_sunset_age_13"),
    ("plumb_share_up", '"PLUMB_SHARE": 0.5,', '"PLUMB_SHARE": 0.6,', "BD_plumb_share_exactly_half"),
    ("err_share_up", '"ERR_SHARE": 0.05,', '"ERR_SHARE": 0.06,', "BD_err_share_exactly_5pct"),
    ("work_share_up", '"WORK_SHARE": 0.8,', '"WORK_SHARE": 0.9,', "BD_work_share_exactly_80pct"),
    ("fire_min_down", '"FIRE_MIN": 20,', '"FIRE_MIN": 10,', "BD_fire_min_19"),
    ("effective_applied_down", '"EFFECTIVE_APPLIED": 100,', '"EFFECTIVE_APPLIED": 50,', "BD_effective_applied_99"),
    ("spend_negl_up", '"SPEND_NEGL": 0.001,', '"SPEND_NEGL": 0.002,', "BD_negligible_edge_exactly_0_1pct"),
    ("partial_plumb_up", '"PARTIAL_PLUMB": 0.3,', '"PARTIAL_PLUMB": 0.4,', "BD_partial_plumb_exactly_30pct"),
    ("tune_ms_up", '"OVERHEAD_TUNE_MS": 100.0,', '"OVERHEAD_TUNE_MS": 150.0,', "BD_tune_p95_100ms"),
    ("book_gap_up", '"BOOK_GAP": 0.2,', '"BOOK_GAP": 0.3,', "BD_book_gap_exactly_20pct"),
    ("loss_rows_up", '"LOSS_ROWS": 20,', '"LOSS_ROWS": 30,', "BD_loss_rows_20_spent_equals_avoided"),
    ("plumb_ge_to_gt", 'n.plumb / seen >= p["PLUMB_SHARE"]:\n        return "blocked',
     'n.plumb / seen > p["PLUMB_SHARE"]:\n        return "blocked', "BD_plumb_share_exactly_half"),
    ("work_ge_to_gt", 'n.S_work / n.n_elig >= p["WORK_SHARE"]', 'n.S_work / n.n_elig > p["WORK_SHARE"]',
     "BD_work_share_exactly_80pct"),
    ("negl_lt_to_le", 'n.s_hi < p["SPEND_NEGL"]', 'n.s_hi <= p["SPEND_NEGL"]', "BD_negligible_edge_exactly_0_1pct"),
    ("s_lo_ge_to_gt", 'n.s_lo >= p["SPEND_MARG"]', 'n.s_lo > p["SPEND_MARG"]', "BD_effective_s_lo_exactly_1pct"),
    ("swap_blocked_faulting",
     '    if n50 and n.plumb / seen >= p["PLUMB_SHARE"]:\n        return "blocked_plumbing", "fix_plumbing", "confirmed", [], [], False\n'
     '    if n50 and n.E / seen >= p["ERR_SHARE"]:\n        return "faulting", "investigate", "confirmed", [], [], False\n',
     '    if n50 and n.E / seen >= p["ERR_SHARE"]:\n        return "faulting", "investigate", "confirmed", [], [], False\n'
     '    if n50 and n.plumb / seen >= p["PLUMB_SHARE"]:\n        return "blocked_plumbing", "fix_plumbing", "confirmed", [], [], False\n',
     "OR_blocked_before_faulting"),
    ("swap_faulting_uninstrumented",
     '    if n50 and n.E / seen >= p["ERR_SHARE"]:\n        return "faulting", "investigate", "confirmed", [], [], False\n'
     '    if n50 and n.M / seen >= p["SILENT_SHARE"]:\n        return "uninstrumented", "fix_events", "confirmed", [], [], False\n',
     '    if n50 and n.M / seen >= p["SILENT_SHARE"]:\n        return "uninstrumented", "fix_events", "confirmed", [], [], False\n'
     '    if n50 and n.E / seen >= p["ERR_SHARE"]:\n        return "faulting", "investigate", "confirmed", [], [], False\n',
     "OR_faulting_before_uninstrumented"),
    ("booking_after_collecting", 'a_est_ok >= p["BOOK_MIN"] and', 'a_est_ok >= p["BOOK_MIN"] and seen >= p["MIN_SEEN"] and',
     "KA_booking_defect_not_sunset"),
    ("observer_ignores_o_zero", "(n.O_zero if n.observer else 0)", "0", "KA_observer_emitting_not_inert"),
    ("counters_only_after_few", 'if n.cls == "counters_only":', 'if n.cls == "counters_only" and n.A >= p["FIRE_MIN"]:',
     "OR_counters_only_before_few_applications"),
    ("few_after_net_negative", 'if n.A < p["FIRE_MIN"]:',
     'if n.A < p["FIRE_MIN"] and not (n.loss_rows >= p["LOSS_ROWS"] and n.tok_spent >= n.tok_avoided):',
     "OR_few_applications_before_net_negative"),
    ("sunset_ignores_age", '("min_age", n.age_days < p["SUNSET_AGE_DAYS"]),', '("min_age", False),',
     "KA_young_mode_is_not_sunset_candidate"),
    ("sunset_ignores_instr_v", '("instr_v", n.instr_v < INSTR_V_MIN)', '("instr_v", False)', "BD_sunset_needs_instr_v"),
    ("counts_identity_dropped", "outcomes != n.seen or ", "", "test_counts_that_do_not_add_up_block_the_sunset_flag"),
    ("zero_policy_obeyed", "return (v, None) if lo <= v <= hi else (None, \"out_of_range\")", "return (v, None)",
     "test_policies_that_would_divide_by_zero_are_refused_not_obeyed"),
    ("zero_bound_off_by_one", "1.0 - 0.05 ** (1.0 / k)", "1.0 - 0.05 ** (1.0 / (k + 1))",
     "test_cp_zero_upper_matches_the_design_table"),
    ("wording_says_saving", '"meaningful": "Estimated reduction of {spend}.', '"meaningful": "Estimated saving of {spend}.',
     "test_no_label_or_reason_contains_the_stem_sav_so_it_can_never_sit_beside_an_estimate"),
    ("min_chats_down", '"MIN_CHATS": 20,', '"MIN_CHATS": 10,', "BD_min_chats_19"),
    ("min_active_days_down", '"MIN_ACTIVE_DAYS": 3,', '"MIN_ACTIVE_DAYS": 1,', "BD_min_active_days_2"),
    ("sunset_chats_down", '"ELIG_CHATS_SUNSET": 30,', '"ELIG_CHATS_SUNSET": 20,', "BD_sunset_chats_29"),
    ("sunset_active_days_down", '"ACTIVE_DAYS_SUNSET": 5,', '"ACTIVE_DAYS_SUNSET": 3,', "BD_sunset_active_days_4"),
    ("chat_gate_dropped", 'or n.elig_chats < p["MIN_CHATS"] or', "or", "BD_min_chats_19"),
    ("calibration_ignored", '("uncalibrated", code == "negligible" and not n.calibrated)', '("uncalibrated", False)',
     "BD_negligible_uncalibrated_cannot_sunset"),
    ("unknown_actions_ignored", '("unknown_actions", n.unknown_actions > 0),', '("unknown_actions", False),',
     "BD_unknown_actions_block_the_sunset_flag"),
    ("codec_ignored", '("codec_v", n.codec_v != CODEC_V),', '("codec_v", False),',
     "BD_other_codec_version_blocks_the_sunset_flag"),
    ("booking_counts_not_ok_calls", "a_est_ok = min(n.A_est, max(n.A - n.A_not_ok, 0))", "a_est_ok = n.A_est",
     "BD_booking_429s_are_not_unbooked_rows_unrestricted_fold"),
    ("zero_bound_over_calls", '"u": _pct(cp_zero_upper(n.elig_chats))}))', '"u": _pct(cp_zero_upper(n.n_elig))}))',
     "test_ka_300_prints_the_exact_zero_event_bound"),
    ("rank_speed_edge", 'elif v["p95"] > SPEED_MAX_P95_MS:', 'elif v["p95"] >= SPEED_MAX_P95_MS:',
     "test_rank_speed_filters_on_overhead_and_sorts_by_tokens_per_ms"),
    ("rank_none_first", "(1, 0.0) if x is None else (0, -x)", "(-1, 0.0) if x is None else (0, -x)",
     "test_rank_balanced_sorts_by_s_lo_then_net_tokens_and_lists_the_rest_unranked"),
]

# Mutants of the other three pure modules: (target, id, anchor in the original, replacement, named test id).
OTHER_MUTANTS = [
    ("attribution_value", "lo_uses_the_highest_rate", 'lo_rate = min(min(s["cacheRead"], s["in"]) for s in sheets)',
     'lo_rate = max(min(s["cacheRead"], s["in"]) for s in sheets)', "test_window_and_long_context_sheets_are_read"),
    ("attribution_value", "hi_ignores_the_1h_write", 'hi_rate = max(max(s["in"], s["cacheWrite"], s["cacheWrite1h"]) for s in sheets)',
     'hi_rate = max(max(s["in"], s["cacheWrite"]) for s in sheets)', "test_known_answers_by_hand_for_opus_5"),
    ("attribution_value", "output_at_the_input_rate", 'rates = [s["out"] for s in sheets]', 'rates = [s["in"] for s in sheets]',
     "test_known_answers_by_hand_for_opus_5"),
    ("attribution_value", "unpriceable_reads_as_zero", 'return {"lo": None, "hi": None, "status": "unpriceable"}',
     'return {"lo": 0.0, "hi": 0.0, "status": "unpriceable"}', "test_a_missing_rate_or_an_unusable_input"),
    ("attribution_value", "bad_day_priced_at_today", "or not _valid_day(day):", ":", "test_a_bad_day_is_never_silently_priced_at_today"),
    ("attribution_value", "long_context_sheet_dropped",
     'sheets.append(pricing.rates_for(entry, input_tokens=float(lc["over"]) + 1.0))', "pass",
     "test_window_and_long_context_sheets_are_read_for_the_right_day"),
    ("attribution_value", "stored_basis_renamed", 'STORED_DOLLAR_BASES = ("cliff_counterfactual",)',
     'STORED_DOLLAR_BASES = ("cliff_counterfactual_v2",)', "test_stored_dollar_basis_names_are_tied_to_the_layer_stage"),
    ("attribution_value", "unpriced_not_counted", "            unpriced += 1\n", "            pass\n",
     "test_sum_intervals_counts_the_unpriced_instead_of_hiding_them"),
    ("attribution_classes", "survey_class_swapped", 'return "row_on_apply" if f.id in booked else "counters_only"',
     'return "counters_only" if f.id in booked else "row_on_apply"', "test_the_derivation_agrees_with_the_survey_table_by_id"),
    ("attribution_classes", "pre_inject_reclassified", '"pre_inject": ("row_blocked",', '"pre_inject": ("counters_only",',
     "test_the_derivation_agrees_with_the_survey_table_by_id"),
    ("attribution_classes", "unregistered_reads_as_observer", 'UNREGISTERED = {"books": "unregistered", "trait": "acting",',
     'UNREGISTERED = {"books": "unregistered", "trait": "observer",', "test_an_unregistered_or_garbage_id_is_a_safe_default"),
    ("attribution_classes", "success_bias_loses_its_routing_risk", '_RISK_ALWAYS = {"success_bias": "routing"}',
     '_RISK_ALWAYS = {"success_bias": "observer"}', "test_risk_and_token_class_rules"),
    ("attribution_classes", "unlisted_reason_is_workload", 'return _SKIP["reasons"].get(key, "unclassified")',
     'return _SKIP["reasons"].get(key, "workload")', "test_skip_reasons_file_loads_clean_and_classifies_the_required_reasons"),
    ("attribution_classes", "trim_loses_its_token_class", 'TOKEN_OVERRIDES = {"trim": ("cache_read", "layers.py"), ',
     'TOKEN_OVERRIDES = {', "test_risk_and_token_class_rules"),
    ("attribution_classes", "ast_diff_loses_its_token_class", '"ast_diff": ("cache_read", "ast_diff.py"), ', "",
     "test_risk_and_token_class_rules"),
    ("feature_verdict", "lab_overlay_clears_bad_input", 'blockers = [b for b in blockers if b == "bad_input"]', "blockers = []",
     "test_the_lab_overlay_overrides_exposure_gates_but_never_garbage_inputs"),
    ("attribution_harness", "source_not_cut", "    source = source[:SOURCE_HARD_CAP]\n", "",
     "test_the_source_is_cut_before_the_registry_ever_sees_it"),
    ("attribution_classes", "observer_rules_dropped", 'if f.id in measure_only or f.id in CLAMPED_ON or _OBSERVER_WORDING.search(f.summary or ""):',
     "if f.id in CLAMPED_ON:",
     "test_observers_by_structure_wording_and_clamp_are_listed_and_reviewed"),
    ("attribution_classes", "clamp_marker_changed", '("block_merge.py", "on is measured as shadow")', '("block_merge.py", "no such marker")',
     "test_overrides_and_clamps_name_real_ids_files_and_markers"),
    ("attribution_harness", "non_ascii_kept", "if c < 32 or c > 126:", "if c < 32:", "test_hostile_user_agents_are_bounded_total_and_fast"),
    ("attribution_harness", "sdk_keys_read_as_other", 'return "sdk" if key in _RULES["sdk_keys"] else "other"', 'return "other"',
     "test_x_cheaper_source_wins_through_the_brand_registry"),
    ("attribution_harness", "source_reported_as_a_rule", "return mapped, SRC_SOURCE", "return mapped, SRC_RULE_PREFIX + RULE_REGISTRY",
     "test_x_cheaper_source_wins_through_the_brand_registry"),
    ("attribution_harness", "unmatched_ua_is_echoed", "return \"other\", SRC_RULE_PREFIX + RULE_UNMATCHED",
     "return \"other\", SRC_RULE_PREFIX + ua[:12]", "test_nothing_of_the_raw_user_agent_or_source_is_ever_returned"),
    ("attribution_harness", "registry_token_ignored", "        if key:\n            return _closed_of_key(key), SRC_RULE_PREFIX + RULE_REGISTRY",
     "        if False:\n            return _closed_of_key(key), SRC_RULE_PREFIX + RULE_REGISTRY",
     "test_a_verified_registry_token_outranks_the_rules"),
    ("attribution_harness", "any_rule_id_accepted", '_RULE_ID = re.compile(r"^[a-z0-9_]{1,24}$")', '_RULE_ID = re.compile(r"^.{1,24}$")',
     "test_a_bad_rule_in_the_data_never_breaks_loading"),
    ("attribution_harness", "bad_pattern_raises", "        except re.error:", "        except KeyError:",
     "test_a_bad_rule_in_the_data_never_breaks_loading"),
]

TARGETS = {
    "feature_verdict": dict(src=os.path.join("app", "feature_verdict.py"), test=os.path.join("tests", "test_feature_verdict.py"),
                            env="CHEAPER_FV_UNDER_TEST", data=()),
    "attribution_value": dict(src=os.path.join("app", "attribution_value.py"), test=os.path.join("tests", "test_attribution_value.py"),
                              env="CHEAPER_UNDER_TEST_ATTRIBUTION_VALUE", data=()),
    "attribution_classes": dict(src=os.path.join("app", "attribution_classes.py"), test=os.path.join("tests", "test_attribution_classes.py"),
                                env="CHEAPER_UNDER_TEST_ATTRIBUTION_CLASSES", data=("skip_reasons.json",)),
    "attribution_harness": dict(src=os.path.join("app", "attribution_harness.py"), test=os.path.join("tests", "test_attribution_harness.py"),
                                env="CHEAPER_UNDER_TEST_ATTRIBUTION_HARNESS", data=("harness_ua.json",)),
}
IDENTITY = "test_module_under_test_is_the_expected_file"


def sha(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def pytest(target: str, module_path: str, selection: str) -> tuple:
    t = TARGETS[target]
    env = dict(os.environ, **{t["env"]: module_path})
    cmd = [sys.executable, "-m", "pytest", t["test"], "-k", selection, "-q", "-rf", "--tb=no", "-p", "no:cacheprovider", "--no-header"]
    done = subprocess.run(cmd, cwd=GW, env=env, capture_output=True, text=True, timeout=900)
    return done.returncode, done.stdout + done.stderr


def failed_names(out: str) -> list:
    return [m.group(1) for m in re.finditer(r"^FAILED\s+(\S+)", out, re.M)]


def all_mutants() -> list:
    return [("feature_verdict",) + m for m in VERDICT_MUTANTS] + OTHER_MUTANTS


def main(argv: list) -> int:
    originals = {n: open(os.path.join(GW, t["src"]), encoding="utf-8").read() for n, t in TARGETS.items()}
    before = {n: sha(os.path.join(GW, t["src"])) for n, t in TARGETS.items()}
    broken = 0
    mutants = all_mutants()
    for target, mid, anchor, repl, _name in mutants:
        n = originals[target].count(anchor)
        if n != 1 or anchor == repl:
            print("ANCHOR PROBLEM %-14s %-30s matches=%d" % (target, mid, n))
            broken += 1
    if "--check-anchors" in argv:
        print("mutants:", len(mutants), "anchor problems:", broken)
        return 1 if broken else 0
    if broken:
        return 1
    only = argv[argv.index("--only") + 1] if "--only" in argv else None
    killed, survived, work = 0, [], tempfile.mkdtemp(prefix="attr-mut-")
    try:
        for target, t in TARGETS.items():
            names = sorted({m[4] for m in mutants if m[0] == target} | {IDENTITY})
            pristine_dir = os.path.join(work, "pristine_" + target)
            os.makedirs(pristine_dir)
            pristine = os.path.join(pristine_dir, os.path.basename(t["src"]))
            shutil.copyfile(os.path.join(GW, t["src"]), pristine)
            for d in t["data"]:
                shutil.copyfile(os.path.join(GW, "app", d), os.path.join(pristine_dir, d))
            code, out = pytest(target, pristine, " or ".join(names))
            print("control %-20s exit %d | %s" % (target, code, out.strip().splitlines()[-1] if out.strip() else "no output"))
            if code != 0 or "passed" not in out or failed_names(out):
                print(out[-2000:])
                return 1
        for target, mid, anchor, repl, name in mutants:
            if only and mid != only:
                continue
            t = TARGETS[target]
            mdir = os.path.join(work, "m_" + mid)
            os.makedirs(mdir)
            path = os.path.join(mdir, os.path.basename(t["src"]))
            mutated = originals[target].replace(anchor, repl, 1)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(mutated)
            for d in t["data"]:
                shutil.copyfile(os.path.join(GW, "app", d), os.path.join(mdir, d))
            if hashlib.sha256(mutated.encode("utf-8")).hexdigest() == before[target]:
                print("NOT MUTATED %s" % mid)
                survived.append(mid)
                continue
            code, out = pytest(target, path, name + " or " + IDENTITY)
            red = failed_names(out)
            ok = code == 1 and any(name in f for f in red) and not any(IDENTITY in f for f in red) \
                and re.search(r"\d+ (failed|passed)", out) is not None
            print("%-6s %-20s %-36s exit=%d named=%s failed=%d" % ("KILLED" if ok else "ALIVE", target, mid, code, name, len(red)))
            if ok:
                killed += 1
            else:
                survived.append(mid)
        unchanged = all(sha(os.path.join(GW, t["src"])) == before[n] for n, t in TARGETS.items())
        print("original sha256 unchanged for every module: %s" % unchanged)
        print("mutants: %d killed: %d survived: %s" % (len(mutants) if not only else 1, killed, survived or "none"))
        return 0 if (unchanged and not survived) else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
