# Class-hoist set: lane rules (2026-12-24)

Supersedes section 1 (the modules now exist) and section 6 (merge and PR policy) of
`2026-12-21-classhoist-set-survey.md`. Where they differ, this file wins.

## Owner rule, verbatim

"Make sure you tell all sub-threads that the minute they are done with writing source code, tests and docs, they must
immediately commit their changes, merge to origin/dev, and only run tests after all work has landed in origin/dev, not
before. Do not raise a PR until after source, tests, and docs are committed and pushed to origin/dev. No exceptions.
Also make sure to have each one of the 6 on a different sub-thread."

1. Source, tests and docs written: commit at once, explicit paths only.
2. `git fetch origin dev`, `git merge origin/dev` (never rebase after a push), `git push origin <your-branch>:dev` as its
   own command, then read it back with `git log origin/dev`.
3. Only then run tests, at that commit. This includes red-green and mutation checks. A fix is a new commit, pushed at
   once, before the next run.
4. No PR before step 2 is done.

If a release hook refuses the push: stop and report `LANE OPEN: BLOCKED` with the refusal text. No PR fallback and no
other route.

## What changed since the spec

All six modules landed on 2026-12-21 in the bulk layer build (`32968faf` to `3598583c`) as thin wrappers on shared
engines, with catalog rows, docs and tests in engine-level files. No lane rebuilds one.

## Your job: audit your layer against the owner's spec, then close only real gaps

- Read your layer's section and sections 7 and 8 of `2026-12-21-classhoist-set-spec.md`.
- Give a verdict per requirement, labelled observed or inferred: threshold guard, unique input left in full, kill switch
  (env and header), tokens and dollars logged as separate categories, savings attributed separately, p95 at most 200 ms,
  no routing, fingerprint or effort change, plus your row below.
- "No change needed, with evidence" is a valid result.

| Layer | Engine under the module | Look first at | Spec Kit dir if needed |
|---|---|---|---|
| class_hoist | repeat_hoist, repeat_detect | threshold 4; tokens versus dollars; p95 | `specs/004-chs-class-hoist` |
| valid_extract | repeat_hoist, repeat_detect | threshold 3; only two test references | `specs/005-chs-valid-extract` |
| topp_anneal | sampling_plan | `turns=6` is a literal, the owner asked for a configurable one; original kept for retry; never below 0.6 | `specs/006-chs-topp-anneal` |
| pure_collapse | local_bind, code_layer | what marks a function pure; skip under three calls | `specs/007-chs-pure-collapse` |
| age_compress | context_advice | defaults marked placeholder; never on user-required blocks; advisory only | `specs/008-chs-age-compress` |
| with_simplify | const_branch, code_layer | only `nullcontext` is sound; 50-token floor; two test references | `specs/009-chs-with-simplify` |

## File ownership

- Edit only your `<layer>.py`, `docs/infra-savings/2026-12-21-<layer-with-hyphens>.md`, and a new
  `cli/assets/gateway/tests/test_<layer>.py`.
- Shared engines, `layer_catalog.py`, `layer_class.py` and the engine tests are read-only. A gap that needs one is
  written as a patch note in your doc and reported.
- Never edit `router.py`, `app.py` handlers, fingerprints, tagline or dashboard.

## Setup and close

- Your session folder is the shared main checkout: read-only for you. Confirm that
  `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/chs-<layer>` and branch `wt/chs-<layer>` do not exist, add the
  worktree from `origin/dev` with `--no-checkout`, sparse on `cli/assets/gateway` and `docs`, check out, confirm it exists,
  and change into it. Put the git steps in a script file and run `bash <file>`.
- Tests run through heavy-run with explicit paths (`--local`, since the remote hosts lack pytest).
- Every tool call needs a fresh Read of the alignment board first; keep each write near 30 lines. Keep the bare word
  "set" out of Bash text and commit messages.
- Write your own board row.
- Spec Kit: one small fix needs none. Anything bigger runs it in the directory above, documents written by `spec-author`.
- Done: audit in your doc; gaps closed with tests that fail without the change; all on `origin/dev`; tests run at that
  commit; worktree removed without force. End with `LANE DONE` or `LANE OPEN: <what is left>`.
