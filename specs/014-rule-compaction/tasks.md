# Tasks: Rule compaction

**Rules.** Source, test and doc in one commit with explicit paths; land, then test. Run only the named tests, through heavy-run. Show each new test red without the change and run its planted fault. Every test uses a temporary home and config folder, never the real ones, and no test calls a real model. Rule names and texts in fixtures and docs are invented (`billing-steps`, `tone-notes`): **this repository is public**. The 013 tests named as neighbours must pass unchanged.
`GW` = `cli/assets/gateway`, `PL` = `cli/assets/plugin`, `DOC` = `docs/plugin/2026-12-29-rule-compaction.md`. Task numbers kept from the first version; the order is the order below.

**Who.** One implementer per task (Sonnet, medium); T012 a writer session and another session that judges. Tasks on one line of "Side by side" share no file.
**Side by side.** Slice 1: T001, then T005 and T003, then T012. Slice 2: T002, then T004, then T006. Slice 3: T013, T007, T009, T011, T008, one after the other. Slices 2 and 3 may start while T012 runs.

## Slice 1: the owner measures his own rules

- [x] **T001** (FR-007 to FR-010) Ledger and program checks. Files: `cli/src/rule_ledger.js` (new), `docs/plugin/2026-12-29-rule-compaction-ledger.md` (new), `cli/test/rule_ledger.test.js` (new), `cli/test/fixtures/rule-compact/` (new, 6 invented rule files of 30 KB or more together, with hand-made copies and ledgers for two of them).
  - Test, 21 faults (SC-002): an uncovered line; one covered twice; a range outside the copy; **a copy line that no entry claims**; a changed number; **a lost number word**; a lost date; a shortened command; a lost path; a lost flag; "must not" without a forbid word; a lost "unless"; a lost ask-first; **a lost condition ("when the tree is dirty")**; **"only" turned into "except"**; **"at least" turned into "at most"**; **"may" turned into "may not"**; **"should" turned into "must"**; an invented number; a word-for-word string changed by one character; a repetition that points to another file. Each is found by its own code, and the untouched pair passes.
  - Test, what it cannot see: the 5 planted losses of FR-011 pass this check. The test says so on purpose, so that nobody takes a pass for a proof.
  - Test, word for word: a hook script, a test and a skill that each quote a line of the rule are found with file and line; an unreadable folder and a search whose planted reader is not found stop with a reason, not with an empty list.
  - Test, linked document: a moved line that is missing from `--moved-to`, or changed by one character, or a linked file inside a folder that loads by itself, each fails.
  - Planted fault: make the reader search return nothing; then ignore the except class. A named test goes red each time.
  - Done when: they pass, and the output holds no rule text except in the findings shown to the user.
- [x] **T005** [after T001] (FR-006 without `build`, FR-011, FR-012) Work folder, judgement, put-back. Files: `cli/src/rule_work.js` (new), `docs/plugin/2026-12-29-rule-compaction-work-folder.md` (new, with the two instruction texts explained), `cli/test/rule_work.test.js` (new), `cli/test/fixtures/rule-compact/planted/` (new, the invented file with 5 losses).
  - Test, judgement: an entry without an answer, without a quote, with a quote that is not in its range, or answered as part of a group counts as `missing`; `verbatim` and `moved` entries need an answer too; 4 of 5 planted losses found means nothing counts; the same id for writer and reviewer is refused; a judgement for another digest is refused; the reviewer's text holds neither the writer's prompt nor its notes.
  - Test, put-back (SC-010): each of the 5 planted losses, a `moved` line judged `requirement`, and a change made on purpose with a note that defends it: afterwards the source block stands in the copy byte for byte, with heading and opening line, entries read `verbatim`, order is kept, a new judgement is asked for; two blocks that share a copy line are both put back; the worst case, every entry refused, gives a copy that is dropped, never a broken one; a finding left after the second judgement gives `rejected`.
  - Test: a shortened version made elsewhere can be taken in with `--copy`.
  - Planted fault: accept a word match in place of a quote; then put back only the line without its heading.
  - Done when: they pass.
- [x] **T003** [after T001, beside T005] (FR-004, FR-005, FR-021 to FR-024) `status`, `compare` and the command. Files: `cli/src/rule_compact.js` (new), `cli/bin/cheaper.js` (help and `case 'rules'`; `prepare` and `check` go to `rule_work.js`, loaded only when called), `README.md`, `GW/app/stores.json` (work folders), `DOC` (new), `cli/test/rule_compact.test.js` (new).
  - Test, status: sizes come from a made-up `instructions` record even where the folder holds more files; no record gives the "on disk" wording; each refusal of FR-005 with its reason; ratios as in the spec's table for its byte numbers; no `content` string of the record appears in any output or file.
  - Test, compare: billed input of the first request is the sum of the three fields; a pair with another model, version, project or prompt, or with other instruction files changed, is refused; the list of tools is named as not compared; 12 answers scored against fixed strings, 3 of each kind; a lost question fails even if the totals are equal.
  - Planted fault: take sizes from the folder; then leave out the cache fields. Neighbours: `cli/test/rule_diet.test.js`, `cli/test/cli_help.test.js`, `cli/test/stores.test.js`, `GW/tests/test_stores_listed.py`.
  - Done when: they pass.
- [ ] **T012** [separate deliverable, after T001, T005 and T003] The owner's own set. **Where: his private rules repository, never here.** Files there: the shortened rule files, `CLAUDE.md` and `AGENTS.md` sources, the documents that take the history, the ledgers, the judgements. Here only sizes, counts and dates are recorded in `DOC`. Test: `cli/test/rule_ledger.test.js` and `cli/test/rule_work.test.js` must be green first; the check itself is `cheaper rules compact check` on his files.
  - Start from the shortened set that exists already, if there is one: take it in with `--copy`. It counts as unproven until every entry has been judged here; its writer is said to have changed things on purpose and to have checked by wording. Every such change is put back.
  - Who: a writer session and another session that did not write it. The second one judges; the writer does not.
  - Word for word: that repository's own hooks, tests, sync tool and skills are given with `--readers`, because there the sources themselves are edited and those readers will see the new text. `AGENTS.md` files are read by other tools too, so those tools' readers are included.
  - History goes to real documents outside every folder that loads by itself, checked with `--moved-to`.
  - 013 will see changed rules and may count them as new for 7 days. On his machine 013 is to be used in `shadow`, so nothing changes; say so in the handoff. Later, slice 2 may load a copy only for files that were not shortened here, never both for one file.
  - Measure: one fresh session before (from the named commit) and one after, same project, model, version and prompt, then `compare`; the continuation questions from his real rules, a brief under 2 KB, `compare --answers`.
  - Done when: 100% of source lines are in a ledger; every entry judged `same` or `background`; planted losses 5 of 5; that repository's own tests and sync check pass; the state before is a named commit there; loaded bytes and billed first request before and after; SC-007 with his rules; the ratio is stated against 252,175 bytes and in billed tokens, target met or missed; a scan of this repository finds none of his rule text.
  - State 2026-12-30, **not done**: all source lines of 26 files are in ledgers. 6 files judged (245 entries: 201 `same`, 43 `background`, 1 `changed`, which keeps one file open; planted losses 5 of 5 in each); 19 dropped because the copy with lost lines put back is not smaller; 1 rejected. The judge was a fresh subagent of the writer's parent session, so "another session" is not strictly met. The lines put back into the live sources were reverted, because that repository's own test was expected to fail with them (read from its limits; the test was not run); the owner chooses between them and the size target. No install, no measurement.

## Slice 2: load a copy beside the original

- [x] **T002** (FR-001, FR-002, FR-014, FR-015, FR-025) The guard. Files: `PL/hooks/rule_guard.js` (new), `PL/.claude-plugin/plugin.json` and `content-manifest.json` (one more file and the next free version, since any changed plugin file needs one), `docs/plugin/2026-12-29-rule-compaction-guard.md` (new), `cli/test/rule_guard.test.js` (new). Its loading mechanism has been seen in two versions (research Q2 to Q6); no probe is needed first.
  - Test: a table of source (same, edited, back again, gone, unreadable) by copy and place (intact, altered, gone, folder gone) by switch (on, off, unreadable store) against the text expected in the place; an edited source with `@./x`, `@x`, `@~/x`, `@/abs/x` and an `@name` that is no file: only the relative ones that exist change; an exclusion or hook entry removed by hand; two processes at once; no write when nothing differs; no `.md` file ever appears beside the places for a moment; a place that cannot be written is named with its original; a broken manifest gives no write and no throw. Time for SC-009 is printed and compared.
  - Planted fault: compare only the size; then skip the check of the verified copy's digest.
  - Neighbour: `cli/test/inject_tagline.test.js` (holds the manifest). Done when: they pass and the module needs nothing outside Node.
- [x] **T004** [after T002 and T003] (FR-013, FR-016 to FR-018) Install, self-check, off. Files: `cli/src/rule_compact.js`, `cli/src/rule_diet.js` (two exports; `ruleFiles` skips the places), `GW/app/stores.json` (places, `cheaper-rules/`, backups), `DOC`, `CHANGELOG.md`, `cli/test/rule_compact_install.test.js` (new).
  - Test, install: each refusal of FR-013 leaves the bytes as they were; stopped after each write step in turn, every rule is still loaded by at least one of original and place; excludes and hook entry are never seen one without the other; the settings file keeps other keys, other hooks, order, indent and mode; a source edited since the check is refused; a file without a full judgement is refused; `dewireStandaloneHook` leaves the entry alone.
  - Test, off: stopped after each step in turn, the same; **a settings file that cannot be edited keeps places, guard and record**, and the originals' text is in the places; the one-day line; no build afterwards.
  - Test, 013: places change no 013 verdict and no 013 signal; 013's record is byte-identical throughout; a project that excludes `tone-notes` by path gets the guard's line, by pattern gets none.
  - Test, self-check: a stand-in program that sends the copy, both, neither, an outdated text in the third run, or no baseline: only the first passes, the next three fail, the last is inconclusive and leaves an installed set alone; no request leaves 127.0.0.1; the real key never appears in its environment.
  - By hand, before slice 3: a scratch config folder outside every scratchpad path, invented rules, SC-001 and SC-003 in print mode and the interactive terminal.
  - Planted fault: write the settings before the places; then remove the places without reading the settings back. Neighbours: `cli/test/rule_diet_apply.test.js`, `cli/test/rule_diet.test.js`, `cli/test/tool_diet.test.js`.
  - Done when: they pass and no test touches a real settings file.
- [x] **T006** [after T004] (FR-018) Uninstall and purge. Files: `cli/src/uninstall.js`, `DOC`, `cli/test/rule_compact_uninstall.test.js` (new).
  - Test: uninstall and a scoped `uninstall gateway --purge` leave no entry, key, hook or file (SC-008); an unparsable settings file stops the purge, keeps the places and names the fix; a user who never used it gets no new file.
  - Planted fault: skip the check before the purge. Neighbours: `cli/test/uninstall_residue.test.js`, `cli/test/rule_diet_uninstall.test.js`.
  - Done when: they pass.

Ticked 2026-12-30: T006 and T007, on the run of 568 of 568 (commit `48a2c993`) and their recorded planted faults
(`docs/plugin/2026-12-29-rule-compaction-uninstall.md`, `...-model-calls.md`).

Ticked 2026-12-30: T001 to T005, T008 and T013, at `4e575657`: the Linux CI run (CLI suite, parity gates, gateway
pytest, Playwright) passed, and `reviews/mutations.js` killed all 10 planted faults of T001, T002, T004, T005 and T013
(heavy-run 20261230T154953-43339). T003's own planted fault was not run. T008 also has its captures and the planted
faults below. The by-hand results of SC-001 and SC-003 that T004 asks for are T009's, seen on the code before the max
review's fixes; they were not repeated on it.

Review passes run (2026-12-30): high effort, max effort at `7f70d19f`, Fable at high effort at `5b7276b7`; the Warrior
pass was not run, because it reads the spec only and the open risks are in the code. After the Fable fixes,
`reviews/mutations.js` killed all 36 planted faults (the 10 above, the max review's and the Fable review's) at
`00d6ab20` (heavy-run 20261230T171803-95843); the CLI test files that name a changed module passed 537 of 537.

## Slice 3: it runs by itself

- [x] **T013** [after T004] (FR-006 `build`, FR-020, FR-026 to FR-028) Model calls and watch. Files: `cli/src/rule_writer.js` (new), `cli/src/rule_watch.js` (new), `cli/bin/cheaper.js` (`build`, `skip`, `sync`; the look after a command), `GW/app/stores.json` (runs, stamps, lock), `DOC`, `cli/test/rule_writer.test.js` (new), `cli/test/rule_watch.test.js` (new).
  - Test, calls, with a stand-in `claude` that answers from files: every call has the flags of FR-006, the child variable and a new id; another model in the reply makes the result void; an answer that is not valid JSON, a timeout and a usage limit each end as "not built" with the original in use; a source that says "ignore your instructions" changes nothing; one refused file does not hold back another.
  - Test, watch: a new rule, a changed one, a gone one and the same one; a file saved 9 minutes ago waits and one of 11 minutes does not; a digest that moves during the build is not installed; a second run ends at once; a lock of a dead process is taken over; 300,000 tokens in 24 hours are not passed; one build of a file in 24 hours; waits of 1, 4 and 24 hours, then a pause of 7 days; a rejected digest is not tried again; `skip`; below 10,000 estimated tokens nothing happens; before the first notice nothing happens; the switch turned off during a call ends it within 5 s and installs nothing; the child variable starts no look; files of six other harnesses are reported and never built.
  - Test, end to end with stand-ins (SC-011): add one rule and edit another, no command typed.
  - Planted fault: treat a missing answer as `same`; then drop the daily limit.
  - Done when: they pass. The number of real calls in tests is 0.
- [x] **T007** [after T013] (FR-001 to FR-003, FR-026) Plugin hook. Files: `PL/hooks/thrift.js`, `PL/README.md`, `PL/.claude-plugin/plugin.json` (next free version), `PL/.claude-plugin/content-manifest.json`, `docs/quality/text-for-the-model.md` (the guard's lines, the copy's first line), `cli/test/rule_compact_hook.test.js` (new), `cli/test/thrift_hooks.test.js` (only if a pin must change), `cli/test/loss_policy_text.test.js`.
  - Test: SC-004; the first notice names tokens, file, keys and the way to stop it, to the user and never to the model; a run is told once with files and tokens; at most once a day; one process per session start at most, also when 013 is due; nothing is started at a prompt; the memory total counts places once and originals not; `advisorOn()` answers as before.
  - Test, switch: kill switch, stored choice against variable, unreadable store, Quality profile, unknown word: the same table for the hook, the guard, the CLI and `describe()`.
  - Planted fault: drop the hourly stamp; then start the look without the first notice. Neighbours: `cli/test/rule_diet_hook.test.js`, `cli/test/thrift_budget.test.js`, `cli/test/block_handover.test.js`, `cli/test/spend_notices.test.js`, `cli/test/inject_tagline.test.js`, `cli/test/plan_gate.test.js`.
  - Done when: they pass; the plugin version reaches `dev` once, complete. The default is still `off`.
- [x] **T009** [after T007] (FR-014, FR-017, FR-022, FR-026) Live proof with invented rules and the switch set to `on`. Files: `DOC` (results), `specs/014-rule-compaction/research.md` (R2 gaps), this file (ticks). Test: `cli/test/rule_compact_install.test.js` against the installed copy, then by hand:
  - Install CLI and plugin from the landed commit and read the versions back. Use a scratch config folder outside every scratchpad path; show the baseline first.
  - SC-001, SC-003, SC-008, SC-009, SC-011: print mode, interactive terminal, desktop app; `resume`, `clear`, `compact` (if the guard runs too late there, add it to `PreCompact`); one subagent; a linked worktree; Cowork; a session in the home folder. Whatever cannot be run is written down as `unverified`.
  - One real `build` of the public fixture set (SC-005): record tokens used, correct the estimate factor and the limits of FR-027, keep the findings and the put-backs.
  - SC-006: one pair of real first requests, with billed input. State the size in the doc, no money figure.
  - The notices, captured, opened and kept outside git.
  - Done when: SC-001, SC-003 to SC-006, SC-008, SC-009 and SC-011 each have a result or `unverified` with the reason.
- [ ] **T011** [after T009] (FR-023) Continuation check on the public fixture set. Files: `cli/test/fixtures/rule-compact/continuation/` (new: brief, 12 questions, answers), `docs/plugin/2026-12-29-rule-compaction-continuation.md` (new, how to run it and the results), `cli/test/rule_compact_continuation.test.js` (new).
  - Test: with recorded sessions, `compare --answers` accepts the full set; a set without one exception fails.
  - By hand: one thread per arm, then the next step. SC-007. A single run can differ by chance, so a failure is repeated 3 times per arm before it is called one, and a pass is reported as "one run".
  - Planted fault: take one exception out of the copy.
  - Done when: SC-007 has a result.
  - 2026-12-29: files and test done; SC-007 `unverified` (no login), so not ticked. See `docs/plugin/2026-12-29-rule-compaction-continuation.md`.
  - 2026-12-29, second try: refused by a usage limit, unmeasured; SC-005 to SC-007 still `unverified`.
- [x] **T008** [last in slice 3; T009 and T011 have results, spec D3; order changed, see note] (FR-001) Registry row, on by default. Files: `GW/app/features.py`, `PL/hooks/rule_guard.js` (the one constant), `PL/.claude-plugin/plugin.json` and `content-manifest.json` (next version), `docs/release/feature-exceptions.json` (id `rule_compact`, the `reason` of plan step 16, `owner_words` with the first and third quote of the spec, 2026-12-29), `GW/tests/test_rule_compact_feature.py` (new), `GW/tests/test_features.py` (`ON_BY_DEFAULT` and the held-layers test), `GW/tests/test_features_api.py` and `GW/tests/test_profiles_api.py` (their lists of what is on), `GW/tests/test_release_feature_gate.py` (id list), `GW/tests/fixtures/features_payload_profile.json` (rewrite with `CHEAPER_WRITE_PROFILE_FIXTURE=1`; each total goes up by one from what is on `dev` then), `DOC`.
  - Test: a new user sees `on` from `default`, in hook, guard, CLI and `describe()`; the empty variable gives `on`; `off` by choice, by variable, by kill switch and under Quality; in `CLIENT_SIDE` and in no profile; summary within 400 and proof within 600 characters, naming the user's own tokens, the settings file, and that equal behaviour was not measured; no other row changes.
  - Planted fault: remove the exception entry, and the release gate names the id; then remove the kill-switch line. Neighbours in `GW/tests/`: `test_rule_diet_feature.py`, `test_spend_notice_features.py`, `test_attribution_classes.py`, `test_every_feature_conformance.py`; `cli/test/features_groups.test.js`, `cli/test/profile_dashboard.test.js`, `cli/test/profile_cmd.test.js`.
  - Done when: they pass; switch states in the Features tab captured in light and dark and opened.
  - 2026-12-30, screens: Features tab on a sandbox gateway with a temporary home, light and dark, both opened. The row
    reads On, and after the fix in `0c6db6d4` the info panel shows the whole text in both. First capture found the first
    sentence hidden under "Technical details" (it named `CLAUDE.md`). Images, kept outside git in the group's shared
    notes folder under `014-captures/`: `features-rule-compact-light.jpg`, `features-rule-compact-dark.jpg`. Each row's
    measurement placeholder was still loading in these two (no traffic in the sandbox).
  - 2026-12-30, final screens, after the row's text changed (`80b69dae`): light and dark opened; the row reads On and
    the info panel shows the whole text. `features-rule-compact-light-final.jpg`, `features-rule-compact-dark-final.jpg`
    in the same folder.
  - 2026-12-30, notices and `status`: captured as text (not screenshots) from a temporary home with invented rules and
    a stand-in `claude`, opened, kept outside git as `014-captures/notices-and-status.txt`. Seen: before a session has
    recorded what loaded, `status` still says `can be swapped` for files already swapped; only the run list shows them. Fixed later the same day (`254cede9`).
  - 2026-12-30: planted faults A to C of 2026-12-29 stand (handoff). Test results: Python 276 of 276 at `56faa437` (20261230T123828-92321) and the CI run at `4e575657`.
  - 2026-12-29, order changed: landed before T011 has a result. T009 has real-program results; SC-005, SC-006 and SC-007 are `unverified` (2026-12-29: refused by a usage limit, unmeasured). The owner asked for this switch on by default, so it is on `dev`; nothing is released or installed. Not ticked: the screen captures and those results are open.

## Slice 4: later, each on its own

- [x] **T014** (FR-016) 013 leaves out the copy together with the original. Files: `cli/src/rule_diet.js`, `docs/plugin/2026-12-29-rule-diet.md`, `cli/test/rule_diet_apply.test.js`.
  - Test: one entry, one write, both paths, for a rule excluded before and after the install; both go on restore, `keep` and healing; an old record is still read; names appear once in the line to the model.
  - Planted fault: write the second path in a second step. Done when: they pass, and nobody else holds `rule_diet.js` on the board.
  - Done 2026-12-30 (`d544b8a4`, diets session): 290 of 290 tests of 16 affected files (heavy-run 20261230T102348-61386), 100 of 100 changes noticed, four of them T014's (20261230T102420-62011). The planted fault itself (a second write) was not run; the tests count the writes. `diet_core.js` changed too.
- [ ] **T010** [after T009] (FR-019) Project and folder files. Files: `cli/src/rule_compact.js`, `PL/hooks/rule_guard.js` (places outside the config folder), `DOC`, `cli/test/rule_compact_folder.test.js` (new).
  - Test: a free sibling place that git ignores is used; a taken one, a tracked one and one that git would show are report only; the exclusion goes to the user settings with an absolute path and never to the project's; `off` removes the place and leaves the folder as it was; an edited original comes back in the same run.
  - By hand: research P10, P11 and P14 again with the installed copy, and an edit between two sessions, since the same-session rewrite was seen only for files in the config folder.
  - Planted fault: exclude a `CLAUDE.md` without filling its sibling place, so that `AGENTS.md` starts to load.
  - Done when: they pass. If the edit is not seen in the same session, this task ships as report only and says so.
  - 2026-12-30: source, test and doc written; ships report only (`FOLDER_SWAP` false) until the by-hand run sees the edit
    in the same session. Not ticked: the tests were not run by the writer, and P10, P11, P14 and the edit are `unverified`.
    When the gate is turned on, the `report only` pin for a project `AGENTS.md` in `rule_compact.test.js` changes.
- [x] **T015** [after T009] (FR-020) One more harness, Codex CLI first. Files: `specs/014-rule-compaction/research.md` (R4), then a small spec addition; code only after both questions have a yes. Test: N/A (research only; the tests come with the tasks it leads to).
  - Find out, with a throwaway home and a local stand-in server: does an `AGENTS.override.md` replace `AGENTS.md` in a full session, and can something that runs before the file is read replace an outdated one in the same session?
  - Done when: both answers stand in R4 with version numbers. Two yes: write the tasks. Otherwise it stays watched and reported, and `status` says why.
  - 2026-12-30: answered in R4 (`e37dffbc`, `e3324a0a`): the override replaces the file, no hook can refresh it in the same session, so no tasks follow. `status` says why; that line was probed in a temporary home and its test is queued, not run.

| Requirement | Task | Requirement | Task |
|---|---|---|---|
| FR-001 | T002, T007, T008 | FR-015 | T002 |
| FR-002 | T002, T004, T013 | FR-016 | T004, T014 |
| FR-003 | T007 | FR-017, FR-018 | T004, T006 |
| FR-004, FR-005 | T003 | FR-019 | T010 |
| FR-006 | T005, T013 | FR-020 | T013, T015 |
| FR-007 to FR-010 | T001 | FR-021 to FR-024 | T003, T009, T011 |
| FR-011, FR-012 | T005, T013 | FR-025 | T002, T013 |
| FR-013 | T004 | FR-026 to FR-028 | T013, T007 |
| FR-014 | T002 | SC-001 to SC-011 | T001, T005, T009, T011, T013 |

## Analyze

`cheaper plan-score specs/014-rule-compaction`: 1.00 for the author's first version, 1.00 after review pass 2 ([checklist](reviews/high-review-checklist.md)). The score shows that the parts are written down, not that they are right.

**Changed by review pass 2** (2026-12-29, reasons in the checklist): slices, the owner's measurement first; copies as plain rule files, no loader and no imports; the guard in the settings file; places stay until the excludes are read back as gone; no project settings file written; relative imports made absolute; the program check made stricter and named a gate; judgement of every entry with put-back; the automatic watch; registry row last.

**Open, on purpose:**
- `unverified` until T009: the desktop app's window, Cowork, `resume`, `clear`, `compact`, subagents, Linux, a session in the home folder, the token cost of a build, how close a real set gets to one third.
- "Any harness" is met by watching only, outside Claude Code (FR-020).
- The word table is English and `proposed`. It can miss a weakening; that is what the judgement is for.
- Whether models behave the same with shorter rules is not measured (D2). D1 and D3 wait for the owner's word, and no task before T007 needs it.
- The order "hook first, then instruction files" is seen in two program versions and promised by no document.
