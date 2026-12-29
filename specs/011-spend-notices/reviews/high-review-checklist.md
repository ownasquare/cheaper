# Spec 011 review checklist: high pass

Model: Claude Opus 5.6. Effort: high (as briefed). Independent, read-only on source and tests.
Reviewed: `git diff 545e103a 029c2a8d`, findings confirmed at HEAD `165b68f0`. Written before any code was read.
Probed = run with `node` against the real modules in a temp folder, no test suite was run.

- [x] 1. spec.md: requirements, privacy promise, acceptance criteria
  - F4 below contradicts "the one known way to count too many" (Edge cases).
- [x] 2. plan.md: no separate finding
- [x] 3. tasks.md: T007 is unticked, so live behaviour, the three UIs and SC-006 are open by its own account
- [x] 4. constitution.md change: matches the text in plan.md
- [x] 5. thrift.js: spec 011 hunks (triggers, thresholds, text)
  - **F2 (medium, probed with a made-up compact line)** `thrift.js:368` and `:391`, state in `onSessionStart` `:735`. After `/compact`, the next prompt still scans
    the turn before it and says "later turns send that text again", which compaction has just made untrue (FR-004).
    `onSessionStart` with source `compact` does not move the offset or mark the turn.
    An automatic compaction inside the turn has the same effect. Whether a typed `/compact` also fires UserPromptSubmit is unverified.
  - **F4 (low, probed)** `thrift.js:237` and `:333`. Heredoc bodies are read as commands: `cat > run.sh <<'EOF'`, `rg foo`, `EOF` counts as a
    repo-wide search. So do `rg --version`, `rg --help`, `rg --type-list`, `find --help` and `rg foo < file`. FR-006 says "in doubt it is not counted".
  - **F7 (low, probed; whether it occurs is unverified)** `thrift.js:739`. `/clear` under the same session id sets the offset to 0 but keeps
    `prompts`, so a turn already reported is reported again (FR-005). Only matters if a harness keeps the id and transcript.
- [x] 6. thrift.js: state storage and privacy: no path, command or prompt text found in state or in text for the model
- [x] 7. thrift.js: crash and speed: no crash path found. An 8 MB turn (the read limit) took 381 ms once. SC-006 was not measured.
- [x] 8. thrift.js: interplay with spec 012 at HEAD: no finding
- [x] 9. plan_score.js: parser and scoring
  - **F3 (medium, probed)** `plan_score.js:45`. A line that starts with an inline ```` ```x``` ```` span opens a fence that never closes, so the rest of the
    file is dropped. A complete plan fell from 1.00 to 0.35; in plan.md it hid an open `[NEEDS CLARIFICATION` marker and still scored 1.00.
    CommonMark does not allow a backtick in the info string of a backtick fence.
  - **F6 (low, probed)** `plan_score.js:84`. A task's text ends at a blank line, and a removed indented fence or comment becomes a blank line. A `Test:`
    line after it is lost and `task_no_test` is reported.
  - **F8 (low, probed)** `plan_score.js:185`. Any level 2 to 4 heading that mentions `US1` is a new story: `#### US1 acceptance` inside User Story 1
    gives a false `story_without_scenario US1`.
- [x] 10. cheaper.js: command wiring: no finding
- [x] 11. features.py: rows, defaults, profiles: no finding in the four rows; the hook's on/off rule matches `effective_env` and `_state_of` for them (read)
- [x] 12. tests (can each fail?)
  - **F5 (low, probed)** `cli/test/loss_policy_text.test.js:104`. The "a default install does not send it" half cannot fail: the temp home has no
    `.specify/feature.json`, so with the gate on the output is "Could not score the plan; ...", which holds neither string the test looks for.
    Run with `CHEAPER_PLAN_GATE=on`, the assertion still held. `plan_gate.test.js:76` does catch a gate that is on by default.
  - **F9 (low, by reading)** `spend_notices.test.js:159` expects silence and `:291` adds one Bash call to 20 Greps, so no test goes red if
    `isRepoWide` stops counting Bash calls. `bashSearchesRepo` itself is tested directly.
  - No test covers a nested worktree (F1), a compaction between turns (F2) or a heredoc (F4).
- [x] 13. docs, README, manifest agree with the code
  - `docs/plugin/2026-12-29-spend-notices.md` and the `proof` text in `features.py` state that notices do not reach the model; the same doc lists that as not verified.
- [x] Plan gate directory lookup (FR-014)
  - **F1 (high, probed)** `thrift.js:438`. The code follows FR-014 as written, so the spec needs the fix too. The lookup is for the nearest `.specify/feature.json`, not the nearest `.specify`. In a worktree inside the repo
    (`<repo>/.claude/worktrees/w`) `feature.json` is absent because git ignores it, so the gate climbs into the main checkout and scores that copy.
    Probe: the worktree's plan scored 1.00, the gate gave the model 0.76 and 4 findings from the main checkout, under the same directory name, and
    asked it to fix them. Spec Kit's own `find_specify_root` stops at the nearest `.specify`. The spec expects "a fresh worktree has none",
    and its safeguard (naming the directory) does not help because both copies have the same base name.

Not checked: test suites, a live Claude Code session, the desktop and web screens, SC-006, `systemMessage` reaching the model, Windows.
