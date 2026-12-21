#!/usr/bin/env python3
"""Mutation check for `tokenizer_norm`: break the module one line at a time and require the test file to go red.

A green test run only proves the tests passed, not that they could have failed. This copies the module, its two
neighbours and the test file into a temporary directory, runs the unmutated copy (the CONTROL, which must pass), then
applies each mutation below to a fresh copy and runs the tests again. A mutant is KILLED when the run fails, and the
first failing test is printed. Any survivor, or a red control, exits 1.

Each mutation is an exact-text replacement that must match the source exactly once, so a refactor that moves a line
makes this script fail loudly instead of silently testing nothing.

Run it through heavy-run (it starts one pytest per mutant):
    heavy-run.py --local --reason "mutation check" -- python3 scripts/tokenizer_norm_mutants.py
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
APP = os.path.join(ROOT, "cli", "assets", "gateway", "app")
TESTS = os.path.join(ROOT, "cli", "assets", "gateway", "tests")
MODULE = "tokenizer_norm.py"
APP_FILES = (MODULE, "tokenizer_norm_approved.json", "layer_kit.py", "features.py")
TEST_FILES = ("conftest.py", "test_tokenizer_norm.py")

MUTANTS = (
    ("fence content unprotected", "            fence = (m.group(1)[0], len(m.group(1)))", "            fence = None"),
    ("indented code unprotected", "if (_INDENT.match(ln) or _PROTECT.match(ln)", "if (_PROTECT.match(ln)"),
    ("table/quote/diff lines unprotected", "or _PROTECT.match(ln) or _ERRORISH.match(ln)", "or _ERRORISH.match(ln)"),
    ("inline code and quotes not held out",
     "    work = _SPAN.sub(hold, line) if (\"`\" in line or '\"' in line or \"\\u201c\" in line) else line",
     "    work = line"),
    ("leading indentation collapsed", "    lead, body = work[:k], work[k:]", "    lead, body = \"\", work"),
    ("meaning check removed", "    if not ok:\n        return NormResult(text, False, \"invariant_violation\")",
     "    if False:\n        return NormResult(text, False, \"invariant_violation\")"),
    ("thinking stand-down removed", "    if _has_thinking_history(body):\n        return Plan(\"thinking\", tokenizer=tid)",
     "    if False:\n        return Plan(\"thinking\", tokenizer=tid)"),
    ("approved list ignored in on",
     "rules = canon(r for r in appr.get(tid, ()) if r in APPLICABLE and r in cand)", "rules = canon(APPLICABLE)"),
    ("observe-only rule applied", "APPLICABLE = tuple(r.name for r in RULES if r.applies)", "APPLICABLE = RULE_NAMES"),
    ("harness text treated as the user's", "    return bool(_HARNESS.search(text))", "    return False"),
    ("assistant turns touched", "if not isinstance(m, dict) or m.get(\"role\") != \"user\":",
     "if not isinstance(m, dict) or m.get(\"role\") not in (\"user\", \"assistant\"):"),
    ("blank_lines keeps two", "if \"blank_lines\" in rules and blank_run > 1:", "if \"blank_lines\" in rules and blank_run > 2:"),
    ("memo key ignores the rules", "    key = (RULES_VERSION, rules, hashlib", "    key = (RULES_VERSION, (), hashlib"),
    ("tokenizer cut moved to 4.8", "ver >= (4, 7)", "ver >= (4, 8)"),
    ("shadow rewrites the request", "if (mode == \"on\" and plan.reason == \"ok\") else body",
     "if plan.reason == \"ok\" else body"),
    ("fast path misses edge blanks", "    r\"\\A\\s\", r\"\\s\\Z\", r\" [,;.!?](?=\\s|$)\")), re.M)",
     "    r\" [,;.!?](?=\\s|$)\")), re.M)"),
    ("oversized block processed", "    if len(text) > MAX_BLOCK_CHARS:", "    if False:"),
    ("code-like block processed", "    if _looks_like_code(lines, fenced):\n        raise _Skip(\"code_like\")",
     "    if False:\n        raise _Skip(\"code_like\")"),
    ("no_approved_rules not a skip", "        if not rules:\n            return Plan(\"no_approved_rules\", tokenizer=tid)",
     "        if False:\n            return Plan(\"no_approved_rules\", tokenizer=tid)"),
    ("non-anthropic family allowed on", "        if family not in ON_FAMILIES:\n            return Plan(\"family\", tokenizer=tid)",
     "        if False:\n            return Plan(\"family\", tokenizer=tid)"),
)


def stage(dest: str, source: str) -> str:
    """Copy the files into `dest`; returns the path of the module copy. `source` is the module text to use."""
    os.makedirs(os.path.join(dest, "app"))
    os.makedirs(os.path.join(dest, "tests"))
    for f in APP_FILES:
        if f == MODULE:
            with open(os.path.join(dest, "app", f), "w", encoding="utf-8") as fh:
                fh.write(source)
        else:
            shutil.copy(os.path.join(APP, f), os.path.join(dest, "app", f))
    for f in TEST_FILES:
        shutil.copy(os.path.join(TESTS, f), os.path.join(dest, "tests", f))
    return os.path.join(dest, "app", MODULE)


def run_tests(dest: str) -> tuple:
    """(passed, first failing test name or '')."""
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-x", "-p", "no:cacheprovider", "--tb=no",
                        os.path.join(dest, "tests", "test_tokenizer_norm.py")],
                       capture_output=True, text=True, cwd=dest, timeout=600)
    first = ""
    m = re.search(r"^FAILED \S*::(\S+)", p.stdout, re.M)
    if m:
        first = m.group(1)
    return p.returncode == 0, first


def main() -> int:
    with open(os.path.join(APP, MODULE), encoding="utf-8") as fh:
        src = fh.read()
    for name, old, _new in MUTANTS:
        if src.count(old) != 1:
            print("MUTATION TEXT NOT FOUND EXACTLY ONCE (%d): %s" % (src.count(old), name), file=sys.stderr)
            return 2
    killed = 0
    survivors = []
    with tempfile.TemporaryDirectory(prefix="tn-mutants-") as tmp:
        ctl = os.path.join(tmp, "control")
        stage(ctl, src)
        ok, first = run_tests(ctl)
        print("control (unmutated): %s" % ("passed" if ok else "FAILED on " + first))
        if not ok:
            return 1
        for i, (name, old, new) in enumerate(MUTANTS):
            d = os.path.join(tmp, "m%02d" % i)
            stage(d, src.replace(old, new, 1))
            ok, first = run_tests(d)
            if ok:
                survivors.append(name)
                print("SURVIVED  %s" % name)
            else:
                killed += 1
                print("killed    %-40s by %s" % (name, first or "(a collection error)"))
    print("%d of %d mutants killed" % (killed, len(MUTANTS)))
    return 0 if not survivors else 1


if __name__ == "__main__":
    sys.exit(main())
