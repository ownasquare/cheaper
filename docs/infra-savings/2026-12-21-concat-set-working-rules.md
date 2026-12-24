# Concat set: working rules for the six lanes

Written by the dispatching thread on 2026-12-20 (Pacific), from what sibling lanes recorded on the board and in their
notes. Each item was observed by a sibling lane unless it says otherwise; where one is wrong for you, record what you
saw. Spec: `2026-12-21-concat-set-spec.md`; survey: `2026-12-21-concat-set-survey.md`.

0. **Owner rule, 2026-12-23, no exceptions; it overrides every item below that says otherwise.** The minute your
   source, tests and docs are written, commit them with explicit paths, merge `origin/dev` into your branch, push to
   `origin/dev` and read the commit back. Run tests only after all your work has landed on `origin/dev`, at that exact
   commit; a fix is a new commit pushed at once. Raise no PR until source, tests and docs are all on `origin/dev`. If
   the push to `dev` is refused by a release hook, stop and report `BLOCKED` with the refusal text; do not fall back
   to a PR.
1. **The board gate.** Every tool except Read is refused until your session has Read
   `docs/alignment/2026-12-20-thread-alignment-board.md` at the commit now on `origin/dev`, and that commit moves about
   every minute. Start and end every message with a narrow Read of it (`offset` 1, `limit` 3), keep each Write or Edit
   under about 30 lines (join longer files from parts with a marker edit or a short script), and resend an identical
   call that was blocked: a block runs nothing.
2. **Start of work.** Run `git fetch origin dev` and merge or fast-forward `origin/dev` into your branch before you read
   any code: the app may cut your worktree from `main` or an older commit. Read sibling docs with
   `git show origin/dev:<path>`. Work only in the worktree your session was started in; never edit the main checkout.
3. **Commit and push.** Stage explicit paths. Keep the bare words `set`, `env` and `ps` out of any Bash command text,
   commit messages included (the secret guard refuses them anywhere in the string). Push as its own call to a literal
   branch name (`git push origin <branch>`); `git push -u origin HEAD` was refused by the release hook, and a push through
   the secret-safe launcher was refused too. Never chain commit, fetch, merge and push in one call.
4. **After your first push** bring in `origin/dev` with `git merge`, never `git rebase`: a rebase rewrites pushed commits
   and leaves only a force-push, which the owner's rules forbid. Check `git merge-base --is-ancestor <remote tip> HEAD`
   before you push again.
5. **Pull request, only after item 0 is met.** `gh pr create --body-file <file>` works (write the body with the Write tool). `gh pr edit` and
   `gh pr comment` fail with a Projects (classic) error and change nothing: use
   `gh api -X PATCH repos/ownasquare/cheaper/pulls/N -F body=@<file>` and
   `gh api repos/ownasquare/cheaper/issues/N/comments -F body=@<file>`, and read the body back. Do not merge your own PR.
   If a push to `dev` is refused with `RELEASE_BLOCKED`, look for no other route: stop and report `BLOCKED` (item 0). An
   earlier version of this item said to land the doc through a docs-only PR; the owner's rule supersedes that.

6. **Your board row.** Your own row only. Insert it after the last line that starts with `|` before the
   `## Known issues` heading (the rows table has a stray blank line in the middle, so do not stop at the first run of
   rows), and commit that file alone. Rebuild it on a fresh `origin/dev` each attempt (fetch, `git checkout -B tmp
   origin/dev`, run an upsert script, commit, push `tmp:dev` as its own call): a rebase or merge of a board edit conflicts
   because every lane writes the same two spots. Put the script in a file and run it with `bash <file>`.
7. **Tests.** Run pytest through heavy-run with `--local --reason "<why>"`: the remote hosts lack pytest, though a
   stdlib-only script may use `--remote-only`. Use `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, explicit
   paths chosen by blast radius, and read the summary line unpiped. A blast radius taken from `grep LAYERS` is too small:
   include the importers of `layer_kit`, `features` and `more_layers` and `test_features_api`. A local run can queue for
   10 to 40 minutes, so fold your tests and the mutation check into one scratch driver. `test_layers_endpoint.py`
   (body shape and defaults) reads the real `~/.cheaper/features.json`: point `CHEAPER_FEATURES_FILE` at a path that does
   not exist. Never run Cypress. Dev CI may be red on a test that is not yours (the literal-interpreter test in
   `thread-watchdog`, or a flaky CLI step that skips the gateway step): compare failing test ids against a control before
   you blame your PR, and say plainly when the proof of record was not obtained.
8. **Honest status.** A started session is not a running one: say what you ran, not what you meant to run. If you stop
   mid-spec, write your board row to `stalled` with the last step, the next step and the decision you need.
9. **The ends of a lane.** A boundary doc or a measured N/A is a valid result (survey section 2). `LANE DONE` only when
   source, tests and docs (or the boundary doc) are on `origin/dev`, the tests were run at that commit, any PR you raised
   came after that, CI is read back, your board row is updated, your worktree is
   removed once its commits are in `origin/dev`, and nothing is left unreported; otherwise `LANE OPEN: <what is left>`.
