# Plan: generator set conformance

**Spec**: `spec.md` | **Tasks**: `tasks.md` | **Rules every lane follows**: `docs/infra-savings/2026-12-21-gen-set-lane-rules.md`

## Summary
Six independent lanes. Each compares one landed layer with the owner spec, adds one test file, corrects one doc and changes the
layer's own module only where a real gap can be closed there. A lane's module is thin, so a fix inside it wraps the shared engine's
transform or planner. It never edits the engine.

## Technical context
- Python 3.11 in CI and in the gateway image. Standard library only (`ast`). Tests: pytest with `tests/conftest.py`.
- Public surface used by the tests: `transform_source`, `process_text`, `pre_forward`, `clear_memo` for code layers; `plan`,
  `pre_forward`, `retry_body` for `temp_anneal`; `batchable`, `dependent`, `pre_forward` for `tool_batch`.
- Booking is tested through `more_layers.apply_more` with a recording `record_event`; copy the call shape from
  `tests/test_more_layers_seam.py`.
- Latency limit: 200 ms p95 per layer (`layer_kit.LATENCY_BUDGET_MS`).

## Order
All six lanes start together. The owner's §7 order (expansion, subscripts and match first; logging and temperature next; batching
last) decides only which report is reviewed first. Inside a lane: read, write source, tests and doc, commit, land, test, fix.

| Lane | Module | Family test, read only | Doc in `docs/infra-savings/` |
|---|---|---|---|
| GE | `gen_expand.py` | `test_expr_fold_layers.py` | `2026-12-21-gen-expand.md` |
| LE | `log_extract.py` | `test_repeat_hoist_layers.py` | `2026-12-21-log-extract.md` |
| TA | `temp_anneal.py` | `test_sampling_plan_layers.py` | `2026-12-21-temp-anneal.md` |
| SC | `sub_collapse.py` | `test_repeat_text_layers.py` | `2026-12-21-sub-collapse.md` |
| TB | `tool_batch.py` | `test_tool_layers.py` | `2026-12-21-tool-batch.md` |
| MS | `match_simplify.py` | `test_const_branch_layers.py` | `2026-12-21-match-simplify.md` |

## Constitution check
- **I Never break the harness**: each lane tests that a fault or an odd body returns the caller's own body (R6).
- **II The machine comes first**: p95 is measured; tests run through heavy-run with explicit paths (R4).
- **III Honest numbers**: figures stay estimates with their basis, one row per layer, never added to routing savings (R5).
- **IV Evidence before promotion**: no layer is switched on and no default changes (R9).
- **V The user is in control**: every off switch is tested (R3).
- **VI Bounded**: the engines' memo limits are unchanged. Each lane removes its worktree when its work has landed.
- **VII Content stays local**: a marker test shows no prompt text in events; tool names appear only as a digest (R7).
- **VIII Source ships with test and doc**: one commit carries all three.

No principle is broken, so there is nothing to justify.

## Follow-ups the dispatcher owns
- **D1**: add the basis `chars_over_3.5_no_tokenizer` to `LAYER_BASES` in `tagline.js` and to the dashboard's copy, with
  `cli/test/layer_display_bases.test.js` (both code comments name a `.py` test that does not exist) and the tagline gate. Until then §7's dollars do not show for the four code layers.
- **D2**: collect "gap outside this lane" items and give each shared engine one writer.
- **D3**: mark `2026-12-21-gen-set-survey.md` as out of date at its top.
- **D4**: while the freeze lasts, these documents exist only on `wt/gen-set-lanes`. On UNFREEZE, land them before any lane.

## Risks
- A lane finds dev's family test red after landing: it checks the same test without its commit before calling it its own or not.
- Two lanes edit rows in `layer_catalog.py`: rows are one line each, so git merges them unless the rows are neighbours. The six
  rows are not neighbours.
- A push is refused: the lane reports `BLOCKED` with the refusal text.
