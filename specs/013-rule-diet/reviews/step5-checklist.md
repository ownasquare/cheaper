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

- [ ] C1 `cli/test/rule_diet_apply.test.js`, the T014 tests (`d544b8a4`): could each have failed?
- [ ] C2 `cli/test/diet_step4.test.js` (`840d8709` to `ce3b95d2`)
- [ ] C3 `cli/test/diet_review.test.js`, `cli/test/rule_diet_hook.test.js` (changed lines only)
- [ ] C4 `specs/013-rule-diet/reviews/step4-mutations.js`: rows against the source at `d544b8a4`
      (`--check` only), and which T014 lines have no row
- [ ] C5 Test results on hand against the commits they cover; what is unverified

## D. Spec sections the changes touch

- [ ] D1 `specs/014-rule-compaction/spec.md` FR-016 and `tasks.md` T014, against B1, B2 and C1
- [ ] D2 `specs/013-rule-diet/spec.md` and `plan.md`, the sections changed since `e574c902`
- [ ] D3 `specs/015-mcp-diet/spec.md` and `plan.md`, the sections changed since `e574c902`
- [ ] D4 User-facing documents that describe the diets (do they say what the source now does?)

## E. The questions that matter most (data loss, a wrong or false restore)

- [ ] E1 Every write to `.claude/settings.local.json`: unknown keys kept, a failed write leaves the old
      file, nothing written when nothing changed
- [ ] E2 The undo record after T014: what restore brings back when a compaction copy and its original
      were left out together, and when one of the two changed or vanished in between
- [ ] E3 A restore that reports success without having put the user's own values back (false restore)
- [ ] E4 Uninstall: the way back is kept, and nothing of the user's is removed
- [ ] E5 The blind-spot questions (A3): each answered in source, or named open

## F. Fixes made by this review

- [ ] F1 Each finding fixed, with the test that fails without the fix, and the mutation row if an
      anchored line changed

## G. Closing

- [ ] G1 Findings by severity and state, what was not checked, and whether a Warrior Army Core pass
      is worth running
