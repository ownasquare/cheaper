# Contract: connect, disconnect and the address check

Covers FR-001 to FR-003, FR-007 to FR-010, FR-012. Files: `cli/src/connect.js`, `cli/assets/plugin/hooks/link.js`, lane F.

## Commands

| Command | Does |
|---|---|
| `cheaper connect [claude] [--observe or --save] [--dry-run] [--yes] [--no-autostart] [--json]` | Connects, or changes the mode of an existing connection |
| `cheaper disconnect [claude] [--json]` | Turns routing off for good |
| `cheaper connect status [--json]` | Coverage by surface, state and mode |

Exit codes: 0 done or nothing to do; 1 failed part-way and put back; 2 refused, nothing changed. `--json` prints one object with
`result` and, for 2, `reason`.

## Connecting, in order

1. Read the settings file: `$CLAUDE_CONFIG_DIR/settings.json`, else `~/.claude/settings.json`.
2. Refuse (exit 2) for the first that applies:

   | `reason` | When |
   |---|---|
   | `settings_invalid` | It exists and is not a JSON object, or `env` is not an object |
   | `settings_not_writable` | Read-only, or a link to somewhere else |
   | `other_gateway` | `env.ANTHROPIC_BASE_URL` is there and is neither the provider's address nor a Cheaper address on this machine |
   | `cloud_mode` | `env` sets `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX` or `CLAUDE_CODE_USE_FOUNDRY` |
   | `port_foreign` | Something that is not Cheaper holds the port |

3. Start the gateway if it is not running, and register the start-up entry unless `--no-autostart`.
4. Prove both paths: `GET /v1/models` on the local address, once normally and once with `x-cheaper-direct: 1`, without a credential. The
   right answer is the provider's own refusal: status 401, a JSON error and a `request-id` header. Otherwise refuse with
   `engine_path_failed` or `direct_path_failed` and the code.
5. Show what will change and what Claude Code turns off behind a custom address (Remote Control and similar). Ask, unless `--yes`.
   Without a terminal and without `--yes`: exit 2, `needs_yes`.
6. Write `env.ANTHROPIC_BASE_URL = http://127.0.0.1:<port>`. Only that key. Key order, indent and the final newline stay. Write by temp file and
   rename with the same mode. If the file changed since step 1, start again, at most 3 times.
7. Read it back, compare every other key, save `Connection`.

`--dry-run` stops after step 4 and prints the change. Running connect again with the same mode changes nothing and exits 0.

## Undoing

The address is **changed** to `https://api.anthropic.com`, never deleted, because a running session keeps a deleted value. `disconnect` sets
`enabled` to false. `gateway stop` and a dead front door leave `enabled` true. `uninstall` undoes first, and says that this one line
stays in the settings file and is harmless. If the value is no longer Cheaper's, it is left alone.

`gateway start` and a session start connect again only when `enabled` is true, `wired` is false and both paths pass.

## Address check in the hooks

`link.js` is one file without dependencies. It holds the only code that edits the settings file; `connect.js` uses the same functions.
`check(event)` runs inside the hook process that already starts for `SessionStart` and `UserPromptSubmit`, and in one new hook for
`StopFailure`.

1. Read `connect.json`. Not `enabled`: return. This is the whole cost for people who never connected.
2. Open a TCP connection to the port, 100 ms limit.
3. Works and `wired`: record the session's route, return.
4. Fails: take the lock file `run/connect.lock` (stale after 10 seconds), change the address back, write `last_undo.why =
   "front_door_dead"`, then start `gateway start` detached if the installed copy exists. This step works even when the rest of
   Cheaper has been deleted.
5. Works but not `wired`, at `SessionStart` only: run `connect --repair --json` detached. It repeats steps 1 to 4 and 6 to 7 above
   without questions.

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

Below it: sessions today, how many went through Cheaper, and how many did not and why.

## Must be tested

Every refusal leaves the file byte-equal. Other keys, order, indent and mode survive. Missing file. Second run. Two runs at once. A
file changed during the write. Off survives an update, a login and each hook. Dead front door: address back in under 2 seconds
with the installed copy present and deleted. Check cost under 100 ms when all is well. No address or key in any output.
