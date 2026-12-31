# Rule compaction: the guard (014 T002)

`cli/assets/plugin/hooks/rule_guard.js`. Spec 014 FR-001, FR-002, FR-014, FR-015, FR-025; plan items 1 to 4 and 15.
Test: `cli/test/rule_guard.test.js`. Nothing installs or runs it yet: the install and its settings hook are T004,
the plugin hook is T007. Plugin 0.5.19 only ships the file; 0.5.22 adds FR-016.

## Why
An install leaves the original rule files out (`claudeMdExcludes`) and loads shorter checked copies. Without a check at
every session start, an edited original would go unnoticed. The guard is that check. It depends on a `SessionStart`
hook's file writes reaching the same session (research P7: seen in two program versions, promised by no document).

## What it reads and writes, under the Claude config folder
| Path | Use |
|---|---|
| `cheaper-rules/manifest.json` | read only; written by the CLI |
| `cheaper-rules/guard.js` | the installed copy of this file; it takes the config folder from its own place |
| `cheaper-rules/verified/<key>.md` | the checked copy of source `<key>`, for example `rules/billing-steps` or `CLAUDE` |
| `rules/cheaper-compact/<key>.md` | the place; the only thing written |

For each source: the place holds the checked copy when the switch is on and the digests of both the source and the copy
match the manifest. Otherwise it holds the source's own bytes, with each relative `@name` that names an existing file
made absolute (not inside code spans or fences). A deleted source gives an empty place; a source that cannot be read
leaves its place alone. A place is written only when it differs, through a temporary file in `cheaper-rules/` (never
`.md`). A manifest that is broken means no write; one whose `epoch` moves during a run stops the writes.

An exclusion or the hook entry removed by hand (or the settings file gone) puts the originals' text in every place.
A settings file that cannot be parsed proves nothing and changes nothing.

## What a project leaves out (FR-016)
The guard reads `claudeMdExcludes` from `.claude/settings.json` and `.claude/settings.local.json` of the project
(`CLAUDE_PROJECT_DIR`, else the working folder). An original that an entry leaves out while its place is not left out
(an exclusion by path, or a pattern that misses the copy) still loads through the copy, so the line says that these
rules do not apply in this project. A name pattern matches the copy too and says nothing. The user's own settings file
is skipped, or a session in the home folder would report Cheaper's own exclusions. `globRe` lives here and
`rule_compact.js` requires it. Unverified: a settings file above the project folder or in a worktree's main checkout,
managed settings, and brace patterns (`{a,b}`) are not read as Claude Code might read them.

A project or folder source (FR-019, `folder` in its record entry) has its place at `<folder>/.claude/<name>`, derived
from the source's path. It is written only when absent or holding Cheaper's bytes, and removed (not emptied) when the
source is gone. See [the install doc](2026-12-29-rule-compaction.md).

Output: nothing, or one line of at most 600 characters for the model: unwritable places (with the original to read),
unreadable sources, a removal by hand, rules this project leaves out, and the sources that fell back. It never throws as a hook.

`run({configDir, env})` returns `{line, fellBack, unread, unwritable}` for the CLI.

## Switch
`stateOf(id, env, default)`: kill switch `CHEAPER_LAYERS_DISABLE` (`rule_compact` only), stored choice, variable,
Quality profile (off), default. For `rule_compact`, a store that exists and cannot be used (unreadable, not UTF-8 JSON,
another version, no `overrides` object) is off whatever the variable says (FR-001); `features.py` answers the same
through `_OFF_WHEN_BROKEN`. The advisor still follows its variable there, as `advisorOn()` does. A store that is wrong
only in this switch's own entry still follows the variable. `storeDoc()` is the one test of a usable store, and the CLI
uses it before it writes a choice.
For `rule_compact` a blank variable counts as unset; for the advisor it still reads off.
`DEFAULT` is `true` since T008, the same as the registry row. T004's install still stores the choice.

## Not built here
- "By hand" (spec, edge cases) also says the rest of the set is restored and `off` is stored. That edits the user's
  settings file and is the restore of FR-018 (T004); the guard only puts the text back.
- `thrift.js` still has its own `advisorOn()`; T007 moves it to `stateOf`.

## Unverified
A real session with this file as its hook (T004 by hand, T009); an installed plugin's hook; how Claude Code reads an
`@name` with a space or a `#`; a rules folder that is a symlink to another volume (the rename would fail and the place
would be named as unwritable).

## Which exclusions it reads (2026-12-30)

The managed settings file and the project's `.claude/settings.json` and `settings.local.json`, with `{a,b}` patterns.
Known limit: a parent folder's settings and, from a linked worktree, the main checkout's are not read, because which
of them Claude Code merges was not verified. A rule left out only there loads as its copy with no line to the model:
more text than the project asked for, none lost.

## A setting that leaves out only the copy (max review M1, 2026-12-30)

Cheaper's own entry leaves the original out on purpose. A second pattern that covers the copy's path and not the
original's (for example one over `<config>/rules/` when the source is the user `CLAUDE.md`) would leave that rule out
altogether. Three places now see it:

- install refuses such a source (`refusal` of `rule_compact.js`, user and managed entries);
- the look takes an installed one back (`leaving` of `rule_watch.js`);
- the guard reads the managed, project and user settings (not Cheaper's own entries) and names the originals under
  "read these files now". This is the only one that sees a project's settings.

The guard's line reaches the model, it does not load the file. Tests: `rule_guard.test.js`,
`rule_compact_install.test.js`, `rule_watch.test.js`.

## An edit made in a copy is kept (max review M10, 2026-12-30)

A session names the copy as its rule file, so "add this to my rules" can land there. Before the guard, an install or a
restore writes over or removes a copy that holds bytes Cheaper never wrote, they are kept in
`<config>/cheaper-rules-edited/<key>.<digest>.md`, which `uninstall` does not remove. The guard tells the model which
kept file and its source and leaves the change to the user; `status` lists the folder while it holds anything. Each copy's first line says it is a copy and not
to edit it. Nothing moves the text into the source by itself. Tests: `rule_guard.test.js` (which bytes count as an
edit) and `rule_watch.test.js`, "named by the guard" (through the guard and a restore, Fable review F5).

One limit: a place last written by a guard from before this change has no `written/<key>` record, so an earlier
fallback text there is kept as if it were an edit. Nothing is lost by it.

## No record beside the guard (Fable review F6, 2026-12-30)

The hook entry ends in `|| echo`, which speaks only when the guard fails. With `manifest.json` deleted and the guard
still there, the hook ended well and said nothing, so an edited source went unnoticed until a look. Run as the hook, a
guard with no record beside it now prints the sentence of the `echo` (`notRun()`, used for both). The function `run()`
still says nothing without a record: the CLI calls it. Test: `rule_watch.test.js`, "with its record gone".

The guard's line is cut at 600 characters, so the parts that name files to read now stand before the list of set-aside
edits (Fable review F8). Test: `rule_guard.test.js`, "do not push the files to read now out".
