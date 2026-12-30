# Fable review checklist: 016 script runs on the cheapest model

- **Pass**: review chain step 5 (the gap between spec, source and test results).
- **Model and effort**: Claude Fable 5.2. The effort is the one the coordinating thread started this agent with; it was
  not read back here.
- **Reviewer**: an independent agent. It wrote neither the spec nor the code, and it is not the max reviewer.
- **Reviewed commit**: `c6f778ba` (`origin/dev` when this file was written, 2026-12-30; plugin 0.5.36).
- **Order**: `spec.md`, `tasks.md`, `plan.md`, the max checklist, the feature doc, `script_rule.js`, the agent file and two
  test files were read before this file was written, because its lines are taken from them. Nothing was judged or
  changed before it. A resumed review starts at the first unticked line and redoes a ticked one only if that item
  changed.
- **Scope**: what the max pass (`max-checklist.md`, M1 to M16) did not see: its own fixes (`af111fbb`, `ca34afd2`), the
  commits after it, and every promise of the spec set against the result that is recorded for it. Its findings are not
  reported again.
- **How it is saved**: by section, one commit and push per section, because every push to `dev` starts two CI runs.
- **Not run here**: test suites, live sessions and Cypress. CI on `dev` runs the suites; results are read from it. A
  `probe` is one function called with a temporary home.
- **Known open before this pass, not reported again**: M11, M12, M16 of the max pass; the model's own choice to hand off
  (SC-001, SC-003); T010 and T011.

Severity as in the max checklist: P1 breaks a promise a user can see or spends money wrongly; P2 a wrong or missing
behaviour in a real but narrower case; P3 a test or doc gap; P4 wording.

## A. What changed since the max pass read the source

- [ ] A1 the max pass's own fixes, which no second reader has seen: `af111fbb` (plugin 0.5.32) and `ca34afd2` (0.5.34)
- [ ] A2 `thrift.js` in `aae67d14` (spec 014, plugin 0.5.35), and the 016 lines beside it
- [ ] A3 the doc commits `846ff3a9` and `960dc9d4`
- [ ] A4 `dev` from `960dc9d4` to `c6f778ba` (plugin 0.5.36): does it touch a 016 path
- [ ] A5 `reviews/mutations.js`: every anchor still matches the source exactly once

## B. Requirements: promise, source, test, result

- [ ] FR-001 the agent's four fields
- [ ] FR-001a the agent's name per install
- [ ] FR-002 the agent's body
- [ ] FR-003 the agent's description does not offer itself
- [ ] FR-004 the instruction: length and clauses
- [ ] FR-005 "cheapest" is tied to the price catalog
- [ ] FR-006 the registry row and its text
- [ ] FR-007 hook and registry show the same state in every case
- [ ] FR-008 what each session event gets
- [ ] FR-008a the instruction only after its record
- [ ] FR-009 off from the start is byte for byte the old output
- [ ] FR-010 plain install, the enabled plugin, status, freshness, uninstall
- [ ] FR-011 one shared file; without it the other hook text stays
- [ ] FR-012 the standalone state and the three `stores.json` rows
- [ ] FR-013 no saving figure, row or claim
- [ ] FR-014 the recorded exception and the text test
- [ ] FR-015 the plugin's description
- [ ] FR-016 `app.py` and `router.py` unchanged

## C. Success criteria: is there a recorded result, and does it measure what the criterion says

- [ ] SC-001 3 of 3 live runs go to the helper, on the Haiku tier
- [ ] SC-002 3 of 3 planted failures named, `git status --porcelain` unchanged
- [ ] SC-003 switch off: 0 of 3 use the helper, hook output as without the feature
- [ ] SC-004 one withdrawal at the next prompt, then nothing
- [ ] SC-005 exactly one instruction per session start, in all three install orders
- [ ] SC-006 the helper's first call under 50,000 input tokens
- [ ] SC-007 0 changed lines in `app.py` and `router.py`
- [ ] SC-008 installed CLI, plugin, gateway and desktop app report the new version and the row

## D. `tasks.md`: does the doc or CI show what each "Done when" asks

- [ ] T001 shared file, agent, exception
- [ ] T002 plugin hook
- [ ] T003 plugin version and texts
- [ ] T004 plain install, uninstall, freshness, state listing
- [ ] T005 registry row and release gate
- [ ] T006 the union of the named tests on one merged commit
- [ ] T007 the decide path is untouched
- [ ] T008 live proof
- [ ] T009 install on the owner's Mac
- [ ] T010 desktop app (not this pass's; state only)
- [ ] T011 npm (blocked: owner; state only)

## E. Results in `docs/plugin/2026-12-29-script-runner.md`, each against what it covers

- [ ] E1 first results section: gateway 485, CLI 444 of 445, browser test not run
- [ ] E2 first results section: decide path, install on the owner's Mac, what was not done
- [ ] E3 the profile fixture follow-up
- [ ] E4 second session: CLI 150 of 150, screenshots
- [ ] E5 second session: the helper run by name (three runs, model, first-call tokens)
- [ ] E6 second session: what was not measured, and why
- [ ] E7 max review section: the CI results it names
- [ ] E8 max review section: the two tables seen with the real client and a stand-in model
- [ ] E9 max review section: the one live run with the new steps handed over as rules
- [ ] E10 the wiring runs with a stand-in model (six rows)
- [ ] E11 the "Not verified" lists of the doc and of the spec, against the results above

## F. Close

- [ ] F1 every finding fixed with source, test and doc in one commit, or listed with severity, place, failure and owner
- [ ] F2 `tasks.md` boxes ticked where the evidence is, the open ones named with the reason
- [ ] F3 `spec.md` Reviews table records this pass
- [ ] F4 is the Warrior Army Core pass worth running for this spec: yes or no, with the reason
- [ ] F5 everything on `origin/dev`, read back; this pass's worktree and branch removed

## Findings

None recorded yet.
