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

- [ ] B1 `cli/src/diet_core.js`, T014 part (`d544b8a4`)
- [ ] B2 `cli/src/rule_diet.js`, T014 part (`d544b8a4`)
- [ ] B3 `cli/src/diet_core.js`, step 4 fixes (`840d8709`, `7ccd4dab`, `e6af37c8`)
- [ ] B4 `cli/src/rule_diet.js`, step 4 fixes (`840d8709`)
- [ ] B5 `cli/src/mcp_diet.js`, step 4 fixes (`840d8709`, `4c235c66`)
- [ ] B6 `cli/src/uninstall.js`, all threads (`840d8709`, `51452cf9`, `4a26ba17`, `e5b5d3ab`): the diet
      parts, and whether another thread's change undid one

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
