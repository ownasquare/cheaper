# Step 4 review: 013 rule diet (max effort)

- Reviewer: Claude Opus 5.6 (`spec-author-max`), effort max. It did not write the code or the spec.
- Reviewed commit: `e574c902` ("fix(013, 015): findings of the step 2 code review of both diets"), read at `983142bc` (origin/dev), so the later changes of spec 014 to `uninstall.js`, `rule_diet.js`, `diet_core.js` and `thrift.js` are read too, and reported instead of edited.
- Question of this pass: can the diet lose or wrongly restore a user's settings? It writes settings files and keeps undo records.
- The shared core (`diet_core.js`) and the shared parts of `uninstall.js` and `thrift.js` are reviewed here; `specs/015-mcp-diet/reviews/step4-checklist.md` holds the MCP side.
- Rule: one line per item; tick it, write findings under it, commit and push before the next.

Severity: **P1** data loss, wrong restore or a false statement to the user about it; **P2** wrong behaviour the spec forbids; **P3** small or cosmetic.
Evidence: *real* = a small script against a temporary home produced it from an ordinary file state; *forced* = the state or the moment was made by hand (an id edited in the record, a file call patched); *read* = from the code only.

## Inputs

- [x] I1 `specs/013-rule-diet/reviews/step2-checklist.md`: what was found, what was left open
  - Its F1 to F8, F10, F13 and F14 are fixed in the code. F1 (a restore during the first scan) is fixed only for the part after the transcripts are listed: G3 below.
  - F9 (the switch is still on) is said by `restore` only, not by `uninstall rule-diet`: G8.
  - F11, not said anywhere to be open: a copy left after a failed write (G9), a created file deleted without a last look (G11), one backup name and one cap of 20 for all projects (G12), a project whose sync was busy waits a day (said in the MCP doc only), a dangling link stops the memory notice (G14).
  - F12: the doc names three open test gaps. Fixes that had no test at all: takeover of a stale lock, the 90-day drop of old scan roots, `--restore-only`, a changed rule path, `pending`, `--forget-missing` itself. See T1.
- [x] I2 `docs/plugin/2026-12-29-rule-diet.md`, "Step 2 code review" and what is left open there
  - What it lists as left is true. Its line "the backup covers it" about Claude Code writing in the last instant before the rename is false: the backup holds the text from before that write, so that one edit is lost. Corrected under D2.

## Source

- [x] S1 `cli/src/diet_core.js`: reading and writing a settings file (missing, empty, invalid, symlink, mode, races)
  - Correct as read: missing, invalid, non-object and symlinked files; the check just before the rename; mode, indent and final newline; keys that are not lists. Findings G9, G10, G11, G12.
- [x] S2 `cli/src/diet_core.js`: the undo record (when it is saved, what it holds, away or renamed project, moved folder)
  - Saved before the settings file, `pending` until the write is done, never written over when broken: correct. Finding the project again is the weak part: G2, G4, G5, G6, G17, G18.
- [x] S3 `cli/src/diet_core.js`: the lock (owner, stale lock, release, two sessions at once)
  - Release and takeover check the holder. G3: the run reads `epoch` too late. *Read*, P3, left: with three processes at one stale lock, one can take a fresh lock in the instant it is put back; both then write under one lock, and each write still compares the file first.
- [x] S4 `cli/src/diet_core.js`: usage history reading (unlistable, unreadable, truncated, limits) and the candidate decision
  - Unlistable folders, unreadable files, partial reads and git failure all keep the rule or server. *Read*, P3, left: subagent transcripts deeper than four folders are not read and do not mark the history incomplete.
- [x] S5 `cli/src/rule_diet.js`: inventory, candidates, apply, restore, keep, status, off
  - G7, G10 and G13. *Read*, P3, left: no second look at transcripts that changed during the scan (the MCP diet has one), so a rule used in that minute is taken back a day later.
- [x] S6 `cli/src/uninstall.js`: rule diet on uninstall and purge, order with rule compaction (commits `480a3181`, `51452cf9`)
  - The order (both diets, then compaction, then plugin, then CLI) is right, and compaction keeps the CLI when its restore failed. The diets do not: G1. G8 and G15 are here too.
- [x] S7 `cli/assets/plugin/hooks/thrift.js`: the diet part of session start
  - G14 (dangling link). *Read*, P3: with the switch off and one project away, every session start runs one short restore for ever, because the record is rightly kept (`dietDue`); `cheaper rules restore --forget-missing` ends it.
- [x] S8 `cli/assets/gateway/app/features.py` and `stores.json`: the switch and the store entries
  - The row (off, client side, in no profile) and the store rows match the code and the spec. The 7-day limit in `stores.json` for the backups is applied by nothing; the doc says so.
- [x] S9 `cli/src` callers: how `cheaper rules` reaches the module (arguments, exit codes, output)
  - `cheaper rules` and the hidden `cheaper diets` go straight to the module; an exception prints a stack and exits 1 (G10). G6 and G7 are wrong sentences or exit codes.

## Spec sections the change touches

- [x] R1 User stories US1 to US4
  - US3 (get everything back) did not hold: G1 to G7 are ways in which entries stayed, or the user was told that they were gone. US4 failed in a folder that cannot be written (G10). US1 and US2 hold.
- [x] R2 FR-001 and FR-002 (inventory)
  - These two are the switch, not an inventory. Correct in the CLI, the hook and the registry. Under `off` and `shadow` a sync restores, but it hid what it could not restore: G7.
- [x] R3 FR-003 to FR-009 (usage and judgement)
  - The code does what they say. Left, in the doc: transcripts more than four folders below `subagents/`, and a rule used while the scan runs.
- [x] R4 FR-010 to FR-015 (applying and undoing)
  - FR-011 and FR-013 hold. FR-010: backups (G12) and a failed write (G9, G10). FR-012 did not hold for a project that moved or was cloned again (G4, G5, G17, G18) or was not opened for 90 days (G16). FR-014 did not hold: G1, G2, G5, G6, G11; its text now says that uninstall keeps the command. FR-015 did not hold while the history is listed: G3.
- [x] R5 FR-016 to FR-020 (session start, switch, rest)
  - FR-016: G6, G13. FR-017 and FR-018 hold; the 120 seconds had no test until now. FR-019: G14. FR-020 dropped every project without an exclusion after 90 days, against FR-012; its text is changed with G16.
- [x] R6 Edge cases
  - "Deleted or unmounted: kept and reported" did not hold for a link or a mount folder (G2) or a new folder at the old path (G5, G18). The text now covers moved projects.
- [x] R7 SC-001 to SC-006 and which test proves each
  - SC-002: `rule_diet_apply.test.js` ("restore leaves the settings file byte-identical") and `diet_core.test.js` (two diets, both orders). It holds for those fixtures; inline arrays, CRLF and numbers beyond 2^53 are reformatted by an edit (doc, "Left"). SC-003: `rule_diet_hook.test.js`. SC-004: `rule_diet.test.js`. SC-001, SC-005 and SC-006 were proven by hand in T006 and are **not repeated** here; step 4 changed neither the hook nor what is written for a project that stays where it is.
- [x] R8 Out of scope, clarifications, definition of done; `tasks.md` and `plan.md` where they contradict the code
  - `plan.md`: the record lacked `sigs`, `rootId`, `dirId` and `pending`; "the backup covers it" was false; backups are capped at 20 a project, the 7 days are applied by nothing. Corrected. `tasks.md`: T001 to T005 stay unticked, for the reason written there. Nothing out of scope was touched.

## Tests and documents

- [x] T1 `cli/test/diet_review.test.js`: does each test fail without its fix (rule side and core)
  - Core: yes. Its 14 tests on the source before step 2 (`337c89ea`), heavy-run on FMP: 14 red. 12 fail at their own assertion; "one project that cannot be written does not stop the others" fails through the EACCES which the old source threw; "a server now defined in the user file too moves to the deny list" through a TypeError at its assertion, because the old source had not written the list it reads. At `e574c902` there was a 15th, which only searched `uninstall.js` for a text; a test that runs the uninstall has its place.
  - Rule side: **no test held it.** The file loads only the MCP diet and the core. So these fixes of step 2 in `rule_diet.js` could have been lost unnoticed: the record saved before the settings file, no candidate while history cannot be listed, `keep` refusing an unknown name. In neither diet were tested: signs kept from history that cannot be listed or read, and "the switch is still on" after a restore. Nor were the short name of a plugin's server (`keep`) and the hook's `--restore-only`. All have a test since `789c2a48` and `be239cae` (in `diet_step4`, titles with "step 2:", and one line in `rule_diet_hook`). The source was right in each case.
  - The tests of step 4 the same way, as they were at `84db449d`: on the source before step 4 (`2622b672`) 44 of the 82 tests of both files are red, on the source before the last fix (`38119a03`) 8 of the 68 of `diet_step4`, on the final source none. Those that are green on the old source hold what was right already, or a fix of step 2; for the latter the next line is the evidence, not a run on the source before step 2.
  - One change at a time: at `27f1feb1`, heavy-run on FMP (run 20261230T093950-13363), 87 tests green on the source as it is and 88 of 88 changes noticed. The list is `specs/013-rule-diet/reviews/step4-mutations.js`. Earlier runs of shorter lists: 57 of 57 noticed at `4c235c66`, 70 of 74 at `84db449d`; the four came from three tests repaired in `f01285a0`.
  - Were held by no test: `status` counting the history of a removed worktree (both diets), the "incomplete" mark carried to a second listing in the core, and the text lines of `cheaper mcp`. Tests since `a7b48a31`; 8 of 8 changes to those lines noticed there (run 20261230T095613-72519, 93 tests green on the source as it is).
- [x] T2 The other suites of the rule diet at the reviewed commit: names and counts
  - At `e574c902`, heavy-run on FMP (macOS), 14 files: 188 tests, 188 passed, 0 skipped. Shared and rule side: `diet_core` 18, `diet_review` 15, `rule_diet` 19, `rule_diet_apply` 26, `rule_diet_hook` 12, `rule_diet_uninstall` 5, `tool_diet` 38, `tool_diet_backups` 2, `uninstall_residue` 5. The MCP side is in the other checklist. So all of G1 to G18 was found under a green suite.
- [x] T3 Affected suites run at the pushed commit: counts read from the summary
  - At `84db449d`, which holds the last change of the source (`e6af37c8`), heavy-run on FMP (macOS): 39 files, 798 tests, 797 passed, 0 skipped, 1 failed. The files: the 12 of the diets (`diet_step4` 68, `diet_review` 14, the others as in T2) and 27 that share a module, a store or a text with them. After it only tests changed (`diet_step4`, now 73, and one line of `rule_diet_hook`); the same files at `be239cae` are queued.
  - The failure is spec 014's: `rule_guard.test.js`, "the switch: one table for the two features", expects rule compaction to be off by default, and T008 (`a2453be8`) turned it on. It is the one failure of CI at `a90f06c6` too, before any fix of step 4. Reported, not changed here. While it is red, CI on `dev` skips its parity gates, gateway pytest and browser steps.
  - CI (Linux, the whole CLI suite) at `be239cae`: 2,510 tests, 2,508 passed, 1 skipped (macOS only), the same failure. Its log says that the file system there gave the number of a deleted folder to the next one, so G18 was tested with a real one.
  - CI found a fault in the first fix: from `840d8709` to `e6cfe53d` the G2 test for an empty folder was red. An empty folder at a project's path put its record aside as if another project were there, and later only a restore inside the project found it again. Nothing was lost or called restored, but a restore or uninstall run elsewhere kept refusing. In `7ccd4dab` such a folder counts as not there, and a record goes back when its own folder is back, also after another one had the path.
  - Not run: gateway pytest and the browser tests. Step 4 changes nothing under `cli/assets/`, and a search of both suites (with a control that finds the known readers of `stores.json`) shows no test that reads a file changed here.
  - Confirmed at `be239cae`, heavy-run on FMP (macOS, run 20261230T094407-29414): the same 39 files, 803 tests, 802 passed, 0 skipped, 1 failed (that spec 014 test, `rule_guard.test.js:236`; spec 014's `48a2c993` changed its expectation and it passed there).
- [x] D1 `CHANGELOG.md` entry against the code
  - Two of its sentences were not true at `e574c902`: "no longer loses its undo record" (G2, G5) and "a restore made during the first scan is no longer undone" (G3). They are now; the second review is added.
- [x] D2 `docs/plugin/2026-12-29-rule-diet.md` against the code
  - Corrected: the backup sentence, where backups are, moved projects, exit code 1, what uninstall keeps, the test list, the F12 gaps. New section "Step 4 review" with what was left and why.

## Findings and fixes

Shared by both diets unless it says otherwise. The tests are in `cli/test/diet_step4.test.js`; each name starts with the number of its finding.

| Id | Severity | Finding | Evidence | State |
|---|---|---|---|---|
| G1 | P1 | `cheaper uninstall` shows a red row when a diet could not be restored, then removes the CLI anyway. The command it tells the user to run is gone, and nothing else can remove the entries. | real | fixed, `840d8709` |
| G2 | P1 | A project path that is a link to a volume that is not mounted counts as present: `restore` says "restored" and drops the record while the entries are still in the file. `--forget-missing` also forgets a project whose parent folder only cannot be read. | real | fixed, `840d8709` and `7ccd4dab` (T3) |
| G3 | P1 | A `restore`, `keep` or uninstall made while a sync is still listing the history (git may take 5 s) is undone by that sync, on the first run and on every later one. | forced (moment) | fixed, `840d8709` |
| G4 | P1 | The record follows a folder by device and inode number alone. A folder that got a used number takes over another project's record and "restores" it, so the real entries stay for ever. A device number that changed since (another mount) makes a renamed project unfindable. The takeover also drops `keep` and `declined` choices of the project it lands on. | forced (ids) | fixed, `840d8709` |
| G5 | P1 | Rename the project and put a new clone at the old path: `restore` says "restored" and drops the record; the renamed folder keeps the entries. A sync in the new clone does the same and stores the names as deleted by the user. | real | fixed, `840d8709` and `7ccd4dab` (T3) |
| G6 | P1 | The message for a folder that is not there sends a user who renamed or moved it to `--forget-missing`, which drops the only record, and that command then prints "restored … new sessions load them". | real | fixed, `840d8709` |
| G7 | P2 | `sync` under `off` or `shadow` says "restored in 0 project(s)" with exit 0 for a project it could not restore; a busy lock is reported the same way. | real | fixed, `840d8709` |
| G8 | P2 | `uninstall rule-diet` or `mcp-diet` alone says "load again" while the switch is still `on`; the next sync takes them off again. | real | fixed, `840d8709` |
| G9 | P2 | A failed write leaves `settings.local.json.cheaper-tmp-<pid>` in the project: a whole copy of the settings, `env` values included, which the `.gitignore` line does not cover. | forced (error) | fixed, `840d8709` |
| G10 | P2 | A project folder that cannot be written makes `sync` throw (a stack trace; the second diet does not run; an empty `.claude` may stay) and `keep` throw without storing the name. | real | fixed, `840d8709` |
| G11 | P3 | A settings file a diet created is deleted when it looks empty, without the last look every other write takes, so an edit made in that instant is lost. | forced (moment) | fixed, `840d8709` |
| G12 | P2 | All projects share one backup name and one cap of 20 files, so edits in 20 other projects delete a project's only backup; two edits in one millisecond write one file. | real | fixed, `840d8709` |
| G13 | P3 | `unkeep` prints a tick for a name that was never kept, and does not take the short name that `keep` takes. | real | fixed, `840d8709` |
| G14 | P3 | One dangling link in the rules folder makes the plugin's memory notice see no rule at all. | real | fixed by the spec 014 thread in `03a9b853` (plugin 0.5.27), as that thread reports; its tests not read here |
| G15 | P3 | A session that starts between the restore and the removal of the CLI in one uninstall can start a sync that writes entries after both are gone. | read | fixed, `840d8709` |
| G16 | P3 | A project that was not opened for 90 days was dropped from the record together with the names the user had taken out by hand (and, in the MCP diet, their reason), so a later sync added those entries again. Found while fixing. | read, then a red test | fixed, `840d8709` |
| G17 | P3 | A renamed project whose settings file or `.claude` folder the user deleted before a sync ran there is not found again: the deleted entry comes back once, and the old record stays until `--forget-missing`, so a restore inside the project says "not there" and uninstall keeps the command. The record of a project folder that is empty after such a deletion stays too, as if it were a mount point. Found after the first fixes, by asking what the randomized check had been told to accept. | real | fixed, `e6af37c8` |
| G18 | P2 | Linux file systems give the number of a deleted folder to a new one, so the fix of G5 did not hold there: a project that was deleted and cloned again at its path is taken for the old one. The entries it never had count as deleted by the user, are never added again, and the old record is dropped without a word. | forced (number); CI on Linux shows that the number is used again | fixed, `e6af37c8` |
