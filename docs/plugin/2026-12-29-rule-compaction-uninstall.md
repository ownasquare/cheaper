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

## Proof (2026-12-29, heavy-run on fmp-2022-1)
- Source commit `480a3181`: 16/16 in the three files above (run `20261229T151144-64563`).
- Planted fault (check before the purge removed): 2 of 6 red, "uninstall gateway --purge leaves no entry, key, hook or
  file" and "an unparsable settings file stops the purge". With `uninstall.js` from before the change: 6 of 6 red.
- Other callers of the uninstaller (`account-uninstall`, `autostart`, `install`, `link`, `mcp_diet_uninstall`,
  `peek_no_prompt_on_disk`, `stores`, `tool_diet`): 211/211 (run `20261229T151701-9736`).
- After T013 (`a0306821`): the new file 6/6 again (run `20261229T153555-95567`).

## Affects
New key `rule-compact` in `COMPONENTS`; the programmatic `uninstall()` (desktop app) returns one more row.

## Open
- The spec does not say whether a scoped `uninstall rule-compact` should also switch the feature off. It does not, so
  the watch (T013) may offer to build again while the CLI is still installed.
- A plain uninstall leaves `~/.cheaper/rule-compact/` (run and watch state, work folders), although `stores.json` lists
  them as removed on uninstall. `--purge` removes them.
