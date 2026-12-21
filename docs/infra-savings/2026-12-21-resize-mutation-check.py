#!/usr/bin/env python3
"""Mutation check for the `resize` layer: break each protection on purpose, require a red test.

Copies `cli/assets/gateway` and `scripts` into a temp tree (the working tree is never touched),
first runs the UNMUTATED copy (it must be green, or the check is meaningless), then applies one
text mutation at a time to `marginal_resize.py` or `resize_ceiling.py`, runs the two resize test
files and requires a non-zero exit. A mutant that survives is a protection no test reads.

Usage (one queue slot under heavy-run; the outer command is this script):
    HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run \
    heavy-run.py --local --reason resize-mutation-check --wait 3600 -- python3 docs/infra-savings/2026-12-21-resize-mutation-check.py
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
LIB = "cli/assets/gateway/app/marginal_resize.py"
SCRIPT = "scripts/resize_ceiling.py"
TESTS = ["cli/assets/gateway/tests/test_marginal_resize.py", "cli/assets/gateway/tests/test_resize_ceiling.py"]

# (name, file, old text, new text). `old` must occur exactly once.
MUTANTS = [
    ("sort order reversed: newest, highest-value first", LIB,
     "eligible.sort(key=lambda c: (c.density, -c.age, c.mi, c.bj))",
     "eligible.sort(key=lambda c: (-c.density, c.age, c.mi, c.bj))"),
    ("the recent window is not kept", LIB,
     "elif n - 1 - mi < RECENT_MESSAGES:", "elif False:"),
    ("error results are droppable", LIB, 'elif b.get("is_error"):', "elif False:"),
    ("unmatched results are droppable", LIB, "elif use is None or use[0] >= mi:", "elif False:"),
    ("a caller's cache_control does not protect a block", LIB,
     'elif "cache_control" in b:', "elif False:"),
    ("non-text results are droppable", LIB, "elif not _text_only(content):", "elif False:"),
    ("the keep marker is ignored", LIB, "elif _has_marker(content):", "elif False:"),
    ("a keep-listed tool is droppable", LIB, "elif use[1] in keep_tools:", "elif False:"),
    ("a tiny result is droppable", LIB, "elif bchars < MIN_BLOCK_CHARS:", "elif False:"),
    ("thinking does not stand the layer down", LIB, "elif thinking_in_play(body):", "elif False:"),
    ("context_management does not stand the layer down", LIB,
     'if isinstance(body.get("context_management"), dict):\n                    plan = ResizePlan(False, "trim_active")',
     'if False:\n                    plan = ResizePlan(False, "trim_active")'),
    ("the memo is never re-applied", LIB, "    if not sess.memo:\n        return body, 0, 0, 0",
     "    if True:\n        return body, 0, 0, 0"),
    ("the memo is never written", LIB, "sess.memo[c.key] = (txt, c.chars)", "_ = (txt, c.chars)"),
    ("shadow changes the request", LIB, 'if plan.apply and mode == "on":', "if plan.apply:"),
    ("the net gate is off", LIB, "if net < MIN_NET_USD:", "if False:"),
    ("a cold cache is read as warm", LIB,
     "warm = (now - sess.anchor_ts) < cp.TTL_SECONDS\n        # Per call",
     "warm = (now - sess.anchor_ts) >= 0\n        # Per call"),
    ("the rewrite is charged on a cold cache", LIB,
     "if warm else 0.0\n        growth", "\n        growth"),
    ("the hold horizon is always the maximum", LIB,
     "holds = int(min(MAX_HOLD_CALLS, max(1, (over - (t_est - got)) // growth)))",
     "holds = MAX_HOLD_CALLS"),
    ("the trigger threshold is off", LIB,
     "if t_est <= over * (1.0 + TRIGGER_MARGIN):", "if False:"),
    ("a partial shed is accepted", LIB, "if got < need:", "if False:"),
    ("the value threshold never binds", LIB,
     "eligible = [c for c in sc.cands if c.density <= theta]", "eligible = list(sc.cands)"),
    ("a thinking or trim stand-down drops the memo too", LIB,
     "if mode == \"on\":\n                    # The memo is re-applied BEFORE",
     "if mode == \"on\" and not thinking_in_play(body) and not isinstance(body.get(\"context_management\"), dict):\n                    # The memo is re-applied BEFORE"),
    ("a missing anchor is not a skip", LIB,
     "if sess is None or not sess.anchor_tokens or not sess.anchor_chars:",
     "if sess is None:"),
    ("spend does not tighten the threshold", LIB,
     "(1.0 + max(0.0, spend_usd) / SPEND_SCALE_USD)", "1.0"),
    ("a stale memo block is rewritten anyway", LIB,
     'and _digest(blk) == dig:', "and True:"),
    ("the caller's body is mutated in place", LIB,
     "blocks = list(m[\"content\"])\n        for bj, text in repl.items():",
     "blocks = m[\"content\"]\n        for bj, text in repl.items():"),
    ("the counterfactual ignores the cache", LIB,
     "cached = min(ctx.prev_cf_tokens or 0, max(0, t_cf - fresh)) if warm else 0",
     "cached = 0"),
    ("a net loss is booked as a saving", LIB,
     'if (net is not None and net["net_usd"] > 0',
     "if (net is not None and True"),
    ("an explicit empty tracker is discarded for the global one", LIB,
     "tracker = _TRACKER if tracker is None else tracker       # `is None`: an empty tracker is falsy\n    now = time.time() if now is None else now\n    new_body",
     "tracker = tracker or _TRACKER\n    now = time.time() if now is None else now\n    new_body"),
    ("a boolean counts as a token count", LIB,
     "return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None",
     "return v if isinstance(v, int) and v >= 0 else None"),
    # (no mutant for "an unknown usage still moves the anchor": removing that guard raises a
    # TypeError in `sum`, which the surrounding try/except swallows, so it is an equivalent mutant)
    # the measurement script
    ("ceiling: a call exactly at over counts as crossed", SCRIPT,
     'not (c.tin > lc["over"])', 'c.tin < lc["over"]'),
    ("ceiling: the premium has the wrong sign", SCRIPT,
     '"premium": paid - at_base', '"premium": at_base - paid'),
    ("ceiling: the share to shed is taken over `over`", SCRIPT,
     'need = (c.tin - lc["over"]) / c.tin', 'need = (c.tin - lc["over"]) / lc["over"]'),
    ("ceiling: the sensitivity table selects everything", SCRIPT,
     'x[3]["need"] <= f', 'x[3]["need"] <= 1.0'),
    ("ceiling: exposure counts a prompt exactly at the threshold", SCRIPT,
     "c.tin > thr", "c.tin >= thr"),
    ("ceiling: the rewrite is charged on the wrong tokens", SCRIPT,
     "rewrite = cr_after / 1e6", "rewrite = c.cr / 1e6"),
    ("ceiling: the what-if sensitivity selects everything", SCRIPT,
     '[n for n in rows if n["need"] <= f]', '[n for n in rows if n["need"] <= 1.0]'),
    ("ceiling: the what-if call count is off by one", SCRIPT,
     'out["calls_over"] = len(rows)', 'out["calls_over"] = len(rows) + 1'),
]


def run_tests(tree: str) -> int:
    env = dict(os.environ, CHEAPER_FEATURES_FILE="/nonexistent/features.json")
    p = subprocess.run([sys.executable, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *TESTS],
                       cwd=tree, env=env, capture_output=True, text=True)
    return p.returncode, (p.stdout + p.stderr)[-600:]


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="resize-mut-")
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
            mutated = orig.replace(old, new)
            assert mutated != orig
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(mutated)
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
