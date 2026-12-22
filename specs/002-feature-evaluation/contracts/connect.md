# Contract: connect, disconnect and the address check

Covers FR-001 to FR-003, FR-007 to FR-010, FR-012. Files: `cli/src/connect.js`, `cli/assets/plugin/hooks/link.js`, `cli/src/install.js`, lane F.

**Where** and **what** are named above; **how** is this file; the **acceptance criteria** are under "Must be tested". **Who**, **when**, **why**,
**current state**, the wording of the **requirements** and the **definition of done**: [spec.md](../spec.md).

## Commands

| Command | Does |
|---|---|
| `cheaper connect [claude] [--observe or --save] [--dry-run] [--yes] [--no-autostart] [--json]` | Connects, or changes the mode of an existing connection |
| `cheaper disconnect [claude] [--json]` | Turns routing off for good |
| `cheaper connect status [--json]` | Coverage by surface, state and mode |

Exit codes: 0 done or nothing to do; 1 failed part-way and put back; 2 refused, nothing changed. `--json` prints one object with
`result` and, for 2, `reason`.

`cheaper install` ends by offering to connect Claude Code in observe mode, when it installed the plugin and the gateway and a person can
answer. Without a terminal it prints the command and nothing more. It never connects unasked.

## Connecting, in order

1. Read the settings file: `$CLAUDE_CONFIG_DIR/settings.json`, else `~/.claude/settings.json`.
2. Refuse (exit 2) for the first that applies:

   | `reason` | When |
   |---|---|
   | `settings_invalid` | It exists and is not a JSON object, or `env` is not an object |
   | `settings_not_writable` | Read-only, or a link to somewhere else |
   | `other_gateway` | `ANTHROPIC_BASE_URL`, in the file's `env` or in the command's own environment, is neither the provider's address nor a Cheaper address on this machine |
   | `cloud_mode` | `env` sets `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX` or `CLAUDE_CODE_USE_FOUNDRY` |
   | `plugin_missing` | The Cheaper plugin is not installed or is switched off, so nothing would make the address check. Use the plugin check in `freshness.js`; the message names `cheaper install` |
   | `shared_address` | `CHEAPER_HOST` shares the gateway on a network address, so there is no front door |
   | `port_foreign` | Something that is not Cheaper holds the port |

3. Start the gateway if it is not running.
4. Prove both paths: `GET /v1/models` on the local address, once normally and once with `x-cheaper-direct: 1`, without a credential. The
   right answer is the provider's own refusal: status 401, a JSON error and a `request-id` header. Otherwise refuse with
   `engine_path_failed` or `direct_path_failed` and the code.
5. Show what will change: the one line in the settings file, the start-up entry, and what Claude Code turns off behind a custom address (Remote
   Control and similar). With `--save`, also the scorecard's decision for the model router and its reason. Ask, unless `--yes`. Without a terminal
   and without `--yes`: exit 2, `needs_yes`.
6. Register the start-up entry, unless `--no-autostart`. Then write `env.ANTHROPIC_BASE_URL = http://127.0.0.1:<port>`. Only that key. Key order,
   indent and the final newline stay. Write by temp file and rename with the same mode. If the file changed since step 1, start again, at
   most 3 times.
7. Read it back, compare every other key, save `Connection`.

`--dry-run` stops after step 4 and prints what step 5 would show. After a refusal or a dry run, a gateway that this command started is stopped again.
Running connect again with the same mode changes nothing and exits 0.

## Undoing

The address is **changed** to `https://api.anthropic.com`, never deleted, because a running session keeps a deleted value. If the value is no
longer Cheaper's, it is left alone.

| Who undoes it | `enabled` after | Comes back when |
|---|---|---|
| `disconnect` | false | The user runs `connect`. Nothing else |
| `gateway stop`, or quitting the desktop app that started it | true | The gateway runs again, by the user or at login, and both paths pass |
| The address check, because of a fault | true | The gateway or a session starts and both paths pass |
| `uninstall` | false | Never. It says that this one line stays in the settings file and is harmless |

A restart, an update and a replacement of the engine do not undo it.

## Address check in the hooks

`link.js` is one file without dependencies. It holds the only code that edits this address; `connect.js` uses the same functions.
`check(event)` runs inside the hook process that already starts for `SessionStart` and `UserPromptSubmit`, and in one new hook for
`StopFailure`.

1. Read `connect.json`. Not `enabled`: return. This is the whole cost for people who never connected.
2. Open a TCP connection to the port, 100 ms limit. If it works, read `provider_ok` in `run/runtime.json`.
3. The port works, `provider_ok` is not false, and `wired`: record the session's route, return.
4. The port is dead, or `provider_ok` is false:
   - if `wired`: take the lock file `run/connect.lock` (stale after 10 seconds), change the address back, write `last_undo.why`
     (`front_door_dead` or `provider_unreachable`). This works even when the rest of Cheaper has been deleted;
   - then, only if the port is dead, `last_undo.why` is not `stop`, the installed copy exists and no attempt was made in the last 10
     minutes (`start_tried_at`): run `gateway start` detached. A gateway the user stopped is never started by a hook.
5. The port works but not `wired`, at `SessionStart` only: run `connect --repair --json` detached. It repeats steps 1, 2, 4, 6 and 7 of
   connecting without questions, leaves the start-up entry as it is, and gives up quietly on any refusal.

It never prints to Claude except one short line when it changed the address. Any error is swallowed after the address is safe.

**To check first** (the task's first step, before writing code): that a hook can see the address in use (`ANTHROPIC_BASE_URL` in its
environment) and which app started it, and that `StopFailure` is a hook event in the installed Claude Code. If the address is not
visible, the route comes from comparing today's sessions in the usage ledger with the sessions the engine saw.

## Coverage table shown by status

| Surface | State | Reason shown |
|---|---|---|
| Claude Code, terminal | covered | |
| Claude Code, background agents | covered | |
| VS Code and Cursor extension | covered, `not confirmed` until a routed session is seen from it | |
| JetBrains | unknown until a routed session is seen | |
| Claude desktop app | not covered | "The desktop app sets its own address and ignores this setting." |
| Cloud sessions | not covered | "They run on another machine." |
| A project with its own address in its settings | not covered | "This project sets another address." |

Below it: sessions today, how many went through Cheaper, and how many did not and why. The dashboard shows the same count (`machine.md`, "API").

## Must be tested

Every refusal leaves the file byte-equal, no start-up entry and no process that was not there before. Other keys, order, indent and mode
survive. Missing file. Second run. Two runs at once. A file changed during the write. Off survives an update, a login and each hook.
`gateway stop` survives each hook. `gateway restart` leaves the file byte-equal. Dead front door: address back in under 2 seconds with the installed
copy present and deleted. Provider unreachable three times: address back, and no second start. Ten sessions in a row with a dead port start the
gateway once. Check cost under 100 ms when all is well. Install without a terminal connects nothing. No address or key in any output.
