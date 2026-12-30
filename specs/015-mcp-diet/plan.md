# Implementation Plan: MCP diet

**Spec**: [spec.md](spec.md) | **Tasks**: [tasks.md](tasks.md) | **Stack**: Node, no dependencies, `node:test` (CLI, plugin); Python, pytest (registry).

## Approach

1. **Probe first (T001).** Server kind (`.mcp.json`, user scope, plugin, claude.ai connector, desktop app) by key (`permissions.deny`, `disabledMcpjsonServers`, `deniedMcpServers`): are tools, instructions and connection gone, and does a running session change? Use dummy servers in a scratch project with its own `CLAUDE_CONFIG_DIR`; read the init event, then stop the process. Connector and desktop kinds need the owner's signed-in app: run them there in a scratch project, or leave them `unverified`, which means report only. The proven kinds become a table in code.
2. **Shared core, `cli/src/diet_core.js`.** Move from `rule_diet.js` without changing behaviour: `resolveRoot`, `mode(id, variable)`, `transcripts`, `evidence`, the reader, resuming state, locks, `addRefusal`, `writeSettings`, `removeEntries`, `reconcile`, `byUser`. What differs is passed in: record and scan paths, the settings lists, and how an item is matched, judged and named. `rule_diet.js` keeps its exports. **The guard is 013's four test files, unchanged and green.**
3. **Gap in today's `evidence()`.** It returns texts and input strings, never the `tool_use` name. Add a separate `toolNames(rec)` and `typedText(rec)`; do not widen `evidence()`, which would change 013's verdicts.
4. **One pass for both.** The reader takes a list of diets, each with its own state file and matcher, opens a transcript if any of them still needs it, and hands each parsed record to all that do. By hand, `rules sync` and `mcp sync` read for one diet. The hook starts `rules sync` or `mcp sync` when one is due and the internal `diets sync` when both are. Due stamps are separate, so switching this on is not held back by today's rule stamp.
5. **Attachments** are parsed only for `type`, `addedNames`, the failed and sign-in lists, and the length of `addedBlocks`. Today's line filter skips them; the MCP matcher asks for them.
6. **Settings lists.** An owned list is a path: `["claudeMdExcludes"]`, `["disabledMcpjsonServers"]`, `["permissions","deny"]`. For the nested one, `permissions` itself may have been created and is removed only when empty. User entries that already cover a server (`mcp__*`, `mcp__<server>`, `mcp__<server>__*`) mean "already off" and are never recorded.
7. **Two owners of one file.** Under the write lock an adding diet reads the other's record; if that one notes `createdFile`, `createdDir` or a created key for this file, the note is copied. Removal deletes a created thing only when it is empty, so the last one out cleans up.
8. **Record** `~/.cheaper/mcp-diet.json`, 013's shape with `keep` inside each project and `applied.entries: [{name, list, value}]`. Scan state `mcp-diet-scan.json`, backups `mcp-diet-backups/`, a folder per project. The locks stay `rule-diet.lock` and `rule-diet.write.lock`: renaming them would let an older CLI write at the same time.
9. **Late check (FR-010).** After the scan, list transcripts again and read those that grew. Out of time means nothing is added this time.
10. **Hook.** `mcpDietMode`, `mcpLine` and the due check sit beside the rule ones; still exactly one `spawn(` and two `spawnSync(` in the source. A CLI without `mcp` prints usage and exits; the hook never waits for it.

## Constitution check

| Principle | How this plan meets it |
|---|---|
| I Never break the harness | Not in a request's path; the hook swallows faults; unproven kinds and unknown servers are left alone |
| II Machine first | Off costs nothing; one process, one read of each file, 013's time limit; SC-005 |
| III Honest numbers | "Estimate" and "unknown"; no saving row; the saving is stated as small where tools are deferred |
| IV Evidence | Default off, SC-006 before recommending it. **Exception, as in 013:** `on` acts on `proposed` thresholds, by the user's choice, and undoes itself |
| V User in control | Named file and keys, own entries only, `keep` and `restore` act at once |
| VI Bounded | Three stores in `stores.json`; 013's locks, limits and 90-day drop |
| VII Content stays local | FR-017 |
| VIII Test and document | Every task names both and a planted fault |
| IX Plan scored | End of [tasks.md](tasks.md) |

**Mandate pillars.** Speed: one detached pass. Reliability: FR-005, FR-008, FR-010. Convenience: nothing to set up after the switch; one word brings a server back. Consistency: same states, commands and wording as the rule diet. Redundancy: N/A, local; backups cover the edited file.

## Risks and rollback

- **A server used once a quarter is switched off.** The window is 30 days. The model is told what is off, `keep` is one command, `shadow` comes first.
- **A running session loses tools.** Only servers nobody called; FR-010 narrows it. Whether the edit also breaks that session's prompt cache is `unverified` (T001 looks).
- **Small saving.** With deferred tools it may be a few hundred tokens a server (not measured). `status` shows the figure, so the user can decide.
- **The refactor breaks the rule diet.** T002 lands alone, with no new behaviour, and can be reverted alone.
- **Undocumented attachment shape changes.** Fewer candidates, never more.
- **Shared files.** 014 also edits `features.py`, `thrift.js`, the plugin version and the fixture totals. Book them on the board; take the next free version **when landing**.
- **Rollback:** `cheaper mcp restore`, switch off; or revert T003 to T007, bump the plugin, reinstall.
