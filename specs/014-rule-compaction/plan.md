# Implementation Plan: Rule compaction

**Spec**: [spec.md](spec.md) | **Evidence**: [research.md](research.md) | **Tasks**: [tasks.md](tasks.md) | **Stack**: Node, no dependencies, `node:test` (CLI, plugin); Python, pytest (registry).

## Slices

| Slice | What the owner has afterwards | What it cannot do yet |
|---|---|---|
| **1 Measure** (T001, T005, T003, T012) | His own rules shortened, judged by meaning, lost text put back, and one pair of sessions that shows billed input before and after and whether a new thread carries on. **No model call by Cheaper, no settings file, no hook, no switch** | Nothing runs by itself; other users have only `status` and `check` |
| **2 Load** (T002, T004, T006) | A passed copy can be loaded beside an untouched original, never outdated, and taken back | Started by hand; the switch is not listed yet |
| **3 By itself** (T013, T007, T009, T011, T008) | The switch: it watches, builds, judges, loads, says what it used. Default on lands last | Project files, other harnesses |
| **4 Later** (T014, T010, T015) | 013 and 014 in one entry; folder files; Codex CLI and others, one at a time | |

Each slice can stop there without leaving anything half done. Slice 1 needs none of the loading design to be right.

## Files and who writes them

| File | New | Purpose | Task |
|---|---|---|---|
| `cli/src/rule_ledger.js` | yes | Lines, ledger rules, program checks, word-for-word search. Pure, reads files only | T001 |
| `cli/src/rule_work.js` | yes | Work folder: prepare, check, judgements, put-back. No model call | T005 |
| `cli/src/rule_compact.js` | yes | `cheaper rules compact`: status and compare (T003); install, off, self-check (T004); project files (T010) | T003, T004, T010 |
| `cli/assets/plugin/hooks/rule_guard.js` | yes | Decides what stands in each place, and reads the switch. Install copies it to `cheaper-rules/guard.js`; the CLI and `thrift.js` require it, so the rule exists once | T002, T008 (one constant) |
| `cli/src/rule_watch.js` | yes | The look, the queue, limits, waits, the list of runs | T013 |
| `cli/src/rule_writer.js` | yes | The two model calls | T013 |
| `cli/src/rule_diet.js` (013) | no | `ruleFiles` skips `cheaper-compact/`; exports `writeSettings` and `unreadableReason` (T004). Second path in its entry (T014) | T004, T014 |
| `cli/bin/cheaper.js` | no | `case 'rules'`: `compact` goes to the new module (T003); a look after a command, at most once an hour (T013) | T003, T013 |
| `cli/src/uninstall.js` | no | Restore first | T006 |
| `cli/assets/plugin/hooks/thrift.js`, `plugin.json`, `content-manifest.json` | no | Starts the look; notices; memory count. Plugin gets the next free version | T007 |
| `cli/assets/gateway/app/features.py` | no | Registry row | T008 |

Shared with 013: `rule_diet.js`, `cheaper.js`, `uninstall.js`, `thrift.js`, `features.py`, the plugin version and the payload totals. Spec 015 also adds a registry row. Claim them on the board before starting.

## Approach

1. **Layout in the Claude config folder** (`CLAUDE_CONFIG_DIR` respected): places in `rules/cheaper-compact/`, `CLAUDE.md` and `rules/<path of the rule>`; everything else in `cheaper-rules/`: `manifest.json`, `guard.js`, `verified/<name>.md`, `ledger/<name>.json`, `.lock`. Work folders: `~/.cheaper/rule-compact/<build id>/`. List of runs: `~/.cheaper/rule-compact/runs.json`. Backups: `~/.cheaper/rule-compact-backups/`.
2. **Manifest**, the contract between CLI and guard. The CLI writes it, the guard only reads it:

   ```json
   {"version": 1, "epoch": 2, "installedAt": "ISO", "checkedVersions": ["2.1.358"],
    "settings": {"file": "/abs/settings.json", "paths": ["/abs/rules/billing-steps.md"], "hook": "node \"/abs/cheaper-rules/guard.js\"", "createdKeys": ["claudeMdExcludes"], "createdFile": false},
    "sources": {"rules/billing-steps": {"path": "/abs/rules/billing-steps.md", "sha": "...", "bytes": 5200,
      "copySha": "...", "copyBytes": 1500, "putBack": 2, "writer": {"id": "...", "model": "..."}, "reviewer": {"id": "...", "model": "..."}}}}
   ```

3. **The guard** is one function without side effects plus one writer: `wanted = on && sha(source) == entry.sha && sha(verified) == entry.copySha ? verified : text of the source`. It writes to a temporary file in `cheaper-rules/` and renames, only if the place differs. "Text of the source" is its bytes, with each relative `@path` that names an existing file made absolute. A source that cannot be read leaves its place alone and is named. A gone source gives an empty place. It also compares `settings.paths` with the settings file (spec, edge case "by hand"). Output: at most one line of 600 characters for the model.
4. **Why the settings file and not the plugin.** One write adds the excludes and the hook. There is no state in which an original is left out by us and nothing checks its copy, short of the user switching hooks off (spec, remaining risk). `cli/src/install.js` already puts a hook of ours into this file in one install mode, so freshness and uninstall code for such entries exists; its own cleaning (`dewireStandaloneHook`) must leave this one alone, which a test holds.
5. **Ledger file**: `{"source": {"sha", "lines"}, "copy": {"sha"}, "entries": [{"from": 12, "to": 14, "how": "compacted", "at": [3, 3]}, {"from": 20, "to": 41, "how": "moved", "why": "history"}], "wordForWord": [{"line": 8, "reader": "/abs/hook.js", "readerLine": 40}]}`. Numbers and digests, no rule text. **Judgement file** (work folder): `{"id", "model", "copySha", "judgements": [{"from": 12, "to": 14, "verdict": "same", "quote": "..."}], "planted": [...]}`; valid only for the copy whose digest it names.
6. **Strength words** (FR-008), a table in `rule_ledger.js`, English, `proposed`. Forbid: never, not, no, none, nor, cannot, contractions with n't, refuse, prohibited, avoid. Require: must, always, required, mandatory, needs to. Advise: should, prefer, recommended. Allow: may, can, allowed, optional. Only: only, solely. Except: unless, except, without, other than. Condition: if, when, whenever, before, after, until, while, during, once. Ask first: ask, approval, confirm, permission. Comparisons, two directions: at least, minimum, over, more than, or more, `>=`; at most, maximum, under, less than, up to, below, `<=`. A line needs one word **of the same class** in its target, so "must" may become "always"; a class that its lines do not have refuses it. Too strict is cheap here: the block goes back in verbatim. A source that is not mostly English is refused with "cannot be checked".
7. **Put-back** (FR-012), pure text work in `rule_work.js`. Block: the paragraph or list that holds the entry, a list with the line that opens it, and the nearest heading if the copy does not have it above that spot. All copy lines that only this block's entries claim are removed; if another block claims one of them too, that block is put back as well. Position: after the copy lines of the block that stands before it in the source.
8. **By hand first** (slice 1). `prepare <file> [--copy <file>]` writes the numbered source, two instruction texts and the planted file. Any two sessions or people fill in copy, ledger and judgements. `check` says what is open; `check --put-back` repairs and asks for a new judgement file, since the digest has changed. An existing shortened set can be taken in with `--copy`; its ledger has to be written then.
9. **The model calls** (slice 3). One file at a time: writer call, program check, put-back, reviewer call, put-back, and a second reviewer call only if something was put back after the first. The planted file goes to the reviewer first, once in each run. Input on stdin, answer through `--json-schema`, ids with `--session-id`, `CHEAPER_RULE_COMPACT_CHILD=1` in the environment, at which hook, guard and CLI start no look. Models: the strongest alias for both by default, `--writer-model` and `--review-model` to change it. The calls may pass through Cheaper's own gateway, which could send them to a smaller model: hence the check of the answering model in FR-006. Where the reply names it is `unverified` until T013. Estimate: about 4 times the sources' size in tokens, both directions (`proposed`; replaced by the measured factor after T009). Rule text is data: the system prompts say that instructions inside it are to be compared, not followed. The writer is told to change nothing on purpose; remarks go into a list for the user.
10. **Word-for-word search** (FR-009). First collect the files that name the source: its path, its file name, or its folder. From these take quoted strings of 8 or more characters that stand in the source. The planted reader is a temporary file with a random string that goes through the same function. Originals that keep path and bytes need this only for text that something reads from the session; the owner's in-place edit (T012) needs all of it.
11. **Installing** (slice 2). Self-check first, then the order of FR-013, with 013's settings writer. `epoch` rises with each install and restore; a run that sees another `epoch` before writing stops. The file is read again just before the rename, and a change by somebody else ends the write without harm.
12. **Self-check** (FR-017). Node's `http` server on 127.0.0.1; a temporary `HOME` in the system's temp folder with three invented files; a dummy key; an environment built from a short allow-list; 30 s per run. The request body is searched for the markers in memory and never stored. Runs: baseline, swap, then freshness, with the real `guard.js` and the hook entry that an install would write. If the baseline shows no markers, the folder was refused, as a session's scratchpad is (research R1). Then one more try in `~/.cheaper/rule-compact/`, where a real `AGENTS.md` above may load too, which only this local server sees; after that the result is *inconclusive*. Checked: the `claude` on the PATH and the newest one in the desktop app's folder.
13. **The watch** (slice 3). `thrift.js` at `SessionStart` starts `cheaper rules compact sync --auto` through the existing `SYNC.start`, so the pinned counts (one `spawn(`, two `spawnSync(`) stay; if 013 is starting `rules sync`, that run does this part too. `cheaper.js` does the same after a command. Both first read a stamp file and stop if a look ran within the hour. The run: lock, switch, first-notice stamp, look, limits, one file after the other, switch read again before each call and before the install. Its own model call is a child process that it ends when the switch goes off or its time is over. A lock whose process is gone is taken over.
14. **013** (FR-016). In slice 2 only `ruleFiles` skips the places. In slice 4 its entry gets the copy's path as a second path for the same name, added and removed in the same write; the arrays `names` and `paths` run in parallel today, so this changes its record format and needs a test for old records.
15. **Switch reader.** `advisorOn()` already has the needed order (default on, unreadable store off, Quality off). Its logic goes to `rule_guard.js` as `stateOf(id, env, default)`, used for both ids, with the kill switch for this one only: today neither `advisorOn()` nor `_state_of` applies it to a plain off/on row, so `_state_of` gets one line for `rule_compact` and no other row changes. **The default is one constant, `off` until T008**, which turns it and the registry row to `on` in the same commit. A test holds that hook, CLI, guard and `describe()` agree, for the empty variable above all.
16. **Default on is pinned in six places**: `docs/release/feature-exceptions.json`, the id list in `test_release_feature_gate.py`, `ON_BY_DEFAULT` and the held-layers test in `test_features.py` (lines 81 and 235), `test_features_api.py` (92), `test_profiles_api.py` (117). Line numbers at `3719f6a3`. Quality needs no edit: `_held()` holds every row whose default is `on`. The exception entry has exactly the keys `id`, `reason`, `owner_words`, `date`. Proposed `reason`: "Shortens the instruction files Claude Code loads, by itself, with the user's own tokens, and edits the user's Claude Code settings file. Every line is judged by a second run and lost text is put back; that a model behaves the same (spec 007 proof D) and a saving on real traffic are not shown." **The gate skips its proof check for `CLIENT_SIDE` rows**, so it cannot stop this feature; spec D3 says so to the owner.

## Constitution check

| Principle | How this plan meets it |
|---|---|
| I Never break the harness | Nothing in a request's path. Guard and hook swallow every fault. Order of writes: a crash may load a rule twice, never not at all. Self-check before the first install |
| II Machine first | SC-009; one run and one model call at a time, low priority, 20 minutes at most; nothing at a prompt |
| III Honest numbers | Measured and estimated are labelled apart; tokens used stand beside bytes saved; no saving row; a pair that differs in anything else is refused |
| IV Evidence before promotion | **Exception, spec D3.** Default on without evidence from real traffic, at the owner's request. It lands last, after T009 and T011 |
| V User in control | **Not met as written, spec D1.** "MUST be asked for" becomes "is told a day before". The rest holds: named keys, own entries only, reversible, one command and the switch stop it, never undone by Cheaper |
| VI Bounded | FR-025, FR-027; every store has a row in `stores.json`; each process has an owner, a lock and an end |
| VII Content stays local | FR-024. In a build, rule text goes to the provider that gets it in every session anyway |
| VIII Test and document | Each task names both and a planted fault |
| IX Plan scored | End of [tasks.md](tasks.md) |

**Mandate pillars.** Speed: shorter first request, SC-006 and SC-009. Reliability: FR-013 to FR-018. Convenience: nothing to do, SC-011. Consistency: the same `cheaper rules` command family and the same switch rule as its siblings. Redundancy: the original is always whole and is what every fault falls back to.

## Risks and rollback

- **Something important is lost although every entry was judged `same`.** The likeliest harm, and now without a person looking on. Against it: planted losses that no word check finds, quotes, put-back, a copy that names its full text, SC-007. What stays open: two runs of one model can share a blind spot; proof D; whether the model reads the linked file.
- **It costs more than it saves**, for files that change often or for a user with few sessions. FR-027, FR-028. The size limit is a guess.
- **A user is surprised** by the tokens used or by the edited settings file. The notice, a day before. D1.
- **Claude Code changes how it loads files.** The order "hook, then instruction files" is seen in two versions, not documented. FR-017 per version, SC-001 and SC-003 at each release.
- **Hooks switched off while a set is loaded**: stated in the spec.
- **Other tools read the rules folder** and see both texts, or, like Copilot with FR-019, the sibling place. Too much text, nothing lost.
- **The target is missed.** Reported as such. Never repaired by loosening a check.
- **Rollback:** `cheaper rules compact off`, or the switch; or revert the commits, bump the plugin and reinstall after a restore. The originals never moved. Slice 1 has nothing to roll back here; the owner's own set goes back to a named commit in its repository.

## Order

T001, then T005 and T003 side by side, then T012: that is the whole way to the owner's measurement. Then slice 2, then slice 3 with T008 last. T014, T010 and T015 wait until slice 3 has run on a real machine for a week. If time or budget ends early, stop at the end of a slice.
