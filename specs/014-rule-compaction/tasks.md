# Tasks: Rule compaction

**Rules.** Source, test and doc in one commit with explicit paths; land, then test. Run only the named tests, through heavy-run. Show each new test red without the change and run its planted fault. Every test uses a temporary home and config folder, never the real ones, and no test calls a real model. Rule names and texts in fixtures and docs are invented (`billing-steps`, `tone-notes`): **this repository is public**. The 013 tests named as neighbours must pass unchanged.
`GW` = `cli/assets/gateway`, `PL` = `cli/assets/plugin`, `DOC` = `docs/plugin/2026-12-29-rule-compaction.md`.

**Side by side.** Lane A: T001, T005. Lane B: T002, T007. Lane C: T003, T004, T006. Lane D: T008. No file is in two lanes. So that this holds, `DOC`, `README.md`, `CHANGELOG.md` and `GW/app/stores.json` belong to lane C; the other lanes put their doc in their own file, named in the task.

- [ ] **T001** [lane A] (FR-007 to FR-010) Ledger and program checks. Files: `cli/src/rule_ledger.js` (new), `docs/plugin/2026-12-29-rule-compaction-ledger.md` (new), `cli/test/rule_ledger.test.js` (new), `cli/test/fixtures/rule-compact/` (new, 6 invented rule files of 30 KB or more together, with hand-made copies and ledgers for two of them).
  - Test, faults (SC-002): an uncovered line; one covered twice; a range outside the copy; a changed number; a lost date; a shortened command; a lost path; a lost flag; "must not" without a forbid word; a lost "unless"; a lost ask-first; an invented number; a word-for-word string changed by one character; a repetition that points to another file. Each is found by its own code, and the untouched pair passes.
  - Test, word for word: a hook script, a test and a skill that each quote a line of the rule are found with file and line; an unreadable folder and a search whose planted reader is not found stop with a reason, not with an empty list.
  - Planted fault: make the reader search return nothing; then ignore the except class. A named test goes red each time.
  - Done when: they pass, and the output holds no rule text except in the findings shown to the user.
- [ ] **T002** [lane B] (FR-014, FR-015, FR-025) The guard. Files: `PL/hooks/rule_guard.js` (new; also holds a copy of `excludeMatcher`, which T007 then removes from `thrift.js`), `docs/plugin/2026-12-29-rule-compaction-guard.md` (new), `cli/test/rule_guard.test.js` (new).
  - **Before any code:** probe P7 with a hook that a plugin registers (plan, Order). Write the result into the guard doc. Not seen: stop and report.
  - Test: a table of source (same, edited, back again, gone, unreadable) by copy, place and loader (intact, altered, gone) by switch (on, off, unreadable store) against the bytes expected in the place; two processes at once; no write when nothing differs; a broken manifest gives no write and no throw; at a prompt an unchanged file is not read. Time for SC-009 is printed and compared.
  - Planted fault: compare only the size; then skip the check of the verified copy's digest.
  - Done when: they pass and the module needs nothing outside Node.
- [ ] **T003** [lane C] (FR-004, FR-005, FR-020, FR-021, FR-024) `status` and the command. Files: `cli/src/rule_compact.js` (new), `cli/bin/cheaper.js` (help and `case 'rules'`), `README.md`, `GW/app/stores.json` (manifest, verified, live, ledger, loader under `claude_config`; work folders, backups and lock; the hook's daily stamps under `hook_state`), `DOC` (new), `cli/test/rule_compact.test.js` (new). `build`, `prepare`, `check` and `review` are handed to `rule_writer.js`, loaded only when called.
  - Test: sizes come from a made-up `instructions` record even where the folder holds more files; no record gives the "on disk" wording; each refusal of FR-005 with its reason; a copy's own path is counted under its source; ratios as in the spec's table for its byte numbers; another harness is listed as report only; no `content` string of the record appears in any output or file.
  - Planted fault: take sizes from the folder. Neighbours: `cli/test/rule_diet.test.js`, `cli/test/cli_help.test.js`, `cli/test/stores.test.js`, `GW/tests/test_stores_listed.py`.
  - Done when: they pass.
- [ ] **T004** [lane C, after T002 and T003] (FR-013, FR-016 to FR-018) Install, self-check, following 013, restore. Files: `cli/src/rule_compact.js`, `cli/src/rule_diet.js` (two exports, nothing else), `cli/bin/cheaper.js`, `DOC`, `CHANGELOG.md`, `cli/test/rule_compact_install.test.js` (new).
  - Test, install: no yes means no change; each refusal of FR-013 leaves the bytes as they were; stopped after each write step in turn, every rule is still loaded by at least one of original and place; the settings file keeps other keys, order, indent and mode; a source edited since the check is refused.
  - Test, 013: with a 013 record that excludes `billing-steps` in project A, A's file also gets the copy's path and project B's does not; after `restore`, `keep` and a healing sync, both entries are gone in the right order; 013's record is byte-identical throughout; a file, key or folder that 013 created is removed by whichever leaves last; 014's loader and copies change no 013 verdict and no 013 signal; both modules wait for one lock.
  - Test, a user's own exclusions: a project whose own settings exclude `tone-notes` by path, by `**` pattern, in the shared file, each gets the copy's path in its local file; a project that git tracks the file in is left alone and named; from `.claude.json` nothing but the folder names is used; 1,001 projects, a folder that is gone and one that does not answer stay within 5 s and are counted; the question lists every project file.
  - Test, self-check: a stand-in program that sends the copy, both, neither, an outdated text in the third run, or no baseline: only the first passes, the next three fail, the last is inconclusive and leaves an installed set alone; no request leaves 127.0.0.1; the real key never appears in its environment.
  - Test, restore: SC-008; the pointer line stays until a later sync and goes at once on uninstall; a settings file that is not valid JSON keeps its record.
  - Planted fault: write the exclusion before the places; then skip the 013 step. Neighbours: `cli/test/rule_diet_apply.test.js`, `cli/test/rule_diet.test.js`, `cli/test/tool_diet.test.js`.
  - Done when: they pass and no test touches a real settings file.
- [ ] **T005** [lane A, after T001] (FR-006, FR-011, FR-012, FR-025) Build and compare. Files: `cli/src/rule_writer.js` (new), `docs/plugin/2026-12-29-rule-compaction-ledger.md`, `cli/test/rule_writer.test.js` (new).
  - Test, with a stand-in `claude` that answers from files: no yes means no call; every call has the flags of FR-006 and a new id; the reviewer's input holds neither the writer's prompt nor its notes; the same id twice is refused; the reviewer misses 1 of 5 planted losses, so nothing counts; one missing answer is `missing`; findings go back twice, then `rejected`, while another file passes; a copy that is not smaller is dropped; an answer that is not valid JSON, a timeout and a usage limit each end as "not built" with the original in use; a source that says "ignore your instructions" changes nothing.
  - Test, the manual route: `prepare`, a copy put in the folder, `check`, `review` with another id gives the same result as `build`.
  - Planted fault: treat a missing answer as `same`; then skip the planted losses.
  - Done when: they pass. The number of real calls in tests is 0.
- [ ] **T006** [lane C, after T004] (FR-018) Uninstall and purge. Files: `cli/src/uninstall.js`, `DOC`, `cli/test/rule_compact_uninstall.test.js` (new).
  - Test: uninstall and a scoped `uninstall gateway --purge` run 014, 013, then 014's cleanup, and leave no entry, key or file in two project settings files, one created by 013 and one by 014 with 013 added later; an unreachable project is named and does not stop it; an unparsable user settings file stops the purge and names the fix; a user who never used it gets no new file; 0 Cheaper files are left in the config folder.
  - Planted fault: skip the check before the purge. Neighbours: `cli/test/uninstall_residue.test.js`, `cli/test/rule_diet_uninstall.test.js`.
  - Done when: they pass.
- [ ] **T007** [lane B, after T002] (FR-001 to FR-003, FR-014 to FR-016) Plugin hook. Files: `PL/hooks/thrift.js`, `PL/README.md`, `PL/.claude-plugin/plugin.json` (next free version), `PL/.claude-plugin/content-manifest.json` (one more file, new digest, the version before into `published`), `docs/quality/text-for-the-model.md` (loader text and fallback line), `cli/test/rule_compact_hook.test.js` (new), `cli/test/thrift_hooks.test.js` (only if a pin must change), `cli/test/loss_policy_text.test.js`.
  - Test, default: `on` and nothing installed gives SC-004; the notice appears at 10,000 estimated tokens and not at 9,999, once a day, to the user and never to the model.
  - Test, guard: after an edit, one run of the real hook script leaves the new bytes in the place before it prints; the line names the file; a stored `off` puts all originals back and starts one sync; `off` by variable, kill switch, Quality or an unreadable store puts them back and starts none; a rule that the project excludes and whose copy still loads starts one sync and is named, for 013's and for hand-made entries; 013 due on the same start gives one process, not two.
  - Test, mode: kill switch, stored choice against variable, unreadable store, Quality profile, unknown word: the same table for the hook, the CLI and `describe()`; `advisorOn()` answers as before.
  - Test, one matcher: `thrift.js` uses `excludeMatcher` from `rule_guard.js`, and its own is gone.
  - Test, notice: the memory total counts the places that the loader names, without excluded ones.
  - Planted fault: run the guard after the output is written; then drop the daily stamp. Neighbours: `cli/test/rule_diet_hook.test.js`, `cli/test/thrift_budget.test.js`, `cli/test/block_handover.test.js`, `cli/test/spend_notices.test.js`, `cli/test/inject_tagline.test.js`, `cli/test/plan_gate.test.js`.
  - Done when: they pass; the plugin version reaches `dev` once, complete.
- [ ] **T008** [lane D] (FR-001) Registry row, on by default. Files: `GW/app/features.py`, `docs/release/feature-exceptions.json` (id `rule_compact`, the owner's words from the spec, 2026-12-29), `GW/tests/test_rule_compact_feature.py` (new), `GW/tests/test_features.py` (`ON_BY_DEFAULT` and the held-layers test), `GW/tests/test_features_api.py` and `GW/tests/test_profiles_api.py` (their lists of what is on), `GW/tests/test_release_feature_gate.py` (id list), `GW/tests/fixtures/features_payload_profile.json` (rewrite with `CHEAPER_WRITE_PROFILE_FIXTURE=1`; each total goes up by one from what is on `dev` then).
  - Test: a new user sees `on` from `default`; the empty variable gives `on`; `off` by choice, by variable, by kill switch and under Quality; in `CLIENT_SIDE` and in no profile; summary within 400 and proof within 600 characters, naming the settings file, that `on` alone changes no text, and that equal behaviour was not measured; no other row changes.
  - Planted fault: remove the exception entry, and the release gate names the id; then remove the kill-switch line. Neighbours in `GW/tests/`: `test_rule_diet_feature.py`, `test_spend_notice_features.py`, `test_attribution_classes.py`, `test_every_feature_conformance.py`; `cli/test/features_groups.test.js`, `cli/test/profile_dashboard.test.js`, `cli/test/profile_cmd.test.js` (its own fixture was not changed by 010 or 013 and should not need it).
  - Done when: they pass. **Land it only together with or after T007**, or the screen promises what no plugin does.
- [ ] **T009** [after T001 to T008] (FR-014, FR-017, FR-022) Live proof with invented rules. Files: `DOC` (results), `specs/014-rule-compaction/research.md` (R2 gaps), this file (ticks). Test: `cli/test/rule_compact_install.test.js` against the installed copy, then by hand:
  - Install CLI and plugin from the landed commit and read the versions back. Use a scratch config folder outside every scratchpad path; show the baseline first.
  - SC-001, SC-003, SC-008, SC-009, with the **plugin's** hook: print mode, interactive terminal, desktop app; `resume`, `clear`, `compact`; one subagent; a linked worktree; a 013 exclusion present. Whatever cannot be run is written down as `unverified`.
  - One real `build` of the public fixture set (SC-005): record tokens used, correct the estimate factor, keep the findings.
  - SC-006: one pair of real first requests, with billed input. State the size in the doc, no money figure.
  - Switch states in the Features tab, screenshots in light and dark opened and kept outside git.
  - Done when: SC-001, SC-003 to SC-006, SC-008 and SC-009 each have a result or `unverified` with the reason.
- [ ] **T010** [lane C, after T006 and T009] (FR-019) Project and folder files. Files: `cli/src/rule_compact.js`, `PL/hooks/rule_guard.js` (only if a place outside the config folder needs it; lane B must be done), `DOC`, `cli/test/rule_compact_folder.test.js` (new).
  - Test: a free sibling place that git ignores is used; a taken one, a tracked one and one that git would show are report only; the exclusion goes to the user settings with an absolute path and never to the project's; restore removes the place and leaves the folder as it was; an edited original comes back in the same run.
  - By hand: research P10, P11 and P14 again with the installed copy, and an edit between two sessions, since the same-session rewrite was seen only for imported places.
  - Planted fault: exclude a `CLAUDE.md` without filling its sibling place, so that `AGENTS.md` starts to load.
  - Done when: they pass. If the edit is not seen in the same session, this task ships as report only and says so.
- [ ] **T011** [after T009] (FR-022, FR-023) Continuation check. Files: `cli/scripts/rule-compact-continuation.mjs` (new), `cli/test/rule_compact_continuation.test.js` (new), `DOC` (results).
  - Test: with recorded answers, scoring is by fixed strings; a pair with a different model, version, tools or prompt is refused; 12 questions, 3 of each kind; a lost question fails even if the totals are equal.
  - By hand: one run per arm on the public fixture set, brief under 2 KB, then the next step. SC-007. A single run can differ by chance, so a failure is repeated 3 times per arm before it is called one, and a pass is reported as "one run".
  - Planted fault: give the copies' arm a set without one exception; the check fails.
  - Done when: SC-007 has a result.
- [ ] **T012** [separate deliverable, after T001 and T005; may run beside the rest] The owner's own set. **Where: his private rules repository, never here.** Files there: the shortened rule files, `CLAUDE.md` and `AGENTS.md` sources, the documents that take the history, the ledgers, the comparison's findings. Here only sizes, counts and dates are recorded: they are handed to the owner of lane C for `DOC`. Test: `cli/test/rule_ledger.test.js` must be green first; the check itself is `cheaper rules compact check` on his files.
  - Who: a writer session and another session that did not write it. The second one approves; the writer does not.
  - Word for word: that repository's own hooks, tests, sync tool and skills are given with `--readers`, because there the sources themselves are edited and those readers will see the new text.
  - What it can do that the product cannot: the two `AGENTS.md` files (spec, "How 013 and 014 add up"). They are also read by other tools, so the comparison covers every tool that reads them.
  - 013 will see changed rules and may count them as new for 7 days. On the owner's machine 013 is to be used in `shadow`, so nothing changes; say so in the handoff.
  - Either edited in the source **or** swapped by the product, never both for one file.
  - Done when: 100% of source lines are in a ledger; 0 open findings; planted losses 5 of 5; that repository's own tests and sync check pass; the state before is a named commit there; one fresh session shows the loaded bytes and the billed first request before and after; the continuation check has passed with his real rules; the ratio is stated against 252,175 bytes, target met or missed; a scan of this repository finds none of his rule text.

| Requirement | Task | Requirement | Task |
|---|---|---|---|
| FR-001 | T007, T008 | FR-013 | T004 |
| FR-002, FR-003 | T007 | FR-014 | T002, T007 |
| FR-004, FR-005 | T003 | FR-015 | T002, T007 |
| FR-006 | T005 | FR-016 | T002, T004, T007 |
| FR-007 to FR-010 | T001 | FR-017, FR-018 | T002, T004, T006 |
| FR-011, FR-012 | T005 | FR-019 | T010 |
| FR-020, FR-021, FR-024 | T003 | FR-022, FR-023 | T009, T011 |
| FR-025 | T002, T005 | SC-001 to SC-009 | T001, T009, T011 |

## Analyze (self-run 2026-12-29, not an independent review)

`cheaper plan-score specs/014-rule-compaction`: 1.00, no findings. The score shows that the parts are written down, not that they are right.

**Found and fixed in the documents:**
- A rule that a project leaves out would have come back as a copy, for 013's entries and, found only in this pass, for entries the user made by hand (FR-016).
- Falling back through the settings file would have left a session without rules; it now goes through the file's contents (FR-014).
- Copies in `~/.cheaper` would have made deleting that folder a silent loss of every rule; they live in the config folder (FR-015).
- An `off` from one shell's variable would have removed the set for every session; only the stored choice does (FR-002).
- The kill switch does not reach a plain off/on plugin row today; this row gets it (FR-001, plan step 13).
- Keeping a repeated rule once across two files would lose it where the other file is left out (FR-010).
- The first count of planted faults (12) did not match T001 (14).
- The question before install, the restore and the limits did not cover the project settings files that FR-016 writes (FR-013, FR-016, FR-018, SC-008).
- The self-check tried the swap and not the freshness check, and a refused temp folder would have restored a good set (FR-017).
- T008 missed three pinned tests; found by reading the commits that brought in 010 and 013.
- The one-third target cannot be met for the whole measured session by the product alone; both ratios are shown (FR-021).

**Open, on purpose:**
- `unverified` until T009: a plugin's hook (the probes used a settings hook), the desktop app's window, Cowork, `resume`, `clear`, `compact`, subagents, Linux, the token cost of a build, how close a real set gets to one third.
- The strength-word table is English and `proposed`. It can miss a weakening that keeps a word of the class; that is what the comparison is for.
- Whether models behave the same with shorter rules is not measured (D2).
- The order "hook first, then instruction files" is seen in two program versions and promised by no document.
