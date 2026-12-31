<div align="center">

# Cheaper

### Your AI bill, on a diet.

Adaptive model routing for AI coding tools — triage every request, run the cheapest
capable model, escalate only when it counts, and **see** it working.

[![npm](https://img.shields.io/npm/v/cheaper?color=059669&label=npm)](https://www.npmjs.com/package/cheaper)
[![downloads](https://img.shields.io/npm/dm/cheaper?color=059669)](https://www.npmjs.com/package/cheaper)
[![license](https://img.shields.io/badge/license-MIT-059669)](LICENSE)
[![node](https://img.shields.io/badge/node-%3E%3D16-brightgreen)](package.json)
[![Discord](https://img.shields.io/badge/Discord-join-5865F2?logo=discord&logoColor=white)](https://discord.gg/)
[![X](https://img.shields.io/badge/X-@_cheaper-000000?logo=x)](https://x.com/_cheaper)
[![Sponsor](https://img.shields.io/badge/Sponsor-♥-ec4899)](https://github.com/sponsors/ownasquare)

</div>

Your bill shows one number. It never tells you that most of it went to running the
**most expensive model on the easiest work**. Cheaper fixes the cause, not the
receipt: every request is classified, routine work drops to a model 5–20× cheaper,
and only the hard, correctness-critical calls stay on the frontier — with a monitor that
records the model you asked for and the model it served. Gateway figures are measured;
figures read from your local chat history are estimates, and are labelled "about".

100% local. Your own API key still flows straight through to the provider.

**Jump to:** [Quick start](#quick-start) · [See what you'd save](#see-what-youd-save--cheaper-peek) · [How routing works](#how-routing-works) · [Point any tool at it](#point-any-tool-at-it) · [Watch it work](#watch-it-work) · [Desktop app](#desktop-app) · [Supported tools](#supported-tools) · [Commands](#commands) · [Configuration](#configuration) · [How it reads your data](#how-it-reads-your-data)

---

## Quick start

```bash
# 1. See what routing WOULD have saved you — from your existing logs, before installing anything
npx cheaper peek

# 2. Install the default set (skill + tiered agents + hook + gateway + CLI + stop-trippin rules; tool diet asks first)
npx cheaper install --all

# 3. Start the gateway and point your tool at it
cheaper gateway start
export ANTHROPIC_BASE_URL=http://localhost:8787

# 4. Watch routing + savings in real time
cheaper monitor
```

Prefer a GUI? The [desktop app](#desktop-app) does install, gateway, savings-peek,
and the live monitor from a menu-bar window. Requires **Node ≥ 16**; the gateway
needs **Python 3** (auto-installed deps on first `gateway start`).

---

## See what you'd save — `cheaper peek`

`peek` answers *"what would this have saved me?"* **before** you change anything. It
scans your existing local chat histories (`~/.claude`, `~/.codex`, …), replays the
exact routing decision on every recorded call, and reports the tokens and real
dollars adaptive routing would have cut — split between your prompts and sub-agent
calls. **Read-only and local**: it classifies prompt text only and never emits
tool-output bodies, so credential-bearing command output is structurally excluded.

```bash
cheaper peek                        # all history, every detected harness
cheaper peek --days 30              # last 30 days (also annualizes)
cheaper peek --harness claude-code  # one harness
cheaper peek --json                 # machine-readable, for scripting/CI
```

```text
cheaper peek — what adaptive routing would have saved
scanned last 30d across your harness chat logs

harness         calls   downgradable  re-routed    tokens   you'd save
● Claude Code   1,284   876 (68%)     1,102 (86%)  18.4M    $41.20
◐ Codex         412     223 (54%)     297 (72%)    5.1M     $7.80
○ Cursor        DB-backed (not yet readable)

Total   1,696 calls · 1,099 downgradable · 1,399 re-routed · from you 1,204 / sub-agents 492
Spent on record   $71.40
Could have saved  $49.00 (69% off)  · 14.9M tokens re-routable
Routing           1,399 call(s) re-routed to a different MODEL · 1,099 to a cheaper TIER
Annualized        $596/yr  (extrapolated from 30d)

Biggest opportunities (top-tier calls that didn't need it):
  $0.38  opus→haiku   you        rename getUser to fetchUser across the repo
  $0.31  opus→haiku   sub-agent  list the files in src/components
```

`●` fully parsed · `◐` best-effort (tokens estimated) · `○` stored in a DB peek
doesn't read yet. Estimates use illustrative public list prices — unrecognized
models are left unpriced rather than guessed. The same engine powers the desktop
**Savings peek** panel and the web [savings tracker](https://cheaper.app/claude-code-savings-tracker.html).

---

## How routing works

Every request is classified from its text, then routed:

| Tier | Runs on | Gets the work when… |
|------|---------|---------------------|
| **Cheap** (Haiku-class) | the cheapest capable model | simple/short: edits, renames, lookups, boilerplate |
| **Mid** (Sonnet-class) | a balanced model | refactors, multi-file changes, tests, migrations, debugging, long/dense prompts |
| **Top** (Opus-class) | the frontier model | **auto-escalate categories**: concurrency, security/crypto/auth, proofs & invariants, legal/medical/finance, architecture & distributed systems |

Two rules keep it honest:

- **Ceiling** — by default Cheaper never routes *above* the model your client
  requested; it only downgrades or matches. No surprise spend. (`ROUTER_ALLOW_UPGRADE=true` opts into full adaptive upgrades.)
- **Auto-escalate** — hard categories jump straight to the top tier, bypassing a
  small model's habit of under-escalating on the calls where a wrong answer is costly.

Set `ROUTER_MODE=triage` to classify with a live cheap-model pass instead of the
built-in heuristic.

---

## Point any tool at it

The **gateway** speaks two protocols — the Anthropic Messages API *and* the
OpenAI-compatible Chat Completions API — so any tool that lets you set a custom base
URL routes through it:

```bash
# Anthropic-native tools (Claude Code, the SDKs, your apps)
export ANTHROPIC_BASE_URL=http://localhost:8787

# OpenAI-compatible tools (Codex, Cursor, Copilot, OpenCode, …)
#   point the tool's OpenAI base URL at:  http://localhost:8787/v1
```

Every call is inspected, routed to the right tier, forwarded to the real provider
with your key, and recorded. See [Supported tools](#supported-tools).

### Any provider, any model — OpenRouter, Hugging Face, TGI

Pick whatever provider and model you like. The gateway has a separate mount for each
aggregator, so your key only ever goes to the provider you named:

| Provider | Point your OpenAI-compatible base URL at | Model ids |
|---|---|---|
| OpenRouter | `http://localhost:8787/openrouter/v1` | `vendor/model`, `…:free`, `…:batch` |
| Hugging Face Inference Providers | `http://localhost:8787/hf/v1` | `org/Model`, `org/Model:provider` |
| Your own TGI / Inference Endpoint | `http://localhost:8787/tgi/v1` (set `CHEAPER_TGI_URL`) | whatever it serves |
| A local model (Ollama, LM Studio, llama.cpp, vLLM) | `http://localhost:8787/local/v1` (set `CHEAPER_LOCAL_URL`) | whatever it serves |

What you get, honestly:
- **Spend is recorded at the provider's own price.** That is the reviewed catalog for a vendor
  model sent through OpenRouter, and otherwise the provider's dated public price list
  (`:free` really is $0).
- **Some calls are left unpriced.** That happens when nobody publishes a per-token price: TGI,
  or an HF model whose providers disagree and the serving one is unknown. Those calls are
  counted as unpriced, never booked at $0.
- **No savings are claimed for a model Cheaper did not change.** Calls on these mounts pass
  through by default. OpenRouter routing is opt-in per vendor
  (`CHEAPER_OPENROUTER_ROUTE_VENDORS=anthropic,openai`). Even then it only moves to a real
  OpenRouter slug that the reviewed catalog prices as no more expensive.
- **Opt-in cost features.** You can name a low-stakes OpenRouter model, often a `:free` one, for
  requests with no escalation signal. You can also pin Hugging Face models to their cheapest live
  provider.
- **Spend by provider.** The gateway's summary reports `by_provider`: calls, priced calls,
  unpriced calls, spend and saving for each provider.

Setup per provider: [OpenRouter](docs/providers/openrouter.md) ·
[Hugging Face](docs/providers/huggingface.md) · [TGI](docs/providers/tgi.md) ·
[Local models](docs/providers/local.md) ·
[Claude with your own models](docs/providers/claude-byo-models.md).

---

## Watch it work

Routing you can't see is a promise; routing you can see is a receipt.

```bash
cheaper monitor      # live terminal: downgrade rate, tier mix, est. savings, recent decisions
cheaper dashboard    # same, in the browser
```

Both read the gateway's SQLite decision log, so the numbers are your real traffic —
not a model.

On the same machine you need **no login token**: a request from a loopback peer, addressed to
`localhost`, `127.0.0.1` or `[::1]`, with no foreign `Origin`, is served directly. Every other
caller (another host when you bind with `CHEAPER_HOST`, another web origin such as the web admin
page, a request relayed by a reverse proxy that sends `X-Forwarded-For`) still needs the token in
`~/.cheaper/dash.token`. The cost: any account or process on this machine can read your usage
record over loopback. On a shared machine set `CHEAPER_REQUIRE_TOKEN=1` and open the dashboard
with `cheaper dashboard`.

---

## Desktop app

A menu-bar / tray app (macOS · Windows · Linux) that wraps the whole thing:

- **Install everything** / **Uninstall** in one click — the `cheaper` CLI, the routing
  plugin (skill + 3 tiered agents + hook), and the gateway.
- **Start / stop the gateway** and open the live monitor.
- **Savings peek** panel — the same local, read-only estimate as `cheaper peek`,
  rendered in a window.

The desktop app lives in its own open-source repo —
[**cheaper-desktop**](https://github.com/ownasquare/cheaper-desktop) — which consumes
this `cheaper` package and builds the native installers (`.dmg` / `.exe` / `.deb` /
`.rpm` / `.AppImage`). It's kept separate so the routing core stays lean and the
code-signing pipeline stays out of this repo.

---

## The pieces

One idea, delivered on every surface where a model runs:

| Piece | What it is | Where it applies |
|-------|-----------|------------------|
| **Skill** | The triage-and-escalate procedure + complexity rubric | Claude app / Claude Code |
| **Agents** | Three tiered sub-agents (`router-triage`, `router-solver-sonnet`, `router-solver-opus`) the skill dispatches to, and `cheaper-script-runner`, which runs scripts on the cheapest model. That last part is on by default in Claude Code; switch `script_runner` (Features tab or `CHEAPER_SCRIPT_RUNNER=off`) turns it off | Claude app / Claude Code |
| **Hook** | Always-on policy injection each turn | Claude Code |
| **Plugin** | Skill + agents + hook as one managed unit (local marketplace) — an alternative to installing the three separately | Claude app / Claude Code |
| **Gateway** | Anthropic- **and** OpenAI-compatible proxy that routes and logs every call *from a client you have pointed at it* | Claude Code, SDKs, any tool with a custom base URL |
| **CLI** | `cheaper` — installs the above, runs/monitors the gateway, and `peek`s your logs | Mac / Windows / Linux |
| **Desktop** | Menu-bar app for install + gateway + peek + live monitor — its own repo, [cheaper-desktop](https://github.com/ownasquare/cheaper-desktop) | Mac / Windows / Linux |

### The honest boundary

The **gateway** is the only piece that covers *every* surface uniformly — but it
only reaches clients that let you set a base URL, and only once **you** have set it.
Nothing in Cheaper points a tool at the gateway for you: `cheaper install` /
`cheaper taglines` write an end-of-chat savings-line instruction into a tool's
global-instructions file, they never edit that tool's base URL or API endpoint. The
**Claude desktop app / claude.ai** don't expose a base URL at all, so there the
**plugin** (skill + hook + tiered agents) is the lever: it can't change the base
session model, but it routes *work* to right-sized sub-agents. Together they cover
the whole picture.

---

## Supported tools

**Read [the honest boundary](#the-honest-boundary) first.** "Supported" here means
*documented*, not *configured*: a tool routes through the gateway once **you** point
its base URL at `http://localhost:8787`, and not before. No installer in this repo
sets that for you — the list below is tools with **documented setup**, not tools
currently sending Cheaper any traffic.

On that basis, **36 tools have documented setup** (4 via the Anthropic API, 31 via
the OpenAI-compatible API, plus Gemini's native API). Routing a tool and *reading*
its history are different things: see the `peek` support table below, which covers 8
harnesses and reads 7.

> **Claude** · **Codex** · **Cursor** · **Copilot** · **Gemini** · **Goose** ·
> **OpenCode** · **Kilo Code** · **Roo Code** · **Cursor Agent** · **Kiro** ·
> **Qwen** · **Antigravity** · **Crush** · **Droid** · **Pi** · **OpenClaw** · **OMP**

See [how each one connects](https://cheaper.app/supported-tools.html). A tool that
speaks a native, non-OpenAI protocol with no compat mode needs a protocol adapter
(on the roadmap); the Anthropic and OpenAI-compatible front-ends ship today.

---

## Commands

```
cheaper <command> [options]
```

This table is kept in sync with the same `HELP` string `cheaper --help` prints — see
[`cli/test/cli_help.test.js`](cli/test/cli_help.test.js), which **parses `cheaper --help`
itself** rather than a hand-written list, and fails the suite if a command, a subcommand,
or a `--port`-taking form is ever added to `HELP` without a matching row here.

| Command | What it does |
|---|---|
| `peek [--days N] [--harness <key>] [--limit N] [--json]` | Estimate savings from your existing logs (local, read-only). |
| `desktop [--from <path>] [--autostart] [--print]` (alias `menubar`) | Install the menu bar app from a local build and launch it. Nothing is downloaded. See `docs/desktop/2026-12-22-desktop-command.md`. |
| `install [skill agents hook gateway plugin cli stop-trippin autostart tool-diet] [--all]` | Install components. `--all` = skill+agents+hook+gateway+cli+stop-trippin+tool-diet; `plugin` = the managed bundle. `autostart` is **not** in `--all` and never will be — name it explicitly, or use `cheaper autostart enable`. `tool-diet` is in `--all`: it names heavy MCP servers and asks before switching them off in Claude Code's settings (with no terminal it changes nothing); `cheaper tools restore` undoes it and `cheaper tools opt-out` stops it. `--stop-trippin`, `--stop-strippin`, and the bare component names are accepted. |
| `uninstall [components] [--purge]` | Remove installed components (default: all, including stop-trippin). `--purge` also drops `~/.cheaper` (including gateway metrics). |
| `gateway start [--port N]` | Start the routing gateway in the background and return. Installs the Python deps on first run. |
| `gateway stop` · `gateway status` | Stop it / ask whether it is running. |
| `gateway restart [--port N]` | Stop it, wait for the port to genuinely come free, then start a fresh process. This is the remedy `cheaper status` and the stale-build warnings point you at when the installed files match the source but the *running* gateway is an older build. If the port never frees it exits non-zero and says what still holds it, rather than spawning a uvicorn that dies on `EADDRINUSE` seconds later and calling that a start. |
| `gateway serve [--port N]` | Run the gateway in the **foreground** and exit with its status — the form a supervisor (launchd / systemd) is pointed at. Installs no deps; run `gateway prepare` first. |
| `gateway serve --service` | How the start-up entry runs `serve`: it takes the port over from a gateway the service manager does not run. |
| `gateway prepare` | Install the gateway's Python deps and refresh its files, **once**, before `serve`. Never run this from a service unit — inside a restart loop it hammers the package index and a machine that is offline at boot never comes up. |
| `catalog refresh [--url URL]` | Fetch, validate, and atomically install the latest reviewed model/pricing/route catalog without upgrading Cheaper. HTTPS only; a malformed or older catalog cannot replace the last-good copy. |
| `catalog status [--json]` | Show whether the bundled or runtime catalog is active, its `as_of` date, approved/quarantined model counts, and the last refresh state. |
| `autostart enable [--port N]` | **Opt in** to a per-user login entry that runs `cheaper gateway serve` and restarts it if it crashes. Never installed by `cheaper install` or `--all`. Prints the exact file it wrote and the exact command that removes it. |
| `autostart disable` | Deregister that entry **and** delete the file it wrote. |
| `autostart status` | Registered? Switched off by you in Login Items? Do the node / Python paths baked in at enable time still exist? |
| `dashboard [--json]` | Open the live localhost dashboard in your browser, or print the same three panels as JSON. **No `--terminal` view** — asking for one prints a pointer to `--json` rather than silently opening the browser. |
| `reports [--terminal] [--json]` | Realized savings by period, bucketed on when the calls happened — browser, terminal, or JSON. |
| `logs [--terminal] [--json]` | The full audit register, every routed call — browser, terminal, or JSON. |
| `monitor [--terminal] [--json] [--watch]` | Live routing + savings — browser by default, terminal with `--terminal`, raw `/metrics` with `--json` (add `--watch` to stream it). |
| `features [explain <id>\|open] [--json] [--window all\|30d\|7d\|today] [--harness H] [--model M] [--effort none\|low\|medium\|high] [--effort-raw E] [--verdict <code\|family>] [--sunset] [--rank-by value\|speed\|cost\|low_risk]` | What each token-saving feature did on your traffic: a verdict, how often it fired, and its value as an **estimated** range of API-equivalent spend (a price range; estimator error is not included), per feature and never summed. `--rank-by` only re-sorts the list and never changes a feature. `explain <id>` prints the reasons, the thresholds and the numbers behind one verdict; `open` opens the Features tab. It reads the running gateway's evidence ledger only when the gateway says it keeps one; with no gateway, an older build, or a refused token it prints one line and exits 0, and never falls back to local files (they hold no layer data). See [docs/attribution](docs/attribution/2026-12-21-cli.md). |
| `chats [--from D] [--to D] [--json]` | Chat start, end, duration, first response, harness (marked inferred when it is) and call count, from the gateway's per-call records. Never any chat text. |
| `profile [show\|on\|off\|speed\|balanced\|quality\|clear] [--json]` | The savings profile: with no argument it shows the chosen one, what each profile would switch on and what is still waiting for evidence, in the gateway's own words (`show --json` prints its `profile` object unchanged). `speed`, `balanced` or `quality` applies one; `clear` forgets the choice and returns to the default. It computes nothing itself: every sentence and number is what the gateway sent. It needs a running gateway that has savings profiles; an older one is told so and the command exits 1, and exit 2 means the arguments were wrong and nothing was sent. It is not `cheaper features --profile`: that flag is the old name of `--rank-by`, which only re-sorts the list. See [docs/feature-toggles](docs/feature-toggles/2026-12-22-cheaper-profile-cli.md). |
| `report [-p today\|7d\|30d\|month\|all] [--from/--to YYYY-MM-DD] [--plain\|--json] [--width N] [--tz IANA]` | Printable terminal report from the event store: spend, spend without Cheaper, savings and in/out/cache tokens, by model, tier, harness and day, with ASCII bar charts, plus the costliest calls, harnesses compared (spend per call, cache hit rate), prompt-cache churn, cost jumps and tips. `--weekly` is the last 7 days. `--plain` is 7-bit ASCII with no colour, safe to pipe to a file or printer. See [docs/cli/report.md](docs/cli/report.md). |
| `estimate --tokens N [--out N] [--model ID] [--json]` | What a job would cost before it runs, priced at each tier's route target from the catalog. `N` accepts `400k` or `1.2M`. A model with no published rate prints as such, never `$0.00`. |
| `savings [--json]` | Realized savings by period, bucketed on when the calls happened. Disjoint windows that add up to lifetime. |
| `export [--format csv\|tsv\|json\|ndjson] [--out FILE] [--from/--to YYYY-MM-DD] [--tz IANA] [--basis measured\|estimated] [--guard safe\|raw]` | Stream the full audit register to a file. |
| `import --since D [--dry-run] [--harness <key>] [--json]` | Backfill per-call events from your existing transcripts, timestamped at their own event time and marked permanently ESTIMATED. |
| `forget --session I` | Exclude one chat from every total, leaving a tombstone so the drop is stated rather than silent. |
| `compact [--dry-run] [--json]` | Seal finished months: merge, dedupe, verify, gzip. Explicit only — never runs from a hook. |
| `plan-score <feature-dir> [--min 0.80] [--json]` | Score a Spec Kit plan (spec.md, plan.md, tasks.md) from 0 to 1: success criteria, traceability, scenarios, files and tests, open markers, with a finding for every point lost. Reads only. It shows that things are written down, not that they are right. Exit 0 passes, 1 does not, 2 wrong argument. See [docs/quality/plan-score.md](docs/quality/plan-score.md). |
| `doctor [--json] [--strict]` | One read-only report of anything about to hurt you, each with its fix: build freshness (what `status` shows), whether `ANTHROPIC_BASE_URL` / `OPENAI_BASE_URL` in this shell points at a gateway that is actually there, how much Cheaper keeps in `~/.cheaper`, plain finished-month segments waiting to be sealed, log sizes, and who can read the token, the database and the folder. Sizes, modes and counts only: it never opens a database, log, token or segment, and prints a base URL as host:port. Exit 1 on a failing check (`--strict`: on a warning too). |
| `maintenance [--run] [--json]` | Is the automatic housekeeping due, and when did it last run? The supervised gateway (`cheaper autostart enable`) seals finished event months with `compact` as a separate low-priority process (at most once a day) and trims logs past 5 MiB in place; `CHEAPER_AUTO_COMPACT=0` turns the sealing off. `--run` does one pass now. Raw events are kept, gzipped. See [docs/reliability](docs/reliability/2026-12-21-reliability-and-storage-hardening.md). |
| `stop-trippin` / `stop-strippin` / `stop-tripping` / `trippin` `[--harness <key> | --all-harnesses] [--remove] [--thrift | --no-thrift]` | Install or remove the anti-assumption rules in detected agent harnesses. `--thrift` also adds "Spend fewer tokens" for Codex, Cursor, Copilot, Gemini, Grok, OpenCode and Pi: it asks for shorter answers, less reading and less effort, so answers can be worse. It is off by default; an install removes an older copy of it from inside Cheaper's own markers and keeps one you chose. `--harness` requires one known harness key and fails closed on a missing or unknown value. `scan [--json]` explicitly mines local correction history; installation never scans. |
| `tools [status\|apply\|restore\|on <id>\|off <id>\|opt-out\|opt-in] [--json] [--line] [--project <dir>] [--dry-run]` | Tool diet, **only on your yes** (`cheaper install` names the servers and asks, and leaves on a server you switched back on yourself): `apply` switches heavy MCP servers off in Claude Code's settings so new sessions do not launch them (Chrome DevTools, about 153 MB per session in one measurement on one Mac, 2026-12-21). It writes only `enabledPlugins` keys, records each prior value so `restore` puts it back exactly, never edits the Claude desktop app's own files (for Desktop Commander it prints the app's switch instead), and reaches new sessions only. `on <id>` turns one back on for one project; `opt-out` or `CHEAPER_TOOL_DIET=off` disables it; `cheaper uninstall` undoes every edit. See [docs/tool-diet](docs/tool-diet/2026-12-21-tool-diet-design.md). |
| `rules [status\|sync\|restore [--forget-missing]\|keep <name>\|unkeep <name>] [--json] [--project <dir>]` | Rule diet, off by default (`CHEAPER_RULE_DIET` or the Features tab): which global rule files (`~/.claude/rules`) this project's own history shows no sign of. `shadow` reports them with estimated token sizes; `on` also keeps them out of new sessions of this project by writing `claudeMdExcludes` to its untracked `.claude/settings.local.json` (`restore` removes only those entries, `keep` brings one back at once); nothing is claimed as saved. See [docs/plugin](docs/plugin/2026-12-29-rule-diet.md). |
| `rules compact [status\|compare\|prepare\|check] [--json] [--project <dir>]` | Rule compaction, by hand. `status` lists the instruction files the newest session loaded, their sizes, and which a shorter copy could replace; `compare <session> <session> [--answers <file>]` shows the billed input of two first requests; `prepare <file>` and `check <work folder>` check a shorter version line by line. Nothing that loads is changed. See [docs/plugin](docs/plugin/2026-12-29-rule-compaction.md). |
| `mcp [status\|sync\|restore [--forget-missing]\|keep <name>\|unkeep <name>] [--json] [--project <dir>]` | MCP diet, off by default (`CHEAPER_MCP_DIET` or the Features tab): which MCP servers this project's history never calls or names. With `on`, their tools are left out of its new sessions through `.claude/settings.local.json`; `keep` brings one back. See `docs/plugin/2026-12-29-mcp-diet.md`. |
| `taglines [--all] [--harness <key>] [--remove] [--dry-run]` | Wire the Cheaper.app end-of-chat savings line into every supported harness (Claude Code is handled by the plugin instead). |
| `compaction [--at <1-99>] [--harness <key>] [--all] [--remove] [--dry-run] [--json]` | Show each harness's auto-compaction threshold. `--at` sets one threshold in Claude Code, Gemini CLI and OpenCode (only settings confirmed in their docs, only in plain-JSON files); `--remove` restores what was there. Cheaper never picks the number. Compacting earlier means the model sooner stops seeing file contents and tool output from earlier in the chat. |
| `connect [claude] [--observe\|--save] [--trials\|--no-trials] [--dry-run] [--yes] [--no-autostart] [--json]` · `connect status` | Route Claude's calls through Cheaper, only when you ask. **Not available in this build yet** (exits 2). |
| `disconnect [claude] [--json]` | Turn that routing off for good. **Not available in this build yet** (exits 2). |
| `resources [--period today\|7d\|30d] [--level 0\|1\|2\|3\|auto] [--keep-watching] [--json]` | What Cheaper costs this machine against what it saved. **Not available in this build yet** (exits 2). |
| `scorecard [feature] [--decision keep\|fix\|remove\|hold] [--json]` | Each feature's judgement. **Not available in this build yet** (exits 2). |
| `profile on` · `profile off` | `off` stops using a savings profile and keeps the choice; `on` brings it back, or applies Balanced if none was ever chosen. Switches you set yourself are not touched, and those still on are named. Exit 0 also when the state is already right. A gateway that cannot do this yet is told so and the command exits 1. |
| `status [--verbose]` | Show what's installed, including exact stop-trippin rule state, and whether the gateway is running. |
| `version [--json]` · `help` | Version / help. `--json` prints version, commit and content ([identity](docs/local-build/identity.md)). |

### Model updates without app releases

Cheaper now has two runtime checks instead of assuming the model ids bundled with the
installed package stay current forever:

1. The gateway downloads the reviewed catalog from the official repository at startup
   and every 24 hours. It validates the complete document, rejects rollbacks, writes it
   atomically to `~/.cheaper/catalog/current.json`, and keeps a last-good copy. Pricing
   and route changes therefore do not require a new npm or desktop release.
2. On authenticated provider traffic, the gateway reads that account's model-list
   endpoint and chooses the first reviewed candidate the account can invoke. Explicit
   `ROUTER_MODEL_*` and `OPENAI_MODEL_*` overrides always win. A list-endpoint failure
   leaves the reviewed default in place; it never invents a price or crosses vendors.

Provider availability is not treated as evidence of quality. Every catalog entry must
explicitly declare `routingEligible`; a missing flag rejects the refresh instead of
silently approving the model. Newly catalogued models can be priced and explicitly pinned
immediately, but they stay out of automatic routing while that flag is false. A runtime
catalog is rejected if a route target crosses vendors, uses an unsafe capability
substitution, or points at a quarantined model. A
reviewed downward fallback is allowed only when that provider publishes no model in the
requested capability class (currently DeepSeek's two-model lineup). Promotion to a
default target—and rollback from one if quality regresses—is therefore a reviewed data
change delivered by the next catalog refresh, not an app release. Cheaper does not trust
`latest` aliases or infer capability from a provider's marketing name.

Anthropic and OpenAI are discovered directly. The OpenAI-compatible front end also
supports xAI, Mistral, or DeepSeek when `OPENAI_UPSTREAM_URL` points at that provider and
`OPENAI_COMPAT_FAMILY` names it. Gemini prices and tiers update through the same runtime
catalog, but native Gemini request routing still requires its own protocol adapter.

### Running the gateway under a supervisor

`cheaper gateway start` detaches and returns — which is what you want from a terminal,
and exactly what you must **not** hand to launchd or systemd: the supervisor watches the
launcher exit within seconds, restarts it, and the uvicorns pile up behind it. Two
commands exist for that case instead:

```bash
cheaper gateway prepare          # once: install the Python deps + refresh the files
cheaper gateway serve --port 8787   # foreground; lives exactly as long as the service
```

`serve` deliberately installs nothing. Dependency installation needs the network and can
take minutes, so inside a restart loop it becomes a hammer on the package index, and a
machine that is offline at boot would never come up at all. Run `prepare` once, then
supervise `serve`.

`serve` **exits 0 when it is stopped deliberately** (SIGTERM, SIGINT or SIGHUP — including
the SIGTERM that `cheaper gateway stop` sends) and **non-zero when uvicorn exits on its
own**. That distinction is the whole reason `cheaper gateway stop` works on a supervised
gateway: launchd's `KeepAlive = { SuccessfulExit = false }` and systemd's
`Restart=on-failure` both restart a crash and both leave a clean exit alone.

### Autostart — opt-in, and only opt-in

`cheaper autostart enable` registers the login entry for you. It is **never** installed by
`cheaper install`, by `cheaper install --all`, or by an update: a self-restarting login
daemon outlives the terminal that created it and starts a network listener at every login,
so it is reachable only by naming it (`cheaper install autostart`), by picking it in the
interactive menu, or by running `autostart enable`. If you are offered it once and say no,
the answer is persisted and you are not asked again.

What it writes, per platform:

| Platform | What is registered | Where |
|---|---|---|
| macOS | a per-user LaunchAgent | `~/Library/LaunchAgents/com.beladed.cheaper.gateway.plist` |
| Linux | a `systemd --user` unit | `~/.config/systemd/user/cheaper-gateway.service` |
| Windows | a Scheduled Task (no file on disk) | task name `Cheaper Gateway` |

Output goes to `~/.cheaper/autostart.log` (created `0600`, and capped at 2 MB **when a
`cheaper autostart` command runs** — nothing rotates it in between). It is a separate file
from `gateway.log` on purpose: the gateway chmods that one itself, while launchd would
recreate it under your umask and quietly widen it back out.

To remove it:

```bash
cheaper autostart disable
```

That deregisters the entry **and then** deletes the file — in that order, because the
reverse leaves launchd/systemd retrying a job that points at something deleted. By hand:

```bash
# macOS
launchctl bootout gui/$(id -u)/com.beladed.cheaper.gateway && rm ~/Library/LaunchAgents/com.beladed.cheaper.gateway.plist
# Linux
systemctl --user disable --now cheaper-gateway.service && rm ~/.config/systemd/user/cheaper-gateway.service
# Windows
schtasks /Delete /TN "Cheaper Gateway" /F
```

`cheaper autostart status` re-resolves the absolute `node` and Python paths that were baked
in at enable time and reports drift in words. Under nvm/fnm/volta the interpreter path
carries a version number, so your next Node upgrade orphans the entry — a login item that
crash-loops silently at every login is the one failure this command exists to surface. If
it cannot determine a state, it says so; it never prints "could not determine" as "fine".

<details>
<summary><b>Quickstart, one paste</b></summary>

```bash
npx cheaper peek
npx cheaper install --all      # or: npx cheaper install plugin
cheaper gateway start
export ANTHROPIC_BASE_URL=http://localhost:8787
cheaper monitor
```

`--all` installs into discovered user-level locations (`~/.claude/skills`,
`~/.claude/agents`, `settings.json` hooks). `install plugin` registers the same
skill+agents+hook as a local marketplace and enables it — pick one or the other; the
installer de-dupes if you switch.
</details>

---

## Configuration

Everything is env-configurable; defaults are safe (downgrade-only, no surprise spend).

<details>
<summary><b>Routing & gateway</b></summary>

| Variable | Default | Notes |
|---|---|---|
| `CHEAPER_PORT` | `8787` | Gateway port. |
| `ANTHROPIC_UPSTREAM_URL` | `https://api.anthropic.com` | Real Anthropic endpoint. |
| `OPENAI_UPSTREAM_URL` | `https://api.openai.com` | Real OpenAI-compatible endpoint. |
| `ROUTER_MODEL_HAIKU` / `_SONNET` / `_OPUS` | current model ids | Concrete Anthropic model per tier. |
| `OPENAI_COMPAT_FAMILY` | inferred from upstream (`openai`) | Catalog family served by the OpenAI-compatible front end: `openai`, `xai`, `mistral`, `deepseek`, `moonshot`, `qwen`, or `google`. `qwen` and `google` are never inferred from the upstream URL: set them explicitly. |
| `ROUTER_QWEN_MODEL_MAP` | none | JSON object `{"qwen3.8-flash": "qwen/qwen3.8-flash"}` renaming the model ids Cheaper sends to your Qwen host. Only used with `OPENAI_COMPAT_FAMILY=qwen`; ids it does not list go upstream as written. |
| `CHEAPER_FEATURES_FILE` | `~/.cheaper/features.json` | Where the dashboard's Features tab keeps the switches you set there (mode 0600). A switch set there overrides the matching `CHEAPER_LAYER_*` variable for the layers that read it per request; `CHEAPER_LAYERS_DISABLE` always wins. |
| `ROUTER_GEMINI_MODEL_MAP` | none | JSON object `{"gemini-4-hydrogen": "models/gemini-4-hydrogen"}` renaming the model ids Cheaper sends to your Google host. Only used with `OPENAI_COMPAT_FAMILY=google`; ids it does not list go upstream as written. |
| `ROUTER_GEMINI_CREDENTIAL` | `api` | `api` or `antigravity`: which Google credential this gateway holds. Antigravity weights Carbon's cost at 3x. Anything else routes nothing (every request passes through). |
| `ROUTER_GEMINI_PLAN` | none | `free`, `plus`, `pro` or `ultra`. Required for `antigravity`; without it every request passes through. |
| `ROUTER_GEMINI_API_FALLBACK` | off | `true` when an API key also exists, so a request over Antigravity's 512K context can be served on the API credential. |
| `OPENAI_MODEL_CHEAP` / `_MID` / `_TOP` | current catalog targets | Optional concrete model pins. Unset tiers follow the refreshed catalog and account availability. |
| `CHEAPER_CATALOG_URL` | official repository catalog | HTTPS catalog channel used by the CLI and gateway. |
| `CHEAPER_CATALOG_REFRESH_INTERVAL` | `86400` | Gateway refresh interval in seconds; `0` disables background refresh. |
| `CHEAPER_CATALOG_FILE` | `~/.cheaper/catalog/current.json` | Operator/runtime catalog override path. |
| `CHEAPER_MODEL_DISCOVERY_TTL` | `300` | Seconds the provider's available-model id set is kept in memory before it is asked for again, off the request path. Asked only with an API key. `0` keeps nothing. |
| `CHEAPER_MODEL_DISCOVERY_FAIL_TTL` | `30` | Seconds a failed or empty model list is remembered; `0` asks again on every routed request. |
| `ROUTER_ALLOW_UPGRADE` | `false` | `true` lets the router pick *above* the requested model. |
| `ROUTER_MIN_TIER` | `haiku` | Never route below this tier. |
| `ROUTER_LONG_CHARS` | `4000` | Length that nudges a request up to at least mid. |
| `ROUTER_MODE` | `heuristic` | `triage` classifies via a live cheap-model pass. |
| `CHEAPER_PRICE_HAIKU` / `_SONNET` / `_OPUS` | `1` / `2` / `5` | Relative weights for the **legacy tier-weight estimate only** (`est_savings_units` / `est_savings_pct`) — not the real per-model dollars, which come from the active catalog per row. |
| `CHEAPER_DB` | `~/.cheaper/metrics.db` | Gateway decision log (SQLite). |
| `CHEAPER_HOST` | `127.0.0.1` | Interface the gateway binds to. Loopback by default: the gateway serves a per-call record of your AI usage, and on `0.0.0.0` every device on your network could read it. Set it only to expose the gateway on purpose, and pair it with `CHEAPER_ALLOWED_HOSTS`. |
| `CHEAPER_ALLOWED_HOSTS` | `localhost,127.0.0.1,testserver` | Comma-separated `Host` header values the gateway accepts (a DNS-rebinding defence). `*` switches the check off, which only makes sense together with `CHEAPER_HOST`. IPv6 literals such as `::1` are not supported: use `localhost` or `127.0.0.1`. |
| `CHEAPER_REQUIRE_TOKEN` | unset | `1` makes local requests need the token too (shared machines). |
| `CHEAPER_TOKEN_FILE` | `~/.cheaper/dash.token` | Where the dashboard and API token is read from. A rotated token takes effect without a restart. |
| `CHEAPER_CATALOG_DISABLE_REFRESH` | unset | `1` or `true` stops the gateway's background catalog refresh (the same effect as `CHEAPER_CATALOG_REFRESH_INTERVAL=0`). |
| `CHEAPER_CATALOG_DISABLE_RUNTIME` | unset | `1` or `true` ignores any runtime catalog and prices from the catalog bundled with the gateway only. |
| `ROUTER_GROK_EFFORT_ROUTING` | `false` | `1`, `true` or `yes` lets the gateway set a reasoning effort on xAI requests whose caller wrote none. Off by default; it never overwrites an effort the caller wrote. |
| `ROUTER_META_UPSTREAMS` | none | JSON object of Meta (Llama / Muse) providers, keyed by provider id. The Meta route is **off** unless this names at least one usable provider. See `docs/meta-routing/2026-12-20-meta-gateway-wiring.md`. |
| `ROUTER_META_FALLBACK` | `false` | `1`, `true` or `yes` lets a vendor's quota-exhausted answer (HTTP 402, or a 429 with no `retry-after` or one at or above `ROUTER_META_FALLBACK_MIN_RETRY_AFTER_S`) be re-sent to the Meta equivalent. Opt-in, logged, and visible as `x-router-meta-fallback`. Inert unless a Meta upstream is usable. |
| `ROUTER_META_UNHEALTHY_TTL_S` | `300` | Seconds a Meta provider stays marked unhealthy after a failure before it is tried again. |
| `ROUTER_META_FALLBACK_MIN_RETRY_AFTER_S` | `30` | A 429 whose `retry-after` is shorter than this is read as a rate-limit blip, not as exhaustion. |
</details>

<details>
<summary><b>peek</b></summary>

| Variable | Notes |
|---|---|
| `CHEAPER_PEEK_HOME` | Override `~` for the scan (point at an alternate profile or a fixture). |
| `CLAUDE_CONFIG_DIR` | Non-default Claude Code config root. |
| `CODEX_HOME` | Non-default Codex root. |
| `CHEAPER_EVENTS_DIR` | Where the event log and `state.json` live. Default `~/.cheaper/events`. |
| `CHEAPER_LEDGER_FILE` | The lifetime-savings ledger. Default `~/.cheaper/lifetime.json`. |
| `CHEAPER_LEGACY_FILE` | The legacy per-chat file. Default `legacy_chats.json` next to the events directory. |
| `CHEAPER_DASHBOARD_URL` | Dashboard URL the savings line's "See logs" link uses instead of the local gateway's. Taken as given: it is not checked against a running gateway. |
| `CHEAPER_QUIET` | Any non-empty value silences the end-of-chat hook's stderr notices. |
| `CHEAPER_FROM_HOOK` | Set to `1` by the Stop hook; do not set it yourself. It suppresses a repeated stderr warning and makes `cheaper compact` refuse to run, so a destructive operation never runs on the hot path. |
| `GROK_HOME` | Non-default Grok CLI root; sessions are read from `$GROK_HOME/sessions` (default `~/.grok/sessions`). |
</details>

---

## How it reads your data

`peek` is a read-only, prompt-text-only scanner. It **detects 8 harnesses and reads
chat history for 7** — Cursor keeps its history in a SQLite database `peek` does not
read yet, so it is reported as unreadable rather than quietly skipped. The end-of-chat
savings line (`cheaper taglines`) is wired to a **different** 7, not the same set:
Claude Code's line ships through the plugin instead of `taglines`, and `taglines` adds
Cursor — whose chat history `peek` cannot read, but whose end-of-chat file `taglines`
can still write a line into. The overlap is 6 (Codex, Gemini CLI, Grok, OpenCode,
Copilot, PI.dev); Claude Code is peek-only, Cursor is taglines-only. Support is graded
honestly:

| Harness | Location | Status | Notes |
|---|---|---|---|
| **Claude Code** | `~/.claude/projects/**/*.jsonl` | ✅ supported | Real token counts; sub-agent sidechains (`isSidechain` + sibling `subagents/`); usage **deduped by `message.id`** (one turn spans multiple lines that repeat the same usage). |
| **Codex** | `~/.codex/sessions/**/rollout-*.jsonl` | ◐ experimental | Model from `turn_context`, messages from `response_item`; **tokens estimated** (codex counts are cumulative/version-fragile — summing would inflate). |
| **Gemini CLI / Grok / OpenCode / Copilot / PI.dev** | tool config dirs | ◐ experimental | Generic JSONL/JSON parsing; extracts what it can, fabricates nothing. |
| **Cursor** | `state.vscdb` (SQLite) | ○ not yet | DB-backed; a read-only reader is on the roadmap. `peek` cannot read this harness, but `cheaper taglines` can still install its end-of-chat line. |

Safeguards: tool-output bodies never enter the pipeline; unknown models are
unpriceable (no phantom savings); savings honor the never-upgrade ceiling. See
[`docs/peek.md`](docs/peek.md) and run the tests with `node --test cli/test/`.

---

## Layout

```
cheaper/                 # this repo — the open-source router
├── gateway/       # FastAPI proxy + SQLite monitor (Python; pytest)
├── cli/           # `cheaper` Node CLI + installer (bundles gateway + plugin assets)
│   └── src/peek/  # zero-dep `cheaper peek` savings estimator (node --test cli/test/)
├── docs/          # feature docs (peek, …)
├── HANDOFF.md     # how to cut a downloadable release
└── README.md
```

Two surfaces are intentionally kept in their own repos — leaner core, isolated build
pipelines: the **desktop app** at
[`cheaper-desktop`](https://github.com/ownasquare/cheaper-desktop) (Electron +
installers, consumes this package) and the **marketing site** (cheaper.app) at
`../cheaper-web/` (static HTML + Cloudflare Workers deploy).

---

## Sponsoring

Cheaper is free, local, and MIT-licensed — it *lowers* your bill instead of billing
you. Sponsorship keeps the estimates honest, adds more tools, and ships fixes faster.

<div align="center">

[![Sponsor](https://img.shields.io/badge/Sponsor%20Cheaper-♥-ec4899?style=for-the-badge)](https://github.com/sponsors/ownasquare)

</div>

If Cheaper shows you spend your bill never itemized, ⭐ the repo so other developers
find it, and consider sponsoring to keep routing across every tool honest.

---

## License

[MIT](LICENSE). An [Own a Square](https://ownasquare.com) project. "Claude",
"Codex", "Cursor" and the other tool names are their respective owners' marks,
listed to show interoperability.
