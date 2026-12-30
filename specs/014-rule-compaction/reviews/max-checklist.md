# Max review (pass 4): spec 014, rule compaction

- **Reviewer:** Claude Opus 5.6 (`claude-opus-5-6`), effort `max`, agent `spec-author-max`. Did not write the spec or the code.
- **Reviewed commit:** `7f70d19f` on `origin/dev` (2026-12-30). A later commit is named on the line that read it.
- **Scope:** what changed since the earlier reviews (T010 and the defect fixes), the spec sections those touch, the
  test results, and the seven questions in part C. Reading and small probes in temporary homes. No test suite is run here.
- **Not touched:** source, tests, `spec.md`. The only file this review writes is this one.
- **How to resume:** start at the first unticked line. Redo a ticked line only if its file changed after `7f70d19f`.
- **Findings** are numbered `M1`, `M2`, ... and ranked in the last section. `probe` means run, `reading` means read only.
- **Line numbers** are those of `7f70d19f`. Two later commits changed a reviewed source, both read, no finding: `b371365f` (T015;
  it moves `rule_compact.js` after line 996 by four) and `aae67d14` (the advisor's switch in `thrift.js`).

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
  - M14 confirmed by probe (`check` before and after the commit, same input): the fix opened a hole. `app.config.js` changed
    to `web.config.js`, and `billing.test.js` to `gateway.test.js`, gave `path_lost, path_invented` before and give nothing
    now. Controls: `app.js` to `web.js` is found before and after; an unchanged `app.config.js` was refused before and passes now.
  - Older gaps, the same before and after: `wrangler.toml.backup` to `wrangler.toml`, `.env.dev` to `.env.prod` and
    `worker.ts` to `server.ts` give nothing outside a code span. In a code span every one of these is found.
- [x] B14 `56faa437`: a record written by a command is no proof of a removed plugin
  - Reading, no finding. A shown notice is now the only proof that the plugin was ever there; the document says what that misses.

## C. Questions to look hardest at

- [x] C1 Restore, off, uninstall and plugin removal: can any path leave an original excluded with no copy loaded?
  - Yes, by probe: M1 and M2 (no text loads), M6 (installed again after an uninstall), M13 (a second config folder), M16 (an
    unreadable record). In M3 a copy stays loaded that nobody compares with its original any more.
  - Holds, by probe: the 31 kill points of C3; a settings file put back from an old backup; an original that was edited, renamed,
    deleted or replaced by a link; a store that cannot be used; a settings file that cannot be edited (refused, and said).
- [x] C2 Can any path delete or overwrite a file the user wrote or edited (rule file, copy, settings, record)?
  - Probe: no original was changed in any run. The user's own files in `rules/cheaper-compact/` survive `off`, `uninstall
    rule-compact` and `uninstall gateway --purge`. No project file is written (C6).
  - Lost: an edit made in a copy (M10). Low: a user's file inside `cheaper-rules/` goes with an uninstall.
- [x] C3 Two sessions, two runs, a crash or a kill between two writes: lock, order of writes, recovery
  - Probe, holds: SIGKILL at each of 31 write steps (first install, later install, `off`, uninstall's restore, `drop`), each
    followed by a session start, a look two hours later, `off` and a restore. In no state does neither text load, and `off`
    and restore bring the settings file back byte for byte every time.
  - M9 confirmed: a first install killed after the record or after the place. The next look answers `removed_by_hand` and
    stores `off`, which nobody chose. The feature stays off for good and the model is told of a removal by hand.
  - M9 as well: a later install killed at the same two steps. The look answers `nothing` and both texts load until the
    source changes.
  - M8 confirmed: `off` from another process during the install's self-check of a build by hand, or of `install <folder>`.
    The store ends at `on` with the copy loaded, also when the run saw the `off` and reported `stopped`
    (`rule_watch.js:235` compares a store that `rule_compact.js:971` has already overwritten).
  - M8 as well: the user takes Cheaper's entries out by hand while an automatic run builds the second of three
    files. The same run writes the exclusion and the hook again, no `off` is stored and the next look says `nothing`.
- [x] C4 The off switch and an unreadable, missing or odd store: guard, hook, CLI and gateway give one answer
  - Probe: 41 stores and environments, each asked of the guard, the CLI, the plugin hook and `describe()`. 38 agree. The
    other three are hand-made files where the feature itself is off and only the Features listing is wrong: `"version": true`
    and a `NaN` in the file (listing says on), and JSON nested 100,000 deep (`RecursionError`, the listing fails). Low:
    `features.py:755-759` catches `ValueError` only and compares `True != 1`.
  - Low: a version 2 store that holds `off` still starts the restore (`rule_watch.js:67`), while FR-002 says an
    unusable store leaves the set in place. Nothing is lost by it.
- [x] C5 Tokens spent without consent: every path that starts a model call, and every gate in front of it
  - Gates read and tried: the notice and 24 hours, a stored `on`, a build by hand, the size floor, 300,000 tokens a day, the
    waits, and one run at a time. The lock holds: it names its process, and every call is cut at the end of the run.
  - Open: M5 and M13 (nobody was told), M7 and M11 (paid for without a result and counted as 0), M6 (goes on after an
    uninstall), M8 (installs again what was removed by hand).
  - The spec contradicts itself: after a build by hand of ONE file, also one that failed, all other files are built by themselves
    two hours later without a notice (probe). The table "What on by default does" allows it, FR-003 forbids it, and the
    command does not say it (M20).
- [x] C6 Project files: what is swapped, in which settings file, and what git then shows or commits
  - Reading, no finding. `FOLDER_SWAP` is `false` (`rule_compact.js:23`) and only a test option turns it on, so 014 writes
    nothing under a project folder: every write call in `rule_compact.js`, `rule_watch.js`, `rule_work.js` and the guard goes to
    the config folder or `~/.cheaper`. The one project write is 013's `.claude/settings.local.json`, which now also holds the
    copy's absolute path. It is refused when git tracks the file or does not ignore it (`diet_core.js:299-304`).
- [x] C7 New tests: could each one fail? Mocks, empty sets, wording-only assertions, unreachable branches
  - Reading. The tests use temporary homes and real settings files, and none replaces the module that it tests. Sound:
    `rule_compact`, `rule_work`, `rule_diet_apply` (T014), `uninstall_cli_compact`, and the new T015 test.
  - Seem to cover more than they do: `rule_compact_install.test.js`, "install stopped after ..." (a thrown error, first install
    only, no look afterwards: M9) and "off ... leaves one line for a day" (the line goes only because the test calls `off`
    again: M15); `rule_guard.test.js:310` (a pattern over the rules folder, tried on a rule and never on `CLAUDE.md`: M1);
    its damage table (an altered place may be overwritten without a word: M10); `rule_ledger.test.js:259-269` (no changed
    name with two dots: M14).
  - Hold a finding as if it were right: `rule_watch.test.js:104` (a file is built again every day: M7) and `:218-220` (the record
    folder of a loaded set is deleted, and the test wants no look: M2).
  - No test at all: uninstall during a model call (M6; only during the self-check), an unattended session (M5), a loaded set
    with hooks off (M3; only with nothing installed), one slow file beside others (M11), a second config folder (M13), and since
    `56faa437` what the user is told when `off` cannot be stored. The comment at `rule_guard.test.js:78` is out of date.
- [x] C8 Settings file handling: symlink, mode, comments, unknown keys, concurrent writer, empty or broken JSON
  - Probe: 14 shapes, install then restore. Comments, a byte order mark and an empty file are refused before any call and stay
    untouched. In the other 11 the data is the same afterwards.
  - Low (M17): the bytes are not, for an array on one line, a one-line file, CRLF, escaped letters, `1.0`, a key twice and a
    number above 2^53 (which is then rounded in the file). SC-008 promises byte-identical. The backup holds the old bytes.
  - Reading: a symlinked file or folder is refused, the mode is kept, a file that changed since it was read is not written
    over (`diet_core.js:317-333`), and only recorded entries are removed.
- [x] C9 Meaning: what the ledger, the judge and the self-check still let through after FR-007 and FR-011 changes
  - Probe, one change at a time in a copy. Found: a unit, a number, a direction, must to should, a lost never or unless, a
    changed flag, a version, a file, a folder and a host name. Not found, so left to the reviewer: two numbers swapped,
    before and after, "over the limit of", times a day or a week, an ordinal, a person's name, a variable name in plain text, a
    branch name, and an ADDED flag such as `--force`. Low: FR-008's list of invented things could name flags and variables.
  - M12: a whole requirement labelled `moved`. M14: a file name with two dots.
- [x] C10 Privacy: no rule text, account detail or spend in records, logs, docs or tests (the repository is public)
  - Reading of 53 files: no home path, name, mail address or key. Low: public files hold the state of one login (its usage limit
    and the date it ends: `spec.md:32`, `tasks.md`, `handoff.md`, the continuation document) and two name a machine. "The
    login's usage limit refused the call" would say enough.

## D. Test results

- [x] D1 `014-R1` 568/568 and `014-R3` 159/160: what they covered and at which commit; what no run has covered
  - `014-R1`, 568 of 568, is on record for `48a2c993` (`tasks.md`). `014-R3`, 159 of 160 at `77f2a066`, comes from the task;
    my grep found it in no document.
  - No result on record for the code and tests after `77f2a066`: `8fafedc6`, `4772befe`, `67e798eb`, `dc65c070`, `2564d810`,
    `c7a0ecd4`, `893b8fc4`, `5f51a029`, `d9591577`, `74511042`, `360becb6`, `c770f028`, `56faa437`, `b371365f`, `aae67d14`.
    The main document names a later run, `014-R7`, for one red test (fixed by `aae67d14`), without its commit or counts.
- [x] D2 Tests changed by `56faa437`: read for a wrong expectation before their first run
  - Probe, both tests walked through against the pinned source without a test runner: every value they expect comes out (exit 0
    and three folders gone; first look with a build, after the notice one with `--no-build`, `no_plugin`, 0 calls).
  - The uninstall test no longer asks whether the user is told that `off` was not stored. He is not (M17).

## Findings, ranked

"Real program" is `claude` 2.1.346 and, where named, the desktop app's 2.1.358, in throwaway homes with invented text.

### High

- **M1 The user's `CLAUDE.md` disappears** (probe, real program, both versions). `rule_compact.js:162-170`, `rule_guard.js:275`.
  Its copy stands in `rules/cheaper-compact/CLAUDE.md`. A pattern over the rules folder, such as `<config>/rules/**` or
  `**/.claude/rules/**`, in the user's or a project's `claudeMdExcludes` leaves the copy out, and Cheaper's own entry leaves
  the original out. Without compaction the same pattern keeps `CLAUDE.md`. The guard and `status` say nothing, and the
  self-check runs without the user's patterns. FR-016 says that this "can lose nothing".
  Fix: refuse, and take back, a source whose place is left out by the user's or the managed settings; where a project does it,
  the guard names the original with "read this now". Correct FR-016.
- **M2 A set without its record can never be taken back** (probe). `rule_compact.js:655-658`, `uninstall.js:276-298`,
  `rule_watch.js:327`. `cheaper-rules/` deleted by hand, or only `settings.json` copied to a second machine with the same home
  path. The look does nothing, `off` answers ok, every uninstall exits 0 with "leftover files removed", and all originals stay
  excluded. With the copies gone too no rule loads, and nothing says so. The spec promises the originals back in the first
  case and "nothing lost" in the second.
  Fix: `off`, uninstall and the look read the settings before they say that nothing is there. If Cheaper's hook command stands
  in them without a record, take back the paths of a second list kept in `~/.cheaper`. Without that list (another machine)
  Cheaper's entries cannot be told from the user's own, which FR-018 protects: name the paths and the file, and exit 1.
  And let the hook command end in `|| echo "<read these files now>"`. Tried in both versions: with the guard file gone, or no
  `node` on the PATH, that text reaches the model in the same session.
- **M3 When the guard does not run, an edited rule never loads** (probe; the second half with the real program, both versions).
  `rule_compact.js:388,473-476`, `rule_watch.js:360`. (a) `disableAllHooks` or `allowManagedHooksOnly` set after an install:
  three daily looks answer `cannot_install`, the place keeps the old copy, and `status` says "can be swapped". The spec names
  this as a remaining risk until the next `cheaper` command, "which restores the set"; that restore is not built.
  (b) A session whose PATH has no `node`: the old copy loads, and nothing is said to the user or the model.
  Controls: with the guard running the new line loads.
  Fix: every look runs the guard's check itself, and restores when hooks are off. For (b) the `|| echo` of M2.
- **M4 "Never another key" (FR-027) is not kept in two setups** (probe, real program, both versions, invented logins).
  `rule_watch.js:243-247`. The details are in the report to the session that started this review, not here.
- **M5 Tokens are spent and settings are changed with nobody told** (probe, real program 2.1.346 with the pinned hook and CLI).
  `thrift.js:412-449`. An unattended `claude -p` stores `noticeAt`, although its text output shows the notice nowhere. 25 hours
  later the next one starts the automatic run: 4 model calls, 2 files swapped. The notice after a run is used up the
  same way (reading). Against FR-003.
  Fix: count a notice only in an interactive session (the hook sees `CLAUDE_CODE_ENTRYPOINT`, which is `sdk-cli` here).
- **M6 Uninstall does not stop a run** (probe). `uninstall.js:276-298`, `rule_watch.js:277-315`. `cheaper uninstall`, or
  `uninstall gateway --purge`, during a writer call exits 0. The run goes on, installs the next file, and puts the
  exclusion and the hook back. The command that could undo it is gone.
  Fix: a run ends, and an install refuses, when the run's own lock file is gone or is not its own any more.
- **M7 A copy that cannot be installed is paid for again every day** (probe). `rule_watch.js:273-275,355`,
  `rule_compact.js:482-496`, `rule_writer.js:136`. With an inconclusive self-check, or a `.DS_Store` in the places folder: 4 calls a
  day for two unchanged files, on six days in a row. A reply that is never valid costs 2 calls a day and counts as 0 tokens,
  so the day's limit never sees it. Control: 4 calls once, then none.
  Fix: run the self-check and the foreign-file check before the first call, ignore `.DS_Store`, reuse a work folder that passed
  for the same digest, and count an estimate for a call without a usage line.

### Medium

- **M8 A running install overrules the user** (probe). `rule_compact.js:931-935,969-971`, `rule_watch.js:235-237`. `off` typed
  during the self-check of a build by hand ends as a stored `on`. Entries taken out by hand during an automatic run come back.
  Fix: under the lock, refuse when the choice became `off` since the start; an automatic install that finds a removal by hand
  settles it and ends the run.
- **M9 A killed install is misread** (probe, C3). `rule_compact.js:570-606,786`. First install: the next look stores an `off` that
  nobody chose. Later install: both texts load for good. A look that reads the record in the middle of a first install would
  do the first of these too (reading). Fix: a `pending` path means unfinished, not removed; finish it, under the lock.
- **M10 An edit made in a copy is lost without a word** (probe). `rule_guard.js:280-303`, `rule_compact.js:394-406`. The copy is the
  file that a session names as its rule file, so "add this to my rules" can land there. FR-014 asks for the source's text and
  a message. Fix: keep the edited text aside, say so to the model and in `status`, and name the file to edit in the copy's
  first line.
- **M11 One slow file stops all others** (probe). `rule_watch.js:281,291-301`, `rule_writer.js:133-139`. A file whose call runs into
  the 10 minutes is first in every run: 6 looks in 11 days, no other file ever built, 0 tokens recorded. A healthy run that
  reaches its 20 minutes kills the call it is in, and stores it as the service's failure. Whether a real large file takes that
  long is `unverified`. Fix: a timeout belongs to that file (count an estimate, leave it for a day, go on with the next), and
  no file starts with less time left than a call may take.
- **M12 A requirement marked as background rests on one untested answer** (probe). `rule_work.js:24-49,188`. "Never ...", "You must
  ask ..." or a command with a limit, taken out with the label `moved`, gives no finding by the program, and the invented file
  tests the reviewer on `compacted` lines only. Fix: plant one requirement labelled `moved`; let the program put back a `moved`
  line that holds a strength word, a comparison, a flag or a code span.
- **M13 Two config folders share one consent and one uninstall** (probe). `thrift.js:428`, `rule_watch.js:107-111`,
  `uninstall.js:276-298`. The notice shown for `~/.claude` stands for a second `CLAUDE_CONFIG_DIR` as well: its settings are
  edited and its user is never told. An uninstall typed with the first leaves the set of the second, and says nothing about it.
  Fix: keep the notice per config folder and a list of folders with a set; uninstall restores them all.
- **M14 A changed file name with two dots is no longer found** (probe; new with `c770f028`). `rule_ledger.js:90,237,271`. See B13.
  Fix: take the shorter reading only where a `*` stands before it in both texts, and add the case to the test.
- **M20 A build by hand of one file is taken as a yes for all** (probe). `rule_watch.js:77,436`. `build <one file>`, also one that
  failed, opens the gate for good: two hours later all other files are built and swapped, and no notice came first (4 calls).
  `spec.md:39` allows it ("or ran a build"), FR-003 (`spec.md:96`) forbids it, and the command does not say it. A dry run
  stores nothing. Fix: decide it in the spec; without a decision a build by hand covers the files it was given, and the command
  says what will run by itself.

### Low

- **M15** The line that `off` leaves "for a day" stays and loads for ever (probe: 40 days). `rule_compact.js:686-692` runs only in
  the next `off`, restore or install. Fix: call it from the look and after a command.
- **M16** With an unreadable record `off` and uninstall refuse honestly, but only repairing the JSON by hand helps, and `status`
  does not mention it (probe). `rule_compact.js:655-659`. Fix: the same as M2.
- **M17** Small ones. Probe: `uninstall rule-compact` does not say that `off` could not be stored; a settings file with arrays on
  one line does not come back byte for byte (SC-008); a loaded source that gains an import or passes 256 KB stays in the record for
  ever and is named at every session start; a deleted one is called "full text used". Reading: `skip` cannot be undone by a
  command; a second marketplace name; the first notice does not name the tokens a run will use, the day's limit or the model.
- **M18** Documents that lag: the unticked tasks (A2), "Still to build" in `handoff.md`, "Not built here" in the model-calls
  document, the first list of limits in the work-folder document (it contradicts the section after it), two rows in
  `blind-spots.md` (A3), and the last paragraph of `spec.md` on requirements without a second reader.
- **M19** Tests: the gaps under C7. Each fix above needs one that fails first.
- **M21** Low points told where they were found: the usage limit and end date of one login in public files (C10; take these
  out first), the pruning of a work folder that is in use (B10), `+(a)` in the guard (B12), a user's file inside
  `cheaper-rules/` (C2), three odd stores in the listing and a version 2 store (C4), and what FR-008 does not name (C9).

## Dropped

Checked and not a finding. Real program: exact paths with `( ) ! + @ |` are left out as asked, and `CLAUDECODE=1` does not stop
the calls. Probe: a place left without a record leads to no build. Reading: the 25 hours of the run's lock.

## Not verified

- M5 in the interactive terminal and the desktop app. M4 with a login in the system's key store or an `apiKeyHelper`.
- What a real model finds or takes for one build: no real model answered in this review, and none has for SC-005.
- Windows and Linux. No test suite was run here.
