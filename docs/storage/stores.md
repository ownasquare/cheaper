# The store list

## What it is

`cli/assets/gateway/app/stores.json` names every file Cheaper writes (spec 002, `contracts/machine.md`
"Registries", `data-model.md` "Store"). `cli/src/stores.js` reads it:

- `list()` the stores; `match(file)` the store of one file; `unlisted(dir)` the files no store names;
- `sizes()` bytes and files of each store;
- `prune(id, now)` applies one store's limit.

It also lists the files later tasks of spec 002 will write: `connect.json`, `run/*`, `plans.db`, `resources.db`,
`trials.json`, `trials.db`, `scorecard.json`.

## Why

A file nobody has listed is a file nobody limits, measures or removes. The tests fail when Cheaper starts writing
one.

## Rules

- A path is relative to `cheaper` (`~/.cheaper`), `hook_state` (the plugin's data folder) or `claude_config`
  (Claude's folder). `dir/*` is everything below a folder; a `*` after part of a name stays in that folder. The
  longer path wins.
- `env` names the variable that moves a store: one ending in `_DIR` replaces the first folder, any other replaces
  the file name.
- `prune` removes only plain files of a store that is `temporary` with `clean: maintenance`, never history, never a
  link. The newest backup of each settings file always stays.
- `clean: self` means the module that writes the file keeps its own limit. All SQLite stores and the logs are such.
- In `claude_config` only what Cheaper writes is listed, never a whole folder Claude or the user writes in.

## Figures chosen here

The spec gives no figure for these, so they are choices, not measurements: price sheets 90 days, read cursors 400
days, `peek.json` 30 days, temp files 1 day, each log 10 MB (logs are rotated by `maintenance.js`; `prune` does not
touch them). Whether an older price sheet or cursor is ever read again is unverified.

## Not covered

- Files outside the three roots cannot be listed with this data model: the login entry (`~/Library/LaunchAgents`
  or systemd units), the `cheaper` launcher (`~/.local/bin`), the menu bar app, rule files of other tools
  (`~/.codex`, `~/.gemini` and so on), and a project's `.claude/settings.local.json`.
- `metrics.db` has no limit today; it is not temporary, so nothing here bounds it.
- `CHEAPER_TEMPLATE_STATE` and `export` name a file the user chooses.
- Nothing calls `prune` yet. `resources.py`, housekeeping, `doctor` and `uninstall` are later tasks.

## Tests

`cli/test/stores.test.js` runs installer, hooks and command line in an empty home.
`cli/assets/gateway/tests/test_stores_listed.py` runs the gateway there. Each plants an extra file that must be
reported.
