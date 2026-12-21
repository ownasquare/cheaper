#!/usr/bin/env python3
"""Mutation check for the session memory budget and the paced watchdog.

Breaks each protection on purpose, in a COPY of the files (the repo is never touched), runs the tests that
should catch it, and requires the NAMED test to go red. A control run of the unmutated copy must be green
first, or the instrument is not measuring anything.

Run on this Mac (the process tests need its process table and lsof), through heavy-run:
  python3 scripts/session_budget_mutations.py
Exit 0 only when every mutant was killed by the test named for it.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = [".claude/hooks/session_budget.py", ".claude/hooks/test_session_budget.py", ".claude/settings.json",
         "cli/scripts/thread-watchdog.js", "cli/test/thread_watchdog.test.js", "docs/alignment/watchdog.json"]
PY, JS = "py", "js"

SB, WD = ".claude/hooks/session_budget.py", "cli/scripts/thread-watchdog.js"

# (id, file, old text that must occur exactly once, replacement, runner, substring of the test that must go red)
MUTANTS = [
    ("decide never refuses", SB, '    return {"allow": free >= cost, "free_gb": free,', '    return {"allow": True, "free_gb": free,', PY, "exact_fit"),
    ("admit never refuses", SB, '        d["allow"] = d["free_gb"] >= need', '        d["allow"] = True', PY, "over_the_ceiling"),
    ("reservations ignored", SB, '        reserved = sum(float(r.get("gb", 0)) for r in res)', '        reserved = 0.0', PY, "burst_cannot_all_pass"),
    ("lock removed", SB, '        fcntl.flock(lk, fcntl.LOCK_EX)', '        pass', PY, "parallel_starts"),
    ("reservations never expire", SB, 'if isinstance(r, dict) and now - float(r.get("ts", 0)) < RESERVE_SECONDS]', 'if isinstance(r, dict)]', PY, "reservations_expire"),
    ("cards are gated", SB, 'CARD_INITIATIONS = ("offer", "own_initiative")', 'CARD_INITIATIONS = ()', PY, "cards_start_nothing"),
    ("a proposal start is treated as a card", SB, 'if tin.get("initiation") in CARD_INITIATIONS and not tin.get("proposal_id"):', 'if tin.get("initiation") in CARD_INITIATIONS:', PY, "starting_a_proposal"),
    ("hand_off is not gated", SB, 'START_TOOLS = ("start_session", "hand_off_to_session")', 'START_TOOLS = ("start_session",)', PY, "hand_off"),
    ("a broken probe blocks every start", SB, '            _log_event("fail_open", error=str(exc)[:200])\n            return 0', '            _log_event("fail_open", error=str(exc)[:200])\n            return 2', PY, "fails_open"),
    ("check raises instead of saying unmeasured", SB, '    except Exception as exc:  # unmeasured is an answer; a traceback is not', '    except KeyboardInterrupt as exc:  # mutated', PY, "unmeasured"),
    ("reaper ignores the parent", SB, '        elif p.ppid != 1:', '        elif False:', PY, "provably_stale"),
    ("reaper ignores a listening port", SB, '        elif _has_listener(pid):', '        elif False:', PY, "provably_stale"),
    ("reaper ignores a live pipe client", SB, '        elif _attached_to_live_client(pid, clients):', '        elif False:', PY, "provably_stale"),
    ("reaper ignores age", SB, '        elif age < min_age_minutes:', '        elif False:', PY, "young_orphan"),
    ("a report kills", SB, '        if not apply:\n            row["action"] = "would-terminate"', '        if False:\n            row["action"] = "would-terminate"', PY, "provably_stale"),
    ("the hook registration is gone", ".claude/settings.json", '"matcher": "mcp__ccd_session__start_session|mcp__ccd_session__hand_off_to_session",', '"matcher": "mcp__ccd_session__nothing",', PY, "registered"),
    ("NOT_LIVE skip is back", WD, "    if (s.isArchived) { decide('skip', 'ARCHIVED', 'archived'); continue; }", "    if (s.isArchived) { decide('skip', 'ARCHIVED', 'archived'); continue; }\n    if (s.live === false) { decide('skip', 'NOT_LIVE', 'x'); continue; }", JS, "process is gone"),
    ("failed threads no longer go first", WD, "  if (Boolean(a.failed) !== Boolean(b.failed)) return a.failed ? -1 : 1;", "  if (false) return 0;", JS, "with room for 3"),
    ("the budget is ignored", WD, "  trim('resume', Math.min(maxResumes, slots),", "  trim('resume', maxResumes,", JS, "with room for 3"),
    ("no room still reads transcripts", WD, "  trim('inspect', slots === 0 ? 0 : maxInspect,", "  trim('inspect', maxInspect,", JS, "no transcript is even read"),
    ("transcript reads are not capped", WD, "  trim('inspect', slots === 0 ? 0 : maxInspect,", "  trim('inspect', slots === 0 ? 0 : 1e9,", JS, "transcript reads are capped"),
    ("unmeasured counts as zero room", WD, "const measured = Boolean(capacity) && capacity.ok !== false && Number.isFinite(capacity.slots);", "const measured = Boolean(capacity);", JS, "unmeasured machine"),
    ("the final pass reserves nothing", WD, "rows = reserveResumes(rows);", "rows = rows;", JS, "contract with the real budget script"),
    ("defer is not logged", WD, "r.action === 'hold' || r.action === 'defer')", "r.action === 'hold')", JS, "defer rows are logged"),
    ("the prompt forgets the budget", WD, "--tails ${dir}/tails --log --budget`", "--tails ${dir}/tails --log`", JS, "both classify passes"),
]


def run(tree, runner):
    """Return (exit code, [names of failing tests], raw output tail)."""
    if runner == PY:
        r = subprocess.run([sys.executable, os.path.join(tree, ".claude/hooks/test_session_budget.py")],
                           capture_output=True, text=True, cwd=tree)
        names = re.findall(r"^(?:FAIL|ERROR): (\S+)", r.stdout + r.stderr, flags=re.M)
    else:
        r = subprocess.run(["node", "--test", "--test-reporter=tap", "cli/test/thread_watchdog.test.js"],
                           capture_output=True, text=True, cwd=tree)
        names = re.findall(r"^not ok \d+ - (.+)$", r.stdout, flags=re.M)
    return r.returncode, names, (r.stdout + r.stderr)[-600:]


def fresh_copy():
    tree = tempfile.mkdtemp(prefix="sbmut-")
    for rel in FILES:
        dst = os.path.join(tree, rel)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        shutil.copy(os.path.join(ROOT, rel), dst)
    return tree


def main():
    tree = fresh_copy()
    try:
        for runner in (PY, JS):
            code, names, tail = run(tree, runner)
            if code != 0 or names:
                print(f"CONTROL FAILED ({runner}): the unmutated copy is not green, so no mutant means anything.\n{tail}")
                return 2
        print("control: both suites green on the unmutated copy")
    finally:
        shutil.rmtree(tree, ignore_errors=True)

    survived = 0
    for name, rel, old, new, runner, expect in MUTANTS:
        tree = fresh_copy()
        try:
            path = os.path.join(tree, rel)
            with open(path) as fh:
                text = fh.read()
            if text.count(old) != 1:
                print(f"BAD MUTANT  {name}: the text to replace occurs {text.count(old)} times, not 1")
                survived += 1
                continue
            with open(path, "w") as fh:
                fh.write(text.replace(old, new))
            code, names, tail = run(tree, runner)
            hit = [n for n in names if expect in n]
            if hit:
                print(f"killed      {name}  <- {hit[0][:80]}")
            elif names:
                print(f"RED, BUT NOT BY THE NAMED TEST  {name}: expected '{expect}', got {names[:3]}")
                survived += 1
            else:
                print(f"SURVIVED    {name}  (exit {code}, no test went red)")
                survived += 1
        finally:
            shutil.rmtree(tree, ignore_errors=True)
    print(f"{len(MUTANTS) - survived} of {len(MUTANTS)} mutants killed by the test named for them")
    return 1 if survived else 0


if __name__ == "__main__":
    sys.exit(main())
