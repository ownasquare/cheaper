# Session memory budget and paced resumes (2026-12-21)

Owner, 2026-12-21, by voice: threads and sub-threads must not stop. Keep the Claude app's whole process
tree under the Mac's memory, with a ceiling of **32 GB on this 36 GB Mac**, and let finished sessions make
room for the next ones. Clean up stale or orphaned processes that eat memory.

"GB" in this document is GiB, the unit the app's own `[process-memory]` log line uses.

## What happened (observed)

Sources: `list_sessions` at 2026-12-21 08:10 UTC, and `~/Library/Logs/Claude/main.log` (times below are PT).

| Fact | Evidence |
|---|---|
| 161 sessions listed, **101 `failed`**, none of the 101 had a process. 116 of 161 were sub-sessions started by a dispatcher. | `list_sessions`, state and `live` fields |
| 19 of the 101 died at startup: `Claude Code process exited with code 1 (startup failure reason cwd_unavailable)`, stderr "Can't read the current directory (EINTR)", after a wait of about 41 s (median 41.1 s over 62 failed starts). | app log |
| The other 82 were killed by the app after **961 to 1,020 s without any output** ("timed out after N s of inactivity"); 16 of them never produced a first response. | app log |
| The app's process tree grew from 9.6 GB (93 children) at 21:00 to 37.8 GB (841) at 22:25 and **50.4 GB rss, 55.8 GB footprint (1,266 children) at 22:48** on a 36 GB Mac, then fell to 26.4 GB (487) at 23:27 and 12.4 GB at 00:21. | `[process-memory]` lines |
| Session start time went from 1.1 s (22:0x) to 2.5 s, 5.5 s, 29 s and **70 s** (22:4x). After 23:30 it was 2.8 s again. | `[CCD start-wait]` lines |
| Failures began where the tree passed about 35 GB, i.e. physical memory. | same |
| The watchdog could not help: `thread-watchdog.js` skipped every session with `live: false` as `NOT_LIVE`, and all 101 failed sessions had no process. Its log has no entry between 22:15 and 00:09, and its own sessions failed too. | `thread-watchdog.js` before this change; watchdog `log.md` |

### The "documents" explanation

The failing folder is under `~/Documents`, which macOS guards with its privacy service, so the owner's
reading was reasonable. What the evidence says:

- The Claude CLI the app launches (`com.anthropic.claude-code`) has an explicit **allowed** grant for the
  Documents folder (`kTCCServiceSystemPolicyDocumentsFolder`, value 2, reason 2) in the user TCC database.
- The app log has **no** permission strings (`EPERM`, `EACCES`, "Operation not permitted", "TCC") in the
  whole file; the positive control, `EINTR`, matches 200 lines with the same command.
- A real denial returns at once and every time. These took a fixed ~41 s, only during the overload, and the
  same folders read in 0.01 s afterwards.
- macOS's privacy service logged 118,523 lines in the 5 minutes at 22:45 against 1,114 at 21:30 (106 times
  more), when about 1,200 processes were opening files.

Inference, **not proven**: the Documents-folder access check stalled behind that load and the call was
interrupted (EINTR). Nothing was wrong with the grant. The fix below is therefore the memory ceiling, not a
permission change.

### What the memory is (observed 2026-12-21 00:22 PT)

20 live session CLIs, 239 processes, 12.0 GB. The probe agrees with the app's own sample a minute apart
(12.06 GB against 12.40 GB, 241 against 236 processes).

| Helper server | Processes | GB | Per session |
|---|---|---|---|
| `chrome-devtools-mcp` | 60 | 3.60 | 185 MB |
| `desktop-commander` | 43 | 3.20 | 164 MB |
| playwright, pdf | 19 | 1.16 | 58 MB |

Helper servers are 65% of the tree: about **0.35 GB of the 0.5 GB** each session costs. Stale processes: none.
115 helper processes matched, every one with a live parent; the 273 processes owned by the user whose parent is
launchd (3.33 GB) are macOS services, the app itself and two `node` daemons; the Playwright reaper found none.
So the memory at the peak was live sessions, not leftovers.

## What this change does

1. **Start gate** (`.claude/hooks/session_budget.py pre`, registered in `.claude/settings.json` for
   `start_session` and `hand_off_to_session`). A start passes only if
   `footprint + reservations + 0.5 GB <= 32 GB` and the Mac is not swapping past 8 GB (the owner's own limit for
   starting a heavy run here). It records a 4-minute reservation, so a burst cannot all pass before the first
   start has grown. Over the limit it exits 2 with the reason and a retry time. Cards (`initiation` "offer" or
   "own_initiative" without a proposal id) and `cloud` or `ssh` starts use no memory here and always pass.
   Fail-open if the probe breaks, with a stderr line and a `systemMessage` so it is seen, like the board gate.
   Every gated decision is logged to `~/.local/state/session-budget/events.log`. The registered command exits 0
   when the script file is absent: a sparse worktree with `settings.json` but not the hook would otherwise
   block every start, because `python3` exits 2 on a missing file and 2 means block.
2. **Measurement.** libproc `ri_phys_footprint` summed over the Claude app's process tree, the quantity the
   app logs as `tree_footprint_sum`. No `ps`, no argv. It sees only the app's own descendants; a helper
   reparented to launchd is not counted. 30 to 50 ms per call.
3. **Watchdog restarts what it used to skip, at a pace** (`cli/scripts/thread-watchdog.js`):
   - `live: false` is no longer a skip. The app log shows a message to a session whose process died restarts it
     (`sendMessage on uninitialized session ... restarting via startSession`, 31 lines on 2026-12-20).
   - In resume mode `classify` always asks the gate how many sessions fit (`--no-budget` opts out), so a
     scheduled prompt installed before `--budget` existed cannot resume blind. It resumes at most that many
     minus `ownerHeadroomSlots` (4, about 2 GB kept for the owner's own starts), at most `maxResumesPerRun` (10),
     failed threads first, then the longest idle. If the budget cannot be read the cap is
     `maxResumesUnmeasured` (2). The rest are action `defer` (code `BUDGET`, `RUN_CAP`), logged one line each, and picked up by
     a later run. The final pass reserves what it resumed.
   - Transcript reads are capped at `maxInspectPerRun` (24) and rotate (`inspectedAt` in the state file), so held
     threads cannot hold every read slot forever. With no room at all nothing is read. A deferred read is not logged (nothing was
     learned about that thread); a wanted resume that has to wait is.
   - `list_sessions` limit 100 became 200: 161 sessions existed and the 100 most recent were all it saw.
   - The prompt no longer tells the watcher to "never relaunch sessions".
4. **Stale helper cleanup** (`session_budget.py orphans` reports, `reap --apply` terminates). A helper is
   reaped only if all hold: it matches a helper pattern and a helper runtime name, its parent is launchd, the
   process is older than 10 minutes, and one `lsof` pass over every open file of this user's processes shows
   no listening TCP socket, no UDP socket, no bound unix socket, and that no process outside its own family
   holds the other end of its stdin, stdout or stderr (pipe or socketpair; Node starts MCP servers over a
   socketpair). Any `lsof` failure, timeout or empty answer means keep. Immediately before each SIGTERM the
   process is re-read and must have the same start time, name and uid (a reused pid is skipped). SIGTERM only,
   descendants first. Nothing qualified on 2026-12-21, so nothing was killed.

Knobs (environment): `SESSION_BUDGET_GB` (32), `SESSION_BUDGET_COST_GB` (0.5), `SESSION_BUDGET_SWAP_GB` (8),
`SESSION_BUDGET_RESERVE_SECONDS` (240), `SESSION_BUDGET_STATE`, `SESSION_BUDGET_HELPERS`. Registry defaults in
`docs/alignment/watchdog.json`: `maxResumesPerRun`, `maxInspectPerRun`, `maxResumesUnmeasured`,
`ownerHeadroomSlots` (a test pins that the file and the script agree).

Commands (this Mac):

```bash
python3 .claude/hooks/session_budget.py check
python3 .claude/hooks/session_budget.py snapshot
python3 .claude/hooks/session_budget.py orphans
```

## Policies and rules it implements

- Owner's ceiling and "finished sessions make room" (voice, 2026-12-21).
- `rules/clean-up-after-work.md` and the stale-process procedure in `beladed-known-operating-patterns.md`:
  PID-only `pgrep`, `lsof` for listeners, parent and age from non-argv metadata, SIGTERM, never `ps`, never a
  bare `pkill`.
- Board hard rule 4 (a stalled thread is never silent): a deferred session is logged as `defer`.
- Heavy-run's start limit for this Mac (swap under 8 GB) is the swap backstop.

## What else it affects

- `cli/scripts/thread-watchdog.js`, `cli/test/thread_watchdog.test.js`, `docs/alignment/watchdog.json`,
  `docs/thread-watchdog/2026-12-21-thread-watchdog.md`.
- The three scheduled watchdog tasks run the main checkout's script, so the new pacing applies as soon as that
  checkout is on this change, **even before** their prompts are regenerated; that is why resume mode asks the
  budget by itself. Their prompts (`list_sessions` limit, defer wording) are regenerated with
  `node cli/scripts/thread-watchdog.js install --repo all` from the main checkout.
- Only sessions that load this repo's `.claude/settings.json` are gated: sessions in the main checkout and
  worktrees cut from `dev` after this lands. The app cuts session worktrees from `main` unless told otherwise,
  and `main` has no gate until `dev` is promoted. cheaper-desktop and cheaper-web sessions are not gated.
  A user-level copy of the hook would cover every session (see the decisions below).
- The watchdog now messages threads it used to skip, so more threads wake, within the caps. Priority is failed
  first; a thread that merely went idle and was evicted is also resumable, longest idle first.

## Known limits (said plainly)

- **Nothing actively frees memory.** If idle live sessions fill the ceiling while the Mac is not under
  pressure, starts are denied until the app evicts idle sessions (its governor does so under pressure: 9
  events on 2026-12-20, "evicted 0 of 0 idle" when everything was busy) or someone closes them. A watchdog
  action that stops the longest-idle finished sessions would close this; it stops sessions the owner may be
  reading, so it needs the owner's word.
- A start through the app's own "new session" button, and `send_message` to a dead session, are not tool calls
  a hook sees; the watchdog's own resumes are bounded by its reservation instead.
- Reservations count for 4 minutes after a start, so a session that has already grown is counted twice
  briefly. That errs towards waiting.
- The footprint counts the app's descendants only; a second Claude app copy would not be summed (the larger
  tree is used).
- **The alignment-board gate is itself a stall.** It re-arms on every commit that touches the board, which
  siblings made about once a minute on 2026-12-21; a session that does several tool calls in a row loses its
  Read to the next commit and is refused. This session was refused about a dozen times in one hour. It is the
  owner's gate (hard rule on the board), so it is recorded here, not changed.

## Not verified

- Observed 2026-12-21 01:14 to 01:16 PT: the first scheduled run on the new prompt resumed 10 failed threads and deferred the rest (`RUN_CAP`, 24 transcripts read, 5.5 GB reserved). The app restarted them: its log shows `Resuming session` and `Starting local session` for each, and `sendMessage on uninitialized session ...; cold-starting via startSession` for one; `local_2e0c0f2b` went from `failed` to `working`. Not yet checked: how many of them are still running an hour later.
- The Documents-folder stall mechanism above.
- Whether rate limiting contributed: 10 of the 82 timeouts ended on a `rate_limit_event`. The plan was at 49% of
  its weekly limit.
- The 0.5 GB per start constant was measured at 20 sessions; heavier sessions (browsers, tests) cost more, which
  the check on the real footprint absorbs but a reservation does not.
- Any real stale helper: none existed, so the reaper's kill path has run only against test fixtures.
- Whether Claude Code shows a hook's `systemMessage` for a PreToolUse exit 0.

## Independent review, and what the tests then found

A fresh reader (no access to the author's conclusions) reviewed commit `9d9f491` and found, among others: the
watchdog change would go live before the budget did (fixed: resume mode always asks); the reaper treated an
empty or failed `lsof` as "no pipes, stale" (confirmed on this Mac: `lsof` exits 1 with no output for a missing
pid) and only recognised `claude` as a client (fixed: one pass over every process of this user, and socketpairs
are checked because the real helpers use them); no identity re-check before a kill (fixed); cloud and ssh
starts were blocked (fixed); one bad reservation entry switched the gate off (fixed); a sparse worktree could
block every start (fixed); the transcript-read cap starved most threads (fixed: rotation); the prompt
contradicted the code (fixed). Raised and recorded here, not built: nothing frees memory actively; waking
long-idle evicted threads; the gate is project-level only.

Re-running the tests after those fixes found three defects in the fixes themselves, each fixed and pinned:
`lsof -F` reports a TCP listener as `ST=LISTEN` in a separate field, not in the name, so the listening-port
check never fired and a listener would have been reaped; the "drop future-dated reservations" rule raced under
real parallelism because the clock was read before the lock (5 starts passed where 4 fit); and `--no-budget` was
treated like an unreadable budget.

## Decisions for the owner

1. The two helper servers above cost 0.35 GB per session. Turning `chrome-devtools-mcp` and `desktop-commander`
   off for this repo's sessions would roughly triple how many fit under 32 GB. Not done: it removes tools some
   threads may use.
2. A user-level copy of the start gate in `~/.claude/settings.json` would cover every repo and every branch.
   Not done: it is the owner's global configuration.
3. Whether the watchdog may stop (not archive) the longest-idle finished sessions when starts are waiting for room.

## Tests

`python3 .claude/hooks/test_session_budget.py` (a Mac) and `node --test cli/test/thread_watchdog.test.js`. The
mutation check, `python3 scripts/session_budget_mutations.py`, breaks 87 protections (38 of them the watchdog's land-and-archive and pull-request rules, see `docs/thread-watchdog/`) one at a time in a copy of
the files and requires the named test to go red; results are in the commit message and the board row.
