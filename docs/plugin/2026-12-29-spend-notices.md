# Spend notices and the plan gate (plugin 0.5.11)

Spec: [specs/011-spend-notices/spec.md](../../specs/011-spend-notices/spec.md). Code:
`cli/assets/plugin/hooks/thrift.js`, the four rows and `CLIENT_SIDE` in `cli/assets/gateway/app/features.py`.

## Why

Each repo-wide search and whole-file read stays in the context and is sent again on every later turn, and nothing told
the person at the time. A plan that misses success criteria or tasks costs a second round of work.

## The four switches, all off by default

| Switch | Environment | What happens at your next prompt |
|---|---|---|
| `recon_notice` | `CHEAPER_RECON_NOTICE` | one line when the last turn ran 6 or more repo-wide searches |
| `full_read_notice` | `CHEAPER_FULL_READ_NOTICE` | one line when it read a file of about 10,000 tokens or more whole |
| `parallel_sessions_notice` | `CHEAPER_PARALLEL_NOTICE` | one line when 3 or more other sessions wrote to their transcript in 5 minutes |
| `plan_gate` | `CHEAPER_PLAN_GATE` | on speckit-analyze or speckit-implement, the model gets the plan score |

Set them in the gateway's Features tab (the desktop window and web console show the same list); the stored choice
beats the environment. They are plugin-side: no request passes through them, so they are left out of attribution,
conformance and every savings profile. `CHEAPER_LAYERS_DISABLE` does not apply. Thresholds and their variables:
`cli/assets/plugin/README.md`. The score: [docs/quality/plan-score.md](../quality/plan-score.md).

## Rules they follow

Spec 007 FR-019 (no default text asks a model for less; the gate text is recorded in
`docs/quality/text-for-the-model.md`), constitution principles III (no saving claimed) and VII (no path, command or
prompt stored). Notices never block and go only to you (`systemMessage`).

## Tests

`cli/test/spend_notices.test.js`, `cli/test/plan_gate.test.js`, `cli/test/plan_score.test.js`,
`cli/test/loss_policy_text.test.js`, `cli/assets/gateway/tests/test_spend_notice_features.py`. The registry rows also
change the profile payload fixture and its totals.

## Results (2026-12-29, on fmp-2022-1)

- Node, 17 files: 402 of 403 passed. Red: `thrift_hooks.test.js` "no network, process or write-outside code is imported
  by the hook script". The gate starts `cheaper plan-score` (plan step 7), so the hook now requires `child_process`,
  while SC-001 says that file passes unedited. Open: the spec owner decides.
- Gateway, 8 files: 487 passed and 2 failed, both mistakes in the new test file; after the fix, it and the release gate
  passed (16 of 16).
- Planted faults, each red: each notice (switch or threshold, own session), the gate's switch check, scorer parts A to
  E, the C and D weights, and `plan_gate` on by default.

## Not verified

- The inner fields of a live Read or search line in a transcript, taken from the Messages API shape.
- That `systemMessage` never reaches the model.
- Live behaviour in an installed plugin, the switch in all three UIs, and the added time per prompt: T007, not done.

## Live check (2026-12-29, at `5c0a2604`)

A sandbox gateway from this code, with its own HOME and token.

- Dashboard Features tab and the web admin page (`cheaper-web` `origin/dev`) both list the four switches. Neither app
  needed a code change. All four were switched on from the dashboard and read back from the features file.
- The hook run on a real Claude Code transcript named the two whole-file reads of that turn. It also showed the
  parallel-session line. It missed a `cd <repo> && find` search, fixed in 0.5.11; rerun on the same turn, the search line appeared.
- The plan gate ran from a copy of the plugin folder alone and reported a score. It needs a `cheaper` CLI that has
  `plan-score`; with an older one it should stay silent (not tried).
- The dashboard's count line leaves out the five plugin-side features (the API lists 356, the line says 351; that cause is inferred from the arithmetic).
- The desktop app was not run in Electron.
- Not checked: whether a `systemMessage` ever reaches the model, the plan gate inside a live Claude Code session, the
  hook's added time (SC-006), and narrow or dark layouts of the new rows.

## Follow-ups (2026-12-29, later the same day)

This section replaces two lines above: the `thrift_hooks.test.js` pin is no longer open (the spec 011 handoff records
94 of 94 at `5c0a2604`), and the plan gate and added time are no longer unchecked.

**Plan gate in a live Claude Code session: done, against a stand-in API.** Claude Code 2.1.346, `claude -p
/speckit-analyze --plugin-dir <worktree>/cli/assets/plugin`, HOME, features store and hook state in scratch folders, a
copy of `specs/011-spend-notices` as the feature, `CHEAPER_BIN` pinned to the worktree CLI, and a local server in place
of the provider (no model ran).

- Gate on: the session showed "Cheaper: Plan score 1.00 for 011-spend-notices (minimum 0.80), 0 findings, given to the
  model." and the one request body held `[Cheaper plan score]`.
- Gate off (control): no hook output and no score text in the request.
- The user-only line was not in the request body, so in this run `systemMessage` did not reach the model.
- Not covered: a real model, an interactive window, the installed plugin copy, a plan with findings.

**Added time (SC-006): met on this Mac.** The hook run as its own process, 20 runs per case, a 1,049,580 byte turn
with 139 tool calls, the real `~/.claude/projects` (590 folders, 2,738 transcripts), load average 17 to 20. Median of
the per-run difference against all switches off, over three repeats:

| Case | Added, median | Limit |
|---|---|---|
| three notices on | 38 to 40 ms | 100 ms |
| plan gate on, typed `/speckit-analyze` | 35 to 52 ms | none set |

A first pass of the same script gave medians of 124 ms (off), 176 ms (three notices) and 148 ms (gate).

**Independent review: one pass, high effort** (Claude Opus, at `165b68f0`;
[checklist](../../specs/011-spend-notices/reviews/high-review-checklist.md)). No privacy leak or hook crash found.
Fixed in plugin 0.5.13:

- The plan gate, in a worktree without `.specify/feature.json`, scored the checkout above it. It now stops at the
  nearest `.specify` folder (FR-014 updated).
- After a compaction the search and read notices reported text that had just been dropped. The turn now starts again
  at the transcript's `compact_boundary` line.
- `plan-score` dropped the rest of a file after a line that started with a one-line triple-backtick span, lost a task's
  text after a blank line, and counted a sub-heading naming its story as a new story.
- Heredoc bodies, `rg --version` or `--help`, and `rg` reading a redirected file no longer count as repo searches.
- Two tests that could not fail for their claim were tightened or added to.

Not changed: after `/clear` under the same session id a turn could be reported twice; no case of Claude Code keeping
the id was observed.

The `compact_boundary` line was checked: Claude Code 2.1.346, `/compact` in a stand-in API session, wrote
`{"type":"system","subtype":"compact_boundary","isSidechain":false}`. An automatic compaction was not triggered.

Tests after the fixes, on a remote machine at `e9a0812b`: `spend_notices`, `plan_gate`, `plan_score`,
`loss_policy_text`, `thrift_hooks` and `inject_tagline`: 113 passed, 0 failed, 0 skipped.

**A `cheaper` CLI without `plan-score` (FR-015): covered.** `plan_gate.test.js` runs a stand-in CLI that answers
"Unknown command" (`FAKE_MODE` `old`): the model gets nothing, and the person gets the line that says how to score
by hand. "Silent" means silent to the model; FR-015 asks for that line.

**Linux CI for spec 011: green.** Run `52603720170` at `029c2a8d` passed every step: CLI tests and parity gates,
gateway pytest and Playwright.

**Desktop app in Electron: not done; no screenshot.** The app at `cheaper-desktop` `origin/dev` was exported to a
scratch folder and run once under heavy-run with a stand-in wrapper (the `cheaper://` and login-item registrations
blocked), a sandbox HOME and gateway on port 8931, and Electron 45.0.0 from the local cache (the app pins `^45.8.2`;
the cached `45.8.2` copy under General-Cache has no binary). It loaded the dashboard, then the capture script found
none of the four switch names and `capturePage` failed with `UnknownVizError`. A second run with a corrected script
was refused by heavy-run (another run held this Mac) and was not retried. Whether the four switches show in the desktop
window is unverified; the dashboard it loads listed them in the earlier live check.

**After the fixes.** Linux run `52607562321` at `c38ff1d5`, which contains them, passed every step: Node 2,026 tests
with 0 failed and 1 skipped, gateway pytest 15,929 passed, 2 skipped and 6 xfailed, Playwright 1,094 passed and 52
skipped. Against the code before the fixes, the four new tests of the fixed behaviour fail (43 passed, 4 failed).
The live plan gate and the added-time figures above were taken before plugin 0.5.13 and were not rerun.
