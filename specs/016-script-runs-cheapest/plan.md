# Implementation Plan: Script runs on the cheapest model

**Spec**: [spec.md](spec.md) | **Numbers**: [research.md](research.md) | **Tasks**: [tasks.md](tasks.md) | **Date**: 2026-12-29

## Summary

One agent file on the alias `haiku`, one short instruction with its own switch reader in one small file, used by the plugin's `thrift.js` and by a plain install. One registry row, on by default. The gateway's decide path is not touched.

## Technical context

Node 16 or later (`cli/package.json`), no dependencies (`cli/`); Python for the registry (`cli/assets/gateway/app/features.py`). Tests: `node --test` and pytest, by explicit path through heavy-run. `PL` = `cli/assets/plugin`, `GW` = `cli/assets/gateway`.

## Constitution check (1.1.0)

| Principle | Result |
|---|---|
| I. Never break the harness, never drop earlier reasoning | pass: no request is changed. The helper starts empty and only reports; this is why the gateway swap is refused |
| II. Machine first | pass: exit codes and counts come from the command; what runs without a model stays so |
| III. Honest numbers | pass: no saving is shown (FR-013) |
| IV. Evidence before promotion | **exception**: on by default without traffic evidence, on the owner's explicit words, recorded per FR-014. The 8 KB limit is `proposed`: calculated, not calibrated |
| V. Off works at once | pass: withdrawal line at the next prompt (FR-008); an instruction that could not be withdrawn is not given (FR-008a). The plain install edits the settings file only when the user runs `cheaper install`, touches its own entries only, and `uninstall` takes them out. Known limit: a forked session |
| VI. Bounded stores | pass: one file, newest 50 sessions (FR-012) |
| VII. Content stays here | pass: no command, path or output is stored |
| VIII. Source, test and doc together | each task carries all three |
| IX. Plan score | recorded in [analyze.md](analyze.md) |

## Design

1. **Shared file** `PL/hooks/script_rule.js` (new). Exports `rule(agentName)`, `OFF_LINE`, `isOn(env)`, `step(event, told, on)` (the FR-008 table below, used by both hooks) and, when run directly with an event name, acts as the standalone hook: it reads the event from standard input and prints the text or nothing. `isOn` follows the order of `rule_guard.js` `stateOf`: kill switch `CHEAPER_LAYERS_DISABLE`, stored choice, variable, Quality hold, default on; a damaged file is off unless the variable says otherwise (FR-007). `overrides` and `profile.members` count only when they are plain objects, as in `features.py`; `rule_guard.js` is laxer there, so do not copy those lines (compared on 16 made-up files with 4 settings of the variables on 2026-12-30: it answers `on` for an `overrides` list where the registry answers `off`, and `off` for a Quality profile whose `members` is a list or null where the registry answers `on`; all other cases agree). It does not import `rule_guard.js`: the standalone copy is a single file.

   | Event | On | Off |
   |---|---|---|
   | start: `startup`, `clear` or no source | give the instruction, told = yes | nothing, told = no |
   | start: `resume`, `compact`, `fork` | give the instruction, told = yes | nothing, told **unchanged** |
   | start: `resume`, told = no | nothing, told **unchanged** | nothing, told **unchanged** |
   | prompt, told = yes | nothing | give `OFF_LINE`, told = no |
   | prompt, told = no or not recorded | give the instruction, told = yes | nothing |
   | any of these inside an agent (`agent_id`) | nothing, told **unchanged** | nothing, told **unchanged** |

   So the withdrawal has one place only: the next prompt. So has the instruction after a withdrawal when the session is resumed (2026-12-30): Claude Code 2.1.346 leaves out a start text that the resumed conversation already holds. Given at the start, the instruction did not reach the model, the record said told, and the session stayed withdrawn for good.
2. **Plugin.** `thrift.js` loads it the way it loads `rule_guard` (`require` in try/catch). The text has the agent name `adaptive-model-router:cheaper-script-runner`; the standalone hook passes `cheaper-script-runner`. (`RULE` below means that text.) It is the last line of the start output, after the diet lines, and is **not** put into `startPolicy()`: `onUserPrompt` calls that too when it saw no start, and would then give the text twice. Both handlers call `step` and keep the answer in `s.scriptTold`. `writeJson` swallows its errors today, so it must return whether it wrote; `RULE` is dropped when it did not, or when `stateFile` is null or the event has no session id (`stateFile` turns a missing id into the shared name `unknown`). Everything new sits in its own try/catch: an error in `handle` would otherwise cut the start output down to the bare policy. `hooks.json` does not change.
3. **Proposed instruction** (T001 may shorten it; every clause of FR-004 stays):

   > [Cheaper script runner] When a test, build, gate or other script has to be run, or its output or log read, start the `<agent name>` agent: it runs on the cheapest tier. Give it the exact commands, the folder and any rule the run must follow (it does not see your instruction files), and do not also run or read them yourself. Keep it here when the output is under about 8 KB, the command does not end by itself, you are already on the cheapest tier, you cannot start an agent, or your instructions name another agent for this. On a failure, find and fix the cause here: the runner only reports. Never use it for what already runs without a model, such as hooks or scheduled jobs.

   Withdrawal: `[Cheaper script runner] Now off. Run scripts and read their output in this session again.` (The kill switch or a profile can be the cause, so it does not say "by the user".)

   Measured on 2026-12-30: 688 and 710 characters with the two names, 89 for the withdrawal. The instruction matches `smaller_model` and no other pattern; the withdrawal and the description below match none.
4. **Agent** `PL/agents/cheaper-script-runner.md`: fields of FR-001, body of FR-002, description of FR-003 in this sense: "Runs given commands and reports pass or fail. Use it only when Cheaper's script runner line is in this session or the user asks for it."
5. **Plain install.** `installHook` also copies the shared file to `~/.cheaper/script_rule.js` (`paths.js`: `SCRIPT_RULE_HOOK`, and `SCRIPT_RULE_STATE` for the state file) and wires `node "<that path>" SessionStart` and `node "<that path>" UserPromptSubmit` as entries of their own.
   - `isCheaperHookEntry` recognises the policy command and both new ones by exact string, so `dewireStandaloneHook` takes the **entries** out for `installPlugin` and `uninstall`. The **files** need new code: both must also remove the copied file, the state file and a left temporary file. `uninstallHook` answers "(not present)" when it finds neither an entry nor the policy file; the new files must count there too.
   - `AGENT_FILES` gains the agent. The texts "three tiered subagents" in `install.js` (component label, marketplace description, comment) are corrected.
   - The hook gives `RULE` only if the agent file is in the `agents` folder of `CLAUDE_CONFIG_DIR` or `~/.claude`.
   - The hook stays silent when that folder's `settings.json` has `enabledPlugins["adaptive-model-router@cheaper-local"] === true`. This is checked at run time because a plain install after the plugin puts the standalone copy back, and because a plugin the user disabled must not silence it. A test ties the id to `P.PLUGIN_ID`. Project settings are not read (known limit).
   - `freshness.js` `hookItem` reports `stale`, with `cheaper install hook`, when one of the two commands or the file is missing or the file differs. `agentsItem` reads the source folder and needs no change; it calls an install with three of four agents `broken`, which is why T004 lands together with T001.
   - `node` by name, as `rule_compact.js` and the plugin's `hooks.json` do. Without it on the path, Claude Code reports a failed hook and goes on (its documentation); the policy command is separate and still works.
   - Cost: one short node process per prompt on plain installs, as the plugin already has. The withdrawal at once (constitution V) needs it.
6. **State** for the plain install: `~/.cheaper/script-rule.json`, a map of session digest to on or off, newest 50, mode 0600, written to a temporary file and renamed. Every hand-out moves its session to the newest place. Two sessions writing at once can lose one entry, and a 51st session drops the oldest: the result is one repeated instruction, or for that session no withdrawal. Accepted, and named in the feature doc.
7. **Registry**: a hand-written row beside `idle_thread_advisor` in `features.py`, group "Observation" like the other plugin switches, id added to `CLIENT_SIDE`. That is not enough for FR-007: `_state_of` and the `source` line of `describe()` test `f.id == "rule_compact"` for the kill switch and the blank variable. Replace both tests by one named set of the two ids. `locked_by` stays empty for a two-state row, as for `rule_compact`; only `state` has to agree with the hook.
8. **Text exception**: the scan in `cli/test/loss_policy_text.test.js` takes its texts from a fixed list (`defaultTexts`), which would not see the new text. Add it there under both agent names, with one named exception: this text, the pattern `smaller_model`, the owner's date. The agent's and the plugin's descriptions are scanned already and must pass without an exception. A second test proves that the same words anywhere else still fail. The registry row and `PL/README.md` are read by people and are not scanned.
9. **Plugin description**, checked against the patterns on 2026-12-30: "Sends risky work to a stronger-model subagent and shows the Cheaper.app savings line. By default a helper agent runs scripts and reports the result; the script_runner switch turns that off. Routing to smaller models and saving tokens are skills that act only when you ask for them." The switch's label itself would match `smaller_model`, so the text names the id.

## Files

| File | Change | Task |
|---|---|---|
| `PL/hooks/script_rule.js` (new), `PL/agents/cheaper-script-runner.md` (new) | text, switch reader, agent | T001 |
| `PL/hooks/thrift.js`, `cli/test/thrift_hooks.test.js`, `cli/test/rule_diet_hook.test.js` | load, start, prompt; the two pinned start texts | T002 |
| `cli/test/loss_policy_text.test.js`, `docs/quality/text-for-the-model.md`, `specs/007-zero-loss-compression/spec.md` | named exception | T001 |
| `PL/.claude-plugin/plugin.json`, `PL/.claude-plugin/content-manifest.json`, `PL/README.md` | version, digest, description | T003 |
| `cli/src/install.js`, `cli/src/paths.js`, `cli/src/uninstall.js`, `cli/src/freshness.js`, `GW/app/stores.json` (three rows: hook file, state, agent) | plain install | T004 |
| `GW/app/features.py`, `docs/release/feature-exceptions.json`, five pinned tests, one fixture, `CHANGELOG.md`, `README.md` | row and gate | T005 |
| `docs/plugin/2026-12-29-script-runner.md` (new) | what, why, limits, results | T001, then T008 to T011 |
| **`GW/app/app.py`, `GW/app/router.py`, `GW/app/model_switch.py`** | **no line** | T007 checks |

Shared files with other threads: `features.py`, `thrift.js`, `plugin.json`, `content-manifest.json`, `CHANGELOG.md`, `cli/test/rule_diet_hook.test.js` (changed on `dev` on 2026-12-30), the profile fixture. Fetch and merge `origin/dev` right before each of these commits; take the next free plugin version at that moment (0.5.26 on 2026-12-29).

## Contracts

- Hook, standalone: standard input is Claude Code's event JSON; output is `{"hookSpecificOutput":{"hookEventName":...,"additionalContext":...}}` or nothing; always exit 0; no network.
- Features API: one more row in the existing shape; no new field.
- Helper's answer: per command `PASS|FAIL|NOT RUN|UNKNOWN`, `exit`, `pass/fail/skip` when printed, failing names, first error lines, log path.
- Helper's log: the file that Claude Code's shell tool writes for a background command, outside the repository. Its last line is `[exited with code N]` or `[killed]` (seen in 2.1.346). Without an exit code and without the run's own final summary, a reader answers `UNKNOWN`. A log of the helper's own (`> <log>`) is not used: in the default permission mode it needs an approval that the command alone does not.

## App mandate

| Pillar | This change |
|---|---|
| Speed | one agent start per hand-off adds seconds; plain installs get one node process per prompt. T008 records both |
| Reliability | any failure inside the hook prints nothing and leaves the other lines as they were; UNKNOWN is never PASS |
| Convenience | on by default, no setup, one switch |
| Consistency | same registry, same precedence, same row design as its siblings |
| Redundancy | N/A: no service or stored data is added |

## Order

T001, T002 and T003 in order by one owner. T004 beside them once T001 is written. T005 beside T004. T001 to T005 reach `dev` in **one push**: with the new agent in the source and not in `AGENT_FILES`, every plain install from `dev` would show a broken agents row, and with the hook but no registry row the instruction would be on with no switch to see. Then T006, T007; T008 live proof, T009 install on this Mac, T010 desktop; T011 npm only after the owner's go-ahead and login. Land source, tests and docs first, then test; a red result is fixed in a new commit.

## Rollback

Switch off, or reinstall from the earlier commit (`cheaper install cli gateway plugin`, `cheaper gateway restart`). npm: publish a fixed patch version and move the `latest` tag back; a published version is not deleted.
