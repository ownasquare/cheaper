# Tagline commit gate

Purpose: a commit that stages `cli/src/peek/tagline.js` or `cli/test/tagline.test.js` must
pass the tagline test before it is recorded. The tagline files are shared by every harness Stop
hook, so an unchecked edit reaches all of them.

Files:
- `.githooks/pre-commit`: runs only when one of the two files is staged. Runs
  `node --test cli/test/tagline.test.js` through heavy-run (falls back to node if heavy-run is not
  installed). A failing or refused run blocks the commit with exit 1.
- Override for tests only: `TAGLINE_TEST_CMD`.

Setup (once per clone): `git config core.hooksPath .githooks`. Without it, git ignores the hook,
and this gate does not apply to that clone.

Scope and limits: this checks the test only. It does not judge whether the change is complete or
self-contained. A commit made with `--no-verify` skips it. The Claude alignment gate
(`.claude/`) is separate and covers tool calls, not commits.

Proof, 2026-12-20, this clone: negative control (forced failing test) blocked the commit with
exit 1. Positive control: the real test passed 30 of 30 through heavy-run
(run `20261220T160557-76968`) and the commit was allowed.
