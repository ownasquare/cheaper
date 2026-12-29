# Tasks: MCP diet

**Rules.** Source, test and doc in one commit with explicit paths; land, then test. Run only the named tests, through heavy-run. Show each new test red without the change, then run its planted fault. Tests use a temporary home, never the real `~/.claude` or `~/.claude.json`. Server names are invented (`parcel-tracker`, `tide-tables`, plugin `lamp`): this repository is public.
`GW` = `cli/assets/gateway`, `PL` = `cli/assets/plugin`, `DOC` = `docs/plugin/2026-12-29-mcp-diet.md`. Order: T001 and T002 side by side; T003, T004, T005 by one owner; T006 and T007 beside T004 once plan step 8 is agreed; T008 last.

- [ ] **T001** (FR-006, FR-007) Probe table. Files: `scripts/mcp_diet_probe.js` (new: dummy stdio server, scratch project, prints a table), `DOC` (new: the table with the Claude Code version), `cli/test/mcp_diet_probe.test.js` (new).
  - Test: the reader of the init event, on a recorded, invented event: server present, tools gone; both gone; no init event is "not measured", not "gone".
  - Planted fault: treat a missing init event as gone. Neighbour: `cli/test/rule_diet_apply.test.js`.
  - Done when: each kind by key is "yes", "no" or `unverified` with the reason, for tools, instructions, connection and a running session; paid use is reported and within the owner's cap.
- [ ] **T002** (FR-011) Shared core, no new behaviour for the rule diet. Files: `cli/src/diet_core.js` (new), `cli/src/rule_diet.js`, `cli/src/tool_diet.js` (`on`/`off` take the write lock), `docs/plugin/2026-12-29-rule-diet.md`, `cli/test/diet_core.test.js` (new).
  - Test: a two-diet read opens each file once and gives each diet the same result as reading alone; a nested list is created and removed without residue; SC-002's 4 orders with a stub second diet; `tools on` waits for a held lock.
  - Planted fault: do not copy the `createdFile` note; a `{}` file is left and the test goes red. Neighbours, **unchanged**: `cli/test/rule_diet.test.js`, `cli/test/rule_diet_apply.test.js`, `cli/test/rule_diet_uninstall.test.js`, `cli/test/rule_diet_hook.test.js`, `cli/test/tool_diet.test.js`, `cli/test/tool_diet_backups.test.js`.
  - Done when: all pass and no function lives in both `rule_diet.js` and `diet_core.js`.
- [ ] **T003** (FR-002 to FR-006, FR-014, FR-017) Servers, evidence, verdicts, `status`, reporting `sync`. Files: `cli/src/mcp_diet.js` (new), `cli/bin/cheaper.js` (help, `case 'mcp'`, internal `case 'diets'`), `README.md`, `GW/app/stores.json` (three stores, lock owners), `DOC`, `cli/test/mcp_diet.test.js` (new).
  - Test, evidence: SC-004's eight plants; a meta record and a pasted reminder give none; `Parcel Tracker` typed matches `parcel-tracker`, `parcels` does not.
  - Test, names: plugin and odd-character prefixes; the longest prefix wins; `notes` with `notes__old` is protected.
  - Test, verdicts: one case for each reason in FR-006; 9 and 10 sessions, 6 and 7 days; sessions that did not have the server do not count; a partial scan gives no candidate.
  - Test, stores and sizes: a planted address, token, instruction text and prompt appear in no file under the temporary `~/.cheaper`; upfront tools print "unknown".
  - Planted fault: count a name in an attachment as use; then count assistant prose; then count sessions without the server. Neighbours: `cli/test/rule_diet.test.js`, `cli/test/cli_help.test.js`, `cli/test/stores.test.js`, `GW/tests/test_stores_listed.py`.
  - Done when: they pass and `status` prints a reason for every server of a fixture project.
- [ ] **T004** (FR-007 to FR-012) Apply, restore, `keep`, `unkeep`. Files: `cli/src/mcp_diet.js`, `cli/src/diet_core.js`, `README.md`, `DOC`, `cli/test/mcp_diet_apply.test.js` (new).
  - Test, choice of key: `.mcp.json` only; user scope; the same name in both; an unproven kind writes nothing; `~/.claude.json` is byte-identical after every test.
  - Test, ownership: SC-002; the user's own `mcp__tide-tables` and `mcp__*` are neither recorded nor removed; an entry the user deleted is not added again until `unkeep`; `permissions` as a string is refused.
  - Test, coming back: each cause in FR-009 removes the entry; 40 silent days do not; `keep` in project A leaves B alone; `off` restores A and B and no rule entry.
  - Test, races: a call written during the scan cancels the entry; a restore between scan and write wins; both diets writing at once lose no entry.
  - Planted fault: skip the late check; then remove every `mcp__` item on restore; then drop the shared lock. Neighbours: `cli/test/diet_core.test.js`, `cli/test/mcp_diet.test.js`, `cli/test/rule_diet_apply.test.js`.
  - Done when: they pass.
- [ ] **T005** (FR-012) Uninstall and purge. Files: `cli/src/uninstall.js` (component `mcp-diet`; one helper for both diets), `DOC`, `cli/test/mcp_diet_uninstall.test.js` (new).
  - Test: both diets restored in two projects; `uninstall gateway --purge` restores first; an unreadable file or record blocks the purge and names the fix; a user who never used it gets no new file.
  - Planted fault: skip the check before the purge. Neighbours: `cli/test/rule_diet_uninstall.test.js`, `cli/test/uninstall_residue.test.js`.
  - Done when: they pass.
- [ ] **T006** (FR-001, FR-013, FR-015, FR-016) Plugin hook. Files: `PL/hooks/thrift.js`, `PL/README.md`, `PL/.claude-plugin/plugin.json` and `PL/.claude-plugin/content-manifest.json` (next free version when landing), `docs/quality/text-for-the-model.md`, `DOC`, `cli/test/mcp_diet_hook.test.js` (new), `cli/test/thrift_hooks.test.js` (notice text only), `cli/test/loss_policy_text.test.js`.
  - Test, start: the table of both switches by both stamps gives 0 or 1 process with the right command; SC-003; off with a record starts each time.
  - Test, text: the line names the servers and the command, is absent in another project, and stays within 400 characters with 60 long names; `mode()` and `mcpDietMode()` agree on every case.
  - Test, notice: at `shadow` the MCP half is gone and the plugin half stays; the corrected sentence no longer says whole schemas are sent.
  - Planted fault: use the rule stamp for both; then start two processes. Neighbours: `cli/test/rule_diet_hook.test.js`, `cli/test/inject_tagline.test.js`, `cli/test/thrift_budget.test.js`.
  - Done when: they pass and the one-`spawn(` pin is unchanged.
- [ ] **T007** (FR-001) Registry row. Files: `GW/app/features.py`, `GW/tests/test_mcp_diet_feature.py` (new), `GW/tests/fixtures/features_payload_profile.json` (each total up by one from what is on `origin/dev` then), `CHANGELOG.md`, `DOC`.
  - Test: as `GW/tests/test_rule_diet_feature.py`, plus: the text names the file and that the model cannot call the servers; every other row is unchanged.
  - Planted fault: leave the id out of `CLIENT_SIDE`; `shadow` then reads "off". Neighbours in `GW/tests/`: `test_rule_diet_feature.py`, `test_features.py`, `test_features_api.py`, `test_profiles_api.py`, `test_every_feature_conformance.py`, `test_release_feature_gate.py`; `cli/test/features_groups.test.js`.
  - Done when: they pass.
- [ ] **T008** (FR-007, FR-013) Live proof. Files: `DOC` (results), `specs/015-mcp-diet/tasks.md` (ticks). Test: `cli/test/mcp_diet_apply.test.js` against the installed copy, then by hand:
  - Install from the landed commit and read the versions back. SC-001 in a scratch project, from the main checkout and a worktree; then ask for the excluded server and see whether the model runs `keep`, and whether the tools return in that session or only in a new one.
  - Owner's Mac: `shadow` only. SC-005 now, SC-006 after 7 days; counts only, never server or project names. `on` there is the owner's choice.
  - Open screenshots (light and dark) of the switch in a sandbox gateway's Features tab beside the rule-diet row; keep them outside git.
  - Done when: SC-001 to SC-006 each have a result or `unverified` with the reason.

| Requirement | Task | Requirement | Task |
|---|---|---|---|
| FR-001 | T006, T007 | FR-012 | T004, T005 |
| FR-002 to FR-005 | T003 | FR-013, FR-015, FR-016 | T006, T008 (FR-013) |
| FR-006 | T001, T003 | FR-014, FR-017 | T003 |
| FR-007 | T001, T004, T008 | SC-001, SC-006 | T008 |
| FR-008 to FR-010 | T004 | SC-002, SC-004 | T002, T003, T004 |
| FR-011 | T002, T004 | SC-003, SC-005 | T002, T006, T008 |
