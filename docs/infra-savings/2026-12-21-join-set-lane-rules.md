# Join-collapse set: conformance lane rules (2026-12-24)

The owner's spec is `2026-12-21-join-set-spec.md` and it decides. The survey (`-survey.md`) was written before
these layers existed: its "none of the six names exist" statement and its section 6 ("open a PR, do not merge") are
superseded by this file.

## What is true now

All six layers were built on 2026-12-21 by the all-layers work: each has a module under `cli/assets/gateway/app/`,
a doc `docs/infra-savings/2026-12-21-<layer>.md`, a test that names it, a `layer_catalog.py` mention and a ledger row
(BUILT, wired). **Do not build your layer again.** Check it against its spec section and sections 7 and 8, close real
gaps with source, test and doc, or record "conforms" with the evidence.

## The owner's rules, no exceptions

1. The minute source, tests and docs are written, commit them with explicit paths.
2. `git fetch origin`, merge `origin/dev` into your branch (never rebase after a push), push to `origin/dev`, read it back.
3. Run tests only after all of your work is on `origin/dev`, at that exact commit. Fixes are new commits, pushed at once.
4. No PR until source, tests and docs are all on `origin/dev`. A PR into `dev` would then be empty, so open none.

If the push to `origin/dev` is refused, stop and report `BLOCKED` with the refusal text. Do not open a PR instead.

## Files you may write

Only your `app/<layer>.py`, your layer doc (add a section "Conformance to the owner's spec (2026-12-24)"), a new test
file of your own `tests/test_<layer>_spec.py`, and your board row.

Do not edit: the engines (`chain_fold`, `seq_fold`, `const_branch`, `const_rules`, `code_layer`, `repeat_detect`,
`repeat_hoist`, `sampling_plan`, `context_advice`), the existing `test_*_layers.py`, `layer_catalog`, `more_layers`,
`layer_kit`, `features`, `app.py`, `router.py`, `fingerprints_*`, the tagline or the dashboard. Other threads work on
the same engines now. A gap that needs one of them goes in your report, not in an edit.

Because tests run after the push, never leave a failing test on `origin/dev`: if yours fails and the fix is outside
your files, mark it `xfail(strict=True)` with the reason, push that at once, and report the gap.

## Git and runs

- Work in your own sparse worktree at `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/join-<layer>`, branch
  `wt/join-<layer>`, cut from `origin/dev`. Check the path and branch are free first; never pipe `worktree add`.
  Then `git sparse-checkout init --cone`, `git sparse-checkout add cli/assets/gateway docs`, `git checkout`, and move
  your session there (`change_directory`), so another thread's merge in the main checkout cannot block your shell.
- Commit, fetch, merge and push as separate calls. Push with a literal branch name:
  `git push origin wt/join-<layer>:dev`.
- Board gate: put a `Read` of the alignment board, with a new offset each time, in the same message as the gated call.
- pytest: heavy-run with `--local --reason "remote hosts lack pytest"`, explicit file paths, and read the summary line.
  Point `CHEAPER_FEATURES_FILE` at a path that does not exist.

## What each lane checks (checks to run, not findings)

- `join_collapse` (spec 1): chains under three links untouched; content marked as needing the original form is skipped;
  the spec's unit test (a chain collapses, a short one does not); each collapse logged with tokens saved.
- `static_extract` (spec 2): the spec says a static method repeated across classes, three or more times. The module
  header says "module-level function extraction". Check which the code does.
- `eta_adapt` (spec 3): lower by 0.05, never below 0.01, only for deterministic requests. Check what happens when the
  request has no `eta_cutoff` (`baseline=None`), whether the provider accepts the field, and the sign (survey 2 doubts it).
- `discard_collapse` (spec 4): under three discards untouched; sets marked as needing incremental change skipped; the
  rewrite must not change meaning when the set's earlier contents are unknown.
- `density_sum` (spec 5): advisory only; never marks a block the user marked as required; high density with low
  reference rate is marked, low density is not. The `PARAMS` defaults are placeholders.
- `while_else_simplify` (spec 6): constant conditions only; blocks under 70 tokens skipped. The module uses
  `MIN_BLOCK_CHARS = 245`; check the token estimate that number assumes.

All lanes: kill switch works (`CHEAPER_LAYER_<NAME>=off` and the `x-cheaper-layers-off` header); no added p95 over
200 ms; no prompt text on disk. Spec section 7 wants distinct peek tagline and dashboard categories: unverified here,
and you may not edit the tagline, so check and report what you find.

## End your final message with

`LANE DONE` (what changed, commit sha read back from `origin/dev`, the test summary line) or `LANE OPEN` (what remains
and who must decide it).
