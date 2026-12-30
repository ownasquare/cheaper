# High review checklist: spec 016, script runs on the cheapest model

- Pass: review chain step 2 (high effort), independent of the author
- Model: Claude Opus 5.6 (`spec-author`), effort high
- Reviewed commit: `224eec41` (spec set), source read after merging `origin/dev` at `789c2a48`, again at `e823240b`
- Date: 2026-12-30
- Resume rule: start at the first unticked line; redo a ticked one only if that item changed.

Severity: S1 = would ship broken or unsafe; S2 = would mislead the builder or leave a promise untested; S3 = wording.

## The spec set

- [x] A1 `spec.md`: every required section present; requirements testable; no private data
  - Sections present, requirements testable, no private data. Fixed: FR-007 did not say what a blank variable, an unknown word or a wrong type means (S1, B3); FR-008 lost the withdrawal on a resume (S2, C3); FR-010 had no rule for a plain install after the plugin (S1, C4); FR-012 named one of three new files (S2, B2); FR-015 asked for words that the scan forbids (S2, B5); the npm status pointed "below" at nothing (S3). New: FR-008a, two scenarios, five edge cases, three risks.
- [x] A2 `research.md`: each claim against its source
  - Prices equal the catalog (B4). Fixed: a subagent may start agents by default, the text implied it cannot (S3); added what loads in spite of `omitClaudeMd`, background start and the five start sources (S2). Not repeated: the live figures of section 6 (npm login, CI colours) and the calculated tables 1 to 3 beyond their inputs.
- [x] A3 `plan.md`: files, contracts, rollback
  - Fixed: "no new code path" for removal was true for the settings entries only, not for files (S2); `~/.claude/agents` ignored `CLAUDE_CONFIG_DIR` (S3); `startPolicy()` would have given the text twice when no start was seen (S1); constitution rows IV and V were incomplete (S3).
- [x] A4 `tasks.md`: files, tests, done conditions, one writer per file, landing order
  - Every named file and folder that is not marked new exists (listed from git). No two parallel tasks write one file. Fixed: T002 missed two tests that pin the start text (S2, B5); T004 and T005 landed after T001 to T003, which left `dev` with an install that calls itself broken and an instruction with no visible switch; all five now land in one push (S2, B2); the checks named under D4.
- [x] A5 `analyze.md` and `checklists/requirements.md`: statements still true
  - Counts and landing order brought up to date; the statement that no independent review ran is replaced. The plan score is still 0.98, with the same single finding.

## Source claims

- [x] B1 `cli/assets/plugin/` hooks, including `thrift.js`, and `hooks.json`
  - `thrift.js` and `hooks.json` read in full. True: how `rule_guard` is loaded, `handoverTold`, exit 0. Missing in the plan, now there: `writeJson` hides a failed write; a missing session id becomes the shared name `unknown`; an error in `handle` cuts the output down to the policy; `onUserPrompt` calls `startPolicy()` too.
- [x] B2 `cli/src/install.js`, `paths.js`, `uninstall.js`, `freshness.js`
  - Read in full. True: a plain install wires `cat router-policy.md` and no plugin. Found: a plain install after the plugin adds the standalone parts again (S1); `uninstallHook` would answer "(not present)" and leave the new files (S2); `agentsItem` calls three of four agents `broken` while `AGENT_FILES` is a fixed list, hence the shared push (S2); three rows are needed in `stores.json` (S2); "three tiered" texts (S3).
- [x] B3 `cli/assets/gateway/app/features.py`
  - **S1.** The plan's row plus `CLIENT_SIDE` does not give FR-007: kill switch and blank variable are special cases for `rule_compact` by id. Compared the registry with `rule_guard.js` on 16 made-up files with 4 settings of the variables: they differ for an `overrides` list and for a Quality profile whose `members` is a list or null. FR-007, plan sections 1 and 7, T001 and T005 now say which answer is right.
- [x] B4 `cli/assets/gateway/app/model_prices.json` and the cost formulas
  - Haiku 5.5 is the cheap representative (0.10 and 0.50; 0.50 and 2.50 above 100,000), still below Haiku 4.5 (1 and 5). Two retired Haiku rows are not eligible for routing, so the test of FR-005 can pass and can fail. `_READS`, `routable_text`, `rates_for`, `resolve_model` and the line in `_routed_messages` exist as cited.
- [x] B5 `cli/test/loss_policy_text.test.js` and the other named tests
  - The scan reads a fixed list, as the spec says. The proposed texts were run through the eight patterns: the instruction matches `smaller_model` only; withdrawal, agent description and the new plugin description match none. The switch's label would match, so the plugin description uses the id. `thrift_hooks.test.js`, `rule_diet_hook.test.js` and the upgrade test in `install.test.js` pin text that this feature changes (S2).
- [x] B6 other readers of the feature list, the hook list and the plugin's file list (computed by grep)
  - Readers of the sibling switches, of the agents folder and of the policy file listed with git grep. Added: the agents row in both READMEs. The CLI's copy of the profile fixture was already behind the gateway's (351 against 360); no test compares them. Follow-up, not part of this feature.

## Behaviour

- [x] C1 Agent frontmatter: model alias, effort, tools, `omitClaudeMd`; plugin agent naming (documentation)
  - Read in Claude Code's documentation on 2026-12-30: alias `haiku`, `effort`, `tools`, `omitClaudeMd` from 2.1.271, plugin agents as `plugin:agent`, a user's agent before a plugin's, and the model order. Plugin agents lose only `hooks`, `mcpServers` and `permissionMode`. Not stated there: `effort` on Haiku 4.5, and whether Bash and Read are in the smaller background tool set. Both are under "Not verified" and in T008.
- [x] C2 On and off semantics, defaults, plan or profile gating
  - See B3. The withdrawal said "by the user", which is untrue for the kill switch or a profile; it now says "Now off" (S3). Quality still holds the switch off, as for its siblings; no plan gate.
- [x] C3 Once-only injection, including resume, compact and subagents
  - **S2.** Told, closed, switched off, resumed: the old text stays in the history and no withdrawal came. The table in plan section 1 keeps the record on resume, compact and fork, so the next prompt withdraws. Known limit: a fork made after the switch went off has a new id. The documentation gives start events for sessions only; subagents have an event of their own, so scripts run inside a delegated agent are not covered; the spec promised more than that and now says so (S2). One observation against it is under "Not verified".
- [x] C4 Plugin and plain install both present
  - **S1.** Both would have spoken in a plain install after the plugin. The standalone hook now checks at run time whether the plugin is enabled, which also covers a disabled plugin. The existing double policy in that order is older than this feature and stays as it is.
- [x] C5 Fail-open
  - **S2.** FR-008a: no instruction without a written record, since it could not be withdrawn. `node` missing from the path is documented as harmless and is accepted for the same reason as in rule compaction.
- [x] C6 Install, upgrade, uninstall, a user's own file of the same name
  - Upgrade from 0.4.2 and from the present version covered by T004. A user's own agent of the same name is written over, as for the three agents today; now listed as a risk (S3).

## Consistency

- [x] D1 The constitution
  - Version 1.1.0 read. IV: a named exception, with the 8 KB limit now marked `proposed`. V: fixed by C3 and C5. The others hold.
- [x] D2 Spec 007 FR-019
  - The exception is named, limited to one text and one pattern, and FR-018 is not touched. T001 now also corrects the sentences in `text-for-the-model.md` that the feature makes untrue (S2).
- [x] D3 Newer work on `origin/dev` that touches the same files
  - Merged `origin/dev` three times (seven commits of specs 013 and 015, the last two documents only). One touches a file of this feature: `cli/test/rule_diet_hook.test.js`; the pinned line is unchanged. It is in the plan's list of shared files.
- [x] D4 Tests that could not fail
  - `stores.test.js` installs with the plugin, which drops the standalone parts, so it would have passed over unlisted files: T004 has its own check with a planted file (S2). The parity test needs a least number of cases with both answers. Planted faults added for the resume, the kill switch and the plugin check.
- [x] D5 Release path: version, changelog, docs, what "installed and released" needs
  - Package name `cheaper`, version 0.4.2, publish workflow with `NPM_TOKEN` and the CI gate, desktop scripts and Electron `^45.8.2` are as stated. T009 now says that an install also rewrites the savings blocks of other tools. T008 before T009 holds.

## Closing

- [x] E1 `spec.md` "Reviews" records this pass
  - Done.
- [x] E2 Committed, pushed, and read back on `origin/dev`
  - The fixes are in `d1e1dd53`, merged and pushed as `5a975740`. The commit that ticks this line is read back after its push and named in the reviewer's report.

## What this pass did not do

- It ran no test and no live session. It ran three read-only comparisons: the texts against the scan patterns, the registry against the hook reader, and the file names in the documents against git.
- Of Claude Code's documentation, the page on hooks was read to about two thirds and the page on models to about two thirds; the page on subagents was read whole.
- The npm login, the CI colours and the desktop app's start (research, section 6) were not looked at again.
