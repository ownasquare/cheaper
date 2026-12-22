#!/usr/bin/env python3
"""Mutation driver for the verdict engine (policy v1).

Each mutant edits ONE threshold, one comparison or one ladder-order line in a COPY of
cli/assets/gateway/app/feature_verdict.py, loads that copy into tests/test_feature_verdict.py through
CHEAPER_FV_UNDER_TEST, and requires the NAMED test to go red. The original file is never touched: its sha256 is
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
SRC = os.path.join(GW, "app", "feature_verdict.py")
TEST = os.path.join("tests", "test_feature_verdict.py")
IDENTITY = "test_module_under_test_is_the_expected_file"
SW = "seen_on=300"

# (id, anchor in the original, replacement, named test id). The anchor must occur exactly once.
MUTANTS = [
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
    ("booking_after_collecting", 'and n.A_est >= p["BOOK_MIN"] and', 'and n.A_est >= p["BOOK_MIN"] and seen >= p["MIN_SEEN"] and',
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
    ("wording_says_saved", "is estimated to save {spend}", "is estimated saved {spend}",
     "test_the_word_saved_never_appears_in_any_label_or_reason"),
    ("rank_speed_edge", 'elif v["p95"] > SPEED_MAX_P95_MS:', 'elif v["p95"] >= SPEED_MAX_P95_MS:',
     "test_rank_speed_filters_on_overhead_and_sorts_by_tokens_per_ms"),
    ("rank_none_first", "(1, 0.0) if x is None else (0, -x)", "(-1, 0.0) if x is None else (0, -x)",
     "test_rank_balanced_sorts_by_s_lo_then_net_tokens_and_lists_the_rest_unranked"),
]


def sha(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def pytest(module_path: str, selection: str) -> tuple:
    env = dict(os.environ, CHEAPER_FV_UNDER_TEST=module_path)
    cmd = [sys.executable, "-m", "pytest", TEST, "-k", selection, "-q", "-rf", "--tb=no", "-p", "no:cacheprovider",
           "--no-header"]
    done = subprocess.run(cmd, cwd=GW, env=env, capture_output=True, text=True, timeout=900)
    return done.returncode, done.stdout + done.stderr


def failed_names(out: str) -> list:
    return [m.group(1) for m in re.finditer(r"^FAILED\s+(\S+)", out, re.M)]


def main(argv: list) -> int:
    original = open(SRC, encoding="utf-8").read()
    before = sha(SRC)
    broken = 0
    for mid, anchor, repl, _name in MUTANTS:
        n = original.count(anchor)
        if n != 1 or anchor == repl:
            print("ANCHOR PROBLEM %-28s matches=%d" % (mid, n))
            broken += 1
    if "--check-anchors" in argv:
        print("mutants:", len(MUTANTS), "anchor problems:", broken)
        return 1 if broken else 0
    if broken:
        return 1
    only = argv[argv.index("--only") + 1] if "--only" in argv else None
    work = tempfile.mkdtemp(prefix="fv-mut-")
    try:
        pristine = os.path.join(work, "pristine_feature_verdict.py")
        shutil.copyfile(SRC, pristine)
        names = sorted({m[3] for m in MUTANTS} | {IDENTITY})
        code, out = pytest(pristine, " or ".join(names))
        print("control (pristine copy): exit %d | %s" % (code, out.strip().splitlines()[-1] if out.strip() else "no output"))
        if code != 0 or "passed" not in out or failed_names(out):
            print(out[-2000:])
            return 1
        killed, survived = 0, []
        for mid, anchor, repl, name in MUTANTS:
            if only and mid != only:
                continue
            mutated = original.replace(anchor, repl, 1)
            path = os.path.join(work, "mutant_%s.py" % mid)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(mutated)
            if hashlib.sha256(mutated.encode("utf-8")).hexdigest() == before:
                print("NOT MUTATED %s" % mid)
                survived.append(mid)
                continue
            code, out = pytest(path, name + " or " + IDENTITY)
            red = failed_names(out)
            ok = code == 1 and any(name in f for f in red) and not any(IDENTITY in f for f in red) \
                and re.search(r"\d+ (failed|passed)", out) is not None
            print("%-6s %-28s exit=%d named=%s failed=%d" % ("KILLED" if ok else "ALIVE", mid, code, name, len(red)))
            if ok:
                killed += 1
            else:
                survived.append(mid)
        after = sha(SRC)
        print("original sha256 unchanged: %s" % (after == before))
        print("mutants: %d killed: %d survived: %s" % (len(MUTANTS) if not only else 1, killed, survived or "none"))
        return 0 if (after == before and not survived) else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
