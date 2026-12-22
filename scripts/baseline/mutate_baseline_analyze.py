#!/usr/bin/env python3
"""Mutation check for scripts/baseline/baseline_analyze.py: break one line at a time, expect the named tests red.

For each mutant: the old text must occur exactly once in the analyzer (a precondition, not a result), the mutated
copy goes to a temp dir, and the named tests of cli/assets/gateway/tests/test_baseline_analyze.py run against it
through BASELINE_ANALYZE_PATH. A mutant is KILLED when EVERY named test is among the failures. The control (no
mutation, the same named tests) must run all of them and pass, or nothing below is trusted. The original analyzer is
hashed (sha256) before and after and must be byte-identical at the end: the driver only ever edits copies.
Stdlib only. Exit 1 on a survivor, 2 on an unclean control or a changed original.

  mutate_baseline_analyze.py [--check] [--only N]
"""

import hashlib
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCRIPT = os.path.join(ROOT, "scripts", "baseline", "baseline_analyze.py")
TESTS = os.path.join(ROOT, "cli", "assets", "gateway", "tests", "test_baseline_analyze.py")
F, I, K, R, P, L, S = ("FeatureTests", "InstrumentTests", "KnownAnswerTests", "RefusalTests", "PricingTests",
                       "LabelRuleTests", "SimulationTests")

MUTANTS = [
    ("flip the sign of the paired difference", "append(math.log(cx) - math.log(ca))", "append(math.log(ca) - math.log(cx))",
     [F + ".test_a_planted_saving_is_confirmed_with_the_right_sign", F + ".test_a_planted_cost_increase_is_contradicted_not_confirmed"]),
    ("drop Holm", "        adj[i] = running\n", "        adj[i] = pvals[i]\n",
     [K + ".test_holm_known_answer", F + ".test_holm_adjusts_across_the_feature_family",
      S + ".test_family_wise_error_over_four_null_features_stays_under_the_bound"]),
    ("drop the cache-split refusal", 'return "missing_cache_split" if k in CACHE_KEYS else "run_row_invalid"', "continue",
     [R + ".test_bundle_missing_cache_split_refuses_a_cost_claim", R + ".test_one_run_with_a_null_cache_field_is_enough_to_refuse"]),
    ("loosen the null band tenfold", "ok = abs(ratio - 1.0) <= band", "ok = abs(ratio - 1.0) <= band * 10",
     ["InstrumentTests.test_aa_arm_outside_the_null_band_marks_instrument_invalid",
      "InstrumentTests.test_direct_versus_gateway_beyond_noise_is_invalid"]),
    ("skip the manifest hash check", "if runs and not set(row_shas) & set(hashes):", "if False and runs and not set(row_shas) & set(hashes):",
     [R + ".test_manifest_hash_mismatch_refuses"]),
    ("swap the pairing", "x, a = rx[key], ra[key]", "x, a = rx[key], ra[keys[(keys.index(key) + 7) % len(keys)]]",
     [F + ".test_pairing_is_by_task_and_repetition_not_by_position"]),
    ("known harm accepted with any sign", 'ok = st["ci"] is not None and st["ci"][0] > 0.0', 'ok = st["ci"] is not None',
     [I + ".test_known_harm_not_seen_or_with_the_wrong_sign_is_invalid"]),
    ("the gate reads the point estimate, not the lower bound", 'status = "pass" if lo > -margin else "fail"', 'status = "pass" if d > -margin else "fail"',
     [F + ".test_the_gate_demands_proof_so_a_small_sample_does_not_pass_it"]),
    ("cost per success no longer guards a saving", 'if cps.get("ratio") is not None and cps["ratio"] < 1.0:', "if True:",
     [F + ".test_saving_cost_by_failing_is_not_a_saving"]),
    ("routing neutrality fraction ignored", 'v["routing_neutral_frac"] is None or v["routing_neutral_frac"] >= params["neutrality_min"]', "True",
     [I + ".test_routing_neutrality_needs_ninety_nine_percent_in_every_arm"]),
    ("token reconciliation tolerance ignored", '"pass" if worst_gw and all(v <= tol for v in worst_gw.values()) else "fail"',
     '"pass" if worst_gw else "fail"', [I + ".test_gateway_tokens_must_reconcile_with_the_provider_within_tolerance"]),
    ("calibration flags swapped", 'flag = "overstated" if ratio < params["cal_low"] else ("understated" if ratio > params["cal_high"] else "ok")',
     'flag = "understated" if ratio < params["cal_low"] else ("overstated" if ratio > params["cal_high"] else "ok")',
     [F + ".test_calibration_ratio_flags_overstated_and_understated_estimates"]),
    ("labels are issued even when the instrument is invalid", '        if instrument_ok:\n            r["label"], r["label_reasons"] = decide_label(r, params, alpha)',
     '        if True:\n            r["label"], r["label_reasons"] = decide_label(r, params, alpha)',
     [I + ".test_aa_arm_outside_the_null_band_marks_instrument_invalid"]),
    ("the permutation second opinion cannot veto", 'cost["p_holm_perm"] <= alpha * params["concordance"])\n', "True)\n",
     [L + ".test_permutation_second_opinion_can_veto_a_bootstrap_result"]),
    ("cache write 5m priced as the 1h class", 'cache_create_5m=tok["cache_c5"]', 'cache_create_5m=tok["cache_c1"]',
     [P + ".test_tokens_are_priced_class_by_class_with_the_repo_catalog"]),
    ("an incomplete block stays in the other comparisons", '    return sorted(k for k in rx if k in ra and k in ds["complete_blocks"])',
     "    return sorted(k for k in rx if k in ra)",
     ["IntentionToTreatTests.test_an_incomplete_block_is_dropped_whole_from_every_comparison",
      F + ".test_runs_that_did_not_complete_are_dropped_from_both_arms_of_a_pair"]),
    ("aborted runs leave the spend", '"billed_usd": sum(r["cost"] for r in all_runs)', '"billed_usd": sum(r["cost"] for r in all_runs if r["ok"])',
     ["IntentionToTreatTests.test_aborted_runs_stay_in_the_report_as_aborted_and_in_the_spend"]),
    ("a re-run is accepted for any reason", 'if x.get("infra_code") not in allowed or x.get("seed") != final.get("seed")', "if False",
     ["IntentionToTreatTests.test_a_rerun_needs_a_listed_infrastructure_code_and_the_same_seed"]),
    ("superseded attempts are not kept", "superseded.append(slot[key])", "pass",
     ["IntentionToTreatTests.test_a_rerun_needs_a_listed_infrastructure_code_and_the_same_seed"]),
    ("the manifests register is not checked",
     'ok = len(mine) == 1 and _num(mine[0].get("registered_at")) and first is not None and mine[0]["registered_at"] <= first', "ok = True",
     ["ManifestRegisterTests.test_the_manifest_must_be_registered_before_the_first_call"]),
    ("other manifests leave the started spend", "total += rec", "total += 0",
     ["ManifestRegisterTests.test_every_manifest_started_is_listed_with_its_spend"]),
    ("A1 and A2 may differ in cache-read share", "ok = abs(sa1 - sa2) <= tol", "ok = True",
     ["ProtocolInstrumentTests.test_a1_and_a2_must_have_the_same_cache_read_share"]),
    ("a prefix edit still gets a token calibration", 'billed_only = prefix in ("tools", "system")', "billed_only = False",
     ["LabScopeTests.test_a_prefix_edit_is_judged_on_billed_cost_only"]),
    ("A0 counted as two usage sources", '"usage_sources": 1 if kind == "direct" else 2', '"usage_sources": 2',
     ["ProtocolInstrumentTests.test_a0_has_a_single_usage_source_and_the_report_says_so"]),
    ("the lab wording is changed", 'LAB_WORDING = "on lab tasks built to trigger it, not on your traffic"', 'LAB_WORDING = "measured"',
     ["LabScopeTests.test_the_lab_record_says_where_it_was_measured_and_how_often_it_did_not_fire"]),
    ("tasks the feature did not fire on are not counted", 'if v[1] / v[0] < params["fire_min_frac"])', "if False)",
     ["LabScopeTests.test_the_lab_record_says_where_it_was_measured_and_how_often_it_did_not_fire"]),
    ("a failed positive control still gets a cost label", 'if not pc["pass"]:\n        return "fails_positive_control", [pc["status"]]', "if False:\n        pass",
     [L + ".test_label_rules_on_handmade_records", F + ".test_a_feature_that_never_fires_fails_its_positive_control"]),
]


def sha(path):
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def run(path, names):
    env = dict(os.environ, BASELINE_ANALYZE_PATH=path)
    p = subprocess.run([sys.executable, "-I", TESTS] + names, env=env, capture_output=True, text=True, timeout=900)
    ran = re.search(r"Ran (\d+) tests?", p.stderr)
    return int(ran.group(1)) if ran else 0, set(re.findall(r"^(?:FAIL|ERROR): (\w+)", p.stderr, re.M)), p.returncode


def main(argv):
    before = sha(SCRIPT)
    with open(SCRIPT, encoding="utf-8") as fh:
        src = fh.read()
    bad = [(i, m[0], src.count(m[1])) for i, m in enumerate(MUTANTS, 1) if src.count(m[1]) != 1]
    for i, name, n in bad:
        print("%2d PRECONDITION %s: the old text occurs %d times" % (i, name, n))
    if "--check" in argv:
        print("anchors: %d of %d occur exactly once" % (len(MUTANTS) - len(bad), len(MUTANTS)))
        return 1 if bad else 0
    if bad:
        return 2
    only = int(argv[argv.index("--only") + 1]) if "--only" in argv else None
    all_names = sorted({n for m in MUTANTS for n in m[3]})
    ran, failed, code = run(SCRIPT, all_names)
    print("control: ran %d of %d named tests, failed %s, exit %d" % (ran, len(all_names), sorted(failed), code))
    if ran < len(all_names) or failed or code:
        print("control is not clean: no mutant result can be trusted")
        return 2
    survivors = 0
    with tempfile.TemporaryDirectory() as d:
        for i, (name, old, new, want) in enumerate(MUTANTS, 1):
            if only and i != only:
                continue
            path = os.path.join(d, "mutant_%d.py" % i)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src.replace(old, new))
            if sha(path) == before:
                print("%2d NOT MUTATED %s" % (i, name))
                survivors += 1
                continue
            ran, failed, _ = run(path, want)
            missing = [w.split(".")[-1] for w in want if w.split(".")[-1] not in failed]
            print("%2d %-9s %s (ran %d, red: %s%s)" % (i, "SURVIVED" if missing else "KILLED", name, ran, sorted(failed),
                                                       ", still green: %s" % missing if missing else ""))
            survivors += bool(missing)
    after = sha(SCRIPT)
    print("original analyzer sha256 %s: %s" % ("unchanged" if after == before else "CHANGED", after))
    print("%d mutants, %d survivors" % (len(MUTANTS) if not only else 1, survivors))
    return 1 if survivors else (0 if after == before else 2)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
