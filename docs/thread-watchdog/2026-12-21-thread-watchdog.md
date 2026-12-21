# Cheaper thread watchdog

Owner request, 2026-12-21 (voice): threads across `cheaper-app`, `cheaper-desktop` and `cheaper-web`
that stop for any reason should be picked up again, because there is always more to make cheaper;
add monitoring that can tell a thread has stopped, and a separate watcher per repo that checks its
siblings and decides whether to continue them automatically.

## What changed

- `cli/scripts/thread-watchdog.js`: the decision logic (`classify`), the resume message, the
  scheduled-task prompt generator and a small CLI (`classify`, `record`, `prompt`, `install`,
  `check`, `status`). No network, no model.
- `docs/alignment/watchdog.json`: the registry. `mode` is `report` (sends nothing) or `resume`.
  Per-session `policy`: `auto` (default, no entry needed), `ask`, `never`, `done`; every
  non-auto entry needs a reason. Seeded with one entry: the desktop paid-tier thread, which the
  alignment board records as stopped on the owner's instruction.
- `cli/test/thread_watchdog.test.js`: 26 tests, one per safety property.

## Why it is shaped this way

Only a Claude session can message another session, so the watcher is a Claude desktop scheduled task,
one per repo (`cheaper-app-thread-watchdog`, `-desktop-`, `-web-`), generated from the registry the
way `number-prediction-engine`'s `seat-watchdog.js` does it. A scheduled task is cheaper and more
durable than a long-lived watcher thread: it costs nothing between runs and cannot itself go idle.
The judgement ("is this thread stopped, or finished, or waiting on the owner?") lives in tested code,
not in prose the model might read differently each run.

Measured on the real session list (2026-12-21 01:32 UTC, 20 sessions): "idle" is not "stopped".
7 threads were working, 10 were idle under 30 minutes, 1 was owner-stopped, and 1 was a thread
that had finished its turn with "No action needed". Waking every idle thread would have burned
tokens and answered questions meant for the owner.

## Decision order (first match wins)

| Code | Action | Meaning |
| --- | --- | --- |
| WATCHER, ARCHIVED | skip | a watchdog run, or archived. (NOT_LIVE, "no running process", was a skip until 2026-12-21 and is gone) |
| POLICY_NEVER, POLICY_DONE | skip | registry says so, with its reason |
| WORKING | leave | mid-turn |
| NEEDS_INPUT | hold | waiting on the owner; never answered for them |
| RECENT | leave | idle under `idleMinutes` (30) |
| NEEDS_TAIL | inspect | read the last turn, then decide |
| LIMITED | hold | usage limit; held until its reset, else 5 h after its last turn |
| AWAITING_OWNER | hold | last turn ends in a question or names a decision |
| POLICY_ASK | hold | registry says ask first |
| CAP | hold | resumed `maxResumesPerDay` (3) times in 24 h; 1 if its PR merged or it said nothing was left |
| GAP | leave | resumed less than `minGapMinutes` (60) ago |
| IDLE, FAILED, LIMIT_RESET | resume | the only action that sends a message |
| BUDGET, RUN_CAP, INSPECT_CAP | defer | wanted, but the memory ceiling or a per-run cap holds it back this run; a later run picks it up |

Bias: when unsure, hold. A failed thread is resumed even if its text ends in a question.

## The resume message

Tells the thread to read the alignment board and its row, obey the hard rules (one decide-path owner,
commit and push each finished file), continue its next step, write "decision needed" and stop if
blocked, say "done" and mark its row landed if finished, then record the next cost-reducing
improvement inside its scope as a proposed follow-up rather than starting unrelated work, and not to
message other threads.

## Stale tails

Each watcher run first clears `<workDir>/<repo>/tails/*.txt`. Without that, a tail written by an earlier run
would be found for a session that needs a fresh read and treated as current (`classify` only checks that a
tail file exists). Pinned by `the prompt clears old tails first`; removing the clearing turns it red.

## Installed, then switched to resume (2026-12-20 evening Pacific)

Three scheduled tasks exist: `cheaper-app-thread-watchdog`, `cheaper-desktop-thread-watchdog`,
`cheaper-web-thread-watchdog`, cron `*/30 * * * *` (the app adds up to ~15 min of jitter), saved in Auto
mode. `install --repo all` writes the exact generated SKILL.md over each and `check --repo all` confirms it.
They run the script in the `cheaper-app` main checkout by absolute path, so that checkout must stay on a
branch that has `cli/scripts/thread-watchdog.js`.

First report-mode runs (6:09-6:14 PM PT, one per repo, ~1 min each, 3 of 3 succeeded): 24 sessions seen;
2 would-resume (idle 33 and 56 min, last turns not asking the owner), 1 held NEEDS_INPUT, 1 held
AWAITING_OWNER, 1 skipped POLICY_NEVER, the rest working or recently active; no message sent, no state file
written. The owner then said to switch to resume mode if the log looked clean, and it did on the stated
criteria. One judgement call: the 1,358-message thread "So we have several different threads"
(`local_f3f1046a`) looks like the owner's own coordinator chat (inferred), so it is `ask` in the registry
and is never resumed automatically.

Known weakness in resume mode: the daily cap and spacing rely on the watcher calling `record` after each
send. If a run forgets, the thread is protected only by the 30-minute idle threshold (a resumed thread
becomes active, so a repeat needs it to stay idle for 30 more minutes). To stop: set `"mode": "report"` in
the registry and run `install --repo all`, or pause the three tasks in the app's Scheduled section.

## The log is written by the script

First live runs (6:10-6:44 PM PT) had the model format its own log lines: three timestamp shapes, and a
`skip WATCHER` line per other watcher on every run. Now the last `classify` of a run takes `--log` and the
script appends one uniform line per resume or hold:
`2026-12-20 19:05 PT | <repo> | <sessionId> | <title> | resume or would-resume or hold | <code> | <reason>`.
Leave, skip and inspect rows are never logged, titles cannot split a line (pipes and newlines are removed),
the file is only ever appended to, and report mode says `would-resume`. The prompt tells the model not to
write the log. Tests: ptStamp, formatLogLines, the `--log` flag end to end, and the prompt; 5 of 5 deliberate
breaks turn a named test red (log skip rows, wrong report label, `--log` not writing, overwriting, telling
the model to write it).

## The watchdog cleans up after itself

Each scheduled run is a session, so three more appeared every 30 minutes: by 2026-12-21 04:50 UTC 15 of the
24 open sessions were finished watchdog runs, and the owner asked why so many threads were still open. A
finished run is now archived by the NEXT run: `classify` returns action `archive` (code `WATCHER_DONE`) for
a session whose title is exactly `Cheaper (app|desktop|web) thread watchdog`, that is not running, not
waiting on the owner, and idle at least `archiveWatcherAfterMinutes` (10, registry default). Anything
else, including a human thread that merely mentions a watchdog in its title, is never archived. The prompt's
step 7 calls `archive_session` for those rows only; archive rows are not logged. Archiving is reversible
(`unarchive_session`). The 15 existing runs were archived by hand on the owner's word.
Tests: 36 pass (7 new); 5 deliberate breaks each turn a named test red. Not observed live yet: the first
scheduled run on the new prompt.

## Pacing and the memory budget (2026-12-21)

On 2026-12-20 the Claude app's process tree reached 56 GB on a 36 GB Mac and 101 of 161 sessions failed.
Restarting them all at once would rebuild that, so resumes are paced (details and evidence in
`docs/session-budget/2026-12-21-session-memory-budget.md`):

- In resume mode `classify` always asks `.claude/hooks/session_budget.py check` how many sessions fit under the
  32 GB ceiling (an installed prompt that predates `--budget` cannot resume blind; `--no-budget` opts out).
- It resumes at most that many, minus `ownerHeadroomSlots` (4) kept free for the owner's own starts, and at most
  `maxResumesPerRun` (10) per run. If the budget cannot be read the cap is `maxResumesUnmeasured` (2).
- Failed threads go first, then the longest idle. The rest are `defer`: a wanted resume that waits is logged, a deferred
  transcript read is not (the first live run wrote 245 lines before this).
- The budget script is started through `runBudget`, which uses the interpreter `src/gateway.js` resolves (`pyExe()`:
  `python3`, `python`, then `py -3`), with the launcher's own args first. It never spawns a literal `python3`:
  `cli/test/parity_gate_launcher.test.js` ("no script spawns a LITERAL interpreter name") fails any script that does,
  because that name does not exist on a default Windows Python. Commit `97b2bbf` did spawn `python3` literally, so that
  test failed on every `dev` CI run from 2026-12-21 01:07 PT until this fix, and the gateway pytest step was skipped
  behind it. My blast radius for `97b2bbf` selected the watchdog and budget tests only; this guard enumerates the
  files in `cli/scripts/` instead of importing them, so a grep for importers could not find it. With no usable Python
  `runBudget` answers a failed result, which the callers already treat as "budget unreadable" (the unmeasured cap).
  Tests: `cli/test/thread_watchdog_launcher.test.js` (argument order with a launcher prefix, the no-Python result,
  and no literal spawn in the source).
- Transcript reads are capped at `maxInspectPerRun` (24) and rotate: a thread read last run goes to the back, so
  threads that are held (limit, owner question, cap) cannot occupy every read slot. The final pass records
  `inspectedAt` in the state file.
- The final pass reserves what it resumed, so the start gate and the next run see it.

## Limits, said plainly

- Scheduled tasks run only while the Claude desktop app is open and the Mac is awake.
- A session whose process is gone (`live: false`) is messaged like any other, and the app restarts it: its
  log shows `sendMessage on uninitialized session ... restarting via startSession` 31 times on 2026-12-20.
  Observed 2026-12-21 01:14 to 01:16 PT: the first scheduled run on the new prompt resumed 10 failed threads and deferred the rest (`RUN_CAP`, 24 transcripts read, 5.5 GB reserved). The app restarted them: its log shows `Resuming session` and `Starting local session` for each, and `sendMessage on uninitialized session ...; cold-starting via startSession` for one; `local_2e0c0f2b` went from `failed` to `working`. This file used to say such a session "cannot be messaged", which made the watchdog skip all
  101 threads that failed that night.
- Tail reading is regex-based and biased to hold; a thread that asks the owner a question in the middle
  of its last message is not caught.
- Every resume costs the target thread a turn. The caps bound that, they do not remove it.
- The registry has one entry. Anything else the owner wants left alone must be added.

## Proof

36 of 36 tests pass (`node --test`, run through heavy-run). 9 of 9 deliberate breaks of the safety
properties each turn a named test red (resume a thread that asks the owner, answer `needs_input`,
ignore the idle threshold, ignore `never`, ignore a limit, ignore the daily cap, ignore spacing, skip
the tail read, give a "nothing left" thread the idle cap). A dry run against the real session list of 20 produced 7 WORKING, 10 RECENT, 1
POLICY_NEVER and 1 inspect, and after reading that thread's last turn, 1 resume (report mode: nothing sent).
Not run: a live scheduled task, `resume` mode, and any message to another session.
