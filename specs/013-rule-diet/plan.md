# Implementation Plan: Rule diet

**Spec**: [spec.md](spec.md) | **Tasks**: [tasks.md](tasks.md) | **Stack**: Node, no dependencies, `node:test` (CLI, plugin); Python, pytest (registry).

## Approach

1. **Module `cli/src/rule_diet.js`**, built like `tool_diet.js`. Reuse its `readJson`, `writeJsonAtomic` and `backup`: export the first two; `backup(p, ...)` already takes the folder from `p.backups`. Do **not** reuse its `projectDir` (it is the current folder) nor its behaviour of only warning about git.
2. **Project root.** `resolveRoot(cwd)`: walk up to `.git`. A folder: that is the root. A file with `gitdir: <root>/.git/worktrees/<x>`: `<root>`. Any other `.git` file (submodule): its own folder. No repository: `cwd`. File system only, so the hook can carry the same few lines; one test runs both copies on the same fixtures.
3. **Switch reader.** `mode()` in the module and `ruleDietMode()` in `thrift.js` follow FR-001. `switches()` stays boolean: `test_spend_notice_features.py` pins its exact output.
4. **Registry trap.** `features._state_of` sends any row with `shadow` to `layer_kit.layer_mode`, which answers `off` for an id that is not in `LAYERS`. A plugin-side row would therefore always read "off". Add a branch before it for `CLIENT_SIDE` rows with three states: kill switch gives off, else the value if it is in `MODES`, else off. Do not add the id to `LAYERS`.
5. **Folders of a project.** Claude Code encodes a path by turning each non-alphanumeric character into `-`. Counted: the encoded root, `<root>--claude-worktrees-*`, each path of `git worktree list --porcelain` (5 s limit), and folders holding both `-worktrees-` and `-<encoded root name>-` (removed external worktrees). Evidence only: any other name that starts with `<encoded root>-`. Transcripts: `*.jsonl` there and in `<session>/subagents/`. List only these; a full walk took minutes.
6. **Reading.** 8 MB buffers split on newlines, not `readline`. Parse only lines that hold `"type":"assistant"` or `"type":"user"`, then apply FR-005 to the parsed fields. Lower-case the text and use `includes` for every rule's signals. Test every rule in each file, not only the unseen ones, so an entry stays useful when newer files leave the window.
7. **Resuming** (`~/.cheaper/rule-diet-scan.json`, per root). `gen` counts signal changes; `rules[name] = {sig, gen}`; `files[sha256(path) first 16 hex] = {size, day, counted, gen, seen: [names]}`. An entry covers a rule if the size still matches and `file.gen >= rule.gen`. When a rule's `sig` changes, `gen` goes up and the rule takes the new number; files are read again only while some unseen rule needs them. Stop when every rule is seen or covered.
8. **Record** (`~/.cheaper/rule-diet.json`, contract between CLI and hook):

   ```json
   {"version": 1, "epoch": 3, "keep": ["name"], "firstSeen": {"name": "2026-12-29"},
    "projects": {"/abs/root": {"at": "ISO", "history": {"sessions": 0, "days": 0, "readShare": 0},
      "verdicts": {"name": "used"}, "declined": ["name"],
      "applied": {"file": "/abs/root/.claude/settings.local.json", "names": ["name"], "paths": ["/abs/rules/name.md"],
                  "sigs": {"name": "digest"}, "copies": {"name": "/abs/rules/cheaper-compact/rules/name.md"},
                  "rootId": "device:inode", "dirId": "device:inode",
                  "createdKey": true, "createdFile": false, "createdDir": false, "at": "ISO"}}}}
   ```

   `rootId` and `dirId` name the project folder and its `.claude`, so a renamed project is found again. Linux uses a number
   again for a newer folder, so the folder must also be older than `at`, the time the entries were written. If it is not,
   its file must list an entry; where creation times are not known, both numbers will do too. `pending: true` is in
   `applied` while a write is under way. When another folder is at a recorded path, the entry moves to the key
   `<path> (moved, folder <inode>)` with `was: <path>` until its own folder takes it back. `copies` (014 FR-016, T014)
   holds, for a name in `names`, the path of rule compaction's copy that was written beside the rule's own path; a
   record from before T014 has none, and a CLI from before T014 does not read it.

   A rule is old enough if its birth time, change time or `firstSeen` is 7 days back, so a tool that rewrites the rules folder does not reset it.
9. **Locks.** `rule-diet.lock` for the scan (pid and time; stale after 35 minutes or when the pid is gone). `rule-diet.write.lock` around each read-change-write of record and settings (wait up to 5 s). Restore and keep raise `epoch`; a sync whose `epoch` moved, whose switch changed or whose `~/.cheaper` is gone writes nothing. Compare the settings text again right before the rename. Claude Code writing in that last instant is an accepted, stated risk: that change is lost.
10. **Hook** (`thrift.js`, source `startup` only, no state folder means no start). Build the command as `runScorer` does (`CHEAPER_BIN`, sibling, PATH) and start `rules sync --project <root> --auto` with one `spawn(..., {detached: true, stdio: 'ignore'})` and `unref()`. Daily stamp per root digest in the plugin data folder, entries older than 7 days dropped. If the mode is not `on` and the record holds exclusions, ignore the stamp. **This widens the pinned rule that the hook starts only the scorer**: the test must now allow exactly one `spawn(` and still two `spawnSync(`; update the header comment.
11. **Line for the model** (after the policy, at every SessionStart): `[Cheaper rules] Not loaded in this project, no sign of use in its history: <names>. If the task touches one, read <rules folder>/<name>.md first.` Cut whole names to stay at 600 characters and add `and N more (cheaper rules status)`.
12. **Memory notice.** `alwaysLoadedMemory` walks rule subfolders and drops files matched by `claudeMdExcludes` from the user, shared and local files. Small matcher for `*`, `**` and literal paths.

## Constitution check

| Principle | How this plan meets it |
|---|---|
| I Never break the harness | Nothing in a request's path; the hook swallows every fault; a bad file is left as it is |
| II Machine first | Off costs nothing; one scan at a time, low priority, 120 s of reading a day; SC-006 |
| III Honest numbers | Sizes say "estimate"; no saving row |
| IV Evidence | Default off. **Exception:** `on` leaves rules out on `proposed` thresholds. The owner asked for exactly this; it needs the user's choice, deletes nothing, names what is off and undoes itself |
| V User in control | The switch text names the file it edits; one key; own entries only. `restore` works at once; see the lag below |
| VI Bounded | One process with a lock, a time limit and a pid; three stores listed in `stores.json`; backups capped at 20 a project |
| VII Content stays local | FR-020; signals and text live in memory only |
| VIII Test and document | Every task names both and a planted fault |
| IX Plan scored | See the end of [tasks.md](tasks.md) |

**Mandate pillars.** Speed: detached work, SC-006. Reliability: FR-007, FR-011, FR-015. Convenience: no setup after the switch; `keep` is one word. Consistency: the same three states and CLI shape as its siblings. Redundancy: N/A, local; backups cover the one edited file.

## Risks and rollback

- **A useful rule is left out.** Any one sign keeps a rule, protected names, `shadow` first, FR-018, self-healing.
- **Lag after switching off.** A click in the Features tab runs no Node. The next session start triggers the restore but may itself start without the rules. `cheaper rules restore` is immediate; the switch text and doc say so.
- **Heavy projects never finish in 120 s a day.** Progress is kept; `status` shows the share read and suggests one `cheaper rules sync` by hand.
- **Transcript shape or `claudeMdExcludes` behaviour changes** (both partly undocumented). No recognised evidence at all means no sessions counted, so no candidates; SC-001 is repeated at release.
- **Environment variable differs between shells**: exclusions could come and go. The doc recommends the stored switch.
- **Rollback:** `cheaper rules restore`, switch off; or revert the commits, bump the plugin, reinstall. **Other owners:** none; `features.py` and `thrift.js` are shared, so take them on the board first.
