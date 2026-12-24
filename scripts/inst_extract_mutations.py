#!/usr/bin/env python3
"""Red-green-red for test_inst_extract_spec.py: break the line each assertion reads and require the named test to fail.
Works on a temporary copy of cli/assets/gateway; the tree is never edited. Run through heavy-run:
    python3 scripts/inst_extract_mutations.py
Exit 0 only when the unmutated copy passes and every mutant turns its named test red."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST = "tests/test_inst_extract_spec.py"
MUTANTS = (  # (app file, text to find once, replacement, test that must go red)
    ("inst_extract.py", '"__RECV__" if recv and old == recv', '"__OTHER__" if recv and old == recv',
     "test_the_pattern_key_equals_the_shared_dump_and_leaves_the_tree_unchanged"),
    ("inst_extract.py", '_key(fn, cls.name, rd._recv(fn))), "%s.%s"', 'rd.dump(fn, cls.name, rd._recv(fn))), "%s.%s"',
     "test_the_detector_never_deep_copies"),
    ("inst_extract.py", "    undo = []\n", "    __import__('time').sleep(0.002)\n    undo = []\n",
     "test_p95_added_latency_is_under_the_spec_200_ms"),
    ("inst_extract.py", "if cut == len(codes):", "if True:",
     "test_the_budget_cuts_in_request_order_and_never_changes_earlier_bytes"),
    ("inst_extract.py", "threshold=3,", "threshold=9,",
     "test_a_decorated_method_with_equal_decorators_is_shortened_and_a_different_one_is_not"),
    ("layer_kit.py", "if str(env.get(ENV_DISABLE_ALL,", "if str(env.get('NOPE',",
     "test_the_global_kill_switch_wins_over_on"),
    ("more_layers.py", 'if ev.action == "apply" and ev.est_tokens_avoided and (',
     'if ev.action in ("apply", "shadow") and ev.est_tokens_avoided and (',
     "test_shadow_and_failed_calls_book_no_row"),
    ("code_layer.py", '"skipped": dict(agg.skipped)}))', '"skipped": dict(agg.skipped), "t": str(body)}))',
     "test_the_events_carry_no_prompt_text"),
    ("more_layers.py", "basis=ev.est_basis or BASIS, detail={", "basis=ev.est_basis or BASIS, dollars_avoided=0.0, detail={",
     "test_an_applied_extraction_is_logged_once_with_tokens_and_no_prompt_text"),
)


def pytest_run(gw: str, node: str) -> int:
    env = dict(os.environ, CHEAPER_FEATURES_FILE=os.path.join(gw, "no-features.json"), PYTHONDONTWRITEBYTECODE="1")
    return subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", node], cwd=gw, env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


def main() -> int:
    bad = 0
    with tempfile.TemporaryDirectory() as tmp:
        gw = os.path.join(tmp, "gateway")
        shutil.copytree(os.path.join(ROOT, "cli", "assets", "gateway"), gw,
                        ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
        if pytest_run(gw, TEST):
            print("control RED: the unmutated copy fails")
            return 1
        for name, old, new, test in MUTANTS:
            path = os.path.join(gw, "app", name)
            src = open(path, encoding="utf-8").read()
            if src.count(old) != 1:
                print("ANCHOR", name, repr(old), src.count(old))
                bad += 1
                continue
            open(path, "w", encoding="utf-8").write(src.replace(old, new))
            code = pytest_run(gw, TEST + "::" + test)
            open(path, "w", encoding="utf-8").write(src)
            print("caught" if code == 1 else "SURVIVED(%d)" % code, test)
            bad += code != 1
        restored = pytest_run(gw, TEST)
    print("mutants=%d survived_or_broken=%d restored_exit=%d" % (len(MUTANTS), bad, restored))
    return 1 if bad or restored else 0


if __name__ == "__main__":
    sys.exit(main())
