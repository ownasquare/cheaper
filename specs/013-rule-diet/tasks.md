# Tasks: Rule diet

**Rules.** Source, test and doc in one commit with explicit paths; land, then test. Run only the named tests through heavy-run. Show each new test red without the change and run its planted fault. Every test uses a temporary home, never the real `~/.claude`. Rule names in fixtures and docs are invented (`billing-steps`, `tone-notes`): this repository is public.
`GW` = `cli/assets/gateway`, `PL` = `cli/assets/plugin`. Lanes: T001, T002, T003 in order by one owner; T004 beside them once plan step 8 is agreed; T005 after T002 and T004; T006 last.

T001 to T005 ticked 2026-12-30: each task's files and test cases were checked against `dev`, and CI (the whole CLI
suite and the gateway pytest suite) passed at `8b6bb1a6` (run 52887188760). Their planted faults are rows `T001` to
`T005` of `reviews/step4-mutations.js`; no result for those rows yet. "Red without the change" was not replayed.

- [x] **T001** (FR-003 to FR-009, FR-016, FR-020) Rules, signals, scan, verdicts, `status` and a reporting `sync`. Files: `cli/src/rule_diet.js` (new), `cli/src/tool_diet.js` (two exports), `cli/bin/cheaper.js` (help and `case 'rules'`), `README.md` (Commands row), `GW/app/stores.json` (record, scan state, backups, two locks), `docs/plugin/2026-12-29-rule-diet.md` (new), `cli/test/rule_diet.test.js` (new).
  - Test, evidence: SC-004's five plants; typed text, assistant text, a nested string in a tool input and a subagent's tool input count; `isMeta`, `peer` origin and a broken line do not.
  - Test, verdicts: one case for each reason in FR-008 and FR-009; 9 and 10 sessions; 6 and 7 days; 2 and 3 signals; an identifier in 3 rules is no signal; the file name alone keeps a rule; a sibling project's folder is evidence but not counted.
  - Test, resuming: a time limit in mid-scan gives no candidate, the next run finishes and does; a grown file is read again; a changed rule is judged again only after all files are read.
  - Test, stores: no planted prompt, path or signal appears in any file under the temporary `~/.cheaper`.
  - Planted fault: accept `attachment` records; then ignore coverage. A named test goes red each time. Neighbours: `cli/test/tool_diet.test.js`, `cli/test/cli_help.test.js`, `cli/test/stores.test.js`, `GW/tests/test_stores_listed.py`.
  - Done when: they pass and `status` prints verdicts and labelled estimates for a fixture project.
- [x] **T002** (FR-002, FR-010 to FR-015) Apply, restore, keep, unkeep, locks. Files: `cli/src/rule_diet.js`, `cli/bin/cheaper.js`, `README.md`, `docs/plugin/2026-12-29-rule-diet.md`, `cli/test/rule_diet_apply.test.js` (new).
  - Test, root: from a subfolder and a real linked worktree the main checkout's file is written; two projects stay separate.
  - Test, refusals: one per condition in FR-011, each leaving the bytes unchanged and giving its reason; the home folder; Windows through an injected platform.
  - Test, ownership: SC-002's four fixtures; a user's own entry for the same rule is neither recorded nor removed; an entry the user deleted is not added again, and is after `unkeep`; a key the user changed to a string is left alone.
  - Test, healing: a new signal, `keep`, a deleted rule and a changed rule each remove the entry; a partial scan heals and adds nothing; `off` and `shadow` from project A restore A and B.
  - Test, races: a second sync ends at once; a stale lock is taken over; a restore made between scan and write wins; a removed `~/.cheaper` is not created again.
  - Planted fault: remove every array item under the rules folder on restore; then drop the `epoch` check. Neighbours: `cli/test/rule_diet.test.js`, `cli/test/tool_diet.test.js`, `cli/test/tool_diet_backups.test.js`.
  - Done when: they pass, and no test writes a user-level settings file.
- [x] **T003** (FR-014) Uninstall and purge. Files: `cli/src/uninstall.js`, `docs/plugin/2026-12-29-rule-diet.md`, `cli/test/rule_diet_uninstall.test.js` (new).
  - Test: uninstall restores two projects; a scoped `uninstall gateway --purge` restores before deleting; an unparsable file gives a red row, keeps `~/.cheaper` and names the fix; a user who never used it gets no new file.
  - Planted fault: skip the check before the purge. Neighbours: `cli/test/uninstall_residue.test.js`, `cli/test/tool_diet.test.js`.
  - Done when: they pass.
- [x] **T004** (FR-001, FR-002, FR-017 to FR-019) Plugin hook. Files: `PL/hooks/thrift.js`, `PL/README.md`, `PL/.claude-plugin/plugin.json` (next free version, 0.5.13 today), `PL/.claude-plugin/content-manifest.json` (0.5.12 into `published`, new digest), `docs/quality/text-for-the-model.md`, `cli/test/rule_diet_hook.test.js` (new), `cli/test/thrift_hooks.test.js` (the process pin, plan step 10), `cli/test/loss_policy_text.test.js`.
  - Test, start: `CHEAPER_BIN` points to a script that writes a marker. Off without a record: no marker and output as before (SC-003). Shadow and on: one marker, none for a second session that day, one for another project. Off with a record: a marker each time. Resume, compact and no state folder: none.
  - Test, mode: kill switch, stored choice against the variable, unreadable store, unknown word; the same table for `mode()` and `ruleDietMode()`, and the same fixtures for both `resolveRoot` copies.
  - Test, text: the line names the excluded rules, is absent without a record or in another project, and stays within 600 characters with 60 long names.
  - Test, notice: a literal and a `**` exclusion lower the total; a rule in a subfolder raises it.
  - Planted fault: drop the daily stamp; then drop the switch check. Neighbours: `cli/test/inject_tagline.test.js`, `cli/test/thrift_budget.test.js`, `cli/test/block_handover.test.js`, `cli/test/spend_notices.test.js`, `cli/test/plan_gate.test.js`.
  - Done when: they pass; the plugin version reaches `dev` once, complete.
- [x] **T005** (FR-001) Registry row and three-state reading. Files: `GW/app/features.py`, `GW/tests/test_rule_diet_feature.py` (new), `GW/tests/fixtures/features_payload_profile.json` (rewrite with `CHEAPER_WRITE_PROFILE_FIXTURE=1`; totals each go up by one: 357 and 338 today), `CHANGELOG.md`.
  - Test: off by default, `MODES`, editable, in `CLIENT_SIDE`, in no profile even if a stored one claims it; summary within 400 and proof within 600 characters, naming the settings file, the plugin version and "no saving measured"; `set_state` to each state is what `describe()` **and** the hook through node report; the kill switch shows off; every other row's state is unchanged.
  - Planted fault: remove the new `_state_of` branch; `shadow` reads "off" and the test goes red. Neighbours in `GW/tests/`: `test_features.py`, `test_features_api.py`, `test_profiles_api.py`, `test_attribution_classes.py`, `test_every_feature_conformance.py`, `test_release_feature_gate.py`, `test_spend_notice_features.py`; `cli/test/features_groups.test.js`, `cli/test/profile_dashboard.test.js`.
  - Done when: they pass.
- [x] **T006** Live proof (2026-12-29: SC-001 to SC-006 pass; SC-001 with a stand-in provider; limits in the doc). Files: `docs/plugin/2026-12-29-rule-diet.md` (results), `specs/013-rule-diet/tasks.md` (ticks). Test: `cli/test/rule_diet_apply.test.js` against the installed copy, then by hand:
  - Install plugin and CLI from the landed commit and read the version back. In a scratch repository with its own `CLAUDE_CONFIG_DIR` and invented rules and transcripts, run SC-001 with real sessions, from the main checkout and from a worktree. Read `path` only from the `instructions` record.
  - On the owner's Mac use `shadow` only: SC-005 and SC-006, and the share read after one automatic run. Record counts and sizes, never rule or project names. Turning it `on` there is the owner's choice.
  - Switch each state in the Features tab of a sandbox gateway; open the screenshots (light and dark) beside a neighbouring three-state row; keep them outside git.
  - Done when: SC-001 to SC-006 each have a result or `unverified` with the reason.

| Requirement | Task | Requirement | Task |
|---|---|---|---|
| FR-001 | T004, T005 | FR-010 to FR-013, FR-015 | T002 |
| FR-002 | T002, T004 | FR-014 | T002, T003 |
| FR-003 to FR-009 | T001 | FR-016, FR-020 | T001 |
| FR-017 to FR-019 | T004 | SC-001 to SC-006 | T006 |

## Analyze (self-run 2026-12-29, not an independent review)

`cheaper plan-score specs/013-rule-diet`: 1.00, no findings. The score shows that the parts are present, not that the plan is right.
- **Fixed while writing:** the settings file is at the main checkout's root, not the session's folder; a plugin-side `shadow` row would always have read "off"; one bounded scan could never finish at the measured disk speed, so it resumes; an unignored settings file is refused, not warned about.
- **Open, on purpose:** thresholds are `proposed`; one wrong exclusion in real use has not been looked for yet; whether typed text queued during a turn is stored as a `user` record is `unverified`.
