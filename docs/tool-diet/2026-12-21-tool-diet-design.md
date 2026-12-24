# Tool diet: cut the tools and helper servers a harness loads to what the task needs

Written 2026-12-21 by the `tool-diet` thread (branch `claude/tool-diet-c7d619`), and corrected when it was
ported onto `dev` (worktree branch `wt/tool-diet-land`, same day): the catalog wiring, the defaults (sections 0, 3
and 9), the uninstall and purge reversibility (section 5) and the test results (section 8) are the landing pass's.
Where this doc and the code disagreed, the code won and the doc was changed. Labels: **observed** is
output I read or a command I ran this session; **measured** is a number a command produced;
**reported** is what a docs-reading or research agent told me and I did not open myself; **inferred**
is reasoning; **unverified** is not checked. Where a figure is an estimate the doc says which.

## 0. Verdict

Two halves share one registry (`cli/assets/gateway/app/tool_diet_registry.json`).

| Half | What it does | Default | Why |
|---|---|---|---|
| **Host** `cheaper tools` (`cli/src/tool_diet.js`) | Switches heavy MCP plugins off in Claude Code's `enabledPlugins`, records each prior value, undoes it exactly, turns one back on for one project. | **Nothing without a yes** (2026-12-24). `cheaper install` names the servers and asks (Enter is no); with no terminal, or through the programmatic `install()`, it changes nothing and says so. `cheaper tools apply` is the scripted yes. A server the user switched back on is not asked about again. Stop being asked: `cheaper tools opt-out`, `CHEAPER_TOOL_DIET=off`. | A session with a server switched off has none of its tools, so the user decides. |
| **Request** `tool_diet` (`cli/assets/gateway/app/tool_diet.py`, an adopted catalog layer run by the generic stage of `more_layers.apply_more`) | Says which helper-server tools nothing in the request asks for; in `on` leaves them out. | **`shadow`** (2026-12-24): records what it would have removed and sends every tool. `on` is an explicit opt-in (Features tab or `CHEAPER_LAYER_TOOL_DIET=on`); `off` disables. Speed, Balanced, Quality and no profile all leave it watching. | The model cannot call a tool it was not sent, so cutting tools can lower quality. Watch first. |

**Watch-only since 2026-12-24** (owner: monitor first, see what would have happened, never make Cheaper a net
negative). This replaces the 2026-12-23 "on by default" decision for both halves. It landed off on 2026-12-21.

**What a shadow record is.** How much would have been removed is in gateway memory only:
`tool_diet.sum.would_drop_tools`, `would_drop_tokens_est` and `would_drop.<family>` under `counters.more` at
`GET /api/v1/layers`. It restarts with the gateway. The attribution writer's per-call row (on unless
`CHEAPER_ATTRIBUTION=off`) keeps that the layer ran in shadow, its outcome and reason, not the sizes (read from
`attribution_writer.encode_row`; no test here asserts that row). Shadow never writes a savings ledger row.
A server switched off by an earlier install stays off
until `cheaper tools restore`: nothing is written without being asked.

**A request with nothing to diet.** A request with no helper-server tool is served as if the layer
were off: the caller's own body and headers, the shared no-op, no counter and no evidence row (section 3). A feature
store that cannot be read holds the layer off (section 3).

**Measured today (section 7):** in the 76 live sessions on this Mac, Chrome DevTools' processes held a
median **153 MB per session** (the 37 sessions that have it) and the Desktop Commander **plugin's** processes
**137 MB per session** (all 76), about a third of each session's footprint apiece. The Desktop Commander
**extension** cannot be seen by any process pattern (nor can the enabled ones), so its cost is unmeasured. Cheaper can switch only the Chrome DevTools half, which was already off by
hand here, so what `apply` adds on this Mac today is 0 MB. The per-request token saving is **unverified**: the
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
  shadow counters are the instrument that measures it: `tool_diet.sum.tools_tokens_est_with_usage` over
  `tool_diet.sum.input_tokens_with_usage`, on the same requests.

## 2. Two halves, one registry

`tool_diet_registry.json` lists each heavy server once: id, label, measured memory per session and its source,
the process pattern, the tool-name prefixes its tools carry, the words that mean a person is asking for it, and
how Claude Code switches it (`enabledPlugins` key, or `app-managed` with the switch the app offers). The gateway
layer reads the prefixes and mentions; the host command reads the switch and the memory. A server is on the list
when a session that starts it pays more than `threshold_mb` (50, the figure the session-budget doc uses).

`mcp__` prefixes are starting data. The Desktop Commander ones come from the tool names in this very session
(observed). The Chrome DevTools ones were not observed in a request: **unverified**.

**Relation to `tool_subset`, which a sibling landed on `dev` while this was written.** `tool_subset` is a
score-based top-k observer: it ranks the tools a client sends against the first user message and counts what it
would keep; it never edits a request. `tool_diet` is keyed by the registry of heavy server families (the same list
the host command uses) and can edit in `on`. Both run in `apply_more`: `tool_diet` in the generic catalog stage
(after resize, before `tool_subset`, hoist and delta), `tool_subset` afterwards on the caller's original body. They
keep separate counters and share no state; `test_tool_diet.py` runs them together.

## 3. Wiring and defaults (as landed on `dev`)

The request half is registered the catalog way, not by hand-edited tuples: one `NEW_ROWS` entry and one
`ADOPTED_DIRECT` id in `layer_catalog.py`. From those, `layer_kit.LAYERS` gains the name, `features.FEATURES` a
wired Feature row (group Tools, env `CHEAPER_LAYER_TOOL_DIET`, states off/shadow/on, this doc), and the generic
stage of `more_layers.apply_more` runs it. Nothing in `layer_kit.py`, `features.py` or `more_layers.py` names it.

- **Order.** The generic stage runs after resize and before hoist and delta. `tool_diet` edits `tools`, the head of
  the cached prefix, so the cache layers analyse the bytes that will be sent; if the cache stage fails, the body
  falls back to what the generic stage produced, so the diet's edit survives (a test).
- **Default `shadow`.** The catalog row carries `default: "shadow"`; `layer_catalog.DEFAULTS` is the one map that
  `layer_kit.layer_mode`, the Feature row, the stage and `incremental_inject._mode_for` read. Every other layer is
  `off`. A typo is `off`. `CHEAPER_LAYER_TOOL_DIET=off`, `CHEAPER_LAYERS_DISABLE=1` and the
  `x-cheaper-layers-off` header each leave the request untouched and record nothing.
- **Nothing to diet, nothing done.** Before running a layer that is not off by default the stage asks its `applies(body)`
  (`tool_diet.applies`: does the request carry a tool of a registry family). If not, the layer is dropped for that
  request, so with no other layer on `apply_more` returns the caller's own objects and the shared no-op. Measured
  on this Mac, one request, best of 5: about 0.02 ms with 10 tools and 0.045 ms with 60, against 0.013 ms with the
  layer switched off.
- **An unreadable feature store holds it off.** `~/.cheaper/features.json` may hold the operator's `off`. If the
  file is unreadable, not JSON, of an unknown version, has no overrides object, or its `tool_diet` entry is
  invalid, `features.effective_env` treats the layer as `off` (an environment variable still wins, and a missing
  file is no choice, so the default applies). A later switch write rewrites such a file with `tool_diet: off`.
  A damaged `profile` object alone holds nothing: the overrides beside it were read. The next switch write persists
  the `off`; until then the listing shows it off, source "default", beside the store error.
- **A chosen Quality profile keeps it watching.** Quality holds off only a default that acts (`on`). A
  watch-only default changes nothing the model sees, so it keeps recording. An explicit `on` still wins.
- **Counters.** Events carry `detail["sums"]`, which the stage's sink keeps as `tool_diet.sum.<name>` beside the
  automatic `tool_diet.<action>` count.
- **Ledger row.** The sink books observe rows only for its own cache layers, so `tool_diet.post_usage` books its own
  row through `record_event` (it is not in `BOOKED_NAMES`, which would book it twice). The stage calls it only after a
  200 whose usage the provider reported.

What shadow costs when it is switched on: nothing on a request with no family tool (it returns before counting
anything, with no event). On a request that carries one, one pass over the tool list and the history, measured well
inside the 200 ms budget by a test.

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
| Default `shadow` (no profile and every profile send every tool); a typo is `off`; each switch leaves the request alone; registered through the catalog adoption path | `..._every_profile_send_every_tool...`, `..._default_mode_is_shadow...`, `..._each_switch_leaves...`, `..._registered_as_an_adopted...` | P21 |
| A request with no helper-server tool is served as if the layer were off | `..._costs_one_look...`, `..._applies_is_true_only...` | P32 |
| A store that may hold an off keeps the layer off | `test_features.py`: `..._may_hold_an_off...`, `..._writing_over_a_bad_store...` | by hand, below |
| `on` books exactly one net row of its own; a net loss is `tokens_spent`; a ledger writer that raises never reaches the request; a failed or unreported call books nothing | `..._hand_computed_net...`, `..._widening_request_through_the_seam...`, `..._ledger_writer_that_raises...`, `..._failed_or_unreported_call...` | P23, P30, P31 |
| The registry reads the same through Python and Node | `..._registry_file_reads_the_same_through_python_and_through_the_cli` | |

How the decision works without a session id: it is a pure function of the body. The history rides in every
request, so one conversation gets one answer on every turn and the cached prefix is stable. The dropped set
can only shrink as evidence arrives; the request on which it shrinks is a cache break and is counted
(`widened`). The "previous request" is rebuilt from the history up to the second-to-last user turn.

What this cannot do: tell that the model needed a tool it was never sent. There is no sound signal for that
(the model can only call what it received). `on` was the default from 2026-12-23 to 2026-12-24 and is now an opt-in; the mention list
is starting data, and `off` or `shadow` is the way back.

## 5. Host side: what it writes, where, and what it never touches

Commands: `cheaper tools` (status, `--json`, `--line`), `apply [--dry-run]`, `restore`, `on <id> [--project DIR]`,
`off <id>`, `opt-out`, `opt-in`. `cheaper install` (the component is in the default set and `--all`) names what `apply`
would switch off and runs it only after a typed yes at a terminal, skipping a
key Cheaper switched off before that now reads on again. `cheaper uninstall` runs `undoAll`: `restore` plus
an `off` for every per-project `on` on record.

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
| Install names the servers and switches nothing off without a yes; Enter is no; with no terminal and through `install()` nothing changes | `install with no terminal...`, `install at a terminal asks first...`, `the programmatic install...` | N14, N24, N25 |
| `restore` keeps the record of an edit it could not undo (a file that is not valid JSON), so a later restore still can; with nothing on record it writes no file | `restore_keeps_the_record...`, `..._writes_nothing_at_all` | N19, N21 |
| `undoAll` (uninstall) reverts the user switch-off and every per-project `on`, deleting only a file Cheaper created and left empty | `undoAll_reverts...` | N22 |
| `uninstall <subset> --purge` undoes the diet before deleting `~/.cheaper` (its only record) and refuses the purge while an edit cannot be undone | `..._purge_undoes_the_tool_diet_before...` | N20 |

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
task needs it. The full report is in the shared notes folder (`desktop-commander-transport.md`); the
per-harness survey (`2026-12-21-per-harness-tool-survey.md`, section 4) reached the same transport answer
independently and lists, tool by tool, which of the 26 Bash, Read, Write and Edit already cover (18), which are
the server's own settings (6) and the two that have no equivalent (`interact_with_process`, `write_pdf`).

**One lead I could not close, and it is the owner's to test.** The question was whether ONE Desktop Commander
could serve all sessions. Through its own transport, no. But the Claude desktop app hosts *extensions*, and no
process pattern here can see any extension (0 matches for the enabled ones too), so an enabled extension may be
hosted once by the app for every session rather than once per session. If so, enabling the Desktop Commander
**extension** and switching the **plugin** off would replace the plugin's 76 per-session copies with one hosted
copy, which would be the broker the owner asked about, built by the app. That is **unverified**: it needs the
extension turned on in the app, a new session started, and `scripts/tool_diet_measure.py` run before and after
(the plugin's `desktop-commander` roots per session are the readback; zero new ones confirms the plugin is gone,
and whether the tools still answer is the other half). I did not build or run it.

## 7. Measurements

### 7.1 Memory per session, before (measured, this Mac, read-only)

`python3 scripts/tool_diet_measure.py` reads the live process table: `pgrep -f -- <pattern>` for PIDs only, libproc
`ri_phys_footprint` for size, each helper charged to the `claude` session CLI it descends from. It starts and
signals nothing. One consistent snapshot, 2026-12-21 at 02:41 local: **76 session CLIs, median whole-session
footprint 417 MB**.

| Helper (pattern) | Processes | Sessions that have it | Per session, median (min to max) | Per session | Share of those sessions |
|---|---|---|---|---|---|
| Chrome DevTools (`chrome-devtools-mcp`) | 111 | 37 of 76 | **153 MB** (150 to 158) | 3 processes | median 36% |
| Desktop Commander **plugin** (`desktop-commander`) | 152 | 76 of 76 | **137 MB** (135 to 144) | 2 processes | median 33% |
| Desktop Commander **extension** (install-path pattern `desktopcommandermcp`) | 0, **and 0 for the three enabled extensions too** | n/a | **not measurable this way** | | |
| Playwright MCP (control, not on the diet; earlier read) | 2 | 2 of 79 | 58 MB | 1 process | median 13% |

- **The two Desktop Commander variants are not one cost.** A first read matched the pattern `desktop-commander`
  and called it "both variants together". The 137 MB is processes whose command line names the npm package: the
  account-synced **plugin** (the npx wrapper and the node server, 2 per session). The extension is a different
  thing, and **no process pattern can see an extension here**: the install-path pattern matches 0 processes for
  the Desktop Commander extension *and* for the three extensions that are enabled (Figma, Chrome control,
  osascript; the per-harness survey found the same). So "the extension is not running" is **not** established;
  its process model is unobserved. Its tools still appear in this session's tool list. Its memory is recorded as
  unmeasured, not copied from the plugin.
- **Before and after, observed as populations.** Chrome DevTools is `off` in the user settings (`cheaper tools
  --json`), yet 37 sessions hold it. Their start times (libproc `pbi_start_tvsec`) and those of the 39 sessions
  without it are **disjoint ranges: every session without it started after every session with it**, which fits
  "started before the switch" (observed; the switch time itself is not recorded, and `settings.json`'s mtime is
  later than all of them, so it is not the switch moment). Median whole-session footprint: **428.9 MB with it
  (n=37) against 300.2 MB without it (n=39)**, a difference of 129 MB against the 153 MB the processes measure.
  That is an association (sessions differ in what they do); the per-process footprint is the exact figure.
- **After, inferred, not observed:** a session with neither helper would sit near 300 - 137 = about 163 MB against
  417 MB. At the 32 GB ceiling (ignoring the app's own fixed share) that is about 78 sessions today against about
  200. This is arithmetic on two medians.
- The registry carries today's medians (153 and 137 MB), lower than the session-budget doc's 185 and 164 MB (20
  sessions, an earlier hour), because a savings claim should take the smaller figure.

What Cheaper can switch today is the Chrome DevTools half, and it was already off by hand, so the memory that
Cheaper's own `apply` adds on this Mac right now is **0 MB**. The value is for every other machine and for the day
the plugin is turned back on. The Desktop Commander plugin, the larger live cost here, is app-managed and only the
owner can switch it (section 5).

### 7.2 Tokens per request: unverified

No number is claimed. The ledger holds no tool schema (the event store allowlist has no tool field), the wire
form for deferred tools is not captured, and I did not start a session to capture one. The layer measures it
the day it runs: counters `tool_diet.sum.tools_tokens_est_with_usage` and
`tool_diet.sum.input_tokens_with_usage` (same requests on both sides), `tool_diet.sum.would_drop_tokens_est`,
`tool_diet.sum.blocked_tokens_est` and `tool_diet.sum.kept.<id>`, at `GET /api/v1/layers` (token-gated, `counters.more`). Sizes are
estimates at 4 characters a token, a deliberately low count.

**Read the zeros correctly.** The layer watches (`shadow`) by default, but it returns with no event for any request with no registry-family tool, so a counter
of zero means "no family tool reached the gateway in full", **not** "no tools were loaded". A
client that withholds MCP schemas (as this one appears to) reads zero here while its tool names still cost a
listing.

### 7.3 The savings line

`cheaper peek --tagline` renders realized routing savings. It reads no layer rows, so a tool-diet token saving
cannot appear in it; memory is not tokens in any case. What is wired:

- **`cheaper peek --tagline` ends with a tool-diet segment, only when Cheaper itself switched a server off**
  (`toolDietSegment` in `cli/src/peek/tagline.js`, appended after the referral ask): "Tool diet: chrome-devtools
  off, so new sessions start about 153 MB lighter (a registry estimate, not read from this machine)." It reads
  four small local files (the registry, `~/.cheaper/tool-diet.json`, the Claude Code user settings and the current
  folder's `.claude/settings.local.json`) and spawns nothing (no process count: a Stop hook must not fork). It
  claims only what Cheaper switched off, and it is the empty string when opted out, unreadable or nothing was
  switched. It rides on a line that already prints, so a chat with no routing saving still prints nothing. It has
  no `$`, so the plugin Stop hook's well-formedness check (`stop-tagline.js`, every `$` must begin a complete
  amount) accepts the line. **For every harness user for whom
  Cheaper has switched nothing off, the segment is empty and the line is byte-for-byte what it was.** Tested by
  `tool_diet.test.js` and two mutants (position, no fork).
- `cheaper tools --line` prints the same sentence on its own.
- In `on`, the gateway writes one ledger row per changed request as a net estimate in fresh-input-token
  equivalents (basis `net_cache_estimate`, class `in_tok`), a net loss as `tokens_spent`; `shadow` writes none.
  Rendering those rows in the tagline is the follow-up every layer shares.

## 8. Tests and mutation checks

Selection by blast radius, run through `heavy-run.py --local`, never a bare runner, never Cypress. Numbers below
are the landing pass's (2026-12-21, worktree `wt/tool-diet-land` on base `326d87e`); the branch's earlier numbers
were for a different wiring and are not repeated here.

- **Python gateway**, 32 files: the new `test_tool_diet.py` and `test_tool_diet_measure.py`, the required layer
  lists (`test_layer_adoption`, `test_layer_held_rows`, `test_layer_kit`, `test_features`, `test_features_api`,
  `test_layers_endpoint`, `test_more_layers*`), every test importing `layer_catalog` or `tool_diet`, and
  `test_tool_subset`, `test_tool_subset_wiring`, `test_max_tokens_adapt`, `test_incremental_inject`:
  **14 failed, 3750 passed**. Control: the same files at the base commit in a detached worktree (30 of 32 exist
  there; the 2 missing are the new tool-diet files): **14 failed, 3687 passed**, and the 14 failing names are
  identical (10 in `test_b4_context.py`, 4 parametrised cases of `test_b4_sampling.py::test_explicit_client_value_wins`).
  None is introduced by this change.
- **Node**, 28 files: `tool_diet.test.js`, `cli_help.test.js`, every file matching `tagline` or
  `install|uninstall`, and `plugin_model_ids.test.js` (reads the README): **881 tests, 878 pass, 3 fail**. Control:
  those 3 files at the base commit, **the same 3 names fail** (`autostart`: `gateway serve` exits 0 on SIGTERM;
  `layer_display_bases`: the ledger-basis rows of `structured_output` and `tool_result_cache`; `thread_watchdog`:
  the budget-script contract). None is introduced by this change.
- **Mutation check** (`python3 scripts/tool_diet_mutations.py`, run in copies): both unmutated controls green;
  **30 of 30 Python mutants killed by the test that names their rule**. The first run read every Node mutant as
  "WRONG TEST" with an empty failure list: the script only recognised the spec reporter's `✖` lines, and node prints
  TAP (`not ok N - name`) when stdout is not a terminal, as under heavy-run. The parser now reads both, and the
  rerun gave **21 of 21 Node mutants killed by the named test** (N1 to N22; N12 was dropped with `--no-tool-diet`),
  with the unmutated Node copy green.
- **After merging `origin/dev` (d76605f)**, the same 32 Python files: **3768 passed, 0 failed**. The 14 names that
  failed at the base commit pass after the merge, which changed `sampling_plan.py` and `test_b4_context.py`
  (inferred to be the fix, not bisected); this change touched neither. The merge changed no file under `cli/` outside the gateway, so the Node run
  above was not repeated.
**Default-on pass (2026-12-23, since reversed: see section 0).** The affected gateway files (every test importing `more_layers`, `layer_catalog`,
`features` or `profiles`, plus `test_tool_diet_measure.py`) first showed 22 failures with only the default flipped.
Two were real: the stage no longer returned the shared no-op for a request with nothing to diet (it recorded evidence
and, on a failed call, a counter), and an unreadable feature store turned the diet on over a possible `off`. Both
are fixed in source. The rest asserted "every layer is off" and now name `tool_diet` as the one exception. The
Quality profile rule was added after reading `profiles.py`: its caption is "Never changes what the model sees".

Results, `heavy-run.py --local`, on the branch with `origin/dev` merged in:

- Gateway: 108 test files (every importer of `more_layers`, `layer_catalog`, `features` or `profiles`, plus those
  that use `apply_more`, `layer_kit.LAYERS`, `incremental_inject` or `tool_diet`): **8184 passed, 0 failed**.
- `scripts/scorecard/tests/test_static_facts.py`: 14 passed.
- Mutation script: **53 of 53 mutants killed by the named test**, 2 of 2 controls green (run before the Quality rule
  was added). By hand: with the store hold removed, 9 tests in `test_features.py` go red, then pass again restored.
- Node: `test/stores.test.js` has one failure ("leaves no unlisted file": `export` overflows `spawnSync` with
  `ENOBUFS`), and fails the same way on a clean checkout of `origin/dev` `0b28c57e`.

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
- **A known uncounted cache break.** If a conversation had the diet applied and a later turn requests thinking,
  `on` stands down and the full tool list returns; that return is a cache break and no counter records it (the
  layer keeps no memory of earlier requests). Only the `widened` break, which the body itself reveals, is
  counted. It matters only for `on`, the opt-in.
- **Cursor, Codex and the other harnesses' tool loading** (the per-harness survey `local_3ad84e8c` owns it).

Decisions for the owner:

1. **Defaults. Decided 2026-12-24: the request half watches, the host half asks** (section 0; 2026-12-23 had both on). Before that both halves were `off`: the host half was not in `cheaper install`'s default set, and the
   request layer was `off` like every layer. The branch this came from had the host half in the default set and the
   request half `shadow` by default, citing an owner instruction the landing pass could not verify.

2. **When to measure.** The numbers that would justify `on` (blocked share, widened share, family schema share)
   are still unmeasured and come only from real traffic; `shadow` measures without editing: `CHEAPER_LAYER_TOOL_DIET=shadow`.
3. **Desktop Commander.** Cheaper cannot switch either variant. The owner switches them in the desktop app (the
   plugin list, and Settings, Extensions), or decides that account-synced plugins may be turned off by the
   documented `syncClaudeAiPlugins: false` (which turns off all of them).
4. **Re-apply and a manual re-enable.** `cheaper tools apply` flips a key the user turned back on by hand after
   an earlier switch-off (a test pins it), while `restore` leaves a changed key alone. `cheaper install` skips such a key (2026-12-23);
   `apply`, asked for by name, still switches it off.
5. **The tagline segment** is wired (section 7.3) on the tagline owner's file under board rule 2; the owner of that
   line may want it worded or placed differently. `cheaper tools --line` prints the same sentence alone.
6. **Playwright and the pdf viewer are not in the registry.** The per-harness survey measured 116 to 151 MB per
   root for each, in about 70% of new sessions (01:44 to 01:56 PT); my 02:41 read found `@playwright/mcp` in 2
   sessions, so their share moves and is unexplained. The workspace mandates Playwright for browser checks, so
   whether it is a per-session or a per-task server is the survey's decision 1. Adding either is one registry row
   and one `enabledPlugins` key; `apply` would then switch it off for new sessions and `cheaper tools on` would
   bring it back per project.

Follow-ups, not started: other harnesses (after the survey), a capture of a real request to measure schema
tokens, and the same stage for `chat_completions` (it needs the decide-path owner).
