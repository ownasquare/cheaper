# Spec 013 rule diet: step 2 code review checklist

- Model: Claude Opus 5.6 (`claude-opus-5-6`), high effort
- Reviewed commit: `337c89ea`
- Scope: landed code as it stands. Review only; no source or test changed. No test suite was run.
- Out of scope: `cli/src/rule_compact.js`, `cli/src/rule_ledger.js` (spec 014).
- "Reproduced" means a small node script ran the landed modules against a fake home. "Read" means from the code only.
- F1 to F8 and F10 to F11 sit in `diet_core.js`, so the MCP diet (spec 015) shares that code; not reproduced for it.

- Not mutation-tested: "no test would fail" is from reading the tests. F2a's git failure was injected; F8 was interleaved
  inside one process.

## Findings

Order of importance: F2, F3, F5, F6, F4, F1, F7, F8, F9, F13, F14, F10, F11, F12.

Regression check against the module before the move (`3719f6a3:cli/src/rule_diet.js`, read in full): F1 to F10 were already
there. F13 is the one behaviour I found that the move changed for the worse.

### F1 Medium: a restore or uninstall during the first scan is undone (reproduced, also with `cheaper uninstall rule-diet`)
Applies only to the first sync ever on a machine (any finished sync, `shadow` included, creates the record), with the switch
already `on` and a history small enough to be read in full in that run.
`diet_core.js:446`. With no record file yet, `byUser` returns ok before it raises `epoch`. The scan then commits.
State: switch `on`, first sync running (120 s automatic, up to 30 min by hand), user runs `cheaper rules restore` or
`cheaper uninstall`. Restore says ok, the sync writes the exclusions, and after an uninstall no CLI is left to undo them.
Breaks FR-015. The existing race test syncs once first, so a record exists and it cannot see this.
Fix: `scanAndWrite` saves the record under the write lock before it scans. Test: first-ever sync with
`beforeWrite: restore` gives `skipped: 'changed'` and no settings file.

### F2 High: history that cannot be listed counts as read, so a used rule is excluded (reproduced, three ways)
Breaks FR-007 ("an unread part of the history never makes a candidate"). `pruneFiles` also deletes the saved sign.
- a. `diet_core.js:94-102`: `git worktree list` fails or passes 5 s, `[]` is returned, and a rule used only in a worktree
  turns from `used` to `candidate` and is excluded. The git failure was injected, not provoked with a slow disk.
- b. `diet_core.js:115-122`: a transcript folder that cannot be read (`EACCES`) gives `[]`; same result.
- c. `diet_core.js:108-110`: a worktree removed with `git worktree remove` is no longer listed. Unless its path matches the
  `-worktrees-` pattern or starts with the root's path, up to 30 days of its evidence disappears.
Fix: an `incomplete` mark on the list (any error but `ENOENT`, any git failure in a repository); then no candidate and no
pruning. For c, keep digests of worktree folder names seen earlier. `rule_compact.js:45` iterates `core.transcripts()`, so
it must stay an array.
Tests: one per case; the rule stays `used` or `still reading` and the file is unchanged.

### F3 High: a project that is away loses its record but keeps its exclusions (reproduced)
`diet_core.js:306-334`. A missing file is treated as "nothing left to remove". State: the project is on an unmounted
volume, or its folder was renamed, and any restore, `off` sync or uninstall runs. It reports `restored`; when the folder is
back the entries are still in it, later syncs take them for the user's own, and `--purge` is allowed.
Fix: if the project root itself is missing, keep the record, report "away", and name the file. The spec's "deleted project:
its record is dropped" then needs an age limit (for example the 90 days) and a purge rule. Test: rename the root, restore,
rename back, restore; the entries are gone.

### F4 Medium: settings are written before the record, so an interrupted run orphans the entries (reproduced)
`rule_diet.js:411-416`, `diet_core.js:406-409`. If the process dies or the record write fails between the two, the entries
are in the settings with no record. Restore says nothing to do, and later syncs treat them as the user's own.
Fix: save the intended entries first, marked pending, and confirm after. Test: fail the rename onto `rule-diet.json`, then
restore; the file is as before.

### F5 Medium: one project that cannot be written blocks the restore of all others (reproduced)
`diet_core.js:424-434`. `removeEntries` throws on `EACCES`, `EROFS` or `ENOSPC`; the loop has no catch. The first project's
`.claude` at mode 555 makes `restore` throw, and the second project keeps its exclusions. The `off` sync has the same path,
so it fails again at every start. FR-014 asks for "keeps its record and is reported".
Fix: catch per project and return `left` with the reason. Test: two projects, the first read-only.

### F6 Medium: an unreadable record is treated as absent, overwritten, and does not stop a purge (reproduced)
`diet_core.js:419`; `tool_diet.js:85` returns `exists: false, ok: false` for `EACCES`, but `recordBroken` needs
`exists`. State: `rule-diet.json` cannot be read (for example written by a `sudo` run). `recordCount` is 0, so the purge
check passes, and the next sync renames an empty record over the only list. The doc promises the opposite.
Fix: `recordBroken = !r.ok` (a missing file is `ok: true`). Test: the "record that cannot be read" case with mode 000.

### F7 Medium: one unreadable transcript stops every scan (reproduced)
`diet_core.js:160-161, 187`. `readLines` returns false both for "out of time" and "cannot read", and `scan` breaks on
either. A newest transcript with mode 000 left the history at 0% read in both of two runs. Safe (no candidate), but the
feature never works there. Fix: tell the two apart and go on to the next file; that file stays uncovered. Test: an
unreadable newest file and a sign in an older one gives `used`.

### F8 Medium: two processes can hold one lock (reproduced by interleaving in one process)
`diet_core.js:199-216`. (a) Two processes find the same stale lock; the second deletes the first one's new lock.
(b) `release` deletes the file whoever owns it, so a holder that outlived 60 s (machine asleep) frees the next holder's
lock. Two writers can lose a record update, which ends as in F4.
Fix: a token per holder; release only one's own; take over by renaming the stale file and checking what was renamed. Tests:
both interleavings. Only a stale age is tested today, not a dead pid.

### F9 Medium, needs a decision: `restore` lasts until the next sync (reproduced)
With the switch still `on`, the next daily sync adds everything again. The command prints "new sessions load them" and
neither it nor the doc says to turn the switch off. `cheaper uninstall rule-diet` alone behaves the same way.
Fix: say it in the output and doc, or hold a restored project until `sync` is run by hand.

### F10 Low: scan state is never dropped per project (reproduced)
`rule_diet.js:413-415` drops old projects from the record only. `rule-diet-scan.json` keeps the root folder and its
transcript digests for good, against FR-020. Test: two projects 120 days apart leave one root.

### F13 Low, regression from the move: a held rule is matched by name, not path (reproduced)
`diet_core.js:378-379`. The old code compared the rule's path (old lines 584-585). State: the rules folder has a new path
(another `CLAUDE_CONFIG_DIR`, a moved config folder) with the same rule. Its new path is never added, so the rule loads,
while `status` counts it as excluded and the session line says it is not loaded.
Fix: heal an entry whose value differs from the rule's current path. Test: sync, then sync with a second config folder; the
file holds the live path. Check the effect on the MCP diet before changing the shared line.

### F14 Low: in `shadow`, a restore that cannot finish starts a full scan at every session start (reproduced)
`thrift.js:231-235`, `diet_core.js:469-486`. With exclusions on record and a settings file that is not valid JSON, the daily
stamp is ignored, and each run goes on to the scan (up to 120 s) after the failed restore. Three starts gave three scans.
FR-013 lifts the daily limit for the restore, not for the scan. Fix: ignore the stamp for the restore only. Test: three
starts give one scan.

### F11 Low: smaller defects
- `stores.json:34` gives the backups a 7-day limit, but in `cli/src` and `cli/bin` my search found no importer of
  `stores.js`, whose `prune` applies it; only its test does. The desktop repository was not checked. The cap of 20 works.
- `diet_core.js:277-280`: a one-line settings file comes back from a restore spread over several lines (reproduced).
  SC-002's four fixtures do not include one.
- `diet_core.js:110`: a folder of another project counts toward the 10 sessions when its name holds `-worktrees-` and this
  project's base name. The plan chose this; a short name such as `web` makes it likely (read).
- `cheaper uninstall cli` or `plugin` alone leaves the exclusions with nothing to heal or restore them (read; needs a
  decision).
- `diet_core.js:284-288`: a failed rename leaves `settings.local.json.cheaper-tmp-<pid>` in the project's `.claude`; git
  may not ignore it (reproduced).
- `diet_core.js:325`: a file Cheaper created is deleted without the last-moment comparison `writeSettings` makes (read).
- `tool_diet.js:133-139`: all projects share one backup name (`settings.local.json.<time>`) and one cap of 20, so backups
  do not say whose they are. Editing 24 projects left backups of 20 (reproduced).
- `rule_diet.js:327`: `keep` accepts a name that matches no rule and prints that it is kept; the exclusion stays
  (reproduced).
- `thrift.js:227-240`: the daily stamp is written before the start. A sync that ends `busy`, because another project is
  being scanned, costs that project its day (read).
- `thrift.js:743-753`: one dangling link without `.md` in a rules folder stops the listing, so the memory notice is too low
  (reproduced: 2 rules counted, then 0). Fix: catch per entry.
- `rule_diet.js:282`: `GLOB` leaves out parentheses. Whether Claude Code's matcher treats `name (1).md` as a pattern is
  `unverified`; if it does, the exclusion is written but has no effect.
- The rule diet does not list transcripts again after the scan, as the MCP diet does (`relist`), so a sign written during
  the scan is missed until the next day (read).

### F12 Test gaps (read; all four 013 files and `diet_core.test.js` read in full)
No 013 test would fail if these were removed:
- FR-006 `git worktree list` and the removed-external-worktree pattern; only `--claude-worktrees-` is covered.
- FR-015 re-reading the switch before the write; only `epoch` is covered.
- FR-010 the backup, and the comparison just before the rename.
- FR-011 "the root is not the user's" and "git could not be asked". T002 asks for one test per condition.
- FR-017 the 120 s and 30 min limits; every test injects `limitMs`. FR-020 the 90-day drop.

## Documents

- [x] D1 `spec.md`: "deleted project: its record is dropped" conflicts with F3.
- [x] D2 `plan.md`: step 9 accepts only the last-instant write by Claude Code, not F4 or F8.
- [x] D3 `tasks.md`: T001 to T005 unticked by choice; see F12 for tests they ask for.

## Code

- [x] C1 `rule_diet.js`: F4, F9, F10, F11
- [x] C2 `diet_core.js`: F1 to F8, F11, F13. Compared with the module before the move; F13 is the difference that matters.
- [x] C3 `thrift.js`: F11, F14. One spawn, detached, only at `startup`; a fault in the diet code cannot cost the policy text.
  `hooks.json` was not touched for 013.
- [x] C4 `uninstall.js`: order and refusals are right; it inherits F1, F3, F5, F6.
- [x] C5 `cheaper.js`: the `rules` help and dispatch lines only; no finding.
- [x] C6 `features.py` (row, `CLIENT_SIDE`, `_state_of`): no finding; `test_rule_diet_feature.py` read in full and covers it.
  `stores.json`: the backups row, F11.

## Tests

- [x] T1 `rule_diet.test.js`: F12
- [x] T2 `rule_diet_apply.test.js`: F1, F12
- [x] T3 `rule_diet_hook.test.js`: no finding
- [x] T4 `rule_diet_uninstall.test.js`: F6
- [x] T5 `diet_core.test.js`: F8, F12

## Hazards

- [x] H1 Settings edits: F1, F3, F4. The user's own entries, order, indent and mode are kept. A one-line file comes back
  from a restore reformatted over several lines (reproduced); SC-002's four fixtures do not include one.
- [x] H2 Locks: F8
- [x] H3 Atomic writes and symlinks: writes are atomic and symlinks refused; F11
- [x] H4 Malformed JSON: settings and record are refused; F6 for unreadable
- [x] H5 Paths and worktrees: hook and CLI copies of `resolveRoot` match; F2
- [x] H6 History reading: F2, F7
- [x] H7 Hook latency and spawn count: one spawn per start; F14; timing not measured here
- [x] H8 Purge and uninstall: F1, F3, F5, F6
- [x] H9 FR and SC: FR-007, FR-014, FR-015 and FR-020 are only partly met (F1, F2, F5, F10); tests in F12

## Not verified

SC-001, SC-005 and SC-006 (live or timed). The other gateway tests T005 names. Whether typed text
queued during a turn is stored as a `user` record.
