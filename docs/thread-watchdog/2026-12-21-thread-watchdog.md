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
- `cli/test/thread_watchdog.test.js`: 92 tests, one per safety property; the land-and-archive evidence is tested against
  real temporary git repositories (a bare origin, a shared checkout, linked worktrees), not mocks of git.
- Land and archive, added 2026-12-21: `collectEvidence` / `inspectWorktree` (git evidence), the `archive` action with
  code `LANDED`, the `BLOCKED` and `LANDED_UNVERIFIED` holds, the land-protocol `RESUME_MESSAGE`; see the section below.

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
| LANDED | archive | idle or unread, its own worktree is landed (git evidence, see "Land and archive"); never failed, never held by the registry, never while its pull request is OPEN or a DRAFT |
| READY | hold | its last line is `READY <PR number> <sha>`: its open pull request waits for whoever merges it; never resumed again |
| NEEDS_TAIL | inspect | read the last turn, then decide |
| LIMITED | hold | usage limit; held until its reset, else 5 h after its last turn |
| BLOCKED | hold | its last line is `BLOCKED <reason>`: surfaced to the owner with the reason, never resumed again |
| LANDED_UNVERIFIED | hold | its last line is `LANDED <sha>` but git does not confirm it (the reason says why), never resumed again |
| AWAITING_OWNER | hold | last turn ends in a question or names a decision |
| POLICY_ASK | hold | registry says ask first |
| CAP | hold | resumed `maxResumesPerDay` (3) times in 24 h; 1 if its PR merged or it said nothing was left |
| GAP | leave | resumed less than `minGapMinutes` (60) ago |
| IDLE, FAILED, LIMIT_RESET | resume | the only action that sends a message |
| BUDGET, RUN_CAP, INSPECT_CAP | defer | wanted, but the memory ceiling or a per-run cap holds it back this run; a later run picks it up |

Bias: when unsure, hold. A failed thread is resumed even if its text ends in a question.

## The resume message (the land protocol, 2026-12-21)

Until 2026-12-21 the message said "carry on, then propose a follow-up". It is now the owner's land order: each git
command its own Bash call, `git fetch origin dev`, merge `origin/dev`, run the tests the change can reach through
heavy-run (never the full suite, never Cypress; a failure identical by test id at `origin/dev` is not the thread's, and
it shows that baseline), push with `git push origin <branch>:dev` as its own call (docs-only or PR route if a release
hook refuses it), read back containment in `origin/dev`, update and land the board row, remove its worktree without
force, then reply with exactly one line, `LANDED <sha>` or `BLOCKED <reason and the failing test ids>`. It must not
start new work, archive itself or message other threads. A thread whose worktree has no commit of its own since the app
set it up gets the same message plus "your task was never started: do it first, then land" (`neverStarted: true` on its
row; `NEVER_STARTED_NOTE`, `resumeMessageFor`). The text has no double quote: the prompt wraps it in double quotes.

**Threads whose work is an open pull request** (2026-12-21, from the orchestrator). Most lane work is in open PRs (about 55 on
`ownasquare/cheaper`), the lane briefs say never merge your own PR, and the owner lets the orchestrator merge a lane PR when it
merges cleanly, is not a draft and fails only the dev baseline ids. So a thread cannot land by pushing to dev. A resume row whose
session has an OPEN or DRAFT PR (`prState`, read as a word, so `43 OPEN` counts) carries `prOpen: true` and gets
`PR_RESUME_MESSAGE` instead: finish its task if unfinished, merge `origin/dev` into the PR branch so CI runs again on a fresh
merge ref, run the blast-radius tests through heavy-run (baseline by test id), push the PR branch under its own name (never to
dev), update its board row, then reply `READY <PR number> <sha>` or `BLOCKED <reason>`. It never removes its worktree. A land-protocol
thread whose push to dev is refused opens a PR and replies `READY` too. `READY` is held like `BLOCKED` (listed with its PR number
for the orchestrator), never resumed again. A thread with an open PR is never archived, whatever git says: after the orchestrator
merges it (merge commits, never squash, so every branch commit is reachable from `origin/dev`) the PR state turns `MERGED` and the
git evidence archives it. A single-commit squash is still recognised by `git cherry`. The prompt's column 7 is now spelled out as
the PR STATE word, because a number in it would have made an open PR look archivable (the word match is the second guard).

## Land and archive (2026-12-21)

Owner's standing order: for each stopped thread, run its tests, commit, merge into `origin/dev`, then archive it and
move to the next. On 2026-12-21 there were 164 sessions, 48 failed, many idle or unread with finished-but-unlanded
work. The watchdog now closes the loop: resume with the land protocol, the thread answers `LANDED <sha>` or
`BLOCKED <reason>`, and the next run archives a landed thread (`archive_session`, reversible with `unarchive_session`)
or holds a blocked one for the owner with its reason and failing test ids.

**Archive rule** (`classify` decides from state, `collectEvidence` and `inspectWorktree` read git; every line below
is a named test and a mutant in `scripts/session_budget_mutations.py`). ALL must hold:

- state `idle` or `unread`, not running, idle at least `idleMinutes` (30, so a thread that finished minutes ago is
  not archived under whoever started it), never `failed`, never `working` or `needs_input`, no registry policy
  other than `auto` (`ask`, `never` and `done` are never archived), and its pull request is not OPEN or a DRAFT;
- its cwd is under `<repo>/.claude/worktrees/<name>`, `git rev-parse --show-toplevel` is that folder (a cwd below the
  root is kept) and it is a LINKED worktree (git-dir differs from git-common-dir; a full clone dropped there is kept);
  the shared checkout and `/Volumes/General-Cache/worktrees/...` are never archived;
- `git status --porcelain` is empty (untracked files count);
- every commit is in `origin/dev`: `git rev-list --count origin/dev..HEAD` is 0, or `git cherry origin/dev HEAD`
  shows no `+` line (a single-commit squash or a rebase merge). A multi-commit squash is NOT recognised (the combined
  patch has another patch-id): that thread is kept and gets one land message;
- it has at least one commit of its own: HEAD-reflog `commit:` lines (exact `commit`, `commit (amend|merge|initial)`)
  newer than the newest app session start, or a final line `LANDED <sha>` whose sha is an ancestor of `origin/dev`;
- none of its own commits is stranded: `git rev-list --no-merges <own shas> --not origin/dev HEAD` is empty, or each
  leftover is patch-equivalent. A lane that ran `git checkout -B tmp origin/dev` for a board row has HEAD on
  `origin/dev` while its work is on another branch; without this check it would be archived.

Any git error, timeout, failed `git fetch origin dev` (one per repository folder per classify, a failure keeps every
thread under it), unreadable path or odd output keeps the thread. `--no-git` skips all of it.

**Findings that shaped it** (observed 2026-12-21, not assumed):

- The reflog lies in a reused worktree. The worktree this change was written in had 3 `commit:` lines from the
  previous occupant; the app resets a worktree for a new session with `checkout: moving from X to <sha>^{commit}`
  (1 of 94 worktrees has it). Counting commits before the newest such line would call a thread that never ran "a
  thread with commits" and archive it. Only commits after it count. Other reuse shapes without that marker are not
  detectable, which is why the `LANDED` reply is the main route and the reflog route is the convenience.
- The brief's protocol removes the worktree before the reply, while its archive rule needs the worktree. A thread
  that obeyed fully would never be archivable and would be resumed again. So a worktree that is already gone is
  archived on a verified `LANDED <sha>` line only (the sha must be an ancestor of `origin/dev`, checked from the
  repository folder). This is the one rule wider than the brief; it is `a removed worktree is archived only on a
  verified LANDED line`.

- A guard in another file reads this one. `cli/test/parity_gate_launcher.test.js` takes any script under `cli/scripts`
  that holds a quoted dash-c token for a Python-driving gate (that is how it spots an interpreter payload) and then
  demands an unknown-flag exit 2 of it. The first version of the fetch passed git two config flags that way, which
  made this script a "gate" and failed that test on the merged tree (11 of 11 pass at `origin/dev` `a91098b`, 1
  failure after the merge: a baseline, not a guess). The fetch is plain `git fetch origin dev` now, and a test pins that
  the source holds no such token, comments included.

**Order and pacing.** `classify` returns archives first, then resumes in priority order (failed first), then the rest;
the prompt archives before it sends anything. A thread that might be archived on its `LANDED` line (worktree gone,
or no commit of its own yet) is an `inspect` row with `markerCandidate: true`; its transcript read is exempt from
the zero-slot memory trim (archiving frees memory, reading uses none) and has its own cap of `maxInspectPerRun`.

**Said plainly.** The script proves the "merged into `origin/dev`" half of the owner's rule, not "its tests pass":
that half is the thread's own claim in its `LANDED` reply, and the git-only route (own commits, clean, landed)
does not see it at all. The `LANDED` sha is also the thread's claim: git proves only that it is in `origin/dev`.
Threads in the shared checkout (26 failed ones on 2026-12-21) are never archived. Not observed live: the first
scheduled run on the new prompt.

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

**Pull-request change (2026-12-21, later).** 92 of 92 tests in `thread_watchdog.test.js` pass, 107 of 107 with
`thread_watchdog_launcher` and `parity_gate_launcher` (heavy-run). The mutation check: green control on both suites, **86 of 87**
mutants killed by the test named for each (8 new: an open PR archived, the PR state read by exact match, `prOpen` lost, `READY`
resumed again, `READY` not parsed, the land message sent for an open PR, a prompt without the PR message, a push-to-dev
instruction in the PR message; 754 s). The one survivor, `lock removed`, is not touched by this change: the older Python test
`test_parallel_starts_are_serialised_by_the_lock` is a race, and in 10 isolated trials of that one mutant it was killed 7 times
(it was killed in the three earlier full runs), so that line of the check is flaky. Follow-up, not fixed here: make that test
deterministic. Real list, read-only dry run: 20 of 164 sessions have an open PR, 19 of them carry `prOpen` on their row (the
20th is working), and no archive row has an open PR.

**Land and archive (2026-12-21), before the PR change.** 84 of 84 tests pass (`node --test cli/test/thread_watchdog.test.js` through heavy-run, 99 of 99 with the two other files that
read this script, `thread_watchdog_launcher` and `parity_gate_launcher`;
the evidence tests build temporary git repositories and need only git). The mutation check,
`python3 scripts/session_budget_mutations.py` through heavy-run, ran a green control on both suites and then killed
**79 of 79** mutants by the test named for each (49 older, 30 for this change; 651 s, run on the pushed tree `3a69648`). Dry run, read-only (`classify
--repo all --no-budget`, no `--log`, no tails) over the orchestrator's 164-session list from 01:07 PT against today's
git: 6 `LANDED` archives, 8 finished watchdog runs, 26 threads flagged `neverStarted` (the triage found about 25 that
never ran), 9 archive-candidate reads, 1 `needs_input` hold. Four of the six archives were re-checked with plain git
(clean, 0 ahead, the same own-commit counts: 3, 8, 2, 2). Not run: a live scheduled task on the new prompt, a message
to any session, an archive of a real session.

**The mutation check was red before this change.** At `origin/dev` `a91098b` its control failed ("CONTROL FAILED (js)"):
since `3e99040` the watchdog starts the budget script through `cli/src/gateway.js`, and the check copies only a fixed
list of files, so the copied script died with `Cannot find module '../src/gateway.js'` in the test `contract with the
real budget script`. Observed on one tree with both copy lists: without `cli/src/gateway.js`, `paths.js`, `util.js` and
`openurl.js` the JS run fails that one test; with them it is green. They are in the list now.

**Keep reasons on the real list** (read-only `collectEvidence`, no fetch, the same 164 sessions; 93 had a worktree to look
at): 26 had commits ahead of `origin/dev` that are not in it, 25 no commit of their own, 20 were dirty, 9 had a worktree
already removed (waiting for a `LANDED` line), 1 had an own commit on another branch not in `origin/dev`, and 12 were
archive-eligible by git, of which 6 are `failed` and so are resumed, not archived (finished work: one extra turn each, then
their `LANDED` reply archives them). No two live sessions shared a worktree. Limits this leaves: a superseded sha (an
amended or conflict-rebased commit) stays in the reflog and reads as stranded, so such a thread is kept (1 of 93 here);
two sessions on one worktree would be judged on the newer one's commits (0 seen); the cut at the app's session start is
the one reuse shape seen in 94 worktrees.

**Earlier proof, before land and archive.** 36 of 36 tests pass (`node --test`, run through heavy-run). 9 of 9 deliberate breaks of the safety
properties each turn a named test red (resume a thread that asks the owner, answer `needs_input`,
ignore the idle threshold, ignore `never`, ignore a limit, ignore the daily cap, ignore spacing, skip
the tail read, give a "nothing left" thread the idle cap). A dry run against the real session list of 20 produced 7 WORKING, 10 RECENT, 1
POLICY_NEVER and 1 inspect, and after reading that thread's last turn, 1 resume (report mode: nothing sent).
Not run: a live scheduled task, `resume` mode, and any message to another session.

## History rewrite check in the resume messages (2026-12-24)

`cheaper-app` `dev` was rewritten on 2026-12-24 to remove spend figures from public history. Both resume messages told a stopped
thread to merge `origin/dev`, which on a branch cut from the old `dev` would carry that history back (board hard rule added the same
day: never merge or push such a branch; cherry-pick onto the new one). `REWRITE_STEP` now runs before the merge: the thread checks
`git merge-base --is-ancestor 1efa17b4 HEAD` (the first tip of the rewritten `dev`), and if it fails, moves the branch and
cherry-picks only its own commits, never force-pushing. A thread on `dev` in the shared checkout replies `BLOCKED`.
Proof: `cli/test/thread_watchdog.test.js`, `both resume messages check for pre-rewrite history ...`.

Limits: the check does not catch a new branch that later merged old history. The other two repositories were not rewritten; the
message scopes the move to `cheaper-app`. Installed prompts change only after `thread-watchdog.js install --repo all`.

### Second rewrite (2026-12-24)

`dev` was rewritten again the same day, again to remove spend figures; no source file changed. The id in the first check moved
with it (`1efa17b4` became `8b01d7a8`; kept as it was, it would have flagged every branch as old). A second check,
`git log origin/dev..HEAD` for the subject of the first removed commit, also catches a branch that merged old history into new.
It names a subject rather than an old id so that this public repository does not point at the removed commits.
Affects only the two resume messages. Proof: `cli/test/thread_watchdog.test.js`, `the second history check ...`.
Installed prompts still carry the old id until `thread-watchdog.js install --repo all` is run.
