# Feature Specification: Spend notices and the plan score

**Feature directory**: `specs/011-spend-notices` | **Created**: 2026-12-29 | **Branch**: `wt/spec011-spend-notices` | **Status**: Draft, no review pass run yet
**Code read at**: cheaper-app `545e103a`, cheaper-desktop `d35e843`, cheaper-web `f681a02` (each `origin/dev`, 2026-12-29)

**Input**, the owner, 2026-12-29, about a pasted note: "See what you can extract from the below that can be added as net new features for Cheaper, each with its own feature toggle in the app UI (desktop and web) and full testing." The note: constrain prompts that trigger full-repo reconnaissance; disable unused tool groups; avoid long-running parallel sessions; force summarization or selective reads; "Cost is driven by context size x agent turns"; Uncle Bob rules; and a Spec Kit rating and coverage script (missing success criteria, traceability) in the constitution, ".80 on a 0 to 1 scale", with anything found added to the updates after speckit-analyze.

## The brief

- **Who**: Cheaper users running Claude Code with the plugin; `plan-score` also serves anyone using Spec Kit. The owner decides; the coordinator reviews.
- **What**: three notices shown to the person, and a plan score. Four switches, all off by default.
- **When**: notices at the next prompt, about the turn just finished. The gate when a typed prompt runs speckit-analyze or speckit-implement. Order: US4, then US1 and US2, US3, US5.
- **Where**: `cli/assets/plugin/hooks/thrift.js`, `cli/src/plan_score.js` (new), `cli/bin/cheaper.js`, `cli/assets/gateway/app/features.py`, `.specify/memory/constitution.md`. Runs on the user's machine; no service, no deploy.
- **How**: [plan.md](plan.md).
- **Why**: each large search or whole-file read stays in the context and is sent again on every later turn, and nothing tells the person at the time. A plan that misses success criteria or tasks costs a second round of work.

## Current state (read, not assumed)

- `thrift.js` reads only new transcript bytes at each prompt (`scanTranscript`) and takes usage numbers only. `recentTranscripts` lists sessions by file time, but stops at a byte limit.
- `advisorOn()` knows one switch, which is on by default. `features.CLIENT_SIDE` holds features that act in the plugin and not in the gateway.
- The Claude Code hooks page (read 2026-12-29) says UserPromptSubmit fires for a typed command such as `/speckit-analyze`, with `prompt` as typed; in VS Code it can start with a file path.
- The desktop window loads the gateway's own dashboard, and cheaper-web `web/js/admin-features.js` prints the list the gateway sends. Neither names a feature, so neither needs a code change.
- `unverified`: the inner fields of a live Read or search line (`cli/src/stop_trippin.js` and its test already meet `tool_use` and `tool_result` blocks in transcripts; the fields inside are taken from the Messages API), and that a `systemMessage` never reaches the model (the repo says so in `docs/plugin/2026-12-15-token-thrift.md`; the hooks page only says "shown to the user"). T007 checks the first.

## Not built, and why

- **Unused tool groups**: already `tool_diet`, `tool_subset` and the daily unused-server notice.
- **Long sessions, context x turns**: already the compact notice, `idle_thread_advisor` and the session caps.
- **Summaries instead of full loads**: already `incremental_inject`, `diff_context`, `ast_diff`, `resize` and `trim`. Only the notice about whole-file reads is new.
- **Uncle Bob rules**: the note gives no rule text, and Robert Martin's tools (crapper, dryer, mutator) are known here only secondhand. Needs the owner to supply the rules.

## User stories and acceptance criteria

### US1 (P1) I hear about repo-wide searching
1. **Given** `recon_notice` is on and the last turn ran 6 repo-wide searches, **When** I send the next prompt, **Then** I see one line with the count and the estimated tokens they added, and the prompt goes through.
2. **Given** 5 such searches, or 20 searches inside a named folder, **When** I send a prompt, **Then** I see nothing.

### US2 (P1) I hear about large whole-file reads
1. **Given** `full_read_notice` is on and the last turn read a file of about 12k tokens with no offset, limit or pages, **When** I send the next prompt, **Then** I see the file's base name, its estimated size and what a partial read would miss.
2. **Given** the same file read with a limit, **When** I send a prompt, **Then** I see nothing.

### US3 (P2) I hear when several sessions are active
1. **Given** `parallel_sessions_notice` is on and 3 other sessions wrote to their transcript in the last 5 minutes, **When** I send a prompt, **Then** I see the count once, and not again until it has dropped below 3 and risen.

### US4 (P1) I can score a plan
1. **Given** any feature directory and every switch off, **When** I run `cheaper plan-score <dir>`, **Then** I get a score from 0 to 1, five parts and every finding, and exit code 1 if it is below 0.80.

### US5 (P2) The model gets the findings when it analyses or implements
1. **Given** `plan_gate` is on, **When** I type `/speckit-analyze`, **Then** the model gets the score and findings, I see one line, and nothing is blocked.
2. **Given** `plan_gate` is off, **When** I type it, **Then** the hook starts no process and adds nothing.

## Requirements

**Switches**
- **FR-001** The registry MUST have four features `recon_notice`, `full_read_notice`, `parallel_sessions_notice`, `plan_gate`: states `off` and `on`, default `off`, `live` and `wired`, in `CLIENT_SIDE`, group "Observation". Environment names: `CHEAPER_RECON_NOTICE`, `CHEAPER_FULL_READ_NOTICE`, `CHEAPER_PARALLEL_NOTICE`, `CHEAPER_PLAN_GATE`. No savings profile may switch one on.
- **FR-002** The hook MUST decide as `features.py` does: the stored choice, then the environment (`1`, `true`, `yes`, `on`), then off. A missing or unreadable store leaves only the environment. The four switches together read the store once per prompt, and a change works at the next prompt. As for the other plain on/off features, `CHEAPER_LAYERS_DISABLE` does not apply.
- **FR-003** With a switch off, that feature MUST give no output, parse no extra transcript line, list no directory and start no process.

**Notices**
- **FR-004** Each notice MUST go only into `systemMessage`, never block, claim no saving, say sizes are estimates (`~`, characters / 3.5) and say what the cheaper habit loses.
- **FR-005** Searches and reads MUST be counted only in the transcript bytes added since the previous prompt, in the same pass as `scanTranscript`. The first prompt the hook sees in a session only sets the starting point. A turn already scanned on resume gives no notice. Subagent lines (`isSidechain`) are not counted.
- **FR-006** A repo-wide search is one of the cases below, and at least 6 in a turn give the notice (`CHEAPER_RECON_SEARCHES`). One tool call counts once. In doubt it is not counted.
  - Grep without `glob` or `type`, or Glob whose pattern starts with `**`, where `path` is absent or is the session's folder or a parent of it.
  - Bash whose command holds `rg`, `git grep`, `grep` with `-r` or `-R`, `find` or `ls -R`, with no path or only `.`, `/`, `~`, the session's folder or a parent. Not counted: a part after a pipe, a call that first runs `cd` to anything but the session's folder or a parent, unbalanced quotes, `rg -g`, `rg -t`, `grep --include`, and `find` with `-maxdepth 1`.
- **FR-007** A whole-file read is a Read call with no `offset`, `limit` or `pages` whose result is text and not an error. One of at least 10,000 estimated tokens (`CHEAPER_FULL_READ_TOKENS`) gives the notice: how many there were, the total, and the base name of the largest.
- **FR-008** An active session is a transcript other than this one, directly in a project folder, changed in the last 5 minutes (`CHEAPER_PARALLEL_MINUTES`). At least 3 (`CHEAPER_PARALLEL_SESSIONS`) give the notice once per crossing. Only file names and times are read. The text says "wrote to their transcript", not "are running".
- **FR-009** The three thresholds are `proposed`: nobody has calibrated them. Reasons: 6 and 3 are judgement; 10,000 is under half of the 25,000 tokens that Claude Code's Read tool says it returns at most by default; 5 minutes is the short prompt-cache lifetime. A threshold of 0 disables its notice. A failure of any kind gives no notice and leaves the rest of the hook's output as it was.
- **FR-010** State MUST hold no path, file name, command or prompt text. The only new key is a true/false for FR-008, and `/clear` resets it.

**Plan score**
- **FR-011** `cheaper plan-score <feature-dir> [--min 0.80] [--json]` MUST work with the switch off, write nothing, use no network, and give the same answer for the same files. Exit 0 if it passes (at or above the minimum and all three files exist), 1 if not, 2 for a wrong argument or a directory with none of the three files.
- **FR-012** The score is `0.25 A + 0.25 B + 0.15 C + 0.25 D + 0.10 E`, rounded **down** to two decimals, by the grammar in "Scoring rules". The weights are `proposed`; 0.80 is the owner's number.
- **FR-013** Every point lost MUST have a finding with a code, an id, a file and a line. JSON output has `schema: "cheaper.plan_score/1"`, `score`, `min`, `pass`, `components`, `counts`, `findings`. Findings hold ids and fixed wording, never text from the documents.
- **FR-014** With `plan_gate` on, a prompt with a line starting `/speckit-analyze`, `/speckit-implement` or the same with a dot (a `name:` prefix is allowed) MUST run the scorer on the directory from `SPECIFY_FEATURE_DIRECTORY`, else `.specify/feature.json` of the nearest folder, from the session's upwards, that has a `.specify` folder. A project without that file is not scored from one above it. The minimum is `CHEAPER_PLAN_MIN`, else 0.80 (also when that is not a number from 0 to 1).
- **FR-015** The gate MUST add at most 3,000 characters and 25 findings to the model's context, name the directory it scored, ask for each finding to be fixed in the spec, plan or tasks after the analysis or listed with a reason, and show the person one line. If the directory, the command or valid JSON is missing within 4 seconds, the model gets nothing and the person is told how to run it by hand.
- **FR-016** That text for the model MUST pass `asks_for_less.json` and be recorded in `docs/quality/text-for-the-model.md` (spec 007 FR-019).
- **FR-017** The constitution MUST gain principle IX in version 1.1.0. It binds new work; specs 001 to 010 are not rescored, and no hook or CI step blocks on the score.

## Scoring rules

Fenced code and HTML comments are removed first (line numbers stay). Ids are compared by number and may be bold (`**T001**`). An item is its line plus the indented lines below it. A file path is a word with `/` between name characters, or a name ending in js, mjs, cjs, ts, tsx, jsx, py, md, json, html, css, sh, yml, yaml, toml, go, rs, swift or sql.

| Part | Value | Counted as |
|---|---|---|
| A success criteria | measurable / all; 0 if none | `- **SC-001** ...` in spec.md; measurable = a digit or a code span remains once ids are removed |
| B traceability | covered / all; 0 if none | `- **FR-001** ...` in spec.md; covered = its id, or a range `FR-001 to FR-004`, is in a task, or in a table cell of tasks.md whose next cell names an existing task |
| C acceptance scenarios | stories with one / all stories | headings `User Story 1`, `Story 1` or `US1`, levels 2 to 4; a scenario is Given, When, Then in that order. No story headings: 1 if spec.md has a scenario, else 0 |
| D files and tests | average over tasks; 0 if none | `- [ ] T001 ...`; half for a file path, half for a test path (`test/`, `tests/`, `.test.`, `.spec.`, `test_`, `_test.`) or `Test: N/A (reason)` |
| E nothing open | 1 or 0 | 0 if a file is missing or a `[NEEDS CLARIFICATION` marker stands outside a code span |

So a plan with no success criteria, no traceability, or no files and tests cannot pass (0.75 at most). A missing file never passes. A plan that lacks only scenarios (0.85) or has only an open marker (0.90) can, and the finding is still listed. It checks that things are written down, not that they are right.

## Edge cases

- A search and a read in one turn give two sentences in one message, beside today's notices. A backlog over 8 MB is read from its tail, so counts can be too low.
- Not seen: a model that starts speckit-analyze by itself, a request in plain words, or a command that VS Code puts after a file path on the same line. An installed CLI without `plan-score` counts as "command missing" (FR-015).
- `.specify/feature.json` is ignored by git, so a fresh worktree has none, and an old one can point at another feature: hence the directory name in both messages. Whether the hook process sees `SPECIFY_FEATURE_DIRECTORY` depends on how the session was started (`unverified`).
- A `cd` in an earlier Bash call can make a later search look repo-wide (FR-006): the one known way to count too many.
- Seen on this Mac on 2026-12-29: 15 sessions active in 5 minutes. Listing 2,724 session files took 36 ms.

## Success criteria

- **SC-001** With all four switches off, 100% of the cases in `cli/test/thrift_hooks.test.js` pass (one edit: the import pin now allows `child_process` for the plan gate's scorer and nothing else), a turn far over every threshold gives no output, and the new code starts 0 processes.
- **SC-002** Each notice appears at its threshold and not at one less: 6 and 5 searches, 10,000 and 9,999 estimated tokens, 3 and 2 other sessions.
- **SC-003** The scorer gives the hand-computed 1.00, 0.76 and 0.00 on three fixture directories, and at least 0.80 for this directory.
- **SC-004** At least one planted fault per feature (switch check removed, threshold moved, one weight changed) turns a named test red: 4 of 4.
- **SC-005** All 4 rows show an Off/On switch in the gateway dashboard, the desktop window and the web console, seen in screenshots, and a change there shows in the next hook run.
- **SC-006** Switched on, the three notices add at most 100 ms (median of 20 runs) to one prompt with a 1 MB turn on the owner's Mac.

## Definition of done

All tasks ticked with their test results; plugin 0.5.10 installed and read back; docs and CHANGELOG written; everything on `origin/dev`; the report names what stayed `unverified`. Not included: npm publish, website deploy, switching anything on by default.
