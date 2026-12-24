#!/usr/bin/env python3
"""Mutation check for cli/assets/gateway/app/pre_inject.py: break one line at a time, require the NAMED test to fail.

Run through heavy-run (it spawns pytest once per mutant, so it is one heavy job):
  heavy-run.py --local --reason "<why>" -- python3 scripts/mutation_pre_inject.py

It works on a temporary copy of gateway/app and the pre_inject test, so the real files are never touched.
Exit 0 only when the unmutated baseline passes, every anchor occurs exactly once, every mutant is killed, and
each mutant is killed by the test(s) it names. A survivor, or a kill by the wrong test, exits 1.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GW = os.path.normpath(os.path.join(HERE, "..", "cli", "assets", "gateway"))
SRC = "app/pre_inject.py"

# (name, old text that must occur exactly once, new text, tests that must fail)
MUTANTS = [
    ("allowlist_gains_bash", 'ALLOWLIST = frozenset({"Read", "Glob", "Grep"})',
     'ALLOWLIST = frozenset({"Read", "Glob", "Grep", "Bash"})',
     ["test_the_shared_contract", "test_a_prediction_of_a_non_allowlisted_tool"]),
    ("epoch_bump_removed", "            self.valid.clear()                  # the epoch bump: nothing before this can be trusted",
     "            pass", ["test_one_mutating_call_invalidates", "test_a_read_after_an_edit_is_invalidated"]),
    ("mixed_turn_holds_results", "            if not mutating:", "            if True:", ["test_a_mixed_turn_holds_nothing"]),
    ("error_result_held", "                if err:\n", "                if False:\n", ["test_an_error_result_is_never_held"]),
    ("threshold_zero", "THRESHOLD = 0.6 ", "THRESHOLD = 0.0 ", ["test_a_weak_pattern_stays_below_the_threshold"]),
    ("confidence_uncalibrated", "(h + 1) / (n + 2)", "1.0",
     ["test_a_weak_pattern_stays_below_the_threshold", "test_derived_rule_known_answer"]),
    ("no_dedupe", "            if k in self._scored:", "            if False:",
     ["test_a_turn_is_scored_once_however_often"]),
    ("outcome_redundant_swapped", '        return "redundant"', '        return "overridden"',
     ["test_outcome_of_reads_only_the_next_turn"]),
    ("tracker_ge", "        if r is not None and r > ERR_LIMIT:", "        if r is not None and r >= ERR_LIMIT:",
     ["test_on_tracker_latches"]),
    ("tracker_no_latch", "            self.disabled.add(tool)\n",
     "            self.disabled.add(tool)\n        else:\n            self.disabled.discard(tool)\n",
     ["test_on_tracker_latches"]),
    ("cache_control_ignored", '        if body.get("cache_control"):', "        if False:", ["test_stand_down_reasons"]),
    ("thinking_ignored", "        if lk.has_thinking(body):", "        if False:", ["test_stand_down_reasons"]),
    ("context_management_ignored", '        elif isinstance(body.get("context_management"), dict):',
     "        elif False:", ["test_stand_down_reasons"]),
    ("body_copied", "        return body, PreInjectCtx(mode, plan, scored, counted)",
     "        return (dict(body) if isinstance(body, dict) else body), PreInjectCtx(mode, plan, scored, counted)",
     ["test_would_hint_only_after", "test_on_is_the_same_as_shadow"]),
    ("row_claims_tokens", "record_event(LAYER, tokens_avoided=0, tokens_spent=0,",
     "record_event(LAYER, tokens_avoided=POINTER_TOKENS, tokens_spent=0,",
     ["test_no_prompt_text_reaches_an_event_or_a_row"]),
    ("shift_sign", "shift = (w - r) if (w is not None and r is not None) else None",
     "shift = (r - w) if (w is not None and r is not None) else None",
     ["test_breakeven_with_a_fixed_rate_card", "test_breakeven_matches_the_real_catalog"]),
    ("derived_accepts_many_paths", 'if len(paths) == 1 else None', 'if len(paths) >= 1 else None',
     ["test_derived_needs_exactly_one_named_path"]),
    ("derived_reads_errors", 'if c.tool in ("Glob", "Grep") and text and not err:',
     'if c.tool in ("Glob", "Grep") and text:', ["test_derived_needs_exactly_one_named_path"]),
    ("window_fed_by_every_class", 'if tr.call.tool in ALLOWLIST and tr.klass == "history":',
     "if tr.call.tool in ALLOWLIST:", ["test_a_new_path_needs_execution"]),
    ("reverify_rule_dead", "            if c.tool in PATH_MUTATORS and c.path:", "            if False:",
     ["test_a_read_after_an_edit_is_invalidated"]),
    ("time_budget_ignored", "if deadline is not None and (n & 31) == 31 and time.perf_counter() > deadline:",
     "if False:", ["test_a_pass_past_the_time_budget"]),
    ("target_hits_not_counted", "            st[2] += 1 if (c.target and c.target in targets) else 0",
     "            st[2] += 0", ["test_derived_rule_known_answer"]),
    ("unpriced_not_checked", '        if be.get("p_star") is None:', "        if False:",
     ["test_unpriced_model_is_reported_not_guessed"]),
    ("auto_disable_ignored", "        if live.call.tool in self.on.disabled:", "        if False:",
     ["test_net_negative_and_auto_disabled"]),
]


def stage(tmp: str, old: str = "", new: str = "") -> None:
    shutil.copytree(os.path.join(GW, "app"), os.path.join(tmp, "app"), ignore=shutil.ignore_patterns("__pycache__"))
    os.makedirs(os.path.join(tmp, "tests"))
    for f in ("conftest.py", "test_pre_inject.py"):
        shutil.copy(os.path.join(GW, "tests", f), os.path.join(tmp, "tests", f))
    if old:
        p = os.path.join(tmp, SRC)
        text = open(p, encoding="utf-8").read()
        if text.count(old) != 1:
            raise SystemExit(f"anchor occurs {text.count(old)} times, need exactly 1: {old[:60]!r}")
        mutated = text.replace(old, new)
        if mutated == text or new not in mutated:
            raise SystemExit(f"mutation did not land: {old[:60]!r}")
        open(p, "w", encoding="utf-8").write(mutated)


def run_pytest(tmp: str) -> tuple:
    r = subprocess.run([sys.executable, "-m", "pytest", "tests/test_pre_inject.py", "-q", "-p", "no:cacheprovider",
                        "-rf", "--no-header"], cwd=tmp, capture_output=True, text=True, timeout=900)
    out = r.stdout + r.stderr
    failed = re.findall(r"^FAILED tests/test_pre_inject\.py::(\S+)", out, re.M)
    m = re.search(r"(\d+) passed", out)
    return r.returncode, failed, int(m.group(1)) if m else 0, out


def main() -> int:
    bad = 0
    tmp = tempfile.mkdtemp(prefix="pi-mut-")
    try:
        base = os.path.join(tmp, "base")
        stage(base)
        rc, failed, passed, out = run_pytest(base)
        print(f"baseline: rc={rc} passed={passed} failed={len(failed)}", flush=True)
        if rc != 0 or failed or passed < 25:
            print(out[-3000:])
            return 1
        for i, (name, old, new, expect) in enumerate(MUTANTS):
            d = os.path.join(tmp, f"m{i}")
            stage(d, old, new)
            rc, failed, _, out = run_pytest(d)
            hit = [e for e in expect if any(e in f for f in failed)]
            if rc == 0:
                verdict = "SURVIVED"
            elif len(hit) == len(expect):
                verdict = "KILLED"
            else:
                verdict = "KILLED-BY-OTHER"
            if verdict != "KILLED":
                bad += 1
            print(f"{verdict:16s} {name:28s} failed={len(failed):2d} named={len(hit)}/{len(expect)}", flush=True)
            shutil.rmtree(d, ignore_errors=True)
        print(f"{len(MUTANTS) - bad} of {len(MUTANTS)} mutants killed by the test that names them")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
