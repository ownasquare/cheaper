# Ljust set: working rules for every lane

Applies to the six lanes of `2026-12-21-ljust-set-spec.md`. Do not message other lanes or threads; coordinate only through the
board. Older lane rules (for example `2026-12-21-setnorm-set-lane-rules.md`) said "PR first, never push to dev, test before
landing". **Where they differ from this file, this file wins:** it carries the owner's order of 2026-12-21.

## The landing order (the owner's, no exceptions)

1. Write source, tests and docs. **The minute they are written, commit them** (explicit paths, never `git add -A`),
   `git fetch origin dev`, `git merge --no-edit origin/dev` into your branch, and **push to `origin/dev`** with
   `git push origin <your-branch>:dev` as its own call. Read it back: `git fetch origin dev`, then
   `git log origin/dev -3 --oneline -- <your files>`. A push that loses a race: fetch, merge, push again.
2. **Run tests only after everything is on `origin/dev`, at that commit, not before.** The one allowed pre-landing check is a
   parse check (`python3 -m py_compile <file>`), which is not a test run; say in your report that you did it.
3. A red result is fixed forward: a new commit, merged with `origin/dev`, pushed to `origin/dev` at once, then re-run.
4. **Do not raise a PR until source, tests and docs are committed and pushed to `origin/dev`.** If the branch is then identical
   to `origin/dev`, GitHub has nothing to compare: say so in your report and give the landed SHA instead of a PR.
5. Until your tests are green, a landing adds **new files only** (your module, tests, scripts, doc, board row). Do not touch
   `layer_kit.LAYERS`, `features.py`, `more_layers.py` or a pinned test before they pass, so a landing of new files can only
   break its own new test file in dev CI.
6. If a push to `dev` is refused (`RELEASE_BLOCKED: direct release command is disabled`), do not look for another route and do
   not run tests: write `LANE OPEN: push to dev refused` on your row and in your report, and stop.

## How to work

1. **Read code at `origin/dev`, not the checkout.** The main checkout is read-only for you and its local `dev` may be behind.
   `git fetch origin dev`, then `git show "${T}:path"` or `git grep -F` (brace the variable: in zsh `$T:path` drops the path;
   `git grep -E` has no `\b` on macOS). A grep that matches nothing is a fact about your query: run a positive control.
2. **Alignment board gate.** Every tool except Read is refused until you have Read
   `docs/alignment/2026-12-20-thread-alignment-board.md` at the commit now on `origin/dev`, and the board moves every minute or
   two. Put a Read of the board FIRST in each message, with an `offset` and `limit` you have not used before (an identical Read
   is deduplicated and records nothing). Keep each Write to about 30 lines: write parts to your scratchpad, then join them with
   one short Bash call. A refused call ran nothing; retry it unchanged.
3. **Worktree.** Load the `lean-worktrees` skill, then make a sparse worktree off `origin/dev` at
   `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>` (`worktree add --no-checkout`, then
   `sparse-checkout set --cone cli/assets/gateway docs/infra-savings docs/alignment scripts`). Check that the path and the
   branch do not exist and check every git exit code (a piped `tail` once hid a failed `worktree add`). Work only there; never
   edit or remove another thread's worktree or the main checkout. The app also gave your session a starting worktree: leave it
   alone. At the end remove your own sparse worktree and branch with non-forced commands, after
   `git merge-base --is-ancestor <your-head> origin/dev` passes.
4. **Guards.** A Bash command containing the bare token `env` or `set` is refused by the secret guard: put such text in files
   written with the Write tool. Gateway pytest runs only through
   `/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason "<why>" -- <command>` with
   `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, explicit test paths chosen by blast radius, and the summary line
   read without piping it (remote hosts lack pytest, and the line can be 30 minutes long: batch the tests and the mutation check
   into one run). Never the whole suite, never Cypress. A `~/.cheaper/features.json` with an override makes
   `test_layers_endpoint` fail at `origin/dev` too: point `CHEAPER_FEATURES_FILE` at a path that does not exist.
5. **Order of work.** (a) The step-zero doc `docs/infra-savings/2026-12-21-ljust-set-<layer>.md`: each premise of your spec
   section and the section 9 neighbour question, with a verdict (holds, fails or unverified) and the file and line or command
   output behind it. Measure the premise on real code the way `2026-12-21-setnorm-set-env-collapse.md` did (a ceiling script
   over this repository's history and the standard library, with the instrument checked red-green-red). A failed premise is a
   result: ship the library, tests and doc and leave the layer off, as `env_collapse` did. (b) A pure library
   `cli/assets/gateway/app/<module>.py` and `cli/assets/gateway/tests/test_<module>.py`: shadow first, off by default, never
   raises, kill switches (`CHEAPER_LAYER_<NAME>`, `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`), p95 added under
   200 ms measured with `layer_kit.timed`, counts, hashes and sizes only, no prompt text stored. Tokens avoided and dollars
   avoided are separate fields of the `LayerEvent`, never blended into routing savings. (c) A mutation check script that breaks
   the line each assertion reads and requires the named test to go red; it runs after landing. (d) Only once your tests are
   green: the `layer_kit.LAYERS` name and a `features.py` row (`wired=False`), as a tiny commit landed the same way, and only if
   the premise survived. Never edit `router.py`, `decide`, `fingerprints_*`, effort code, `tagline.js` or `dashboard.html`; an
   `app.py` handler change is a `git apply` patch plus a cover note under `docs/infra-savings/` and nothing more (board hard
   rule 1). Spec section 7 asks for tagline and dashboard attribution: say in your doc how your `LayerEvent` reaches them,
   without editing them.
6. **Commits and board.** Trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Add your own row to the board
   when you start and again when you land (change only your row, commit that file alone, push `<branch>:dev`, read it back),
   and a process-deviation row for any lock-step phase you skip; write "N/A, <reason>" rather than skipping silently.
7. **Report.** Observed and inferred separately, with the numbers you measured, on what, and what you did not measure. End your
   last message with `LANE DONE` only when source, tests and docs are on `origin/dev`, the tests ran at the landed commit (quote
   the summary line), your row is updated, your worktree is removed and nothing is unreported; otherwise
   `LANE OPEN: <what is left>`.
