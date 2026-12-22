# Plan

One sparse external worktree per item from current `origin/dev`; new files by `git checkout <branch> -- <path>`,
shared files by `git apply --3way` of the branch's hunks; tests through heavy-run `--local`; land with
verify-and-reap. Items share `cli/bin/cheaper.js`, `CHANGELOG.md` and `app.py`, so they run one at a time.
