# Review chain step 2: spec 015 MCP diet, code as landed

- **Model / effort:** Opus 5.6 (`claude-opus-5-6`), high-effort code review.
- **Reviewed commit:** `337c89ea`.
- **Scope:** read and small node reproductions with a temporary home. No source or test changed, no test suite run, no
  real Claude session, the real `~/.claude` and `~/.claude.json` not read.
- `R` = reproduced with a script; `C` = read in the code only; `unverified` = not settled here.

## Findings

Rank: F1, F3, F4, F17, F2, F5, F7, F6, F8, F9, then the low ones.

- **F1 (high, R)** `diet_core.js:299-335`, `424-434`. The record is tied to the project's path, but the entries travel
  with the folder. **Renamed project:** at the new path the server reads as "already off" by the user, the session line
  never shows, and `keep` and `restore` both answer ok and change nothing. **Folder or volume away:** `restore`, `off`,
  `uninstall` and `--purge` take the missing file as restored and drop the only record; when the folder is back the
  entries stay for good. Fix: a missing project root keeps the record and is reported, not "restored"; in a project
  with no record of its own, take over a record whose root is gone and whose entries are in this file; and give a way to
  clear a project that is gone for good, or `--purge` is blocked for ever.
  Test: apply, rename the folder, sync and `keep` there, entry gone; apply, move away, restore, expect `pending: 1`.
- **F2 (medium, R)** `diet_core.js:446`. On the first scan there is no record yet, so `restore` returns without moving
  `epoch`, and the running scan then writes its entries. `uninstall` during a first `on` sync leaves servers off with the
  CLI gone. The landed race test makes a record first, so it cannot see this.
  Fix: when the record is missing but a scan holds `scanLock`, write a record with a new `epoch` (or a stop marker).
  Test: `M.sync({beforeWrite: () => M.restore(o)})` in a fresh home; expect `skipped: 'changed'` and no file.
- **F3 (high, R)** `mcp_diet.js:301-317`. A server that only a hook of type `mcp_tool` calls (`server`, `tool` fields,
  in the Claude Code hooks docs), or that an agent file lists by plain name under `mcpServers:` (in the sub-agents docs),
  is a candidate. `on` then switches it off. A `.mcp.json` server is then not started, so per the docs the hook fails;
  whether `permissions.deny` also stops a hook's call is `unverified`. Only hook matchers and the `mcp__` prefix are read; FR-006 says the same, so
  the spec needs the change too. Fix: collect `h.hooks[].server` and the string entries of agent `mcpServers`.
  Test: one case for each in "each reason a server is not a candidate".
- **F4 (medium, R)** `mcp_diet.js:442-456`, `606-610`. `cheaper mcp keep tide` for `plugin:lamp:tide`, a typing mistake,
  or an unquoted name with a space prints "is kept here; a new session loads it" and changes nothing. This is the command
  the session-start line gives the model. Fix: match the server part when it is unique; fail with the known names
  otherwise; join the words of the name. Test: short name removes the entry; unknown name exits 1.
- **F5 (medium, R)** `diet_core.js:406-409` then `mcp_diet.js:534-539`. The settings file is written before the record.
  A crash or a full disk between the two leaves entries with no record: they read as the user's, and restore and
  uninstall never remove them. Fix: save the intended entries to the record first, then write the file; reconcile
  already copes with a recorded entry that is not in the file, but it must not then mark it `declined`.
  Test: make `core.saveRecord` throw once, sync again, restore; expect the file gone.
- **F6 (medium; listing gap R, folder layout unverified)** `diet_core.js:130`. Only `subagents/*.jsonl` is listed. A
  transcript in a deeper folder (`subagents/workflows/<run>/`) is neither read nor counted as unread, so a server called
  only there is a candidate. Whether Claude Code writes there was not checked. Fix: walk the folder.
  Test: a call in a nested file gives `used`.
- **F7 (medium, C)** SC-006 cannot be measured. `mcp_diet.js:535` overwrites the verdicts; nothing keeps when a server
  became a candidate or that it was called afterwards, and `used` does not separate a call from a typed name.
  Fix: store `candidateSince` and, for a former candidate, `calledAfter` (dates and counts only), and show the count.
  Test: candidate, then a call, then sync; the count is 1 and survives the next sync.
- **F8 (medium, R)** `mcp_diet.js:296`. Symlinked skill, agent and command folders are skipped (`Dirent.isDirectory()`),
  so a server named only there is a candidate. `rule_diet.js` `ruleFiles` follows links with a loop guard; use the same.
- **F9 (medium, R)** `diet_core.js:379`. A server excluded through `.mcp.json` that is later defined in the user file
  too stays in `disabledMcpjsonServers`, which does not stop a user server. `status` and the session line say it is off.
  Fix: drop a held entry whose list or value differs from `itemFor(server)`. Test: that change of kind.
- **F10 (low, R)** `diet_core.js:199-215`. Two processes that meet one stale lock can both take it (the second removes
  the first one's new lock). `release` also removes a lock another process has since taken.
  Fix: take a stale lock by rename and check the content; release only one's own.
- **F11 (low, R)** SC-002 holds only for files already shaped like `JSON.stringify` output. A file with an inline array is
  reformatted. Contents survive. Fix: when the file still equals what Cheaper wrote, put the backup's text back; or say so.
- **F12 (low, R)** FR-017 and `DOC` line 54: `mcp-diet-backups/` holds whole copies of the settings file, its `env`
  values included (folder 0700, file 0600, FR-008 asks for them). The store test reads top-level files only, in `shadow`.
  Fix: name the exception in the spec and the doc.
- **F13 (low, R)** `mcp_diet.js:184`. Sizes add up every announcement in a transcript (three gave 22, one is 8).
  Fix: keep the largest, or a set of names. Instructions alone also show a figure when the tools' size is unknown (C).
- **F14 (low, R)** `mcp_diet.js:320-336`. The user's `deniedMcpServers` is not read (R), nor a deny pattern such as
  `mcp__parcel*` (C), so these are not "already off" and get a second entry.
- **F15 (low, C)** `thrift.js:237-239`. The day's stamp is written before the sync runs. If another project's scan holds
  the lock the sync ends as `busy`, and this project waits a day. Fix: stamp from the CLI when a run finishes, or retry.
- **F16 (low, C)** `stores.json:64` lists `rule-diet-started.json` but not `mcp-diet-started.json`.
- **F17 (medium, R)** `mcp_diet.js:438`, `uninstall.js:257-266`. `cheaper mcp restore` and a scoped
  `cheaper uninstall mcp-diet` leave the switch `on`, and the next sync (within a day, from the hook) adds every entry
  again. Both messages say the servers load again. US4 is "undo everything". The rule diet does the same.
  Fix: record "restored by the user" for the project until the switch is set again, or turn the stored switch off; at
  least say it. Test: sync, restore, sync; no entry.
- **F18 (low, R)** `cheaper tools on` creates the file, the diet joins, `tools off`, `mcp restore`: `{}` is left behind.
  `otherNotes` does not read `tool-diet.json`. FR-011 speaks of the two diets only.
- **F19 (low, R)** A name typed in a queued prompt (stored as an attachment) is not a sign. Record shape `unverified`.
- **F20 (low, R)** A settings file that does not parse gives no allow rules and no warning, so its server is a candidate.
- **F21 (low, R)** `mcp_diet.js:549-563`. FR-009 asks `status` to say that silence never brings a server back. Only the
  doc says it.
- **F22 (low, C)** `features.py:587`. FR-010 asks the switch text to say that a running session may lose the server. It
  does not.
- **F23 (low, C)** `mcp_diet.js:357-366`. When no attachment names a project or user server, all sessions since it was
  first seen count. So a changed attachment shape can give more candidates, not "fewer", as the spec's edge cases and
  the plan's risks say. Correct the text, or drop the fallback when no attachment was seen for any server.

F10 is a forced order of steps in one process, not a race seen in use.

## Files

- [x] specs/015-mcp-diet/spec.md, plan.md, tasks.md: read. F3 needs a change to FR-006.
- [x] docs/plugin/2026-12-29-mcp-diet.md: read. F1, F7 and F12 contradict lines 78, 121 and 54.
- [x] cli/src/mcp_diet.js: read in full. F3, F4, F7, F8, F13, F14.
- [x] cli/src/diet_core.js: read in full. F1, F2, F5, F6, F9, F10, F11.
- [x] cli/assets/plugin/hooks/thrift.js: diet parts, notice and session start read. F15.
- [x] cli/src/uninstall.js: read in full. Order and purge guard are right; both rest on F1 and F2.
- [x] cli/src/tool_diet.js: `on` and `off` take the shared write lock. F18.
- [x] cli/bin/cheaper.js: `mcp`, `diets` and help are right.
- [x] features.py row and `CLIENT_SIDE` are right. stores.json: F16.
- [x] cli/test/mcp_diet*.js, diet_core.test.js, test_mcp_diet_feature.py: read, not run and not mutated, so "could fail"
  below is by reading. Not opened: mcp_diet_probe.test.js, README, CHANGELOG, the plugin README.

## Defect hunts

- [x] Wrong or lost edits: writes re-check the file text and keep other keys. F5, F9, F11.
- [x] A used server judged a candidate: F3, F6, F8, F20. Longest prefix, partial scan and attachments are right.
- [x] Restore: F1, F2, F5, F18. No case found that removes a user's own different entry.
- [x] Lock races: F2, F10.
- [x] Late-check gap: the second listing is outside the write lock, and the wait for the lock can take 5 s (C). A call in
  that gap is in the transcript, so the next sync takes the entry back. A second size check inside the lock would close it.
- [x] Uninstall and purge: F1, F2. An unreadable file or record does block the purge.
- [x] Stored data: record and scan state hold names, dates, sizes and digests only. F12 for backups.
- [x] Hook process count: one `SYNC.start` at most in each session start; none when off with no record.

## Requirements

| Item | Built | Tested by a test that could fail |
|---|---|---|
| FR-001 | yes | yes |
| FR-002 | yes | prefixes yes; no test of a plugin's definition files |
| FR-003 | yes, F19 | yes |
| FR-004 | yes | yes |
| FR-005 | yes, F6 | yes, except nested transcripts |
| FR-006 | partly, F3, F8 | `ask`, agents, skills, commands and the user's CLAUDE.md have no case |
| FR-007 | yes, F9 | no plugin server is ever applied in a test |
| FR-008 | yes, F5 | yes |
| FR-009 | partly, F21 | yes, one case for each cause; not the text |
| FR-010 | partly, F22 | late check yes, text no |
| FR-011 | yes | yes, with a stub as the second diet; `tools off` waiting has no case |
| FR-012 | partly, F1, F2, F17 | the race test cannot see F2 |
| FR-013 | yes, F9 | yes |
| FR-014 | partly, F4, F13 | `keep` with a wrong name has no case |
| FR-015 | yes, F15 | yes |
| FR-016 | yes | yes (`thrift_hooks.test.js:302` for the sentence) |
| FR-017 | yes, F12 | top-level files in `shadow` only |

- [x] FR-001 to FR-017

## Success criteria

- [x] SC-001: recorded for project and user servers with a stand-in API. Plugin: see below.
- [x] SC-002: fixtures only, F11.
- [x] SC-003: hook test, and a comparison by hand in the doc.
- [x] SC-004: tested, each plant.
- [x] SC-005: one open of each file is tested. Bytes read, memory and start time are recorded by hand. The doc has one run
  over the 20 ms limit with no cause found.
- [x] SC-006: not measurable with this build, F7.

## Unverified items

- [x] **SC-001 for plugin servers.** The probe proves the deny key with `--plugin-dir`. Reproduced here: an installed,
  enabled plugin gets `mcp__plugin_lamp_tide`, and `keep` with the full name removes it. Missing: init events of an
  installed plugin before, `on` and after restore. Settle it by adding that case to the T008 live proof (throwaway home,
  plugin in `installed_plugins.json` and `enabledPlugins`, stand-in API; no cost), and add a plugin case to the apply test.
- [x] **SC-006.** Nothing exists to count it. Settle it with F7, then seven days of `shadow`, the owner's choice.
- [x] **A deny-kind server still starts.** Settled by the probe for 2.1.346: it starts and its instructions are sent, for
  project, user and plugin servers. What is open is a better key. `deniedMcpServers` stopped a user server in the probe.
  For a plugin the probe tried only the bare name (`scripts/mcp_diet_probe.js:105`); the hooks docs use
  `plugin:<plugin>:<server>`. Rerun that case with the scoped name, then change FR-007 if it holds.
