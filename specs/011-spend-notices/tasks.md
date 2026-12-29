# Tasks: Spend notices and the plan score

**Rules.** Write source, test and doc together, show the new test red without the change, commit explicit paths, run only the named tests through heavy-run (`--reason` for pytest). `[P]` can run beside others. T002, T003 and T004 all edit `thrift.js`: one owner, in that order. Commit each, but land T002 to T004 in **one push**: Claude Code caches the plugin by version, so 0.5.10 must reach `dev` once, complete. T001 and T006 share no file with them. T005 can be written early but **lands last**, after T004.
`GW` = `cli/assets/gateway`, `PL` = `cli/assets/plugin`.

- [ ] **T001** [P] (FR-011 to FR-013) The scorer. Files: `cli/src/plan_score.js` (new), `cli/bin/cheaper.js` (HELP entry and `case 'plan-score'`), `README.md` (Commands row), `docs/quality/plan-score.md` (new), `cli/test/plan_score.test.js` (new), `cli/test/fixtures/plan_score/{full,mixed,empty}/` (new).
  - Test: `full` = 1.00. `mixed` = 0.76: 3 of 4 criteria measurable, 3 of 4 requirements covered, 1 of 2 stories with a scenario, 4 tasks of which 1 names no test, nothing open (0.1875 + 0.1875 + 0.075 + 0.21875 + 0.10 = 0.76875). `empty` (three files, no items, one open marker) = 0.00.
  - Also: no `plan.md` fails whatever the score; every rule of the grammar table once each way (range, table row naming a missing task, marker inside a code span, fenced code); 0.7999 stays below 0.80; exit 0, 1, 2; bad `--min`; two runs give the same bytes; no document text in the JSON.
  - Mutation: swap the weights of C and D; `mixed` goes red. Neighbour: `cli/test/cli_help.test.js`.
  - Done when: the tests pass and this directory scores at least 0.80 with the real command.
- [ ] **T002** (FR-002 to FR-007, FR-009, FR-010) Switch reader, recon and whole-read notices. Files: `PL/hooks/thrift.js`, `PL/README.md`, `PL/.claude-plugin/plugin.json` (0.5.10), `PL/.claude-plugin/content-manifest.json` (move 0.5.9 into `published`, new digest), `cli/test/spend_notices.test.js` (new).
  - Test off: switches off or no store, a turn far over both thresholds, output equal to 0.5.9 and the collector never called. Test on: 6 and 5 searches; 10,000 and 9,999 tokens; read with `limit`, error result, sidechain line, `cd x && rg y`, `| grep`, unbalanced quote; first prompt silent; the same turn never reported twice; a stored `off` beats an environment `on`; broken store; threshold 0; the state file holds no path or command.
  - Mutation: remove the switch check, then change `>=` to `>`; a named test goes red each time. Neighbours: `cli/test/thrift_hooks.test.js`, `cli/test/inject_tagline.test.js`, `cli/test/loss_policy_text.test.js`, `cli/test/thrift_budget.test.js`.
  - Done when: all of these pass at 0.5.10 and the two notices read as in plan step 5.
- [ ] **T003** (FR-003, FR-004, FR-008 to FR-010) Parallel-session notice. Needs T002. Files: `PL/hooks/thrift.js`, `PL/README.md`, `PL/.claude-plugin/content-manifest.json` (digest again), `cli/test/spend_notices.test.js`.
  - Test off: the projects folder is not listed. Test on: 3 and 2 others; own session and a file in a subfolder not counted; a 20 MB newest file does not hide the rest; a file changed 6 minutes ago not counted; shown once, again only after falling below; `/clear` resets.
  - Mutation: count the own session; a named test goes red. Neighbour: the unused-server tests in `cli/test/thrift_hooks.test.js`.
  - Done when: the tests pass and no transcript is opened for this notice.
- [ ] **T004** (FR-003, FR-014 to FR-016) Plan gate. Needs T001 and T003. Files: `PL/hooks/thrift.js`, `PL/README.md`, `PL/.claude-plugin/content-manifest.json`, `cli/test/plan_gate.test.js` (new), `cli/test/loss_policy_text.test.js`, `docs/quality/text-for-the-model.md`.
  - The tests write their own `.specify/feature.json`; one points at another feature and the messages name that directory. Test off: `CHEAPER_BIN` points at a script that writes a marker file; no marker and no output. Test on: the four command forms, a `name:` prefix and a leading VS Code path match; "please run speckit-analyze" and `/speckit-plan` do not; environment before `feature.json`; score above and below the minimum; exit 1 with valid JSON accepted; crash, 5 s sleep, old CLI and wrong schema give the person's message only; 60 findings stay within 25 and 3,000 characters; an id with odd characters is dropped; prompt text not in the state file; one run with the real `cheaper.js`.
  - `loss_policy_text.test.js`: the gate's longest text asks for nothing on the list, and a default install does not send it.
  - Mutation: remove the switch check; the marker test goes red. Done when: these and T002's neighbours pass.
- [ ] **T005** (FR-001) Four switches in the registry. Lands after T004. Files: `GW/app/features.py`, `GW/tests/test_spend_notice_features.py` (new), `GW/tests/fixtures/features_payload_profile.json` (rewrite with `CHEAPER_WRITE_PROFILE_FIXTURE=1`; total 352 to 356, wired 333 to 337), `docs/plugin/2026-12-29-spend-notices.md` (new), `CHANGELOG.md` (one entry for all four and the command).
  - Test: each row off by default, two states, editable, in `CLIENT_SIDE`, in no profile, summary and proof within 400 and 600 characters; `set_state` on, then `thrift.js` run through node with that store file sees it on.
  - Mutation: set one default to `on`; the new test and `test_release_feature_gate.py` go red. Neighbours in `GW/tests/`: `test_features.py`, `test_features_api.py`, `test_profiles_api.py`, `test_attribution_classes.py`, `test_every_feature_conformance.py`, `test_release_feature_gate.py`; `cli/test/profile_cmd.test.js`, `cli/test/profile_dashboard.test.js`, `cli/test/features_groups.test.js`. Expected unedited: the default-off pins and the one-entry exception list.
  - Done when: they pass. The fixture copies in cheaper-desktop and cheaper-web are test data for the payload's shape and may stay.
- [ ] **T006** [P] (FR-017) Constitution 1.1.0. Files: `.specify/memory/constitution.md`, in its own commit, text as in plan.md. Test: N/A (text only); check by grep for `IX. A plan is scored before code` (1), `1.1.0` (1) and `**Version**: 1.0.0` (0). Land with or after T001, whose command it names.
- [ ] **T007** Live proof. Needs T001 to T006. Files: `docs/plugin/2026-12-29-spend-notices.md` (results), `specs/011-spend-notices/tasks.md` (ticks). Test: `cli/test/spend_notices.test.js` and `cli/test/plan_gate.test.js` against the installed copy, then by hand:
  - From the candidate commit run `node cli/bin/cheaper.js install plugin cli`, then read back the version and digest. Write `.specify/feature.json` first. In a new Claude Code session with the switches on, cause each notice and the gate, and record the exact lines seen. If a transcript line has another shape, fix T002's fixture and code first. Never copy transcript content into the repo.
  - Sandbox gateway: turn each switch on and off in the gateway dashboard, the desktop window and the web console (`CHEAPER_ADMIN_ORIGINS`). Screenshots in light and dark, desktop and phone width, opened and compared with a neighbouring two-state row. Paths kept outside git.
  - Time SC-006. Done when: SC-001 to SC-006 each have a result or `unverified` with the reason.

## Checklist (requirements quality, self-run 2026-12-29)

- [x] CHK01 Each requirement can be tested and has a task (table below)
- [x] CHK02 Off, on, failure and threshold edges are stated for every feature
- [x] CHK03 No saving is claimed; estimates and `proposed` numbers are marked
- [x] CHK04 What is not built has its reason; decisions left to the owner are named
- [x] CHK05 Every file has one owner at a time; shared files are in one lane
- [x] CHK06 Unread or unchecked facts are marked `unverified`

| Requirement | Task | Requirement | Task |
|---|---|---|---|
| FR-001 | T005 | FR-011 to FR-013 | T001 |
| FR-002, FR-005 to FR-007 | T002 | FR-014 to FR-016 | T004 |
| FR-003 | T002, T003, T004 | FR-017 | T006 |
| FR-004, FR-009, FR-010 | T002, T003 | SC-001 to SC-006 | T007 |
| FR-008 | T003 | | |

## Analyze (self-run 2026-12-29, not an independent review)

Method: read the three files against each other and the code; ran a throwaway version of the FR-012 formula on them and on specs 001 to 010. **Result for this directory: 1.00, no findings** (T001 repeats it with the real command). The author knew the formula, so this says the parts are present, not that the plan is right.

- **Fixed**: `CHANGELOG.md` was in T001, T002 and T005, although T001 runs beside T002: now only T005. FR-002 said one store read per prompt, but `advisorOn()` reads it too: now one for the four switches. SC-001 compared with a 0.5.9 copy that no task kept: now today's tests, unedited. FR-014 did not cover a bad `CHEAPER_PLAN_MIN`. T007 installed only the plugin, but the gate needs the new command.
- **Fixed in the formula after the trial**: coverage tables count (002 went from 0.69 to 0.90), `US1` headings count, and checklist lines are not tasks.
- **Trial scores**: 001 0.33, 002 0.90, 003 0.22, 004 0.10, 005 0.71, 006 0.83, 007 0.90, 008 0.83, 009 0.76, 010 0.00. The low ones use another layout or have one file; they are not judged by this.
- **Fixed after an outside read**: the grammar did not define a file path, bold ids or which task a table row covers; a missing file could still pass; 0.5.10 could have reached `dev` three times with different content; a stale `feature.json` was not mentioned.
- **Open, on purpose**: weights and thresholds are `proposed`; Uncle Bob rules wait for the owner; the live transcript shape and `systemMessage` not reaching the model are `unverified`.
