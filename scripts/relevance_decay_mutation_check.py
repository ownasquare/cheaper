#!/usr/bin/env python3
"""Mutation check for the relevance_decay tests: break ONE line of a COPY of the module, run the tests, and
require the named test to go red. A test that stays green under its mutation could not have failed.

Never touches the working tree: it copies cli/assets/gateway to a temp directory and mutates the copy.
Run it through heavy-run (it starts pytest once per mutation, about 20 times):

    heavy-run.py --local --reason "<why>" -- python3 scripts/relevance_decay_mutation_check.py

`--check-anchors` only verifies that every mutation's old text occurs exactly once (no pytest, instant).
Exit 0 only when the baseline is green AND every mutation was caught by the test that names it.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
GW = os.path.normpath(os.path.join(HERE, "..", "cli", "assets", "gateway"))
MODULE, TESTS = "app/relevance_decay.py", "tests/test_relevance_decay.py"

# (name, old text, new text, a substring of the test that must fail)
MUTATIONS = [
    ("recent window removed", "if age < cfg.keep_last_rounds:", "if False:",
     "test_recent_reference_is_kept_and_unreferenced_is_flagged"),
    ("user text is not a reference", 'b.kind in ("assistant_text", "tool_use", "user_text")',
     'b.kind in ("assistant_text", "tool_use")', "test_what_counts_as_a_reference"),
    ("a tool result counts as a reference", 'b.kind in ("assistant_text", "tool_use", "user_text")',
     'b.kind in ("assistant_text", "tool_use", "user_text", "tool_result")', "test_what_counts_as_a_reference"),
    ("a weak name weighs 1.0", "out[m] = 1.0 if len(m) >= 10 else 0.5", "out[m] = 1.0",
     "test_what_counts_as_a_reference"),
    ("first user turn not exempt", 'return "first_user" if b.mi == first_user else "user_text"',
     'return "user_text"', "test_keep_set_never_decays_whatever_its_age[first_user]"),
    ("open markers not exempt", "_MARKERS.search(b.text[:cfg.scan_chars])", "None",
     "test_keep_set_never_decays_whatever_its_age[open_marker]"),
    ("thinking not exempt", 'steps[mi], exempt="thinking")', 'steps[mi], exempt="")',
     "test_keep_set_never_decays_whatever_its_age[thinking]"),
    ("a warm call counts as cold", "cold = gap > st.ttl_s", "cold = True",
     "test_first_call_decides_nothing_and_a_warm_call_holds"),
    ("replay re-scores as of now", 'c, reason = st.commit_step, "replay"', 'c, reason = total, "replay"',
     "test_prefix_is_byte_identical_across_replays"),
    ("cold commit priced at the read rate", "WRITE_EQ * big_d, plan.levels, c", "READ_EQ * big_d, plan.levels, c",
     "test_a_cold_call_commits_and_later_calls_replay_it"),
    ("shadow acts", 'd.mode, d.act = mode, (mode == "on" and bool(d.levels))',
     "d.mode, d.act = mode, bool(d.levels)", "test_shadow_decides_but_never_acts_and_on_may_act"),
    ("off still analyses", 'if mode == "off":', "if False:", "test_off_by_default_and_before_any_analysis"),
    ("a net loss is not recorded as spent", "tokens_spent=max(-eq, 0)", "tokens_spent=0",
     "test_a_saving_and_a_net_loss_are_written_apart"),
    ("a stale decision edits new text", "or content_hash(text) != it.h", "or False",
     "test_a_stale_decision_never_edits_new_text"),
    ("an abort keeps the old checkpoint", '"aborted", 0', '"aborted", st.commit_step',
     "test_a_bound_makes_the_plan_a_no_op_never_a_partial_edit"),
    ("self-disable never trips", "if st.zero_streak >= 2:", "if st.zero_streak >= 99:",
     "test_two_replays_that_wrote_instead_of_read_switch_the_session_off"),
]


def run_tests(root):
    r = subprocess.run([sys.executable, "-m", "pytest", TESTS, "-q", "-p", "no:cacheprovider", "--tb=no", "-rf"],
                       cwd=root, capture_output=True, text=True, timeout=900)
    out = (r.stdout or "") + (r.stderr or "")
    lines = [ln for ln in out.strip().splitlines() if ln.strip()]
    return r.returncode, re.findall(r"^FAILED (\S+)", out, re.M), (lines[-1] if lines else "")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check-anchors", action="store_true", help="only verify every old text occurs once")
    a = ap.parse_args(argv)
    src = open(os.path.join(GW, MODULE), encoding="utf-8").read()
    bad = [n for n, old, _, _ in MUTATIONS if src.count(old) != 1]
    if bad:
        print("anchor not found exactly once for: " + ", ".join(bad))
        return 2
    if a.check_anchors:
        print("ok: %d mutation anchors, each unique" % len(MUTATIONS))
        return 0
    survivors = []
    with tempfile.TemporaryDirectory(prefix="decay-mut-") as tmp:
        root = os.path.join(tmp, "gateway")
        shutil.copytree(GW, root, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        code, failed, tail = run_tests(root)
        print("baseline: %s" % tail)
        if code != 0 or failed or "passed" not in tail:
            print("the baseline is not green; no mutation result means anything")
            return 1
        path = os.path.join(root, MODULE)
        for name, old, new, expect in MUTATIONS:
            mutated = src.replace(old, new)
            assert mutated != src and new in mutated, "the mutation did not apply: " + name
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(mutated)
            _, failed, tail = run_tests(root)
            caught = any(expect in f for f in failed)
            print("%-42s %-8s %2d red | needs %s" % (name, "caught" if caught else "SURVIVED", len(failed), expect))
            if not caught:
                survivors.append(name)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(src)
    print("%d mutations, %d survived" % (len(MUTATIONS), len(survivors)))
    return 1 if survivors else 0


if __name__ == "__main__":
    sys.exit(main())
