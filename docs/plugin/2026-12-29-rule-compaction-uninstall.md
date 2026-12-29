# Rule compaction: uninstall and purge (spec 014 T006, FR-018, SC-008)

## What
`cli/src/uninstall.js` has a `rule-compact` component, and `--purge` checks rule compaction before it deletes `~/.cheaper`.

- The originals are restored first, through the restore of `cli/src/rule_compact.js`: original text into the places,
  recorded settings entries removed, read back, then places, guard and record removed.
- The one-day line for open sessions, and what a stopped install left, go at once. The row says to restart open sessions.
- If the settings file cannot be edited, the places, guard and record stay, the row is red, and a purge stops with the
  fix (`cheaper rules compact off`, then the same command again).
- A user who never used the feature gets no new file.

## Why it is written this way
`rule_compact.js` exports the restore only inside `off()`, which also stores "off". Uninstalling is not that choice, so
`off()` gets `CHEAPER_FEATURES_FILE` pointed at a temporary file that is deleted afterwards, and the user's stored choice
stays as it was. It is called only when a manifest exists. Exporting `restore` would remove this indirection.

## Limit
A plain uninstall removes the CLI launcher even when the restore failed; the guard and the originals stay in place.

## Tests
`cli/test/rule_compact_uninstall.test.js` (temporary home, invented rules, stand-in `claude`, login entry stubbed).
Planted fault: remove the check before the purge, and "an unparsable settings file stops the purge" must fail.
Neighbours: `cli/test/uninstall_residue.test.js`, `cli/test/rule_diet_uninstall.test.js`.
