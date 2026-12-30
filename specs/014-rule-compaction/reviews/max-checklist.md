# Max review (pass 4): spec 014, rule compaction

- **Reviewer:** Claude Opus 5.6 (`claude-opus-5-6`), effort `max`, agent `spec-author-max`. Did not write the spec or the code.
- **Reviewed commit:** `7f70d19f` on `origin/dev` (2026-12-30). A later commit is named on the line that read it.
- **Scope:** what changed since the earlier reviews (T010 and the defect fixes), the spec sections those touch, the
  test results, and the seven questions in part C. Reading and small probes in temporary homes. No test suite is run here.
- **Not touched:** source, tests, `spec.md`. The only file this review writes is this one.
- **How to resume:** start at the first unticked line. Redo a ticked line only if its file changed after `7f70d19f`.
- **Findings** are numbered `M1`, `M2`, ... and ranked in the last section. `probe` means run, `reading` means read only.
- **Line numbers** are those of `7f70d19f`. One later commit changed a reviewed source: `b371365f` (T015), read, no finding; it
  moves `rule_compact.js` after line 996 by four.

## A. Documents

- [x] A1 `spec.md`: every FR, SC and edge case read; which ones the changes since the high review touch
  - Read at `b371365f`. The code does something else than the text in: FR-003 (M5, M13), FR-014 (M10), FR-016 "can lose
    nothing" (M1), FR-018 "for a day" (M15), FR-018a (M2, M13), FR-027 "never another key" (M4) and its day limit (M7, M11),
    SC-008 (M17), and three edge cases: removed by hand (M2, M8), hooks off after an install (M3), a synced config folder (M2).
  - Still `unverified`, as the spec says itself: SC-005, SC-006, SC-007, the desktop app window, Cowork, Linux.
- [x] A2 `tasks.md`: each ticked task names its files, test and done condition, and the code exists
  - Every task names files, test and done condition, and the files of all built tasks exist. T001 to T005, T008, T010 and T013
    are on `dev` and not ticked; `handoff.md` says to tick them only after their done conditions were checked (M18).
- [x] A3 `blind-spots.md` and `reviews/high-review-checklist.md`: what was already found, what was left open
  - The high review's open point 5, hooks switched off while a set is loaded, is still open and worse than written there (M3).
  - Two answers in `blind-spots.md` do not hold. "`off` during a build": not for a build by hand (M8). "Uninstall during a
    build": the marker exists only during the install's self-check, not during the model calls of the run (M6).
- [x] A4 `reviews/mutations.js`: which lines it holds, and whether the lines still exist in the source
  - 10 planted faults; all 10 anchors exist at `7f70d19f` (checked with `--check`, no suite was run). None of them stands in
    code of T010, `dc65c070` or a later fix. Worth a row each: the managed file in the guard's exclusions, the check
    before the first call, the marker of an uninstall, the notice as proof of the plugin.

## B. Changes since the earlier reviews

- [x] B1 `77f2a066` FR-011: `rule_work.js`, `rule_writer.js` (quote of 8, planted sound lines, `file1`/`file2` keys)
  - Reading and probe. The quote of 8 characters, the 3 of 7 sound entries, the key names `file1` and `file2` and the older
    names are built as the spec says, and the test of each can fail. One gap: M12.
- [x] B2 `4772befe` T010: `rule_compact.js` project and folder rule files, report only until seen
  - Reading, no finding. While `FOLDER_SWAP` is `false`, a project or folder file is reported and never written (C6).
- [x] B3 `4772befe` T010: `rule_guard.js` project and folder part
  - Reading, no finding. This part acts only on record entries marked `folder`, and nothing that ships writes one.
- [x] B4 `4772befe` T010: `rule_watch.js` part, and `rule_compact_folder.test.js`
  - Reading, no finding. The folder tests turn the option on, so they hold code that does not run yet. One test
    (`rule_compact_folder.test.js:193`) holds the shipped default.
- [x] B5 `dc65c070`: profile off stores nothing, uninstall during install, Windows, no API key in automatic calls
  - Reading and probe. A profile's off stores nothing, Windows refuses, an uninstall during the self-check ends the install: built,
    and the tests can fail. Gaps: M4 (what a call inherits besides the two dropped keys), M6 and M8.
- [x] B6 `2564d810`: `uninstall.js` restores before the command goes; `uninstall_cli_compact.test.js`
  - Reading and probe. Both new tests can fail. The rule asks only for `manifest.json`, so a set without its record passes it
    with exit 0 while the originals stay excluded (M2).
- [x] B7 `8fafedc6`, `67e798eb` (T014): `rule_diet.js` and compaction keep each other's exclusions
  - Reading, no finding. Original and copy are written, kept and removed under one name (`diet_core.js:425-431,446-449`). A
    record of compaction that is unreadable or has no usable `sources` keeps the copies on record (`rule_diet.js:345-353`).
    The copies' folder is skipped when rules are listed (`rule_diet.js:80`), so a copy is never judged as a rule and its
    signals are not counted twice. `67e798eb` is tests only. The tests write real settings files and count the writes.
- [x] B8 `893b8fc4`: unusable feature store is off in guard, `describe()` and `features.py`
  - Reading and probe, no finding beyond the three hand-made files under C4.
- [x] B9 `5f51a029`: no model call when the install would refuse; `off()` split
  - Reading and probe. The check before the first call leaves out two things the install refuses later: a file that is not
    Cheaper's in the places folder, and the self-check. Both are then paid for again every day (M7).
- [x] B10 `d9591577`: work folders pruned, switch shown in status, nothing built once the plugin is gone
  - Reading. Low: files go one by one by their own age, so a work folder that a person still uses can lose `numbered.txt` and
    keep `copy.md` (the document says so). `pluginGone` knows one marketplace id (`rule_watch.js:97-104`).
- [x] B11 `74511042`: notice floor, other harness files named
  - Reading, no finding of its own. The notice that it changes is the one of M5.
- [x] B12 `360becb6`: guard reads managed exclusions and brace patterns
  - Reading and probes with the real program. `{a,b}` works in `claudeMdExcludes`, which FR-016 lists as open. `+(a)` works there
    too, and the guard does not read it (Low). The guard asks only "original left out, copy not"; the opposite is M1.
- [x] B13 `c770f028`: a path cut from a glob in `rule_ledger.js`
  - K9 confirmed by probe (`check` before and after the commit, same input): the fix opened a hole. `app.config.js` changed
    to `web.config.js`, and `billing.test.js` to `gateway.test.js`, gave `path_lost, path_invented` before and give nothing
    now. Controls: `app.js` to `web.js` is found before and after; an unchanged `app.config.js` was refused before and passes now.
  - Older gaps, the same before and after: `wrangler.toml.backup` to `wrangler.toml`, `.env.dev` to `.env.prod` and
    `worker.ts` to `server.ts` give nothing outside a code span. In a code span every one of these is found.
- [x] B14 `56faa437`: a record written by a command is no proof of a removed plugin
  - Reading, no finding. A shown notice is now the only proof that the plugin was ever there; the document says what that misses.

## C. Questions to look hardest at

- [ ] C1 Restore, off, uninstall and plugin removal: can any path leave an original excluded with no copy loaded?
- [ ] C2 Can any path delete or overwrite a file the user wrote or edited (rule file, copy, settings, record)?
- [x] C3 Two sessions, two runs, a crash or a kill between two writes: lock, order of writes, recovery
  - Probe, holds: SIGKILL at each of 31 write steps (first install, later install, `off`, uninstall's restore, `drop`), each
    followed by a session start, a look two hours later, `off` and a restore. In no state does neither text load, and `off`
    and restore bring the settings file back byte for byte every time.
  - K6 confirmed: a first install killed after the record or after the place. The next look answers `removed_by_hand` and
    stores `off`, which nobody chose. The feature stays off for good and the model is told of a removal by hand.
  - K7 confirmed: a later install killed at the same two steps. The look answers `nothing` and both texts load until the
    source changes.
  - K1 confirmed: `off` from another process during the install's self-check of a build by hand, or of `install <folder>`.
    The store ends at `on` with the copy loaded, also when the run saw the `off` and reported `stopped`
    (`rule_watch.js:235` compares a store that `rule_compact.js:971` has already overwritten).
  - N3 (new) confirmed: the user takes Cheaper's entries out by hand while an automatic run builds the second of three
    files. The same run writes the exclusion and the hook again, no `off` is stored and the next look says `nothing`.
- [x] C4 The off switch and an unreadable, missing or odd store: guard, hook, CLI and gateway give one answer
  - Probe: 41 stores and environments, each asked of the guard, the CLI, the plugin hook and `describe()`. 38 agree. The
    other three are hand-made files where the feature itself is off and only the Features listing is wrong: `"version": true`
    and a `NaN` in the file (listing says on), and JSON nested 100,000 deep (`RecursionError`, the listing fails). Low:
    `features.py:755-759` catches `ValueError` only and compares `True != 1`.
  - K12 (low): a version 2 store that holds `off` still starts the restore (`rule_watch.js:67`), while FR-002 says an
    unusable store leaves the set in place. Nothing is lost by it.
- [ ] C5 Tokens spent without consent: every path that starts a model call, and every gate in front of it
- [x] C6 Project files: what is swapped, in which settings file, and what git then shows or commits
  - Reading, no finding. `FOLDER_SWAP` is `false` (`rule_compact.js:23`) and only a test option turns it on, so 014 writes
    nothing under a project folder: every write call in `rule_compact.js`, `rule_watch.js`, `rule_work.js` and the guard goes to
    the config folder or `~/.cheaper`. The one project write is 013's `.claude/settings.local.json`, which now also holds the
    copy's absolute path. It is refused when git tracks the file or does not ignore it (`diet_core.js:299-304`).
- [ ] C7 New tests: could each one fail? Mocks, empty sets, wording-only assertions, unreachable branches
- [x] C8 Settings file handling: symlink, mode, comments, unknown keys, concurrent writer, empty or broken JSON
  - Probe: 14 shapes, install then restore. Comments, a byte order mark and an empty file are refused before any call and stay
    untouched. In the other 11 the data is the same afterwards.
  - K13 (low): the bytes are not, for an array on one line, a one-line file, CRLF, escaped letters, `1.0`, a key twice and a
    number above 2^53 (which is then rounded in the file). SC-008 promises byte-identical. The backup holds the old bytes.
  - Reading: a symlinked file or folder is refused, the mode is kept, a file that changed since it was read is not written
    over (`diet_core.js:317-333`), and only recorded entries are removed.
- [ ] C9 Meaning: what the ledger, the judge and the self-check still let through after FR-007 and FR-011 changes
- [ ] C10 Privacy: no rule text, account detail or spend in records, logs, docs or tests (the repository is public)

## D. Test results

- [ ] D1 `014-R1` 568/568 and `014-R3` 159/160: what they covered and at which commit; what no run has covered
- [ ] D2 Tests changed by `56faa437`: read for a wrong expectation before their first run

## Findings, ranked

Not ranked yet. Confirmed so far, by the ids used below:

- **N1 (new, probe)** The record folder is gone (`cheaper-rules/` deleted by hand). `readRecord` says "nothing installed", so
  the next look does nothing (`small`), `off` answers ok with 0 restored, and `uninstall`, `uninstall rule-compact` and
  `uninstall gateway --purge` exit 0 with "leftover files removed". The user's settings still exclude every original and hold
  the hook of a guard that is not there. The copies load for ever, never checked again. The spec's edge case "removes ... the
  folder by hand" promises the originals back.
- **N2 (new, probe with the stand-in; Claude Code half from research P6/Q3)** The copies' folder is gone too, or only
  `settings.json` reached a second machine with the same home path. Then neither text loads, nothing says so, and no command
  finds or repairs it. `spec.md` says of a synced config folder "too much, nothing lost"; that holds only where the paths differ.
- **K9 (probe)** see B13.
- **K2 (probe, also with the real program)** The place of the user's `CLAUDE.md` is `rules/cheaper-compact/CLAUDE.md`, so an
  exclusion that covers the rules folder covers it, and does not cover the original. Real `claude` 2.1.346, throwaway home,
  marker words: a project with `<config>/rules/**` or `**/.claude/rules/**` in `claudeMdExcludes` loads the user's `CLAUDE.md`
  without compaction and **neither original nor copy with it**. The guard says nothing (`rule_guard.js:275` handles only the
  opposite case), `status` says "can be swapped", and with the pattern in the user's own settings the file is installed and
  lost in every project. The self-check cannot see it: it runs without the user's exclusions. FR-016 says that a pattern "can
  lose nothing".
- **K8 (probe)** A line added to a copy is gone at the next session start: overwritten with the checked copy, kept nowhere, nothing
  said to the model or in `fellBack`. `off` deletes it the same way. The copy is the file a session names as its rule
  file, so "add this to my rules" is likely to land there, and its first line does not say that edits are lost. FR-014
  asks for the source's text and a message when a place was altered.
- **K11 (probe)** After `off` the line "A session opened before this must read these files now: ..." stays in the rules folder
  for ever: a line 40 days old survives a look, a command, a guard run and `status`. Every later session loads it. FR-018
  says one day.
- **N8 (new, probe)** Hooks switched off after an install, by `disableAllHooks` in the user's settings or `allowManagedHooksOnly`
  in the managed ones. The guard no longer runs, and a rule edited afterwards never loads: the place keeps the old copy, three
  daily looks answer `cannot_install`, `status` has no note and says "can be swapped". Control with hooks on: the added line
  loads. The spec's edge case says that the next `cheaper` command "restores the set"; my grep for `disableAllHooks` finds
  only the refusal of a new install (`rule_compact.js:475`).
- **K15 (probe, real `claude` 2.1.346 with the pinned hook and CLI)** Two unattended `claude -p` runs, 25 hours apart. Run 1 stores
  `noticeAt`; the notice is in neither stdout nor stderr nor the model's request (only `stream-json` output carries it).
  Run 2 starts the automatic run: 4 model calls, settings edited, 2 files swapped, nobody told. Against FR-003. The hook
  could tell: `CLAUDE_CODE_ENTRYPOINT` reads `sdk-cli` there. The notice after a run is used up the same way.
- **K10 (probe, real `claude`, invented credentials)** FR-027's "never another key" does not hold in two setups. The details are in
  the report to the session that started this review, not here.
- **N7 (new, probe)** A whole requirement taken out of the copy with the label `moved` and the reason `history` ("Never ...", "You
  must ask ...", a command with a limit) passes the program check: nothing. The only gate is the reviewer's answer
  `background`, and the planted file that shows whether a reviewer can judge holds 12 `compacted` entries and no `moved` one.
- **K14 (probe)** A record that cannot be read: the copies load, the guard says that they were not checked, `off` and uninstall
  refuse honestly (exit 1, the command is kept), but the only way back is to repair the JSON by hand. `status` is silent.
- **K1, K6, K7, N3 (probe)** see C3.
- **K5 (probe)** `cheaper uninstall`, also with `gateway --purge`, while a writer call of an automatic run is open: it exits 0 with
  "leftover files removed". The run goes on, makes two more model calls and installs the next file: exclusion and hook are
  back in the settings, `cheaper-rules/` and `~/.cheaper/rule-compact/` exist again, and the command that could undo it is
  gone. `uninstall rule-compact` does stop the run, through the stored `off`, but its run folder is written again. The
  uninstall document names only the folder.
- **K3 and K4 (probe)** A copy that can never be installed is paid for again every day, for the same unchanged text: 4 calls a day
  for two files on six days in a row, with a self-check that is `inconclusive` for this `claude` and with a `.DS_Store` in
  `rules/cheaper-compact/`. A reply that is never valid costs 2 calls a day and is recorded as 0 tokens (N4), so the limit
  of 300,000 tokens never counts it. Control: with nothing in the way, 4 calls on day one and 0 after.

## Candidates from reading, not yet probed

Saved so that a cut-off loses nothing. Each one is confirmed, corrected or dropped by a probe before it moves up.

- K1 `rule_compact.js:969-971`: `off` typed during the self-check of a by-hand build is overwritten with `on`.
- K2 `rule_compact.js:162-170`, `rule_guard.js:275`: an exclusion that matches the copy's place but not the original.
- K3 `rule_watch.js:289-290,355`: a build that can never be installed is paid for again every 24 hours.
- K4 `rule_compact.js:449-482`: a foreign file in the places folder is found only after the tokens are spent.
- K5 `uninstall.js:276-300`, `rule_watch.js:277-315`: a full uninstall does not stop a run that is in a model call.
- K6 `rule_compact.js:570-587,598-606,786`: a first install that stops before the settings write is read as removed by hand.
- K7 `rule_watch.js:186-206`: the same stop in a later install leaves a file recorded as installed, never finished.
- K8 `rule_guard.js:280-303`: an edit made in a copy is overwritten at the next session start and nobody is told.
- K9 `rule_ledger.js:90,237,271`: a changed first part of a two-dot file name is neither lost nor invented.
- K10 `rule_watch.js:243-247`: what the automatic calls inherit when the user's session talks to another host.
- K11 `rule_compact.js:685-692`: the one-day line left by `off` has no sweeper.
- K12 `rule_watch.js:67`: `off` is accepted from a store that cannot be used, against FR-002.
- K13 `diet_core.js:317-333`: a settings file with inline arrays is not byte-identical after uninstall (SC-008).
- K14 `rule_compact.js:655-683`: an unreadable record leaves no command that restores the originals.
- K15 `thrift.js:373-449`: the first notice in a session nobody watches starts the 24 hours.
- K16 to K22 (low): `skip` has no undo; `GLOB` misses some characters; one marketplace name; `node` on PATH; a source
  that becomes unswappable after install; an orphan place; `unstored` not reported by `uninstall rule-compact`.
- Dropped by a probe with the real program 2.1.346: exact paths with `( ) ! + @ |` are left out as asked, so `GLOB` misses
  nothing that matters; `CLAUDECODE=1` does not stop the calls. Settled for FR-016: `{a,b}` works in `claudeMdExcludes`.
