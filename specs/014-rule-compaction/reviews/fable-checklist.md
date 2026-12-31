# Fable review (pass 5): spec 014, rule compaction

- **Reviewer:** Claude Fable 5.2 (`claude-fable-5-2`). Effort: the rule asks for `high`; the session cannot read its own
  effort back, so it is not confirmed here. Did not write the spec, the code or the fixes.
- **Reviewed commit:** `5b7276b7` on `origin/dev` (2026-12-30). Line numbers are those of this commit.
- **Scope:** the gap between spec, source and test results for what changed since `7f70d19f` (the fixes for the max
  review, their tests, the changed and "Open" lines of `spec.md`), and the spec sections those touch.
- **Not touched:** source, tests, `spec.md`. The only file this review writes is this one. No test suite is run here.
- **How to resume:** start at the first unticked line. Redo a ticked line only if its file changed after `5b7276b7`.
- **Findings** are numbered `F1`, `F2`, ... and ranked in the last section. `probe` means run in a temporary home,
  `reading` means read only. A point that was not probed and cannot be shown from the source is `unverified`.

## A. Cheap checks first

- [ ] A1 `reviews/mutations.js`: did it change since `7f70d19f`, and does any of its 10 faults stand in a fix of M1 to M7?
- [ ] A2 `4e575657..5b7276b7` is documents only; no plugin file changed after the manifest commit `e0e148b0`
- [ ] A3 The tests the max review named as holding a finding (`rule_watch.test.js:104`, `:218-220`): turned round, not deleted

## B. High fixes: closes its scenario, opens no new one, its test can fail

- [ ] B1 M1 `c6f778ba`: a pattern that leaves out only the copy
- [ ] B2 M2 `caa70c89`, `7839cf71`: a loaded set without its record; the second list; the `|| echo`
- [ ] B3 M3 `caa70c89`: hooks switched off after an install; no `node`
- [ ] B4 M4 `b21008d3`, `17a9d7bc`: what an automatic call inherits
- [ ] B5 M5 `797fb678`: a notice nobody reads; per config folder
- [ ] B6 M6 `797fb678`, `4e575657`: uninstall during a run
- [ ] B7 M7 `653d3941`, `7839cf71`: a copy that cannot be installed is not paid for again

## C. Other fix commits

- [ ] C1 M8, M9, M13, M20 in `797fb678`: `off` during an install, a killed install, two config folders, a build by hand
- [ ] C2 M11 in `653d3941`: a slow file waits alone
- [ ] C3 M14, M15 `f9b6b80e`: whole file names; the line that `off` leaves
- [ ] C4 M12 `96b0beba`: a binding line labelled `moved`
- [ ] C5 M10 `77dae893`: text written into a copy
- [ ] C6 `80b69dae` (M17, M18, M19, M21) and `0fc5f643` (`status`)

## D. Spec lines against the code

- [ ] D1 FR-003 "As built" and the table row on a build by hand
- [ ] D2 FR-011 and FR-014 "As built"
- [ ] D3 FR-016 "As built"
- [ ] D4 FR-018 "As built" and the edge case "Hooks are switched off after an install"
- [ ] D5 FR-027, both "As built" paragraphs
- [ ] D6 "Open after the max review": is each "Fixed, with a test each" true, and is anything open that the list leaves out

## E. Test results

- [ ] E1 What the CI run at `4e575657` covered, and which fix has no test in it
- [ ] E2 The ticks of `5b7276b7` in `tasks.md` against their done conditions

## Findings, ranked

(none yet)

## Not verified

(filled in at the end)
