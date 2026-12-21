#!/usr/bin/env python3
"""Mutation check for local_test_gen: break one guarded line at a time, run its test file against
the broken copy, and require at least one named test to go red.

Stdlib only, so it runs under any python3 (heavy-run --remote-only puts it on the FMP host). The tests
themselves need pytest, so the interpreter that has it is passed as --pytest-python. Nothing in the
repository is touched: every mutant lives in a temporary copy of the app and the test file.

    python3 scripts/local_test_gen_mutations.py --pytest-python <python with pytest and fastapi>

Exit 0 when the control passes and every mutant is killed; 1 otherwise. A mutant whose `old` text is
not found exactly once is an error, never a silent skip (a mutation that did not apply proves nothing).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GW = os.path.join(ROOT, "cli", "assets", "gateway")
TARGET = "local_test_gen.py"
TESTS = "test_local_test_gen.py"

# (name, old text, new text). Each old text must occur exactly once in local_test_gen.py.
MUTANTS = [
    ("prompt length cap removed", "MAX_PROMPT_CHARS = 400", "MAX_PROMPT_CHARS = 10_000_000"),
    ("floats accepted as literals", "        return False\n    if isinstance(node, ast.UnaryOp)",
     "        return True\n    if isinstance(node, ast.UnaryOp)"),
    ("unparenthesised tuple accepted", "if isinstance(node, ast.Tuple) and not src.strip().startswith(\"(\"):",
     "if False:"),
    ("unknown request fields allowed", "if set(body) - ALLOWED_KEYS:", "if False:"),
    ("tools key allowed", '"top_p", "top_k", "metadata"})', '"top_p", "top_k", "metadata", "tools"})'),
    ("history allowed", "if len(msgs) != 1 or", "if False or"),
    ("tool_result not refused", "if lk.last_user_has_tool_result(body):", "if False:"),
    ("system prompt unchecked", 'if not _system_ok(body.get("system")):', "if False:"),
    ("format words allowed in a persona", "and not _FORMAT_WORDS.search(s))", ")"),
    ("extra content blocks allowed", "len(content) == 1 and isinstance(content[0], dict)",
     "len(content) >= 1 and isinstance(content[0], dict)"),
    ("max_tokens unchecked", "mt < lk.est_tokens(len(answer))", "mt < 0"),
    ("off mode still runs", 'if mode == "off":\n            return None', "if False:\n            return None"),
    ("shadow answers", 'if mode != "on":\n            return None', 'if mode == "off":\n            return None'),
    ("non-anthropic family considered", 'if family != "anthropic" or not isinstance(body, dict):',
     "if not isinstance(body, dict):"),
    ("calls_avoided wrong", "calls_avoided=1,", "calls_avoided=0,"),
    ("a model is named for the row", "model=None, token_class", 'model="claude-sonnet-4-6", token_class'),
    ("tokens_avoided overstated", "p.in_chars // 4 + p.out_chars // 4", "p.in_chars * 4 + p.out_chars * 4"),
    ("record failure raised", 'ctr.bump(f"{LAYER}.record_error")', "raise"),
    ("stop_reason wrong", '"stop_reason": "end_turn",\n            "stop_sequence": None, "usage"',
     '"stop_reason": "max_tokens",\n            "stop_sequence": None, "usage"'),
    ("ping event dropped", ',\n           _sse("ping", {"type": "ping"})]', "]"),
    ("output_tokens not cumulative", '"usage": {"output_tokens": out_tok}}),', '"usage": {"output_tokens": 1}}),'),
    ("trailing question mark kept", r"[\s.!?]*$", r"[\s.!]*$"),
    ("reversed range accepted", "if lo > hi:\n            return None", "if False:\n            return None"),
    ("non-int parameter types accepted", r":\s*int\s*$", r":\s*\w+\s*$"),
    ("boundary values drop the inner ones", "{lo - 1, lo, lo + 1, hi - 1, hi, hi + 1}", "{lo - 1, lo, hi, hi + 1}"),
    ("unittest compares unequal", "self.assertEqual({s.call_src}, {s.expected_src})",
     "self.assertNotEqual({s.call_src}, {s.expected_src})"),
    ("None compared with equality", '{"None": "is None", "True": "is True", "False": "is False"}',
     "{}"),
]


def stage(workdir: str, source: str) -> str:
    """A fresh copy of the app dir and the test file under `workdir`, with `source` as the module."""
    if os.path.isdir(workdir):
        shutil.rmtree(workdir)
    shutil.copytree(os.path.join(GW, "app"), os.path.join(workdir, "app"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    os.makedirs(os.path.join(workdir, "tests"))
    for name in ("conftest.py", TESTS):
        shutil.copy(os.path.join(GW, "tests", name), os.path.join(workdir, "tests", name))
    with open(os.path.join(workdir, "app", TARGET), "w", encoding="utf-8") as fh:
        fh.write(source)
    return workdir


def run_tests(py: str, workdir: str) -> tuple:
    """(passed count, failed test names, last output line). A run that collected nothing is not a pass."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run([py, "-m", "pytest", os.path.join("tests", TESTS), "-q", "-p", "no:cacheprovider",
                        "-rfE", "--tb=no"], cwd=workdir, env=env, capture_output=True, text=True)
    out = p.stdout + p.stderr
    failed = sorted(set(re.findall(r"^(?:FAILED|ERROR) \S*?::(\S+)", out, re.M)))
    m = re.search(r"(\d+) passed", out)
    return (int(m.group(1)) if m else 0), failed, out.strip().splitlines()[-1:] or [""]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--pytest-python", default=sys.executable)
    ap.add_argument("--report", default="", help="write the JSON report here")
    args = ap.parse_args()
    with open(os.path.join(GW, "app", TARGET), encoding="utf-8") as fh:
        original = fh.read()
    work = tempfile.mkdtemp(prefix="ltg-mut-")
    results, bad, passed = [], False, 0
    try:
        passed, failed, tail = run_tests(args.pytest_python, stage(os.path.join(work, "w"), original))
        print(f"control: {passed} passed, {len(failed)} failed  {tail[0]}")
        if passed == 0 or failed:
            print("CONTROL IS NOT GREEN: the mutants prove nothing")
            return 1
        for name, old, new in MUTANTS:
            n = original.count(old)
            if n != 1:
                print(f"ERROR  {name}: old text found {n} times, expected 1")
                bad = True
                continue
            p2, f2, _ = run_tests(args.pytest_python, stage(os.path.join(work, "w"), original.replace(old, new)))
            killed = bool(f2) or p2 == 0
            bad = bad or not killed
            results.append({"mutant": name, "killed": killed, "failed_tests": f2[:6], "passed": p2})
            print(f"{'killed  ' if killed else 'SURVIVED'} {name}  ({len(f2)} red: {', '.join(f2[:2])})")
    finally:
        shutil.rmtree(work, ignore_errors=True)
    k = sum(r["killed"] for r in results)
    print(f"{k} of {len(MUTANTS)} mutants killed" + ("" if not bad else "  (INCOMPLETE OR SURVIVORS)"))
    if args.report:
        try:
            with open(args.report, "w", encoding="utf-8") as fh:
                json.dump({"control_passed": passed, "results": results}, fh, indent=1)
        except OSError as e:
            print(f"report not written: {e.__class__.__name__}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
