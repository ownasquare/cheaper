# Generator set: lane rules

For the six lanes of `specs/004-gen-set-conformance` (spec, plan, tasks). Read this file, then your own task group.

> **FREEZE (2026-12-24, until the dispatcher sends UNFREEZE).** Do step 1 only. Commit locally with plain `git commit`. Do not
> push, merge or rebase, and run no tests. Do not run `files-changed.sh done`: its hook pushes to `origin/dev` by itself. Keep
> your worktree and branch, and report `LANE OPEN: waiting for UNFREEZE` with your base commit and local commit hashes.
>
> **After UNFREEZE, do not run step 2 yet.** The history of `dev` is being rewritten. Merging the new `origin/dev` into a branch
> cut from the old history would push the old commits back. Wait for the dispatcher to send how to move your branch onto the new
> tip, then land.

## The owner's landing rule, in four steps
1. **Commit at once.** The minute source, tests and docs are written, commit them together with explicit paths. Run no test first.
2. **Land it.** `git fetch origin dev`, then `git merge --no-edit origin/dev` into your branch (never rebase after a push). Then,
   as its own call, `git push origin wt/gen-<layer>:dev` with the real branch name. Read it back:
   `git merge-base --is-ancestor <your-commit> origin/dev`. If `origin/dev` moved, repeat this step.
3. **Only now test**, at that exact commit. Every fix is a new commit, landed at once by step 2, then tested again.
4. **No PR** before all of it is on `origin/dev`. After that a PR would be empty, so none is needed.

If a hook refuses the push: stop, report `LANE OPEN: BLOCKED` with the refusal text, and do not open a PR instead.

## Collision rule
Edit only these four: `app/<layer>.py`; your row's `summary` text in `app/layer_catalog.py`, if it is wrong; your layer's doc;
the new `tests/test_<layer>_spec.py`. Never edit a shared engine, a family test, `LAYERS`, `FEATURES`, `apply_more`, `app.py`,
`router.py`, `fingerprints_*`, `cli/src/peek/tagline.js`, `dashboard.html`, the alignment board, a default or another row. A gap
that needs one of those, or that contradicts a pinned family test, goes in your doc and your report.

## Workspace
Your own sparse worktree, `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/gen-<layer>`, on branch `wt/gen-<layer>` from
`origin/dev`: `git worktree add --no-checkout <path> -b <branch> origin/dev`, `git sparse-checkout set --cone docs specs
cli/assets/gateway`, `git checkout`. If the path or branch exists, stop and say so. Never add `node_modules`. When the work is on
`origin/dev`, remove it with a plain `git worktree remove` and `git branch -d`, never `--force` or `-D`.

## Tests (after step 2)
- From `cli/assets/gateway`, in the background, with explicit test paths and `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`:
  `/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason "remote hosts lack pytest" -- python3 -m pytest <paths> -q`
- Select by blast radius: your new file, your family test, and `test_attribution_classes.py`, `test_features.py` and
  `test_layers_endpoint.py` if you changed a catalog row. Never the whole suite.
- Read pytest's own summary line, unpiped. Exit 0 or empty output is not a pass. Exit 75 or 70 from heavy-run: report, do not loop.
- Show that the tests can fail: in your own worktree break one guard line (a shared engine's too), or put back the old module, see the named test go red,
  then restore the file with `git checkout HEAD -- <file>` and confirm `git status` is clean. Never commit the broken version.
- A failure in a file you did not touch is `unverified` until the same test ran without your commit. Compare names, not counts.

## Tool gate
Every call except Read, Glob and bare read-only git needs a Read of `docs/alignment/2026-12-20-thread-alignment-board.md` (main
checkout, lines 1 to 36, small limit) in the same message, with a new offset or limit each time. A refused call ran nothing.

## Report
Start with `LANE DONE` or `LANE OPEN`. Then: commit hashes and their readback, the pytest summary line, the answer to your
lane's questions, p95, gaps outside your lane, and what you did not verify. No real spend figures: this repository is public.
