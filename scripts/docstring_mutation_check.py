#!/usr/bin/env python3
"""Mutation check for docstring_compress: break one line at a time, require the NAMED test to fail.

It copies cli/assets/gateway to a temp directory, applies one mutant to the copy of
docstring_compress.py, runs the docstring_compress tests there and reads the FAILED lines. The
repository is never written. A mutant counts as caught only when the test named for it is among
the failures, so a different red test cannot stand in for the one that should have noticed.

    python3 scripts/docstring_mutation_check.py [--only NAME]      (needs pytest; use heavy-run --local)
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GW = ROOT / "cli" / "assets" / "gateway"
SRC = GW / "app" / "docstring_compress.py"
PROTECT_TEST = "test_essential_docstrings_are_kept_whole"

# name, anchor (must occur exactly once), replacement, a substring of the test that must go red
MUTANTS = [
    ("protect_list_empty", "return [n for n, rx in (PROTECT_RULES if rules is None else rules) if rx.search(text)]",
     "return []", PROTECT_TEST),
    ("directive_rule_off", 'r"\\b(must|never|always|shall|', 'r"\\b(zzzz|shall|', PROTECT_TEST),
    ("error_rule_off", 'r"\\b(raises?|raised|exceptions?|errors?|fail|', 'r"\\b(zzzz|fail|', PROTECT_TEST),
    ("window_ignored", "ref = referenced(d.qualname, words, stem)", "ref = referenced(d.qualname, frozenset(), stem)",
     "test_a_referenced_name_is_kept"),
    ("window_reaches_forward", "return range(max(0, i - WINDOW_MSGS), i + 1)",
     "return range(max(0, i - WINDOW_MSGS), len(self.msgs))", "test_a_later_mention_never_changes_an_earlier_block"),
    ("age_rule", "    stats.seen += 1\n    if win.doc_intent(i):",
     "    stats.seen += 1\n    if i >= len(win.msgs) - 1:\n        return None\n    if win.doc_intent(i):",
     "test_there_is_no_age_rule"),
    ("ast_guard_off", "ok = code_signature(ast.parse(new_src)) == code_signature(tree)",
     "ok = (code_signature(ast.parse(new_src)) == code_signature(tree)) or True",
     "test_a_guard_failure_leaves_the_text_whole"),
    ("memo_ignores_window", 'stem or "", win.key(i))', 'stem or "", ())',
     "test_two_copies_of_one_file_at_different_positions"),
    ("error_result_edited", 'if b.get("type") != "tool_result" or b.get("is_error"):',
     'if b.get("type") != "tool_result":', "test_an_error_result_is_never_edited"),
    ("py_hint_ignored", '    if stem is None:\n        stats.skip("no_py_hint")',
     '    if False:\n        stats.skip("no_py_hint")', "test_a_read_of_a_non_python_file_is_not_touched"),
]
MUTANTS += [
    ("shadow_applies", 'if new_msgs is not None and mode == "on":', 'if new_msgs is not None and mode != "off":',
     "test_shadow_plans_the_edit"),
    ("quote_dedupe_off", "                seen[tid] = 1\n", "                pass\n",
     "test_a_tool_use_is_counted_once_per_session"),
    ("reminder_not_stripped", 'r"<system-reminder>.*?</system-reminder>", re.S)', 'r"(?!x)x", re.S)',
     "test_an_injected_system_reminder"),
    ("numbers_dropped", 'new_text = _render(body, prefixes, edits) + "".join(tail)',
     'new_text = _render(body, None, edits) + "".join(tail)', "test_numbered_listing_keeps_original_numbers"),
    ("marker_removed", "marker = f\"[docstring trimmed: {n} line{'s' if n != 1 else ''}]\"", 'marker = ""',
     "test_non_critical_docstring_is_cut"),
    ("long_summary_allowed", "MAX_SUMMARY_LINES = 3", "MAX_SUMMARY_LINES = 99",
     "test_a_long_first_sentence_is_not_cut"),
    ("keep_marker_ignored", "if d.keep or KEEP_RE.search(d.value):", "if False:",
     "test_keep_marker_on_the_def_line"),
    ("protect_reads_whole_docstring", 'why = protect_reasons("".join(lines[e.drop_a - 1: e.drop_b]), rules)',
     "why = protect_reasons(d.value, rules)", "test_the_protect_list_reads_what_would_be_dropped"),
    ("min_save_zero", "MIN_SAVE_CHARS = 120", "MIN_SAVE_CHARS = 0", "test_an_edit_that_saves_too_little"),
    ("assistant_blocks_edited", '        if msg.get("role") != "user":\n            continue\n', "        pass\n",
     "test_assistant_text_is_never_edited"),
    ("anchor_always", "anchor_hit = anchor_hit or key in ANCHOR_KEYS", "anchor_hit = anchor_hit or True",
     "test_a_dropped_line_outside_an_anchor_key"),
    ("doc_intent_off", '    if win.doc_intent(i, skip):\n        stats.skip("doc_intent")',
     '    if False:\n        stats.skip("doc_intent")', "test_documentation_requests_leave_the_block_alone"),
    ("fetching_call_counts", "self._text[k] = prompt_text(self.msgs[j], own, skip_id)",
     "self._text[k] = prompt_text(self.msgs[j], own)", "test_the_fetching_call_is_not_a_mention_of_the_module"),
    ("request_anchor_dropped", "a = self._anchor(i)\n", "a = None\n",
     "test_the_request_many_rounds_back_still_counts"),
]


def run_tests(gw: Path) -> tuple:
    files = sorted(str(p) for p in (gw / "tests").glob("test_docstring_compress*.py"))
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rf", "--no-header", "-p", "no:cacheprovider",
                        *files], cwd=gw, capture_output=True, text=True)
    out = p.stdout + p.stderr
    failed = [ln.split(" ")[1] for ln in out.splitlines() if ln.startswith("FAILED ")]
    return p.returncode, failed, out.strip().splitlines()[-1] if out.strip() else ""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only")
    a = ap.parse_args()
    text = SRC.read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="dc-mut-") as tmp:
        gw = Path(tmp) / "gateway"
        shutil.copytree(GW, gw, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        rc, failed, last = run_tests(gw)
        print(f"baseline: rc={rc} failed={len(failed)} :: {last}")
        if rc != 0:
            return 1
        caught = 0
        todo = [m for m in MUTANTS if not a.only or m[0] == a.only]
        for name, anchor, repl, must in todo:
            if text.count(anchor) != 1:
                print(f"MISS   {name}: anchor occurs {text.count(anchor)} times, expected 1")
                continue
            (gw / "app" / "docstring_compress.py").write_text(text.replace(anchor, repl, 1), encoding="utf-8")
            rc, failed, _ = run_tests(gw)
            hit = any(must in f for f in failed)
            caught += hit
            print(f"{'CAUGHT' if hit else 'ALIVE '} {name}: {len(failed)} red, wanted {must}")
        (gw / "app" / "docstring_compress.py").write_text(text, encoding="utf-8")
        print(f"{caught} of {len(todo)} mutants caught")
        return 0 if caught == len(todo) else 1


if __name__ == "__main__":
    sys.exit(main())
