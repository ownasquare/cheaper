#!/usr/bin/env python3
"""Mutation check for set_norm: break the line an assertion reads and see the NAMED test go red.

    python3 scripts/set_norm_mutants.py        # run it through heavy-run: it starts one pytest per mutant

Each mutant is applied to a COPY of the gateway's `app` and `tests` directories in a temp folder, so the
working tree is never edited. A mutant is killed only when every test named for it fails; a mutant that
changes nothing (its text is not found exactly once) is an error, not a pass. The unmutated copy must be green
first. Exit 0 only when the control is green and every mutant is killed by its named tests.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

GW = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "cli", "assets", "gateway")
T = "test_set_norm.py::"

# (name, exact old text, new text, tests that must fail)
MUTANTS = [
    ("never_dedupe", 'elif classes[i] == "const" or (classes[i] == "ref" and all_pure):', "elif False:",
     ["test_tail_duplicate_is_cut_with_its_separator_only", "test_middle_duplicate_keeps_the_first_occurrence_and_the_order"]),
    ("threshold_removed", "if i.n < min_elements or not i.dups:", "if not i.dups:",
     ["test_a_set_under_five_elements_is_left_alone_and_five_is_the_threshold"]),
    ("any_fence_is_python", 'if m.group("lang").lower() in _PY_LANGS]', 'if m.group("lang").lower() in _PY_LANGS or True]',
     ["test_only_python_tagged_fences_are_read"]),
    ("threshold_two", "MIN_ELEMENTS = 5  ", "MIN_ELEMENTS = 2  ",
     ["test_a_set_under_five_elements_is_left_alone_and_five_is_the_threshold"]),
    ("dedupe_by_value", "key = ast.dump(e)", "key = e.value if isinstance(e, ast.Constant) else ast.dump(e)",
     ["test_equal_by_value_is_not_equal_as_text"]),
    ("calls_removable", "    if isinstance(node, ast.Name):\n        return \"ref\"",
     "    if isinstance(node, (ast.Name, ast.Call)):\n        return \"ref\"",
     ["test_calls_are_never_removed_and_names_only_when_every_element_is_pure"]),
    ("refs_without_purity", 'or (classes[i] == "ref" and all_pure):', 'or classes[i] == "ref":',
     ["test_calls_are_never_removed_and_names_only_when_every_element_is_pure"]),
    ("comment_check_off", 'if any(b"#" in g for g in gaps):', "if False:",
     ["test_a_comment_or_a_parenthesised_duplicate_skips_the_whole_set_and_says_so"]),
    ("gap_check_off", "if any(not _SEP.match(data[spans[i - 1][1]:spans[i][0]]) for i in dups):", "if False:",
     ["test_a_comment_or_a_parenthesised_duplicate_skips_the_whole_set_and_says_so"]),
    ("verify_off", "    if got != want:", "    if False:",
     ["test_a_wrong_edit_that_still_parses_is_caught_by_the_tree_comparison"]),
    ("verify_fault_uncaught", "    except Exception:\n        info.skip = \"verify_failed\"",
     "    except KeyError:\n        info.skip = \"verify_failed\"",
     ["test_a_wrong_edit_is_caught_by_the_reparse_and_the_callers_text_comes_back"]),
    ("offset_off_by_one", "return starts[line - 1] + col  ", "return starts[line - 1] + col + 1  ",
     ["test_tail_duplicate_is_cut_with_its_separator_only", "test_non_ascii_text_and_crlf_are_edited_at_the_right_bytes"]),
    ("always_on", "mode = lk.layer_mode(LAYER, headers, env)", 'mode = "on"',
     ["test_off_is_the_default_and_costs_nothing", "test_kill_switches_env_header_and_per_layer_name"]),
    ("shadow_applies", 'applied = mode == "on" and new_body is not body', "applied = new_body is not body",
     ["test_shadow_reports_what_on_would_remove_and_never_changes_the_body"]),
    ("assistant_turns_edited", 'm.get("role") == "user"', 'm.get("role") in ("user", "assistant")',
     ["test_on_edits_only_user_and_system_text_blocks_and_shares_everything_else"]),
    ("literal_marker_ignored", "elif lk.header(headers, LITERAL_HEADER) is not None:", "elif False:",
     ["test_the_literal_marker_and_a_foreign_family_or_shape_are_left_alone"]),
    ("provider_ignored", 'if provider != "anthropic" or not lk.is_anthropic_messages(body):', "if False:",
     ["test_the_literal_marker_and_a_foreign_family_or_shape_are_left_alone"]),
    ("memo_unbounded", "while _memo and (len(_memo) > MEMO_MAX or _memo_chars > MEMO_CHARS):", "while False:",
     ["test_the_memo_is_bounded_by_entries_and_by_characters"]),
    ("event_leaks_text", '"skipped": dict(agg.skipped)}))', '"skipped": dict(agg.skipped), "text": str(body)}))',
     ["test_an_event_holds_counts_sizes_and_an_estimate_but_never_prompt_text"]),
    ("estimate_without_basis", "est_basis=BASIS if would else None,", "est_basis=None,",
     ["test_shadow_reports_what_on_would_remove_and_never_changes_the_body"]),
    ("slow_scan", "    repl = []\n    fences =", "    import time; time.sleep(0.05)\n    repl = []\n    fences =",
     ["test_p95_added_latency_is_far_inside_the_budget_cold_and_warm"]),
]


def run_tests(root: str) -> tuple:
    p = subprocess.run([sys.executable, "-m", "pytest", "tests/test_set_norm.py", "-q", "-p", "no:cacheprovider",
                        "--tb=no", "-rf"], cwd=root, capture_output=True, text=True)
    failed = set(re.findall(r"^FAILED tests/test_set_norm\.py::(\w+)", p.stdout, re.M))
    return p.returncode, failed, (p.stdout.strip().splitlines() or [""])[-1]


def main() -> int:
    bad, tmp = 0, tempfile.mkdtemp(prefix="set-norm-mutants-")
    try:
        base = os.path.join(tmp, "base")
        for d in ("app", "tests"):
            shutil.copytree(os.path.join(GW, d), os.path.join(base, d), ignore=shutil.ignore_patterns("__pycache__"))
        rc, failed, summary = run_tests(base)
        print(f"control: rc={rc} {summary}")
        if rc != 0:
            return 2
        for name, old, new, named in MUTANTS:
            root = os.path.join(tmp, name)
            shutil.copytree(base, root)
            path = os.path.join(root, "app", "set_norm.py")
            src = open(path, encoding="utf-8").read()
            if src.count(old) != 1:
                print(f"{name:24} ERROR: mutation text found {src.count(old)} times"); bad += 1
                continue
            open(path, "w", encoding="utf-8").write(src.replace(old, new))
            rc, failed, summary = run_tests(root)
            missing = [t for t in named if t not in failed]
            ok = rc != 0 and not missing
            bad += 0 if ok else 1
            print(f"{name:24} {'KILLED' if ok else 'SURVIVED'}  failed={len(failed)}  not-red={missing}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"{len(MUTANTS) - bad} of {len(MUTANTS)} mutants killed by their named tests")
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
