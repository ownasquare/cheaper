#!/usr/bin/env python3
"""Mutation check for scripts/dead_branch_ceiling.py: break one line at a time, expect the named test red.

For each mutant: the old text must occur exactly once (a precondition, not a result), the mutated copy goes to a
temp dir, and cli/assets/gateway/tests/test_dead_branch_ceiling.py runs against it through
DEAD_BRANCH_CEILING_PATH. A mutant is KILLED when the expected test is among the failures. The control (no
mutation) must run 23 or more tests and pass, or nothing below is trusted. Stdlib only. Exit 1 on a survivor.
"""

import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "dead_branch_ceiling.py")
TESTS = os.path.join(ROOT, "cli", "assets", "gateway", "tests", "test_dead_branch_ceiling.py")
MIN_TESTS = 23

MUTANTS = [
    ("arms swapped", "dead, live = (st.body, st.orelse) if t is False else (st.orelse, st.body)",
     "dead, live = (st.orelse, st.body) if t is False else (st.body, st.orelse)", "test_if_true_else_removes_only_the_else_arm"),
    ("Return is not a terminator", "_TERMINATORS = (ast.Return, ast.Raise, ast.Continue, ast.Break)",
     "_TERMINATORS = (ast.Raise, ast.Continue, ast.Break)", "test_planted_fixture_counts_every_category"),
    ("while True counted as dead", "isinstance(st, ast.While) and _truth(st.test) is False",
     "isinstance(st, ast.While) and _truth(st.test) is True", "test_while_false_counts_its_body"),
    ("a rebound name is a flag", "if stores[k] == 1}", "if stores[k] >= 1}", "test_a_name_is_a_flag_only_when_bound_exactly_once"),
    ("TYPE_CHECKING not recognised", 'n.id == "TYPE_CHECKING"', 'n.id == "TYPE_CHECKINGX"', "test_environment_guards_are_never_constants"),
    ("the dead tail is searched", "for st in stmts[:cut]:", "for st in stmts:", "test_a_dead_region_is_not_searched_again"),
    ("the marker is free", "if res / CHARS_PER_TOKEN - MARKER_TOKENS >= MIN_NET_TOKENS:",
     "if res / CHARS_PER_TOKEN >= MIN_NET_TOKENS:", "test_the_net_gate_needs_more_than_one_marker_worth"),
    ("test dirs are walked", "dn[:] = sorted(d for d in dn if d not in SKIP_DIRS)", "dn[:] = sorted(dn)",
     "test_vendored_and_test_dirs_are_skipped_and_limit_stops"),
    ("syntax failures not counted", 's["syntax"] += 1', "pass", "test_counts_files_and_syntax_failures_separately"),
    ("an empty corpus passes", "            return 2", "            return 0", "test_an_empty_corpus_is_an_error_not_a_zero"),
    ("selftest cannot fail", "    return bad\n\n\ndef main", "    return []\n\n\ndef main",
     "test_selftest_passes_and_fails_on_a_blind_classifier"),
    ("not of a literal keeps its truth", "        v = _truth(test.operand)\n        return None if v is None else (not v)",
     "        v = _truth(test.operand)\n        return None if v is None else v", "test_not_of_a_literal_is_a_literal"),
    ("the newline is not counted", "len(lines[k - 1]) + 1 for k", "len(lines[k - 1]) for k", "test_if_true_else_removes_only_the_else_arm"),
    ("if False without else is residual", "whole = dead is st.body and not st.orelse", "whole = False",
     "test_if_false_without_else_belongs_to_the_sibling"),
    ("nested statements not visited", "            work.extend(_lists(st))", "            pass", "test_a_constant_inside_a_live_branch_is_found"),
    ("flag-guarded arms left out of the wider gate", '(res + c["name_bound_once.chars"]) / CHARS_PER_TOKEN', "res / CHARS_PER_TOKEN",
     "test_a_flag_guarded_arm_counts_only_in_the_wider_gate"),
]


def run(path):
    env = dict(os.environ, DEAD_BRANCH_CEILING_PATH=path)
    p = subprocess.run([sys.executable, "-I", TESTS], env=env, capture_output=True, text=True, timeout=120)
    ran = re.search(r"Ran (\d+) tests?", p.stderr)
    return int(ran.group(1)) if ran else 0, set(re.findall(r"^(?:FAIL|ERROR): (\w+)", p.stderr, re.M)), p.returncode


def main():
    with open(SCRIPT, encoding="utf-8") as fh:
        src = fh.read()
    ran, failed, code = run(SCRIPT)
    print(f"control: ran {ran}, failed {sorted(failed)}, exit {code}")
    if ran < MIN_TESTS or failed or code:
        print("control is not clean: no mutant result can be trusted")
        return 2
    survivors = 0
    with tempfile.TemporaryDirectory() as d:
        for i, (name, old, new, want) in enumerate(MUTANTS, 1):
            if src.count(old) != 1:
                print(f"{i:2d} PRECONDITION {name}: old text occurs {src.count(old)} times")
                survivors += 1
                continue
            path = os.path.join(d, f"m{i}.py")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(src.replace(old, new))
            ran, failed, _ = run(path)
            ok = want in failed and ran >= MIN_TESTS
            survivors += not ok
            print(f"{i:2d} {'KILLED  ' if ok else 'SURVIVED'} {name}: wants {want}; failing {len(failed)}")
    print(f"{len(MUTANTS) - survivors} of {len(MUTANTS)} mutants killed by the test named for each")
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
