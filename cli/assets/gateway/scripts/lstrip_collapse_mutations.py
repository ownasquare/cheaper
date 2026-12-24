#!/usr/bin/env python3
"""Mutation check for tests/test_lstrip_collapse_spec.py: break the line an assertion reads, require the NAMED test
to go red. Works on a temporary copy of the gateway's app/ and tests/; tracked files are never touched. The first
row is the control (no mutation, everything green). Run through heavy-run: python3 scripts/lstrip_collapse_mutations.py
Exit 0 only when the control is green and every mutant is caught."""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

GATEWAY = Path(__file__).resolve().parent.parent
TEST = "tests/test_lstrip_collapse_spec.py"
# (file in app/, old text, new text, -k expression naming the test that must fail)
MUTANTS = [
    ("lstrip_collapse.py", '_comments(src) != _comments(new)', 'False', "comment_inside"),
    ("lstrip_collapse.py", 'before and before != _fstrings(new)', 'False', "f_string_is_never_edited"),
    ("lstrip_collapse.py", 'MAX_REQUEST_CHARS = 100_000', 'MAX_REQUEST_CHARS = 10**9', "bounded_amount or p95"),
    ("lstrip_collapse.py", 'self._request.used = None', 'pass', "direct_process_text"),
    ("lstrip_collapse.py", 'import io\n', 'import io\nimport urllib.request\n', "imports_nothing"),
    ("chain_fold.py", 'MIN_CHAIN = 3 ', 'MIN_CHAIN = 2 ', "chain_of_two"),
    ("chain_fold.py", '    for ln in links:\n        vals = []', '    for ln in links[:1]:\n        vals = []', "different_arguments"),
    ("code_layer.py", 'if mode == "off":\n            return body, None', 'if False:\n            return body, None', "kill_switch"),
    ("code_layer.py", 'lk.header(headers, LITERAL_HEADER) is not None', 'False', "original_form"),
    ("code_layer.py", 'm.get("role") == "user"', 'True', "never_read"),
    ("code_layer.py", 'detail={"blocks": agg.blocks,', 'detail={"src": str(body), "blocks": agg.blocks,', "no_prompt_text"),
    ("more_layers.py", 'if ev.action == "apply" and ev.est_tokens_avoided', 'if ev.est_tokens_avoided', "shadow_run"),
    ("more_layers.py", 'ev.layer, tokens_avoided=max(int(ev.est_tokens_avoided), 0)', 'ev.layer, tokens_avoided=0', "tokens_and_dollars"),
    ("layer_catalog.py", "{'id': 'lstrip_collapse',", "{'id': 'lstrip_collapse_x',", "registered_and_wired"),
]


def run(root: Path, select: str) -> subprocess.CompletedProcess:
    cmd = [sys.executable, "-m", "pytest", TEST, "-q", "-p", "no:cacheprovider"] + (["-k", select] if select else [])
    penv = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", CHEAPER_FEATURES_FILE=str(root / "no-features.json"))
    return subprocess.run(cmd, cwd=root, env=penv, capture_output=True, text=True, timeout=600)


def main() -> int:
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for part in ("app", "tests"):
            shutil.copytree(GATEWAY / part, root / part, ignore=shutil.ignore_patterns("__pycache__"))
        control = run(root, "")
        print("control:", (control.stdout.strip().splitlines() or ["no output"])[-1])
        if control.returncode != 0:
            print(control.stdout[-3000:])
            return 1
        for name, old, new, select in MUTANTS:
            path = root / "app" / name
            src = path.read_text(encoding="utf-8")
            if src.count(old) != 1:
                print("ANCHOR", name, repr(old), src.count(old))
                bad += 1
                continue
            path.write_text(src.replace(old, new), encoding="utf-8")
            res = run(root, select)
            path.write_text(src, encoding="utf-8")
            caught = res.returncode == 1 and " failed" in res.stdout        # 1 = a test failed; 2+ is not a catch
            bad += 0 if caught else 1
            print("caught  " if caught else "SURVIVED", name, "::", select, "::",
                  (res.stdout.strip().splitlines() or ["no output"])[-1])
    print("mutants %d, problems %d" % (len(MUTANTS), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
