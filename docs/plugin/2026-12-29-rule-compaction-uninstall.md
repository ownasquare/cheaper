# Rule compaction: uninstall and purge (spec 014 T006, FR-018, SC-008)

## What
`cli/src/uninstall.js` has a `rule-compact` component, and `--purge` checks rule compaction before it deletes `~/.cheaper`.

- The originals are restored first, through the restore of `cli/src/rule_compact.js`: original text into the places,
  recorded settings entries removed, read back, then places, guard and record removed.
- The one-day line for open sessions, and what a stopped install left, go at once. The row says to restart open sessions.
- If the settings file cannot be edited, the places, guard and record stay, the row is red, and a purge stops with the
  fix (`cheaper rules compact off`, then the same command again).
- A user who never used the feature gets no new file.

## Choice, folders and a failed restore
- `rule_compact.js` exports `restore()`, which stores no choice. A plain uninstall or purge uses it.
- `uninstall rule-compact` alone (the command stays) uses `off()` and stores "off", so the watch does not build again.
- `~/.cheaper/rule-compact/` (run list, stamps, work folders) is removed with the component, as `stores.json` says.
  Backups stay.
- If the restore fails, the `cli` row is red and not removed, because `cheaper rules compact off` is the way back.
  The other rows run as before.

## Tests
`cli/test/rule_compact_uninstall.test.js` (temporary home, invented rules, stand-in `claude`, login entry stubbed).
Planted fault: remove the check before the purge, and "an unparsable settings file stops the purge" must fail.
Neighbours: `cli/test/uninstall_residue.test.js`, `cli/test/rule_diet_uninstall.test.js`.

## Proof (2026-12-29, heavy-run)
- Source commit `480a3181`: 16/16 in the three files above (run `20261229T151144-64563`).
- Planted fault (check before the purge removed): 2 of 6 red, "uninstall gateway --purge leaves no entry, key, hook or
  file" and "an unparsable settings file stops the purge". With `uninstall.js` from before the change: 6 of 6 red.
- Other callers of the uninstaller (`account-uninstall`, `autostart`, `install`, `link`, `mcp_diet_uninstall`,
  `peek_no_prompt_on_disk`, `stores`, `tool_diet`): 211/211 (run `20261229T151701-9736`).
- After T013 (`a0306821`): the new file 6/6 again (run `20261229T153555-95567`).

## Affects
New key `rule-compact` in `COMPONENTS`; the programmatic `uninstall()` (desktop app) returns one more row.

## Open
- A run going on during a plain uninstall can write its folder again; the scoped uninstall stops it through "off".

Tests of these: `cli/test/rule_compact_ends.test.js`.
- `uninstall rule-compact` by a user who never used the feature also stores "off" (an explicit removal), so it does
  write `features.json`, unlike a plain uninstall.
- Proof: the 11 tests of `rule_compact_ends.test.js` were all red with the three sources as before the change (run
  `20261229T160440-77460`) and are in the 526/526 run at `4a26ba17` (`20261229T161415-42994`).


## A feature store that cannot be used (2026-12-30)

`off()` answers `ok` for the restore alone and names a choice it could not keep in `unstored`. The command
`cheaper rules compact off` reports that as a failure, as before. `uninstall rule-compact` now reports the restore and
removes the one-day line and the run folder: such a store reads as off (FR-001), so nothing is built from it.
Both messages (`NOT stored as off: ...`, and the command's failure) are held by `cli/test/rule_compact_open.test.js` (M19).

## A set without its record, hooks off, a second config folder (max review M2, M3, M13, M16, 2026-12-30)

Before: with `cheaper-rules/` deleted, `off` answered ok and every uninstall removed "leftover files" while the
originals stayed excluded. Now:

- `rule_compact.js` writes `~/.cheaper/rule-compact-sets/<digest of the folder>.json` with each set (stores.json row
  `rule_compact_sets`). `recover()` makes a lost record again from it, inside every restore.
- Without the list the command fails and names the settings file and its entries. It does not guess which are Cheaper's.
- The hook entry is `node "<guard>" || echo "..."`. Entries are recognised by the part before ` || `, so an entry of an
  earlier version is still Cheaper's, and a look rewrites it.
- `upkeep()`, run by every look with a set: restores when the user's or managed settings switch hooks off, else
  refreshes `guard.js` and runs its check.
- `uninstall` goes through every config folder in the list.

Tests: `rule_compact_install.test.js`, `rule_compact_uninstall.test.js`, `rule_watch.test.js`.

The line `off` leaves for a day now goes at the next look or `cheaper` command after that day (max review M15); test in
`rule_watch.test.js`.

`uninstall rule-compact` removes only what Cheaper writes in `<config>/cheaper-rules/`; a file of the user's own keeps
the folder (max review M21). Test: `rule_compact_uninstall.test.js`.

## Two windows beside an install by hand (Fable review F8, 2026-12-30)

- An uninstall that had asked for the lock just before an `install <work folder>` took it could remove the record while
  the install wrote the settings. The uninstall now removes the install's mark (`.installing-<pid>`) before it asks. An
  install checks the mark first thing under the lock: it either holds the lock already, and the uninstall says "try
  again", or finds no mark and writes nothing.
- An `off` typed during an install by hand lost when an `off` was already stored, because the install takes a stored `off`
  back. The install now notes the store file as it starts and compares it under the lock. Every write makes a new file, so
  an `off` written meanwhile wins and the command says to run it again. The store does not say which switch was written:
  another switch changed in those seconds, with rule compaction off, stops the install too.
- Source: `uninstall.js`, `checkedInstall()` in `rule_compact.js`. Tests: `rule_compact_ends.test.js`, "takes the mark of an
  install by hand away"; `rule_compact_install.test.js`, "typed during an install by hand wins". Two faults in `mutations.js`.
