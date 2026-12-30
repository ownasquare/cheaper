# Feature Specification: 015 MCP diet

**Who:** people whose Claude Code sessions load MCP servers that a project never calls. Owner request, 2026-12-29. Built by the mcp-diet thread; reviewed by someone else (review chain, step 2).
**What:** a switch, `mcp_diet`, that finds which MCP servers a project's own history never calls or names, reports them (`shadow`) and, once the user chooses `on`, leaves them out of that project.
**Why:** owner: "can't we disable MCP tools by default to save on tokens and have that feature be auto-enabled?", then "yes, add the MCP server trimming assuming its not already a feature". Same intent as [013](../013-rule-diet/spec.md): history first, a switch, per project, reversible.
**When:** checked at most once a day per project, started at session start. **Where:** CLI, plugin hook and feature registry of this repository ([plan.md](plan.md)). Claude Code on macOS and Linux.
**How:** entries in the project's untracked `.claude/settings.local.json`, through 013's scan, record, lock and restore code, shared and not copied.

## Current state (checked 2026-12-29, `3719f6a3`)

- `cheaper tools` switches a fixed list of 3 heavy servers by hand, to save memory. `unusedNotice` in `thrift.js` only prints a notice. Nothing trims by history.
- Measured with Claude Code 2.1.346, `claude -p`, the init event of new sessions, one dummy server in `.mcp.json`: `permissions.deny: ["mcp__<server>"]` took its tool off the list, but the server still connected. `disabledMcpjsonServers: ["<server>"]` removed the tool and the server was not started.
- `unverified`: whether deny also drops the server's instructions; plugin, user-scope, claude.ai connector and desktop-app servers. T001 settles these before anything is written for them.
- Docs: MCP tools are deferred by default, so "only tool names and server instructions load at session start". Instructions are cut at 4,096 characters. Some tools load upfront (`alwaysLoad`, tool search off, older models). **So the honest saving is names, instructions and tools that are not deferred, not whole tool definitions.**
- Docs: `permissions` edits are reloaded by **running** sessions; a deny at any level beats every allow; lists merge across files. No automatic re-enable is documented. The per-project `/mcp` switch lives in `~/.claude.json`, which Cheaper never edits.
- In 25 recent transcripts of one busy project every session had attachment records naming the servers it loaded (`deferred_tools_delta`, `mcp_instructions_delta`; undocumented). In 25 of 54 cases a called server was not in the deferred list, so that list alone is not a full inventory.

## User stories

### US1 (P1) See which servers this project does not use
**Given** the switch is `shadow` and the history is fully read, **When** the user runs `cheaper mcp status`, **Then** each known server has a verdict with its reason and an estimated size or "unknown", and no settings file has changed.

### US2 (P1) Leave them out
**Given** the switch is `on` and server `parcel-tracker` is a candidate, **When** a sync finishes and a new session starts in that project or a worktree of it, **Then** its tools are not listed, one line tells the model it is off and how to get it back, and other projects still have it.

### US3 (P1) Get a server back
**Given** `parcel-tracker` is off, **When** the user or the model runs `cheaper mcp keep parcel-tracker`, **Then** Cheaper's entry is removed at once; **When** the user only types its name in a prompt, **Then** the next sync removes it.

### US4 (P1) Undo everything
**Given** both diets hold entries in two projects, **When** the user runs `cheaper mcp restore`, turns the switch to `off` or `shadow`, or uninstalls, **Then** only the MCP diet's entries go (uninstall: both diets'), and the user's own entries stay.

## Requirements

**Switch**
- **FR-001** Feature `mcp_diet`, "MCP diet", states `off`, `shadow`, `on`, default `off`, variable `CHEAPER_MCP_DIET`; order, kill switch, `CLIENT_SIDE` and "in no profile" as 013 FR-001 and FR-002. Its text says that `on` edits a Claude Code settings file and that the model then cannot call those servers.

**Servers and evidence**
- **FR-002** Known servers are the names in the project's `.mcp.json`, in `~/.claude.json` (read only, names only), and in the two attachment records of FR-004. Each maps to its tool prefix (`mcp__<name>__`, plugin `mcp__plugin_<plugin>_<server>__`, other characters become `_`). A tool name is matched to the longest known prefix, never split by a pattern.
- **FR-003** Signs of use: a `tool_use` whose **name** has the prefix (main session or subagent); the prefix or the exact server name as a whole string value inside a `tool_use` input (tool search, resource reads); the server's name typed by the user as a whole word, any case, with `-`, `_` and space equal. The record rules are 013 FR-005. Assistant prose is not a sign, or repeating FR-013's line would switch everything back on.
- **FR-004** Attachments and tool results are never signs of use. `addedNames` in `deferred_tools_delta` and `mcp_instructions_delta` only show that a session **had** the server.
- **FR-005** History, worktrees and resuming as 013 FR-006 and FR-007. A candidate needs all of: no sign of use; every in-window transcript read; at least 10 counted sessions over at least 7 days that had the server. For a server of the project or user file that never appears in those records, sessions count from the day Cheaper first saw it. The numbers are `proposed`.
- **FR-006** Never a candidate, with the reason shown: **protected** (the desktop app's session-control servers, prefix `ccd_`; Cheaper's own; a prefix that is an opaque id; one whose kind has no way of switching off proven by T001; any server that matches no known definition: a config entry, an enabled plugin, or the short list in code of desktop-app servers T001 has proven); **named in your settings** (its prefix in any `allow` or `ask` rule, hook matcher, `CLAUDE.md`, agent, skill or command file of the user or project); **kept**; **not connected** (failed or waiting for sign-in); **already off** by the user.

**Acting**
- **FR-007** One entry per server, in the main checkout's `.claude/settings.local.json`: `disabledMcpjsonServers` for a server defined only in `.mcp.json`; `permissions.deny: "mcp__<server>"` for every other kind T001 has proven, and for a name defined in more than one place. An unproven kind is only reported. Never `~/.claude.json`, the user or shared settings, or `enabledPlugins`.
- **FR-008** Refusals, backup, atomic write, ownership and user-deleted entries as 013 FR-010 to FR-012. Also refused: `permissions` that is not an object, or either list not being an array.
- **FR-009** An entry is removed when a sign of use appears, the server is kept, protected or named in settings, or its definition is gone. While a server is off it cannot show a call, so **silence never brings it back**: only a typed mention, `keep`, or a line in the user's settings does. `status` and the doc say so.
- **FR-010** Because running sessions reload the file, transcripts that changed during the scan are read again right before an entry is added, and any sign of use cancels it. A running session that never used the server may still lose it; the switch text says so.
- **FR-011** Both diets share 013's write lock and scan lock. Each records and removes only its own entries. If one diet created the file, folder or a key, the other takes over that note when it adds to it, so the last to leave removes what is empty. `cheaper tools on|off` takes the same write lock.
- **FR-012** `off` and `shadow` restore all recorded projects at the next sync; `restore` does it at once. Uninstall restores first; while a record is left or cannot be read, `--purge` is refused and uninstall keeps the `cheaper` command (013 FR-013 to FR-015).

**Surfaces**
- **FR-013** While entries apply, session start gives the model one line of at most 400 characters: `[Cheaper mcp] Off in this project, never called in its history: <names>. If the task needs one, run "cheaper mcp keep <name>" and tell the user; it may need a new session.`
- **FR-014** `cheaper mcp status [--json]`, `sync`, `restore [--forget-missing]`, `keep <name>`, `unkeep <name>`, with `--project <dir>`. `keep` holds for that project only. Sizes are characters / 3.5 of names plus instructions seen, labelled "estimate"; tools loaded upfront show as "unknown", never 0. No saving is claimed or recorded.
- **FR-015** The hook starts at most one process per session start, under 013 FR-017's limits. With both diets due it reads each transcript once for both. With `mcp_diet` off and no record, the hook behaves exactly as today.
- **FR-016** With `mcp_diet` at `shadow` or `on`, `unusedNotice` leaves its MCP half out. Its sentence that each server "adds its tool schemas to every request" is corrected.
- **FR-017** Stored: server names, verdicts, counts, sizes, digests of transcript paths, project folders. Never a server's address, command, environment, instructions text, or any prompt. The one exception is FR-008's backup, a whole private copy of the settings file before each edit.

## Edge cases

No servers: "no MCP servers seen". A prefix that begins another server's prefix (`notes`, `notes__old`): protected. Common-word names (`docs`): often typed, so kept; accepted. Renamed server: a new one. A pasted `status` listing counts as typed names and brings servers back; accepted. Windows: report only. Attachment records missing or changed: fewer sessions count, so fewer candidates, except that a project or user server no record names counts every session since it was first seen. A project folder that is renamed or moved on one volume keeps its record, also when another folder takes its old path; one that is away keeps it until `restore --forget-missing`, which names the entries.

## Success criteria (acceptance criteria)

- **SC-001** For each proven kind, the init event of the next real session lists 0 tools of the excluded server and all others unchanged; after `restore` and one more session all are back.
- **SC-002** After restore the settings file is byte-identical in 100% of fixtures: absent file, absent key, user entries, tabs, and both diets applied and restored in all 4 orders.
- **SC-003** Switch `off` and no record: 0 processes and 0 files because of this feature, and hook output equal to the version before it.
- **SC-004** A server name planted in an attachment, a tool result, a reminder and assistant prose gives 0 signs; a call, a subagent call, a tool-search input and a typed name give 1 each.
- **SC-005** With both diets on, bytes read are at most 1.05 times those of one diet on the same fixture; peak memory stays under 250 MB; session start grows by less than 20 ms (median of 10).
- **SC-006** Seven days of `shadow` on the owner's Mac: the number of candidates called afterwards is recorded; `on` is recommended only if it is 0.

## Out of scope

Other harnesses (`unverified`). Trimming single tools, skills, hooks or whole plugins. Memory savings: a denied server still starts. **Must not be touched:** `~/.claude.json`, `enabledPlugins`, the tool-diet registry, 013's verdict rules, `hooks.json`, `switches()`, the router. 014 owns rule text.

## Clarifications (from the brief and the repository, 2026-12-29)

- *The owner said "auto-enabled"; why default off?* Constitution IV: no feature is on for users without evidence from real traffic. Once `on`, it runs by itself. Turning it on by default is the owner's later choice, after SC-006.
- *Why not `deniedMcpServers`?* Allowed in any settings file per the docs, and it may also stop the server, but it is not measured. T001 tries it; adopting it needs a change to this spec.

## Definition of done

FR-001 to FR-017 built, each named test red without the change and green with it; 013's tests still pass; docs, README, CHANGELOG and stores registry written; landed on `origin/dev`; the installed copy read back; SC-001 to SC-006 each recorded with a result or `unverified`.

**Review passes run:** step 2, 2026-12-29, Opus at high effort, code at `337c89ea` ([checklist](reviews/step2-checklist.md)): 23 findings; the fixes and what was left are in [the doc](../../docs/plugin/2026-12-29-mcp-diet.md). Step 4, 2026-12-29, Opus at max effort, code at `e574c902` and its test results ([checklist](reviews/step4-checklist.md)): M1 to M3 here, and G1 to G18 in the shared core, listed in [013's checklist](../013-rule-diet/reviews/step4-checklist.md); 19 of the 21 are fixed (`840d8709`, `7ccd4dab`, `4c235c66`, `e6af37c8`). Step 5, 2026-12-30, Fable at high effort, code at `d544b8a4` ([013's checklist](../013-rule-diet/reviews/step5-checklist.md)): no source of the MCP diet changed since step 4; the three lines of the shared core that 014 T014 changed run for it too and change nothing for a record with one entry per name (read, not run). No finding here. Step 6 is open. Step 6 (Warrior Army Core) was not run: what changed since step 4 is small and steps 4 and 5 found nothing above P3 in it. The step 5 reviewer advised a narrow pass over 014 FR-016 with 013 FR-010 to FR-014; that contract belongs to both 013 and 014 and can go into 014's later passes.
