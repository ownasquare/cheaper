#!/usr/bin/env python3
"""Mutation check for the `resize` STAGE (more_layers.py) and the explicit `dollars_avoided` argument
(metrics.py): break each protection on purpose, require a red test. Same method and caveats as
2026-12-21-resize-mutation-check.py (copies the tree to a temp dir, requires a green unmutated control
before and after, one text mutation at a time, `old` must match exactly once).

Usage (one queue slot under heavy-run; the outer command is this script):
    HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run \
    heavy-run.py --local --reason resize-stage-mutation-check --wait 3600 -- python3 docs/infra-savings/2026-12-21-resize-stage-mutation-check.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ML = "cli/assets/gateway/app/more_layers.py"
MET = "cli/assets/gateway/app/metrics.py"
TESTS = ["cli/assets/gateway/tests/test_more_layers_resize.py",
         "cli/assets/gateway/tests/test_layer_events_dollars.py",
         "cli/assets/gateway/tests/test_more_layers.py", "cli/assets/gateway/tests/test_more_layers_order.py",
         "cli/assets/gateway/tests/test_layers_endpoint.py"]

MUTANTS = [
    ("a net loss is booked as a saving", ML, "            if net > 0:\n                self.record_event(",
     "            if True:\n                self.record_event("),
    ("the net dollars are not passed to the ledger", ML,
     "tokens_avoided=int(ev.est_tokens_avoided or 0), dollars_avoided=net,",
     "tokens_avoided=int(ev.est_tokens_avoided or 0),"),
    ("the resize stage never runs", ML, 'if modes["resize"] != "off":', "if False:"),
    ("resize is not listed as an estimated layer", ML,
     'ESTIMATED_LAYERS = ("delta", "hoist", "resize")', 'ESTIMATED_LAYERS = ("delta", "hoist")'),
    ("a cache-stage fault un-drops resize's body", ML,
     "cur, ctx_h, ctx_d = after_resize, None, None", "cur, ctx_h, ctx_d = body, None, None"),
    ("the loss is rounded down to zero tokens", ML, "int(math.ceil(usd / rt[\"in\"] * 1e6))",
     "int(math.floor(usd / rt[\"in\"] * 1e6))"),
    ("resize's usage is never folded back in", ML,
     "            marginal_resize.post_usage(ctx_r, norm, sink=sink)\n", ""),
    ("a negative explicit figure is accepted", MET,
     "math.isfinite(explicit) and explicit >= 0", "math.isfinite(explicit) and explicit >= -1e9"),
    ("an infinite explicit figure is accepted", MET,
     "math.isfinite(explicit) and explicit >= 0", "explicit >= 0"),
    ("a boolean is taken as an explicit figure", MET,
     "if dollars_avoided is not None and not isinstance(dollars_avoided, bool):",
     "if dollars_avoided is not None:"),
    ("the explicit figure is parsed and then ignored", MET, "                dollars = explicit\n",
     "                _ = explicit\n"),
]


def run_tests(tree: str):
    env = dict(os.environ, CHEAPER_FEATURES_FILE="/nonexistent/features.json")
    p = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *TESTS],
                       cwd=tree, env=env, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr)[-600:]


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="resize-stage-mut-")
    try:
        tree = os.path.join(tmp, "tree")
        os.makedirs(os.path.join(tree, "cli", "assets"))
        shutil.copytree(os.path.join(ROOT, "cli", "assets", "gateway"),
                        os.path.join(tree, "cli", "assets", "gateway"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        shutil.copytree(os.path.join(ROOT, "scripts"), os.path.join(tree, "scripts"),
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        code, tail = run_tests(tree)
        print("control (unmutated):", "GREEN" if code == 0 else "RED", flush=True)
        if code != 0:
            print(tail)
            print("The control is red: the mutation check proves nothing. Stopping.")
            return 2
        killed, survived, bad = [], [], []
        for name, rel, old, new in MUTANTS:
            path = os.path.join(tree, rel)
            with open(path, encoding="utf-8") as fh:
                orig = fh.read()
            if orig.count(old) != 1:
                bad.append((name, orig.count(old)))
                print("BAD ANCHOR (%d matches): %s" % (orig.count(old), name), flush=True)
                continue
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(orig.replace(old, new))
            try:
                code, _ = run_tests(tree)
            finally:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(orig)
            (killed if code != 0 else survived).append(name)
            print("%-8s %s" % ("KILLED" if code != 0 else "SURVIVED", name), flush=True)
        code, _ = run_tests(tree)
        print("control after restore:", "GREEN" if code == 0 else "RED")
        print("mutants: %d, killed: %d, survived: %d, bad anchors: %d" % (
            len(MUTANTS), len(killed), len(survived), len(bad)))
        return 0 if not survived and not bad and code == 0 else 1
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
