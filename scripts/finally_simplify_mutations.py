#!/usr/bin/env python3
"""Mutation check for the finally_simplify measurement scripts: break the line an assertion reads, expect red.

    python3 scripts/finally_simplify_mutations.py        # the interpreter needs pytest

Copies `scripts/`, `cli/assets/gateway/app` and the two test files to a temp tree and mutates the COPY, so the
working tree is never edited. The baseline must be green; each mutant must turn the named test red.
"""

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GW = "cli/assets/gateway"
TESTS = [f"{GW}/tests/test_finally_simplify_ceiling.py", f"{GW}/tests/test_finally_simplify_corpus.py"]
CORE, CEIL = "scripts/finally_simplify_core.py", "scripts/finally_simplify_ceiling.py"

# (file, exact text, replacement, a substring of a test id that must fail)
MUTANTS = [
    (CORE, "(ast.Return, ast.Break, ast.Continue, ast.Raise)", "(ast.Break, ast.Continue, ast.Raise)", "return-flow"),
    (CORE, "isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant)", "isinstance(s, ast.Expr)", "cleanup()-other"),
    (CORE, 't + x[len(b):] if x.strip() else x for x in body', "x for x in body", "replaced_by_its_dedented_body"),
    (CORE, "    if _multiline_string(n.body):", "    if False:", "every_skip_reason"),
    (CORE, "    if any(x.strip() and not x.startswith(b) for x in body):", "    if False:", "every_skip_reason"),
    (CORE, '"\\n".join(lines[n.lineno - 1:fin - 1])', '"\\n".join(lines[n.lineno - 1:fin])', "loses_only_its_finally_clause"),
    (CORE, 'r"^\\s*finally\\s*:"', 'r"^\\s*finalli\\s*:"', "loses_only_its_finally_clause"),
    (CEIL, 'stats["ge50_stmt"] += s.stmt_tokens >= core.FLOOR_TOKENS', 'stats["ge50_stmt"] += s.stmt_tokens >= 0', "adds_up_by_hand"),
    (CEIL, "fresh = [s for s in sites if s.key not in seen]", "fresh = list(sites)", "dedupe_counts_one_statement"),
    (CEIL, "[0-9a-f]+ ([0-9a-f]+) [AM]", "[0-9a-f]+ ([0-9a-f]+) [AMD]", "history_counts_each_distinct_blob"),
]


def build(dst):
    for rel in ("scripts", f"{GW}/app"):
        shutil.copytree(os.path.join(ROOT, rel), os.path.join(dst, rel),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    os.makedirs(os.path.join(dst, GW, "tests"))
    for rel in TESTS + [f"{GW}/tests/conftest.py"]:
        shutil.copy(os.path.join(ROOT, rel), os.path.join(dst, rel))


def run_pytest(tree):
    p = subprocess.run([sys.executable, "-m", "pytest", *TESTS, "-q", "-rf", "-p", "no:cacheprovider"], cwd=tree,
                       capture_output=True, text=True,
                       env=dict(os.environ, CHEAPER_FEATURES_FILE=os.path.join(tree, "absent.json"),
                                PYTHONDONTWRITEBYTECODE="1"))
    lines = p.stdout.strip().splitlines()
    return p.returncode, [x for x in lines if x.startswith("FAILED")], (lines[-1] if lines else p.stderr[-200:])


def main():
    with tempfile.TemporaryDirectory(prefix="finally-mut-") as tree:
        build(tree)
        code, _, tail = run_pytest(tree)
        print("baseline:", "green" if code == 0 else "RED", "|", tail)
        bad = code != 0
        for rel, old, new, want in MUTANTS:
            path = os.path.join(tree, rel)
            text = open(path, encoding="utf-8").read()
            if text.count(old) != 1:
                print(f"NOT APPLIED ({text.count(old)} matches): {old[:60]!r}")
                bad = True
                continue
            try:
                open(path, "w", encoding="utf-8").write(text.replace(old, new))
                _, failed, _ = run_pytest(tree)
            finally:
                open(path, "w", encoding="utf-8").write(text)
            hit = [x for x in failed if want in x]
            print(("killed   " if hit else "SURVIVED ") + f"{old[:46]!r} -> {want} ({len(failed)} failing)")
            bad = bad or not hit
        return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
