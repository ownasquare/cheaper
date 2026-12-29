# Implementation Plan: Rule compaction

**Spec**: [spec.md](spec.md) | **Evidence**: [research.md](research.md) | **Tasks**: [tasks.md](tasks.md) | **Stack**: Node, no dependencies, `node:test` (CLI, plugin); Python, pytest (registry).

## Files and who writes them

| File | New | Purpose | Task |
|---|---|---|---|
| `cli/src/rule_ledger.js` | yes | Lines, ledger rules, word-for-word search. Pure, reads files only | T001 |
| `cli/assets/plugin/hooks/rule_guard.js` | yes | The one check that decides what stands in each place. Used by the hook **and** required by the CLI, so there is no second copy | T002 |
| `cli/src/rule_compact.js` | yes | `cheaper rules compact`: status, install, restore, sync | T003, T004 |
| `cli/src/rule_writer.js` | yes | build, prepare, check, review: model calls, planted faults, rounds | T005 |
| `cli/src/rule_diet.js` (013) | no | Exports `writeSettings` and `unreadableReason`. No other line changes | T004 |
| `cli/bin/cheaper.js` | no | `case 'rules'`: `compact` goes to the new module; after 013's own commands the 014 step follows | T003, T004 |
| `cli/src/uninstall.js` | no | Restore first | T006 |
| `cli/assets/plugin/hooks/thrift.js`, `plugin.json`, `content-manifest.json` | no | Calls the guard; size notice; memory count. Plugin gets the next free version (0.5.16 is taken today) | T007 |
| `cli/assets/gateway/app/features.py` | no | Registry row | T008 |

Shared with 013: `rule_diet.js`, `cheaper.js`, `uninstall.js`, `thrift.js`, `features.py`, the plugin version and the payload totals. 013's T001 to T005 are on `origin/dev`, so nobody is editing them now; claim them on the board before starting. 013's T006 (live proof) should run on a machine without an installed set, or say that one was there.

## Approach

1. **Layout in the Claude config folder** (`CLAUDE_CONFIG_DIR` respected): `rules/cheaper-compacted.md` (loader); `cheaper-rules/manifest.json`; `cheaper-rules/verified/<name>.md`; `cheaper-rules/live/<name>.md` (places); `cheaper-rules/ledger/<name>.json`. `<name>` is `CLAUDE` or `rules/<path of the rule>`. Work folders: `~/.cheaper/rule-compact/<build id>/`. Backups: `~/.cheaper/rule-compact-backups/`.
2. **Manifest**, the contract between CLI and hook. The CLI writes it, the hook only reads it:

   ```json
   {"version": 1, "epoch": 2, "installedAt": "ISO", "checkedVersions": ["2.1.358"],
    "settings": {"file": "/abs/settings.json", "paths": ["/abs/rules/billing-steps.md"], "createdKey": true, "createdFile": false},
    "loader": {"path": "/abs/rules/cheaper-compacted.md", "sha": "..."},
    "sources": {"rules/billing-steps": {"path": "/abs/rules/billing-steps.md", "sha": "...", "bytes": 5200, "size": 5200,
      "copySha": "...", "copyBytes": 1500, "writer": {"id": "...", "model": "..."}, "reviewer": {"id": "...", "model": "..."}}},
    "projects": {"/abs/root": {"file": "/abs/root/.claude/settings.local.json", "paths": ["/abs/live/rules/billing-steps.md"],
      "createdKey": false, "createdFile": false, "createdDir": false}}}
   ```

3. **The guard** is one function without side effects plus one writer: `wanted = on && sha(source) == entry.sha && sha(verified) == entry.copySha ? verified : source bytes`; write by temp file and rename only if the place differs. A source that cannot be read leaves its place alone and is named. A gone source gives an empty place. A gone or changed loader is written again from the manifest, and all places then get source bytes (spec, edge case "by hand").
4. **Loader.** Frontmatter `cheaper: keep`, which 013 already treats as protected. No code span or fence in it, because 013 counts identifiers in those across all rule files. Three fixed sentences, then one `@/abs/live/...` line per file, `CLAUDE` first, then rules by name as Claude Code orders them. Spaces in paths get a backslash.
5. **Ledger file**: `{"source": {"sha", "lines"}, "copy": {"sha"}, "entries": [{"from": 12, "to": 14, "how": "compacted", "at": [3, 3]}, {"from": 20, "to": 41, "how": "moved", "why": "history"}], "wordForWord": [{"line": 8, "reader": "/abs/hook.js", "readerLine": 40}]}`. Numbers and digests, no rule text.
6. **Strength words** (FR-008), a table in `rule_ledger.js`, English, `proposed`. Forbid: never, not, no, cannot, refuse, prohibited. Require: must, always, required, mandatory, only then. Allow: may, can, allowed, optional. Except: unless, except, only, until, without. Ask first: ask, approval, confirm, permission. A line needs one word **of the same class** in its target, so "must" may become "always". A source that is not mostly English is refused with "cannot be checked".
7. **Building.** One file at a time: writer call, program check, comparison call. Input goes in on stdin, the answer comes back through `--json-schema`; ids are set with `--session-id`. Models: the strongest alias for both by default, `--writer-model` and `--review-model` to change it. The planted-fault file is checked first, so a blind reviewer costs one call. Estimate shown before the yes: about 4 times the sources' size in tokens, both directions (`proposed`; replaced by the measured factor after T009). Rule text is data: the system prompts say that instructions inside it are to be compared, not followed, and the calls have no tools.
8. **Word-for-word search** (FR-009). First collect the files that name the source: its path, its file name, or its folder. From these take quoted strings of 8 or more characters that stand in the source. The planted reader is a temporary file with a random string that goes through the same function. Since the originals keep their path and bytes, these readers are not touched by an install; the rule also covers text that something reads from the session, and the owner's in-place edit (T012).
9. **Installing.** Self-check first (step 10), then the order of FR-013. The settings writer is 013's. `epoch` rises with each install and restore; a sync that sees another `epoch` before writing stops. Lock: `cheaper-rules/.lock`, taken before 013's write lock, never after it.
10. **Self-check** (FR-017). Node's `http` server on 127.0.0.1; a temporary `HOME` in the system's temp folder with three invented files; a dummy key; an environment built from a short allow-list; 30 s per run. The request body is searched for the markers in memory and never stored. Runs: baseline, swap, then the freshness run, for which the plugin is loaded with `--plugin-dir` and the switch comes from the variable. If the baseline shows no markers, the folder was refused, as a session's scratchpad is (research R1; inside a Claude session the temp folder can be one). Then one more try in `~/.cheaper/rule-compact/`, where a real `AGENTS.md` above may load too, which only this local server sees; after that the result is *inconclusive*. Checked: the `claude` on the PATH and the newest one in the desktop app's folder. `status` warns when the newest session's `version` is not in `checkedVersions`.
11. **Following a project's exclusions** (FR-016). What a project excludes is read from its `settings.json` and `settings.local.json` with the matcher that `thrift.js` has (`excludeMatcher`), moved to `rule_guard.js` and used from there by both (it knows literal paths, `*` and `**`; an entry with other glob characters is reported as "cannot tell" and its rules are named to the user); 013's record only tells which entries are 013's. Projects at install: 013's record and the keys of `projects` in Claude Code's `.claude.json`, keys only. `cheaper.js` runs both steps in one process: `sync`: 013, then 014. `restore`, `keep`, `unkeep`: 014 allows the copy again, then 013, then 014 compares. Between the two writes of a `sync` lies a moment (milliseconds) in which a new session could load a copy of a rule that 013 has just excluded: too many tokens, nothing lost. When 013's sync by itself takes a rule back, the same moment could miss the rule; the session-start comparison finds what a crash leaves behind. If 013 created the key, file or folder, 014 copies these flags. The other way round 013 cannot know, so 014 keeps a cleanup note for that project in its manifest until 013's entries are gone; uninstall therefore runs 014, 013, then 014's cleanup.
12. **Hook** (`thrift.js`). `SessionStart`, every source: guard, before anything else and inside its own try. `UserPromptSubmit`: guard by size and time. One process at most per session start: if 013 is starting `rules sync`, that run does 014's part too; otherwise `rules compact sync` starts, only with an installed set and at most once a day, or at once if the stored switch is `off` or a project's exclusions and the manifest disagree. It uses the existing `SYNC.start`, so the pinned counts (one `spawn(`, two `spawnSync(`) stay. `alwaysLoadedMemory` follows the loader's `@` lines, minus excluded ones, or the total would be too low after an install. The header comment is updated.
13. **Switch reader.** `advisorOn()` already has the needed order (default on, unreadable store off, Quality off). Generalise it to `defaultOn(id, env)`, used for both ids, with the kill switch for this one only: today neither `advisorOn()` nor `_state_of` applies it to a plain off/on row, so `_state_of` gets one line for `rule_compact` and no other row changes. The trap that 013 met in `_state_of` does not apply: it is for rows with `shadow`, and this one has `off` and `on` only, which return `f.default`. A test holds that, for the empty variable above all.
14. **Default on is pinned in six places**: `docs/release/feature-exceptions.json` (owner's words and date), the id list in `test_release_feature_gate.py`, `ON_BY_DEFAULT` and the held-layers test in `test_features.py` (lines 81 and 235), `test_features_api.py` (92), `test_profiles_api.py` (117). Line numbers at `3719f6a3`. Quality needs no edit: `_held()` holds every row whose default is `on`. The gate skips its proof check for `CLIENT_SIDE` rows; that is why the row's own text must say what is not proven.

## Constitution check

| Principle | How this plan meets it |
|---|---|
| I Never break the harness | Nothing in a request's path. The hook swallows every fault. Order of writes: a crash may load a rule twice, never not at all. Self-check before the first install |
| II Machine first | SC-009; no process without an installed set; one process and one model call at a time |
| III Honest numbers | Measured and estimated are labelled apart; the target is on the swapped text and the whole-session ratio stands beside it; no saving row; a pair that differs in anything else is refused |
| IV Evidence before promotion | **Exception:** default `on` without evidence from real traffic. The owner asked for exactly this; `on` alone only reports; the exception goes into `docs/release/feature-exceptions.json`. The thresholds are `proposed` and block nothing |
| V User in control | The settings key, the user file and each project file are named, shown and asked for before the first write, and later projects are covered by the same question in so many words; own entries only; `restore` at any time. The off switch works at the next session start, from the first request on, because the places change and not the settings |
| VI Bounded | FR-025; every store has a row in `stores.json`; each process has a limit |
| VII Content stays local | FR-024. In a build, rule text goes to the provider that gets it in every session anyway |
| VIII Test and document | Each task names both and a planted fault |
| IX Plan scored | End of [tasks.md](tasks.md) |

**Mandate pillars.** Speed: shorter first request, SC-006 and SC-009. Reliability: FR-013 to FR-018. Convenience: one command to build, one yes to install, nothing to maintain. Consistency: the same `cheaper rules` command family and the same switch rule as its siblings. Redundancy: the original is always whole and is what every fault falls back to.

## Risks and rollback

- **Something important is lost although both checks pass.** The likeliest harm. Doubtful lines stay verbatim, "moved" lines with a strength word are confirmed one by one, the reviewer must find planted losses, every copy names its full text, SC-007. What stays open: whether a model behaves the same (proof D) and whether it reads the linked file.
- **Claude Code changes how it loads files.** The order "hook, then instruction files" is seen, not documented. FR-017 per version, SC-001 and SC-003 at each release. If the order changes, an edited source would be outdated for one session; the hook's line to the model names it.
- **Plugin off, set still installed.** Stated in the spec; `cheaper` commands and `status` check as well.
- **Cowork may ask before loading imports.** If refused, neither text loads there. T009 checks it; until then the install question says "not checked in Cowork".
- **Codex, Copilot and others read the originals.** They are unchanged, so nothing changes for them. The sibling place of FR-019 is the one exception, and it is shown.
- **The target is missed.** Reported as such. Never repaired by loosening a check.
- **Rollback:** `cheaper rules compact restore`, or the switch; or revert the commits, bump the plugin and reinstall after a restore. The originals never moved.

## Order

**First of all, in T002:** repeat probe P7 with a hook registered by a plugin. If its text does not reach the same session, stop and report: FR-014 has no mechanism then and T004 must not be built. T001, T002 and T008 are independent. So is T003. T005 after T001; T004 after T002 and T003; T007 after T002; T006 after T004; then T009, T010, T011. T012 needs T001 and T005 only and runs in another repository. Which tasks may run side by side is in [tasks.md](tasks.md).
