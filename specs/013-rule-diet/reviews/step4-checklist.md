# Step 4 review: 013 rule diet (max effort)

- Reviewer: Claude Opus 5.6 (`spec-author-max`), effort max. It did not write the code or the spec.
- Reviewed commit: `e574c902` ("fix(013, 015): findings of the step 2 code review of both diets"), read at `983142bc` (origin/dev), so the later changes of spec 014 to `uninstall.js`, `rule_diet.js`, `diet_core.js` and `thrift.js` are read too, and reported instead of edited.
- Question of this pass: can the diet lose or wrongly restore a user's settings? It writes settings files and keeps undo records.
- The shared core (`diet_core.js`) and the shared parts of `uninstall.js` and `thrift.js` are reviewed here; `specs/015-mcp-diet/reviews/step4-checklist.md` holds the MCP side.
- Rule: one line per item; tick it, write findings under it, commit and push before the next.

Severity: **P1** data loss, wrong restore or a false statement to the user about it; **P2** wrong behaviour the spec forbids; **P3** small or cosmetic.

## Inputs

- [ ] I1 `specs/013-rule-diet/reviews/step2-checklist.md`: what was found, what was left open
- [ ] I2 `docs/plugin/2026-12-29-rule-diet.md`, "Step 2 code review" and what is left open there

## Source

- [ ] S1 `cli/src/diet_core.js`: reading and writing a settings file (missing, empty, invalid, symlink, mode, races)
- [ ] S2 `cli/src/diet_core.js`: the undo record (when it is saved, what it holds, away or renamed project, moved folder)
- [ ] S3 `cli/src/diet_core.js`: the lock (owner, stale lock, release, two sessions at once)
- [ ] S4 `cli/src/diet_core.js`: usage history reading (unlistable, unreadable, truncated, limits) and the candidate decision
- [ ] S5 `cli/src/rule_diet.js`: inventory, candidates, apply, restore, keep, status, off
- [ ] S6 `cli/src/uninstall.js`: rule diet on uninstall and purge, order with rule compaction (commits `480a3181`, `51452cf9`)
- [ ] S7 `cli/assets/plugin/hooks/thrift.js`: the diet part of session start
- [ ] S8 `cli/assets/gateway/app/features.py` and `stores.json`: the switch and the store entries
- [ ] S9 `cli/src` callers: how `cheaper rules` reaches the module (arguments, exit codes, output)

## Spec sections the change touches

- [ ] R1 User stories US1 to US4
- [ ] R2 FR-001 and FR-002 (inventory)
- [ ] R3 FR-003 to FR-009 (usage and judgement)
- [ ] R4 FR-010 to FR-015 (applying and undoing)
- [ ] R5 FR-016 to FR-020 (session start, switch, rest)
- [ ] R6 Edge cases
- [ ] R7 SC-001 to SC-006 and which test proves each
- [ ] R8 Out of scope, clarifications, definition of done; `tasks.md` and `plan.md` where they contradict the code

## Tests and documents

- [ ] T1 `cli/test/diet_review.test.js`: does each test fail without its fix (rule side and core)
- [ ] T2 The other suites of the rule diet at the reviewed commit: names and counts
- [ ] T3 Affected suites run at the pushed commit: counts read from the summary
- [ ] D1 `CHANGELOG.md` entry against the code
- [ ] D2 `docs/plugin/2026-12-29-rule-diet.md` against the code

## Findings and fixes

Filled in as the items above are ticked.
