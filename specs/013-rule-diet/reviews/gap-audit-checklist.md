# Gap audit of specs 013 (rule diet) and 015 (MCP diet)

- **Reviewer:** Claude Opus 5.6, high effort, a fresh reviewer that wrote neither spec nor code.
- **Reviewed commit:** `3695033f` (origin/dev on 2026-12-31). The checklist was only on worktree `wt/diets-gap` at `5ed9d801`. Continue it against the current `origin/dev`, and say so on the first ticked line.
- **Question:** what do the two specs, their plans, tasks and earlier reviews promise that the code does not do, and where
  can the code lose data, act without consent or go untested?
- **Method:** reading only. No test was run by this review, no switch was turned on, nothing was installed. A line marked
  *inferred* follows from reading and was not run; *unverified* was not checked at all.
- **Resume rule:** start at the first unticked line. Redo a ticked one only if that item changed.
- **Severity:** P0 loses data or acts without consent in normal use; P1 does so in a plausible case; P2 wrong result or a
  broken promise; P3 narrow case or missing test; P4 wording.

## A. Documents

- [ ] A1 `specs/013-rule-diet/spec.md`
- [ ] A2 `specs/013-rule-diet/plan.md`, `tasks.md`, `checklists/requirements.md`
- [ ] A3 `specs/013-rule-diet/reviews/step2-checklist.md`, `blind-spots.md`
- [ ] A4 `specs/013-rule-diet/reviews/step4-checklist.md`, `step4-handoff.md`, `step4-mutations.js`
- [ ] A5 `specs/013-rule-diet/reviews/step5-checklist.md`
- [ ] A6 `specs/015-mcp-diet/spec.md`
- [ ] A7 `specs/015-mcp-diet/plan.md`, `tasks.md`, `checklists/requirements.md`
- [ ] A8 `specs/015-mcp-diet/reviews/step2-checklist.md`, `step4-checklist.md`
- [ ] A9 `docs/plugin/2026-12-29-rule-diet.md`, `2026-12-29-mcp-diet.md`, plugin `README.md`

## B. Code

- [ ] B1 `cli/src/diet_core.js`
- [ ] B2 `cli/src/rule_diet.js`
- [ ] B3 `cli/src/mcp_diet.js`
- [ ] B4 `cli/src/uninstall.js`
- [ ] B5 `cli/bin/cheaper.js` (the diet commands)
- [ ] B6 `cli/assets/plugin/hooks/thrift.js` (diet parts; another owner's file, report only)
- [ ] B7 `cli/src/rule_ledger.js`, `rule_compact.js`, `rule_watch.js`, `tool_diet.js` (only where they meet the diets)
- [ ] B8 `cli/assets/gateway/app/features.py`, `stores.json` (diet rows)

## C. Tests

- [ ] C1 `diet_core.test.js`, `diet_review.test.js`, `diet_step4.test.js`
- [ ] C2 `rule_diet.test.js`, `rule_diet_apply.test.js`, `rule_diet_hook.test.js`, `rule_diet_uninstall.test.js`
- [ ] C3 `mcp_diet.test.js`, `mcp_diet_apply.test.js`, `mcp_diet_hook.test.js`, `mcp_diet_probe.test.js`,
      `mcp_diet_uninstall.test.js`, `mcp_diet_rig.js`
- [ ] C4 `test_rule_diet_feature.py`, `test_mcp_diet_feature.py`
- [ ] C5 code branches with no test that could fail

## D. Cross-checks

- [ ] D1 every earlier review finding, M2 and "Left open on purpose" included, against today's code
- [ ] D2 every requirement and acceptance criterion of 013 against code and test
- [ ] D3 every requirement and acceptance criterion of 015 against code and test
- [ ] D4 data loss: write order, crash points, backups, restore
- [ ] D5 consent: a file changed or a switch turned on that the user did not ask for
- [ ] D6 path or symlink escape
- [ ] D7 races between the hook, the CLI and other writers
- [ ] D8 corrupt or missing state file
- [ ] D9 the config folder moved or relocated by its environment variable
- [ ] D10 non-macOS paths
- [ ] D11 spec or task text that is now false

## Findings, ranked

(filled in at the end)
