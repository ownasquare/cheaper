# Research: feature evaluation, machine cost and automatic routing

**Date**: 2026-12-22. **Code read at**: `4264d4a3` (`origin/dev`). **Spec**: [spec.md](spec.md).

How to read this file. **Observed** means a file, command output or official page was read on the date above.
**Inferred** means it follows from those but no test was run. **Unverified** means nobody has checked it. No test,
load run or live Claude request was made for this document.

**What** is here: facts (sections 1 to 8, which are the **current state**), decisions with the reason **why** (section 9) and what nobody has checked
(section 10). **Who**, **when**, **where**, **how** and the **requirements**: [spec.md](spec.md) and [plan.md](plan.md). **Acceptance criteria** and
**definition of done**: N/A, because nothing is built from this file alone.

## 1. Which Claude surfaces a local gateway can serve

Source: the Claude Code documentation at `code.claude.com/docs/en/`, pages named in the table, read 2026-12-22.

| Claude surface | Can Cheaper carry it? | Basis |
|---|---|---|
| Claude Code in a terminal, including `claude -p` | Yes. `env.ANTHROPIC_BASE_URL` in the user settings file applies to every session, and a running session picks up a changed value when the file is saved | Observed (`settings`, `env-vars`, `llm-gateway`) |
| Background agents started by that CLI | Yes, but only from the settings file. A shell export does not reach them | Observed (`llm-gateway-connect`) |
| VS Code and Cursor chat panel | Yes. The page tells users to put provider variables in the same `env` block so "the extension and the CLI both get them" | Observed for provider variables; for the base URL itself inferred |
| JetBrains | Probably, because it runs the CLI | Unverified |
| Claude desktop app, Code tab, local session | **No, not through a settings file.** The app sets the address itself for a user signed in with a Claude account, and Claude Code ignores a settings-file value there. The only documented route is the app's third-party inference setup | Observed (`desktop`, "Environment variables Desktop sets itself") |
| Claude desktop app, SSH session | Unknown | Unverified |
| Cloud sessions (web, mobile) | No. They run on a remote machine that does not read the local settings file | Observed (`settings`); that they cannot reach a local port is inferred |

Consequences:

- "Works whenever Claude is used" can only be promised for the first three rows. The desktop app needs an owner
  decision (spec, "Open questions").
- Third-party inference uses a gateway key, single sign-on or a helper. That it replaces the subscription login, and
  that it accepts a local address, are both **inferred**. Neither is stated on the page.
- With a custom base URL Claude Code turns off Remote Control and similar features (`feature-availability`).
  Fine-grained tool streaming is off by default behind a custom address. Tool search stays on since v2.1.304, if the
  gateway forwards `defer_loading` and `tool_reference` (`mcp`).
- Removing the variable from the file does **not** clear it in a running session. Going back to normal must *change* the
  value to `https://api.anthropic.com`.

What a gateway must leave alone, or Claude Code stops working well (`llm-gateway-protocol`, `auto-mode-classifier-billing`; **observed**):

- **Auto mode's safety check travels inside ordinary requests.** The request has a `safeguards` field that belongs to one value in
  `anthropic-beta`; the answer has `safeguard_results`. If a gateway drops or edits them, or rewrites tool-use ids, Claude Code falls back to
  small check requests of its own. Where the API no longer takes those, the user has to approve each action, and background and `-p` runs are
  refused them. Claude Code's own check requests end on 2027-02-16. `/status` shows the state as "Auto mode server". Cheaper passes unknown
  body fields and raw answers on, so the check should survive (**inferred**).
- Some of Claude Code's own check requests carry `fallback_check` in `metadata.user_id`, and their `system` holds only its first block.
- Claude Code puts a short block of its own first in `system`. The API takes it out only when it arrives first and unchanged. A gateway must not
  move it, edit it or join other text to it.
- Headers that say what kind of request it is (`x-claude-code-request-class` and others) are not sent to a custom address unless the user sets
  `CLAUDE_CODE_GATEWAY_HINT_HEADERS`. Nothing here depends on them.

## 2. What happens to Claude when the gateway is dead

- Claude Code retries up to 10 times with exponential backoff, dropped connections included, then shows "Connection
  refused" (`errors`, `env-vars`). **Observed.** So a dead port means a long pause and then a failure, not a fallback.
- The gateway has no fallback of its own. `gateway start` (`cli/src/gateway.js:514`) launches the Python engine detached
  with nothing watching it. `gateway serve` (`:749`) is supervised, and exits 0 when another Cheaper gateway holds the
  port. launchd is set to restart only on a non-zero exit (`cli/src/autostart.js`, `KeepAlive`/`SuccessfulExit`), so in
  that case nothing brings it back later. **Observed** in code; the sequence was not run.
- Nothing in the repository writes `ANTHROPIC_BASE_URL` for the user. Automatic routing is new work. **Observed.**
- "Autostart is registered, not loaded" (reported in the brief) means the start-up file exists but launchd has not read it yet.
  The code says it will "at your next login" (`cli/src/autostart.js:493`). **Observed.** So nothing restarts the gateway
  between switching autostart on and the next login.
- The pid file holds the Python process, not the supervisor (`gateway.js`, `serve`), and its identity check looks for
  `uvicorn app:app`. A supervisor that owns the port needs a new kind of record. **Observed.**

## 3. The preserved-thinking check: a hard limit on what a feature may change

Source: `platform.claude.com/docs/en/build-with-claude/preserved-thinking` and its `prefix-checks` page, read 2026-12-22.

- A thinking block is tied to the exact `system`, `tools` and earlier messages the API received when it was made. If a
  later request carries a different version of them, the API refuses it with a 400, "The block is bound to a different
  conversation". Refused on Fable 5.2, Mythos 5.1 and 5.2, Opus 5.6 and Sonnet 5.6. Possible on Fable 5.1, Opus 5.5,
  Sonnet 5.5 and Haiku 5.5. **Observed.**
- `cache_control`, `model`, `max_tokens`, `metadata` and JSON key order do not count as changes. **Observed.**
- On that 400, Claude Code removes the earlier thinking, retries once and keeps it out (`llm-gateway-protocol`). It
  recovers, at the cost of a failed request, lost reasoning and a cold cache. **Observed.**
- Changing the model silently drops thinking the new model cannot read. Opus 5.6 reads only its own; Opus 5.6 and
  Sonnet 5.6 read Sonnet 5.6's. So moving one call of a long conversation to a smaller model loses reasoning as well as
  the per-model cache. **Observed** for the table; the net cost is **inferred** and unmeasured.

What follows for Cheaper (**inferred** from the rule plus the code):

1. The client resends its *original* history each turn. So an edit is safe only if the gateway makes the identical edit
   on every later turn, across a restart, an update, a toggle, a profile change, the latency breaker and a back-off.
2. The breaker in `cli/assets/gateway/app/layer_timing.py` (200 ms budget, 3 strikes in 60 s, off for 300 s) can already
   switch an `on` feature off in mid-conversation. That is a prefix break.
3. A feature that edits text by age ("old results", "stale reads") changes its own earlier output by design.
4. Ten features stand down when any thinking block is present, so on current Claude traffic they do nothing:
   `block_merge`, `branch_prune`, `context_pack`, `diff_context`, `error_template`, `external_memory`,
   `importance_prune`, `incremental_inject`, `nonllm_compress`, `result_hash`. **Observed** in code; effect inferred.
5. `docs/infra-savings/` discusses this check feature by feature. No single test covers later turns, restart, toggle
   and breaker trip for every feature.

## 4. The two switched-on features cannot act on Claude Code today

**Observed** in code, not yet run:

- `hoist` and `delta` both run through `cache_prefix.pre_forward`. It returns `no_session` when the session id is empty
  (`cache_prefix.py:397`).
- `/v1/messages` reads the session id from `x-session-id` only (`app.py:1212`). Claude Code sends
  `x-claude-code-session-id` (`llm-gateway-protocol`), which `attribution.py:475` and `prefix_fork.py:150` accept but
  `app.py` does not.
- With that fixed, both next return `client_has_breakpoints` when the client already set cache markers (`hoist.py:62`,
  `delta_context.py:63`). Claude Code sets its own (`llm-gateway-protocol`).

So the expected result on Claude Code is zero applications: `no_session` today, `client_has_breakpoints` after the
header fix. If the lab confirms it, these two are for other harnesses only, and the profiles should stop waiting on them
for Claude. The cache layers also key on session alone. Claude Code sends a separate agent id, and about half of all
calls come from sub-agents (section 6), so agents of one session would overwrite each other's state (**inferred**).

## 5. Inventory

**Observed** by importing the registry read-only with an empty home folder at `4264d4a3`:

- 351 rows in `cheaper features`: 332 wired, 19 not wired. 326 can be switched to shadow (328 with `hoist` and
  `delta`). 322 can be switched on.
- Four are read only at start: `trim`, `terminate_shadow`, `grok_effort`, `meta_fallback`. The brief said two.
- Six are shadow only: `max_tokens_adapt`, `session_tool_share`, `tool_subset`, `prune`, `docstring_compress`,
  `constrain`.
- Not wired: `cascade`, `decompose`, `arg_elide`, `local_test_gen`, `relevance_decay`, `multi_probe`,
  `budget_allocator`, `cheap_validate`, `context_pack`, `elision`, `external_memory`, `field_prune`, `packing`,
  `prefetch_elide`, `presence_adapt`, `prompt_drop`, `template_select`, `regex_simplify`, `env_collapse`.
- `layer_class.py` describes 229 of them: 87 only observe. Evidence: 117 estimate only, 65 none, 33 synthetic, 14 no
  field. **No row has real-traffic evidence**, so every savings profile switches on nothing, as its floor intends.
- By group: Code text 177, Sampling 42, Context 42, Tools 20, Context size 19, Not wired yet 13, Observation 12, Model
  choice 9, Output length 6, Prompt text 6, Prompt caching 2, Code size 2, Tool output 1.

## 6. What Cheaper costs the machine, as far as anyone knows

| Subject | What is known | Status |
|---|---|---|
| Time | With 326 features in shadow, one replayed request took about 1.2 s against an instant upstream; the budget is 200 ms | Reported in the brief; cause not broken down |
| Memory and CPU | Never recorded. The evidence row (`attribution.py`) holds `overhead_ms` and nothing about memory, CPU, disk or processes | Observed |
| Disk | The data folder is 471 MB. Usage history is 438 MB of that: six plain monthly files, none sealed | Observed (sizes only) |
| Processes | Each tool call starts a Node process for a hook. Each prompt starts two, and each prompt and each stop also starts a second-level `cheaper` process for the savings line, with a 12 s limit on the stop one | Observed (`hooks.json`, `stop-tagline.js:123`, `inject-tagline-cmd.js:137`) |

Four explanations compete for the 1.2 s. None has been measured, so the first evidence task breaks it down before
anything is changed:

1. the first request imports 277 feature modules, because none is loaded at start (`layer_catalog.py:362`);
2. the plain sum of 326 features run one after another on the request path (`more_layers.apply_more` is synchronous
   inside an async handler);
3. failed model discovery, repeated on every request because a failure is not remembered. The replay's stand-in upstream
   answered only `POST`. An unapplied patch exists: `docs/reliability/2026-12-21-g35-model-discovery-negative-cache.patch`;
4. parsing and re-writing a large JSON body.

Traffic shape, from `docs/infra-savings/2026-12-21-step-one-traffic-measurement.md` (**observed**, its own method and
limits apply): 137,749 Claude calls in 264 sessions; a median session has 203 calls and 256k-token prompts; half of all
calls are sub-agent calls; cache reads are 98.2% of input tokens and 76% of input spend; output is 9.8% of spend.

### Stores

**Observed** in code, except where marked.

| Store | Limit today | Gap |
|---|---|---|
| `events/` monthly usage history | Finished months are sealed (merged, checked, gzipped) by `compact`, never deleted. `forget.js:554` promises that | Sealing runs from `maintenance.js`, which only `gateway serve` starts (`gateway.js:892`). A gateway begun with `start` never seals. No `maintenance.json` and no `.gz` exist on the measured machine |
| `events/.hw/` | One small cursor file per session | Nothing deletes them. 819 files on the measured machine |
| `metrics.db`, with one row per feature per call | None | Grows with use |
| `clusters.db` | 30 days, 200,000 rows | Its write-ahead log was 4.1 MB; no truncation seen |
| `memory.db`, `learning.db` | 7 days, 30 days | none seen |
| `rewrite_memo` | 50,000 entries, trimmed at load | Not trimmed while running |
| `provider-prices/<provider>/<day>.json` | None | Whether old days are read back is unverified |
| Hook state `session-<id>.json` in the plugin's data folder | None | No `unlink` in any hook |
| Logs | 5 MB plus one old copy | none seen |
| Settings backups (`.bak`) | None | none is removed |
| Sealing process | Node heap allowed to 4,096 MB (`maintenance.js:128`) | A housekeeping job may take 4 GB |

The Python features start no child processes (a search for `subprocess`, `multiprocessing` and `Popen` in
`cli/assets/gateway/app` matched one text string only). Threads exist in `attribution_writer.py` and `cluster_reuse.py`.

## 7. What already exists and must be reused

- **Evidence and verdicts**: `docs/attribution/policy-v1.md`, `feature_verdict.py` (`POLICY_V = 1`), one row per feature
  per call, sample gates (300 calls, 3 days, 20 chats), 0.1% negligible and 1% marginal, 100 ms tune and 200 ms flag.
  Its rule "Nothing in this policy switches anything off" stays true.
- **Lab parts**: `scripts/baseline/` has a sandbox with its own home and stores, a stand-in provider with a simulated
  cache, fixtures, spend fences and paired analysis. It calls the API directly and never starts Claude Code.
- **Reliability work**: `docs/reliability/2026-12-21-reliability-and-storage-hardening.md` lists what is built and its own
  open backlog. `cheaper doctor`, `cheaper maintenance`, `cheaper compact`, `cheaper forget` exist.
- **Machine measurement precedent**: `.claude/hooks/session_budget.py` reads memory with libproc, never `ps`.
- **Savings views**: `/api/v1/layers/net`, `/api/v1/layers/timing`, `/api/v1/attribution/*`, the dashboard Features tab,
  the desktop Features panel, the web admin page.
- **Natural seams** (**observed**), which keep the change to shared files small:
  - nearly every feature asks for its mode through one function, `layer_kit.layer_mode`; 72 files call it. The four of section 5 that read
    their switch once at start do not;
  - `app.py` sends all its provider requests through one HTTP client (`_client`, line 483), so one hook on it sees every
    request leave;
  - `attribution.AttributionMiddleware` (line 469) shows how to wrap a request without editing the handlers, and
    `attribution_api.router` (line 914) shows how to add routes;
  - features outside the main stage exist: `layers.apply_request` runs before `more_layers.apply_more`.
- **Only Anthropic-shaped requests reach the features.** `more_layers._apply_more` returns at once for any other family
  (line 272). So for Codex, Gemini and other shapes these features do nothing today. Codex cannot be routed at all: the gateway has no
  `/v1/responses` route (`docs/harnesses/2026-12-15-harness-coverage-matrix.md`, R1). **Observed.**

Facts that shaped the contracts, all **observed**:

- The desktop app is one more way of starting the gateway. It starts the Python engine itself on the public port (`cheaper-desktop`
  `main.js:309-343`), stops it when it quits, and uses a running gateway when that one looks like ours. Four of its test scripts expect that
  command. It also registers the `cheaper://` address and a login item, in development runs too.
- The command line tool cannot open SQLite files (`cli/src/peek/events.js:10-11`). What it shows with the engine stopped must be in plain files.
- A web page may call only the two features routes of a local gateway, and only from an address the user has listed (`app/admin_cors.py`).
- The gateway forwards only listed request headers (`app.py:545`), because a cookie once carried the local token to the provider.
- Hooks have 5 to 15 seconds before Claude Code stops them (`hooks.json`). The savings-line child of a prompt may take 8, that of a stop 12.

## 8. Work already in flight (checked 2026-12-22, must be re-checked before each task)

| Where | What | State |
|---|---|---|
| `origin/wt/replay-features` `e969f59f` | "Use a savings profile" switch in the dashboard, its test and doc. `scripts/replay_features.py` is in the same worktree but not committed | Pushed, not merged |
| `origin/wt/port-auth` `b4ff4d6b` | No login token for local use | Pushed, not merged |
| `origin/wt/fix-anchors` `2a9e482d` | Restores rubric anchors; latency tests get the CI allowance | Pushed, not merged |
| `cheaper-desktop` checkout | On a feature branch, 44 commits behind `origin/dev`. Depends on `file:../cheaper-app/cli`, so it packs whatever that folder holds | Observed |
| `cheaper-web` checkout | On a feature branch, 43 commits behind `origin/dev` | Observed |

A build from the present folders therefore leaves out landed work. That fits the owner's report that a build does not show
what it should (**inferred**; no build was made).

`scripts/replay_features.py` is not evidence. It removes thinking blocks, sends no `system` or `tools`, always sends
`x-session-id`, uses a fixed output limit, does not stream, and its upstream can refuse nothing. It also reads session
transcripts, which the working rules forbid implementers to open.

## 9. Decisions

Each has the reason and what was turned down.

**D1. One supervisor owns the public port and can go round the engine.** The Node process that already supervises
`gateway serve` becomes the *front door*: it listens on the public port, sends requests to the Python *engine* on a
private port, and sends them straight to the provider when the engine is down, starting or unhealthy. `start` and `serve`
use the same process. The engine must *claim* each request at the front door before it forwards it. A request not claimed
within one second is taken back and sent on unchanged, so a stuck or slow engine cannot hold a request and no request is
ever sent twice. *Why*: an engine that fails to import after an update would otherwise leave Claude with a dead
port. *Turned down*: only undoing the setting when the gateway dies (nothing of Cheaper's is alive to do it, and
requests already fail); health checks alone (a stuck engine would hold requests for several seconds, and nobody could
tell whether it had already sent them); a second always-on process (more memory).

**D2. Connect through the user settings file.** One reversible command. *Turned down*: shell exports (background agents
miss them); a TLS-intercepting proxy to catch the desktop app (needs a trusted certificate and reads all traffic).

**D3. Undo by changing the value, then stop.** Section 1 says why deleting is not enough.

**D4. Start by observing.** The first connection records what Cheaper would do and changes nothing. The user turns on
saving as a second step. *Why*: no feature has real evidence, and section 3 shows a wrong edit costs money and
reasoning. *Turned down*: routing from the first request. The owner may overrule this (spec, "Open questions").

**D5. A conversation keeps the edits it started with.** The set of byte-changing features, with their versions, is fixed at
the first request and remembered across restarts. New settings apply to new conversations. A conversation that began
before Cheaper saw it is never edited. *Turned down*: applying toggles at once (section 3, point 1).

**D6. Machine limits are vetoes.** Savings never buy back a broken limit. This is the owner's own rule: "doesn't matter how
much money they're saving". *Turned down*: one blended score, which would hide a slow machine behind dollars.

**D7. The scorecard is new and sits beside verdict policy v1.** It has its own version and reads the verdicts. *Turned
down*: adding machine limits to the policy, which would change `POLICY_V` and every stored verdict.

**D8. The lab uses made-up conversations and a strict stand-in provider.** The stand-in signs thinking blocks over what it
received and refuses a changed prefix, as the real API does. *Turned down*: replaying transcripts (section 8).

**D9. Lab evidence can remove, fix or hold a feature. It can never keep one.** Whether code is slow, leaks or breaks the
prefix is a property of the code. Whether it saves money is a property of real use. This keeps the owner's strict floor.

**D10. Shadow work leaves the request path.** It runs after the request is sent, in one low-priority helper process that is
started on demand, samples features in turn, drops work when busy and exits when idle. *Turned down*: a thread, because
Python's lock lets heavy text work in a thread delay other requests; and running all 326 on each request. *Is there still enough evidence?*
**Inferred** from the reported 1.2 s: 100 ms per call covers about 27 of 326 features, so each is looked at on one call in twelve. The policy's
300 calls for every feature then need about 3,600 calls, or 18 median sessions. The CPU allowance (5% of a core) pays for 300 such calls in ten
minutes.

**D11. Back off in steps, cheapest loss first.** Drop shadow work and the optional classifier call (changes no edit), then stop giving new
conversations any edits, then pass everything straight through. Going up is quick, coming back is slow.

**D12. Two registries.** Every file store and every process Cheaper creates is listed once, with its owner, limit and
clean-up. Housekeeping, `doctor`, `uninstall` and the resource view read the same list. A test fails on anything
unlisted. *Turned down*: fixing each leak where it is, which lets the next one in.

**D13. The engine measures itself without new packages.** libproc on macOS, `/proc/<pid>` on Linux, the process API on
Windows. Hooks report their own time in the state file they already write. *Turned down*: `psutil` (a compiled
dependency for every user) and `ps` (it can show other programs' arguments).

**D14. Overlapping features are judged by what they add.** 177 features rewrite code text and many overlap. Each family is
filled greedily: the best first, the next only if it still adds at least the negligible share. *Turned down*: standalone
savings, which would keep near-copies.

**D15. Removal leaves a marker.** A small list names each removed feature, why and when. The settings store already ignores
an unknown saved switch (`features.py`, `_read_doc`), so nothing breaks; the marker lets the app say what happened.

**D16. Turning the profile off pauses it.** The last choice is kept, so on restores it. Today's draft switch forgets it.

**D17. Build from three clean checkouts side by side.** The desktop app's dependency path needs the folder names
`cheaper-app`, `cheaper-desktop` and `cheaper-web` in one parent. *Turned down*: building from the working folders.

**D18. Routing code changes go to its owner as patches.** The alignment board gives the decide path and its callers in
`app.py` one owner. This programme writes patches with tests; that owner applies them.

**D19. The model router gets a scorecard row too.** It is the largest money lever and the riskiest edit (section 3). The
same gates apply; its owner makes any change.

**D20. Replace an engine before stopping it.** When memory is over its limit or new code is installed, a second engine starts on another
private port, new requests move to it, and the old one finishes its answers. *Turned down*: stop, then start. Requests would go straight
through for some seconds, and each edited conversation would lose its edits and risk one refusal (section 3).

**D21. A missed turn is noticed by counting.** The engine stores how many answers the last request of a conversation held. More than one extra
means that turns went round it, and it stops editing that conversation. *Turned down*: a mark from the front door. It would have to read and
remember sessions, a side request could use the mark up, and it cannot see turns made while Claude's address was the provider's.

**D22. Observing means shadow plus the original bytes.** In observe mode every feature runs as shadow, and the body that came in is the one that
goes out. Those are two separate guards, so one mistake cannot change a request, and no record can claim a saving. *Turned down*: running
features as switched on and throwing the result away, which would book savings that never happened.

**D23. Permission checks are left alone.** A smaller model or shorter text for a safety question would weaken a protection the user relies on,
for almost no money. *Turned down*: telling these requests apart by Claude Code's request-class header, because it is off behind a custom
address (section 1).

## 10. Not verified

- Any memory or CPU figure for the gateway, idle or busy. No limit in the spec that is marked `proposed` has been tested.
- The cause of the 1.2 s, and whether the 1.2 s repeats.
- Whether `hoist` and `delta` ever fire on real Claude Code traffic (section 4 is from reading code).
- How well months of history compress, and how long the first sealing takes.
- Whether dropping `?beta=true` from the forwarded address changes anything. `_forward` opens the upstream without the
  query string.
- That auto mode's safety check survives the way through Cheaper, and that it works when the router picks a smaller model.
- JetBrains, SSH sessions and third-party inference in the desktop app.
- Whether hooks can see the effective base address and which app started them, and whether `StopFailure` is a hook event in the installed
  version. The coverage report and the address check depend on them, and their task checks this first.
- Whether a session that is waiting to retry picks up a changed address.
