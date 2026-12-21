#!/usr/bin/env python3
"""Mutation check for `app/dup_line.py`: break one line, require the NAMED test to go red.

Works on a COPY of the gateway app and tests in a temp directory, so the tracked files are never
edited. For every mutation it checks the anchor text occurs exactly once (a precondition, not a
result), writes the mutated copy, re-reads it to prove the change landed, runs
`tests/test_dup_line.py`, and requires every test named for that mutation to be among the failures.
The unmutated copy must pass first, or the table means nothing.

    python3 scripts/dup_line_mutations.py [--root .] [--dry]      (--dry: anchors only, no pytest)
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

T = "test_"
# (id, anchor in dup_line.py, replacement, tests that must fail)
MUTATIONS = [
    ("min_run_2", "MIN_RUN = 3", "MIN_RUN = 2",
     [T + "two_identical_lines_are_left_unchanged"]),
    ("no_length_floor", "if j - i >= min_run and len(k.strip()) >= min_len:", "if j - i >= min_run:",
     [T + "short_blank_and_whitespace_lines_are_never_collapsed",
      T + "ten_characters_is_the_floor_measured_on_the_trimmed_line"]),
    ("short_lines_absorbed", "while j < n and (key(lines[j]) if key else lines[j]) == k:",
     "while j < n and ((key(lines[j]) if key else lines[j]) == k or len(lines[j].strip()) < min_len):",
     [T + "a_short_line_ends_a_run_and_is_never_skipped_over"]),
    ("numbers_not_stripped", "key=number_key if num else None", "key=None",
     [T + "a_numbered_block_is_a_file_read_so_it_is_counted_and_not_changed",
      T + "collapsing_a_numbered_block_keeps_every_number_the_file_has"]),
    ("numbered_block_changed", 'if num and numbered != "keep":', "if False:",
     [T + "a_numbered_block_is_a_file_read_so_it_is_counted_and_not_changed",
      T + "a_numbered_tool_result_is_skipped_even_from_a_command_tool"]),
    ("marker_guard_off", "if _MARKER_ANY.search(text):", "if False:",
     [T + "a_block_that_holds_a_marker_is_left_alone_so_a_second_pass_is_a_no_op"]),
    ("fences_ignored", 'ok = _eligible(lines) if ("```" in text or "~~~" in text) else None', "ok = None",
     [T + "fenced_code_is_skipped_unless_the_fence_is_labelled_as_output"]),
    ("no_net_gate", "if gone - (len(mk) + 1) >= min_net:", "if True:",
     [T + "a_run_the_marker_would_not_shorten_is_left_alone"]),
    ("count_off_by_one", "marker(r.count - 1,", "marker(r.count,",
     [T + "the_count_is_the_number_of_additional_copies"]),
    ("crlf_dropped", '"\\r" if lines[first].endswith("\\r") else ""', '""',
     [T + "crlf_text_collapses_and_keeps_its_line_endings"]),
    ("body_mutated_in_place", 'msgs = list(body["messages"])', 'msgs = body["messages"]',
     [T + "on_collapses_a_command_result_and_leaves_the_callers_body_alone"]),
    ("shadow_applies", 'new = _rebuild(body, edits) if (mode == "on" and edits) else body',
     "new = _rebuild(body, edits) if edits else body",
     [T + "shadow_decides_everything_and_changes_nothing"]),
    ("kill_switch_ignored", "mode = lk.layer_mode(LAYER, headers, env)", 'mode = "on"',
     [T + "off_by_default_does_nothing_and_records_nothing", T + "the_environment_kill_switch_wins_over_on",
      T + "the_per_request_header_turns_it_off"]),
    ("literal_ignored", "if all_literal:", "if False:",
     [T + "the_literal_header_leaves_the_request_exactly_as_sent"]),
    ("file_tools_collapsed", "if any(w in name for w in _FILE_TOOL_WORDS):", "if False:",
     [T + "a_file_read_is_never_collapsed"]),
    ("unknown_tool_collapsed", 'why = "unknown_tool" if tid not in uses else _tool_skip(*uses[tid])',
     'why = "" if tid not in uses else _tool_skip(*uses[tid])',
     [T + "a_result_whose_tool_use_is_not_in_the_request_is_left_alone"]),
    ("user_text_applied", 'APPLY_SCOPES = ("tool_result",)', 'APPLY_SCOPES = ("tool_result", "user_text")',
     [T + "user_text_is_counted_but_not_changed_unless_the_scope_is_widened"]),
    ("assistant_turns_scanned", 'if not isinstance(m, dict) or m.get("role") != "user":',
     "if not isinstance(m, dict):",
     [T + "assistant_turns_and_tool_use_inputs_are_never_touched"]),
    ("request_cap_per_block", "if seen + len(text) > MAX_REQUEST_CHARS:", "if len(text) > MAX_REQUEST_CHARS:",
     [T + "the_request_cap_is_cumulative_in_message_order"]),
]

def pytest_failures(root: str) -> tuple:
    """(failed test ids, summary line, returncode) of tests/test_dup_line.py inside the copy."""
    env = dict(os.environ, CHEAPER_FEATURES_FILE=os.path.join(root, "no-such-features.json"))
    p = subprocess.run([sys.executable, "-m", "pytest", "cli/assets/gateway/tests/test_dup_line.py", "-q",
                        "--tb=no", "-rf", "-p", "no:cacheprovider"],
                       cwd=root, env=env, capture_output=True, text=True)
    failed = re.findall(r"^FAILED \S+?::(\S+)", p.stdout, re.M)
    lines = [ln for ln in p.stdout.strip().split("\n") if ln.strip()]
    return failed, (lines[-1] if lines else "(no output) " + p.stderr[-200:]), p.returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args(argv)
    src = os.path.join(a.root, "cli/assets/gateway/app/dup_line.py")
    orig = open(src, encoding="utf-8").read()
    bad = [(i, orig.count(old)) for i, old, _, _ in MUTATIONS if orig.count(old) != 1]
    print(f"{len(MUTATIONS)} mutations; anchors not found exactly once: {bad or 'none'}")
    if bad or a.dry:
        return 1 if bad else 0
    tmp = tempfile.mkdtemp(prefix="dup-line-mut-")
    try:
        for rel in ("cli/assets/gateway/app", "cli/assets/gateway/tests", "scripts/dup_line_measure.py",
                    "docs/infra-savings/2026-12-21-constprop-set-dup-line.md"):
            s, d = os.path.join(a.root, rel), os.path.join(tmp, rel)
            os.makedirs(os.path.dirname(d), exist_ok=True)
            (shutil.copytree(s, d, ignore=shutil.ignore_patterns("__pycache__")) if os.path.isdir(s)
             else shutil.copy(s, d))
        target = os.path.join(tmp, "cli/assets/gateway/app/dup_line.py")
        failed, summary, rc = pytest_failures(tmp)
        print(f"baseline (unmutated): {summary}")
        if rc != 0 or failed:
            print("BASELINE NOT GREEN: " + ", ".join(failed))
            return 1
        survivors = []
        for mid, old, new, named in MUTATIONS:
            open(target, "w", encoding="utf-8").write(orig.replace(old, new))
            landed = open(target, encoding="utf-8").read() != orig and new in open(target, encoding="utf-8").read()
            failed, summary, _ = pytest_failures(tmp)
            missing = [n for n in named if not any(n in f for f in failed)]
            ok = landed and not missing
            if not ok:
                survivors.append(mid)
            print(f"{'KILLED  ' if ok else 'SURVIVED'} {mid:<24} landed={landed} red={len(failed):<3} "
                  f"missing={missing or '-'}  [{summary}]")
        open(target, "w", encoding="utf-8").write(orig)
        print("ALL MUTANTS KILLED" if not survivors else "SURVIVORS: " + ", ".join(survivors))
        return 1 if survivors else 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
