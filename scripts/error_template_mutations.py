#!/usr/bin/env python3
"""Mutation check for error_template: break the line a named test reads, and require that test to go red.

Copies cli/assets/gateway to a temp directory, runs the whole test file once UNMUTATED (the control: it must be
green), then for each mutant rewrites one line in the copy's error_template.py and runs ONLY the named test. A
mutant that leaves its test green is a SURVIVOR and the script exits 1. The repository is never edited.

Run it through heavy-run:  heavy-run.py --local --reason "..." -- python3 scripts/error_template_mutations.py
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
GW = os.path.join(ROOT, "cli", "assets", "gateway")
FILE = "tests/test_error_template.py"

# (name, the exact text to break, what to put there, the test that must go red)
MUTANTS = [
    ("two_occurrences_enough", "MIN_SEEN = 3", "MIN_SEEN = 2", "test_two_occurrences_are_not_enough"),
    ("no_rebuild_check", "if apply_pairs(target_text, pairs) != this_text:", "if False:",
     "test_a_value_inside_another_field_is_not_reconstructable"),
    ("ambiguity_ignored", 'if pairs.get(old, new) != new:', "if False:",
     "test_a_value_inside_another_field_is_not_reconstructable"),
    ("pair_cap_ignored", "if len(pairs) > MAX_PAIRS:", "if False:",
     "test_a_value_inside_another_field_is_not_reconstructable"),
    ("newest_not_kept", '"keep_newest" if (keep_newest and i == last_in_latest)', '"keep_newest" if (False and i == last_in_latest)',
     "test_the_newest_error_is_kept_in_full_by_default"),
    ("is_error_not_skipped", '"is_error_latest" if (skip_is_error and b.is_error)', '"is_error_latest" if (False and b.is_error)',
     "test_an_is_error_result_on_the_latest_turn_is_skipped"),
    ("shadow_rewrites", 'if (can_rewrite and edits) else body', "if edits else body",
     "test_shadow_returns_the_same_object_and_counts_both_policies"),
    ("memo_ignored", 'use_memo=can_rewrite,', "use_memo=False,", "test_a_resent_history_rewrites_to_the_same_bytes"),
    ("memo_never_written", "_MEMO.put(b.key, tgt)", "pass", "test_a_resent_history_rewrites_to_the_same_bytes"),
    ("secrets_not_checked", "elif _SECRET_RE.search(text):", "elif False:", "test_a_credential_shaped_block_is_never_rewritten"),
    ("net_gate_removed", "/ CHARS_PER_TOKEN < MIN_NET_TOKENS:", "/ CHARS_PER_TOKEN < -1:",
     "test_the_net_gate_keeps_a_rewrite_that_does_not_pay_for_itself_out"),
    ("context_management_ignored", 'if body.get("context_management"):', "if False:",
     "test_a_body_with_context_management_stands_down"),
    ("thinking_ignored", 'can_rewrite = (m == "on") and (allow_thinking or not thinking)', 'can_rewrite = (m == "on")',
     "test_thinking_in_play_stands_the_layer_down_and_is_counted"),
    ("length_cap_ignored", "if len(t) > MAX_BLOCK_CHARS:", "if False:", "test_a_block_over_the_length_cap_is_skipped"),
    ("char_budget_ignored", "if chars > CHAR_BUDGET:", "if False:", "test_blocks_past_the_char_budget_stay_literal"),
    ("explicit_mode_ignores_kill", '{"all", "1", "true", "yes", LAYER}:\n        return "off"\n    return mode',
     '{"all", "1", "true", "yes", LAYER} and False:\n        return "off"\n    return mode',
     "test_the_kill_switches_turn_the_layer_off"),
    ("errors_raise", "except Exception as exc:", "except KeyError as exc:", "test_an_internal_error_is_counted_and_never_raised"),
]


def run_pytest(cwd, target):
    p = subprocess.run([sys.executable, "-m", "pytest", target, "-q", "-p", "no:cacheprovider"], cwd=cwd,
                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=600)
    return p.returncode, p.stdout


def main():
    tmp = tempfile.mkdtemp(prefix="et-mut-")
    try:
        work = os.path.join(tmp, "gw")
        shutil.copytree(GW, work, ignore=shutil.ignore_patterns("__pycache__", "node_modules", "*.pyc"))
        mod = os.path.join(work, "app", "error_template.py")
        with open(mod, encoding="utf-8") as fh:
            orig = fh.read()
        rc, out = run_pytest(work, FILE)
        print("control (unmutated):", out.strip().splitlines()[-1] if out.strip() else "no output")
        if rc != 0 or " passed" not in out:
            print("CONTROL IS NOT GREEN: no mutant result can be read")
            return 2
        survivors = []
        for name, old, new, test in MUTANTS:
            if orig.count(old) != 1:
                print("%-28s BAD ANCHOR (count %d)" % (name, orig.count(old)))
                survivors.append(name)
                continue
            with open(mod, "w", encoding="utf-8") as fh:
                fh.write(orig.replace(old, new))
            rc, out = run_pytest(work, FILE + "::" + test)
            killed = rc != 0 and (" failed" in out or "Error" in out) and ("FAILED" in out or " failed" in out)
            print("%-28s %s  (%s)" % (name, "killed " if killed else "SURVIVED", test))
            if not killed:
                survivors.append(name)
        with open(mod, "w", encoding="utf-8") as fh:
            fh.write(orig)
        print("mutants: %d, killed: %d, survivors: %s" % (len(MUTANTS), len(MUTANTS) - len(survivors), survivors or "none"))
        return 1 if survivors else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
