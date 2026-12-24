# Set-normalization set: working rules for every lane

Applies to all six lanes of `docs/infra-savings/2026-12-21-setnorm-set-spec.md`. The survey beside it
(`2026-12-21-setnorm-set-survey.md`) holds the code facts, overlap map and premise checks; this file holds how to work.
Do not message the other lanes or other threads; coordinate only through the board and PRs.

1. **Read code at `origin/dev`, not the checkout.** The main checkout `/Users/fortunevieyra/Documents/Github/ownasquare.com/cheaper-app`
   is read-only for you and its local `dev` may be behind. `git fetch origin dev`, then `git show "${T}:path"` or
   `git grep` (brace the variable: in zsh `$T:path` drops the path). A grep that matches nothing is a fact about your
   query: run a positive control.
2. **Alignment board gate.** Every tool call is refused until you have used the Read tool on
   `docs/alignment/2026-12-20-thread-alignment-board.md` at the commit now on `origin/dev`, and `origin/dev` moves every
   few minutes. Put a narrow Read (`offset` 1, `limit` 3) in the same message as, and immediately before, each Bash,
   Write, Edit or ToolSearch call, and keep each Write under about 150 lines. A refused call ran nothing; retry it
   unchanged.
3. **Worktree.** Load the `lean-worktrees` skill, then make a sparse worktree off `origin/dev` at
   `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>` (`worktree add --no-checkout`, then
   `sparse-checkout set --cone cli/assets/gateway docs/infra-savings docs/alignment`, plus anything your tests import).
   First check that the path and the branch do not exist, and check every git exit code: a piped `tail` hid a failed
   `worktree add` in this set, and a `sparse-checkout set` then ran inside another thread's worktree. Never edit,
   commit in or remove another thread's worktree. After your PR merges, remove your own worktree and branch.
4. **Guards.** A Bash command containing the bare token `env` is refused by the secret-command guard, even inside a
   regex: put such fixtures in test files written with the Write tool and run them through heavy-run. Never print
   credentials. Gateway pytest runs only through
   `/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason "<why>" -- <command>`
   (remote hosts lack pytest) with `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, explicit test paths chosen
   by blast radius, and read the summary line without piping it. Never run the whole suite or Cypress.
5. **Order of work.**
   (a) The step-zero doc first, `docs/infra-savings/2026-12-21-setnorm-set-<layer>.md`: each spec premise and each
   survey section 5 item for your layer, with a verdict of holds, fails or unverified and the file and line or command
   output behind it.
   (b) Then, only for what survives, a pure library `cli/assets/gateway/app/<layer>.py` with tests in
   `cli/assets/gateway/tests/test_<layer>.py`: shadow first, off by default, never raises, kill switches
   (`CHEAPER_LAYER_<NAME>`, `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`), p95 added under 200 ms measured
   with `layer_kit.timed`, counts, hashes and sizes only, no prompt text stored.
   (c) A mutation check: break the line each assertion reads and see the named test go red.
   (d) The `layer_kit.LAYERS` name and a `features.py` row (`wired=False`) in a tiny last commit merged with `origin/dev`.
   The `more_layers.py` stage is its own small PR. Any `app.py` handler change is a `git apply` patch plus a cover
   note under `docs/infra-savings/` and nothing more (board hard rule 1).
   Never edit `router.py`, `decide`, `fingerprints_*`, effort code, `tagline.js` or `dashboard.html`.
6. **Land first, then test, then PR (owner rule, 2026-12-23, no exceptions).** The minute source, tests and docs are written, commit them at once with explicit paths and the trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Then `git fetch origin`, merge `origin/dev` into your branch by name (never rebase after a push), push with `git push origin <branch>:dev` as its own call, and read the commit back from `origin/dev`. Run tests only after all of your work is on `origin/dev`, at that exact commit; a fix is a new commit pushed straight away. Open no PR until source, tests and docs are all pushed to `origin/dev` (the body ends with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`), and never merge it yourself. If a release hook refuses the push to `origin/dev`, stop and report BLOCKED with the refusal text; do not fall back to a PR. Add your own row to the board (change only your row, commit that file alone, push to `origin/dev`, read it back) and a Process-deviation row for any lock-step phase you skip. A push can lose a race: `git fetch`, merge `origin/dev`, push again.
7. **Report.** Observed and inferred separately, with the numbers you measured, on what, and what you did not measure.
   End your last message with `LANE DONE` only when the work is on `origin/dev`, the PR is open, CI is read back, the doc is on `origin/dev`, your row
   is updated and nothing is unreported; otherwise `LANE OPEN: <what is left>`.
