# Recovery ledger: previous accounts' Cheaper work (2026-12-22)

What was lost when earlier accounts hit their usage limits, what is already on `origin/dev`,
and what is not. Observed at `origin/dev` `87c6308a` (cheaper-app).

## Sources

- The app's local session records: 257 Cheaper sessions since 2026-12-18 (249 on one old
  account, 7 on a second, 1 current). Titles, dates and branch names only; no transcripts.
- The thread alignment board, `git`, and `gh`. Board status words are stale in places:
  many rows say `pr-open`, and none of the three repos has an open PR (cheaper-app: 95 merged,
  5 closed without merge, each closed as landed elsewhere or superseded, per the three read).

## Done

The session records that join to a board row are mostly `landed`. Sessions with no board row
(largely thread watchdogs and older layer lanes) were not verified one by one.

## Not on `origin/dev`

| Item | Where | State | Next |
|---|---|---|---|
| Savings profiles (Speed, Balanced, Quality) | `claude/savings-profiles-91dbdf` (7 commits), cheaper-web `wt/savings-profiles` (4) | one conflict with dev, `app/features.py` | merge dev, test, land both |
| Dev CI is red | `cli/test/layer_display_bases.test.js` | `structured_output` basis has no display row; `tool_result_cache` basis is 42 characters, column keeps 40 | fix |
| Feature verdict engine follow-up | `wt/fe-a1-verdict` (2 commits) | not tested against current dev | merge dev, test, land |
| Constrained-decode route | `constrain-seam` worktree, uncommitted | proposal, not reviewed by the decide-path owner | decide |
| Incremental tool injection seam | `layer-incremental-tools-add073` worktree, uncommitted | held patches | decide |
| OpenRouter, Hugging Face, TGI mounts and pricing | `wt/provider-coverage` (2026-12-15) | no matching module on dev | rebuild on current gateway |
| `cheaper report` and `cheaper estimate` | `wt/report-insights`, `wt/terminal-report` | no such command on dev (`reports` exists, not compared) | rebuild or drop |
| Harness detection and one compaction threshold | `wt/harness-coverage` | parts may exist under `compact`; not compared | compare |
| Local use without a token | `wt/dashboard-proof` | not verified on dev | verify |
| Rubric and router agreement test; savings backlog doc | `wt/plugin-followups`, `wt/savings-audit` | absent | carry over if still true |
| Desktop tray and paid-tier branches | cheaper-desktop `wt/tray-savings` (3), `fix/desktop-paid-tier` (12 ahead) | content not compared | compare |

## Not to land

- `wt/gateway-optimizer`, `wt/gw-safeguards`: owner decided "reuse as source" (board decision log).
- `wt/desktop-app`: duplicate of the cheaper-desktop app.
- `harness-thrift` uncommitted files: dev ships plugin 0.5.0, newer than its 0.4.0.
- `success-bias-patch` uncommitted files: the seam landed as `6759b51b`.

## Waiting on the owner

- Optional email account on Cloudflare: earlier answers, seen only in screenshots, conflict.
  No hosted write and no `wrangler` download until confirmed.

## Backups

Single-copy work is bundled (local-only commits of all three repos) and patched (four dirty
worktrees) under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/_snapshots-2026-12-22/`.
Nothing was pushed to the public remotes for backup.
