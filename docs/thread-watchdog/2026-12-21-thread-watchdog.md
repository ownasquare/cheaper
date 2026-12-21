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
| WATCHER, ARCHIVED, NOT_LIVE | skip | a watchdog run, archived, or no running process (relaunch is manual) |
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

## Installed (2026-12-21, report mode, on the owner's word)

Three scheduled tasks exist: `cheaper-app-thread-watchdog`, `cheaper-desktop-thread-watchdog`,
`cheaper-web-thread-watchdog`, cron `*/30 * * * *` (the app adds up to ~15 min of jitter), saved in Auto
mode. `install --repo all` wrote the exact generated SKILL.md over each, and `check --repo all` exits 0.
They read the registry through the script in the `cheaper-app` main checkout, so that checkout must stay
on a branch that has `cli/scripts/thread-watchdog.js`. `mode` is `report`: each run only logs what it WOULD
resume to `/Volumes/Harness-Cache/tmp/fortunevieyra/cheaper-watchdog/log.md`.

To go automatic: set `"mode": "resume"` in `docs/alignment/watchdog.json`, commit it, run
`node cli/scripts/thread-watchdog.js install --repo all` from the main checkout, then `check`. Do it only
after reading the report logs. To stop: pause or delete the three tasks in the app's Scheduled section.

## Limits, said plainly

- Scheduled tasks run only while the Claude desktop app is open and the Mac is awake.
- A session whose process is gone (`live: false`) cannot be messaged; the watcher reports it.
- Tail reading is regex-based and biased to hold; a thread that asks the owner a question in the middle
  of its last message is not caught.
- Every resume costs the target thread a turn. The caps bound that, they do not remove it.
- The registry has one entry. Anything else the owner wants left alone must be added.

## Proof

27 of 27 tests pass (`node --test`, run through heavy-run). 9 of 9 deliberate breaks of the safety
properties each turn a named test red (resume a thread that asks the owner, answer `needs_input`,
ignore the idle threshold, ignore `never`, ignore a limit, ignore the daily cap, ignore spacing, skip
the tail read, give a "nothing left" thread the idle cap). A dry run against the real session list of 20 produced 7 WORKING, 10 RECENT, 1
POLICY_NEVER and 1 inspect, and after reading that thread's last turn, 1 resume (report mode: nothing sent).
Not run: a live scheduled task, `resume` mode, and any message to another session.
