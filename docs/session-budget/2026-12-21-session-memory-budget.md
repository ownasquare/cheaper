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
| The watchdog could not help: `thread-watchdog.js` skipped every session with `live: false` as `NOT_LIVE`, and all 101 failed sessions had no process. Its log has no entry between 22:15 and 00:09, and its own sessions failed too. | `thread-watchdog.js` line 177 before this change; watchdog `log.md` |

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
   `footprint + reservations + 0.5 GB <= 32 GB`, then records a 4-minute reservation so a burst cannot all
   pass before the first start has grown. Over the ceiling it exits 2 with the reason and a retry time. Cards
   (`initiation` "offer" or "own_initiative" without a proposal id) start nothing and always pass. Fail-open
   with a warning if the probe breaks, like the board gate. Every decision is logged to
   `~/.local/state/session-budget/events.log`.
2. **Measurement.** libproc `ri_phys_footprint` summed over the Claude app's process tree, the quantity the
   app logs as `tree_footprint_sum`. No `ps`, no argv.
3. **Watchdog restarts what it used to skip, at a pace** (`cli/scripts/thread-watchdog.js`):
   - `live: false` is no longer a skip. The app log shows a message to a session whose process died restarts it
     (`sendMessage on uninitialized session ... restarting via startSession`, 31 lines on 2026-12-20).
   - `classify --budget` asks the gate how many sessions fit, resumes at most that many and at most
     `maxResumesPerRun` (6), failed threads first, then the longest idle. The rest are action `defer`
     (code `BUDGET` or `RUN_CAP`) and a later run picks them up. With no room nothing is read either.
     Transcript reads are capped at `maxInspectPerRun` (12). The final pass reserves what it resumed.
   - `list_sessions` limit 100 became 200: 161 sessions existed and the 100 most recent were all it saw.
4. **Stale helper cleanup** (`session_budget.py orphans` reports, `reap --apply` terminates). A helper is
   reaped only if all hold: it matches a helper pattern, parent is launchd, older than 10 minutes, no TCP
   listener, and no live session CLI holds the other end of its stdio pipe. SIGTERM only, descendants first.
   Nothing qualified on 2026-12-21, so nothing was killed.

Knobs (environment): `SESSION_BUDGET_GB` (32), `SESSION_BUDGET_COST_GB` (0.5), `SESSION_BUDGET_RESERVE_SECONDS`
(240), `SESSION_BUDGET_STATE`, `SESSION_BUDGET_HELPERS`. Registry defaults `maxResumesPerRun` and
`maxInspectPerRun` in `docs/alignment/watchdog.json`.

Commands (this Mac):

```bash
python3 .claude/hooks/session_budget.py check
python3 .claude/hooks/session_budget.py snapshot
python3 .claude/hooks/session_budget.py orphans
```

## Policies and rules it implements

- Owner's ceiling and "finished sessions make room" (voice, 2026-12-21).
- `rules/immediate-commit-to-dev.md`, `rules/clean-up-after-work.md` (stale-process procedure: PID-only
  `pgrep`, `lsof` listener check, parent and age, SIGTERM, never `ps`, never a bare `pkill`).
- Board hard rule 4 (a stalled thread is never silent): a deferred session is logged as `defer`.
- Pacing follows the heavy-run floors the owner already set for this Mac (start at 20% free, stop at 10%).

## What else it affects

- `cli/scripts/thread-watchdog.js`, `cli/test/thread_watchdog.test.js`, the three scheduled watchdog tasks
  (their `SKILL.md` is regenerated by `node cli/scripts/thread-watchdog.js install --repo all` from the main
  checkout, after this lands; the installed prompts do not use `--budget` until then).
- Only sessions that load this repo's `.claude/settings.json` are gated: cheaper-app and its worktrees cut
  after this lands. cheaper-desktop and cheaper-web sessions are not.
- The watchdog now messages threads it used to skip, so more threads wake, within the caps.

## Not verified

- That the `send_message` tool restarts a dead session the way the app's own `sendMessage` path does: inferred
  from the app log, not yet exercised. The first watchdog resume of a failed thread is the test; read its log.
- The Documents-folder stall mechanism above.
- Whether rate limiting contributed: 10 of the 82 timeouts ended on a `rate_limit_event`. The plan was at 49% of
  its weekly limit.
- The 0.5 GB per start constant: measured at 20 sessions; heavier sessions (browsers, tests) cost more, which
  the ceiling check on the real footprint absorbs but the reservation does not.
- A start through the app's own "new session" button is not gated (no tool call); the app's CliGovernor still
  evicts idle sessions under pressure.

## Decisions for the owner

1. The two helper servers above cost 0.35 GB per session. Turning `chrome-devtools-mcp` and `desktop-commander`
   off for this repo's sessions would roughly triple how many fit under 32 GB. Not done: it removes tools some
   threads may use.
2. A user-level copy of the start gate (`~/.claude/settings.json`) would cover every repo. Not done: it is the
   owner's global configuration.

## Tests

`python3 .claude/hooks/test_session_budget.py` (this Mac) and `node --test cli/test/thread_watchdog.test.js`.
Results and mutation checks are recorded in the commit message and the board row.
