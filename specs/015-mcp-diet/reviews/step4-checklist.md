# Step 4 review: 015 MCP diet (max effort)

- Reviewer: Claude Opus 5.6 (`spec-author-max`), effort max. It did not write the code or the spec.
- Reviewed commit: `e574c902` ("fix(013, 015): findings of the step 2 code review of both diets"), read at `983142bc` (origin/dev).
- Question of this pass: can the diet lose or wrongly restore a user's settings? It writes settings files and keeps undo records.
- The shared core (`diet_core.js`) and the shared parts of `uninstall.js` and `thrift.js` are reviewed in `specs/013-rule-diet/reviews/step4-checklist.md` (findings G1 to G15, most of them reproduced through `cheaper mcp`); this file holds the MCP side (findings M1 and up).
- Rule: one line per item; tick it, write findings under it, commit and push before the next.

Severity: **P1** data loss, wrong restore or a false statement to the user about it; **P2** wrong behaviour the spec forbids; **P3** small or cosmetic.
Evidence: *real* = a small script against a temporary home produced it from an ordinary file state; *forced* = the state or the moment was made by hand; *read* = from the code only.

## Inputs

- [x] I1 `specs/015-mcp-diet/reviews/step2-checklist.md`: what was found, what was left open
  - Its F1 to F6, F8 to F10, F14, F16, F17 and F20 to F23 are fixed in the code; F11, F12, F15, F18 and F19 are written down as left.
  - **F13 (sizes) was fixed wrongly:** M1. F7 (the SC-006 counter) exists but counts a typed name as well as a call: M2.
  - No test at all for: `deniedMcpServers` and `mcp__name*` (F14), symlinked skill folders (F5), an unparsable settings file (F9), the takeover of a stale lock (F10), an entry of a plugin server being applied. See T1.
- [x] I2 `docs/plugin/2026-12-29-mcp-diet.md`, "Step 2 code review" and what is left open there
  - "Sizes are the largest announcement, not the sum" is false (M1). Not written down: the second look at the transcripts (FR-010) happens before the write lock is taken, so a call in the second or so between them still loses its server until the next typed name or `keep`. `restore --forget-missing` is missing from the Commands line. All under D2.

## Source

- [x] S1 `cli/src/mcp_diet.js`: where servers are read from, per scope, and how a name is matched between settings, plugin and history
  - Names only, longest known prefix, a shared or overlapping prefix is protected, an unknown definition is protected: correct as read. *Read*, P3, left: `~/.claude.json` or `.mcp.json` that cannot be read at that moment reads as "no servers", so their entries are taken back until the next sync (the safe direction).
- [x] S2 `cli/src/mcp_diet.js`: usage from the transcripts and the candidate decision (hook and agent servers, first use, minimum history)
  - Correct as read. M1, M2. *Read*, P3: M3 (an agent file with Windows line ends, or one that lists `plugin:<plugin>:<server>`, does not count as naming its server).
- [x] S3 `cli/src/mcp_diet.js`: applying (which file, which key, what is recorded) and undoing (what is put back, what is left alone)
  - The key per kind matches the probe's table; only added values are recorded; the user's own equal entry is not. A user's later duplicate of a recorded value goes with it on restore (*read*, P3, left). The rest is the shared core.
- [x] S4 `cli/src/mcp_diet.js`: keep, restore, status, off; unknown and ambiguous names
  - An unknown or ambiguous word is refused by `keep`, not by `unkeep` (G13). `keep` throws in a folder that cannot be written (G10). Names the user took out by hand (`declined`) are not shown by `status` (*read*, P3, left).
- [x] S5 `cli/src/uninstall.js`: MCP diet on uninstall and purge
  - Same code as the rule diet: G1, G8, G15.
- [x] S6 `cli/assets/plugin/hooks/thrift.js`: the MCP part of session start
  - Correct as read: one process for both diets, its own daily stamp, the line of at most 400 characters. The note under S7 of the rule diet's checklist holds here too.
- [x] S7 `cli/assets/gateway/app/features.py` and `stores.json`: the switch and the store entries
  - Match the code and the spec, including the corrected text of step 2.
- [x] S8 `cli/src` callers: how `cheaper mcp` reaches the module (arguments, exit codes, output)
  - G6, G7 and G10 are in the output and exit codes.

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

G1 to G15 are in the rule diet's checklist. "Open" is the state when the item was written; each line is updated when it is fixed.

| Id | Severity | Finding | Evidence | State |
|---|---|---|---|---|
| M1 | P2 | Sizes: a session that names a server three times counts it three times, and five tools announced together count only the longest name. The doc says "the largest announcement, not the sum". | real | open |
| M2 | P3 | The SC-006 counter "used afterwards" also counts a server whose name was only typed, while SC-006 asks for candidates **called** afterwards. It can only make the count higher, so the go-ahead it guards stays safe. | read | open |
| M3 | P3 | `mcpServers:` in an agent file with Windows line ends, or with a `plugin:<plugin>:<server>` name, is not read, so that server can become a candidate. | read | open |
