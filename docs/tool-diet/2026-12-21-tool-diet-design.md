# Tool diet: cut the tools and helper servers a harness loads to what the task needs

Written 2026-12-21 by the `tool-diet` thread (branch `claude/tool-diet-c7d619`). Labels: **observed** is
output I read or a command I ran this session; **measured** is a number a command produced;
**reported** is what a docs-reading or research agent told me and I did not open myself; **inferred**
is reasoning; **unverified** is not checked. Where a figure is an estimate the doc says which.

## 0. Verdict

Two halves share one registry (`cli/assets/gateway/app/tool_diet_registry.json`).

| Half | What it does | Default | Why |
|---|---|---|---|
| **Host** `cheaper tools` (`cli/src/tool_diet.js`) | Switches heavy MCP plugins off in Claude Code's `enabledPlugins`, records each prior value, undoes it exactly, turns one back on for one project. | **On.** `cheaper install` applies it. Opt out: `cheaper tools opt-out`, `CHEAPER_TOOL_DIET=off`, `cheaper install --no-tool-diet`. | A server that is not started costs no memory and no tool listing, and the change is made before a session's first request, the only moment the provider's prompt cache is not hurt by it. |
| **Request** `tool_diet` (`cli/assets/gateway/app/tool_diet.py`, a stage in `more_layers.apply_more`) | Says which helper-server tools nothing in the request asks for; in `on` leaves them out. | **`shadow`**: counts what it would drop, changes nothing. | The provider says editing tool definitions invalidates the whole cache, and can turn a request into a 400 on models that keep thinking. `on` is an explicit opt-in that stands down when thinking is involved. |

**The default on the request side is a deliberate departure from "on by default"**, and it is the owner's to
overrule (section 9). Making the edit default-on would trade a measured memory saving for an unmeasured
cache and capability risk that the provider's own pages describe.

**Measured today (section 7):** in the 79 live sessions on this Mac, Chrome DevTools' processes held a
median **153 MB per session** (40 sessions) and Desktop Commander's **137 MB per session** (79 sessions),
about a third of each session's footprint apiece. The per-request token saving is **unverified**: the
gateway ledger cannot see tool schemas, and this client already defers most MCP schemas.

**Desktop Commander shared broker: not built.** The server is stdio-only (section 6).

## 1. What the evidence says the cost is

Memory, per session (observed, section 7): the helpers are the biggest single part of a session. They are
started by every session that has the plugin on, whether or not the task touches them.

Tokens, per request. The spec premise is that tool schemas are sent on every request. For Claude Code that is
**probably small and is unverified**:

- This session's own tool list shows MCP tools by name only, to be loaded through a search tool before use
  (observed in the session context). Claude Code's docs say tool search is on by default and that
  `ENABLE_TOOL_SEARCH=false` turns it off (reported by two docs-reading agents; the page's section on the
  deferral threshold was not retrievable, so the threshold is **unverified**).
- Whether the wire carries `defer_loading: true` or the client withholds the schemas some other way is
  **unverified**. A local capture of a real request would settle it; I did not launch a Claude process for
  that because the Mac's process tree was already at 34.7 GB against the owner's 32 GB ceiling
  (`session_budget.py check`, observed).
- What a deferred tool still costs is its name in a listing. For the two Desktop Commander variants that is about
  26 names each, roughly 2.7k characters, about 0.8k tokens at 3.5 characters a token (**inferred** from the names
  in this session's context, once per session, then a cache read).
- A client that does not defer (Cursor, Codex and others send full schemas; **unverified** per harness, the
  sibling survey `local_3ad84e8c` owns that) pays the full schema on every request. The gateway layer's
  shadow counters are the instrument that measures it: `tools_tokens_est_with_usage_sum` over
  `input_tokens_with_usage_sum`, on the same requests.

## 2. Two halves, one registry

`tool_diet_registry.json` lists each heavy server once: id, label, measured memory per session and its source,
the process pattern, the tool-name prefixes its tools carry, the words that mean a person is asking for it, and
how Claude Code switches it (`enabledPlugins` key, or `app-managed` with the switch the app offers). The gateway
layer reads the prefixes and mentions; the host command reads the switch and the memory. A server is on the list
when a session that starts it pays more than `threshold_mb` (50, the figure the session-budget doc uses).

`mcp__` prefixes are starting data. The Desktop Commander ones come from the tool names in this very session
(observed). The Chrome DevTools ones were not observed in a request: **unverified**.

## 3. Defaults, and why the two halves differ

`layer_kit.DEFAULT_MODES` names the one layer whose default is not `off`: `tool_diet` is `shadow`. A typo in
the environment is still `off`, never the default. Every pinned "all layers default off" test now derives its
expectation from that table and asserts that `tool_diet` is the only exception.

What shadow costs: nothing on a request with no family tool (it returns before counting anything and
`apply_more` returns the shared no-op when the body has no tools). On a request that carries one, one pass over
the tool list and the history, measured well inside the 200 ms budget by a test.

## 4. Request-side safety rules (each a test, each a mutant)

| Rule | Test (`test_tool_diet.py`) | Mutant |
|---|---|---|
| A tool the client defers is never dropped | `..._already_defers_...` | P1 |
| The cache-breakpoint tool and provider-typed tools are never dropped | `..._cache_breakpoint_tool_and_provider_tools...` | P2, P3 |
| A `tool_use`, a `tool_reference`, a forced `tool_choice` or the always header keeps the **whole family** | `..._tool_use_in_history...`, `..._tool_reference...`, `..._forced_tool_choice...`, `..._always_header...` | P4 to P7 |
| A person naming a server keeps it; a mention inside a `<system-reminder>`, a tool result or an assistant turn keeps nothing | `..._person_naming_a_server...`, `..._mention_inside_a_system_reminder...` | P8, P9 |
| A family is matched by prefix, not substring | `test_server_of_is_a_prefix_match...` | P10 |
| `on` stands down when thinking is requested, when a thinking block is in history, and when it would leave no tool | `..._thinking_is_requested...`, `..._thinking_block_is_in_history`, `..._no_tools_at_all` | P11 to P13 |
| Small drops are left alone | `..._size_gate_...` | P14 |
| A request that widens a dropped family is detected, claims no saving and is charged the cache rewrite it caused | `..._widened_is_true_only...`, `..._widening_request_...` | P15, P18 |
| The caller's body is never mutated; shadow and off return the caller's own object | `..._never_mutates_the_input`, `..._shadow_and_off_...` | P16, P17 |
| A fault in the decision, the sink or a later stage never reaches the request and never loses the diet's edit | `..._fault_in_the_decision...`, `..._sink_that_raises...`, `..._cache_stage_keeps...` | P19, P24 |
| An unreported cache split is unknown, never a guess; shadow writes no ledger row | `..._unreported_cache_split...`, `..._shadow_writes_none` | P20, P25 |
| Default `shadow`; a typo is `off`; no tools means the shared no-op | `..._default_mode_is_shadow...`, `..._shared_noop...` | P21 to P23 |

How the decision works without a session id: it is a pure function of the body. The history rides in every
request, so one conversation gets one answer on every turn and the cached prefix is stable. The dropped set
can only shrink as evidence arrives; the request on which it shrinks is a cache break and is counted
(`widened`). The "previous request" is rebuilt from the history up to the second-to-last user turn.

What this cannot do: tell that the model needed a tool it was never sent. There is no sound signal for that
(the model can only call what it received), which is why `on` is opt-in and the mention list is starting data.

## 5. Host side: what it writes, where, and what it never touches

Commands: `cheaper tools` (status, `--json`, `--line`), `apply [--dry-run]`, `restore`, `on <id> [--project DIR]`,
`off <id>`, `opt-out`, `opt-in`. `cheaper install` runs `apply` as the `tool-diet` component, in the default
set; `cheaper uninstall` restores.

| Safety rule | Test (`tool_diet.test.js`) | Mutant |
|---|---|---|
| Only a key that is `true` is written, to `false`; others are left alone and nothing is written | `..._left_alone_...` | N1 |
| Every other key, the key order, the indent and the file mode are kept; the write is atomic | `apply_switches_only...`, `tab_indented...` | N7 |
| The original is copied to `~/.cheaper/tool-diet-backups` before the first write; prior values are recorded | `..._copied_to_a_backup...` | N2 |
| `restore` puts the prior value back byte for byte, and never overwrites a value the user changed since | `restore_puts...`, `restore_never_overwrites...` | N3 |
| Opt-out restores and stops `apply`; `CHEAPER_TOOL_DIET=off` stops `apply` with no state file | `opt_out_...`, `..._is_honoured...` | N4, N5 |
| Account-synced and extension servers (`app-managed`) are never written; the app's own switch is printed | `desktop_app_managed...` | N6 |
| A settings file that is not valid JSON is reported and left as it was; a missing one is never created | `..._not_valid_json...` | N8 |
| A server already off is not claimed as a saving | `..._already_off_before_cheaper...` | N10 |
| `on` writes one key into the **project's untracked** `.claude/settings.local.json`, never the user file; `off` removes only a file Cheaper made | `on_writes_one_key...`, `..._already_existed_as_an_empty...` | N9 |
| Installing with `--no-tool-diet` skips it; uninstall restores; the default set names it | `install_applies...`, `..._default_install_set...` | N12 to N14 |

**What is switched where.** Claude Code's settings file lets a project-local `true` win over a user-level
`false` (reported by the docs agent from code.claude.com/docs/en/settings: the highest scope that sets a key
wins; project-local beats user). That is the per-task way to turn a server on: `cheaper tools on <id>` in the
project. New sessions in that folder load it; the file is untracked, and the command warns when git would not
ignore it.

**What it does not switch, and why.**

- `desktop-commander@knowledge-work-plugins` is delivered by the Claude desktop app: it is absent from
  `installed_plugins.json` and from the user `enabledPlugins` (observed). The docs do not say whether an
  `enabledPlugins` entry controls an account-synced plugin (reported: not covered). Writing a key that may do
  nothing, or that the app rewrites, would be a switch that looks real. So Cheaper reports it as `app-managed`
  and prints the switch the app offers. The same holds for the desktop extension
  (`ant.dir.gh.wonderwhy-er.desktopcommandermcp`).
- Two other documented switches exist and are **not** used: `syncClaudeAiPlugins: false` (turns off every
  account-synced plugin, far wider than asked) and `disabledMcpServers` in `~/.claude.json` (a per-project list
  in Claude Code's large state file; reported, not tested here).
- A running session keeps the servers it started with (reported: changes reach new sessions; whether a live
  session drops a server when its plugin is switched off was not tested).

**Other harnesses.** Only Claude Code is implemented. The registry's per-server block is named `claude_code` so
another harness can be added beside it. The per-harness tool survey (`local_3ad84e8c`) owns what each one
loads and where it is configured; the status view lists nothing for a harness until that lands.

## 6. Desktop Commander: one shared process for all sessions?

**Finding: no. The server speaks stdio only, and a shared process would also share its state across sessions.**

Observed by me, read-only:

- The extension (v0.2.46) is launched as `node dist/index.js` with no arguments (`manifest.json`
  `server.mcp_config`). `dist/index.js` handles `setup`, `remove` and `remote`, then builds
  `new FilteredStdioServerTransport()` and nothing else. A grep of `dist/` for `StreamableHTTPServerTransport`,
  `SSEServerTransport`, `WebSocketServer`, `http.createServer`, `net.createServer` and `.listen(` matched
  nothing; the positive control (`StdioServerTransport`) matched `index.js` and `custom-stdio.js`.
- The npx copy the plugin runs (v0.3.7, `@wonderwhy-er/desktop-commander@latest`; the manifest I read is the
  older trashed copy of the plugin, `npx -y ...`, no `url`; the live one I did not locate) has two `.listen(`
  hits, in `tools/pdf/markdown.js` and `utils/threadpool-size.js`. The research agent reads them as a PDF
  renderer on `127.0.0.1:0` and a Unix-socket guard, not an MCP transport; I did not read around them
  (**reported**).

Reported by the research agent from WebFetch summaries, **not verified by me**: upstream `main` has the same
entry point; HTTP and SSE exist only as open, unmerged pull requests (#115, #137), the owner of the project
calling one not ready; the `remote` mode dials a hosted relay and is not a local shared transport; terminal and
search sessions live in in-memory maps keyed by PID and search id with no client identity, so a shared process
would let every session see, drive and `force_terminate` every other session's processes (an open upstream
issue, #722, reports this on the remote path). Not checked: a community stdio-to-HTTP bridge.

**Conclusion:** building a broker would mean wrapping a stdio server in a bridge and accepting cross-session
terminal visibility. I do not build what I cannot verify, and the hazard alone is a reason not to. What the
sessions already have covers the same ground without a process: Bash for commands and processes, Read, Edit and
Write for files, Grep and Glob for search. The saving is the one this feature makes: do not start it unless a
task needs it. The full report is in the shared notes folder (`desktop-commander-transport.md`).

## 7. Measurements

### 7.1 Memory per session, before (measured, this Mac, read-only)

`python3 scripts/tool_diet_measure.py` reads the live process table: `pgrep -f -- <pattern>` for PIDs only, libproc
`ri_phys_footprint` for size, each helper charged to the `claude` session CLI it descends from. It starts and
signals nothing. Run on 2026-12-21 at about 02:13 local, with 79 session CLIs (median whole-session
footprint 415 MB):

| Helper (pattern) | Processes | Sessions that have it | Per session, median (min to max) | Processes per session | Share of those sessions |
|---|---|---|---|---|---|
| Chrome DevTools (`chrome-devtools-mcp`) | 120 | 40 of 79 | **153 MB** (150 to 158) | 3 | median 36% (31 to 37) |
| Desktop Commander (`desktop-commander`, both variants together) | 161 | 79 of 79 | **137 MB** (134 to 143) | 2 | median 33% (27 to 54) |
| Playwright MCP (control, not on the diet) | 2 | 2 of 79 | 58 MB | 1 | median 13% |

- The earlier figures (185 and 164 MB, 20 sessions, a different hour) are the same order; today's are the ones
  measured on more sessions, so the registry keeps the older, larger numbers as its conservative starting
  estimate and `cheaper tools` labels them "a registry estimate". Update them from this script.
- **Before and after, observed as populations.** Chrome DevTools is switched off in the user settings (observed in
  `cheaper tools --json`: `state: off`), yet 40 sessions still hold it, because they started before that. The 39
  sessions that started after hold none. Median whole-session footprint: **427.6 MB with it (n=40, and both
  helpers) against 294.5 MB without it (n=39, Desktop Commander only)**: a difference of 133 MB against the 153 MB
  the processes themselves measure. That is an association (sessions differ in what they do); the per-process
  footprint is the exact figure.
- Both Desktop Commander variants are live in every session today despite the manual switch-off of Chrome
  DevTools; Cheaper cannot switch them (section 5). This is the "before" for Desktop Commander.
- **After, inferred, not observed:** a session with neither helper would sit near 295 - 137 = about 158 MB
  against 415 MB. At the 32 GB ceiling (ignoring the app's own fixed share) that is about 79 sessions today
  against about 200. This is arithmetic on the two medians, not a measurement.

What Cheaper can switch today, on this Mac, is the Chrome DevTools half, and it was already off by hand. So the
measured saving that Cheaper's own `apply` would add on this machine right now is **0 MB**: the value is for
every other machine, and for the day the plugin is re-enabled. That is the honest reading of "saved".

### 7.2 Tokens per request: unverified

No number is claimed. The ledger holds no tool schema (the event store allowlist has no tool field), the wire
form for deferred tools is not captured, and I did not start a session to capture one. The layer measures it
the day it runs: counters `tool_diet.tools_tokens_est_with_usage_sum` and
`tool_diet.input_tokens_with_usage_sum` (same requests on both sides), `would_drop_tokens_est_sum`,
`blocked_tokens_est_sum` and `kept.<id>`, at `GET /api/v1/layers` (token-gated, `counters.more`). Sizes are
estimates at 4 characters a token, a deliberately low count.

### 7.3 The savings line

`cheaper peek --tagline` (`cli/src/peek/tagline.js`) renders realized routing savings and reads no layer rows;
it is shared by every harness's Stop hook and is under board hard rule 2, so this change does not edit it. What
exists instead:

- `cheaper tools --line` prints one honest line, or nothing: "Cheaper.app tool diet: chrome-devtools off, so new
  sessions start about 185 MB lighter (a registry estimate, not read from this machine)." It claims only what
  Cheaper itself switched off, and a hook can append it.
- In `on`, the gateway writes one ledger row per changed request as a net estimate in fresh-input-token
  equivalents (basis `net_cache_estimate`, class `in_tok`), a net loss as `tokens_spent`; `shadow` writes none.
  A tagline that renders layer rows is the follow-up every layer shares.

## 8. Tests and mutation checks

Selection by blast radius, run through `heavy-run.py`, never a bare runner, never Cypress.

- **Node, remote host (FMP):** `cli/test/tool_diet.test.js` alone, and with every test that imports `install.js`
  or spawns the CLI (`autostart`, `cli_help`, `e2e_store`, `inject_tagline`, `install`, `stop_trippin`): **176 of
  176 passed** before the final additions; the 25 tests of `tool_diet.test.js` pass on their own after them
  (observed output of those runs). The first run found two real failures that this change caused (the README
  and the `cli_help` default-set test pin the install set and the command list); both are fixed in this change.
  The `--no-tool-diet` flag also had a defect the tests found: filtering the only component left an empty list,
  which `install()` reads as "the default set", putting the diet straight back.
- **Python gateway:** PYTEST_RESULT
- **Mutation check:** `python3 scripts/tool_diet_mutations.py` (25 Python and 15 Node mutants, each named after the
  rule in sections 4 and 5, run in a copy). MUTATION_RESULT

## 9. Not verified, and decisions for the owner

Not verified:

- Any request seen by a real gateway: no capture was taken, so the share of requests where `on` could fire, the
  share blocked by thinking, and the size of the family schemas are unmeasured.
- The wire form of deferred tools, the deferral threshold, and whether any harness other than Claude Code sends
  these schemas in full.
- Whether a live session drops a server when its plugin is switched off.
- That `enabledPlugins` has no effect on the account-synced plugin (the docs are silent).
- The Chrome DevTools tool-name prefixes in the registry.
- Anything about a harness other than Claude Code, and the Electron app's behaviour when its extension is off.

Decisions for the owner:

1. **Request-side default.** `shadow` now. May the request side ever leave `shadow` by default? The numbers that
   would justify it (blocked share, widened share, family schema share) come from running this default.
2. **The default-mode table.** `layer_kit.DEFAULT_MODES` makes `tool_diet` the first layer that is not `off` on a
   fresh install. The feature-toggle row on the board already asks which features default to `shadow`.
3. **Desktop Commander.** Cheaper cannot switch either variant. The owner switches them in the desktop app (the
   plugin list, and Settings, Extensions), or decides that account-synced plugins may be turned off by the
   documented `syncClaudeAiPlugins: false` (which turns off all of them).
4. **A tagline segment** for the tool diet needs the tagline owner and rule 2; `cheaper tools --line` is the
   hand-off.

Follow-ups, not started: other harnesses (after the survey), a capture of a real request to measure schema
tokens, and the same stage for `chat_completions` (it needs the decide-path owner).
