# Changelog

What changed in each release, described as something you'd notice using the product — not
internal refactors. Dates are the dates each version was published. Several entries are
corrections that make Cheaper's reported savings **smaller**: the old numbers were wrong,
and we would rather say so plainly than quietly ship different figures. The current release
is `cheaper@0.4.2`.


## Unreleased

### Fixed
- **Rule compaction:** `cheaper uninstall cli` now restores your original rules before it removes the command, and keeps
  the command if that fails. Before, the originals stayed left out with no command to bring them back.
- **Dashboard on a phone:** in Reports, "not covered" is no longer printed over its label, and in Monitor the Chats
  table scrolls inside its box, so its right-hand columns can be read.
- **Your own hook commands:** `cheaper install` and `cheaper uninstall` now keep a command you added to one of Cheaper's
  hook entries in Claude Code's settings. Before, the whole entry was removed.
- **Script runs on the cheapest model** (plugin 0.5.34), from the review of what was built: a session that you resume
  after switching the feature off and on again gets the instruction back; before, it never did. The helper now runs your
  command as it is, so you are asked for no permission beyond the command's own; it reports the command's own exit code,
  finds a failure in long output, keeps the log outside your repository and answers `UNKNOWN` for a run that was cut
  short. Agents that a session starts no longer get the instruction, and a features file with a damaged byte turns it off,
  as the Features tab shows.
- **Rule diet and MCP diet** (both still off by default), from their first code review: a moved or unmounted project no
  longer loses its undo record, a restore made during the first scan is no longer undone, servers named by hooks and
  agents are no longer switched off, `keep` refuses a name that means nothing, and history that cannot be read no longer
  counts as unused. From the second review: `cheaper uninstall` keeps the `cheaper` command while entries are left in a
  project, because only `restore` can take them back; `restore` finds a renamed project even when a new folder has its
  old path, and never takes a volume that is not mounted for a restored one; a project that was deleted and cloned again
  starts afresh, on Linux too; `restore --forget-missing` names what it leaves behind; a sync that could not restore a
  project says so; a failed write leaves no copy of your settings file; each project keeps its own backups; and MCP
  sizes count each tool name once. With rule compaction installed, the rule diet leaves a rule's shorter copy out
  together with the rule and brings both back together; from the third review, a rule file called `constructor.md`
  keeps its exclusion, and a compaction record that cannot be used changes nothing in a project. See the review
  sections of the two docs in `docs/plugin/`.

### Added
- **Script runs go to the cheapest model, on by default** (plugin 0.5.26, switch `script_runner`, Claude Code only). The
  session is asked to hand test, build, gate and other script runs, and the reading of their output, to the helper agent
  `cheaper-script-runner`; failures are still fixed by the session. The model can ignore the line, and no saving is
  measured. Off: the Features tab or `CHEAPER_SCRIPT_RUNNER=off`.
- **Rule compaction is a switch on the Features tab, on by default** (plugin 0.5.25). It uses your own tokens, edits
  your Claude Code user settings file and makes the model read checked shorter copies of your rule files. That a model
  behaves the same was not measured, and no saving is measured. `cheaper rules compact off` stops it. A blank
  `CHEAPER_RULE_COMPACT` now counts as unset.
- **Rule compaction in the background** (plugin 0.5.24; the switch is still off by default). `cheaper rules compact
  build` writes and checks shorter copies with two runs of your own `claude`, and `skip` leaves a file out. With the
  switch on, Cheaper looks for new and changed rule files after a session start or a command, within limits (one run at
  a time, 300,000 tokens a day, one build of a file a day). Claude Code tells you before the first run and after each
  one, and `cheaper rules compact off` stops it. See
  [docs/plugin/2026-12-29-rule-compaction-model-calls.md](docs/plugin/2026-12-29-rule-compaction-model-calls.md).
- Rule compaction: an answer from another model than the one asked is now refused (the program's `modelUsage` names the model asked for), and a `claude` that stays alive after its answer no longer loses it.
- **Rule compaction, finishing touches.** `cheaper rules compact status` shows the runs, the tokens used and skipped
  files. A rule file you delete, `skip` or give `paths:` leaves the loaded set by itself. `cheaper uninstall
  rule-compact` turns the feature off; a plain uninstall removes its run and work folders, and keeps the `cheaper`
  command if the originals could not be restored.
- **Rule compaction, install and off** (not listed as a switch yet). `cheaper rules compact install <work folder>`
  loads a copy that passed its check in place of the original rule file, after a self-check of your `claude`. It adds
  one exclude and one SessionStart hook to your Claude Code settings; `cheaper rules compact off` takes them back.
  A rule your project leaves out by path still loads as a copy, so the model is told it does not apply there
  (plugin 0.5.22).
- **Rule diet** (plugin 0.5.14), a switch on the Features tab, off by default. Cheaper stops Claude Code from loading
  global rule files that a project's history shows no sign of using; `shadow` only records what it would leave out, and
  `cheaper rules restore` puts everything back. No saving is measured yet. See
  [docs/plugin/2026-12-29-rule-diet.md](docs/plugin/2026-12-29-rule-diet.md).
- **MCP diet** (plugin 0.5.17), a switch on the Features tab, off by default. Cheaper finds MCP servers that a
  project's history never calls or names. `shadow` only records them; `on` leaves their tools out of that project
  (the model then cannot call them), and `cheaper mcp keep <name>` or `restore` brings them back. No saving is measured
  or claimed. See [docs/plugin/2026-12-29-mcp-diet.md](docs/plugin/2026-12-29-mcp-diet.md).
- **Block handover** (plugin 0.5.15), a switch on the Features tab, off by default. When a long-running Claude Code
  session finishes a block of work, the plugin tells it to write a short brief, continue in a new session with the same
  name and leave the old one for you to archive, so the next block does not carry the old history. See
  [docs/plugin/2026-12-29-block-handover.md](docs/plugin/2026-12-29-block-handover.md).
- **Spend notices and a plan score** (plugin 0.5.11), all switches off by default. In Claude Code the plugin can tell you
  when the last turn ran many repo-wide searches or read a large file whole, and when several other sessions are active.
  `cheaper plan-score <dir>` scores a Spec Kit plan from 0 to 1 with a finding for every point lost, and with the plan
  switch on, a typed speckit-analyze or speckit-implement gives the model those findings. Nothing is blocked and no
  saving is claimed. See [docs/plugin/2026-12-29-spend-notices.md](docs/plugin/2026-12-29-spend-notices.md).

### Changed
- **Idle-thread advisor**, on by default (Features tab): the Claude Code plugin warns when a session's prompt cache has
  expired, on resume too (plugin 0.5.9), and tells the model to prefer a fresh thread or subagent over reloading an idle one.
- **The Opus solver no longer offers itself on a session running a stronger or unknown model** (plugin 0.5.6). It does so
  only when the session's model is known to be weaker than Opus. Asking for it by name works as before.
- **Cheaper no longer asks a model to read, write or think less unless you choose it** (plugin 0.5.5). The policy,
  the reminder, the skill and subagent descriptions and the rules for other tools lose those requests. To choose them:
  `cheaper stop-trippin --thrift`, `CHEAPER_COMPACT_GUIDE=1`, or ask for the `token-thrift` or routing skill. The policy
  hook now runs at session start only. An update names servers an earlier install switched off without asking and offers
  to bring them back. See [docs/quality/text-for-the-model.md](docs/quality/text-for-the-model.md).
- **`cheaper install` now reports the AI-coding tools that are really on your machine.**
  - The "Agent" row is gone. Its check matched any program named `agent`, and on at least one
    machine that program was the Grok CLI, so it reported a tool that was not installed. Cursor's
    terminal agent is now detected by its own name, `cursor-agent`.
  - Cline is now detected by its `cline` CLI and its VS Code extension, and Sourcegraph Cody by
    its VS Code extension. Both were missed before.
  - Goose and Qwen Code are detected.
  - Bolt, v0 and Replit show "cloud-only, no local client" instead of a guessed folder.
  - Tools Cheaper only detects are labelled `detect-only`, not `experimental`.
  - The new matrix `docs/harnesses/2026-12-15-harness-coverage-matrix.md` says, for every tool,
    whether its calls can go through the gateway and whether `cheaper peek` can read its usage.
    Codex (OpenAI Responses API) and Gemini CLI cannot route through the gateway today, and the
    matrix says so.

- **`cheaper taglines` writes a much shorter block.** Each harness loads that block into every
  request, so its size is paid on every turn. It went from 1,054 bytes to 423 and asks for the
  same things: run the exact command, show only its output, and add nothing when it prints
  nothing. Run `cheaper taglines` again to refresh files written by an older version.

### Added
- **`cheaper compaction`** shows each harness's auto-compaction threshold.
  - `--at <pct>` sets one threshold everywhere Cheaper can safely write it:
    - Claude Code: `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`
    - Gemini CLI: `model.compressionThreshold`
    - OpenCode: `compaction.buffer`
  - Each setting was confirmed in that tool's own docs, and each is written only into a file
    that is plain JSON.
  - `--remove` puts back whatever was there before, unless you have changed it since.
  - Cheaper never picks the number for you. Compacting earlier sends less context on each
    turn but drops context the agent may need to read again.
  - Codex, Qwen and Pi are listed with their setting and the reason they are not written.
  - Nothing runs unless you ask: it is not part of `install --all`.

### Fixed
- The gateway no longer returns a compressed answer that cannot be read, and a fault in its own routing now sends your request unchanged instead of failing it.
- **The dashboard's feature evidence works when the gateway asks for a token.** Feature verdicts, "Feature
  impact" on Reports and "Chats" on Monitor stayed empty for anyone opening the dashboard with a token,
  because the gateway refused the page's own requests.
- **The Features list no longer jumps down when its evidence arrives.**
- **`cheaper peek` no longer opens files in `~/.pi` outside Pi's sessions folder.** It used to
  walk all of `~/.pi`, which includes `agent/auth.json`, and read any JSON file there as chat
  history. It now reads `~/.pi/agent/sessions` only.

### Added
- **`cheaper desktop` (alias `cheaper menubar`)** installs and launches the Cheaper menu bar
  app from a local build (`--from <dmg|app|zip|exe>`, or a sibling `cheaper-desktop/dist`).
  It records the gateway port in `~/.cheaper/desktop.json`. `--autostart` opens the app at login and
  registers the gateway's login entry. `--print` shows the steps without changing anything.
  Nothing is downloaded. The app itself lives in the `cheaper-desktop` repo.
- **A savings-profile control beside the feature switches (Speed, Balanced, Quality; Balanced is selected by
  default).** On the Features tab of the dashboard (which is also what the desktop app shows) and on the web
  admin page, one choice applies a set of feature states together, and every individual switch still works and
  still wins. A profile only turns a feature on when it has been measured on real traffic, and no feature has
  been yet, so today every profile switches nothing and upgrading changes nothing: the control says so, and says
  which features each profile is waiting for. A setting you made yourself, a setting in the environment, and the
  kill switch always beat a profile, and a profile never turns anything off. Details in
  `docs/feature-toggles/2026-12-22-savings-profiles.md`.
- **The closing line and the dashboard show what the token-saving layers did, apart from routing
  savings.** After a chat that went through the gateway, the line can add one clause, for example
  "Token-saving layers, each on its own basis and apart from routing (gateway calls only): trim 12.4K
  tokens (provider-reported, gross, about $0.09)", and the Dashboard tab ends with a matching panel.
  Layers are never added to your routing savings or to each other. A layer's dollar value shows only when
  every event could be priced and the layer spent no tokens, and nothing prints until a layer has
  recorded a saving (today only `trim`, `delta` and `hoist` do, each off unless you switch it on). The
  chat is found by the provider request ids in its transcript, and that join has not yet been confirmed
  on a real chat. Details in `docs/infra-savings/2026-12-21-per-layer-savings-tagline-dashboard.md`.

- **A tool-schema observer (`tool_subset`, off by default, shadow only).** With
  `CHEAPER_LAYER_TOOL_SUBSET=shadow`, or the new switch on the Features tab, the gateway records per request
  how large your tool definitions are, how often a session's tool set changes, and which tools it would keep,
  with what dropping the rest would be worth after the cost of the cache break a change causes. It never
  removes a tool and never edits a request: the tool block is the first block of the provider's cached
  prefix, and nothing the gateway can see says a model needed a tool it was not sent. Details in
  `docs/infra-savings/2026-12-20-tool-subset-layer.md`.
- **A Features tab in the dashboard, with an on/off control for each token-saving feature.** The four
  caching and length layers (`hoist`, `delta`, `budget`, `prefetch`) can be set to off, shadow or on
  and the change applies to the next request; the features the gateway reads only when it starts show
  as "Needs restart", and the two that nothing calls yet as "Not wired". The environment kill switch always
  wins. The desktop app shows the same tab. This sets no plan and no price. Details in
  `docs/feature-toggles/2026-12-21-features-tab.md`.

- **Gemini can be routed on the OpenAI-compatible route (opt-in, off unless you set it).** With
  `OPENAI_COMPAT_FAMILY=google` and `OPENAI_UPSTREAM_URL` pointing at your Google host, a request that
  names a Gemini model is answered by the cheapest Gemini model that fits it, and a model you named is
  never upgraded unless you allow it. A request that names another vendor's model is passed through
  untouched. Thinking effort is advice only for now: it is not written into your request. The model
  ids and prices are the owner's figures and were not checked against Google's docs. Details in
  `docs/gemini-routing/2026-12-21-app-wiring.md`.
- **Qwen can be routed on the OpenAI-compatible route (opt-in, off unless you set it).** With
  `OPENAI_COMPAT_FAMILY=qwen` and `OPENAI_UPSTREAM_URL` pointing at your Qwen host, a request that names a
  Qwen model is answered by the cheapest Qwen model that fits it: simple requests go to `qwen3.8-flash`,
  implementation work to `qwen4-max`, `qwen3.8-max-0902` is never chosen, and a model you named is never
  upgraded unless you allowed upgrades. An open-weight model you named stays that model. A request naming
  any non-Qwen model is forwarded untouched. If your host spells the ids differently, set
  `ROUTER_QWEN_MODEL_MAP`. Nothing changes for any other setup. **What it does not do yet:** it sets no
  reasoning effort on your request, it cannot pick between hosts (it forwards to the one upstream you
  configured), and it does not use live prices, a Coding Plan, or retry counts, so it prices from a built-in
  table. Those prices and model names come from a specification and have not been checked against any
  provider; `peek` reports no dollar saving for Qwen rows. Details in
  `docs/qwen-routing/2026-12-21-app-wiring.md`.
- **`peek` shows the Grok CLI's own cost figure for Grok Build.** Grok Build runs its models under ids
  like `grok-4.7-build`, which have no published price, so peek used to withhold every dollar for a
  Grok user and show only tokens. The Grok CLI records its own cost for each call, and peek now prints
  it on its own line, `Reported · Grok  $… · N of M calls`, even while the catalogue dollars stay
  withheld. It is labelled as the CLI's figure: not a catalogue price, not a statement of what you paid,
  and never added to the other lines or used to claim a saving. It is read per call only (the CLI's
  per-turn and per-session totals are skipped, so nothing double counts), and a call with no usable cost
  shows nothing rather than `$0.00`. Details in `docs/peek/2026-12-20-grok-reported-cost.md`.
- **Meta (Llama / Muse) routing (opt-in, off by default).** Set `ROUTER_META_UPSTREAMS` to name the Meta
  providers you can reach and a request that names a Meta model is routed to the cheapest healthy one, never
  above the model you asked for. `ROUTER_META_FALLBACK=true` additionally overflows a quota-exhausted answer
  from another vendor to Meta, visibly (`x-router-meta-fallback`) and logged. Your own API keys are never sent
  to a Meta provider. Details, and what is not verified, in `docs/meta-routing/2026-12-20-meta-gateway-wiring.md`.
- **Kimi K3 routing layer (reachable only through the opt-in Moonshot route below).** `kimi-k3.1-pro`
  and `kimi-k3` are priced and recognised as a Moonshot family, so a request naming one is
  vendor-guarded instead of being silently answered by another vendor's model. A decision layer
  picks between them (K3.1 Pro by default; K3 only for very long context or an explicit `max`
  effort, and never as an upgrade over a model you named unless you allowed upgrades), and any
  Kimi K2-series model is refused outright: Moonshot is retiring that series by the end of
  December 2026. The Moonshot-facing route is described next.
  The prices and benchmark figures are not read from Moonshot's own tables, and two of the
  brief's routing rules disagree with Moonshot's pages (a K3 context threshold and batch
  pricing). Details in `docs/model-catalog/2026-12-20-kimi-routing.md`.
  **Serving Kimi (owner chose option C and ordered it applied, 2026-12-20): live on the gateway when configured.** Kimi is a separate
  Moonshot route (`OPENAI_COMPAT_FAMILY=moonshot`, or an `api.moonshot.ai` / `api.moonshot.cn`
  upstream), not a tiered route-target family, so the price catalog and its route-target rules are
  unchanged and `kimi-k3.1-pro` is never labelled a cheap-tier model. A K2-series id gets a clean
  HTTP 410 before any request is sent, and each refusal is counted in the usage log (never priced). It is applied
  (`docs/model-catalog/2026-12-20-kimi-upstream-app.patch`), so a gateway started with that setting
  now sends Kimi requests to Moonshot using your own key; nothing changes for other setups. **What this costs:** `peek` will report $0 saved on Kimi rows while the gateway
  really moves `kimi-k3` to `kimi-k3.1-pro`, because the savings estimator has no route targets for
  Moonshot; and the Kimi decision logic has no JavaScript twin, so the JS/Python policy-parity gate
  cannot check it (its only guard is its own Python tests). Not verified against the real Moonshot
  API. Design and measurements: `docs/model-catalog/2026-12-20-kimi-upstream-design.md`.
- **Gemini 4 models priced; Gemini routing layer added but not wired.** Carbon, Neon, Helium
  and Hydrogen are now in the price catalog, so `peek` and the reports price usage of them
  (they used to be unpriceable) and the savings estimator now counts them. A separate decision
  layer picks a Gemini model and thinking level per task, prices Carbon inside Antigravity at
  its 3x quota weight and carries the Gemini 3.8 Flash price doubling on 2027-01-01, but the
  gateway has no Google-facing route, so no request reaches that layer today. The model
  figures are the owner's and were not checked against Google's docs. A route never raises
  effort above the one you sent, or the named model's default when you sent none. Details in
  `docs/gemini-routing/2026-12-20-gemini-antigravity-router.md`.
- **Grok reasoning-effort routing (opt-in, off by default).** With `ROUTER_GROK_EFFORT_ROUTING=1`
  and an xAI upstream, the gateway can set `reasoning_effort` on a request whose caller wrote none.
  It never overwrites an effort you set, never touches a passthrough, and never raises effort
  above what you asked for. Details, and what is not verified, in
  `docs/model-catalog/2026-12-20-grok-effort-routing.md`.
- **Composer 2.5 is priced** (`$0.50 / $2.50`; Fast `$3 / $15`) and recognised as an xAI model, so
  a request naming it is vendor-guarded and tier-capped. It is not a routing target: the vendor
  documents it only inside Grok Build, with no HTTP API.
- **Token-thrift in the Claude Code plugin (plugin 0.5.0; the repo was already at 0.4.1 when this landed).** The routing policy is no longer
  injected on every prompt: it is injected once at session start (and after compaction), with a
  210-byte reminder every 25 prompts (`CHEAPER_POLICY_REFRESH`). Each copy used to stay in the
  transcript: over 50 prompts the policy cost 169,422 bytes, and now costs 4,274. New `token-thrift` skill plus
  `hooks/thrift.js`:
  - a `/compact` nudge past ~100k tokens of context (`CHEAPER_COMPACT_AT`), and a fresh-session
    nudge after an idle gap longer than the prompt-cache lifetime. Both are shown to you as a
    system message and cost the model no tokens;
  - an opt-in cap on oversized Bash and MCP output (`CHEAPER_TOOL_OUTPUT_CAP`, for example 12000), which keeps the
    head and tail and says more is available. Off by default, because it rewrites what the model sees;
  - compaction instructions that keep decisions and paths and drop stale tool output (now only when chosen, see above);
  - an opt-in tool-call cap per prompt (`CHEAPER_MAX_TOOL_CALLS`, for example 500) and an opt-in session token cap
    (`CHEAPER_SESSION_TOKEN_CAP`). Both are off by default, because they can stop work;
  - hook state is kept only in the plugin data directory; with none available the hooks write nothing;
  - a daily check that flags always-loaded instruction files over ~8k tokens, and MCP servers or
    plugins that are enabled but unused in recent sessions.
- **`stop-trippin` now also writes a short "Spend fewer tokens" section** into Codex, Cursor, Copilot,
  Gemini, Grok, OpenCode and PI.dev, which have no hooks. The Claude Code rules file does not get
  it, because the plugin already delivers it there. Every new piece of guidance has a token budget
  test (`cli/test/thrift_budget.test.js`). Now written only with `--thrift`, see above.
- **`cheaper report`** — a printable terminal report of what is actually happening with spend,
  savings and tokens. It shows spent, spent without Cheaper (spent + saved), saved in dollars
  and percent, and input/output/cache-read/cache-write tokens. It breaks these down by model,
  content tier, harness and day, with a per-model token-share bar, a daily bar chart and a
  one-line sparkline.
  - Periods: `-p today|7d|30d|month|all`, or `--from/--to YYYY-MM-DD`.
  - Output: colour on a terminal; `--plain` (or any pipe, or `NO_COLOR`) is strictly 7-bit
    ASCII with no escape codes, so it prints or pipes to a file unchanged; `--json` returns
    the whole model (`schema: cheaper.report/1`).
  - Fits 60, 80 and 120 columns. An empty store, a period with no calls and an uncovered
    period each say so plainly instead of printing a page of `$0.00`.
  - It only renders: every figure comes from the event store (`reportWindow`,
    `reportBreakdown`, `reportTrend`). Gateway-measured and transcript-estimated totals stay
    in separate blocks and are never added together. A test pins the report's totals to the
    `peek --tagline` figures for the same chat.
  - Insights under the breakdowns: the costliest calls, harnesses compared (spend per call and prompt-cache hit
    rate), sessions with prefix churn, sessions with a cost jump, and rule-based tips. `--weekly` gives the
    last 7 days.
  - **By project is not available.** The event store deliberately records no path or
    project name, and the report says so.
- **`cheaper estimate --tokens N [--out N] [--model ID]`** — what a job would cost before it runs, priced at
  each tier's route target from the catalog.
- **Any provider, any model: OpenRouter, Hugging Face and TGI.** New gateway mounts are
  `/openrouter/v1`, `/hf/v1` and `/tgi/v1`. Each forwards your own key **only** to the provider
  you named, and has its own catch-all, so a `GET /models` from an OpenRouter client can no
  longer reach api.anthropic.com.
  - Calls are recorded as `openrouter:…`, `hf:…` or `tgi:…`. Peek and the ledger can show the
    provider and the model apart.
  - **Spend is priced from the provider's own price.** That is the reviewed catalog for vendor
    models on OpenRouter, and otherwise the provider's dated public price list. `:free` is $0
    because it is published as $0. Every other unknown is **unpriced**, never $0 and never a
    neighbour's rate. TGI is always unpriced, because it bills per hour.
  - **No savings are claimed for calls Cheaper passes through**, which is the default on these
    mounts. OpenRouter routing is opt-in per vendor (`CHEAPER_OPENROUTER_ROUTE_VENDORS`). It
    only lands on a real OpenRouter slug that the reviewed catalog prices as no more expensive.
  - **Local models** at `/local/v1` (set `CHEAPER_LOCAL_URL`). They are recorded as $0 billed
    spend with the price source `local`.
  - **Opt-in cost features:**
    - `CHEAPER_OPENROUTER_LOW_STAKES_MODEL` sends requests with no escalation signal to the model
      you name, often a `:free` one. It does so only when that model is listed and costs no
      more. The saving is the difference between two published prices.
    - `CHEAPER_HF_CHEAPEST_PROVIDER` pins an unpinned HF model to its cheapest live provider.
      Your bill is lower, but no saving is claimed, because there is nothing honest to compare
      against.
  - **Spend by provider:** the gateway summary gains `by_provider` (calls, priced, unpriced,
    spent and saved for each provider).
  - Setup: `docs/providers/`.

- **`stop-trippin`** — installs a workspace-agnostic rule set into every detected agent harness
  (Claude Code, Cursor, Codex, Grok, Copilot, Gemini, OpenCode, PI) that stops agents repeating
  avoidable mistakes. `npx cheaper install --stop-trippin`, and **included in `--all`**.
  - Included in `--all` deliberately, unlike `autostart`: it starts no process and opens no port.
    It writes a managed, sentinel-delimited block that a re-run replaces and `--remove` deletes,
    leaving surrounding user text intact. And it pays for itself in the thing this CLI exists for —
    an agent that assumes instead of checking does the work twice, and the second pass is billed.
  - `cheaper stop-trippin scan` mines this machine's own agent history for new patterns.
    **Never part of `--all`**: reading local history is a far larger blast radius than writing a
    rule file, and that has to be an explicit decision. The scan drops tool-call inputs and
    tool-result bodies wholesale by shape, so no credential printed by a past command can reach the
    output; credential-shaped strings in surviving narrative are redacted as a second net.
  - Rule content derived from mining real agent transcripts: the dominant signals were
    "pre-existing" (35.3% of all self-corrections) and "silently" (23.5%).
  - Managed blocks now fail closed when their start/end markers are missing, reversed, or
    duplicated. Reinstall and uninstall leave the whole file byte-for-byte unchanged instead of
    guessing a range that could consume intervening user text.
  - The scanner now reads current Codex `response_item` message envelopes while continuing to
    reject tool-call arguments and tool-result payloads by shape.
  - `--harness` now requires exactly one known value and exits non-zero for missing, flag-shaped,
    conflicting, or unknown selectors; invalid targeting can no longer widen into every detected
    harness.
  - The install/status/uninstall lifecycle is complete: status verifies the exact installed rule,
    default uninstall removes it, and scoped uninstall reports malformed state without mutation.
  - The documented aliases now all dispatch, including the literal `stop-strippin` spelling, and
    CLI help plus README agree that the default set is exactly
    skill+agents+hook+gateway+cli+stop-trippin (never autostart).

### Changed
- **The dashboard opens without a token on your own machine.** The "See logs" link at the end of
  a chat, a bookmark, or a typed `http://localhost:8787/dashboard` now shows your numbers instead
  of the "needs its local token" page. Before, only `cheaper dashboard` got in, and only until the
  browser was restarted.
  - Only a request that is provably local skips the token: it must come from loopback, address
    the gateway as `localhost`, `127.0.0.1` or `::1`, and carry no other site's `Origin`. So a
    page on another `localhost` port, or a DNS-rebinding domain, still cannot read your usage.
  - Anything else still needs the token: a gateway you expose with `CHEAPER_HOST`, or a request
    relayed by a proxy.
  - The trade-off: any account or program on this Mac can now read the record over loopback. On a
    Mac you share with other user accounts, set `CHEAPER_REQUIRE_TOKEN=1` to restore the old gate.
  - `cheaper dashboard` now opens the plain URL, so the secret no longer lands in your browser
    history, and a local visit no longer stores it in a cookie that browsers send to every
    `localhost` port.

### Added
- **A clean-install acceptance test** (`tests/e2e/acceptance/`). It packs the CLI, installs it into
  a throwaway home, routes a mix of calls through a recording stand-in for the Anthropic API (no
  paid calls), and checks that the gateway, `cheaper peek --tagline` and the dashboard (light and
  dark, desktop and mobile) all show the spend and savings computed independently from
  `model_prices.json`.
- **Mistral routing now targets Mistral 5 Nano, Mistral 5 Flash and Mistral Large 4**
  (cheap / mid / top; `$0.105/$0.30`, `$0.21/$0.60`, `$0.70/$2.10` per million tokens),
  replacing Ministral 3 8B, Mistral Medium 3.5 and Mistral Large 3. Mistral lists Medium 3.5 and
  Large 3 as deprecated; both stay **priced**, so old transcripts still price, but nothing is
  routed to them. What you will notice on a Mistral route:
  - A Mistral model whose own price is at or under Nano's (Devstral Small 2, Ministral 3 14B / 8B
    / 3B, Mistral Nemo) is **passed through**, not moved onto a dearer model. A caller on the
    deprecated Large 3 asking a hard question is passed through too: Large 4 costs more, and the
    price ceiling wins over the vendor's "use Large 4".
  - Mid-tier Mistral models (Medium 3.5, Magistral Medium, Devstral 2, Codestral, Mixtral 8x22B)
    are now routed to Flash instead of passing through or dropping a tier, so their estimated
    saving appears where it used to be absent. Savings estimates for Mistral callers change in
    both directions. Nano and Flash are in Public Preview and Mistral can change them under the
    same id. Rates were read from docs.mistral.ai on 2026-12-20; no live request has been sent
    with these ids. Details, the reconciliation and what is unverified are in
    `docs/model-catalog/2026-12-20-mistral-route-targets.md`.

### Fixed
- **`cheaper gateway serve` no longer dies of a stop signal that arrives while it is starting the
  gateway.** It registered its SIGTERM/SIGINT/SIGHUP handlers a moment after launching uvicorn, so a
  stop landing in that gap killed the launcher and left uvicorn holding the port. The handlers now
  exist before uvicorn is launched, and a stop that arrives first is passed on once uvicorn exists.
  Details in `docs/ci/2026-12-21-sigterm-flake-cause.md`.
- A route map containing `composer-2.5` used to switch the cross-vendor guard off for every
  request on that route (the id had no vendor family).
- **xAI (Grok) reasoning calls were recorded with too few output tokens.** xAI reports its
  reasoning tokens beside `completion_tokens` instead of inside it, and the gateway read only
  `completion_tokens`: a call billed for 120 output tokens was stored as 1. The gateway now adds
  the reasoning tokens when the response's own `total_tokens` proves they were left out, so OpenAI
  calls (where reasoning is already inside) are not double-counted. Older rows are not rewritten.
  Details in `docs/model-catalog/2026-12-20-xai-reasoning-usage.md`.
### Fixed
- A model id that names a provider namespace (`z-ai/glm-4.6`, `openai/gpt-5.5`, `x/y:free`) sent
  to `/v1/messages` or `/v1/chat/completions` now passes through unchanged. Before, an id from a
  vendor the router did not recognise could be swapped for a Claude model. On an
  OpenRouter-style upstream, an id could also be rewritten to a bare one that the upstream does
  not serve.

## 0.4.2 — 2026-08-19
`npx cheaper install --all` now installs the `cheaper` command it spends the rest of its
output telling you to run.

- **`cheaper install` and `cheaper install --all` now install the CLI launcher.** They did
  not, and the install that followed reported nothing but green ticks and then did not
  work: the very first command it printed — `cheaper gateway start` — failed with
  `zsh: command not found: cheaper`. The invisible half was worse. The same run writes the
  literal string `cheaper peek --tagline …` into the global-instructions file of every
  harness it detects, so an install that printed "✓ tagline wired" for Codex, Copilot and
  the rest had in fact wired instructions that could never execute, and nothing would ever
  have reported it. A launcher is one file and it is ours to write, so it is no longer
  optional. `autostart` remains opt-in and is still unreachable from `--all`.
- **The autostart question is no longer asked when it cannot be answered.** It was offered
  whenever the gateway installed, but a login entry points at the stable CLI copy at
  `~/.cheaper/cli`; without it, answering yes returned `✗ nothing to autostart`. Because
  the answer is remembered per machine, that spent the one question this install ever asks
  on an outcome already known to fail.

## 0.4.1 — 2026-08-10
Cheaper can start itself at login and survive a reboot, and it has stopped claiming success
it never checked.

- **Cheaper can now start itself at login, if you ask it to.** `cheaper autostart enable`
  registers a per-user login entry — a LaunchAgent on macOS, a systemd user unit on Linux, a
  Scheduled Task on Windows — that starts the gateway and brings it back if it crashes.
  Nothing came back after a reboot before this. It is **opt-in only**: neither
  `cheaper install` nor `cheaper install --all` can ever register it, you have to name it.
  `cheaper autostart disable` deregisters the entry and deletes the file it wrote, and
  `cheaper autostart status` re-checks that the paths it recorded still exist, so upgrading
  Node no longer leaves a login entry crash-looping in silence.
- **The end-of-chat line no longer shows a dashboard link when the gateway isn't running.**
  It used to print the dashboard address on every chat without ever checking it, so clicking
  it gave a connection error. The link now appears only when the gateway actually answered.
- **An unreachable gateway now says so.** When Cheaper can't reach the gateway it falls back
  to estimating from your local chat history — and it used to do that silently, while a
  gateway that answered with stale data got a visible warning. The unreachable case now gets
  a notice of the same weight, naming the port it tried.
- **`cheaper gateway start` no longer reports success for a gateway that died.** If a second
  gateway couldn't claim the port and exited immediately, the command still printed a green
  "started" tick — and `cheaper gateway stop` afterwards could no longer reach the real one.
- **`cheaper status` no longer shows a stopped gateway in green.** It was already asking the
  gateway whether it was alive, then colouring the answer as though it were.
- **`cheaper gateway stop` now confirms it is stopping Cheaper's gateway.** After a reboot
  the recorded process id can belong to something else entirely, and stopping the gateway
  could have signalled an unrelated program. If that check can't be made, the command
  refuses to act rather than assume.
- **A real `--port` flag,** plus `cheaper gateway restart` and `cheaper gateway serve` for
  running the gateway in the foreground under a supervisor. The dashboard launcher, the
  freshness checks and the end-of-chat line now all use the port the gateway actually bound
  instead of assuming 8787 — which matters as soon as autostart picks 8788 because 8787 was
  busy.
- **`cheaper status` now re-checks everything the installer wrote,** not just one of the six
  places. Five of them were never re-verified, which is why switching accounts in your
  coding tool could break the setup with nothing reporting it.
- **Mistral requests are answered by the tier they were sold as.** The middle slot held a
  model catalogued a tier below it and the top slot a mid-capability model, so a mid-tier
  request was answered one tier down, and a hard request that escalated was answered by a
  mid-capability model while being reported as top tier. The corrected top-tier target is
  both more capable and cheaper than the one it replaced.
- **Every price in the catalog was re-read against its vendor's own page.** 71 of 75 rows
  could be checked against a live pricing sheet and every one of them already matched, to
  the cent. What was missing was **six OpenAI long-context tiers** the vendor publishes and
  Cheaper did not carry — an undercount on exactly the long inputs where the rate changes.
- **`cheaper peek` now reports how many calls were actually re-routed,** beside the existing
  count of calls that were eligible for a cheaper tier. Those are two different sets, and
  showing only the second invited you to derive the dollars from a number the dollars don't
  come from. A `Routing` line appears only when the two counts differ — that is, exactly
  when reading them as one number would mislead you.
- **A route whose target has no published price is now named and counted.** It moves no
  money, which is correct, but that left a `0` you couldn't tell apart from a measured one.
  Cheaper now says which models need a price, and a report written before these counters
  existed shows a dash rather than a fabricated zero.
- **Status labels in the savings report say what they mean.** A window whose figures can't
  be published — because the store's own state couldn't be read — was rendered in the same
  visual weight as a mild "these figures are provisional", and two statuses explained
  themselves by repeating their own name.
- **Linux downloads are current, and arm64 is a first-class target.** The Linux `.deb`,
  `.rpm` and `.AppImage` downloads had been serving the **0.1.0** build for days, and the
  Windows installer was three days old; all now serve the current release. New
  `arm64` `.deb`, `.rpm` and `.AppImage` builds ship alongside them.
- **AppImage downloads are linked from the site.** They were being published and never
  offered anywhere you could see them, on either the download page or the thank-you page,
  with per-architecture install steps.
- **Cheaper stops overstating what it is wired into.** A menu entry named a desktop app it
  has no integration with — every path it touches belongs to the Codex command-line tool, so
  it says `Codex CLI` now, and two neighbouring labels had the same overclaim. The
  documentation now says where you first meet it that routing is opt-in in every tool,
  including Claude Code, and the end-of-chat line no longer credits Cheaper for a tool's own
  model choices when it was never routing them.

## 0.4.0 — 2026-08-08
The router stops ratcheting up to the priciest model, and the dashboard stops publishing
unmeasured arithmetic under a headline that reads as measured.

- **Routing now looks only at your current message,** not your whole conversation history or
  either side's system prompt. The old router classified the entire transcript every time,
  so one matching word anywhere in a chat pinned every later turn to the most expensive tier
  for the rest of that conversation — a one-way ratchet that never came back down. Replayed
  over roughly 47,000 real calls, the old behavior routed 89.9% of traffic to the top tier
  and saved 2.03%; scoping the classifier to the current turn took the same traffic to 28.7%
  saved.
- **The cheap triage classifier was reading the wrong end of your chat.** With the whole
  conversation concatenated, the text it actually saw was the system prompt and the oldest
  messages — the request it was supposed to classify had been truncated away entirely.
- **The gateway now refuses to substitute a different vendor's model.** A request naming one
  company's model could previously be served a different vendor's model, and the call would
  succeed with nothing in the response indicating the swap — so a harness comparing vendors
  through Cheaper was measuring the same vendor every time.
- **The "never spend more than the model you asked for" ceiling now covers every model.**
  It had no effect for 62 of 89 model ids, because Cheaper couldn't place them in a tier and
  no tier meant no ceiling. A cheap model paired with a hard question was being upgraded on
  a setup where upgrades are switched off.
- **Hard, correctness-critical requests** (concurrency, security, proofs and similar) are
  protected from being downgraded to save money. This is a downgrade veto, not an upgrade:
  Cheaper still never routes a request to a model pricier than the one you asked for.
- **A saving is no longer picked for having the friendlier sign.** When the measured figure
  and the estimated one disagreed, Cheaper chose between them by which was larger — so a
  measured **loss** of $2.00 could print as "saved about $84.00" and write $84 into your
  lifetime total.
- **A call the price catalog can't value is no longer counted as spend.** It was being added
  to `Spent` at *today's* rate, which is wrong for anything priced under a promotion that
  has since expired, and moves on its own when a promotional window opens or closes. It is
  now excluded from every dollar total and counted only in a named exclusion bucket, so the
  dollars and the call counts reconcile.
- **`vs all-frontier` can show a loss.** It was floored at $0.00, so a period where routing
  cost more than the all-frontier baseline read as an honest, measured break-even. A real
  negative is now shown as one.
- **`cheaper peek` reads your live gateway settings instead of assuming the defaults.**
  Measured against one real history on the same day, the difference was **$470 of
  over-claim, 6.2%** — Cheaper was pricing the middle tier against a model on a promotional
  rate while the gateway was actually routing to a different, list-priced one. An
  unreachable gateway is now an answer ("assuming defaults"), not an error, and the
  assumptions it made are listed.
- **Models Cheaper can't route are moved out of the headline, not zeroed.** Four of six
  model families have no routing endpoint at all; their spend still counts toward what you
  paid, and their savings are reported separately instead of quietly inflating the top-line
  number.
- **The dashboard's headline can no longer be read as measured by accident.** On one real
  machine, 90 of 94 recorded calls were probes that returned no output tokens, and the
  measured path had never once fired — yet the whole figure was published under a headline
  that reads as measured. Cheaper now publishes how many calls were measured against how
  many weren't, explains the wall of `$0.00` in the log rather than papering over it, and
  a figure with no measured basis has to be asked for by name.
- **"Live" now means data arrived, not that a socket is open.** An idle gateway looked
  identical to a busy one. Cheaper now reports how old the newest call is, and an empty
  store says so instead of showing a fabricated zero.
- **The desktop app no longer leaks its access token into browser history.** "Open dashboard
  in browser" was putting a long-lived token in the address bar; internal windows now pass
  it invisibly.
- **The desktop app adopts a gateway it left behind.** A crash or force-quit used to strand
  the gateway holding the port, after which the next launch could neither stop nor restart
  it while the menu bar read "Gateway: stopped".
- **The desktop app updates itself,** and only pages Cheaper serves can reach its privileged
  bridge — any link, redirect or script-driven navigation previously carried it to whatever
  page loaded next.

## 0.3.0 — 2026-08-07
Savings are recorded per call at the time the call happened, priced from a real per-model
catalog, and a period Cheaper can't vouch for says so instead of showing $0.00.

- **Retired Opus pricing was being applied to current Opus work.** A single hardcoded rate
  bucket valued all top-tier Anthropic usage at Claude Opus 4's retired rate, 2.74× the real
  cost of Opus 5. Replaced with a per-model price catalog transcribed from each provider's
  own pricing page, with the transcription date recorded.
- **An unrecognized model no longer inherits a neighboring model's price.** Matching used to
  fall back to the nearest older entry, so a newly released model silently adopted a retired
  rate. Matching is now exact; a model with no published price is unpriceable and
  contributes $0, never a guessed rate.
- **Savings are computed in dollars from the catalog,** not inferred from a model's name.
  Name and price disagree in 38 places in the current catalog, and the two approaches had
  drifted far enough apart that the same session could report **$24.00 or $84.00 purely
  from the order lines appeared in the log file**.
- **Cache, long-context, batch and promotional rates are modeled per model** — including
  Anthropic's 1-hour cache-write rate, which is what Claude Code actually uses and was
  previously undercounted. Promotional windows are evaluated against the date each call
  happened, so a launch price that ends doesn't get quoted forever.
- **The gateway prices a routed call at the exact model it served,** not a tier-average
  stand-in — the earlier approach could over-report by roughly 50% on some calls.
- **Cache-aware pricing on your local chat history.** Transcripts fold cached input into the
  plain input count, and Cheaper was charging all of it at full rate — inflating one live
  session's total roughly 7× ($1,038 against a real $148), and its savings with it.
- **Savings are tracked per call, by when the call happened** — not per chat, by when the
  end-of-chat summary last printed. The old ledger could report 100% of lifetime savings
  under "today" for work spanning weeks, and re-running an old chat's summary moved its money
  into a different day. Period columns now partition history instead of nesting, so they add
  up to your lifetime total rather than counting today six times.
- **Streamed calls are finally measured.** Claude Code always streams, and the gateway
  parsed no token usage at all on that path — every streamed call was stored as a
  character-count guess. It now reads the provider's own usage data out of the stream.
- **Retries are never priced.** An automatic retry after a rate-limit used to be recorded as
  a separate priced call, so a retry storm could book the same saving several times over for
  one delivered answer.
- **A period Cheaper can't vouch for shows a labelled reason, never $0.00** — a range before
  the store was watching, a partly covered range, a window where more than 20% of tokens are
  unpriceable, or a session you deleted with `cheaper forget`. Measured and estimated
  figures are never added together; they get separate columns.
- **The end-of-chat line names models, not tiers.** "12 calls on claude-sonnet-5 instead of
  claude-opus-5" is checkable; "sonnet tier instead of opus" was not. "You spent $X" is gone
  — most sessions run against a flat-rate plan where that sum is never charged, so the line
  reports the metered value at list API rates instead. A running lifetime total was added,
  and it is signed: a chat where routing cost extra now subtracts, where it used to only
  ever ratchet upward.
- **The gateway's dashboard and other local read endpoints now require a per-machine
  token.** Loopback isn't a trust boundary on a shared machine — any other account could
  read your full usage record. Run `cheaper dashboard` and it mints the token and opens the
  tokened address for you. Exports guard against spreadsheet formula injection.
- **New commands:** `cheaper import`, `cheaper forget`, `cheaper compact`, `cheaper export`,
  and `cheaper logs / reports / monitor / dashboard`, each with a `--json` or `--terminal`
  option. New surfaces: a rebuilt logs register and reports tab, and a `cheaper://` link that
  opens the desktop app on the right tab even from cold.
- **A "savings" figure on the marketing site was generated at random.** It incremented on a
  timer, reset on page load, and was never connected to any data. It has been removed. The
  savings calculators now state that they are illustrative, and the tool counts published
  across the site (36 with documented setup, 8 detected, 7 read) are reconciled instead of
  being quoted five different ways.

## 0.2.2 — 2026-08-06
Every chat ends with a branded, per-chat savings line.

- **A "Cheaper.app saved $X and N tokens…" line at the end of every chat,** wired into
  Claude Code, Codex, Cursor, Copilot, Gemini, Grok, OpenCode and PI.dev. It is exact when
  the gateway served the calls and marked as an estimate when it is read from your local
  transcript, and it never claims a phantom, sub-cent or zero-token saving.
- **A chat's sub-agents are credited to that chat.** Delegated work runs on cheaper models
  and was being left out entirely, so a chat that delegated heavily reported "no cheaper
  routing warranted" or $0 while it was saving real money.

## 0.1.0 — 2026-08-06
First release.

- **Gateway:** an Anthropic- and OpenAI-compatible routing proxy with a local monitor and
  dashboard.
- **Router:** content-based tiering with a requested-model cost ceiling by default — Cheaper
  only downgrades or matches, it never spends more than the model you asked for.
- **CLI:** `cheaper install` (skill / hook / plugin / gateway), `gateway`, `monitor`,
  `status`, and `cheaper peek`, which reads your existing chat history and estimates what
  routing would have saved before you install anything.
- **Plugin:** a skill, an always-on hook, and three tiered agents.
- **Desktop:** a menu-bar app with a live monitor, which start/stops the gateway and shows
  savings as they happen.
