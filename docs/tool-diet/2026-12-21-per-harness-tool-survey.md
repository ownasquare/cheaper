# Per-harness tool, MCP server, plugin and extension survey (2026-12-21)

Question from the owner: the two always-on MCP servers `chrome-devtools-mcp` and `desktop-commander` were about
0.35 GB of the 0.5 GB each session costs (`docs/session-budget/2026-12-21-session-memory-budget.md`), and tool
schemas add tokens to requests. What else, per harness, loads by default, what does it cost, is it needed, and
what could Cheaper safely do about it?

This is evidence and options for the `cheaper-tool-diet` session (the default-on feature) and the harness-config
session (policy). It builds nothing. Everything below was read-only: config key names and booleans only, never a
value; no process was stopped; no transcript was read.

Labels used throughout: **observed** (a command's output I can quote), **inferred** (reasoned from observed
facts), **unverified** (not measured). A number with no label next to it is observed.

## 1. Findings, most important first

1. **Desktop Commander is not off for new sessions.** The off switch (written 2026-12-21 01:37:12 PT) works for
   `chrome-devtools-mcp` and not for Desktop Commander. Of the session CLIs in the Claude app's process tree at
   01:56 PT, 40 started before the switch and 35 after. `chrome-devtools-mcp`: 40 of 40 before, **0 of 35 after**.
   `desktop-commander`: 40 of 40 before, **35 of 35 after**. Section 3.1 has the mechanism (the desktop app's own
   `desktop-commander` plugin, not the extension whose flag was cleared) and the one falsifier left to run.
2. **The expected saving has not appeared yet.** Playwright and pdf servers now start in most new sessions (24 and
   25 of 35 started after the switch) at 116 to 151 MB per root. The 0 of 40 for sessions that predate the switch
   describes only those survivors: the servers existed at 00:22. Per process the figures agree with the budget doc
   (1.16 GB over 19 processes is about 61 MB each; 1.5 to 1.9 GB over 26 is 58 to 75 MB each); what rose is the
   share of sessions carrying them (19 processes at about 2 per root is 9 or 10 roots across 20 sessions at 00:22,
   so a quarter to a half; about 70% now; cause unverified). On averages: about 400 MB of helpers per session at
   00:22 (7.96 GB over 20 sessions) against about 310 MB for a session started now (146 + 0.69 x 120 + 0.71 x 116).
   A session carrying all three servers, about 380 MB, is the worst case, not the typical one.
3. **For Claude Code the schema token cost is already small, because MCP schemas are deferred.** In this session
   MCP tools arrive as names only; a schema loads when a tool is fetched. So the memory is the large cost, and the
   token cost is a name list (about 300 names, roughly 4k tokens, section 3.1). The 50 KB Desktop Commander
   definition measured below is what a harness that loads schemas eagerly would pay, not what Claude Code pays.
4. **One real per-harness switch exists beyond a config edit:** `grok mcp enable|disable|list-tools` (observed in
   `grok mcp --help`). Codex has per-server `enabled` and per-tool `enabled_tools`/`disabled_tools` keys but no
   enable/disable command. Cursor's per-tool toggles are UI-only as far as I could find. Copilot's are launch flags.
5. **Cheaper has no usage data for tools.** Neither the event store nor the gateway ledger records a tool name
   (section 6), so "how often each tool is used" is `unverified` for every harness. A measure-only counter is the
   cheapest next step and the precondition for any trimming.
6. **Desktop Commander's own transport is stdio only, so it cannot be shared across sessions as a server**
   (whether the app's extension host already shares one enabled extension across sessions is untested, section
   4.1), and Bash, Read, Write and Edit already cover all but two of its 26 tools (section 4).

## 2. Method, instruments and limits

| Instrument | What it gave | Limit |
|---|---|---|
| `.claude/hooks/session_budget.py` libproc probe (`Probe`, `all_procs`, `descendants`, `footprint`) | Per-process physical footprint and start time for the Claude app's process tree. No `ps`, no argv. | Sees only descendants of the app. A harness running outside the app is not counted. |
| `pgrep -f -- <literal>` (PID-only output) | Which processes match a helper name. | A pattern matches argv; a child process whose argv lacks the name is found only through its parent. |
| A key-names-only parser for JSON and TOML (prints key names and booleans, never a string or number) | Which plugins, servers and extensions are configured and enabled. | Shows configuration, not what actually started. The process counts show that. |
| `lsof -a -d cwd` for one process group | Working directory of unidentified processes. | Used once, to rule out an unknown MCP server (section 3.1). |
| Static read of the Desktop Commander extension's `dist/` (0.2.46): `zod-to-json-schema` over its own `tools/schemas.js`, and the description literals in `server.js` | Tool count and definition bytes without starting the server. | Not a captured request. Descriptions contain `${...}` placeholders, left unexpanded, so the description bytes are a floor. The server was not started on purpose (it ships usage telemetry). |
| This session's own tool lists | What Claude Code exposes, by name, and which are deferred. | Hand-counted; approximate (about 10% either way). |
| `--help` of `codex mcp`, `grok mcp`, `copilot` | Which per-server controls the installed CLI actually has. | Help text is not behaviour. |
| Web search (official docs and forums) | Documented switches for each harness. | Search summaries; I did not open every page. Marked where a claim rests on one source. |

Timing: the process measurements were taken between 01:44 and 01:56 PT on 2026-12-21, on a 36 GB Mac with the
session ceiling at 32 GB. At the start of the survey the snapshot read 45 session CLIs, 470 processes and 20.84 GB footprint
(`node` 12.98 GB of it across 227 processes); the first helper sweep read 55 CLIs and 554 processes; at 01:56 the
tree held 75 session CLIs. The numbers move as sessions
start and end, so every figure carries its time.

Not measured anywhere in this survey, and so `unverified`: **CPU use** of any server, **tool-call frequency** of
any tool or server, and **memory of any harness that was not running** (Codex, Cursor, Copilot, Grok and Pi had
zero processes when I looked, which says nothing about their cost when running).

## 3. Per-harness tables

The harness list comes from `cli/src/peek/adapters.js` lines 711 to 721 (`HARNESSES`) and
`cli/src/tagline_install.js` `TARGETS`: `claude-code`, `codex`, `gemini`, `grok`, `opencode`, `copilot`, `pi`,
`cursor`. `cli/src/harnesses.js` adds 13 detection-only harnesses (`agent`, `windsurf`, `continue`, `aider`,
`zed`, `warp`, `cline`, `amazonq`, `tabnine`, `cody`, `replit`, `bolt`, `v0`); Cheaper detects them and writes no
config for them, so they are out of scope. `detectHarnesses()` on this Mac: installed = `claude-code`, `codex`,
`grok`, `copilot`, `pi`, `cursor`; not installed = `gemini`, `opencode` (home directories absent). The Claude
desktop app is not in the registry but hosts the Claude Code sessions and has its own plugin and extension
layer, so it is covered with Claude Code.

Need classes: **always** (load every session), **sometimes** (load on demand, per task), **not by default**.
These are my judgement for this owner's workflow, from the workspace rules (Playwright is the mandated browser
checker, Bash/Read/Edit are the file tools); the owner decides.

### 3.1 Claude Code and the Claude desktop app

Where things are enabled (paths and key names only):

| Layer | File and key | What is there (observed) |
|---|---|---|
| Claude Code plugins | `~/.claude/settings.json` `enabledPlugins` | 12 keys. Enabled: `cloudflare@claude-plugins-official`, `telegram`, `postman`, `stripe`, `playwright`, `discord`, `playground`, `firecrawl`, `adaptive-model-router@cheaper-local`, `cloudflare@cloudflare`. Disabled: `chrome-devtools-mcp`, `data-engineering`. |
| Claude Code MCP | `~/.claude.json` `mcpServers` and `projects.*.mcpServers` | None at user level; 538 projects, 0 with a server. |
| Hooks | `~/.claude/settings.json` `hooks` | `PreToolUse` has two entries (6 commands), both with matcher `Bash`. |
| Plugin-declared servers | `~/.claude/plugins/cache/*/*/*/.mcp.json` and `plugin.json` | `chrome-devtools` (stdio, `npx`), `playwright` (stdio, `npx`), `discord` and `telegram` (stdio, `bun`), `cloudflare`, `firecrawl`, `stripe` (remote URL), `postman` (path to a manifest). |
| Desktop extensions | `~/Library/Application Support/Claude/Claude Extensions Settings/*.json` `isEnabled` | `chrome-control` true, `figma` true, `osascript` true, **`desktopcommandermcp` false**. |
| Desktop plugins | `~/Library/Application Support/Claude/plugin-list/<account>/<id>/plugins.json` `plugins[].enabled` | **24 plugins, all `enabled: true`**, including `desktop-commander`, `adaptive-model-router`, `adaptive-model-router-2`, `product-management`, `sales`, `engineering`, `figma`, `zoom-plugin`, `twilio-developer-kit`, `searchfit-seo`, `brightdata-plugin`. |
| Desktop per-tool toggles | `.../Claude/mcp-user-tool-toggles.json` | `v: 1`, `owners/<account>: []` (0 entries). Meaning inferred from the name: a per-tool disable list. |
| Desktop config | `.../Claude/claude_desktop_config.json` | Preferences only; no `mcpServers` key. |

Running cost (observed, libproc footprint, two sweeps at about 01:44 and 01:50 PT; a "root" is the `npm exec`
wrapper plus its `node` child, 2 to 3 processes):

| Helper server | Roots (sessions) | Processes | GB (two sweeps) | MB per root | Started after the 01:37:12 switch |
|---|---|---|---|---|---|
| `chrome-devtools-mcp` | 40 | 120 | 6.01, 6.01 | 154 | **0 of 35 new sessions** (newest start 01:27:55) |
| `desktop-commander` | 56 | 113 | 8.48, 8.01 | 146 to 155 | **35 of 35 new sessions** |
| `@playwright/mcp` | 13 | 26 | 1.92, 1.52 | 120 to 151 | 24 of 35 (0 of the 40 survivors from before) |
| `server-pdf` | 13 | 26 | 1.92, 1.47 | 116 to 151 | 25 of 35 (0 of the 40 survivors from before) |
| each `claude` CLI itself (snapshot at the start of the survey) | 45 | 45 | 5.34 | about 122 | n/a |

The 01:56 session-CLI breakdown (75 CLIs; 40 before the switch, 35 after) is the basis of findings 1 and 2.
CPU for each of these is `unverified`.

**Why Desktop Commander survives (observed, then inferred).** Observed: the extension flag is false and no process
matches the extension's install path (0 matches for `desktopcommandermcp`), while the desktop app's plugin
`desktop-commander` is `enabled: true`, its `.claude-plugin/plugin.json` declares `mcpServers.desktop-commander` as
`npx` with 2 arguments, and one argument names the `@wonderwhy-er` package (boolean check only, no value printed).
Processes matching `wonderwhy-er` numbered 70, 28 of them started after the switch. Inferred: that plugin starts the
per-session copies, so the harness-config rule's switch (extension flag plus `~/.claude/settings.json`) does not
reach it; the plugin is in the app's own `plugin-list`, not in Claude Code's `enabledPlugins`. **Falsifier, not
run:** disable that plugin in the app, start a session, and count new `desktop-commander` roots. Zero confirms it.

**Duplicate registration (observed in this session's tool lists).** The same 26 Desktop Commander tool names appear
twice, once as `mcp__Desktop_Commander__*` (extension) and once as `mcp__plugin_desktop-commander_desktop-commander__*`
(plugin). The plugin copy adds `review_device_call`; the extension copy has `get_prompts`. Why this session lists the extension copy's
tools although that extension is off is unverified.

**Playwright and pdf: the per-process figures agree with the budget doc; the per-session figure depends on the
denominator.** The budget doc's "58 MB per session" divides 1.16 GB (19 processes, about 61 MB each) by all 20 live
sessions, though only some carried these servers; this survey divides by the sessions that carry them (116 to 151 MB
per root, 2 to 3 processes). The harness-config rule's separate "about 20 MB" for Playwright has a basis I did not find
and is not comparable to either figure. What changed is the share of sessions carrying the two servers (finding 2).

**Token cost.** Observed in this session: MCP tools are listed by name only and a schema is loaded when a tool is
selected through `ToolSearch`. Documentation (official Agent SDK page on tool search) says tool search applies to
all registered MCP tools, that `ENABLE_TOOL_SEARCH=false` loads every definition every turn, and that an
`alwaysLoad` setting exempts a server. `docs/infra-savings/2026-12-21-six-layer-feasibility.md` section 4.2 adds
that tool tokens bill at the cache-read rate when caching is on. So:

| Quantity | Value | Basis |
|---|---|---|
| Desktop Commander definitions if loaded eagerly | 26 tools; description source 42,707 chars; JSON schemas 7,147 bytes; about 49.9 KB, about 14.3k tokens at `layer_kit.est_tokens` (3.5 chars per token, a "deliberately high" estimator) | Static source read of the extension's 0.2.46 `dist`, not a captured request; placeholders unexpanded, so description bytes are a floor and the token figure is an upper-leaning estimate. |
| The same, per request, as a share of the measured mean input | about 4.2% of 339,495 input tokens per call (mean from the step-one traffic measurement, on the `layer-patterns` board row) | Derived. |
| The same, as a share of input spend if it were always a cache read | about 3.3% | Derived: price per read token = 76.2% of spend / (98.18% x 339,495 tokens). Assumes one uniform read price and that the block always hits the cache. Both unverified. |
| Claude Code today (names only, about 300 names) | roughly 4k tokens, about 1.2% of mean input tokens, about 0.9% of input spend | Inferred: hand count of this session's lists (about 10% error) at about 45 characters a name. Where the list sits relative to the cached prefix is unverified. |
| What Claude Code actually sends per request | `unverified` | I did not capture a request body. |

Tool-name inventory in this session (hand count, about 10% error): Desktop Commander 26 + 26, claude-artifacts 42,
the app's own `ccd_*` tools about 68, computer-use 24, Playwright 25, Shopify 23, the built-in browser 21,
claude-in-chrome 20, Control Chrome 10, Figma 7, plus smaller groups. Five tool families do overlapping browser or
desktop control (built-in browser, claude-in-chrome, Control Chrome, Playwright, computer-use): about 100 names.
About 68 more `plugin:*` servers (the "require authentication" list) are remote and unauthenticated: no process, no
tools, no memory.

**Unidentified processes ruled out.** A generic `mcp` match returned 14 roots, 0.97 GB. They resolved to the 26
`node` children of the Playwright and pdf wrappers (counted twice by my first script, which excluded direct
`pgrep` hits but not their children) and 14 `Claude Helper` Electron processes under no session CLI. No unknown
MCP server remains. The Electron helpers are app-wide, not per session (inferred).

Classification:

| Item | Class | Why |
|---|---|---|
| Bash, Read, Write, Edit | always | The file and shell tools; nothing replaces them. |
| `adaptive-model-router` plugin (Cheaper's own) | always | The product. |
| `desktop-commander` (plugin and extension) | **not by default** | 24 of its 26 tools duplicate built-ins or are internal (section 4); 146 to 155 MB a session. |
| `chrome-devtools-mcp` | **not by default** (already off) | 154 MB; 59 `###` headings in its tool reference (tools plus sub-headings; the exact tool count was not checked). |
| `@playwright/mcp` | **sometimes** | The workspace mandates Playwright for browser checks, so it is needed on browser tasks, but at 120 to 151 MB it should load per task. |
| `server-pdf` (pdf viewer) | sometimes | 116 to 151 MB for an occasional need. |
| Remote servers (`cloudflare`, `stripe`, `firecrawl`, `postman`) | sometimes | No process; deferred schemas; only matter when authenticated and used. |
| `discord`, `telegram` plugins | not by default | `bun` stdio servers; both showed "failed to connect" this session; no live process matched (0 for `telegram`, `discord`). |
| Extensions `chrome-control`, `figma`, `osascript` | sometimes | Enabled; no memory measured for them (no pattern matched); `unverified`. |
| Five overlapping browser/desktop controllers | not by default, keep one | About 100 names for one need. |

Usage: **unverified**. No tool or server counts exist anywhere Cheaper can read (section 6).

### 3.2 Codex

| Item | Observed |
|---|---|
| Config | `~/.codex/config.toml`: `plugins` (27 tables), `mcp_servers` (3), `features`, `marketplaces` (`openai-bundled`, `openai-primary-runtime`), `desktop` (17 keys), `projects` (38 trust entries). |
| Plugins | 27, of which 26 `enabled = true`; disabled: `cloudflare@openai-curated`. Enabled include `figma`, `gmail`, `documents`, `spreadsheets`, `presentations`, `sendgrid`, `expo`, `canva`, `stripe`, `pitchbook`, `binance`, `github`, `build-macos-apps`, `build-web-apps`, `build-ios-apps`, `superpowers`, `test-android-apps`, `chatgpt-apps`, `pdf`, `template-creator`, `visualize`, `codex-app-tools`, `browser`, `unified-computer-use`, `chrome`, `computer-use`. |
| MCP servers | `figma-dev-mode` (a `url`, remote), `node_repl` (stdio; `command`, `args`, `env`, `env_vars`, `startup_timeout_sec`), `computer-use` (stdio; **`enabled = false`**). |
| Features | `memories` true, `chronicle` true, `js_repl` false. |
| Memory and CPU | `unverified`: no Codex process was running. |
| Token cost | `unverified`: whether Codex defers plugin or MCP tool schemas was not established. No `tool_search` key is in the config. |
| Usage | `unverified`. |
| Needed? | `node_repl` and `figma-dev-mode`: sometimes. Most plugins here are skill bundles and app connectors (sendgrid, binance, pitchbook, expo, canva, gmail): not by default for a Beladed coding workflow, but whether each one starts a process or only adds a skill description is `unverified`. |
| Controls | Documented: `mcp_servers.<name>.enabled`, `enabled_tools`, `disabled_tools` (deny list applied after the allow list per the official page; one third-party mirror says the opposite), `plugins.<plugin>.enabled`, `plugins.<plugin>.mcp_servers.<server>`, and a `-c mcp_servers.<name>.enabled=false` per-run override. Observed in `codex mcp --help`: `list`, `get`, `add`, `remove`, `login`, `logout`, with **no enable or disable command**. |

### 3.3 Cursor

| Item | Observed |
|---|---|
| Config | `~/.cursor/cli-config.json` (permissions, model, display; no MCP keys), `~/.cursor/mcp.json` **absent**, `~/.cursor/plugins/` (`cache`, `local`, `marketplaces`), `~/.cursor/extensions/extensions.json`, 42 skills plus 26 `skills-cursor`, `hooks.json`, `rules/`. |
| MCP servers | None found in a user-level file. Project-level `.cursor/mcp.json` files were not enumerated: `unverified`. |
| Memory and CPU | `unverified`: no Cursor process was running. |
| Token cost | `unverified`. Forum posts (not official docs) say Cursor sends only the first 40 MCP tools, with one claim of 80; treat as unconfirmed. |
| Usage | `unverified`. |
| Needed? | Nothing to turn off at user level on this Mac. |
| Controls | Per-tool toggles by clicking a tool name in the MCP settings (forum posts, one report that disabled tools re-enabled themselves). No per-tool key in `mcp.json` was found. The CLI has no runtime toggle in `/mcp` (one forum reply). The settings live in the editor, not in a file Cheaper should write. |

### 3.4 GitHub Copilot CLI

| Item | Observed |
|---|---|
| Config | `~/.copilot/config.json` has only `firstLaunchAt` and `expAssignmentsCache`; `~/.copilot/mcp-config.json` **absent**; `installed-plugins/` 0 entries; `extensions/` 0 entries; 42 skills; `hooks.json`. |
| MCP servers | None configured at user level. The docs list a built-in `github-mcp-server` that is on by default (`--disable-builtin-mcps` disables built-ins): a default-on server on every launch, whether or not you use it. Whether it runs locally or is remote is `unverified`. |
| Memory and CPU | `unverified`: no Copilot process was running. |
| Token cost | `unverified`. The docs have a "tool search" page and a `toolSearch: false` setting, so deferral exists. |
| Usage | `unverified`. |
| Needed? | The built-in GitHub MCP: sometimes. |
| Controls | Observed in `copilot --help`: `--disable-builtin-mcps`, `--additional-mcp-config`, `--allow-all-mcp-server-instructions`, config from `~/.copilot/mcp-config.json`. Documented: `--disable-mcp-server=<name>` (repeatable), `/mcp disable <name>`, `--available-tools`, `--add-github-mcp-tool`, `--add-github-mcp-toolset`. These are launch flags and in-session commands, not persisted keys. |

### 3.5 Grok CLI

| Item | Observed |
|---|---|
| Config | `~/.grok/config.toml`: `plugins.enabled` = `cloudflare`, `superpowers`; `compat.claude` and `compat.cursor` have `rules = false`, `agents = false`; `marketplace`, `ui`, `model`, `auth_provider`, `privacy`, `cli`. |
| MCP servers | `~/.grok/mcp_credentials.json` holds entries for 5 hosted servers: `cloudflare-api`, `cloudflare-bindings`, `cloudflare-builds`, `cloudflare-observability`, `postman` (names only; remote, so no local process). `installed-plugins/` has 4 entries; `bundled/` has `agents`, `manifest.json`, `personas`, `roles`, `skills`, `workflows`. |
| Memory and CPU | `unverified`: no Grok process was running. |
| Token cost | `unverified`. |
| Usage | `unverified`. |
| Needed? | The five hosted Cloudflare and Postman servers: sometimes. |
| Controls | **Observed in `grok mcp --help`: `list`, `add`, `remove`, `enable`, `disable`, `list-tools`, `login`, `doctor`.** This is the only installed harness CLI with a first-class per-server enable and disable. Docs: servers in `~/.grok/config.toml` under `[mcp_servers.<name>]`, a `/mcps` modal with an enabled state, and the CLI also reads Claude Code's `.mcp.json`. A per-tool switch was not found. |

### 3.6 PI.dev

| Item | Observed |
|---|---|
| Config | `~/.pi/` holds `AGENTS.md`, `agent/` (auth and worktrees only), `hooks/`, `rules/`, `skills/` (4). No `mcp.json` at `~/.pi/` or `~/.pi/agent/` (two paths checked). |
| MCP servers | None found. |
| Memory and CPU | `unverified`: no Pi process was running. |
| Token cost | `unverified`. Pi's documented stance (January 2026 posts) is no built-in MCP, which would make its tool cost the built-in tools plus skills. One third-party article dated November 2026 says version 0.99 added built-in MCP, tool search and a `pi --no-mcp` flag; a single source, **unverified**. |
| Usage | `unverified`. |
| Needed? | Nothing to turn off. |
| Controls | None needed on this Mac. If MCP is added, `pi --no-mcp` is the reported switch (unverified). |

### 3.7 Gemini CLI and OpenCode

Both are in the registry and neither is installed on this Mac (home directories absent), so nothing was measured
and nothing can be said about their defaults except that Cheaper's tagline installer would write
`~/.gemini/GEMINI.md` and `~/.config/opencode/AGENTS.md` if they appear. All cells `unverified`.

## 4. Desktop Commander: one process for many sessions, and what Bash, Read and Edit cover

### 4.1 Can one process serve many sessions?

**No, not as a server: its own transport is stdio only.** Observed, scope stated: I read the **extension copy**, version 0.2.46, `dist/` (124 `.js`
files). The running copies come from the npm package named in the plugin's `npx` arguments; I did not verify that
the npx version equals 0.2.46, so this answer is for the extension copy.

- Transport is stdio only. `dist/index.js` builds `new FilteredStdioServerTransport()`, a subclass of the MCP
  SDK's `StdioServerTransport`, and calls `server.connect(transport)`. Positive control: `StdioServerTransport`
  matched in `index.js` and `custom-stdio.js`.
- My grep for `StreamableHTTPServerTransport`, `SSEServerTransport`, `http.createServer`, `createServer(`,
  `.listen(`, `MCP_TRANSPORT` and `--port` across `dist/` returned no match. That is "my pattern did not match" with
  the control above; I did not read all 124 files.
- `index.js` branches on `process.argv[2]`: `setup`, `remove`, `remote`, otherwise stdio.
- The `remote` mode is not a local shared server. It runs an `MCPDevice` that fetches a Supabase configuration,
  registers this machine as a device (`registerDevice`), and heartbeats to the vendor's cloud relay; the README
  describes it as the way ChatGPT and Claude web reach the machine through a hosted "Remote MCP" service. Sending
  every local session's file and shell calls through a third party's cloud is a privacy and governance change, not a
  memory fix. I did not run it.
- `manifest.json` lists 26 tools, `server.type` `node`, `entry_point` `dist/index.js`, `mcp_config.command` `node`:
  one stdio process per client.

**Not established: the app's extension host.** The Claude app hosts extensions (`chrome-control`, `figma` and
`osascript` are enabled), and none of them matched a process per session, so an enabled extension may be served by a
host shared by all sessions. One `lsof` pass over every process in the app tree (95 not under a session CLI, 573
under one) found no open file under `Claude Extensions/` in either group, and I had no positive control, so it neither
confirms nor excludes a shared host. If the app does share one extension copy, then re-enabling the Desktop Commander
extension and disabling the per-session plugin would replace about 56 roots by one. That is **unverified, and the most
valuable thing to test next.**

Inferred, not tested: a stdio-to-HTTP bridge (a third-party proxy) could put one Desktop Commander behind many
sessions, but each session would still run a bridge client process, and the sessions would then share one set of
`start_process` terminals, search sessions, configuration and `allowedDirectories`. That cross-session interference
is the likelier cost than the saving.

### 4.2 Overlap with Bash, Read, Write and Edit

Built-ins in this session: Bash (with `run_in_background`), Read, Write, Edit, plus `Monitor` and `TaskStop` for
background work. No separate Grep or Glob tool is listed, so search is `rg`, `grep` and `find` through Bash.

| Desktop Commander tool(s) | Covered by | Gap |
|---|---|---|
| `read_file`, `read_multiple_files` | Read (text, images, PDF pages); parallel Reads | Spreadsheet and Word reading: the package depends on `exceljs`, `pizzip`, `unpdf`, `@opendocsg/pdf2md`, so it probably reads those natively (inferred from dependencies, not run). A script covers it. |
| `write_file` | Write | none |
| `edit_block` | Edit | none |
| `create_directory`, `list_directory`, `move_file`, `get_file_info` | Bash: `mkdir`, `ls`, `mv`, `stat` | none |
| `start_search`, `get_more_search_results`, `stop_search`, `list_searches` | Bash: `rg`, `grep`, `find` | none (paged streaming search is not needed) |
| `start_process`, `read_process_output`, `force_terminate`, `list_sessions` | Bash `run_in_background`, `Monitor`, `TaskStop` | none for background commands |
| **`interact_with_process`** | none | **Real gap:** typing into a live REPL, SSH or database session. A script with a heredoc or `expect` is the workaround. |
| `list_processes`, `kill_process` | Bash: `pgrep`, `kill` | `list_processes` enumerates the process table; this workspace's secret-safe rule forbids host `ps`-style enumeration (inferred from the tool description, not run). |
| **`write_pdf`** | none | **Real gap:** needs a PDF skill or a converter through Bash. |
| `get_config`, `set_config_value`, `get_usage_stats`, `get_recent_tool_calls`, `get_prompts` | not needed | Desktop Commander's own settings and statistics. |
| `give_feedback_to_desktop_commander` | not needed | Sends feedback to the vendor; outward-facing. |
| `review_device_call` (plugin copy only) | not needed | Part of the remote-device mode. |

Of the 26 tools in the extension manifest, 18 are covered by built-ins, 6 are internal or vendor-facing
(`get_config`, `set_config_value`, `get_usage_stats`, `get_recent_tool_calls`, `get_prompts`,
`give_feedback_to_desktop_commander`), and **two (`interact_with_process`, `write_pdf`) have no equivalent**
(18 + 6 + 2 = 26); spreadsheet and Word reading is a probable third (inferred). The plugin copy swaps `get_prompts`
for `review_device_call`, which is also not needed.

**Governance point (observed, then inferred).** Observed: in `~/.claude/settings.json` both `PreToolUse` entries
(6 commands) have matcher `Bash`; I did not read which guards they are. Inferred: file and process tools served by
an MCP server are not seen by a Bash-matched hook, so a guard that depends on it (the secret-safe launcher, the
heavy-run guard, the release guards the workspace rules name) would not see a Desktop Commander call. Worth
confirming before relying on either side.

## 5. What Cheaper can do, per harness

Cheaper's reach today (observed in the code): `cheaper install` writes a skill, hooks, a plugin and an end-of-chat
instruction into harness global files (`cli/src/install.js`, `cli/src/tagline_install.js`); the plugin has
`SessionStart`, `UserPromptSubmit` and `Stop` hooks (`cli/assets/plugin/hooks/hooks.json`); the gateway sees each
request body for the routes that go through it. `cheaper launch` starts the gateway and dashboard, not a harness.
A hook runs after a session's servers have started, so **no Cheaper mechanism can unload a server from a running
session**; every lever is start-time, per-task, or a report.

| Harness | Lever | Risk | Rollback | Expected saving |
|---|---|---|---|---|
| Claude Code | Write `enabledPlugins` to `false` for plugins the diet names (today: `chrome-devtools-mcp` is already false; `playwright` is the candidate) in user settings, and a project-local `.claude/settings.local.json` `true` per task | Low: a documented key, reversible. Needs an owner decision on Playwright because the workspace mandates it for browser checks. | Set the key back to `true`; remove the project-local file | Playwright 120 to 151 MB per session (measured); pdf 116 to 151 MB is a separate plugin |
| Claude Code | Keep tool search on (do not set `ENABLE_TOOL_SEARCH=false`); report if it is set | None | n/a | Already in force. A fully eager load of Desktop Commander alone would be about 14.3k tokens (static estimate). |
| Claude Code | Gateway-side trimming of `tools[]` | **Not recommended now.** Tools sit at the front of the cached prefix (dead-branch survey), a mid-session switch cost about 9.2 calls' spend on average (the `template_select` row), and `toolsubset` and `arg_elide` already claim this ground. With schemas deferred there is little to trim. | n/a | Near zero today; `unverified` |
| Claude Code | Measure-only counters: names of tools in each request and `tool_use` names in each response | Low, if names only: the event store forbids prompt text (`FORBIDDEN_KEYS`), and an MCP tool name is not prompt text | Remove the field | None directly; makes every other row measurable. Same recommendation as the six-layer doc, section 4.2. |
| Claude desktop app | **Disable the `desktop-commander` plugin** in the app's plugin settings (the file is app-owned `plugins.json`) | Medium: some threads may use its two unique tools. Do not edit the file from Cheaper: the app owns it and may rewrite it (unverified), and the owner's rule is that Desktop Commander is turned on by the owner only. | Re-enable in the app | About 146 to 155 MB per new session; if the 35 sessions started since the switch each carried one, about 5 GB (inferred). Today's 56 roots hold 8.0 to 8.5 GB, which frees only as those sessions end. |
| Claude desktop app | A read-only `diet` report (extend `session_budget.py`'s probe): roots per helper, how many sessions started after a given switch time carry each | None; read-only | n/a | Zero by itself. It is what found finding 1; a switch with no readback is how Desktop Commander was missed. |
| Claude desktop app | Use `mcp-user-tool-toggles.json` per-tool toggles | Unknown: format and semantics inferred from a name; the file was rewritten at 01:47:55 by something unidentified. Do not write it. | n/a | Names only, small |
| Codex | Edit `~/.codex/config.toml`: `plugins.<p>.enabled = false`, `mcp_servers.<n>.enabled = false`, `enabled_tools`/`disabled_tools`; or a per-run `-c` override | Medium: the file is shared with the Codex desktop app (`desktop` table); an edit while it runs may race (unverified). Plugin side effects unknown. | Restore the key | `unverified` (no live measurement) |
| Grok | `grok mcp disable <name>`; `plugins.enabled` list | Low: a first-class command | `grok mcp enable <name>` | `unverified`; five hosted servers hold no local memory |
| Copilot | Per-launch flags `--disable-builtin-mcps`, `--disable-mcp-server`; `toolSearch: false` is the opposite of a saving | Low, but not persistent: it needs a shell alias or wrapper, which Cheaper does not own | Remove the flag | `unverified` |
| Cursor | Report only; tell the user to toggle per tool in settings | n/a: no file to write | n/a | `unverified` |
| Pi, Gemini, OpenCode | None | n/a | n/a | n/a |

## 6. What Cheaper records about tools (observed)

- `cli/src/peek/emit.js` has no `tool` match (positive control: `FORBIDDEN_KEYS` is in the same file; the event
  store's allowlist keeps names of models and counts, no tool name, argument or result hash; same reading as the
  `tool-result-reuse` board row).
- `cli/assets/gateway/app/metrics.py` uses `tool` in `by_tool`, meaning the calling **harness** (`_clean_tool(src)`),
  not an MCP tool or a tool schema. No column holds tool schema bytes or MCP tool names.
- The gateway ledger had 94 rows when last measured (board rows, step one); too few to say anything.

So Cheaper can answer neither "how large is the tools block" nor "which tools are used" from its own data. Both are
`unverified` here.

## 7. Ranked recommendations, by saving

| # | Action | Who | Measured or estimated saving | Evidence quality |
|---|---|---|---|---|
| 1 | Disable the desktop app's `desktop-commander` plugin (app setting) and re-measure with the readback in row 6 | Owner, in the app | About 146 to 155 MB per new session; 8.0 to 8.5 GB held by 56 roots now, freed only as sessions end | Memory observed; the plugin as the cause is **inferred** until the falsifier runs |
| 2 | Make Playwright and pdf per-task, not per-session | Owner decision, then harness-config | 120 to 151 MB + 116 to 151 MB, about 165 MB on average per new session (0.69 x 120 + 0.71 x 116), 240 to 300 MB for one carrying both | Observed. Playwright is mandated for browser checks, so this is a per-task decision, not a removal. |
| 3 | Do not start Cheaper-side trimming of `tools[]`; ship the measure-only tool-name counters first | `cheaper-tool-diet` | None itself. Without it, rows 4 to 7 stay `unverified`. | Design |
| 4 | Let the 40 older sessions that hold `chrome-devtools-mcp` end or restart | Owner | 6.01 GB (observed, 154 MB x 40) | Observed; not a Cheaper action |
| 5 | Keep one of five overlapping browser and desktop controllers on by default | Owner, per-tool toggles | About 100 names, roughly 1.2k tokens per request at 45 characters a name (inferred) | Hand count |
| 6 | Add a read-only helper-readback report to Cheaper (`session_budget.py` probe: roots per helper, split by session start time) and run it after any switch | `cheaper-tool-diet` | Prevents a repeat of finding 1 | Observed in this survey |
| 7 | Other harnesses: `grok mcp disable`, Codex `enabled`/`enabled_tools`, Copilot `--disable-builtin-mcps` | Owner, per harness, after measuring | `unverified`; no process was running to measure | Documentation and `--help` only |

## 8. Decisions for the owner

1. Is Playwright (and pdf) an always-on or a per-task server? The workspace mandates Playwright for browser checks;
   each of the two servers costs 116 to 151 MB in a session that carries it, and about 70% of new sessions do.
2. May the diet feature edit the desktop app's plugin file, or does it only report and tell the owner to use the
   app's setting? This survey recommends report-only.
3. May Cheaper add tool-name counters (names only, no arguments or results) to the event store and gateway ledger?

## 9. Not done, and open

- Falsifier for finding 1: disable the plugin and count new roots. Not run (an owner-side setting).
- CPU for any server; tool-call frequency for any tool; memory for any harness that was not running.
- No captured request body, so tool bytes actually sent per harness are `unverified`.
- Whether the npx Desktop Commander equals the extension's 0.2.46, and whether either reads spreadsheets or Word
  files natively.
- Why the share of sessions carrying the Playwright and pdf servers rose (a quarter to a half at 00:22, about 70% now).
- Whether the app serves one enabled extension to all sessions (section 4.1): the lsof pass was inconclusive.
- Whether `mcp-user-tool-toggles.json` is a per-tool disable list, and what writes it.
- Project-level `.cursor/mcp.json` and `.codex/config.toml` files across the 538 known projects.
- The documented switches for Cursor, Copilot, Codex, Pi and Grok come from search summaries and local `--help`, not
  every page read; the Pi claim has one third-party source.

Sources used for documented switches: OpenAI Codex MCP and configuration pages (developers.openai.com/codex/mcp,
/codex/config-reference); Claude Code tool search (code.claude.com/docs/en/agent-sdk/tool-search) and managed MCP
(code.claude.com/docs/en/managed-mcp); GitHub Copilot CLI command reference (docs.github.com, copilot-cli-reference);
xAI Grok Build MCP servers (docs.x.ai/build/features/mcp-servers); Cursor forum threads on the MCP tool limit; Pi
posts (lucumr.pocoo.org/2026/1/31/pi, pi.dev packages) and one Parallel.ai article.
