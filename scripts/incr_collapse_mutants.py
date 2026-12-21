#!/usr/bin/env python3
"""Mutation check for scripts/incr_collapse_ceiling.py.

Copies the script, its sibling `fmt_simplify_ceiling.py`, the gateway app and the test file into a temp tree, runs
the tests once unmodified (the control: all must pass), then once per mutant with ONE piece of the script broken.
A mutant is KILLED when the test named for it goes red; one that survives, or kills only the wrong test, means the
assertion it targets proves nothing. Exit 1 on any survivor or a red control.

    python3 scripts/incr_collapse_mutants.py
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = "scripts/incr_collapse_ceiling.py"
TEST = "cli/assets/gateway/tests/test_incr_collapse_ceiling.py"

# (what is broken, the exact text, what replaces it, a substring of the test that must go red)
MUTANTS = [
    ("run floor lowered to two", "MIN_RUN = 3", "MIN_RUN = 2", "below_the_guardrail"),
    ("pairs no longer separated", 'if r["len"] < MIN_RUN:', "if False:", "below_the_guardrail"),
    ("a bool counts as an int", "and type(node.value) is int:", "and isinstance(node.value, int):", "rule_does_not_hold"),
    ("another counter no longer ends a run", "info[j][:2] == info[i][:2]", "info[j][0] == info[i][0]", "rule_does_not_hold"),
    ("`n = 1 - n` read as an increment", "and b.right.id == name and isinstance(b.op, ast.Add)", "and b.right.id == name",
     "rule_does_not_hold"),
    ("a comment inside a run is not seen", 'return "clean" if not between.strip(', 'return "clean" if True or between.strip(',
     "excluded_from_the_ceiling"),
    ("float runs accepted", 'if r["num"] == "float":', "if False:", "excluded_from_the_ceiling"),
    ("attribute and subscript targets accepted", 'if r["kind"] != "name":', "if False:", "excluded_from_the_ceiling"),
    ("mixed forms accepted", 'if r["form"] == "mixed":', "if False:", "excluded_from_the_ceiling"),
    ("subtraction read as addition", "else _sign(stmt.op) * v", "else v", "signs_are_summed"),
    ("byte columns read as characters", 'lines = src.encode("utf-8").splitlines(keepends=True)',
     'lines = [l.encode("latin-1", "replace") for l in src.splitlines(keepends=True)]', "multibyte_character"),
    ("net zero not flagged", '"net_zero": total == 0}', '"net_zero": False}', "net_zero_total"),
    ("size gate not clamped", 'return max(0, est_tokens(len(r["old"])) - est_tokens(len(r["new"])))',
     'return est_tokens(len(r["old"])) - est_tokens(len(r["new"]))', "is_not_shorter"),
    ("else, finally and handler blocks not walked", 'for field in ("body", "orelse", "finalbody"):',
     'for field in ("body",):', "every_kind_of_block"),
    ("distinct not deduplicated", "if distinct and key in seen:", "if False:", "distinct_counts_a_run_once"),
    ("tokens saved not tallied", 'out["tokens_saved"] += g', 'out["tokens_saved"] += 0', "distinct_counts_a_run_once"),
    ("gapped lists not collected", "gapped.extend(_gapped_in(stmts))", "pass", "gapped_upper_bound"),
    ("js decrement read as an increment", '(1 if mark == "++" else -1)', "(1)", "js_step"),
    ("js run floor lowered", "if j - i >= MIN_RUN:", "if j - i >= 2:", "three_adjacent_lines"),
]


def build(tmp):
    """A temp tree with the layout the tests expect: app, conftest, both scripts and the test file."""
    shutil.copytree(os.path.join(ROOT, "cli/assets/gateway/app"), os.path.join(tmp, "cli/assets/gateway/app"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    for rel in (TEST, SCRIPT, "scripts/fmt_simplify_ceiling.py", "cli/assets/gateway/tests/conftest.py"):
        os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
        shutil.copy(os.path.join(ROOT, rel), os.path.join(tmp, rel))


def run_tests(tmp):
    """(exit code, summary line, names of the failing tests)."""
    p = subprocess.run([sys.executable, "-m", "pytest", os.path.join(tmp, TEST), "-q", "-p", "no:cacheprovider",
                        "--tb=no", "-rf"], capture_output=True, text=True, cwd=tmp,
                       env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    lines = p.stdout.strip().splitlines()
    failed = [re.sub(r"^FAILED \S+::", "", l).split(" - ")[0] for l in lines if l.startswith("FAILED ")]
    return p.returncode, (lines[-1] if lines else p.stderr.strip()[-200:]), failed


def main():
    with open(os.path.join(ROOT, SCRIPT), encoding="utf-8") as fh:
        original = fh.read()
    bad = 0
    with tempfile.TemporaryDirectory(prefix="incr-mutants-") as tmp:
        build(tmp)
        code, summary, failed = run_tests(tmp)
        print("control:", summary)
        if code != 0:
            print("the unmodified script does not pass its own tests:", failed)
            return 1
        target = os.path.join(tmp, SCRIPT)
        for label, old, new, test in MUTANTS:
            if original.count(old) != 1:
                print("ERROR  %-44s the text occurs %d times, expected 1" % (label, original.count(old)))
                bad += 1
                continue
            with open(target, "w", encoding="utf-8") as fh:
                fh.write(original.replace(old, new))
            code, summary, failed = run_tests(tmp)
            hit = [f for f in failed if test in f]
            verdict = "KILLED  " if hit else ("WRONG   " if failed else "SURVIVED")
            bad += not hit
            print("%s %-44s %s; named test %s" % (verdict, label, summary, "red" if hit else "NOT red"))
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(original)
    print("mutants: %d, killed by their named test: %d" % (len(MUTANTS), len(MUTANTS) - bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
