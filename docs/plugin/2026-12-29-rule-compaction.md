# Rule compaction: status and compare (spec 014, T003)

**Codex (T015, 2026-12-30).** An `AGENTS.override.md` replaces `AGENTS.md`, but no hook can refresh it before the
same session reads it (`specs/014-rule-compaction/research.md` R4). Codex therefore stays watched only: the watched list
now names both files (`HARNESS_FILES` in `rule_guard.js`, read by the watcher and the plugin notice), and
`cheaper rules compact status` says why. Test: the override case in `cli/test/rule_compact_hook.test.js`.

**One store reader (2026-12-30).** The plugin's idle-thread advisor read a store whose `overrides` is a list as usable
and said on, while the guard and the gateway said off. It now parses the store with the guard's `storeDoc`. Test: the
list row of "the switch: hook, guard and CLI give the same answer" (`cli/test/rule_compact_hook.test.js`), which failed
in run 014-R7.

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
- Since T008 the registry row exists, so a gateway write of `features.json` keeps the stored `rule_compact` value.

A real `claude` has since run the self-check and sessions (see "Live proof"). **Not verified:** that the self-check
sends nothing outside 127.0.0.1; Linux.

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

## Live proof (T009, 2026-12-29)

**No model ran.** The throwaway config folder had no login and no credential was copied, so 0 real tokens were used.
The programs were real: `claude` 2.1.346 (PATH) and the 2.1.358 binary inside the desktop app, in print mode, with a
local stand-in as the model. Installed from `983142bc`: CLI 0.4.2 and plugin 0.5.24, read back byte for byte. All rule
text was invented. "Simulated" below means the stand-in or a moved file time.

| Criterion | Result |
|---|---|
| SC-001 | Pass in print mode (both binaries) and the interactive terminal (2.1.346): the `instructions` record lists the copy and not the original. Subagent, linked worktree and a session in the home folder got the copy. Desktop app window and Cowork: `unverified` (they cannot be pointed at a throwaway folder) |
| SC-003 | Pass: after a source edit, the same session, a new session, `/clear` and `/compact` in the terminal, and `-p /compact` got the full new text. A resumed session got the new text and one guard line; the old copy stays in its history. `PreCompact` is not needed. Desktop app window: `unverified` |
| SC-004 | Pass for the default (off) with a real session: one request, settings unchanged, no work folder, no sync process. Below the floor and before the notice: tests only |
| SC-005 | `unverified` (no login). The stand-in writer says nothing about a real ratio, findings, put-backs or tokens. The estimate factor and the FR-027 limits are unchanged |
| SC-006 | `unverified` (billed input came from the stand-in). `compare` did accept two real session records. Instruction files on a stand-in set: 38,696 to 18,157 bytes |
| SC-008 | Pass: `off` and `cheaper uninstall` left the settings file byte-identical and every source unchanged; after `uninstall` no file under `rules/cheaper-compact/` or `cheaper-rules/`. `--purge` not run |
| SC-009 | Pass: the installed guard, 10 runs, whole process median 31.5 ms against 27.6 ms for an empty `node`, so about 4 ms of check; 40 sources and 256 KB in the test: median 4.87 ms |
| SC-011 | Pass with simulated waiting (file times and the last look moved back): one added and one edited rule, no command typed, full text in the sessions in between, 2 of 2 compacted, the next notice named both with tokens |

The notices (first, and two run notices) were read and are kept outside git in
`/Volumes/Harness-Cache/harness/evidence/cheaper-014-t009/notices.txt`. No screenshot was taken.

### Seen on the way

- Two defects, fixed with red tests: see [model calls](2026-12-29-rule-compaction-model-calls.md). The real program
  took `-p --safe-mode --tools "" --no-session-persistence --session-id --json-schema`, one request per call.
- The plugin hook starts the `cheaper` beside `node` when there is one. On this machine that is an older global npm
  copy, so the hook proof set `CHEAPER_BIN` to the installed copy.
- `compare` refuses a pair while `cheaper-restored-note.md` is loaded in one of them. Measure the originals before the
  first install, or delete the note.
- `claude plugin marketplace add` and `plugin install` printed success and did not exit; the CLI installer has no
  time limit for them (not part of 014).

## The switch (T008; FR-001)

Source: the `rule_compact` row and its `_state_of` lines in `cli/assets/gateway/app/features.py`, `DEFAULT` in
`cli/assets/plugin/hooks/rule_guard.js`, the release exception in `docs/release/feature-exceptions.json`. Test:
`cli/assets/gateway/tests/test_rule_compact_feature.py`.

- On by default, two states, in `CLIENT_SIDE`, in no savings profile. Order: kill switch `CHEAPER_LAYERS_DISABLE`,
  stored choice, `CHEAPER_RULE_COMPACT`, Quality profile (off), on. A store that cannot be read is off.
- A blank `CHEAPER_RULE_COMPACT` counts as unset (spec FR-001); before T008 the guard read it as off. Other switches
  are unchanged.
- Why on: the owner asked for it (spec, first and third quote). The release gate skips its proof check for
  `CLIENT_SIDE` rows, so the exception entry says what is not shown.
- **Order changed on 2026-12-29:** T008 was to follow T009 and T011. It lands on `dev` without T011's result because
  the real run was refused by a usage limit (2026-12-29), unmeasured. **Unverified:** SC-005, SC-006, SC-007. No equal model
  behaviour and no saving is claimed. Nothing is released or installed.
- Affects: the Features tab and profile payload (one more switch, on), `thrift.js`, `rule_watch.js`, the guard.

## The Features tab text (2026-12-30)

The tab's info panel moves a whole sentence into the collapsed "Technical details" when it names a file, a variable
or an identifier (`TECH_RE` in `dashboard.html`). The first sentence of this switch named `CLAUDE.md`, so the tokens,
the settings edit and the copies the model reads were hidden. Found on the screen captures. The text now says
"instruction and rule files"; `test_rule_compact_feature.py` fails if a sentence would be hidden again.

## A link that points nowhere (2026-12-30, finding G14 of spec 013's review)

One dangling link in the rules folder ended the plugin's walk of that folder, so the memory notice and the first
rule compaction notice missed every rule after it. Each entry is now read on its own (`thrift.js`,
`swappableRules` and `alwaysLoadedMemory`). The CLI's walks already did this. Test: the last case of
`cli/test/rule_compact_hook.test.js`.


## Project and folder files (T010, FR-019)

Why: a project's or folder's `CLAUDE.md` or `AGENTS.md` loads into every chat there, like a user rule. Source:
`rule_compact.js` (`folderRefusal`, `gitRefusal`, `removePlace`, `folderBroken`), `rule_guard.js` (`placeFor`,
`ownsPlace`), `rule_watch.js` (`leaving`). Test: `cli/test/rule_compact_folder.test.js`.

**Shipped as report only.** `FOLDER_SWAP` in `rule_compact.js` is `false`: it is not yet shown that a session gets an
edited folder file back in that same session (seen only for files in the config folder), and T010 says to report only
until it is. A file that passes every check below reads `report only: not yet seen ...`, and `install` refuses it.
`folderSwap: true` (tests, and the by-hand run) turns the swap on; no command line or variable does.

With the swap on, the file stays where it is, its absolute path goes into `claudeMdExcludes` of the **user** settings
(never a project's), and the copy stands in its sibling `.claude/<same name>`. Report only, with its reason:

- the sibling place exists and is not Cheaper's, or `.claude` is a symlink;
- git would show the place or already tracks it, or git cannot say (no `.git` above the folder means no git);
- an exclusion (user settings, or the folder's or project's) would leave out the place and not the original;
- the place would lie in the Claude config folder (the home folder's `CLAUDE.md` and `AGENTS.md`);
- the file is itself in a `.claude/` folder, or fails a check of FR-005.

The guard writes a folder place only when it is absent or holds bytes Cheaper wrote (the checked copy, the source's
text, or a digest in `cheaper-rules/written/`). Anything else stays; the line names the original to read, and the next
look ends the swap, as it does when git starts to show the place. A deleted original takes its place with it, because
an empty `CLAUDE.md` there might still keep `AGENTS.md` out. `off`, `drop` and uninstall remove the place, and `.claude`
only when the install made it and it is empty.

`status` says that Copilot CLI also reads `.claude/CLAUDE.md` and would see both texts. `compare` counts a place as its
original while the set is installed. The automatic run builds user files only: a folder file is prepared, checked and
installed by hand.

**Unverified (no real program here):** research P10, P11 and P14 with the installed copy; an edit between two sessions
and within one; a nested folder below the project; whether Claude Code counts an empty `CLAUDE.md`.

## The notice's size floor and other harnesses (2026-12-30)

- The 10,000-token floor of the hook counts the files the CLI would compact: `sourceRefusal()` of `rule_guard.js`
  is the one test of a file (regular, own, at most 256 KB, UTF-8, no `paths:` on a rule, no `@` import of an existing
  file, no glob characters), used by both, and the hook also leaves out what `skip` names.
- The notice names another harness's user file that is new or changed since the user was last told, with its size
  (FR-020), after the first notice or in it. `status` lists these files too, against the last look.

## The owner's own set (T012, 2026-12-30)

Only counts, sizes and dates stand here. The files, ledgers and judgements are in the owner's private repository.

- 26 files. 100% of their source lines are in a ledger.
- 6 files went to a second judge, a separate run that did not write the copies (Claude Opus 5.6; the writer was
  Claude Sonnet 5.6). It judged 245 entries: 201 `same`, 43 `background`, 1 `changed`. It caught 5 of 5 planted losses
  in each of the 6 judgements and called 7 of 7 sound planted entries `same`.
- `check` on scratch copies of those 6 work folders, with a temporary home and config folder: 5 `passed` (51,913 bytes
  to 50,160), 1 `open` for the changed entry. Nothing was put back for it.
- 19 files are `dropped`: with the lost lines put back, the copy would not be smaller than its source.
- 1 file is `rejected` by the program check.
- Sizes of all 26: originals 246,200 bytes; shortened 164,943 before the put-back; 185,244 with it in the 6 files. The
  put-back in the live sources was reverted and waits for the owner's choice.
- Not done: no install, no before-and-after measurement, no continuation questions. T012 stays open.

## `status` on a long history (2026-12-30)

`status` took more than 120 seconds on a large history: `transcripts()` of `diet_core.js` listed every session's
`subagents/` folders, and `loadedFiles()` never reads those files. Measured by the coordinating session on a slow
external disk: about 200 seconds for 916 files, 1 second to read the record that was found. `transcripts()` now takes
`mainOnly`, which only `loadedFiles()` passes; the two diets list everything as before. Without a record,
`loadedFiles()` reads at most 40 sessions or 256 MB, newest first, and `status` then lists the files on disk and says
so. The timing after the change was not measured on that disk. Test: `rule_compact.test.js`, "status lists no
subagent folder".

## Consent and stopped work (max review M5, M6, M8, M9, M13, M20, 2026-12-30)

| Before | Now |
|---|---|
| `claude -p` recorded the first notice, which it shows to nobody | `thrift.js` gives or uses up a notice only when `CLAUDE_CODE_ENTRYPOINT` is in its list |
| one notice stood for every config folder | `watch.json` keeps `noticeAt` for `~/.claude` and `noticeIn` for the others |
| a build of one file opened the gate for all | a command by hand covers its files and says what runs by itself |
| an uninstall did not stop a running look | the uninstall removes `watch.lock` first; a run without its lock kills its call, installs nothing and writes nothing |
| `off` during the self-check ended as `on`; entries removed by hand came back | the install reads both again under the lock |
| a killed first install was read as a removal by hand | a `pending` path is unfinished; the next look keeps what the settings leave out and clears the rest |

The notice now names the model and the day's token limit of the runs by itself. Tests: `rule_compact_hook.test.js`,
`rule_watch.test.js`, `rule_compact_install.test.js`.

## Low findings of the max review (2026-12-30)

- A source that is gone is reported as gone, not as "full text used" (guard).
- `rules compact skip --undo <file>` takes a skip back.
- The guard reads `+(a|b)`, `@(a)`, `*(a)` and `?(a)` in a settings pattern.
- A store of another version or bad JSON holds no choice for the watch either; `features.py` also treats `NaN`,
  `"version": true` and very deep nesting as a broken store.
- A flag that the copy adds is a finding, `flag_invented`.

Tests: `rule_guard.test.js`, `rule_watch.test.js`, gateway `test_features.py`. Still open items are at the end of
`specs/014-rule-compaction/spec.md`.

## Planted faults of T003, T010 and T014 (2026-12-30)

`specs/014-rule-compaction/reviews/mutations.js` now holds them: sizes from the folder, the cache fields left out, a
`CLAUDE.md` excluded with its sibling place empty, and the copy path written in a second step. Each turned its named
test red in a single-test probe with the fault applied in memory; the full mutation run has not been repeated.

## `status` on an installed source (2026-12-30)

Before a session has recorded what loaded, `status` lists the files on disk and said `can be swapped` for sources already
swapped. A source in the installed record now reads `swapped: a copy of it is installed` (`rule_compact_open.test.js`).
