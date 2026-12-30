# Step 4 review: 015 MCP diet (max effort)

- Reviewer: Claude Opus 5.6 (`spec-author-max`), effort max. It did not write the code or the spec.
- Reviewed commit: `e574c902` ("fix(013, 015): findings of the step 2 code review of both diets"), read at `983142bc` (origin/dev).
- Question of this pass: can the diet lose or wrongly restore a user's settings? It writes settings files and keeps undo records.
- The shared core (`diet_core.js`) and the shared parts of `uninstall.js` and `thrift.js` are reviewed in `specs/013-rule-diet/reviews/step4-checklist.md`; this file holds the MCP side.
- Rule: one line per item; tick it, write findings under it, commit and push before the next.

Severity: **P1** data loss, wrong restore or a false statement to the user about it; **P2** wrong behaviour the spec forbids; **P3** small or cosmetic.

## Inputs

- [ ] I1 `specs/015-mcp-diet/reviews/step2-checklist.md`: what was found, what was left open
- [ ] I2 `docs/plugin/2026-12-29-mcp-diet.md`, "Step 2 code review" and what is left open there

## Source

- [ ] S1 `cli/src/mcp_diet.js`: where servers are read from, per scope, and how a name is matched between settings, plugin and history
- [ ] S2 `cli/src/mcp_diet.js`: usage from the transcripts and the candidate decision (hook and agent servers, first use, minimum history)
- [ ] S3 `cli/src/mcp_diet.js`: applying (which file, which key, what is recorded) and undoing (what is put back, what is left alone)
- [ ] S4 `cli/src/mcp_diet.js`: keep, restore, status, off; unknown and ambiguous names
- [ ] S5 `cli/src/uninstall.js`: MCP diet on uninstall and purge
- [ ] S6 `cli/assets/plugin/hooks/thrift.js`: the MCP part of session start
- [ ] S7 `cli/assets/gateway/app/features.py` and `stores.json`: the switch and the store entries
- [ ] S8 `cli/src` callers: how `cheaper mcp` reaches the module (arguments, exit codes, output)

## Spec sections the change touches

- [ ] R1 User stories US1 to US4
- [ ] R2 FR-001 (the probe)
- [ ] R3 FR-002 to FR-006 (inventory and usage)
- [ ] R4 FR-007 to FR-012 (applying and undoing)
- [ ] R5 FR-013 to FR-017 (session start, switch, rest)
- [ ] R6 Edge cases
- [ ] R7 SC-001 to SC-006 and which test proves each
- [ ] R8 Out of scope, clarifications, definition of done; `tasks.md` and `plan.md` where they contradict the code

## Tests and documents

- [ ] T1 `cli/test/diet_review.test.js`: does each test fail without its fix (MCP side)
- [ ] T2 The other suites of the MCP diet at the reviewed commit: names and counts
- [ ] T3 Affected suites run at the pushed commit: counts read from the summary
- [ ] D1 `CHANGELOG.md` entry against the code
- [ ] D2 `docs/plugin/2026-12-29-mcp-diet.md` against the code

## Findings and fixes

Filled in as the items above are ticked.
