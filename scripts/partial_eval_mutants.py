#!/usr/bin/env python3
"""Mutation check for `partial_eval`: break the line an assertion reads, expect the NAMED test to go red.

Run it from the repo root, through heavy-run (it starts pytest once per mutant):

    heavy-run.py --local --reason partial_eval_mutants -- python3 scripts/partial_eval_mutants.py

For every mutant it (1) asserts the anchor text occurs exactly once, (2) writes the mutant, (3) runs
`test_partial_eval.py` with a hard timeout (a hang IS the failure a missing bound guard produces, so a
timeout counts as caught), (4) requires every named test to appear among the failures, and (5) restores the
file from the original bytes whatever happens. At the end it checks the file is byte-identical to the
original and, in a git checkout, that `git diff --quiet` holds for it. COMMIT before running: a crash then
cannot cost work. Exit 0 only when every mutant was caught by the test named for it.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
TARGET = os.path.join(ROOT, "cli", "assets", "gateway", "app", "partial_eval.py")
TESTS = os.path.join("cli", "assets", "gateway", "tests", "test_partial_eval.py")
TIMEOUT_S = 90

# (name, anchor, replacement, [substrings, one of which must appear in a FAILED test id per entry])
MUTANTS = [
    ("size gate removed", "MIN_BLOCK_CHARS = 2000", "MIN_BLOCK_CHARS = 0",
     ["test_a_short_block_is_skipped_at_exactly_the_gate"]),
    ("block marker ignored", "if LITERAL_MARK in text.lower():", "if False:",
     ["test_the_full_fidelity_marker_in_a_block_is_honoured"]),
    ("bool counts as int", "return type(v) is int", "return isinstance(v, int)",
     ["test_nothing_but_pure_integer_arithmetic_is_ever_folded"]),
    ("gain gate off", "if (e - s) - len(rep) >= MIN_GAIN_CHARS:", "if True:",
     ["test_a_fold_must_actually_shrink_the_text"]),
    ("gain threshold negative", "MIN_GAIN_CHARS = 2", "MIN_GAIN_CHARS = -100",
     ["test_a_fold_must_actually_shrink_the_text"]),
    ("power guard removed", "if b < 0 or b > _MAX_EXP or abs(a).bit_length() * b > _MAX_VALUE_BITS:",
     "if b < 0:", ["test_bounds_are_checked_before_anything_is_computed"]),
    ("annotation entered", '("arg", "annotation"), ', "", ["test_f_strings_and_annotations_are_never_entered"]),
    ("f-string entered", "if isinstance(node, ast.JoinedStr):", "if False:",
     ["test_f_strings_and_annotations_are_never_entered"]),
    ("multi-line spans edited", "if node.lineno == node.end_lineno:", "if True:",
     ["test_a_span_that_crosses_lines_is_left_alone_so_no_comment_can_be_lost"]),
    ("verification gate off", "if ast.dump(_parse(new_text)) != want:", "if False:",
     ["test_the_verification_gate_refuses_an_edit_that_does_not_match_the_tree"]),
    ("splitlines-style line ends", 'rb"\\r\\n|\\r|\\n"', 'rb"\\n"',
     ["test_line_ends_are_the_tokenizers_not_str_splitlines"]),
    ("offsets in the wrong encoding", 'src = text.encode("utf-8")', 'src = text.encode("latin-1", "replace")',
     ["test_non_ascii_source_keeps_its_offsets"]),
    ("class gate off", "if cls not in GATE_CLASSES:", "if False:",
     ["test_only_explain_summarize_and_review_messages_are_folded"]),
    ("class gate reads fences", 'prose.append("".join(x for k, x in enumerate(lines) if k not in covered))',
     "prose.append(text)", ["test_the_class_gate_reads_the_messages_own_prose_with_its_fences_removed"]),
    ("untagged fence folded", "if tag in PY_TAGS:", 'if tag in PY_TAGS or tag == "":',
     ["test_only_fences_tagged_python_are_folded"]),
    ("assistant turns scanned", 'if not isinstance(m, dict) or m.get("role") != "user":',
     "if not isinstance(m, dict):", ["test_assistant_turns_are_never_folded"]),
    ("shadow applies", "_plan(body, apply=(mode == \"on\"))", "_plan(body, apply=True)",
     ["test_shadow_records_what_it_would_do_and_leaves_the_body_byte_identical"]),
    ("fault propagates", "except Exception as exc:", "except ZeroDivisionError as exc:",
     ["test_a_fault_leaves_the_body_unchanged_and_is_counted"]),
    ("a copy instead of the caller's body", "    if new_msgs is None:\n        return body, acc",
     "    if new_msgs is None:\n        return dict(body), acc",
     ["test_on_with_nothing_to_fold_returns_the_callers_body"]),
    ("memo unbounded", "while len(_memo) > MEMO_MAX_ENTRIES or _memo_chars > MEMO_MAX_CHARS:", "while False:",
     ["test_the_memo_is_bounded_and_an_eviction_cannot_change_an_output",
      "test_the_memo_is_bounded_by_characters_too"]),
    ("row at the fresh rate", 'token_class="cache_read"', 'token_class="in_tok"',
     ["test_one_row_per_request_with_an_estimate_a_basis_a_class_and_no_dollars"]),
    ("shadow writes a row", "if not (ctx.applied and ctx.mode == \"on\" and ctx.chars_saved > 0):",
     "if not (ctx.chars_saved > 0):",
     ["test_shadow_unreported_usage_and_missing_ids_write_no_row_and_nothing_raises"]),
    ("estimate multiplies", "return max(0, int(chars_saved)) // CHARS_PER_TOKEN",
     "return max(0, int(chars_saved)) * CHARS_PER_TOKEN", ["test_the_token_estimate_is_chars_over_four_and_never_negative"]),
    ("false-word header blocks", "return v is not None and v.strip().lower() not in _FALSE",
     "return v is not None", ["test_a_literal_header_set_to_a_false_word_does_not_block"]),
    ("literal header ignored", "if _literal_header(headers):", "if False:",
     ["test_the_literal_header_leaves_the_whole_request_alone"]),
    ("non-int constants folded", "v = node.value if _int(node.value) else _NO", "v = node.value",
     ["test_nothing_but_pure_integer_arithmetic_is_ever_folded"]),
    ("privacy: a counter named after code", '_add(acc.reasons, st["reason"])', "_add(acc.reasons, new_code[:40])",
     ["test_no_prompt_text_reaches_an_event_a_counter_or_a_row"]),
]


def run_tests() -> tuple:
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    try:
        p = subprocess.run([sys.executable, "-m", "pytest", TESTS, "-q", "--tb=no", "-p", "no:cacheprovider",
                            "-rf"], cwd=ROOT, env=env, capture_output=True, text=True,
                           timeout=TIMEOUT_S)
    except subprocess.TimeoutExpired:
        return "timeout", []
    failed = re.findall(r"^FAILED \S+::(\S+)", p.stdout, flags=re.M)
    return ("red" if p.returncode != 0 else "green"), failed


def main() -> int:
    with open(TARGET, "rb") as fh:
        original = fh.read()
    text = original.decode("utf-8")
    state, failed = run_tests()
    if state != "green":
        print(f"BASELINE NOT GREEN ({state}): {failed[:5]}; refusing to mutate")
        return 2
    caught = 0
    bad = []
    try:
        for name, old, new, named in MUTANTS:
            if text.count(old) != 1:
                bad.append(f"{name}: anchor occurs {text.count(old)} times")
                print(f"ANCHOR ERROR   {name}")
                continue
            with open(TARGET, "w", encoding="utf-8") as fh:
                fh.write(text.replace(old, new))
            state, failed = run_tests()
            with open(TARGET, "wb") as fh:
                fh.write(original)
            hit = [n for n in named if any(f.startswith(n) for f in failed)]
            if state == "timeout" or hit:
                caught += 1
                print(f"CAUGHT ({state:7}) {name} -> {hit or 'timeout'}")
            else:
                bad.append(f"{name}: state={state}, failed={failed[:4]}, wanted one of {named}")
                print(f"SURVIVED       {name} (state={state}, failed={failed[:4]})")
    finally:
        with open(TARGET, "wb") as fh:
            fh.write(original)
    with open(TARGET, "rb") as fh:
        identical = fh.read() == original
    clean = subprocess.run(["git", "diff", "--quiet", "--", TARGET], cwd=ROOT).returncode == 0
    print(f"mutants {len(MUTANTS)}, caught {caught}, file byte-identical {identical}, git diff clean {clean}")
    for b in bad:
        print("PROBLEM:", b)
    return 0 if (caught == len(MUTANTS) and identical and clean) else 1


if __name__ == "__main__":
    sys.exit(main())
