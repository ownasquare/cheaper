# Step 5 review checklist: rule diet (013), MCP diet (015), and 014 T014

- **Pass:** review chain step 5, the gap between spec, source and test results.
- **Model:** fable. **Effort:** high.
- **Reviewed commit:** `d544b8a4` (= `origin/dev` when the review began).
- **Baseline:** step 4's reviewed commit `e574c902`. Only what changed since then is read, plus the
  spec sections those changes touch. Step 4 is not redone.
- **Written before anything was read** except the commit list (`git log --stat e574c902..HEAD`) that
  names the items below.
- **Test results this review may use:** at `27f1feb1` the mutation script noticed 88 of 88 changes; at
  `be239cae` CI on Linux ran the whole CLI suite (2,510 tests, one failure, belonging to spec 014).
  Results for `a7b48a31` and `d544b8a4` are queued: **unverified** here.
- **Not run by this review:** tests, the mutation script (except `--check`), builds. Any one-off node
  probe against a temporary HOME is named under the item that used it.

A resumed review starts at the first unticked line. A ticked line is redone only if its item changed.

## A. Inputs read first

- [x] A1 `specs/013-rule-diet/reviews/step4-checklist.md`
  - Read whole. G1 to G18 fixed except G14 (left, `thrift.js`, spec 014's file). Its T1 line says 88 of 88 at `27f1feb1`;
    that count is from before T014's four rows and before the "changed path" row was anchored on the new line.
- [x] A2 `specs/015-mcp-diet/reviews/step4-checklist.md`
  - Read whole. M1 and M3 fixed, M2 left. Nothing of it touches T014.
- [x] A3 `specs/013-rule-diet/reviews/blind-spots.md`
  - Read whole. Its answers are marked "read", so each is checked again under E5. The T014 design at its end is what
    B1 and B2 are compared with.
- [x] A4 `specs/013-rule-diet/reviews/step4-handoff.md`
  - Read whole. Still open from it: the install of the step 4 source, SC-006 of both specs, G14 not passed on to the
    spec 014 thread, the owner's decision on the switches.

## B. Source changed since `e574c902`

- [x] B1 `cli/src/diet_core.js`, T014 part (`d544b8a4`)
  - Three lines of `reconcile` changed: a name that lost one entry loses all its entries (`lost`), `asked` is a set per
    name, and a copy is added only beside an entry that is Cheaper's (`mine`). Read against the design in
    `blind-spots.md`: it is what was designed.
  - The one direction that loses something is a copy's path left in a project's file after the record let go of it:
    with compaction installed the original is excluded for the user, so that rule would load nowhere in that project,
    and `restore` would say "restored". Followed through every way an entry leaves the record (`removeEntries` with
    `retain`, `removeEverywhere`, `--forget-missing`, the rollback of a failed write, a `pending` record, `adopt` and
    `moveEntry`): none drops a copy from the record while its path stays in the file. Probe P1 below shows five of them.
  - These lines run for the MCP diet too. Its record holds one entry per name except between the two writes of one
    `reconcile` (a server that changed its kind), so `lost` and the set change nothing there (*read*). No MCP test
    holds them; the four T014 rows and the "changed path" row do, all through the rule diet.
  - *Read*, P3, left: `retain` drops a name whose own path went while its copy stayed. No caller asks for that (a
    name's entries are always dropped together), so it is not reachable today.
- [x] B2 `cli/src/rule_diet.js`, T014 part (`d544b8a4`)
  - `items`, `retain`, `add`, `copyPaths` and the `held` names in `reconcile`. The copy's path is built as
    `rule_compact.js` builds it (`placeOf`: `<config>/rules/cheaper-compact/rules/<name>.md`), read in both files; no
    test ties the two together (see C1). The guard (`rule_guard.js`, read only) says nothing for an original whose
    place is left out too, which is what FR-016 wants.
  - Probe P1 (a one-off node script against a temporary home, about 20 calls of the module, git replaced by a stub that
    fails at once because the projects are no repositories; nothing installed, no switch touched):
    1. two rules with copies, `keep` one: the other keeps its copy on record, and `restore` then leaves no file. Right.
    2. a `pending` record that holds a copy the file never got: the next sync writes both paths, declines nothing. Right.
    3. the write fails while a copy joins an older record: the record is as before, no temporary file stays. Right.
    4. a manifest that is not JSON: nothing is written, the copy stays. Right. A manifest that parses but has no usable
       `sources`: the copy's path is taken out of the project. **S2.**
    5. a renamed project is restored with both paths; `--forget-missing` names all three paths. Right.
    6. a rule in a subfolder gets its copy's path. Right. A rule called `constructor`: **S1.**
  - **S1, P3, real, since T014.** `a.copies[n]` and `held[name]` read inherited properties. For a rule file called
    `constructor.md` (or `toString`, `valueOf`, `hasOwnProperty` ...) the record then "holds" a second entry whose
    value is a function, which is never in the settings file: the next sync takes the rule's exclusion back and
    stores the name as deleted by the user, so it is never left out again until `unkeep`. With a compaction record
    that cannot be read the same name makes every addition in the project be refused ("glob characters"). The safe
    direction (the rule loads; nothing of the user's is written or lost), but a false entry in `declined`.
  - **S2, P3, real.** The comment says "A record of compaction that cannot be read changes nothing", and
    `rule_compact.readRecord` calls a manifest without usable `sources` unreadable and touches nothing. The diet read
    such a manifest as "no copies" and took the copies' paths out, so the copies load again in projects that left the
    rule out (tokens, no loss).
- [x] B3 `cli/src/diet_core.js`, step 4 fixes (`840d8709`, `7ccd4dab`, `e6af37c8`)
  - Not reviewed again (step 4 wrote and held them). Asked only: did each survive `d544b8a4` and the merges? The file
    was read whole at `d544b8a4`; `step4-mutations.js --check` finds each of its 100 anchors exactly once, 58 of them in
    this file's fix lines. T014 changed only the three lines under B1. Yes.
- [x] B4 `cli/src/rule_diet.js`, step 4 fixes (`840d8709`)
  - Survived: `findRule`, `unkeep` refusing a name that is not kept, `adopt` in `report`, `declined` kept past 90
    days, the shared `said` and `printSync`. T014 did not touch them.
- [x] B5 `cli/src/mcp_diet.js`, step 4 fixes (`840d8709`, `4c235c66`)
  - Survived; no commit after `4c235c66` touches the file. M1 and M3 as step 4 left them.
- [x] B6 `cli/src/uninstall.js`, all threads (`840d8709`, `51452cf9`, `4a26ba17`, `e5b5d3ab`): the diet
      parts, and whether another thread's change undid one
  - G1 (the CLI stays while a diet could not restore), G8 (the switch is still on) and the purge refusal are all there.
    `e5b5d3ab` (spec 016) changed `uninstallHook` only. The order is diets, then rule compaction, then plugin and CLI:
    with T014 either order is right, because the diet's restore takes both paths out whether or not the copy still
    exists, and compaction's restore writes the user's settings file, never a project's.

## C. Tests changed since `e574c902`

- [x] C1 `cli/test/rule_diet_apply.test.js`, the T014 tests (`d544b8a4`): could each have failed?
  - The five tests read as able to fail: each has an assertion on the file's paths that a missing copy or a second
    write breaks, and four rows of the mutation script name them (noticed 4 of 4, as C5 reports).
  - What they did not hold: a name that stays on record keeping its copy (`retain`), a compaction record that cannot be
    read, a rule in a subfolder, `--forget-missing` naming the copy. Four tests added (F1).
  - Their manifest is built by hand as `{sources}` only, a shape `rule_compact.readRecord` calls broken, and `place()`
    is a third copy of the path formula. `rule_compact.js` exports no `placeOf`, and a test over a real install needs
    its work folders: left for spec 014 (G1 below, "reported").
- [x] C2 `cli/test/diet_step4.test.js` (`840d8709` to `ce3b95d2`)
  - Not reviewed again. No commit after `ce3b95d2` touches the file, and no T014 line is one of its subjects except the
    "changed path" test, whose mutation row was moved to the new line in `d544b8a4` (anchor found once).
- [x] C3 `cli/test/diet_review.test.js`, `cli/test/rule_diet_hook.test.js` (changed lines only)
  - `diet_review`: the test that only searched `uninstall.js` for a text is gone (step 4 replaced it by one that runs
    the uninstall), one `--forget-missing` check added. `rule_diet_hook`: `be239cae` added the `--restore-only`
    check; `90d42000` (spec 016) added its own line to the expected text and one variable to the cleared set. Neither
    weakens a diet assertion.
- [x] C4 `specs/013-rule-diet/reviews/step4-mutations.js`: rows against the source at `d544b8a4`
      (`--check` only), and which T014 lines have no row
  - `--check` at `d544b8a4`: 100 rows, every anchor found exactly once. That shows the lines are there, not that a test
    notices them.
  - T014 lines without a row at `d544b8a4`: the copy kept by `retain`, the copy branch of `add`, the `!r.ok` branch of
    `copyPaths`, and the three conditions of `held` (not healed, same path, same digest). Rows added for the first
    three and for "not healed", plus the subfolder join and the two fixes: 108 rows, `--check` finds each once.
  - Still without a row or test: `held`'s "same path" and "same digest". They matter only for a rule that changed, or a
    config folder that moved, while the history cannot be judged; then the old exclusion is taken back and none is
    added (*read*).
- [x] C5 Test results on hand against the commits they cover; what is unverified
  - `27f1feb1`: mutation script, 88 of 88 noticed. `be239cae`: CI on Linux, 2,510 tests, one failure of spec 014.
    Step 4's checklist also records 93 tests green and 8 of 8 at `a7b48a31` (run 20261230T095613-72519); this review did
    not see that log.
  - T014 at `d544b8a4`: when this review began no run had a result. While it ran, the coordinating session recorded
    two (`b10adf81`, in `specs/014-rule-compaction/tasks.md`): 290 of 290 tests of 16 affected files (heavy-run
    20261230T102348-61386) and 100 of 100 changes noticed, four of them T014's (20261230T102420-62011). Taken from
    that line; this review did not see the logs. Not covered by them: the other 23 of step 4's 39 affected files after
    the change to `diet_core.reconcile`, and CI on Linux at that commit.
  - **Unverified: this review's commit `8fafedc6`.** Its four tests and eight rows are written and not run. What stands
    in for a run until then is probe P2 (F1).

## D. Spec sections the changes touch

- [x] D1 `specs/014-rule-compaction/spec.md` FR-016 and `tasks.md` T014, against B1, B2 and C1
  - FR-016: "013 writes the copy's path beside the original's in its own entry, in one write, so both go and come back
    together": the source does that, also for an exclusion older than the install (one write when the copy joins, one
    when it leaves). "013 MUST never judge the places as rules": `ruleFiles` skips `rules/cheaper-compact`. Holds.
  - FR-016 does not say what happens between the install and each project's next sync (the copy loads there and the
    guard says so), nor after a CLI downgrade. Both are now in the rule diet's doc. `tasks.md` T014 was
    unticked and its file list left out `cli/src/diet_core.js`; the coordinating session ticked it and added that
    in `b10adf81`.
- [x] D2 `specs/013-rule-diet/spec.md` and `plan.md`, the sections changed since `e574c902`
  - Step 4's changes (FR-014, FR-016, FR-020, edge cases, the record in `plan.md`) match the source.
  - Gap: FR-010 said "the absolute path of each candidate" and the plan's record had no `copies`, so 013's own spec
    did not know the second path T014 writes. Both corrected in `8fafedc6`.
  - G14 is no longer waiting: spec 014 fixed it in `03a9b853` (plugin 0.5.27). Not reviewed here (`thrift.js`).
- [x] D3 `specs/015-mcp-diet/spec.md` and `plan.md`, the sections changed since `e574c902`
  - FR-012, FR-014, the edge case on moved projects and plan step 8 match the source. T014 changes nothing the MCP
    spec promises (B1).
- [x] D4 User-facing documents that describe the diets (do they say what the source now does?)
  - `docs/plugin/2026-12-29-rule-diet.md` had the T014 section; added: an unusable record, the time until the next
    sync, `uninstall rule-compact` alone, and a "Step 5 review" section. `CHANGELOG.md` had no word of T014: one
    sentence added to the diets' entry. The MCP diet's doc needs no change.

## E. The questions that matter most (data loss, a wrong or false restore)

- [x] E1 Every write to `.claude/settings.local.json`: unknown keys kept, a failed write leaves the old
      file, nothing written when nothing changed
  - Two writers, `reconcile` (add) and `removeEntries`, both through `writeSettings`: backup, temporary file, a
    last comparison with the text read, rename; the object written is the one parsed, so every other key stays. T014
    adds no writer and no key. A copy joining a held exclusion is one write, a second sync none (tests count the
    renames; probe P1.3 shows the rollback).
  - *Read*, P3, left, older than T014: a process that dies between the settings write of a removal and the save of the
    record leaves entries on record that are no longer in the file, and the next sync takes them for deleted by the
    user (`declined`). Additions are marked `pending` for this; removals are not. The safe direction: the rule loads.
- [x] E2 The undo record after T014: what restore brings back when a compaction copy and its original
      were left out together, and when one of the two changed or vanished in between
  - Restore, `keep`, the switch off, uninstall and `--forget-missing` all go through `diet.items`, which lists both
    paths under one name, so both leave in one write. A copy whose file is gone (compaction restored or dropped the
    source) is still taken out of the project's file. A line the user removed by hand takes the other with it at the
    next sync and the name is not added again. A user's own line for the rule gets no copy and is not touched.
  - The one case with a loss is the known one: a CLI from before T014 restores the rule's path and leaves the copy's.
    If that restore empties the record, a later CLI finds the copy's path in the file, takes it for the user's own and
    never records it, so with compaction installed that rule stays out of that project until the line is deleted by
    hand. *Read*, P3, left: only after a downgrade; the doc says so. A newer CLI could only heal it by removing a line
    it has no record of, which FR-014 forbids.
- [x] E3 A restore that reports success without having put the user's own values back (false restore)
  - None found in what changed. `restored` is said only after `removeEntries` returned without a reason, and that
    function now removes the copies with the rules. Step 4's cases (G2, G5, G6, G17, G18) were not run again; their
    lines are unchanged.
- [x] E4 Uninstall: the way back is kept, and nothing of the user's is removed
  - As B6. `uninstall rule-compact` alone leaves a copy's path in a project's file until that project's next sync or
    a restore; it is on record and names no file, so nothing is lost. Now in the doc.
- [x] E5 The blind-spot questions (A3): each answered in source, or named open
  - Read again against the source after T014: two runs at once, the off switch, uninstall, Windows and Linux hold as
    written. Two config folders on one project: the copy follows its rule in both directions (both paths are under the
    config folder, so both change). The older CLI: E2. A read-only settings file and a very long path: unchanged, left
    as written there. One answer to add: a rule named like a built-in property (S1), which no one had asked.

## F. Fixes made by this review

- [x] F1 Each finding fixed, with the test that fails without the fix, and the mutation row if an
      anchored line changed
  - `8fafedc6`: S1 and S2 in `cli/src/rule_diet.js` (`ownOf`, `copyPaths`), four tests in
    `cli/test/rule_diet_apply.test.js`, eight rows in `step4-mutations.js` (seven in that commit, one after), the doc,
    `CHANGELOG.md`, 013's FR-010 and the record in its plan. No anchored line changed: `--check` finds all 108.
  - **The tests were not run** (this review may not). Probe P2 ran the bodies of the four tests as a plain script
    against a temporary home, git calls answered in the process:
    - on the source of `d544b8a4`: "cannot be read" fails at `{"sources": []}` (S2); "built-in property" fails in
      both halves (one write instead of none; "a rule path has glob characters") (S1);
    - on the fixed source: all four pass.
    "Keeping another rule" and "subfolder" hold what was right and had no test: probe P1 (cases 1, 5 and 6) showed
    the same states on the source of `d544b8a4`.
  - To run, by the session that runs tests: `node --test cli/test/rule_diet_apply.test.js`, the 39 affected files of
    step 4's handoff, and `node specs/013-rule-diet/reviews/step4-mutations.js --only 'T014|S1|S2|changed path'` on a
    throwaway copy (13 rows).

## G. Closing

- [x] G1 Findings by severity and state, what was not checked, and whether a Warrior Army Core pass
      is worth running

| Id | Severity | Finding | Evidence | State |
|---|---|---|---|---|
| S1 | P3 | A rule file named like a built-in property (`constructor.md`) loses its exclusion at the next sync once a record holds a copy, and its name is stored as deleted by the user; with an unreadable compaction record it makes every addition in the project be refused. Since T014. | real (probes P1.6, P2) | fixed, `8fafedc6` |
| S2 | P3 | A compaction record that parses but has no usable `sources` takes the copies' paths out of the project, against the code's own comment and against how `rule_compact.js` treats that record. | real (probes P1.4, P2) | fixed, `8fafedc6` |
| S3 | P3 | T014 lines no test held: the copy kept by `retain`, the unreadable-record branch, the subfolder join, `--forget-missing` naming a copy, the copy branch of `add`. A lost `retain` line would be the loss this review looked for (a copy's path in the file, not on record). | read | fixed: four tests, eight rows, `8fafedc6` and `146ae263`; not yet run |
| S4 | P3 | 013's FR-010 and the record in its plan did not know the copy's path; `CHANGELOG.md` did not mention T014. | read | fixed, `8fafedc6` |
| S5 | P3 | After a CLI downgrade and a restore by the older CLI, a copy's path can stay in a project's file with no record; a newer CLI takes it for the user's own. | read | left: needs a downgrade; in the doc; healing it would remove a line that is on no record (FR-014) |
| S6 | P3 | A process that dies between the settings write of a removal and the save of the record makes the next sync store those names as deleted by the user. Older than T014. | read | left: the safe direction; `unkeep` undoes it |
| S7 | P3 | Nothing but reading ties the copy's path here to `placeOf` in `rule_compact.js`; the T014 tests build the manifest by hand. | read | reported to spec 014 (its files) |
| S8 | P3 | `held`'s "same path" and "same digest" conditions have no test or row. | read | left |

No P1 and no P2: no way was found in the changes since step 4 to lose a user's setting, to leave an entry with no way
back, or to say "restored" when it was not, on a CLI that is not older than the record.

**Not checked**
- No test, mutation run or build was run by this review. The four tests and eight rows of `8fafedc6` and `146ae263`
  have no result; the runs at `a7b48a31` and `d544b8a4` are taken from the lines that record them, their logs unseen.
- Step 4's own findings were not gone through again, and the fix of G14 (`thrift.js`, `03a9b853`) was not read.
- `rule_compact.js`, `rule_guard.js` and `thrift.js` were read only for what the diet depends on, not reviewed.
- That Claude Code leaves a copy out when its absolute path is in a project's `claudeMdExcludes` rests on spec 014's
  research (Q8) and on 013's hand proof for rule paths; no session was started here. SC-006 of both specs stays open.
- Windows, the gateway and the browser tests. Nothing was installed and no switch was touched. The repository tracks
  no ESLint configuration, so the changed files were only parsed with `node --check`.

**A Warrior Army Core pass?** Yes, a narrow one, after the queued runs have results. Not for the two diets as a whole:
step 4 at max effort and this pass agree, and the remaining findings are P3. For FR-016 as it now stands: it is a
short contract between two specs kept by two threads (the manifest's `sources` keys, the place of a copy, who takes a
path out and when), the only place where one feature's file decides what the other writes into a user's project, with
one known way to lose a rule (S5) and no test over both ends (S7). The pass should read spec 014 FR-016 with 013's
FR-010 to FR-014 and judge whether the contract says enough, above all what a reader of the record may assume about
`copies`. If it cannot judge that from the spec text alone, it should say so and not count.

## H. Runs after the review (2026-12-30, session under the coordinator)

These replace the "not run" lines above for `8fafedc6` and `146ae263`.

- Mutation rows `T014|S1|S2|changed path|cli takes compaction|G1 |G8 ` at `2564d810`: source 93 tests, 0 red;
  17 of 17 changes noticed (heavy-run 20261230T123820-91033). All 110 rows were not run in one pass; 100 of 100
  were noticed at `d544b8a4`.
- CI on Linux at `f170c8a8` (run 52835526228): 2,598 tests, 2,596 pass, 1 fail. The T014 tests (the reviewer's four
  among them), the both-ends test and the two `uninstall cli` tests pass. The failure is
  `cli/test/rule_compact_hook.test.js:144`, "the switch: hook, guard and CLI give the same answer", not a diet test.
  CI (Windows) at the same commit passed.

## I. S8 and the planted faults of T001 to T005

- S8 has a test now: "an exclusion that cannot be judged is not added again after the rule changed or the config
  folder moved" (`cli/test/rule_diet_apply.test.js`), with the rows `held same digest` and `held same path`.
- `step4-mutations.js` has one row for each planted fault that `tasks.md` names (`T001` to `T005`); it can now run a
  pytest file for `T005`. Results are recorded in `tasks.md` when the run is in.
