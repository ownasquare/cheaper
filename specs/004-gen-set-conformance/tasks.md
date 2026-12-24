# Tasks: generator set conformance

Spec: `spec.md` (findings, R1 to R9). Rules for every task: `docs/infra-savings/2026-12-21-gen-set-lane-rules.md`, including the
FREEZE clause. App files are in `cli/assets/gateway/app/`, tests in `cli/assets/gateway/tests/`, docs in `docs/infra-savings/`.
All six groups run in parallel `[P]`. Implementer: Sonnet, medium effort.

## Shared steps, done by every lane for its own layer
- [ ] **S1 Read.** The owner section and §7, §8; the module; its engine; the family-test cases for the layer; the doc.
- [ ] **S2 Write together.** Source only if a gap closes in the layer's own module; `tests/test_<layer>_spec.py`; the doc.
  - The test file always covers: the owner's unit test from the guardrails section; the group's own cases below; the four off
    switches (R3); booking (R5); failure modes (R6); the marker string (R7).
  - The doc gains "Spec conformance" (R1) and "Gaps outside this lane". Its "Spec:" line points at
    `2026-12-21-gen-set-spec.md` and the right section.
- [ ] **S3 Commit and land** by steps 1 and 2 of the rules. Under FREEZE, stop after the local commit.
- [ ] **S4 Test after landing.** New file, family test, and the red proof from the rules. Fix, land and repeat until green.
- [ ] **S5 Measure p95** with a scratch script run through heavy-run: memo cleared before each call, 200 calls or more, blocks of
  5,000, 20,000 and 60,000 characters that contain the construct. For `temp_anneal` use 10, 100 and 1,000 user turns; for
  `tool_batch`, 50, 500 and 1,000 call pairs. Write the numbers in the doc.
- [ ] **S6 Close.** Replace "not yet run" in the doc with what ran and its summary line. Land it, remove the worktree, report.

**Done for every lane**: acceptance criteria 1 to 5 of `spec.md` hold.

## GE: `gen_expand` (§1) [P]
Files: `gen_expand.py`, new `test_gen_expand_spec.py`, `2026-12-21-gen-expand.md`. Expected: no source change.
- [ ] **GE1 Threshold.** `sum(i for i in (1, 2, 3, 4, 5))` becomes a list literal; the same with six elements stays byte for byte.
  Repeat with `range(5)` and `range(6)`. Run the original and the rewrite and compare the values.
- [ ] **GE2 Marked content.** A five-element case with `# keep` on its line stays; without the marker it expands.
- [ ] **GE3 Narrowing.** A free-standing generator, a second argument (`max(x, (...))`), a shadowed `sum` and an expansion that
  would be longer all stay. The doc says why a list in place of a lazy, single-use generator would change behaviour.
- **Done**: GE1 to GE3 pass, and the doc answers "is the narrowing right?" with those tests as evidence.

## LE: `log_extract` (§2) [P]
Files: `log_extract.py`, new `test_log_extract_spec.py`, `2026-12-21-log-extract.md`. Expected: no source change.
- [ ] **LE1 Threshold.** Three identical calls stay byte for byte; with four, only the fourth is shortened. The doc quotes §2.2
  ("more than twice") and §2.3 ("at least three times") and says the code follows §2.3, the stricter guardrail. The threshold is in
  `repeat_detect.py` and pinned by the family test, so do not change it. If you conclude it is wrong, report it.
- [ ] **LE2 Across messages.** Copies spread over the system text and several user messages count together. Adding a later message
  leaves every earlier message byte for byte the same.
- [ ] **LE3 What counts as logging.** Calls that differ in one argument are sent whole. Four identical, long `dialog.info("...")`
  calls: record what happens. If they are shortened, report the "contains `log`" receiver test as a gap in `repeat_detect.py`.
- **Done**: LE1 to LE3 pass, and the doc answers "off by one, or deliberate?".

## TA: `temp_anneal` (§3) [P]
Files: `temp_anneal.py`, new `test_temp_anneal_spec.py`, `2026-12-21-temp-anneal.md`. Do **not** wire application: the layer keeps
recording only, and no caller may pass `allow_write=True`. There must be one writer of sampling fields.
- [ ] **TA1 Schedule.** With no client temperature: 6 turns give no plan, 7 give 0.98, 9 give 0.94, 51 give 0.1 and 60 give 0.1.
  Messages that hold only tool results are not turns. The request body is returned unchanged in `shadow` and in `on`.
- [ ] **TA2 "Never below 0.1".** Test `CHEAPER_TEMP_ANNEAL_FLOOR=0` with 60 turns. If the plan goes below 0.1, fix it in
  `temp_anneal.py` for both `plan` and `pre_forward`: a configured floor under 0.1 is read as 0.1, a higher one still works. Do
  not edit `sampling_plan.py`.
- [ ] **TA3 Retry and skips.** `retry_body` returns the original body object. A client temperature gives `skip:client_value`;
  `code_fix` and `code_gen` requests are withheld. The doc lists both as narrower than §3.2, with the reason.
- [ ] **TA4 Doc correction.** The 6-turn threshold is ours, a placeholder: §3 says only "configurable". Remove "verbatim from the
  owner" for that number and keep it for the step and the floor.
- **Done**: TA1 to TA4 pass, and the doc says plainly that nothing is applied today.

## SC: `sub_collapse` (§4) [P]
Files: `sub_collapse.py`, new `test_sub_collapse_spec.py`, `2026-12-21-sub-collapse.md`. Use a long key in fixtures: a net gain under
8 characters is skipped.
- [ ] **SC1 Threshold.** Three accesses in three statements collapse; two stay; one stays. Run original and rewrite, compare values.
  Record that three accesses stay when two of them are in the first statement, and say why.
- [ ] **SC2 Mutation guards.** Left alone: a store to the container, a store to the name, a call that is not known to be pure,
  `del`, `# mutable`. Each has a partner case that collapses.
- [ ] **SC3 Alias.** Run original and rewrite for: read `data[k]`, `alias = data`, `alias |= {k: 2}`, read `data[k]` twice more. If the
  values differ, the rewrite is wrong. Close it in `sub_collapse.py` by leaving such a block alone (a plain name that may be the
  container is changed in place between the copies); `total += data[k]` must still collapse. Report the same hole for the
  other three layers built on `local_bind.py`.
- [ ] **SC4 Wire form.** The doc records that the first access is wrapped as `(_sc1 := ...)`, a stated deviation from "left intact".
- **Done**: SC1 to SC4 pass, and no test shows a rewrite that changes a value.

## TB: `tool_batch` (§5, phase two) [P]
Files: `tool_batch.py`, new `test_tool_batch_spec.py`, `2026-12-21-tool-batch.md`. Advice only: the caller's body object always comes
back. Fixes belong in `tool_batch.py`; the family test's expected counts must still hold.
- [ ] **TB1 Owner's test.** A pair seen twice with no dependence is recommended; a dependent pair is not, even with one independent
  sighting beside it.
- [ ] **TB2 Short values.** B uses id `7` (and the string `"7"`) taken from A's result: dependent. Match a short value as a whole
  word or number, so `7` is not found inside `1700`. Booleans and `null` stay ignored; the doc says so.
- [ ] **TB3 Parallel calls.** After a turn with calls A1 and A2, a call B that uses A1's result is dependent for every pair with that
  turn.
- [ ] **TB4 New request.** Two calls with a new user text message between them are not a pair. Read only whether the message has
  text, never the text itself.
- [ ] **TB5 Called together.** Pairs already issued in one turn are counted in a new, separate event field. The event also carries a
  digest of each recommended pair (`core.digest`), never a tool name.
- **Done**: TB1 to TB5 pass, the family test passes unchanged, and the doc states why merging calls stays with the harness.

## MS: `match_simplify` (§6) [P]
Files: `match_simplify.py`, new `test_match_simplify_spec.py`, `2026-12-21-match-simplify.md`. Expected: no source change.
- [ ] **MS1 Owner's test.** A constant match is simplified, with equal values before and after; a match on a variable, a capture
  pattern and a non-constant guard stay.
- [ ] **MS2 Floor.** The same match in a block of 279 characters stays and in one of 280 is simplified. The doc says the floor
  covers the whole code block, so a small match in a long block is still simplified.
- [ ] **MS3 Both rows on.** Through `apply_more` with `match_simplify` and `match_const_simplify` both `on`: one edit and one ledger
  row, under `match_simplify`. With both in `shadow`: no row; record whether both events report the same tokens. An `|` pattern
  goes only to `match_const_simplify`. Report double counting in shadow; do not fix it here.
- [ ] **MS4 Before Python 3.10.** With `const_rules._MATCH` patched to `None`, the source comes back unchanged and nothing raises.
  Tests that need `match` use `pytest.mark.skipif`, never an early `return`, so a skip is visible.
- **Done**: MS1 to MS4 pass, and the doc answers "edited or booked twice?".

## Order and conflicts
Groups share no file except single rows of `layer_catalog.py`. S1 to S6 run in order inside a lane. Dispatcher items D1 to D4 are
in `plan.md`.
