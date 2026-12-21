# Center set: working rules for every lane

Applies to all six lanes of `docs/infra-savings/2026-12-21-center-set-spec.md`. The survey beside it
(`2026-12-21-center-set-survey.md`) holds the code facts, the overlap map and the premise checks; this file holds how to
work. Do not message the other lanes or other threads; coordinate only through the board and `origin/dev`.

0. **The owner's landing order (2026-12-21, no exceptions). It overrides any "open a PR first" or "run tests before you
   push" wording in the rules of earlier sets.**
   - The minute your source, tests and docs are written, commit them, `git merge origin/dev` into your branch and push to
     `origin/dev`. Commit each finished file at once, as before; the push to `origin/dev` is the step that may not wait.
   - Run tests only after ALL of your work is on `origin/dev`, never before. Run them on the pushed commit. A failure is
     a new commit, pushed to `origin/dev` at once, then tested again.
   - Do not raise a PR until source, tests and docs are committed and pushed to `origin/dev`. If everything is already
     contained in `origin/dev`, GitHub will report no difference and refuse the PR: do not force one. Record the commit
     SHAs and `git merge-base --is-ancestor <head> origin/dev` on your board row instead. If follow-up commits leave a
     difference, open the PR then.
   - Push as `git push origin <your-branch>:dev` in its OWN call, after a separate `git fetch origin dev` and
     `git merge origin/dev`. A bare `git push` is refused by a release hook. If a push to `dev` is refused, do not look
     for another route: stop, write `LANE OPEN: push refused` with the exact message, and report it.
1. **Read code at `origin/dev`, not the checkout.** The main checkout `/Users/fortunevieyra/Documents/Github/ownasquare.com/cheaper-app`
   is read-only for you and its local `dev` may be behind. `git fetch origin dev`, then `git show "${T}:path"` or
   `git grep -F` (brace the variable: in zsh `$T:path` drops the path; macOS `git grep -E` has no `\b`). A grep that
   matches nothing is a fact about your query: run a positive control.
2. **Alignment board gate.** Every tool call except Read is refused until you have used the Read tool on
   `docs/alignment/2026-12-20-thread-alignment-board.md` at the commit now on `origin/dev`, and `origin/dev` moves every
   minute or two. Put a narrow Read, listed FIRST, in the same message as each Bash, Write, Edit or ToolSearch call.
   An identical Read (same `offset` and `limit`) is deduped and records nothing, so vary the `offset` every time. Keep each
   Write under about 4 KB (write long files as parts into the scratchpad and join them with a short script). A refused
   call ran nothing; retry it unchanged.
3. **Worktree.** Your session folder is the main checkout: read-only, never commit in it. Load the `lean-worktrees` skill,
   then make a sparse worktree off `origin/dev` at `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/<task>`:
   `worktree add --no-checkout`, then `sparse-checkout init --cone` and `sparse-checkout add cli docs/infra-savings
   docs/alignment` (the bare word `set` in a Bash command is refused by a guard; `init` and `add` pass). Tests read
   `cli/src`, `cli/test`, `cli/scripts` and every `docs/<folder>` that `features.py` names, so include them. First check
   that the path and the branch do not exist and check every git exit code (a piped `tail` once hid a failed
   `worktree add`). Use `git -C <worktree>` and absolute paths in every call. Never edit, commit in or remove another
   thread's worktree. Remove your own worktree and branch when you are done.
4. **Guards and tests.** A Bash command containing the bare token `env` is refused by the secret-command guard, even inside
   a regex: put such fixtures in test files written with the Write tool. Never print credentials. Gateway pytest runs only
   through `/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason "<one-token-reason>" --wait 900 -- <python> -m pytest <explicit paths> -q -p no:cacheprovider -rfE`
   with `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run` exported first, the framework Python 3.11 (bare
   `python3` on this PATH is that one; plain `python` does not exist), the full runner path written out (a `$VAR` there
   is refused), no pipe, and the summary line read, never the task's exit code. Chain tests, the mutation check and any
   control run in ONE wrapper script: the local line can be 10 to 30 runs deep. Select tests by blast radius, never the
   whole suite, never Cypress. `test_layers_endpoint.py::test_the_body_shape_and_defaults` reads `~/.cheaper/features.json`:
   point `CHEAPER_FEATURES_FILE` at an absent path. Known red on every branch (the 17 baseline ids): 16
   `test_max_tokens_adapt.py::test_layer_mode_agrees_with_layer_kit_for_every_switch_combination[...]` and
   `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`. A control tree is the WHOLE
   `git archive` of the merge-base, and a control that ran 0 tests is no control. After touching `cli/scripts/`, also run
   `cli/test/parity_gate_launcher.test.js`; never spawn `python3` by literal name there (use `pyExe()`).
5. **Order of work.**
   (a) The step-zero doc first, `docs/infra-savings/2026-12-21-center-set-<layer>.md`: each spec premise and each survey
   item for your layer, with a verdict of holds, fails or unverified and the file and line or command output behind it.
   It may conclude that the layer is not worth building; say so with the measured number and stop there (a boundary doc
   is a result). A layer that needs infrastructure that does not exist is flagged phase-two with the missing piece named.
   (b) Only for what survives: a pure library `cli/assets/gateway/app/<module>.py` with `cli/assets/gateway/tests/test_<module>.py`:
   shadow first, off by default, never raises, kill switches `CHEAPER_LAYER_<NAME>`, `CHEAPER_LAYERS_DISABLE=1` and header
   `x-cheaper-layers-off`, p95 added under 200 ms measured with `layer_kit.timed`, counts, hashes and sizes only, no prompt
   text stored, tokens avoided and dollars avoided as separate categories through `Metrics.record_layer_event`
   (a layer passes tokens, a `token_class` and a `basis`, never a price). Python edits use `ast` for node positions only
   and apply exact-span text replacements; never `ast.unparse`.
   (c) A mutation check written as a script: break the line each assertion reads and see the named test go red.
   (d) The `layer_kit.LAYERS` name and a `features.py` row (`wired=False`) in a tiny last commit after a fresh
   `git merge origin/dev`; make the pinned tests registry-derived in the same commit (`test_layer_kit.py`,
   `test_features.py`, `test_layers_endpoint.py`, `test_features_api.py`). An `apply_more` stage and any `app.py` handler
   change are NOT in your lane: ship a `git apply` patch plus a cover note under `docs/infra-savings/`.
   Never edit `router.py`, `decide`, `fingerprints_*`, effort code, `cli/src/peek/tagline.js` or `dashboard.html`
   (board hard rules 1 and 2). Spec section 7's tagline and dashboard attribution is met by the layer event's token
   class, not by editing those files; if you think an edit is needed, write the patch and the cover note.
6. **Commits and the PR.** Commit with explicit paths and the trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
   If a PR is possible under rule 0, its body ends with `🤖 Generated with [Claude Code](https://claude.com/claude-code)`;
   write the body with the Write tool and use `gh pr create --body-file`; edit it with `gh api -X PATCH` (`gh pr edit`
   fails on Projects classic). Never merge a PR yourself. After the first push use `git merge origin/dev`, never
   `git rebase`. Add or update your own row on the board (only your row, commit that file alone, push it to `origin/dev`
   by a script that retries fetch, rebuild, push, because the board moves every minute; read it back), and a Process
   deviation row for any lock-step phase you skip.
7. **Report.** Observed and inferred separately, with the numbers you measured, on what, and what you did not measure.
   Say what your tests proved and what they could not. End your last message with `LANE DONE` only when everything is on
   `origin/dev`, the tests ran on that commit and you read the summary line, the board row is current, your worktree
   and branch are removed and nothing is unreported; otherwise `LANE OPEN: <what is left>`.
