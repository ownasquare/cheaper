#!/usr/bin/env python3
"""Mutation check for the session memory budget and the paced watchdog.

Breaks each protection on purpose, in a COPY of the files (the repo is never touched), runs the tests that
should catch it, and requires the NAMED test to go red. A control run of the unmutated copy must be green
first, or the instrument is not measuring anything. A mutant that does not even run (a syntax error) is
reported as such and counts against the run: it proved nothing.

Run on a Mac (the process tests need its process table and lsof), through heavy-run:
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

SB, WD, ST, RG = ".claude/hooks/session_budget.py", "cli/scripts/thread-watchdog.js", ".claude/settings.json", "docs/alignment/watchdog.json"

# (id, file, old text that must occur exactly once, replacement, runner, substring of the test that must go red)
MUTANTS = [
    # --- the start gate
    ("decide never refuses", SB, '    return {"allow": free >= cost and not swapping, "free_gb": free,', '    return {"allow": True, "free_gb": free,', PY, "exact_fit"),
    ("admit never refuses", SB, '        d["allow"] = d["free_gb"] >= need and not d["swapping"]', '        d["allow"] = True', PY, "over_the_ceiling"),
    ("reservations ignored", SB, '        reserved = sum(r["gb"] for r in res)', '        reserved = 0.0', PY, "burst_cannot_all_pass"),
    ("lock removed", SB, '        fcntl.flock(lk, fcntl.LOCK_EX)', '        pass', PY, "parallel_starts"),
    ("reservations never expire", SB, '        if -CLOCK_SKEW_SECONDS <= now - ts < RESERVE_SECONDS:', '        if True:', PY, "reservations_expire"),
    ("a future-dated reservation never expires", SB, '        if -CLOCK_SKEW_SECONDS <= now - ts < RESERVE_SECONDS:', '        if now - ts < RESERVE_SECONDS:', PY, "one_bad_reservation_entry"),
    ("a waiter's older clock drops its neighbour's reservation", SB, '        if -CLOCK_SKEW_SECONDS <= now - ts < RESERVE_SECONDS:', '        if 0 <= now - ts < RESERVE_SECONDS:', PY, "older_clock"),
    ("one bad reservation entry breaks the gate", SB, '        except (KeyError, TypeError, ValueError):\n            continue', '        except KeyError:\n            continue', PY, "one_bad_reservation_entry"),
    ("swapping is ignored", SB, '    swapping = swap_gb is not None and swap_gb > limit', '    swapping = False', PY, "swapping"),
    ("cards are gated", SB, 'CARD_INITIATIONS = ("offer", "own_initiative")', 'CARD_INITIATIONS = ()', PY, "cards_start_nothing"),
    ("a proposal start is treated as a card", SB, 'if tin.get("initiation") in CARD_INITIATIONS and not tin.get("proposal_id"):', 'if tin.get("initiation") in CARD_INITIATIONS:', PY, "starting_a_proposal"),
    ("cloud and ssh starts are gated", SB, 'REMOTE_TARGETS = ("cloud", "ssh")', 'REMOTE_TARGETS = ()', PY, "cloud_or_ssh"),
    ("hand_off is not gated", SB, 'START_TOOLS = ("start_session", "hand_off_to_session")', 'START_TOOLS = ("start_session",)', PY, "hand_off"),
    ("a broken probe blocks every start", SB, '            _log_event("fail_open", error=str(exc)[:200])\n            return 0', '            _log_event("fail_open", error=str(exc)[:200])\n            return 2', PY, "fails_open"),
    ("a broken probe fails open in silence", SB, '            print(json.dumps({"systemMessage": msg}))', '            pass', PY, "fails_open"),
    ("check raises instead of saying unmeasured", SB, '    except Exception as exc:  # unmeasured is an answer; a traceback is not', '    except KeyboardInterrupt as exc:  # mutated', PY, "unmeasured"),
    ("the hook registration is gone", ST, '"matcher": "mcp__ccd_session__start_session|mcp__ccd_session__hand_off_to_session",', '"matcher": "mcp__ccd_session__nothing",', PY, "registered"),
    ("a missing script blocks every start", ST, '[ -f \\"$f\\" ] || exit 0; ', '', PY, "script_is_absent"),
    # --- the reaper
    ("reaper ignores the parent", SB, '        elif p.ppid != 1:', '        elif False:', PY, "provably_stale"),
    ("reaper ignores age", SB, '        elif age < min_age_minutes:', '        elif False:', PY, "young_orphan"),
    ("reaper ignores a listening port", SB, '        if r.state == "LISTEN":', '        if False:', PY, "provably_stale"),
    ("reaper ignores UDP sockets", SB, '        if r.proto == "UDP":', '        if False:', PY, "provably_stale"),
    ("reaper ignores a bound unix socket", SB, '        if r.type == "unix" and r.name and not r.name.startswith("->"):', '        if False:', PY, "provably_stale"),
    ("reaper ignores a live pipe client", SB, '        if peers & held:', '        if False:', PY, "provably_stale"),
    ("reaper only sees pipes, not socketpairs", SB, 'r.pid not in family and r.type in ("PIPE", "unix") and r.device}', 'r.pid not in family and r.type in ("PIPE",) and r.device}', PY, "provably_stale"),
    ("reaper reads a missing file table as stale", SB, '    if not mine:\n        return "could not read its open files"', '    if not mine:\n        return None', PY, "lsof_cannot_say"),
    ("reaper ignores a failed lsof", SB, '    if r.returncode not in (0, 1):\n        raise Unknown(f"lsof exited {r.returncode}")', '    if False:\n        raise Unknown(f"lsof exited {r.returncode}")', PY, "lsof_cannot_say"),
    ("reaper does not re-prove identity before the kill", SB, '    return bool(cur) and cur.start == t["start"] and cur.comm == t["comm"] and cur.uid == os.getuid() and (cur.ppid == 1 or not orphan)', '    return True', PY, "changed_hands"),
    ("reaper leaves the children of a stale helper running", SB, '        subtree = [d for d in descendants(kids, pid) if d != pid and d in procs and procs[d].uid == me]', '        subtree = []', PY, "children_of_a_stale_helper"),
    ("a report kills", SB, '        if not apply:\n            row["action"] = "would-terminate"', '        if False:\n            row["action"] = "would-terminate"', PY, "provably_stale"),
    # --- the watchdog
    ("NOT_LIVE skip is back", WD, "    if (s.isArchived) { decide('skip', 'ARCHIVED', 'archived'); continue; }", "    if (s.isArchived) { decide('skip', 'ARCHIVED', 'archived'); continue; }\n    if (s.live === false) { decide('skip', 'NOT_LIVE', 'x'); continue; }", JS, "process is gone"),
    ("failed threads no longer go first", WD, "  if (Boolean(a.failed) !== Boolean(b.failed)) return a.failed ? -1 : 1;", "  if (false) return 0;", JS, "with room for 3"),
    ("the budget is ignored", WD, "  trim('resume', Math.min(cap, slots),", "  trim('resume', cap,", JS, "with room for 3"),
    ("the owner's headroom is ignored", WD, "Math.max(0, capacity.slots - headroom)", "Math.max(0, capacity.slots)", JS, "owner always keeps headroom"),
    ("no room still reads transcripts", WD, "  trim('inspect', slots === 0 ? 0 : maxInspect,", "  trim('inspect', maxInspect,", JS, "no transcript is even read"),
    ("transcript reads are not capped", WD, "  trim('inspect', slots === 0 ? 0 : maxInspect,", "  trim('inspect', slots === 0 ? 0 : 1e9,", JS, "transcript reads are capped"),
    ("transcript reads do not rotate", WD, "    byRotation);", "    byPriority);", JS, "transcript reads rotate"),
    ("the final pass forgets what it read", WD, "      if (a.log) markInspected(cfg.statePath, state, Object.keys(tails), now);", "      if (false) markInspected(cfg.statePath, state, Object.keys(tails), now);", JS, "records which transcripts"),
    ("unmeasured counts as zero room", WD, "  const measured = asked && capacity.ok !== false && Number.isFinite(capacity.slots);", "  const measured = asked;", JS, "unmeasured machine"),
    ("unmeasured gets the full per-run cap", WD, "  const cap = measured || !asked ? maxResumes : Math.min(maxResumes, maxUnmeasured);", "  const cap = maxResumes;", JS, "unmeasured machine"),
    ("a budget nobody asked for is treated as unmeasured", WD, "  const cap = measured || !asked ? maxResumes : Math.min(maxResumes, maxUnmeasured);", "  const cap = measured ? maxResumes : Math.min(maxResumes, maxUnmeasured);", JS, "unmeasured machine"),
    ("resume mode no longer asks the budget by itself", WD, "const useBudget = !a.noBudget && (a.budget || cfg.mode === 'resume');", "const useBudget = !a.noBudget && a.budget;", JS, "contract with the real budget script"),
    ("--no-budget is ignored", WD, "const useBudget = !a.noBudget && (a.budget || cfg.mode === 'resume');", "const useBudget = (a.budget || cfg.mode === 'resume');", JS, "contract with the real budget script"),
    ("the final pass reserves nothing", WD, "rows = reserveResumes(rows);", "rows = rows;", JS, "contract with the real budget script"),
    ("defer is not logged", WD, "(r.action === 'defer' && r.deferredFrom === 'resume'))", "false)", JS, "defer rows are logged"),
    ("deferred transcript reads flood the log", WD, "(r.action === 'defer' && r.deferredFrom === 'resume'))", "r.action === 'defer')", JS, "deferred transcript read is not logged"),
    ("the prompt forgets the budget", WD, "--tails ${dir}/tails --log --budget`", "--tails ${dir}/tails --log`", JS, "both classify passes"),
    ("the registry stops stating the pacing defaults", RG, '"ownerHeadroomSlots": 4', '"ownerHeadroomSlots": 3', JS, "pacing defaults the doc quotes"),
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

    bad = 0
    for name, rel, old, new, runner, expect in MUTANTS:
        tree = fresh_copy()
        try:
            path = os.path.join(tree, rel)
            with open(path) as fh:
                text = fh.read()
            if text.count(old) != 1:
                print(f"BAD MUTANT  {name}: the text to replace occurs {text.count(old)} times, not 1")
                bad += 1
                continue
            with open(path, "w") as fh:
                fh.write(text.replace(old, new))
            code, names, tail = run(tree, runner)
            hit = [n for n in names if expect in n]
            if hit:
                print(f"killed      {name}  <- {hit[0][:90]}")
            elif names:
                print(f"RED, BUT NOT BY THE NAMED TEST  {name}: expected '{expect}', got {names[:3]}")
                bad += 1
            elif code != 0:
                print(f"DID NOT RUN {name}  (exit {code}, no failing test named: a broken mutant proves nothing)\n{tail}")
                bad += 1
            else:
                print(f"SURVIVED    {name}  (exit 0, no test went red)")
                bad += 1
        finally:
            shutil.rmtree(tree, ignore_errors=True)
    print(f"{len(MUTANTS) - bad} of {len(MUTANTS)} mutants killed by the test named for them")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
