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
    valid is asked for again a day later, by design; what changed is that it counts tokens. No test asks for that count
    on a reply that is not JSON (only on a slow call, `:525`).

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
    hand before a notice counted. With hooks off the plugin's hook does not run either, so nothing restores.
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
    restore"; its body does neither. No test fails when the call at `rule_guard.js:349-351` is taken out.
- [x] C6 `80b69dae` (M17, M18, M19, M21) and `0fc5f643` (`status`)
  - Reading, no finding in the code. `status` now stops after 40 sessions or 256 MB without a record and says "on disk";
    FR-004 does not say so, only the plugin document does (F7).

## D. Spec lines against the code

- [ ] D1 FR-003 "As built" and the table row on a build by hand
- [ ] D2 FR-011 and FR-014 "As built"
- [ ] D3 FR-016 "As built"
- [ ] D4 FR-018 "As built" and the edge case "Hooks are switched off after an install"
- [ ] D5 FR-027, both "As built" paragraphs
- [ ] D6 "Open after the max review": is each "Fixed, with a test each" true, and is anything open that the list leaves out

## E. Test results

- [ ] E1 What the CI run at `4e575657` covered, and which fix has no test in it
- [ ] E2 The ticks of `5b7276b7` in `tasks.md` against their done conditions

## Findings, ranked

(none yet)

## Not verified

(filled in at the end)
