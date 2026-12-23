# Plugin hooks

The `adaptive-model-router` plugin runs `node` hooks inside every chat, so each registered hook is a process.

## What is registered

| File | Events | Registered |
|---|---|---|
| `hooks/hooks.json` | SessionStart, UserPromptSubmit, PreCompact, Stop | always |
| `hooks/limit-tool-calls.json` | PreToolUse, every tool | only while `CHEAPER_MAX_TOOL_CALLS` is above 0 |
| `hooks/limit-tool-output.json` | PostToolUse, `Bash\|mcp__.*` | only while `CHEAPER_TOOL_OUTPUT_CAP` is above 0 |

Why (FR-070): both limits are off by default, and `thrift.js` did nothing at a tool call without them, yet a process
started at every call. `CHEAPER_SESSION_TOKEN_CAP` works in the prompt hook and needs neither file.

## How a limit is registered

`cheaper install plugin` reads each limit from its own environment, else from `env` in Claude's `settings.json`
(read only). `pluginManifestFor()` in `cli/src/install.js` then names the hook file in the installed `plugin.json`
and adds a version suffix: `-calls`, `-output` or `-calls.output`. `cli/src/freshness.js` compares the installation
with the same function, so `cheaper doctor` reports a correct installation as up to date, and a limit switched on
after the install as stale.

After changing a limit, run `cheaper install plugin` and start a new session. A session that finds a limit on without
its hook says: the name of the setting "is set but not enforced until `cheaper install plugin` has run."

## What the installer does about the recorded version

`claude plugin install` leaves an already installed plugin's recorded version unchanged, so the installer also runs
`claude plugin update`. If the recorded version still differs (no `claude` on `PATH`), it copies the new version into
the plugin cache and updates `installed_plugins.json`. It does not touch settings there, so a disabled plugin stays
disabled.

## What was observed (claude 2.1.346, 2026-12-22)

A made-up plugin in a sandbox `HOME` and `CLAUDE_CONFIG_DIR`, with a stand-in Messages API on localhost:

- A file listed in `plugin.json` `hooks` is loaded beside `hooks/hooks.json`; without the list it is not.
- A plugin from a directory marketplace is loaded in place: edits to the marketplace copy took effect at the next
  session, whatever version the registry recorded and also when the registry was written by hand.
- `claude plugin install` of an installed plugin did not re-record its version; `claude plugin update` did.
- A `+` in the version became `-` in the cache directory name; a `-` suffix was kept.

Other Claude Code versions and Windows were not checked.

## Tests

`cli/test/thrift_hooks.test.js` (what is registered, the session-start line, the cap), `cli/test/install.test.js`
(`pluginManifestFor`, `toolLimits`), `cli/test/freshness.test.js` (install then doctor, with and without a limit) and
`cli/test/inject_tagline.test.js` (plugin version and digest).

## Affects

`cli/assets/plugin/` (version 0.5.3), `cli/src/install.js`, `cli/src/freshness.js`. Takes effect for a user only after
`cheaper install plugin`.
