#!/usr/bin/env python3
"""Mutation check for scripts/slice_simplify_ceiling.py.

Copies the script, the gateway app and the test file into a temp tree, runs the tests once unmodified
(the control: all must pass), then once per mutant with ONE line of the script broken. A mutant is
KILLED when the test named for it goes red; a mutant that survives, or that kills only the wrong test,
means the assertion it targets proves nothing. Exit 1 on any survivor or a red control.

    python3 scripts/slice_simplify_mutants.py
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = "scripts/slice_simplify_ceiling.py"
TEST = "cli/assets/gateway/tests/test_slice_simplify_ceiling.py"

# (what is broken, the exact line text, what replaces it, a substring of the test that must go red)
MUTANTS = [
    ("step guard removed", 'if st in ("absent", "none", "one", "pos"):', "if True:", "negative_or_unknown_step"),
    ("tuple guard removed", 'reason = why_tuple or ("fstring"', 'reason = ("fstring"', "may_not_be_a_list"),
    ("indexer guard removed", 'or ("indexer" if _tail(sub.value) in INDEXER_NAMES else "")', 'or ("")', "may_not_be_a_list"),
    ("f-string guard removed", '("fstring" if id(sub) in in_f else "")', '("")', "may_not_be_a_list"),
    ("array-library guard removed", '("array_lib" if arrays else "")', '("")', "may_not_be_a_list"),
    ("byte column read as characters", 'return starts[lineno - 1] + len(lines[lineno - 1][:col].decode("utf-8"))',
     "return starts[lineno - 1] + col", "offsets_survive"),
    ("lines split as text, not as the parser does", 'lines = src.encode("utf-8").splitlines(keepends=True)',
     'lines = [l.encode("utf-8") for l in src.splitlines(keepends=True)]', "offsets_survive"),
    ("one counted as the default", 'return "zero" if v == 0 else "one" if v == 1 else "pos"',
     'return "zero" if v in (0, 1) else "pos"', "never_touched"),
    ("lambda guard removed", 'elif t.type == tokenize.NAME and t.string == "lambda" and depth == 1:', "elif False:",
     "bare_lambda"),
    ("verification always true", 'out["verified"] = ast.dump(tree) == ast.dump(new_tree)', 'out["verified"] = True',
     "bare_lambda"),
    ("multi-line guard removed", "if node.lineno != node.end_lineno:", "if False:", "multi_line_slice"),
    ("empty step colon not dropped", 'if c2 is not None and st in ("none", "one", "absent"):',
     'if c2 is not None and st in ("none", "one"):', "default_is_dropped"),
    ("None lower bound not dropped", 'if lo in ("none", "zero"):', 'if lo in ("zero",):', "default_is_dropped"),
    ("None upper bound not dropped", 'if up == "none":', "if False:", "default_is_dropped"),
    ("ListComp no longer strict", "(ast.List, ast.Tuple, ast.ListComp, ast.JoinedStr)", "(ast.List, ast.Tuple, ast.JoinedStr)",
     "strict"),
    ("est gate not counted", 'm["gate_tokens"] += max(0, est_tokens(len(s["old"])) - est_tokens(len(s["new"])))',
     'm["gate_tokens"] += 0', "measure_counts"),
    ("merge takes the highest rank", "if r is not None and (best is None or r < best):",
     "if r is not None and (best is None or r > best):", "lowest_rank"),
    ("any text is taken for line-numbered", ">= 0.9 * len(live)", ">= 0.0 * len(live)", "line_numbered"),
    ("floor disabled", "if est_tokens(len(code)) < MIN_BLOCK_TOKENS:", "if est_tokens(len(code)) < 0:", "under_the_floor"),
    ("exposure not counted", 'r["exposed_lines"] += len(line) >= 8 and any(line in s for s in inputs)',
     'r["exposed_lines"] += 0', "shadow_measure_counts"),
    ("history dedupe by version", 'key.rsplit("@", 1)[0]', "key", "history_reads"),
]


def build(tmp):
    """A temp tree with the layout the tests expect: app, conftest, the script and the test file."""
    shutil.copytree(os.path.join(ROOT, "cli/assets/gateway/app"), os.path.join(tmp, "cli/assets/gateway/app"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    for rel in (TEST, SCRIPT, "cli/assets/gateway/tests/conftest.py"):
        os.makedirs(os.path.dirname(os.path.join(tmp, rel)), exist_ok=True)
        shutil.copy(os.path.join(ROOT, rel), os.path.join(tmp, rel))


# `--by-hand`: call each test function once in-process (real `pytest` imported for its marks and `MonkeyPatch`,
# but no pytest session). NOT a pytest result: a labelled stand-in for when a pytest run cannot be had.
BY_HAND = r'''
import inspect, os, pathlib, sys, tempfile
import pytest
sys.path[:0] = [os.path.join(sys.argv[1], "cli/assets/gateway/app"), os.path.join(sys.argv[1], "cli/assets/gateway/tests")]
import test_slice_simplify_ceiling as T
ok = 0
for name, fn in vars(T).items():
    marks = getattr(fn, "pytestmark", [])
    if not name.startswith("test_") or not callable(fn) or any(m.name == "skipif" and m.args and m.args[0] for m in marks):
        continue
    cases = [{}]
    for m in marks:
        if m.name == "parametrize":
            names = [n.strip() for n in m.args[0].split(",")]
            cases = [dict(zip(names, v if len(names) > 1 else (v,))) for v in m.args[1]]
    for kw in cases:
        try:
            with pytest.MonkeyPatch.context() as mp, tempfile.TemporaryDirectory() as td:
                want = inspect.signature(fn).parameters
                extra = {"monkeypatch": mp, "tmp_path": pathlib.Path(td)}
                fn(**dict(kw, **{k: v for k, v in extra.items() if k in want}))
            ok += 1
        except Exception:
            print("FAILED x::%s - failed" % name)
print("%d ran" % ok)
'''
BY_HAND_MODE = "--by-hand" in sys.argv


def run_tests(tmp):
    """(exit code, summary line, names of the failing tests)."""
    if BY_HAND_MODE:
        p = subprocess.run([sys.executable, "-c", BY_HAND, tmp], capture_output=True, text=True, cwd=tmp,
                           env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        out = p.stdout.strip().splitlines()
        bad = [l for l in out if l.startswith("FAILED ")]
        return (1 if bad or p.returncode else 0), "by hand: " + (out[-1] if out else p.stderr.strip()[-200:]), \
            [re.sub(r"^FAILED \S+::", "", l).split(" - ")[0] for l in bad]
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
    with tempfile.TemporaryDirectory(prefix="slice-mutants-") as tmp:
        build(tmp)
        code, summary, failed = run_tests(tmp)
        print("control:", summary)
        if code != 0:
            print("the unmodified script does not pass its own tests:", failed)
            return 1
        target = os.path.join(tmp, SCRIPT)
        for label, old, new, test in MUTANTS:
            if original.count(old) != 1:
                print("ERROR  %-44s the line occurs %d times, expected 1" % (label, original.count(old)))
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
