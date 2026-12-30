# Max review checklist: 016 script runs on the cheapest model

- **Pass**: review chain step 4 (max effort, of what was built and its test results).
- **Model and effort**: Claude Opus 5.6, max.
- **Reviewer**: an independent `spec-author-max` agent. It did not write the spec or the code.
- **Reviewed commit**: `79ab9aca` (`origin/dev` when the review started, 2026-12-30).
- **Order**: this file was written before any spec or code file was read. A resumed review starts at
  the first unticked line, and redoes a ticked one only if that item changed.
- **Not run here**: test suites. The parent routes every run to a test-runner session. Small read-only
  probes of one function with a temporary home are marked `probe`.
- **Already known, not reported again**: the CLI profile fixture drift (fixed in `53ca84f9`), the
  `rule_guard.test.js` failure (fixed on `dev` by `48a2c993`).
- **With the parent, not judged here**: `tests/e2e/features-tab.spec.js`, the live run T008, the
  screenshots, desktop T010, npm T011.

Severity: P1 breaks a promise a user can see or spends money wrongly; P2 a wrong or missing behaviour
in a real but narrower case; P3 a test or doc gap; P4 wording.

## Documents

- [ ] D1 `spec.md`: requirements, edge cases, success criteria, Reviews table
- [ ] D2 `plan.md`: contracts and landing order match what was built
- [ ] D3 `tasks.md`: every task's files, test and done condition match what landed
- [ ] D4 `reviews/high-checklist.md`: what it settled, so it is not redone; were its findings applied
- [ ] D5 `docs/plugin/2026-12-29-script-runner.md`: Results are true and match the code
- [ ] D6 the list of commits that built 016 and the files each one touched

## Source, writer and reader of each contract

- [ ] S1 `cli/assets/plugin/hooks/script_rule.js` (the rule's text, conditions and output)
- [ ] S2 `cli/assets/plugin/hooks/thrift.js` (who calls it, when, what it reads; read only)
- [ ] S3 `cli/assets/plugin/agents/cheaper-script-runner.md` (front matter, model, effort, tools)
- [ ] S4 `cli/assets/gateway/app/features.py` (the switch and its default per plan and profile; read only)
- [ ] S5 `stores.json` (the switch in the Labs/Features surface)
- [ ] S6 `cli/src/install.js` (what installs the agent file and the user-level copy)
- [ ] S7 `cli/src/paths.js` (the paths both sides use)
- [ ] S8 `cli/src/uninstall.js` (is everything installed also removed; read only)
- [ ] S9 `cli/src/freshness.js` (is a stale or missing copy noticed)
- [ ] S10 the plugin version and the content manifest
- [ ] S11 any other reader of the switch or the agent name (web tab, desktop, harness rule text)

## Tests: would each fail without the change

- [ ] T1 the plugin hook tests for the rule
- [ ] T2 the install, uninstall and freshness tests
- [ ] T3 the gateway feature and profile tests
- [ ] T4 the parity and contract tests (stores, profiles, content manifest)
- [ ] T5 the test results given with the brief, read against what they cover

## Promises against proof

- [ ] R1 every functional requirement: built, and named by a test that can fail
- [ ] R2 every success criterion: measured, or said to be unverified
- [ ] R3 every edge case and failure mode in the spec
- [ ] R4 public repository: no private name, home path or dollar amount in any 016 file

## Close

- [ ] C1 every finding fixed, or listed with severity, file and line, and a failure scenario
- [ ] C2 `spec.md` Reviews table records that this pass ran
- [ ] C3 everything on `origin/dev`, read back

## Findings

None recorded yet.
