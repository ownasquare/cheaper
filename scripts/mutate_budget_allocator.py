#!/usr/bin/env python3
"""Mutation check for the `allocate` layer: break one guard at a time, require a test to go red.

A green test run proves nothing until the same tests are shown to fail when the line they guard is
broken. This copies `cli/assets/gateway` and `scripts` to a scratch directory (the repository is
never edited), runs the control, then for each mutant: asserts its anchor occurs exactly ONCE,
writes the changed file, asserts the new text is really in it, runs the named tests, and records
the failing test names. A mutant is CAUGHT when at least one test fails. The control must pass with
a non-zero test count, and one deliberately harmless mutant must SURVIVE, so the harness is shown
able to say "not caught" as well as "caught".

Usage: python3 scripts/mutate_budget_allocator.py [--json-out FILE]     (exit 1 if any mutant lives)
Run it through heavy-run (it starts pytest ~30 times). This checks the tests, not the layer's value.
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

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
COPY = ("cli/assets/gateway", "scripts")
LIB = "cli/assets/gateway/app/budget_allocator.py"
SCR = "scripts/allocate_session_spend.py"
T_LIB = ["cli/assets/gateway/tests/test_budget_allocator.py"]
T_SCR = ["cli/assets/gateway/tests/test_allocate_session_spend.py"]

# (id, file, anchor, replacement, tests, expect)  expect: "caught" | "survive"
M = [
    ("empty-session-pools-chats", LIB,
     "        if not session:\n            return None\n        with self._lock:\n            now = self.clock()",
     "        if False:\n            return None\n        with self._lock:\n            now = self.clock()", T_LIB, "caught"),
    ("no-budget-still-computes", LIB,
     '    if state.budget_usd is None:\n        return Ceiling(None, "no_budget", False, task_class=cls)',
     "    if False:\n        pass", T_LIB, "caught"),
    ("floor-not-enforced", LIB,
     '    if raw < floor:\n        return Ceiling(floor, "floor", True, shown, turns_left, cls)',
     "    if False:\n        pass", T_LIB, "caught"),
    ("exhausted-not-detected", LIB, "    if remaining <= 0:", "    if remaining < -1e9:", T_LIB, "caught"),
    ("input-dominates-not-detected", LIB, "    if out_allowance <= 0:", "    if out_allowance < -1e9:", T_LIB, "caught"),
    ("floor-fraction-one", LIB, "FLOOR_FRACTION = 0.61 ", "FLOOR_FRACTION = 1.0  ", T_LIB, "caught"),
    ("ceiling-raises-a-target", LIB,
     "min(int(out[task_class]), int(ceiling.tokens))", "max(int(out[task_class]), int(ceiling.tokens))", T_LIB, "caught"),
    ("no-minimum-target", LIB,
     "max(ob.MIN_TARGET, min(int(out[task_class]), int(ceiling.tokens)))",
     "min(int(out[task_class]), int(ceiling.tokens))", T_LIB, "caught"),
    ("unknown-class-keyerror", LIB, " or task_class not in out:", ":", T_LIB, "caught"),
    ("env-beats-header", LIB,
     '(("header", lk.header(headers, HEADER_BUDGET)),\n                        ("env", env.get(ENV_BUDGET))):',
     '(("env", env.get(ENV_BUDGET)),\n                        ("header", lk.header(headers, HEADER_BUDGET))):', T_LIB, "caught"),
    ("off-is-not-off", LIB, "        if s in _OFF_WORDS:", "        if False:", T_LIB, "caught"),
    ("out-of-range-accepted", LIB,
     "        if v != v or not (MIN_BUDGET_USD <= v <= MAX_BUDGET_USD):", "        if v != v:", T_LIB, "caught"),
    ("no-warmup", LIB, "    if state.turns < MIN_TURNS:", "    if state.turns < 0:", T_LIB, "caught"),
    ("critical-reads-as-unhinted", LIB,
     'basis = "critical_class" if cls in tc.CRITICAL else "class_not_hinted"',
     'basis = "class_not_hinted" if cls in tc.CRITICAL else "critical_class"', T_LIB, "caught"),
    ("min-remaining-turns-one", LIB, "turns_left = max(MIN_REMAINING_TURNS,", "turns_left = max(1,", T_LIB, "caught"),
    ("remain-factor-two", LIB, "REMAIN_FACTOR = 1.0 ", "REMAIN_FACTOR = 2.0 ", T_LIB, "caught"),
    ("cap-removed", LIB, "raw = min(CEILING_CAP, ", "raw = min(10 ** 9, ", T_LIB, "caught"),
    ("no-smoothing", LIB,
     "EWMA_ALPHA * a + (1.0 - EWMA_ALPHA) * self.non_out_ewma_usd)", "a)", T_LIB, "caught"),
    ("negative-spend-accepted", LIB, " or a < 0 or b < 0 or n < 0:", ":", T_LIB, "caught"),
    ("idle-never-finishes", LIB, "            if now - st.last_seen <= self.idle_s:", "            if True:", T_LIB, "caught"),
    ("derive-median", LIB, "DERIVE_PCT = 90", "DERIVE_PCT = 50", T_LIB, "caught"),
    ("derive-from-one", LIB, "DERIVE_MIN = 5 ", "DERIVE_MIN = 1 ", T_LIB, "caught"),
    ("book-unbounded", LIB, "                while len(self._s) > self.max_sessions:", "                while False:", T_LIB, "caught"),
    ("estimates-priced", LIB,
     '    if usage.get("usage_source") != "body" or usage.get("status") not in (None, 200):',
     "    if False:", T_LIB, "caught"),
    ("off-reads-state", LIB, '    if mode == "off":\n        return None, None', "    if False:\n        return None, None", T_LIB, "caught"),
    ("shadow-advises", LIB, '    advised = mode == "on" and ceiling.tokens is not None',
     "    advised = ceiling.tokens is not None", T_LIB, "caught"),
    ("shadow-hands-advice-on", LIB, "    return (ceiling if advised else None), AllocCtx(",
     "    return ceiling, AllocCtx(", T_LIB, "caught"),
    ("event-claims-the-body-changed", LIB, "lk.LayerEvent(LAYER, mode, action, False, session=session,",
     "lk.LayerEvent(LAYER, mode, action, True, session=session,", T_LIB, "caught"),
    ("prompt-text-stored", LIB, "overhead_ms=t.ms, detail=_detail(ceiling, st)))",
     "overhead_ms=t.ms, detail={**_detail(ceiling, st), 'q': lk.last_user_text(body)}))", T_LIB, "caught"),
    ("script-tightens-from-zero", SCR, "TIGHTEN_FROM = 0.70 ", "TIGHTEN_FROM = 0.0  ", T_SCR, "caught"),
    ("script-cut-is-everything", SCR, "HINT_OUT_CUT = 0.39 ", "HINT_OUT_CUT = 1.0  ", T_SCR, "caught"),
    ("script-ignores-the-static-target", SCR,
     "band = max(0, min(int(c.out), TARGETS[cls]) - FLOORS[cls])", "band = max(0, int(c.out) - FLOORS[cls])", T_SCR, "caught"),
    ("script-leaks-running-sessions", SCR,
     'ended = sorted((s["last"], s["spend"]) for s in sessions)',
     'ended = sorted((s["first"], s["spend"]) for s in sessions)', T_SCR, "caught"),
    # the harness must be able to say "not caught": same value, different spelling
    ("harmless-respelling", LIB, "CEILING_CAP = 64_000 ", "CEILING_CAP = 64000 ", T_LIB, "survive"),
]


def run_pytest(cwd: str, tests: list) -> tuple:
    cmd = [sys.executable, "-m", "pytest", *tests, "-q", "-x", "-p", "no:cacheprovider",
           "--no-header", "-rf"]
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=900, env=env)
    out = p.stdout + p.stderr
    failed = re.findall(r"^FAILED \S+::(\S+)", out, re.M)
    m = re.search(r"(\d+) passed", out)
    return p.returncode, failed, int(m.group(1)) if m else 0, out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--json-out", default=None)
    a = ap.parse_args(argv)
    tmp = tempfile.mkdtemp(prefix="allocate-mutants-")
    results, bad = [], 0
    try:
        for d in COPY:
            shutil.copytree(os.path.join(ROOT, d), os.path.join(tmp, d), dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache",
                                                          "node_modules"))
        rc, failed, passed, out = run_pytest(tmp, T_LIB + T_SCR)
        control = {"returncode": rc, "passed": passed, "failed": failed}
        if rc != 0 or passed < 1:
            print("CONTROL IS NOT GREEN, refusing to mutate:\n" + out[-3000:])
            return 2
        print("control: %d passed" % passed)
        for mid, rel, anchor, new, tests, expect in M:
            path = os.path.join(tmp, rel)
            with open(path, encoding="utf-8") as fh:
                original = fh.read()
            if original.count(anchor) != 1:
                print("MUTANT %s: anchor occurs %d times, expected 1" % (mid, original.count(anchor)))
                return 2
            mutated = original.replace(anchor, new)
            if mutated == original or (new and new not in mutated):
                print("MUTANT %s: the change did not land" % mid)
                return 2
            try:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(mutated)
                rc, failed, passed, out = run_pytest(tmp, tests)
            finally:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(original)
            caught = rc != 0 and bool(failed)
            ok = caught == (expect == "caught")
            bad += 0 if ok else 1
            results.append({"id": mid, "file": rel, "expect": expect, "caught": caught,
                            "first_failing_test": failed[0] if failed else None, "ok": ok})
            print("%-34s %-8s %s" % (mid, "CAUGHT" if caught else "survived",
                                     failed[0] if failed else ("" if ok else "<-- UNEXPECTED")))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    n_real = sum(1 for r in results if r["expect"] == "caught")
    n_caught = sum(1 for r in results if r["expect"] == "caught" and r["caught"])
    survivors_ok = all(r["ok"] for r in results if r["expect"] == "survive")
    print("\n%d of %d mutants caught; harmless respelling survived as required: %s" % (
        n_caught, n_real, survivors_ok))
    if a.json_out:
        with open(a.json_out, "w", encoding="utf-8") as fh:
            json.dump({"control": control, "mutants": results}, fh, indent=2)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
