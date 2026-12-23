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

## Landed by this recovery (2026-12-22)

| Item | On `origin/dev` | Proof |
|---|---|---|
| Red dev CI: two layers without display rows | `482cf5d0` | 478 node tests, 98 gateway tests |
| Savings profiles, cheaper-app | merged by verify-and-reap (tip `2142f57f`) | 488 CLI tests; 4,252 gateway tests passed, the 3 that failed pass in a 138-test rerun |
| Savings profiles, cheaper-web admin control | `dc06361` | 50 of 50 unit tests; one gate hole fixed (a missing gateway address still sent the token) |
| Feature-verdict follow-up | tip `f711a0e9` | 337 gateway tests |

Not run for any of these: Playwright, a real browser, a real provider. Profiles switch nothing until
layers have real-traffic evidence (the owner chose the strict floor), so choosing one changes no
behaviour today. cheaper-web's E2E workflow was already failing on `dev` on 2026-12-21, before this;
its dev push here started no run.

## CI after landing

At `f711a0e9` the CLI step passed, so the gateway step ran: 13,812 passed, 5 failed (run
`51135546505`). `test_skeleton_measure.py::test_positive_control_the_threshold_moves_the_classes`
also fails locally at `87c6308a`, before any recovery change. The other four are latency budgets
(`dead_code`, `env_collapse`, `except_extract`, `type_strip`, 270 to 410 ms against 200 ms) that
pass locally both at `87c6308a` and at the tip; a slow CI runner is the likely cause, not proven.
All five are still open.

## Not on `origin/dev`

| Item | Where | State | Next |
|---|---|---|---|
| Constrained-decode route | `constrain-seam` worktree, uncommitted | proposal, not reviewed by the decide-path owner | decide |
| Incremental tool injection seam | `layer-incremental-tools-add073` worktree, uncommitted | held patches | decide |
| OpenRouter, Hugging Face, TGI mounts and pricing | `wt/provider-coverage` (2026-12-15) | no matching module on dev | rebuild on current gateway |
| `cheaper report` and `cheaper estimate` | `wt/report-insights`, `wt/terminal-report` | no such command on dev (`reports` exists, not compared) | rebuild or drop |
| Harness detection and one compaction threshold | `wt/harness-coverage` | parts may exist under `compact`; not compared | compare |
| Local use without a token | `wt/dashboard-proof` | not verified on dev | verify |
| Desktop tray and paid-tier branches | cheaper-desktop `wt/tray-savings` (3), `fix/desktop-paid-tier` (12 ahead) | content not compared | compare |
| Rubric and router agreement test | `wt/plugin-followups` | conflicts in the plugin manifest and rubric | port if still true |
| `cheaper desktop` command (launcher and test, no duplicate app) | `wt/desktop-app` | conflicts only in CHANGELOG; absent on dev | port and verify against cheaper-desktop |

`docs/strategy/2026-12-15-token-savings-backlog.md` (from `wt/savings-audit`) is carried over as a dated
audit; its status column describes 2026-12-15.

## Other ahead branches (`git cherry origin/dev`)

| Branch | Verdict |
|---|---|
| `sc-rebased` | all 4 patches are on dev |
| `backup-pop-prerebase-rewritten` | 2 of 3 on dev; one doc wording commit is not |
| `wt/router-v2-qwen` | superseded by PR #8 (`444af53`) |
| `wt/fix-sync-prices-utf8`, `wt/fix-store-test`, `ci/sigterm-diagnostic` | landed by another route (`295039e`, `4536c04`, PR #18) |
| `claude/layer-stop-extend-92e33f` | one board-row commit only |
| `wt/analytics-v1`, `wt/analytics-basis-header-proposal` | proposals, not adopted |
| `claude/tool-diet-c7d619` | the tool diet landed as `8f62a4e1`; this branch's 9 commits were not compared line by line |
| local `main` | one 2026-09-09 commit, not examined |
| `success-bias-patch` (uncommitted) | the seam landed as `6759b51b`, but 9 of its 11 `router.py` lines differ: decide-path owner's call |

## Not to land

- `wt/gateway-optimizer`, `wt/gw-safeguards`: owner decided "reuse as source" (board decision log).
- `harness-thrift` uncommitted files: dev ships plugin 0.5.0, newer than its 0.4.0.

## Waiting on the owner

- Optional email account on Cloudflare: earlier answers, seen only in screenshots, conflict.
  No hosted write and no `wrangler` download until confirmed.

## Backups

Single-copy work is bundled (local-only commits of all three repos) and patched (four dirty
worktrees) under `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/_snapshots-2026-12-22/`.
Nothing was pushed to the public remotes for backup.

## Outcome of the ports (2026-12-22)

| Old branch | Result |
|---|---|
| `wt/report-insights`, `wt/terminal-report` | landed: `cheaper report` and `cheaper estimate` |
| `wt/provider-coverage` | landed |
| `wt/harness-coverage` | landed: what `dev` lacked |
| `wt/dashboard-proof` | landed: local use needs no token. Not ported: its clean-install acceptance run |
| `wt/desktop-app` | landed: `cheaper desktop`; dropped: its `desktop/` app (cheaper-desktop owns it) and the `--open` flag |
| `wt/plugin-followups` | landed: rubric test; the rubric rewrite broke anchored rows, fixed the same day |

Not verified: a real desktop app build, a clean-install run, real Claude traffic through the gateway.
