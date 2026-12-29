# Rule compaction: model calls and the watch (spec 014, T013)

Source: `cli/src/rule_writer.js`, `cli/src/rule_watch.js`, `cli/bin/cheaper.js`, `stores.json`.
Tests: `cli/test/rule_writer.test.js`, `cli/test/rule_watch.test.js` (stand-in `claude` in
`cli/test/helpers/rule_models.js`; temporary homes; no real model call).

## Why

The switch must keep rule files compacted without a command: new and changed files are found, two
runs of the user's own `claude` shorten and judge them, and the install of T004 loads what passed.
Until then the original loads in full.

## The calls (FR-006)

`-p --safe-mode --tools "" --no-session-persistence --system-prompt ... --model ... --session-id <new>
--output-format json --json-schema ...`, input on stdin, `CHEAPER_RULE_COMPACT_CHILD=1` in the
environment. The writer gets `writer.md`, `numbered.txt` and `word-for-word.json`; the reviewer gets
`reviewer.md` only. The program sets each run's id, model and the judged copy's digest. A second
reviewer runs only when something was put back after the first.

A call is void (not built) when the reply is not JSON, holds no object answer, or names another
model than the one asked. A non-zero exit, an error reply or a timeout (10 minutes) counts as the
service being unavailable. A switch turned off ends the call's process group.

`unverified` until T009: where the real reply names the answering model (read: the `modelUsage` entry
with the most output tokens, else `model`), and where the structured answer stands
(`structured_output`, else `result`). No real call was made.

The calls inherit the user's environment, so they use whatever login his `claude` uses. No key is
added.

## The look and the run (FR-026 to FR-028)

- Started by `cheaper rules compact sync` (`--auto` keeps the hour between looks) and, detached and at
  most once an hour, after any other `cheaper` command except `rules` and `uninstall`. T007 adds the session start.
- Watched: user `CLAUDE.md`, user rules, the project's four files, and the user files of Codex, Grok,
  Pi, Copilot, Gemini and OpenCode. Project and harness files are reported only.
- A file is built when it can be swapped, is not installed at its present digest, has rested 10
  minutes, was not rejected or dropped at that digest, was not built in 24 hours and is not skipped.
- Automatic limits: 10,000 estimated tokens of swappable text, 300,000 tokens in 24 hours, one run at a
  time, 20 minutes; no further call once the day's total is reached (one call can end past it). Unavailable: wait 1, 4, then 24 hours, then pause 7 days.
- Before the first notice nothing is built (`noteNotice()` is T007's to call). The run comes a day
  after it, or at once if the user chose `on` (store or variable) or ran a build.
- A stored `off` with a set installed restores it; an entry removed by hand does too (`settle()`).
- `build` by hand ignores the floor, the waits and the day's limit, not the lock or a stored `off`.
- After an automatic install the stored `on` that `install` writes is removed again, so that the
  variable and the default keep deciding (FR-001).

State in `~/.cheaper/rule-compact/`: `watch.json` (stamps, digests, waits, skipped files), `runs.json`
(200 rows: path, digest, result, tokens, put-backs, sizes; no rule text), `watch.lock`.

## Not built here

- `status` does not yet show runs or skipped files: `report()` gives them (FR-028), `rule_compact.js`
  is not one of T013's files.
- An installed source that is deleted, gets `paths:` or is skipped keeps its entry: the install module
  has no removal of one source. The guard already loads its present text, or nothing.
- The notice text (FR-003) is T007.
- A stored `off` that arrives during the install's self-check is undone by a restore afterwards; the
  self-check itself runs to its end.
