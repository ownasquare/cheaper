# Connecting Claude: the address check

## What it is

`cli/assets/plugin/hooks/link.js` is the address check and the only code that edits `ANTHROPIC_BASE_URL` in Claude's
settings file (spec 002, task T030, `contracts/connect.md` "Undoing" and "Address check in the hooks", FR-001).

Why: once Claude's address points at Cheaper, a dead or stuck front door would stop Claude from working. This file
puts the address back. It is one file with no dependencies, so it still works when the rest of Cheaper has been deleted.

Nothing runs it yet. T031 (`connect.js`), T032 (hooks), T028 (front door) and T035 (uninstall) call it.

## What it exports

| Call | Does |
|---|---|
| `check(event, opts)` | The check for `SessionStart`, `UserPromptSubmit`, `StopFailure`. Resolves `{state, why, message, route, repairing}`, never rejects, prints nothing |
| `set(address, opts)` | Writes the address. Returns `{ok, changed, reason, previous}` |
| `undo(why, opts)` | Writes the provider's address and records `why` in `connect.json`. The key is never deleted |
| `lock(opts)` | Takes `run/connect.lock` (stale after 10 s). Returns a release function or `null` |

`set` and `undo` do not take the lock. A caller that must not race the check (`connect.js`) takes it first.

`state`: `off` (never connected or turned off), `wired`, `unwired`, `undone`, `offline`, `busy`, `not_ours`,
`undo_failed`, `error`. `message` is the one line a hook shows; it is set only when the address was changed.

## Rules

- Not connected: one file read, then return.
- The front door gets 1,000 ms at `GET /healthz`. A refused connection is **dead**. An open port without a valid
  Cheaper answer (with `front_door.provider_ok`) is **stuck**.
- The provider is asked, without a login, when the front door is dead, stuck or reports `provider_ok: false`, or has
  been silent for 300 ms. Any HTTP answer counts; 800 ms at most.
- **Offline, the address stays.** Being offline is never a reason.
- A dead or stuck front door is started at most once in 10 minutes (`gateway start`, or `gateway restart --stuck`),
  only from the installed copy, and never after `gateway stop`.
- Alive but not wired, at `SessionStart` only: `connect --repair --json`, detached.
- Only `disconnect` and `uninstall` (`user`, `uninstall`) set `enabled` to false.
- Cheaper's address is `http://127.0.0.1:<port>`, the form `connect` writes. A port that `run/runtime.json`,
  `gateway.pid` and `CHEAPER_PORT` do not name is treated as somebody else's when something is listening there that
  is not Cheaper. Anything else is never changed.
- In the file, only the one value changes; every other byte and the mode stay. When the key is missing the file is
  written again with its indent, key order and final newline. Writes are by temp file and rename, after reading the
  file again (three attempts).
- Pointing at Cheaper refuses a read-only or linked file. Pointing back writes through a link and over a read-only
  mode, so that a later `chmod` cannot leave Claude broken.

## What was checked first (claude 2.1.346, 2026-12-24)

A sandbox `HOME` and `CLAUDE_CONFIG_DIR`, a made-up key, hooks that record two variables, and a stand-in API on
localhost that refuses every request:

- `env.ANTHROPIC_BASE_URL` from the settings file is in the environment of `SessionStart`, `UserPromptSubmit` and
  `StopFailure` hooks.
- `CLAUDE_CODE_ENTRYPOINT` was `sdk-cli` for `claude -p`. In the desktop app it was `claude-desktop`. Its values for
  an interactive terminal and an editor were not observed, and the documentation pages read do not list it.
- `StopFailure` fired (with `error: "unknown"` for an HTTP 400). The hooks reference lists the event:
  https://code.claude.com/docs/en/hooks.

So the route comes from the hook's environment and the usage-ledger fallback is not needed. `check` returns
`route.through` only; `route.app` and saving the route belong to T089 and T032.

## Open points

- **The written address is not recorded.** `Connection` has no field for it, hence the port rule above.
- **`CHEAPER_FRONT_DOOR=0`** answers `/healthz` without `front_door`, so the check reads it as stuck and gives the
  address back.
- A missing `connect.json` returns at once, whatever the settings file holds.
- `gateway restart --stuck` and `connect --repair` do not exist until T028 and T031.
- A hook process should exit itself after `check`: a name lookup that hangs cannot be cancelled.
- The provider is reached directly; an `HTTP_PROXY` is not used, so behind one the check reads as offline.

## The plugin version

`link.js` ships in the plugin tree, so this change raises the plugin to 0.5.7 in `plugin.json` and
`content-manifest.json` (`cli/test/inject_tagline.test.js` checks the pin). Nothing is published or installed by it.

## Tests and effect

`cli/test/link.test.js`: temporary folders, made-up files and local servers only. One test runs the check against the real `front_door.js`. No source imports
`link.js` yet; the front door takes `undo` as a parameter (T028 passes it).
`connect.json`, `run/connect.lock` and the temp file names are already listed in `cli/assets/gateway/app/stores.json`.
Measured on the FMP host (macOS), 2026-12-24: a live front door costs a median of 10 ms in a new hook process
(loading `link.js` and `http` included); a dead one is undone in a new process in under 100 ms, a stuck one in about
1,000 ms.

The CI Windows job runs only `parity_gate_launcher.test.js`, so none of this runs there. On Windows a rename over a
read-only file is likely to fail, which would leave a locked settings file unchanged; not tried.

Not tested: Windows, a real Claude Code session with the check wired in, the real provider, and whether a running
session follows a changed address (T031).
