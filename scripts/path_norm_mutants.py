#!/usr/bin/env python3
"""Mutation check for ``path_norm``: break the line an assertion reads, require the NAMED test to go red.

For each mutant it rewrites ``cli/assets/gateway/app/path_norm.py`` (one exact-once substitution),
runs ``test_path_norm.py`` in a subprocess, and requires the expected test id to be among the
failures. A mutant that survives, or that fails only some OTHER test, is reported and makes the
script exit 1. The original text is always restored and read back before the script ends.

Run it through heavy-run (it starts pytest subprocesses):
    python3 scripts/path_norm_mutants.py
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

ROOT = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
SRC = os.path.join(ROOT, "cli", "assets", "gateway", "app", "path_norm.py")
TEST = "cli/assets/gateway/tests/test_path_norm.py"
SLOW = "test_cold_p95_is_far_under_the_200_ms_budget_on_a_huge_history"

# (name, exact text in path_norm.py, replacement, a substring of the test id that must fail)
MUTANTS = [
    ("floor 20 -> 19", "MIN_PATH_CHARS = 20 ", "MIN_PATH_CHARS = 19 ", "test_the_twenty_character_floor_is_exact"),
    ("floor check removed", "    if len(path) < MIN_PATH_CHARS:\n        return path, 0",
     "    if False:\n        return path, 0", "test_the_twenty_character_floor_is_exact"),
    ("bare-command guard removed", 'if "/" not in rest or rest[0] in "-~/":', 'if rest[0] in "-~/":',
     "test_paths_that_must_keep_their_prefix"),
    ("absolute-remainder guard removed", 'rest[0] in "-~/"', 'rest[0] in "-~"',
     "test_paths_that_must_keep_their_prefix"),
    ("block share 0.9 -> 0.7", "MIN_SHARE = 0.9 ", "MIN_SHARE = 0.7 ", "test_the_block_gate_is_ninety_percent"),
    ("min lines 2 -> 1", "MIN_LINES = 2 ", "MIN_LINES = 1 ", "test_the_block_gate_is_ninety_percent"),
    ("hit content offset", "out.append(new + ln[len(pf[0]):])", "out.append(new + ln[len(pf[0]) + 1:])",
     "test_grep_hit_content_is_never_touched"),
    ("-n no longer required", '        if "n" in shorts or "--line-number" in longs:\n            return None if bad else "hit"',
     '        if True:\n            return None if bad else "hit"', "test_producers_that_must_not_be_rewritten"),
    ("-exec allowed", '{"-exec", "-execdir",', '{"-execdir",', "test_producers_that_must_not_be_rewritten"),
    ("shell expansion allowed", 'if any("$" in t or "`" in t for t in toks):', "if False:",
     "test_producers_that_must_not_be_rewritten"),
    ("grep -h allowed", 'set("hcqlLzZ")', 'set("cqlLzZ")', "test_producers_that_must_not_be_rewritten"),
    ("error result rewritten", 'None if b.get("is_error") else producer_kind(', "producer_kind(",
     "test_results_that_must_stay_untouched"),
    ("any tool name accepted", 'b.get("type") == "tool_use" and b.get("name") == "Bash"',
     'b.get("type") == "tool_use"', "test_results_that_must_stay_untouched"),
    ("provenance bypassed", "else producer_kind(cmds.get(b.get(\"tool_use_id\")))",
     "else (producer_kind(cmds.get(b.get(\"tool_use_id\"))) or \"listing\")", "test_a_cat_of_a_file_of_paths"),
    ("shadow rewrites", 'if mode == "on" and st["changed_blocks"]:', 'if st["changed_blocks"]:',
     "test_shadow_changes_nothing"),
    ("estimate counts characters", 'est = st["strips"] if st["strips"] else None',
     'est = st["chars_removed"] or None', "test_on_rewrites_the_result"),
    ("memo unbounded", "while len(self._d) > self.max_entries or self._chars > self.max_chars:", "while False:",
     "test_memo_is_bounded"),
    ("memo key ignores kind", 'f"{RULES_VERSION}\\0{want}\\0{text}"', 'f"{RULES_VERSION}\\0{text}"',
     "test_memo_key_includes_the_wanted_kind"),
    ("a fault raises", "    except Exception:\n        return body, dict(_fresh()", "    except ZeroDivisionError:\n        return body, dict(_fresh()",
     "test_garbage_in_leaves_the_callers_object_alone"),
]


def run_tests() -> set:
    r = subprocess.run([sys.executable, "-m", "pytest", TEST, "-q", "-p", "no:cacheprovider", "--tb=no", "-rf",
                        "--deselect", f"{TEST}::{SLOW}"], cwd=ROOT, capture_output=True, text=True)
    return set(re.findall(r"^FAILED (\S+)", r.stdout, re.M))


def main() -> int:
    with open(SRC, encoding="utf-8") as fh:
        original = fh.read()
    bad = []
    try:
        baseline = run_tests()
        if baseline:
            print("baseline is not green:", sorted(baseline))
            return 2
        for name, old, new, expect in MUTANTS:
            if original.count(old) != 1:
                bad.append((name, f"anchor found {original.count(old)} times"))
                continue
            with open(SRC, "w", encoding="utf-8") as fh:
                fh.write(original.replace(old, new))
            failed = run_tests()
            hit = any(expect in f for f in failed)
            print(f"{'KILLED ' if hit else 'MISSED '} {name:34} named={expect} failing={len(failed)}")
            if not hit:
                bad.append((name, f"named test did not fail; failing={sorted(failed)[:3]}"))
    finally:
        with open(SRC, "w", encoding="utf-8") as fh:
            fh.write(original)
    with open(SRC, encoding="utf-8") as fh:
        restored = fh.read() == original
    print(f"mutants={len(MUTANTS)} missed={len(bad)} restored={restored}")
    for name, why in bad:
        print("  ", name, "->", why)
    return 0 if not bad and restored else 1


if __name__ == "__main__":
    sys.exit(main())
