#!/usr/bin/env python3
"""Mutation check for ``scripts/url_short_ceiling.py``: break the line a test reads, see the NAMED test go red.

For each mutant it copies the script and its test into a scratch tree, applies one text replacement (asserted to match
exactly once, and asserted to change the file), runs the test functions there and requires that the named test fails. The scratch
tree is not a git checkout, so the one integration test is skipped in it; the control run says how many ran.

Run through heavy-run (it needs only python3, so a remote host can take it):
    python3 scripts/url_short_mutations.py
Exit 0 only if the control is green with enough tests run and every mutant is killed by its named test.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = os.path.join(ROOT, "scripts", "url_short_ceiling.py")
TEST = os.path.join(ROOT, "cli", "assets", "gateway", "tests", "test_url_short_ceiling.py")
MIN_CONTROL_PASSED = 19

# (name, old text, new text, test that must fail)
MUTANTS = [
    ("legend_free", "POINTER_TOK, DEF_TOK, LEGEND_TOK = 4, 5, 60", "POINTER_TOK, DEF_TOK, LEGEND_TOK = 4, 5, 0",
     "test_one_url_six_times_nets_30_at_the_pessimistic_credit"),
    ("url_floor_39", "MIN_URL = 40 ", "MIN_URL = 39 ",
     "test_a_url_of_exactly_40_characters_is_not_long_and_41_is"),
    ("prefix_floor_20", "MIN_PREFIX = 32 ", "MIN_PREFIX = 20 ",
     "test_directory_prefix_needs_32_characters_and_a_path_after_the_host"),
    ("first_use_counted_as_saved", "net0 = (n - 1) * per_use - DEF_TOK", "net0 = n * per_use - DEF_TOK",
     "test_five_uses_barely_pay_and_four_do_not"),
    ("definition_free", "net0 = (n - 1) * per_use - DEF_TOK", "net0 = (n - 1) * per_use",
     "test_five_uses_barely_pay_and_four_do_not"),
    ("legend_per_item", "net = gross - LEGEND_TOK if promoted else 0", "net = gross - LEGEND_TOK * promoted",
     "test_two_urls_share_one_legend"),
    ("token_floor_not_ceiling", "return int(math.ceil(chars / cpt))", "return int(chars / cpt)",
     "test_token_estimate_is_a_ceiling"),
    ("trailing_punctuation_kept", 'TRAIL = ".,;:!?*_"', 'TRAIL = ""',
     "test_trailing_punctuation_and_a_markdown_closing_paren_are_not_part_of_the_url"),
    ("request_ratio_4_0", "REQ_CPT = 3.5 ", "REQ_CPT = 4.0 ",
     "test_summarize_reports_net_share_and_repeat_counts"),
    ("grep_prefix_kept", 'line = GREP_PREFIX.sub("", line, count=1)', "line = line",
     "test_line_cover_strips_the_grep_prefix_and_the_diff_marker_only_in_its_mode"),
    ("diff_marker_kept", 'line = DIFF_MARK.sub("", line, count=1)', "line = line",
     "test_line_cover_strips_the_grep_prefix_and_the_diff_marker_only_in_its_mode"),
    ("every_url_counts_as_repeated", "if url_counts[url] >= 2]", "if url_counts[url] >= 1]",
     "test_line_cover_counts_a_repeated_url_only_when_its_line_repeats"),
    ("listing_urls_not_unique", 'f"#{i:<3} fix the thing number {i:<3} {prefix}/{i}"',
     'f"#{i:<3} fix the thing number {i:<3} {prefix}/1"',
     "test_a_listing_of_30_urls_sharing_a_prefix_pays_on_the_prefix_and_not_on_the_whole_url"),
    ("breakeven_off_by_ten", "while (n - 1) * per_use - DEF_TOK - LEGEND_TOK <= 0:",
     "while (n - 1) * per_use - DEF_TOK - LEGEND_TOK <= 10:",
     "test_breakeven_table_agrees_with_the_direct_computation"),
]


# The tests are plain functions with `assert`, and use pytest for one thing, `mark.skipif`. This runner calls them
# directly with a stub for that decorator, so the check needs only python3 (a remote heavy-run host has no pytest).
# pytest runs the same file separately, in CI and under heavy-run; this runner is not a replacement for it.
RUNNER = r'''
import json, sys, types
sys.path.insert(0, "cli/assets/gateway/tests")
class _Mark:
    def skipif(self, cond, reason=""):
        def deco(fn):
            fn._skip = bool(cond)
            return fn
        return deco
stub = types.ModuleType("pytest")
stub.mark = _Mark()
sys.modules["pytest"] = stub
import test_url_short_ceiling as t
passed, failed, skipped = [], [], []
for name in sorted(n for n in dir(t) if n.startswith("test_")):
    fn = getattr(t, name)
    if getattr(fn, "_skip", False):
        skipped.append(name)
        continue
    try:
        fn()
        passed.append(name)
    except BaseException:
        failed.append(name)
print("RESULT " + json.dumps({"passed": passed, "failed": failed, "skipped": skipped}))
'''


def run_tests(tree: str) -> tuple[int, int, int, set[str], str]:
    r = subprocess.run([sys.executable, "-c", RUNNER], cwd=tree, capture_output=True, text=True, timeout=180)
    out = r.stdout + r.stderr
    m = re.search(r"^RESULT (.*)$", out, flags=re.M)
    if not m:
        return 0, 1, 0, {"<runner crashed>"}, out
    res = json.loads(m.group(1))
    return len(res["passed"]), len(res["failed"]), len(res["skipped"]), set(res["failed"]), out


def build_tree(script_text: str) -> str:
    tree = tempfile.mkdtemp(prefix="url_short_mut_")
    os.makedirs(os.path.join(tree, "scripts"))
    os.makedirs(os.path.join(tree, "cli", "assets", "gateway", "tests"))
    with open(os.path.join(tree, "scripts", "url_short_ceiling.py"), "w") as fh:
        fh.write(script_text)
    shutil.copy(TEST, os.path.join(tree, "cli", "assets", "gateway", "tests", "test_url_short_ceiling.py"))
    return tree


def main() -> int:
    with open(SCRIPT) as fh:
        original = fh.read()
    ok = True
    tree = build_tree(original)
    try:
        passed, failed, skipped, names, out = run_tests(tree)
    finally:
        shutil.rmtree(tree, ignore_errors=True)
    print(f"control: {passed} passed, {failed} failed, {skipped} skipped")
    if failed or passed < MIN_CONTROL_PASSED:
        print(out[-1500:])
        print("CONTROL NOT GREEN OR TOO FEW TESTS RAN: no mutant result can be trusted")
        return 1
    killed = 0
    for name, old, new, named in MUTANTS:
        count = original.count(old)
        if count != 1:
            print(f"{name}: anchor matched {count} times, not 1")
            ok = False
            continue
        mutated = original.replace(old, new)
        if mutated == original:
            print(f"{name}: the mutation changed nothing")
            ok = False
            continue
        tree = build_tree(mutated)
        try:
            passed, failed, skipped, names, _ = run_tests(tree)
        finally:
            shutil.rmtree(tree, ignore_errors=True)
        hit = named in names
        killed += hit
        ok = ok and hit
        print(f"{name}: {'KILLED' if hit else 'SURVIVED'} by {named}; {failed} failed in all ({sorted(names)})")
    print(f"{killed} of {len(MUTANTS)} mutants killed by their named test")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
