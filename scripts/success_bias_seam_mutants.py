#!/usr/bin/env python3
"""Negative controls for the success_bias seam (docs/infra-savings/2026-12-20-success-bias.md).

Each guard line of the seam is broken in a SCRATCH COPY of the gateway (the tree is never edited), the
named test in tests/test_success_bias_seam.py must go red, and the unmutated copy must be green first.
Exit 0 only when every mutant is killed and every anchor matched exactly once.

Usage: python3 scripts/success_bias_seam_mutants.py [<gateway-dir>]   (run it through heavy-run)"""
import os
import shutil
import subprocess
import sys
import tempfile

GW = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else
                     os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway"))
T = "tests/test_success_bias_seam.py"

MUTANTS = [
    ("router: drop `not hard`", "app/router.py",
     "bias_tier in TIERS and not hard\n", "bias_tier in TIERS\n",
     "test_bias_never_overrides_an_auto_escalate_classification"),
    ("router: drop the triage exclusion", "app/router.py",
     "            and triage_tier not in TIERS and _rank(tier) - _rank(bias_tier) == 1):",
     "            and _rank(tier) - _rank(bias_tier) == 1):",
     "test_bias_never_overrides_a_triage_verdict"),
    ("router: allow any step (up included)", "app/router.py",
     "_rank(tier) - _rank(bias_tier) == 1):", "_rank(tier) != _rank(bias_tier)):",
     "test_bias_never_raises_a_tier"),
    ("router: bias block removed", "app/router.py",
     "        tier = bias_tier\n", "        pass\n",
     "test_bias_moves_a_moderate_request_exactly_one_step_down"),
    ("router: bias applied after the min_tier floor", "app/router.py",
     "        floor = min_tier\n\n    # --- The DOLLAR ceiling",
     "        floor = min_tier\n    if bias_tier in TIERS and not hard and triage_tier not in TIERS:\n"
     "        tier = bias_tier\n\n    # --- The DOLLAR ceiling",
     "test_the_min_tier_floor_still_wins"),
    ("seam: swallow a fault in decide itself", "app/success_bias.py",
     "        if not memo:\n            raise\n", "        if not memo:\n            return None, None\n",
     "test_a_fault_in_decide_itself_still_propagates"),
    ("seam: no guard around route", "app/success_bias.py",
     "    try:\n        return route(body, decide_fn=once, **kw)\n    except Exception:\n        if not memo:",
     "    if True:\n        return route(body, decide_fn=once, **kw)\n    if False:\n        if not memo:",
     "test_a_fault_in_the_mode_read_serves_the_unbiased_decision_and_is_counted"),
    ("seam: off computes decide twice", "app/success_bias.py",
     "            if not memo:\n                memo.append(decide_fn())\n            return memo[0]",
     "            memo.append(decide_fn())\n            return decide_fn(bias_tier=None)",
     "test_the_seam_off_calls_decide_once_with_the_handlers_own_arguments"),
    ("route: shadow serves the probe", "app/success_bias.py",
     "    if mode == \"shadow\":\n        return base,", "    if mode == \"shadow\":\n        return probe,",
     "test_shadow_never_biases_and_writes_no_label"),
    ("route: critical class not excluded", "app/success_bias.py",
     "    if cls in tc.CRITICAL or cls in (tc.DEFAULT, \"unknown\"):",
     "    if cls in (tc.DEFAULT, \"unknown\"):",
     "test_ineligible_requests_are_served_the_unbiased_decision"),
    ("store: arm statement for every insert", "app/learning_store.py",
     "            if row is None and arm is None:", "            if row is None and False:",
     "test_an_unlabelled_turn_on_an_unmigratable_old_file_still_records"),
    ("store: no migration", "app/learning_store.py",
     "            self._migrate(c)\n", "            pass\n",
     "test_a_database_from_a_schema_without_arm_is_migrated_and_keeps_its_rows"),
    ("app: decide_fn drops the bias keyword", "app/app.py",
     "models=anthropic_models, **kw),", "models=anthropic_models),",
     "test_handler_bias_arm_forwards_the_cheaper_model_and_labels_the_turn"),
    ("app: arm not passed to the store", "app/app.py",
     "effort=effort, arm=getattr(_sb_plan, \"arm\", None))", "effort=effort)",
     "test_handler_bias_arm_forwards_the_cheaper_model_and_labels_the_turn"),
]


def run(root, k):
    env = dict(os.environ, CHEAPER_FEATURES_FILE="/nonexistent/cheaper-features.json")
    p = subprocess.run([sys.executable, "-m", "pytest", T, "-q", "-p", "no:cacheprovider", "--no-header",
                        "-k", k, "-x"], cwd=root, env=env, capture_output=True, text=True)
    last = [l for l in p.stdout.splitlines() if l.strip()][-1] if p.stdout.strip() else p.stderr[-200:]
    return p.returncode, last


def main():
    tmp = tempfile.mkdtemp(prefix="sbmut-", dir=os.environ.get("TMPDIR"))
    try:
        root = os.path.join(tmp, "gw")
        shutil.copytree(GW, root, ignore=shutil.ignore_patterns("__pycache__", "*.db", ".pytest_cache"))
        bad = 0
        for name, rel, old, new, k in MUTANTS:
            path = os.path.join(root, rel)
            src = open(path).read()
            n = src.count(old)
            if n != 1:
                print(f"ANCHOR {n}x  {name}")
                bad += 1
                continue
            rc0, l0 = run(root, k)
            open(path, "w").write(src.replace(old, new))
            rc1, l1 = run(root, k)
            open(path, "w").write(src)
            ok = rc0 == 0 and rc1 != 0
            bad += 0 if ok else 1
            print(f"{'RED ' if ok else 'FAIL'}  {name}  [{k}]\n      clean: {l0}\n      mutant: {l1}")
        print(f"mutants: {len(MUTANTS)}, not killed or bad anchor: {bad}")
        return 1 if bad else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
