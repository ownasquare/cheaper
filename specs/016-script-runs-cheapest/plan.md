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
| IV. Evidence before promotion | **exception**: on by default without traffic evidence, on the owner's explicit words, recorded per FR-014 |
| V. Off works at once | pass: withdrawal line at the next prompt (FR-008) |
| VI. Bounded stores | pass: one file, newest 50 sessions (FR-012) |
| VII. Content stays here | pass: no command, path or output is stored |
| VIII. Source, test and doc together | each task carries all three |
| IX. Plan score | recorded in [analyze.md](analyze.md) |

## Design

1. **Shared file** `PL/hooks/script_rule.js` (new). Exports `rule(agentName)`, `OFF_LINE`, `isOn(env)`, and, when run directly with an event name, acts as the standalone hook: it reads the event from standard input and prints the text or nothing. `isOn` follows the order of `rule_guard.js` `stateOf`: kill switch `CHEAPER_LAYERS_DISABLE`, stored choice, variable, Quality hold, default on; a damaged file is off. It does not import `rule_guard.js`: the standalone copy is a single file.
2. **Plugin.** `thrift.js` loads it the way it loads `rule_guard` (`require` in try/catch). `startPolicy()` appends the text when on, with the agent name `adaptive-model-router:cheaper-script-runner`; the standalone hook passes `cheaper-script-runner`. (`RULE` below means that text.) `onSessionStart` records `s.scriptTold`; `onUserPrompt` adds `RULE` once when newly on and `OFF_LINE` once when newly off, beside the `handoverTold` block. `hooks.json` does not change.
3. **Proposed instruction** (T002 may shorten it; every clause of FR-004 stays):

   > [Cheaper script runner] When a test, build, gate or other script has to be run, or its output or log read, start the `<agent name>` agent: it runs on the cheapest tier. Give it the exact commands and the folder, and do not also run or read them yourself. Keep it here when the output is under about 8 KB, the command does not end by itself, you are already on the cheapest tier, you cannot start an agent, or your instructions name another agent for this. On a failure, find and fix the cause here: the runner only reports. Never use it for what already runs without a model, such as hooks or scheduled jobs.

   Withdrawal: `[Cheaper script runner] Switched off by the user. Run scripts and read their output in this session again.`
4. **Agent** `PL/agents/cheaper-script-runner.md`: fields of FR-001, body of FR-002, description of FR-003 in this sense: "Runs given commands and reports pass or fail. Use it only when Cheaper's script runner line is in this session or the user asks for it."
5. **Plain install.** `installHook` also copies the shared file to `~/.cheaper/script_rule.js` (`paths.js`: `SCRIPT_RULE_HOOK`) and wires `node "<that path>" SessionStart` and `node "<that path>" UserPromptSubmit` as entries of their own. `isCheaperHookEntry` recognises the policy command and both new ones by exact string, so `dewireStandaloneHook`, `installPlugin` and `uninstall` clean them with no new code path. `AGENT_FILES` gains the agent. `uninstallHook` also removes the copied file. The hook prints `RULE` only if the agent file is in `~/.claude/agents`. `freshness.js` `hookItem` reports `stale` when the two commands or the file are missing or differ.
   - Cost: one short node process per prompt on plain installs, as the plugin already has. The withdrawal at once (constitution V) needs it.
6. **State** for the plain install: `~/.cheaper/script-rule.json`, a map of session digest to on or off, newest 50, mode 0600, written to a temporary file and renamed. Two sessions writing at once can lose one entry; the result is one repeated line, accepted.
7. **Registry**: a hand-written row beside `idle_thread_advisor` in `features.py`, group "Observation" like the other plugin switches, id added to `CLIENT_SIDE`.
8. **Text exception**: the scan in `cli/test/loss_policy_text.test.js` takes its texts from a fixed list (`defaultTexts`), which would not see the new text. Add it there under both agent names, with one named exception: this text, the pattern `smaller_model`, the owner's date. The agent's and the plugin's descriptions are scanned already and must pass without an exception. A second test proves that the same words anywhere else still fail. The registry row and `PL/README.md` are read by people and are not scanned.

## Files

| File | Change | Task |
|---|---|---|
| `PL/hooks/script_rule.js` (new), `PL/agents/cheaper-script-runner.md` (new) | text, switch reader, agent | T001 |
| `PL/hooks/thrift.js` | load, start, prompt | T002 |
| `cli/test/loss_policy_text.test.js`, `docs/quality/text-for-the-model.md`, `specs/007-zero-loss-compression/spec.md` | named exception | T001 |
| `PL/.claude-plugin/plugin.json`, `PL/.claude-plugin/content-manifest.json`, `PL/README.md` | version, digest, description | T003 |
| `cli/src/install.js`, `cli/src/paths.js`, `cli/src/uninstall.js`, `cli/src/freshness.js`, `GW/app/stores.json` | plain install | T004 |
| `GW/app/features.py`, `docs/release/feature-exceptions.json`, five pinned tests, one fixture, `CHANGELOG.md`, `README.md` | row and gate | T005 |
| `docs/plugin/2026-12-29-script-runner.md` (new) | what, why, limits, results | T001, then T008 to T011 |
| **`GW/app/app.py`, `GW/app/router.py`, `GW/app/model_switch.py`** | **no line** | T007 checks |

Shared files with other threads: `features.py`, `thrift.js`, `plugin.json`, `content-manifest.json`, `CHANGELOG.md`, the profile fixture. Fetch and merge `origin/dev` right before each of these commits; take the next free plugin version at that moment (0.5.26 on 2026-12-29).

## Contracts

- Hook, standalone: standard input is Claude Code's event JSON; output is `{"hookSpecificOutput":{"hookEventName":...,"additionalContext":...}}` or nothing; always exit 0; no network.
- Features API: one more row in the existing shape; no new field.
- Helper's answer: per command `PASS|FAIL|NOT RUN|UNKNOWN`, `exit`, `pass/fail/skip` when printed, failing names, first error lines, log path.

## App mandate

| Pillar | This change |
|---|---|
| Speed | one agent start per hand-off adds seconds; plain installs get one node process per prompt. T008 records both |
| Reliability | any hook failure prints nothing; UNKNOWN is never PASS |
| Convenience | on by default, no setup, one switch |
| Consistency | same registry, same precedence, same row design as its siblings |
| Redundancy | N/A: no service or stored data is added |

## Order

T001, T002 and T003 in order by one owner, in one push. T004 and T005 beside them once T001 is written, pushed after them, T005 last. Then T006, T007; T008 live proof, T009 install on this Mac, T010 desktop; T011 npm only after the owner's go-ahead and login. Land source, tests and docs first, then test; a red result is fixed in a new commit.

## Rollback

Switch off, or reinstall from the earlier commit (`cheaper install cli gateway plugin`, `cheaper gateway restart`). npm: publish a fixed patch version and move the `latest` tag back; a published version is not deleted.
