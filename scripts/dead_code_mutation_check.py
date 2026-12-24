#!/usr/bin/env python3
"""Mutation check for dead_code: break each protection in a COPY and require its named test to go red.

    python3 scripts/dead_code_mutation_check.py [--python PATH]      # run under heavy-run, it starts pytest

The tracked files are never edited. A control run must be green first; each mutation must (1) apply exactly once,
(2) turn at least one test red, and (3) turn red one of the tests named for it. A survivor exits 1.
Layered defences (the reparse guard behind the never-empty-a-body guard) need a compound mutation, so a mutation
is a list of (old, new) replacements applied together.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
GW = os.path.join(ROOT, "cli", "assets", "gateway")
FILES = ["tests/conftest.py", "tests/ci_budget.py", "tests/test_dead_code.py"]     # plus the whole of app/
REPARSE = ('        ast.parse("\\n".join(ln for k, ln in enumerate(lines, 1) if k not in gone))\n',
           '        pass\n')

M = [  # (name, [(old, new), ...], substrings of the tests that must go red)
    ("all-exempts", [('"__getattr__", "__all__"})', '"__getattr__"})')], ["all_exports", "all_anything"]),
    ("getattr-exempts", [('frozenset({"getattr", "hasattr",', 'frozenset({"hasattr",')], ["getattr"]),
    ("importlib-exempts", [('if root == "importlib":', 'if False:')], ["importlib"]),
    ("nested-binding", [("if id(node) not in top_ids:", "if False:")], ["nested_binding"]),
    ("star-import", [('if any(al.name == "*" for al in s.names):', "if False:")], ["star_import"]),
    ("future-import", [('and s.module == "__future__":', "and s.module == '__no__':")], ["future"]),
    ("comment-exempts", [('any("#" in ln or ";" in ln for ln in', 'any(False for ln in')], ["noqa"]),
    ("partly-used", [("if not any(flags):", "if not all(flags):")], ["partly_used"]),
    ("string-names", [("        names.update(_IDENT.findall(s))\n    for m", "        pass\n    for m")],
     ["string_annotation", "string_mention"]),
    ("type-comment", [("    for m in _TYPE_COMMENT.findall(source):\n        names.update(_IDENT.findall(m))",
                       "    for m in _TYPE_COMMENT.findall(source):\n        pass")], ["type_comment"]),
    ("arg-names", [("names.add(node.arg)", "pass")], ["fixture_argument"]),
    ("docstring-excluded", [("if isinstance(node.value, str) and id(node) not in docstrings:",
                             "if isinstance(node.value, str):")], ["docstring_mention"]),
    ("redefined", [("            if not isinstance(node, ast.Module):\n                names.add(node.name)",
                    "            pass")], ["redefined"]),
    ("hub", [("if used == 0 and len(imports) * 2 >= len(body):", "if False:")], ["partly_used_import_is_counted"]),
    ("terminators", [("_TERMINATORS = (ast.Return, ast.Raise, ast.Continue, ast.Break)",
                      "_TERMINATORS = (ast.Return, ast.Raise)")], ["continue", "break"]),
    ("generator-guard", [("if any(isinstance(n, _KEEP) for st in group for n in ast.walk(st)):", "if False:")],
     ["same_kind", "global_or_nonlocal"]),
    ("if-false-with-else", [("and _is_false(st.test) and not st.orelse]", "and _is_false(st.test)]")],
     ["not_provably_dead"]),
    ("only-the-literals", [("type(test.value) is int and test.value == 0", "test.value == 0")], ["not_provably_dead"]),
    ("never-empty-a-body", [("if len(drop) == len(live):", "if False:"), REPARSE], ["not_provably_dead"]),
    ("semicolon-line", [('if any(";" in lines[k - 1] for k in range(a, b + 1)):', "if False:"), REPARSE],
     ["not_provably_dead"]),
    ("first-read-only", [("key not in seen_reads and key not in touched", "True")], ["second_read"]),
    ("touched-by-edit", [("key not in seen_reads and key not in touched", "key not in seen_reads")],
     ["edit_before_read"]),
    ("whole-read-only", [('whole = inp.get("offset") is None and inp.get("limit") is None', "whole = True")],
     ["partial_offset", "partial_limit"]),
    ("ineligible-files", [('("__init__.py", "conftest.py")', "()")], ["init_file", "conftest"]),
    ("python-only", [('elif not key.endswith(".py"):', "elif False:")], ["javascript", "stub_file"]),
    ("size-gate", [("if len(source) < MIN_BLOCK_CHARS:", "if False:")], ["too_small"]),
    ("net-gate", [("if net < MIN_NET_TOKENS:", "if False:")], ["below_net_gate"]),
    ("numbered-from-one", [("int(m.group(2)) != i + 1", "False")], ["numbered_from_five"]),
    ("listing-cap", [("if len(lst.contents) > MAX_LISTING_LINES:", "if False:")], ["listing_cap"]),
    ("marker", [("kept + [marker] + list(lst.rest)", "kept + list(lst.rest)")], ["strips_the_first_whole_read"]),
    ("off-mode", [('if mode == "off":', "if False:")], ["off_by_default"]),
    ("shadow-mode", [('applied = mode == "on" and st.stripped > 0', "applied = st.stripped > 0")],
     ["shadow_records"]),
    ("literal-header", [("if _literal(headers):", "if False:")], ["kill_switches"]),
    ("never-raises", [('    except Exception:\n        FAULTS["pre_forward"] += 1',
                       '    except ZeroDivisionError:\n        FAULTS["pre_forward"] += 1')], ["fault_leaves"]),
    ("errored-read", [('elif blk.get("is_error"):', "elif False:")], ["errored_read"]),
]


def pytest_run(py, work):
    cmd = [py, "-m", "pytest", "tests/test_dead_code.py", "-q", "-p", "no:cacheprovider", "-rf",
           "-k", "not cold_pass"]
    r = subprocess.run(cmd, cwd=work, capture_output=True, text=True)
    failed = re.findall(r"^FAILED (\S+)", r.stdout, re.M)
    return r.returncode, failed, r.stdout.strip().splitlines()[-1:] or [""]


def fresh(work):
    # layer_kit pulls in other app modules, so copy them all rather than list them
    shutil.copytree(os.path.join(GW, "app"), os.path.join(work, "app"), dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns("__pycache__"))
    for rel in FILES:
        dst = os.path.join(work, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copyfile(os.path.join(GW, rel), dst)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--python", default=sys.executable)
    py = ap.parse_args().python
    work = tempfile.mkdtemp(prefix="dead-code-mutation-")
    bad = []
    try:
        fresh(work)
        code, failed, tail = pytest_run(py, work)
        print("control:", tail[0])
        if code != 0 or failed:
            print("CONTROL IS NOT GREEN: no mutation result can be trusted")
            return 2
        for name, edits, expect in M:
            fresh(work)
            path = os.path.join(work, "app", "dead_code.py")
            text = open(path, encoding="utf-8").read()
            ok = True
            for old, new in edits:
                if text.count(old) != 1:
                    ok = False
                    print(f"{name:22s} ANCHOR-NOT-UNIQUE ({text.count(old)}x): {old[:60]!r}")
                    break
                text = text.replace(old, new)
            if not ok:
                bad.append(name)
                continue
            open(path, "w", encoding="utf-8").write(text)
            code, failed, tail = pytest_run(py, work)
            hit = [f for f in failed if any(e in f for e in expect)]
            verdict = "KILLED" if hit else ("WRONG-TESTS" if failed else "SURVIVED")
            print(f"{name:22s} {verdict:11s} red={len(failed):2d} named={len(hit)} {tail[0]}")
            if not hit:
                bad.append(name)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("survivors:", bad if bad else "none", f"({len(M) - len(bad)}/{len(M)} killed)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
