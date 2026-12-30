# Handoff: spec 014 rule compaction (2026-12-30)

A lead, not proof. Check each claim against `origin/dev` before acting.

## Who, what, when, how, why

- Who: the next Claude session on this Mac picks up; the owner decides the open points.
- What: finish and prove spec 014.
- When: now for items 1, 2 and the builds; SC-005 when a login can make the calls.
- How: the Spec Kit tasks, through implementer subagents, land first then test.
- Why: always-loaded rules cost tokens in every new chat.

## Acceptance criteria and definition of done

Acceptance: SC-001 to SC-011 in `spec.md`. Done: every task ticked with evidence, the unbuilt tasks
built, SC-005 to SC-007 measured or reported as unmeasured, captures opened and recorded, board row
updated, worktree removed.

## Goal and standing rules

The owner asked for a switch, on by default, that shortens every always-loaded rule, `CLAUDE.md`
and `AGENTS.md` with nothing lost (target about a third), and that keeps doing so when rule files
are added or changed.

- Merge to `origin/dev` immediately after implementation; do not wait for tests (owner, 2026-12-30).
- Tests and probes use temporary homes only; never install against the real config folder.
- This repo is public: no real rule text, account detail or spend figure in it.
- Heavy runs go through heavy-run. Python tests on the second machine need `/usr/local/bin/python3`.

## Where it is

Spec: `specs/014-rule-compaction/`. Branch `rule-compaction`; external sparse worktree
`worktrees/ownasquare/cheaper-app/rule-compaction` on General-Cache (remove it when the work ends;
everything in it is on `origin/dev`). Nothing is released or installed.

## Done, with evidence

| Task | What | Evidence |
|---|---|---|
| T001 to T007, T013 | ledger, guard, report, install/restore, judging, uninstall, build and watch, hook | 526/526 in 30 files at `4a26ba17` |
| T009 | real `claude` program, stand-in model; two defects fixed (`dfb995d3`) | 326/326 rule tests, uninstall 5/5 at `79b641ea` |
| T008 | switch `rule_compact`, on by default (`a2453be8`, fixture `8c63a370`, version fix `a90f06c6`) | at `a90f06c6`: Python 142 passed, conformance 343 passed, version test 30/30 |
| T008 planted faults | A exception entry removed, B kill switch removed from the guard, C from `_state_of` | each turned its named test red, then restored; checkout clean |

T008 changed order: it was to follow T011 and SC-005 to SC-007, which have no result.
Only T009 is ticked in `tasks.md`. Tick the others only after checking each done condition.

## Still to run or verify

1. **T008 Features tab captures, light and dark.** The agent was taking them on a sandbox gateway
   when it was stopped for usage. Treat as not done; redo, open the images and record their paths.
2. **T008 record:** write the results above into `tasks.md` and the plugin docs; tick only when its done
   condition holds.
3. **SC-005** (real ratio, losses the real reviewer finds, planted losses caught). Refused by a usage limit,
   unmeasured (2026-12-30). Steps are in `docs/plugin/2026-12-29-rule-compaction-continuation.md`.
4. **SC-006, SC-007 / T011** need the owner to log in to a throwaway config folder.
5. Desktop app window, Cowork, Linux: unverified.
6. The early T008 runs showed failures in the new test file before stalling. The same file passed
   later; the cause of the first failures is unknown.

## Still to build

- Update 2026-12-30: **T014** and **T015** are ticked in `tasks.md`; **T010** is built as report only (project and
  folder files are not swapped until the gate in `rule_compact.js` is opened).
- Max review findings still open are listed at the end of `spec.md`.
- Ticks still missing in `tasks.md` need a recorded run at each done condition.
- **T012:** the owner's own set and its ledger, in the private config repo only.
- Later review passes (max, Fable, Warrior if worth it) and the final screenshot review.
- Alignment board row for spec 014.

## Known open points in the code or spec

- Hook size floor counts files the CLI refuses (an `@` import, over 256 KB, a link): those users get
  the notice, nothing is built, and a check starts hourly.
- Notices do not mention other harnesses' files (FR-020).
- Model calls inherit the user's environment, including any API key (FR-027 says existing login only).
- Guard does not read managed, parent-folder or main-checkout exclusions, or brace patterns.
- The plugin hook picks the `cheaper` beside `node`, which may be an older global copy.
- The CLI installer has no time limit; `claude plugin install` was seen to hang after succeeding.
- Spec wording to fix: FR-025 prune is per file; planted-file key name is guessable; no minimum
  quote length; a reject-all reviewer still passes the planted test; `not_loaded` put-back untested;
  FR-001 on an unreadable store; scoped uninstall behaviour is not in the spec.
- eslint was not installed in this checkout.

## Owner decisions still open

- First automatic run: a notice a day ahead then it edits settings and spends tokens (built), or one
  yes per machine.
- Whether default-on for everyone waits for real-model and real-traffic evidence.
- The heavy-run rule both ranks machines by spare capacity and always prefers a remote.

## Outside this repo

The review of the owner's own compacted rules is finished and recorded in the private config repo
(`docs/governance/2026-12-29-compact-rules.md`, commit `33c3211`).

## Background work at handoff

The one running agent (T008) was stopped. No other sub-thread or session was started by this one.
A sandbox gateway it used on local port 8765 may still be listening; check its working folder is
under a temporary folder before stopping it.

## First steps for the next session

1. `git fetch origin`, work from `origin/dev`, read this file and the board.
2. Finish item 1 and 2 under "Still to run".
3. Run SC-005 when a login can make the calls.
4. Then T014, T010, T015 and the review passes.
