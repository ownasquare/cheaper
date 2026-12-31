# Fable review (pass 5): spec 014, rule compaction

- **Reviewer:** Claude Fable 5.2 (`claude-fable-5-2`). Effort: the rule asks for `high`; the session cannot read its own
  effort back, so it is not confirmed here. Did not write the spec, the code or the fixes.
- **Reviewed commit:** `5b7276b7` on `origin/dev` (2026-12-30). Line numbers are those of this commit.
- **Scope:** the gap between spec, source and test results for what changed since `7f70d19f` (the fixes for the max
  review, their tests, the changed and "Open" lines of `spec.md`), and the spec sections those touch.
- **Not touched:** source, tests, `spec.md`. The only file this review writes is this one. No test suite is run here.
- **How to resume:** start at the first unticked line. Redo a ticked line only if its file changed after `5b7276b7`.
- **Findings** are numbered `F1`, `F2`, ... and ranked in the last section. `probe` means run in a temporary home,
  `reading` means read only. A point that was not probed and cannot be shown from the source is `unverified`.

## A. Cheap checks first

- [x] A1 `reviews/mutations.js`: did it change since `7f70d19f`, and does any of its 10 faults stand in a fix of M1 to M7?
  - Reading. Last changed by `cd28589f`, which is older than `7f70d19f`. All 10 faults stand in code of T001, T002, T004,
    T005 and T013 as first built. So "10 of 10 killed at `4e575657`" shows that those older lines are still held after
    the fixes. It holds no line of any fix: none of M1 to M20 has a planted fault (F9).
- [x] A2 `4e575657..5b7276b7` is documents only; no plugin file changed after the manifest commit `e0e148b0`
  - Reading, no finding. Four files, all documents; `git diff e0e148b0 5b7276b7 -- cli/assets/plugin` is empty.
- [x] A3 The tests the max review named as holding a finding (`rule_watch.test.js:104`, `:218-220`): turned round, not deleted
  - Reading. `:218-220` is turned round: a set without its record now has to start a look (`:220-221`), and no look only
    once the settings hold nothing of it. `:104` is unchanged and still right as the fix was made: a reply that is never
    valid is asked for again a day later, by design; what changed is that it counts tokens. `:104` does not ask for
    that count, and my grep for `tokens` in `rule_writer.test.js` matched only the count of a good run (twice, 210); the
    one place that asks for an estimate is the slow call at `:525`.

## B. High fixes: closes its scenario, opens no new one, its test can fail

- [x] B1 M1 `c6f778ba`: a pattern that leaves out only the copy
  - Reading. Closed for the user's and the managed file: refused before a build (`rule_compact.js:182`), taken back by the
    look (`rule_watch.js:220-229`), and named by the guard where a project or a later entry does it
    (`rule_guard.js:321-324`). The three tests can fail (`rule_compact_install.test.js:334`, `rule_watch.test.js:410`,
    `rule_guard.test.js:354`).
  - Low (F8): the guard reads `[abc]` and `!(a)` in a pattern as plain text (`rule_guard.js:254`). Whether the program
    honours them in `claudeMdExcludes` is `unverified`; if it does, such a pattern over the copy alone is M1 again with no
    line. The guard's line is cut at 600 characters and the "read this now" parts come after the list of set-aside edits
    (`rule_guard.js:360-371`), so three long paths there can push them out.
- [x] B2 M2 `caa70c89`, `7839cf71`: a loaded set without its record; the second list; the `|| echo`
  - Reading and probe. Closed: record folder deleted or record damaged, with the list: `off`, uninstall and the look
    restore. Without the list nothing is taken out, the entries are named and the command fails. Record and list are
    written in an order that a kill between them does not turn into "lost" (`rule_compact.js:726`, `:849-850`).
  - Low (F6, probe): only `manifest.json` deleted, guard still there. The hook then exits 0 and says nothing, so the
    `echo` does not speak; the place keeps the old copy, an edited source is not noticed, and the original stays left out
    until a look runs. `rule_guard.js:307`.
- [x] B3 M3 `caa70c89`: hooks switched off after an install; no `node`
  - Reading and probe. A look that runs restores (`rule_compact.js:989-990`, both `disableAllHooks` and
    `allowManagedHooksOnly`), and afterwards no call is paid for (`preflight`). The `echo` test runs the real entry.
  - Medium (F4, probe): the look that would do it is not started by a `cheaper` command for a set that was built by
    hand before a notice counted. Where the plugin's hook is stopped too, or there is no plugin, nothing restores.
- [x] B4 M4 `b21008d3`, `17a9d7bc`: what an automatic call inherits
  - Reading and probe. Closed for the variables named `ANTHROPIC_*`, `AWS_BEARER_TOKEN_*`, `CLAUDE_CODE_USE_*`, for the
    settings files' `env` keys of that kind and for `apiKeyHelper`. The tests can fail and print no value.
  - High (F1, probe and the program's documentation): the list is by name, and one documented token variable with
    another prefix is on neither list.
- [x] B5 M5 `797fb678`: a notice nobody reads; per config folder
  - Reading, no finding. Both notices sit behind the same test of the entrypoint (`thrift.js:440`), the stamp is kept per
    resolved config folder on both sides (`thrift.js:436-437`, `rule_watch.js:83-84`), and an unknown entrypoint counts
    as unattended. The hook test can fail. The hook's own per-folder reading has no test; the look's has (`:482`).
- [x] B6 M6 `797fb678`, `4e575657`: uninstall during a run
  - Reading, no finding of weight. The run asks "is the lock mine" by process id, at every poll of a call, after each
    file and under the set's lock before any write (`rule_watch.js:358-359`, `:321`, `rule_compact.js:1227`). An uninstall
    that meets a held set lock fails aloud. Nothing starts a new run after an uninstall.
  - Low (F8): an `install <work folder>` by hand has only its marker. An uninstall that passed `idle()` just before that
    install took the lock can remove record and guard while the install writes the settings. A window of milliseconds.
- [x] B7 M7 `653d3941`, `7839cf71`: a copy that cannot be installed is not paid for again
  - Reading. Closed: self-check and foreign-file check before the first call; a passed folder is used again only after
    today's program check and the digests of source and copy agree (`rule_watch.js:260-271`, `rule_compact.js:666-668`).
  - Medium (F3, probe): a new way to pay again came with the M11 part of the same commit.

## C. Other fix commits

- [x] C1 M8, M9, M13, M20 in `797fb678`: `off` during an install, a killed install, two config folders, a build by hand
  - Reading and probe. M8, M9 and M13 are closed and their tests can fail (a stopped first and later install, a removal
    by hand during a run, an `off` during the self-check, a second folder at uninstall).
  - M20 is closed only where the switch is on by default. Medium (F2, probe): where it is off by a profile or a
    variable, a build or install by hand of one file stores `on`, and that opens the gate for every other file at once.
  - Low (F8): `off` typed during an install by hand loses when an `off` was already stored before the install began
    (`rule_compact.js:1186`, `:1232`); after a stored `off` and a notice older than a day, an install by hand of one file
    removes the `off`, so all other files are then built by themselves, and the command's fixed sentence (`:1341`) reads
    as if they were not.
- [x] C2 M11 in `653d3941`: a slow file waits alone
  - Reading and probe. A call that uses its whole time is the file's (`too_slow`), counts an estimate and lets the next
    file run; the test can fail. Medium (F3, probe): a call cut by the END OF THE RUN is `stopped`, which does not
    count as the file's build of the day, so it is paid for again at the next look.
- [x] C3 M14, M15 `f9b6b80e`: whole file names; the line that `off` leaves
  - Reading, no finding. The five pairs of the test have a control each (the unchanged name gives no finding), and the
    line is swept by the look and by a command before any gate (`rule_watch.js:372`, `:444`).
- [x] C4 M12 `96b0beba`: a binding line labelled `moved`
  - Reading, no finding. The count asked of the reviewer follows the list (`rule_work.js:225`), the sixth planted line
    holds none of the program's words, and a work folder judged before the change is not used again (5 of 6).
  - Low: `should`, `may not`, `cannot`, `avoid` and a bare "No ..." are not in the program's list
    (`rule_ledger.js:112`), so such a line labelled `moved` still rests on the reviewer alone. The spec says which words.
- [x] C5 M10 `77dae893`: text written into a copy
  - Probe: the guard keeps the edited text, its line says so, `status` says so, and the place is the copy again.
  - Low (F5): the one test (`rule_guard.test.js:369`) calls `keepEdit` alone. Its name says "said, and survives a
    restore"; its body does neither. By my grep (F5) no other test names the kept folder or the guard's sentence, so
    none is seen to hold the call at `rule_guard.js:349-351`; no fault was planted there to try it.
- [x] C6 `80b69dae` (M17, M18, M19, M21) and `0fc5f643` (`status`)
  - Reading, no finding in the code. `status` now stops after 40 sessions or 256 MB without a record and says "on disk";
    FR-004 does not say so, only the plugin document does (F7).

## D. Spec lines against the code

- [x] D1 FR-003 "As built" and the table row on a build by hand
  - The entrypoint list, the per-folder notice and "a build by hand keeps no stamp" are as the code is.
  - Says more than the code: "`install` removes a stored `off` rather than storing `on`" and the table's "is no such
    choice". `keepOn()` stores `on` whenever removing the `off` does not switch the feature on (F2).
- [x] D2 FR-011 and FR-014 "As built"
  - As the code is (six planted losses; `moved_requirement`; the edit kept, named by the guard and by `status`; the
    first line). A copy installed before the change keeps its old first line until its source changes.
- [x] D3 FR-016 "As built"
  - As the code is, for the pattern forms the guard reads (F8) and for a look that runs (F4).
- [x] D4 FR-018 "As built" and the edge case "Hooks are switched off after an install"
  - The second list, the `echo`, the restore by a look and the uninstall of every folder are as the code is.
  - Says more than the code: "until the next `cheaper` command, whose look restores the set". For a set built by hand
    before a notice counted, no command starts that look (F4). `status` then prints the same promise.
  - Not said: with the record file alone gone the guard runs, so the `echo` stays silent (F6).
- [x] D5 FR-027, both "As built" paragraphs
  - Says more than the code: "an automatic call gets no key, token, address or provider variable". It gets none of
    three name families; a token variable of another family passes (F1). The plugin document names the three families
    and is right.
  - The second paragraph is true as written and leaves out the call that the run's end cuts (F3).
- [x] D6 "Open after the max review": is each "Fixed, with a test each" true, and is anything open that the list leaves out
  - Each of M1 to M16 and M20 has a test that can fail, with two limits: M10's holds one helper only (F5), and M20's
    and M4's hold the cases they name and not F2 and F1.
  - Left out of the list: F1 to F4 and F6; that the by-hand results of T009 (SC-001, SC-003) are from before the fixes
    (`tasks.md` says it); and lines that lag (F7).

## E. Test results

- [x] E1 What the CI run at `4e575657` covered, and which fix has no test in it
  - Taken from the task and `tasks.md`, not read from the CI service here: Linux (CLI suite, parity gates, gateway
    pytest, Playwright) and Windows passed at `4e575657`. The fix tests are in the CLI suite, and one in the gateway's, so they ran there.
  - No test in it for: a call cut by the end of a run (`rule_writer.js:203`; my grep for its sentence in `cli/test`
    did not match, and the same grep finds the sentence in the source); an estimate counted for a reply that is not
    JSON; the hook's per-folder notice; the order "lock first" in the uninstall; F1, F2, F4, F6.
  - No fix has a planted fault (A1), and my grep for a recorded red-first run in the four plugin documents of 014 did
    not match (control: the same grep finds "M1" there). So "each fix's test fails without its fix" rests on reading.
- [x] E2 The ticks of `5b7276b7` in `tasks.md` against their done conditions
  - T001 to T005, T008 and T013: each "Done when" is "they pass" plus a point that holds, and the note
    names what was not done: T003's own planted fault was not run, and T004's by-hand results are T009's from before the
    fixes. The ticks are honest about it. What they do not give is a real-program result for the hook entry as built
    (the `echo`), the edited-copy line or the restore by a look.

## Findings, ranked

Probes ran in temporary homes with the test helper's stand-in `claude` and invented text. No model was called and no
real config folder was read or written.

### High

- **F1 M4 is not closed for a token variable with another prefix** (probe; the program's documentation).
  `rule_writer.js:66`, `:69`, `:115-117`. `ownLoginEnv()` drops variables by three prefixes and `otherAccount()` refuses
  by two lists of names. `CLAUDE_CODE_OAUTH_TOKEN` is on none: with it in the shell that starts the look, or in the
  `env` block of the user's settings file, the automatic call keeps it and no refusal is given (probe, invented values).
  The program's page on authentication, read 2026-12-30, ranks that variable above the stored login. So a run by itself
  can spend on the account of that token, which need not be "the login the user already has". Not tried with the real
  program. Also on no list, from the same page and `unverified` here: `ANTHROPIC_PROFILE` and the federation variables
  in a settings file's `env`, and an active profile file outside the config folder.
  What was run: the two functions with invented values. What the program does with the variable is from its page.
  Fix: as the code already treats a key in the shell (`rule_writer.js:67-69`), drop the variable from the call, or
  better pass on only what a call needs (PATH, HOME, the config folder, proxy and certificate variables, locale); in a
  settings file's `env`, where it cannot be dropped, refuse; one test row each; let FR-027 name what is dropped.

### Medium

- **F2 Off by a profile or a variable, a build by hand of one file stores `on` and everything else is built with no
  notice** (probe). `rule_compact.js:1205-1215`, `rule_watch.js:79-81`. Quality profile, or `CHEAPER_RULE_COMPACT=0`, no
  notice ever shown: `build <one file>` installs it, `on` is stored, and the next look builds the other file (2 calls)
  and edits the settings. FR-003 forbids that without the first notice. `build` says "you chose on" afterwards;
  `install <work folder>` says the opposite (`:1341`). M20's test holds the default-on case only.
  Fix: do not let an `on` that `keepOn()` wrote count as chosen (mark it), or refuse the command while the switch is off
  and say how to switch it on; one test per way of being off; correct FR-003's "As built" line.
- **F3 A call cut by the end of the run is paid for again at every look** (probe, clock moved by hand).
  `rule_writer.js:203`, `rule_watch.js:307-308`, `:348`. A reviewer call that starts with less than a full call's time
  left ends as `stopped`, "the run's time was over". `stopped` is also what a switch-off gives, so it does not count as
  the file's build of the day and no wait is set. Three looks in under five hours: three writer calls for the same
  file, each counted, none finished. A file whose calls need more than the run's 20 minutes together (a writer and two
  reviewer calls of seven minutes) is then first in every run, uses the day's tokens and holds back all others, every
  day. Before the fix this end counted as the service's failure and backed off. Whether a real file takes that long is
  `unverified`; no real model answered here.
  Fix: give that end its own result, keep the work folder, and let the next look go on at the call that was not made
  (today only a folder that passed is used again, `rule_watch.js:260-271`); or let the run's time cover all calls of a
  file that was started. Counting it as the day's build alone would pay the writer again every day. A test with a
  moved clock.
- **F4 After a `cheaper` command no look is started for a set that was built by hand before a notice counted** (probe).
  `rule_watch.js:449-454`, `thrift.js:427`. Since M20's fix a build by hand opens no gate, and `afterCommand()` starts a
  look only when `allowed()`. Build one file by hand, then set `disableAllHooks`: `afterCommand('status')` is false,
  the original stays left out, and `status` says "the next look restores the originals". Control: with a notice two
  days old the command starts the look and it restores; `cheaper rules compact sync` typed by hand restores too.
  Reach: where the plugin's hook still runs, it starts the look for any installed set (`thrift.js:457`), so this is for
  machines without the plugin and for sessions whose plugin hooks are stopped. The program's page on hooks, read
  2026-12-30, says that `allowManagedHooksOnly` stops plugin hooks; for `disableAllHooks` it does not say, `unverified`.
  By reading, not probed: the same gate keeps a stopped install from being finished and a deleted source from being
  dropped, and neither the hook nor a command starts a look while the switch is off by a variable or a profile.
  Fix: while a set is installed, start the hourly look whatever `allowed()` and the switch say (the look builds nothing
  without them); in `thrift.js` likewise; one test; correct the edge case in the spec.

### Low

- **F5** M10's test holds `keepEdit()` alone (C5): my grep in `cli/test` for `set aside`, `cheaper-rules-edited`,
  `editedDir` and `do not edit` matched that one test only. Fix: one test through `guard.run()` and a restore.
- **F6** The record file alone deleted: the hook says nothing and an edited source is not noticed until a look (probe,
  B2). Fix: a guard that is run by the hook and finds no record prints the `echo`'s sentence.
- **F7** Lines that lag or say more than the code: FR-003, FR-018's edge case and FR-027 (F2, F4, F1); FR-004 (the 40
  sessions); FR-016 "Open" and FR-018a "Open" still say "not yet run" for tests the CI run has run; FR-018a's first
  row lets `cheaper-rules/` go, while a file of the user's there now stays; the model-calls document still says "or ran
  a build"; "Review passes run" names pass 2 only.
- **F8** Small, told where found: pattern forms the guard reads as text and the order of the cut line (B1); the
  by-hand install beside an uninstall (B6); `off` twice and the fixed sentence of `install` (C1).
- **F9** No planted fault stands in any fix, and no red-first run of a fix test is on record (A1, E1).

## Not verified

- F1 with the real program and a real token; the profile and federation names; a login in the system's key store.
- F3's premise, how long real calls take, and SC-005 to SC-007: no real model answered in this review either.
- Whether `disableAllHooks` also stops a plugin's hook (F4): the page read does not say.
- Where the calls run: the system's temporary folder (`rule_writer.js:192`), which other users share on Linux. Whether
  the program reads a settings file found there under `--safe-mode` was not read or tried.
- The CI results: taken as given. No test suite was run here; the six probes ran with a stand-in program.
- The hook entry's `echo`, the edited-copy line and a restore by a look in a real session; the desktop app, Cowork, Linux
  by hand.
