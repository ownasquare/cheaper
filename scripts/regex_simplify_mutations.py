#!/usr/bin/env python3
"""Mutation check for `regex_simplify`: break one guard at a time, require a test to go red.

HOW IT WORKS
  It copies the module, its test file, `layer_kit.py`, the gateway `conftest.py` and the measurement
  script into a TEMPORARY tree (never the working tree, so a hook that commits the checkout can never
  capture a mutated file), runs the tests once unmutated as the positive control, then for each
  mutant replaces ONE exact anchor in the copy, runs the same tests, and records the names of the
  tests that failed. A mutant that leaves every test green SURVIVES. Each anchor must occur exactly
  once in the source and the change must be visible in the copy (an edit that did not land would
  otherwise read as a survivor, or worse, as a kill).

  Some mutants are expected to SURVIVE and are marked so: a guard that a second guard also covers
  cannot be broken on its own (the literal-token check and the value check both refuse an implicit
  concatenation; the final tree comparison re-proves what the offsets already guarantee). Those are
  defense in depth, reported as such, not hidden.

Run it through the heavy-run wrapper, local, with Python 3.11:
  python3 scripts/regex_simplify_mutations.py
Exit 0 when every mutant behaves as marked, 1 otherwise. Prints the mutant, the verdict and up to
three failing test names; never pattern text.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
APP = os.path.join(ROOT, "cli", "assets", "gateway", "app")
TESTS = os.path.join(ROOT, "cli", "assets", "gateway", "tests")
SRC = "regex_simplify.py"

# (name, expect, [(anchor, replacement), ...])
MUTANTS = [
    ("gate_always_says_same", "kill",
     [("    return (repr(t.data), st.flags, st.groups, tuple(sorted(st.groupdict.items())))",
       '    return ("same",)')]),
    ("group_rule_off", "kill", [("                if plain:", "                if False:")]),
    ("min_length_20_to_10", "kill",
     [("MIN_PATTERN_CHARS = 20                  # spec 4.3", "MIN_PATTERN_CHARS = 10                  # spec 4.3")]),
    ("exact_marker_ignored", "kill",
     [("    return any(m in window for m in EXACT_MARKERS)", "    return False")]),
    ("flag_aliases_lost", "kill",
     [("_FLAG_NAMES = {name: int(f) for name, f in re.RegexFlag.__members__.items()}",
       "_FLAG_NAMES = {f.name: int(f) for f in re.RegexFlag}")]),
    ("rebinding_ignored", "kill", [("    return names - other", "    return names")]),
    ("byte_column_used_as_character_column", "kill",
     [('    return base + len(source[base:end].encode("utf-8")[:byte_col].decode("utf-8", "ignore"))',
       "    return base + byte_col")]),
    ("delimiter_unescaped_outside_a_class", "kill",
     [("                if d in _OUT_UNESC and d != delimiter:", "                if d in _OUT_UNESC:")]),
    ("class_end_never_found", "kill",
     [('        if c == "]":\n            return j', '        if c == "]":\n            return -1')]),
    ("spans_applied_unsorted", "kill",
     [("    for s, e, r in sorted(spans):", "    for s, e, r in spans:")]),
    ("token_estimate_rounds_up", "kill",
     [("        return int(max(0, self.saved_chars) / 3.5)", "        return int(max(0, self.saved_chars) / 3.5) + 1")]),
    ("literal_cap_not_enforced", "kill",
     [('                skipped["too_many_literals"] += 1\n                break',
       '                skipped["too_many_literals"] += 1')]),
    ("size_cap_not_enforced", "kill",
     [("        if not isinstance(source, str) or len(source) > max_chars:",
       "        if not isinstance(source, str):")]),
    ("concatenation_both_guards_removed", "kill",
     [("    return len(toks) == 1 and toks[0].type == tokenize.STRING", "    return True"),
      ("            if value != arg.value:", "            if False:")]),
    ("middle_hyphen_rule_widened", "kill",
     [('            elif d == "-" and (s == first or e == j):', '            elif d == "-":')]),
    # Defense in depth: each of these is also covered by another guard, so no test can fail on it alone.
    ("concatenation_token_guard_alone", "survive",
     [("    return len(toks) == 1 and toks[0].type == tokenize.STRING", "    return True")]),
    ("final_tree_comparison_removed", "survive",
     [("            if ast.dump(tree) != ast.dump(new_tree):", "            if False:")]),
]


def _copy_tree(dst: str) -> dict:
    app = os.path.join(dst, "cli", "assets", "gateway", "app")
    tests = os.path.join(dst, "cli", "assets", "gateway", "tests")
    scripts = os.path.join(dst, "scripts")
    for d in (app, tests, scripts):
        os.makedirs(d)
    for name in (SRC, "layer_kit.py"):
        shutil.copy(os.path.join(APP, name), app)
    for name in ("test_regex_simplify.py", "conftest.py"):
        shutil.copy(os.path.join(TESTS, name), tests)
    shutil.copy(os.path.join(HERE, "regex_simplify_measure.py"), scripts)
    return {"src": os.path.join(app, SRC), "test": os.path.join(tests, "test_regex_simplify.py"),
            "cwd": dst}


def _run(paths: dict) -> tuple:
    p = subprocess.run([sys.executable, "-m", "pytest", paths["test"], "-q", "-p", "no:cacheprovider",
                        "--no-header", "-rf"], cwd=paths["cwd"], capture_output=True, text=True)
    failed = [ln.split(" ", 2)[1].split("::")[-1] for ln in p.stdout.splitlines() if ln.startswith("FAILED ")]
    tail = p.stdout.strip().splitlines()[-1] if p.stdout.strip() else ""
    return p.returncode, failed, tail


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="regex-simplify-mut-")
    bad = 0
    try:
        paths = _copy_tree(tmp)
        original = open(paths["src"], encoding="utf-8").read()
        rc, failed, tail = _run(paths)
        print(f"control (unmutated): rc={rc} {tail}")
        if rc != 0:
            print("positive control failed: the unmutated tests are not green, so no verdict is valid")
            return 2
        for name, expect, edits in MUTANTS:
            text = original
            for anchor, repl in edits:
                if text.count(anchor) != 1:
                    print(f"{name}: ANCHOR NOT UNIQUE ({text.count(anchor)}) -- fix the mutant list")
                    bad += 1
                    break
                text = text.replace(anchor, repl)
            else:
                with open(paths["src"], "w", encoding="utf-8") as fh:
                    fh.write(text)
                landed = open(paths["src"], encoding="utf-8").read() == text and text != original
                rc, failed, tail = _run(paths)
                with open(paths["src"], "w", encoding="utf-8") as fh:
                    fh.write(original)
                if not landed:
                    print(f"{name}: EDIT DID NOT LAND")
                    bad += 1
                    continue
                killed = rc != 0
                verdict = "killed" if killed else "SURVIVED"
                ok = killed == (expect == "kill")
                bad += 0 if ok else 1
                shown = ", ".join(failed[:3]) + (" ..." if len(failed) > 3 else "")
                print(f"{'ok ' if ok else 'BAD'} {name}: {verdict} (expected {expect}); "
                      f"{len(failed)} failed: {shown}")
        if open(paths["src"], encoding="utf-8").read() != original:
            print("temp copy was not restored")
            bad += 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("ALL MUTANTS AS MARKED" if bad == 0 else f"{bad} PROBLEM(S)")
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
