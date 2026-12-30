# Rule compaction: status and compare (spec 014, T003)

Source: `cli/src/rule_compact.js`, routed by `cheaper rules compact` in `cli/bin/cheaper.js`. Tests:
`cli/test/rule_compact.test.js`. Checks of a shorter copy: [ledger](2026-12-29-rule-compaction-ledger.md) and the
work folder (`cli/src/rule_work.js`).

Why: the owner measures his own rules before anything is loaded by itself (spec slice 1, FR-004, FR-005, FR-021 to
FR-024). Nothing here changes what loads; `status` and `compare` write nothing and print no instruction text, prompt or
reply. `cheaper rules` without `compact` is spec 013 and is unchanged.

## `cheaper rules compact [status] [--json] [--project DIR]`

- Sizes come from the newest session of the project (30 days, as 013 reads history) that has an `instructions` record:
  `path`, `type` and the length of `content` (bytes). Without one, the files on disk are listed as "on disk, not what
  loaded".
- Each file is either "can be swapped" or has the reason it cannot (FR-005). Only a user `CLAUDE.md` and user rules
  qualify. The user's `skip` list is not read yet: nothing stores it before T013.
- A ratio appears only when the guard's manifest (`cheaper-rules/manifest.json`, slice 2) names places that the record
  holds: copy bytes from the record over source bytes from the manifest. Above 0.34 it says "target missed". The
  whole-session ratio is loaded bytes over loaded bytes with the sources in place of the copies.
- Tokens are estimated (characters / 3.5) and labelled so; bytes are measured. "Left out by the rule diet" uses the
  sizes on disk.

## `cheaper rules compact compare <session> <session> [--answers FILE]`

The first session holds the originals, the second the shorter text. A session is its id or the path of its `.jsonl`.
Billed input is `input_tokens` + `cache_creation_input_tokens` + `cache_read_input_tokens` of the first reply.

Refused: another model, program version, project or first prompt; no usage or no `instructions` record; anything else
in that record differing; a file that came or went (a place counts as its source); a changed file that is not a user
`CLAUDE.md`, a user rule or a `CLAUDE.md` / `AGENTS.md`. The list of tools, the system prompt and MCP servers are named
as not compared. No saving is recorded anywhere.

### The answers file (FR-023)

`{"questions": [{"id": "q1", "kind": "number", "expect": "<fixed string>"}], "nextStep": "<fixed string>"}`: 12
questions, 3 each of `number`, `command`, `exception`, `prohibition`; `nextStep` is optional. A question is answered when
its string stands in that session's reply text (case and spacing ignored). It fails when the shorter text's session
answers fewer, loses a question the other answered, or loses the next step. One run can differ by chance.

## Files, rules and effects

- Work folders `~/.cheaper/rule-compact/*` are the store `rule_compact_work` in `stores.json`, removed after 14 days.
- Depends on `diet_core` (project root, transcripts), `rule_diet` (013's record, the first-prompt reading) and
  `tool_diet.readJson`. FR-024: everything stays in the user's own folders.
- Not verified: the exact shape of Claude Code's `instructions` record beyond research R2 (the tests use
  `attachment.type: "instructions"` with `attachment.files`), and that two real fresh sessions differ in no other field
  of it.

## `install <work folder>` and `off` (T004; FR-013, FR-016 to FR-018)

Why: a passed copy is loaded beside an untouched original, never outdated and always taken back. Test:
`cli/test/rule_compact_install.test.js`. The guard: [guard](2026-12-29-rule-compaction-guard.md).

**Install** takes a work folder whose judgement passed (`meta.passed`), and only while the source and the copy still
have the judged digests. It refuses, writing nothing: a source that `status` calls not swappable; a symlinked config,
rules or places folder or settings file; settings that are not JSON or have another shape; hooks switched off (user or
managed); a file among the places that is not Cheaper's; `CHEAPER_LAYERS_DISABLE`; a feature store that cannot be read;
Windows. Then the self-check, then under a lock: stored `on`, verified copy, ledger, `guard.js`, record, place, read
back, and ONE atomic settings write (the exclude and the `SessionStart` hook `node "<config>/cheaper-rules/guard.js"`).
The record holds the path as `pending` before that write and in `paths` after it, so a stopped install can be run again
and its exclude is still removed by `off`. Backups: `~/.cheaper/rule-compact-backups/` (20 per file, 7 days).

**Off** (`cheaper rules compact off`) stores `off`, then: the originals' text into the places (the guard, forced off),
the recorded entries out of the settings file, a read back, and only then the places go. A settings file that cannot be
edited keeps places, guard and record. One line stays in `rules/cheaper-compact/cheaper-restored-note.md` for open
sessions; the next `install` or `off` a day later removes it. `settle()` restores a set whose entry the user removed by
hand and stores `off`; `status` says so and changes nothing.

**Self-check** (FR-017): for each `claude` on the PATH and the newest in the desktop app, once per version: a throwaway
home and config folder with three invented files, a stand-in on 127.0.0.1, a dummy key and an environment built from a
short list. Baseline, swap (made by the same write code as install), and an edit that must reach the same session.
`failed` restores an installed set; `inconclusive` installs nothing new and leaves one alone. 30 s a run, 90 s in all.

**Affects:** `rule_diet.ruleFiles` skips `rules/cheaper-compact/`, so 013 judges and counts originals only;
`rule_diet` exports `writeSettings` (added to `diet_core`'s exports) and `unreadableReason`; `stores.json` has rows for
the places, `cheaper-rules/` and the backups.

**Not built here, and why**
- Nothing calls `settle()` or removes the day's line by itself before T013's look.
- Uninstall and purge (T006). The store rows are `keep` so nothing removes places before a restore.
- Until T008 adds the registry row, a gateway write of `features.json` drops the stored `rule_compact` value. The guard
  then puts the originals' text in the places: more text, nothing lost.

**Not verified:** a real `claude` in the self-check or in a session (the tests use a stand-in); that the real program
takes `--no-session-persistence` and these variables, and sends nothing outside 127.0.0.1; Linux.

## Model calls and the watch (T013; FR-006 `build`, FR-026 to FR-028)

`cheaper rules compact build`, `skip` and `sync`, and the look after a command, are described in
[2026-12-29-rule-compaction-model-calls.md](2026-12-29-rule-compaction-model-calls.md).

## Status, restore and a source that leaves (FR-018, FR-028)

- `status` also lists the last 5 runs (path, result, put-backs, tokens), the tokens used beside the bytes saved for each
  session start, files that change too often (with `skip`), a wait or pause, and skipped files. No rule text.
- `restore()` puts everything back and stores no choice; `off()` also stores "off".
- `drop()` takes single sources out of a loaded set: deleted, skipped (at once) or given `paths:` (next look). The record
  first says the path is leaving, then the exclude goes, then the copy, then the entry; a stop anywhere loads the rule at
  least once and the next call finishes. With no source left, everything is restored.
- `install <work folder>` typed by the user stores `on`. An install by the watch stores nothing.

Test: `cli/test/rule_compact_ends.test.js`. Callers affected: `rule_watch.js`, `uninstall.js`.
