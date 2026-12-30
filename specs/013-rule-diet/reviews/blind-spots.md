# Blind-spot questions: rule diet and MCP diet (2026-12-30)

Each answer comes from reading `cli/src/diet_core.js`, `rule_diet.js` and `uninstall.js` at `a7b48a31`. "Read" means
no test or run of mine shows it.

| Question | Answer | Result |
|---|---|---|
| Two runs at once? | One scan lock and one write lock, shared by both diets. A `restore` or `keep` moves `epoch`, so a running scan writes nothing (G3 tests). The settings file is compared just before the rename. | No change (read) |
| Off switch, or `CHEAPER_LAYERS_DISABLE`? | `mode` returns `off`; every sync then takes back every recorded entry in every project. | No change (read) |
| Uninstall when a diet cannot restore? | It fails red and keeps the CLI and record (G1). | Covered by tests |
| Windows, Linux, other harnesses? | Windows only reports. Linux inode reuse is G18. The diets write Claude Code files only. | No change |
| Two Claude config folders on one project? | A sync under the second one takes back entries that name files of the first, then adds its own. The safe direction (rules load again), but the saving flaps and the file is rewritten. | Left: known limit |
| A very long project path? | If Claude Code shortens the folder name of a long path, `encode` will not match it, the history is not found and nothing becomes a candidate (safe direction). Claude Code's naming for long paths is `unverified`. | Left |
| A settings file the user made read-only? | The diet keeps the mode but still replaces the file (rename in a writable folder). | Left: the backup holds the old text; refusing to add to a read-only file would be a spec change |
| Another project's `-worktrees-` folder with the same short name? | Its sessions count toward the session minimum. | Already in the rule diet doc |
| An older CLI on a record with the T014 `copies` field? | It restores the original only and leaves the copy's exclusion. With rule compaction installed, that rule would then not load in that project at all. | Only after a CLI downgrade: state it in the T014 doc |
| What can no test catch? | A change in how Claude Code reads `claudeMdExcludes`, `permissions.deny` or its transcripts. | SC-006 and the MCP probe |

## Design for 014 T014 (not built until the mutation run has a result)

- The record keeps `names` and `paths` as they are and gains `copies: {name: place}`, so `status` and `rule_compact`'s
  `leftOut` are unchanged and old records read as before.
- The place is wanted only when compaction's manifest has a source for `rules/<name>`, and only for an entry that is
  Cheaper's (an original the user excluded is never copied into the record).
- A name may hold two items, so `core.reconcile`'s `asked` must be a set per name, and a name that lost one item loses
  both (otherwise the copy stays excluded while the original is not). The "changed path" mutation anchors on that line.
- `items`, `add` and `retain` change together; the test counts the writes to the settings file, not the end state.
- This touches `diet_core.js` too, not only the three files T014 names.
