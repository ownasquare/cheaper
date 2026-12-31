# Implementation Plan: judge every saving feature, keep the machine fast, work whenever Claude is used

**Branch**: `wt/spec-feature-eval` | **Date**: 2026-12-22 | **Spec**: [spec.md](spec.md)

**Input**: [spec.md](spec.md), [research.md](research.md). Contracts are in [contracts/](contracts/), entities in
[data-model.md](data-model.md), checks in [quickstart.md](quickstart.md).

## Summary

A small Node *front door* takes over the gateway's public port and supervises the Python *engine* on a private one. It can go
round the engine at any moment, so Claude never depends on it. One command connects Claude Code and undoes it. Inside
the engine, one new wrapper measures the waiting each request suffers, moves shadow work off the request path, keeps each
conversation's edits fixed and notices a refusal. A recorder and a back-off controller read one list of limits. A lab with a
strict stand-in provider and planted faults scores all features, and a pure function turns scores into decisions. Two
registries, of stores and of processes, drive clean-up. One command assembles the three repositories side by side, runs them and
checks that finished work is in the result.

First of all, before any of this, the plugin stops starting a process at every tool call that then does nothing. That is a cost every chat
pays today, and it needs none of the new parts.

## The brief in short

| Point | Answer |
|---|---|
| **Why** (the goal) | Claude goes through Cheaper by itself and never breaks; each feature is judged on what it saves and on what it costs the machine; bad ones are fixed or removed. Today nothing routes, no feature has real evidence, and one request took 1.2 s in shadow |
| **Who** | The owner asked for it and approves removals, "keeps" and defaults. One implementer per task. The decide-path owner applies the `app.py` patches. The spec had its one fresh review on 2026-12-22; this plan follows it |
| **What** | In scope, out of scope and what must not be touched: spec.md, "The brief" |
| **When** | "Order of work" below, with two finish lines: *built*, and *judged on real use*. Real traffic starts when the owner has agreed to connect; trials when they have agreed to that too |
| **Where** | "Project Structure" below, `cheaper-desktop` and `cheaper-web`. The user's own machine; no hosted service |
| **How** | "Design by part" below and the contracts. Risks and the way back: below |
| **Current state** | spec.md "Current state", evidence in research.md. Nothing in this plan is built |
| **Requirements** | FR-001 to FR-074 and the limit table in spec.md |
| **Acceptance criteria** | spec.md "Acceptance criteria", "Must be tested" in each contract, and quickstart.md |
| **Definition of done** | spec.md "Definition of done". T085 in tasks.md checks it |

## Technical Context

**Language/Version**: JavaScript on Node 16 or later (`cli/package.json` `engines`), no runtime dependencies. Python 3 with
FastAPI, uvicorn and httpx (`cli/assets/gateway/requirements.txt`). HTML and JavaScript for the dashboard. Electron
(`cheaper-desktop`), Cloudflare worker with static pages (`cheaper-web`).

**Primary Dependencies**: none added. Memory and CPU are read with `ctypes` (macOS, Windows) and `/proc/<pid>` (Linux).

**Storage**: the user's Cheaper folder. JSON files, monthly event files (gzip when sealed), SQLite.

**Testing**: `node --test` for the CLI, pytest for the gateway, Playwright for end-to-end, plain Node scripts in the desktop repository.
Tests run through the shared heavy-run tool. Gateway pytest needs `--local --reason "<why>"` because the remote machines lack it.

**Target Platform**: macOS first; Linux and Windows by the same code, limits unmeasured there.

**Project Type**: command line tool plus local service, with a desktop app and a website in sibling repositories.

**Performance Goals**: the limit table in spec.md, with one chat and at full load (50 chats at once, FR-069). The whole-request deadline of 1,000 ms
and the 200 ms p95 are in force from the start.

**Constraints**: public repository, so no figure from a person's own use goes into it (FR-074); no transcript is ever opened by a test or tool in this
work; only the packaged paths in `cli/package.json` `files` reach users, so data files live in `cli/assets/gateway/app/*.json`; no literal `python3`
in `cli/scripts` (use `pyExe()`); a new command needs help text and a README row.

**Scale/Scope**: 351 features; 50 chats at once with 150 answers under way (FR-069); half of all calls from sub-agents. Sizes of requests:
`docs/infra-savings/2026-12-21-step-one-traffic-measurement.md`.

## Constitution Check

*GATE: checked before design and again after it. Observe mode meets all eight principles. Save mode conflicts with principle I: open, see below.*

| Principle | How this plan meets it |
|---|---|
| I. Never break the harness | Front door with claim and take-back; undo by changing the value; edits fixed per conversation; strict stand-in provider |
| II. The user's machine comes first | No process at a tool call by default; limits are vetoes; shadow work off the path; back-off; engine replaced when it grows; tested with 50 chats; the recorder has its own limits |
| III. Honest numbers | Basis on each amount; side costs shown; removed tokens counted with their error; "not known yet" instead of "no effect"; lab results never count as savings |
| IV. Evidence before promotion and before removal | Lab cannot keep a feature; owner approves each removal; `proposed` limits only warn |
| V. The user is in control | Saving and trials each need their own yes; observe mode asks how to go on; off sticks; connect asks, shows and limits its change to one key; profile switch pauses. A feature or profile switch acts at once on new conversations; `cheaper resources --level 3` and `disconnect` stop every edit at once |
| VI. Everything started is stopped, everything stored is bounded | Two registries, one housekeeping job, tests that fail on anything unlisted |
| VII. Content stays on the machine | Front door stores no header or body; logins go only to their provider and never into a request of Cheaper's own; trials keep sizes, not text; made-up lab conversations |
| VIII. Source ships with its test and its document | Every task names all three; planted faults prove the lab |

**Open conflict: save mode against principle I** ("must not make the provider refuse it or drop the model's earlier reasoning"). It is not
settled here. Work on observe mode can go on. No task may make save mode the default, or advise it, before the owner has answered open question
3 in spec.md, and save mode cannot be switched on before the memory, CPU and disk limits are calibrated (FR-069). The two cases:

1. A conversation that already has edits and then has to go round the engine can be refused once. Claude Code repeats the request by itself
   without the older reasoning. *Why it stays*: the only other choice is to leave Claude without an answer. *Guard*: it is counted, shown, and
   the conversation is not edited again; an engine is replaced, not stopped, so this needs a crash, a hang or level 3.
2. The model router can change the model in mid-conversation, which drops reasoning the new model cannot read. This is today's behaviour. *Guard*:
   its own scorecard row (FR-018), and no change without its owner.

Neither can happen in observe mode, which is how every connection starts.

**Principles I and V pull apart in one place.** An off switch must work at once (V), but stopping an edit inside a running conversation gets the
next request refused (I). This plan lets a switch act at once on new conversations and keeps running ones as they are. For whoever wants
everything stopped now, there is `cheaper resources --level 3`, and the screen says what it costs.

The constitution itself has not been reviewed by the owner (its ratification date is a TODO).

## Project Structure

### Documentation (this feature)

```text
specs/002-feature-evaluation/
├── spec.md  research.md  plan.md  data-model.md  quickstart.md  tasks.md
├── checklists/  requirements.md  machine-and-safety.md
└── contracts/   front-door.md  connect.md  request-scope.md  machine.md  scorecard.md  profile-and-build.md
```

### Source Code (new files unless marked *edit*)

```text
cli/src/front_door.js            public port, take-back, straight-through
cli/src/engine_keeper.js         starts, checks, restarts and replaces the engine
cli/src/runtime_state.js         run/runtime.json reader and writer
cli/src/processes.js             process records, identity check, reaper
cli/src/stores.js                reader of the store list; sizes; pruning
cli/src/limits.js                reader of the limits
cli/src/sessions.js              sessions by day and app, from the plugin's own state
cli/scripts/session-count.js     prints that count before any other command exists
cli/src/connect.js               connect, disconnect, status by surface
cli/src/resources.js             `cheaper resources`
cli/src/scorecard.js             `cheaper scorecard`
cli/src/build_info.js            content and commit identity
cli/src/gateway.js  autostart.js  maintenance.js  doctor.js  uninstall.js  profile.js  install.js  forget.js     edit
cli/src/freshness.js  cli/src/peek/models.js                                              edit
cli/bin/cheaper.js  README.md                                                             edit
cli/assets/plugin/hooks/link.js                                                           address check used by the hooks
cli/assets/plugin/hooks/limit-tool-calls.json  limit-tool-output.json                     the two tool-call hooks, registered only with their limit
cli/assets/plugin/hooks/thrift.js  stop-tagline.js  inject-tagline-cmd.js  hooks.json     edit

cli/assets/gateway/app/request_scope.py     per-request wrapper: waiting, claim, tail, refusal
cli/assets/gateway/app/room.py              the line in front of the engine, and places among the connections
cli/assets/gateway/app/conversation_plan.py fixed edits per conversation
cli/assets/gateway/app/trials.py            features on trial: who gets them, what they removed
cli/assets/gateway/app/route_mode.py        observe or save
cli/assets/gateway/app/shadow_worker.py     helper process for shadow work
cli/assets/gateway/app/limits.py            reads limits.json
cli/assets/gateway/app/proc_sample.py       memory and CPU of a process
cli/assets/gateway/app/resources.py         recorder and its store
cli/assets/gateway/app/backoff.py           levels
cli/assets/gateway/app/resources_api.py  scorecard_api.py     routes
cli/assets/gateway/app/scorecard.py         decision function
cli/assets/gateway/app/limits.json  stores.json  edit_zones.json  scorecard_data.json  tombstones.json
cli/assets/gateway/app/app.py  layer_kit.py  more_layers.py  layer_timing.py  layer_catalog.py  features.py
                        attribution.py  attribution_writer.py  attribution_report.py  metrics.py
                        dashboard.html                                                     edit
cli/assets/gateway/app/model_prices.json  layer_class.py                                   generated

scripts/scorecard/   strict_provider.py  workloads.py  planted.py  lab_app.py  feature_bench.py  conformance.py  soak.py  full_load.py
                     static_facts.py  edit_zones.py  reach_probe.py  router_cost.py  stage_breakdown.py
                     machine_baseline.py  ninety_days.py  build.py  accept_keep.py  tests/
scripts/local-build/ up.mjs  build.mjs  run.mjs  stop.mjs  check.mjs  test/
docs/scorecard/  docs/machine-cost/  docs/routing/  docs/local-build/  docs/storage/
```

**Structure Decision**: keep the present layout. New behaviour goes into new files; shared files get only the few lines that call them.

## How a request travels

```text
Claude Code ──► front door (public port)
                 │ engine down, unhealthy or level 3 ──────────────► provider, bytes unchanged
                 ▼ gives the request an id, keeps a copy
                engine (private port)
                 │ request_scope: clock starts when the body has arrived
                 │ room.turn: conversations with edits first
                 │ conversation_plan.begin: looks up or fixes this conversation's edits
                 │ router decides; `on` features edit (observe mode and permission checks: nothing is applied)
                 │ first provider call: room.slot, then the engine claims the id, clock stops
                 │        claim refused, because the front door took it back ► engine drops it
                 ▼
                provider ──► engine ──► front door ──► Claude Code
                 │ after the answer starts: shadow work is offered to the helper
```

If no claim arrives within 1,000 ms the front door takes the request back and sends the kept copy itself. If the engine
dies before a claim, the same. If it dies after a claim, the connection ends and Claude's own retry follows. A request that still waits, in line or for
a connection, has not been claimed, so it can always be taken back.

## Design by part

**Front door and engine** ([contracts/front-door.md](contracts/front-door.md)). Every way to start ends in the same supervisor: `serve` runs it in the
foreground, `start` starts it detached, autostart runs it as a service, and the desktop app runs the bundled `serve`. An engine is replaced by a fresh
one before it stops, so an update or a memory limit sends nothing round it. The front door is ended and started again when it stops answering, and it
changes Claude's address back itself when it cannot serve or when the plugin is gone. `CHEAPER_FRONT_DOOR=0` brings back today's arrangement, as the
way back if the front door itself is at fault.

**Request scope** ([contracts/request-scope.md](contracts/request-scope.md)). One wrapper around the app and one hook on the shared HTTP
client. It gives the only honest figure for added waiting: from the last byte of the request in, to the first byte out.
Layer timings stay, to say which feature is slow.

**Line and connections** (same contract, `room.py`). Two queues are hidden in the engine today: its own work, one request at a time, and the HTTP
client's 100 connections with a wait of up to 600 seconds. Both become visible, count in the deadline and serve edited conversations first. When they
run short, new conversations go without edits.

**Hooks**. The two tool-call hooks move out of `hooks.json` into files of their own. The installer names them in the plugin's manifest only when their
limit is on. Nothing is added to Claude's settings. A session that finds its limit on and the hook missing says which command repairs it, so nobody
loses a limit in silence. The hooks that stay report their time, CPU, memory and the size of the text they add.

**Logins** (request-scope.md, front-door.md). The kind of login is told from the form of its header, held for the length of a request. Without a key,
Cheaper makes no request of its own: no classifier, no model discovery, no token counting.

**Conversation plan** (same contract). `layer_kit.layer_mode` is the one place all features ask for their mode. It gains one lookup: in a
planned conversation a byte-changing feature gets the mode it had at the start. A feature's version is a digest of its
module file, so an updated feature is recognised without editing 277 modules. The plan also counts the answers in each request, which
shows when turns went round Cheaper, and it leaves Claude Code's permission checks alone.

**Shadow helper** (same contract). One process, low priority, started when there is work, gone after 60 idle seconds, ended with the
engine. It takes features in turn within a CPU allowance. For a given call, a feature that was not evaluated is recorded as
off, so the verdict policy never mistakes it for silent.

**Limits, recorder, back-off** ([contracts/machine.md](contracts/machine.md)). `limits.json` holds every figure with its source and status. The
recorder samples once a minute and keeps two days raw and up to 400 days by the hour, as many as fit in 5 MB. The controller turns samples into a level from 0 to 3. Each limit has
a highest level it can cause; waiting stops at 2, because level 3 breaks every edited conversation. Memory, CPU and disk act only once they are
calibrated from a run with one chat and one at full load.

**Stores and processes** (same contract). `stores.json` lists every file Cheaper writes. Housekeeping, `doctor`, `uninstall`, the recorder and
one test read it.

**Connect** ([contracts/connect.md](contracts/connect.md)). Writes one key, keeps the old value, proves both paths first. The plugin's existing
hook process makes the address check, so no process is added. The check wants an answer, not an open port, and leaves the address alone when the
computer is offline. The installer does not offer to connect until open question 8 is answered.

**Scorecard** ([contracts/scorecard.md](contracts/scorecard.md)). Three instruments (bench, conformance, soak) write one result file per run.
`static_facts.py` adds what code alone can tell. `build.py` joins them with live verdicts and writes the published
scorecard and `scorecard_data.json`. `scorecard.py` decides. `full_load.py` measures all of Cheaper with 50 chats.

**From watching to a profile** (same contracts). A feature is first *watched* in observe mode, then *tried* in a share of new conversations chosen by
chance, after the user's consent, then, where possible, *compared*. `trials.py` counts the tokens it really removed, with the possible error. A "keep"
that the owner accepts changes the feature's evidence record, and only that makes a profile switch it on. Figures from a person's use stay on their
computer; the repository gets decisions, rules, steps and lab figures.

**Prices**. The current 5.6 models get rows in the price table before anything is measured in dollars. A model without a row counts tokens and shows
"price unknown".

**Profile switch and local build** ([contracts/profile-and-build.md](contracts/profile-and-build.md)).

## Who edits which shared file

Two people never hold one lane at once. A task outside the lane sends a patch.

| Lane | Files | Rule |
|---|---|---|
| A | `app.py` | The decide-path owner applies patches A1 to A8, in the order in tasks.md. Others never edit it |
| B | `layer_kit.py`, `more_layers.py`, `layer_timing.py`, `layer_catalog.py` | One implementer, tasks in order |
| J | `conversation_plan.py`, `request_scope.py`, `connect.js` after their first versions | One implementer, tasks in order |
| C | `cli/src/gateway.js`, `cli/src/autostart.js`, and `cli/src/front_door.js` and `cli/src/engine_keeper.js` after their first versions | One implementer, tasks in order |
| D | `dashboard.html` | One implementer. The in-flight profile switch lands first |
| E | `maintenance.js`, `doctor.js`, `uninstall.js` | One implementer, tasks in order |
| F | `cli/assets/plugin/hooks/*`, except the new `link.js`; the plugin's `plugin.json` and `content-manifest.json`; `cli/src/install.js` and `cli/src/freshness.js` | One implementer, tasks in order. Each change of the plugin raises its version |
| G | `features.py`, `profiles.py`, `cli/src/profile.js` | One implementer, after the switch lands |
| H | `cli/bin/cheaper.js`, `README.md`, `cli/test/cli_help.test.js` | Edited by the task that registers all new commands, and once more at the end for the README section |
| I | `attribution.py`, `attribution_writer.py` | One implementer, one task |
| K | `cheaper-desktop`: `main.js`, `scripts/`, its `docs/` | Its own thread. Its window shows the gateway's dashboard; no window loads `renderer/`, so nothing is built there |
| P | `cli/src/peek/models.js` and the generated `model_prices.json` | One implementer, one task |
| R | Classification facts, `layer_class.py`, the profile golden | Through review, one accepted "keep" at a time |
| W | `cheaper-web` | Its own thread |
| free | every new file | One task each, in parallel |

Patches for lane A, each small, each with its own test:

| Patch | What | Why |
|---|---|---|
| A1 | Register `request_scope`, call `conversation_plan.begin` after the body is parsed, include the two new routers (empty at first), put `code_sha` in the features answer | Seams for everything else |
| A2 | Read the session and agent ids Claude Code sends; pass a hash on | `hoist`, `delta` and every session feature get none today |
| A3 | Remember a failed model discovery, refresh it off the request path, and make none without an API key | Up to 2 s per request otherwise; FR-071. Extends the existing G35 patch |
| A4 | Keep the address query; give `passthrough` error handling, `HEAD` and streaming | FR-011 |
| A5 | Observe mode and permission checks: decide and record, then send the original bytes | FR-012, FR-068 |
| A6 | Health answer carries `machine: {level, recycle}` and `openai_upstream`; start and stop the recorder with the app; no classifier call from level 1 on | FR-020, FR-023, FR-025 |
| A7 | The profile route accepts `enabled` | FR-058 |
| A8 | The shared client gets the limits of `room.py` instead of 100 connections and a wait of 600 s | FR-006, FR-069. Lands before the front door carries real requests |

## Order of work

0. **At once**, needing nothing: the tool-call hooks stop starting processes (T088), then the count of sessions by app (T089), which shows the most that
   routing can reach.
1. **Setup**: land the in-flight branches, register commands, lay down the limits and the two registries, add the prices of the current models.
2. **Foundation**: request scope, the line and connections, conversation plan, process sampler, strict provider, made-up conversations, the 1.2 s
   breakdown and the first machine baseline.
3. **Stories**, which can run side by side once the foundation is in: US5 local build, first, because the others are shown on it; US1 routing; US2
   machine limits with the full-load run; US4 scorecard; then US3 the shared view; then US6, US7; then US8, which waits for the scorecard and the owner.
   *First finish line: built.* A result at this line is called "built, not judged on real use".
4. **Real traffic**: observe mode on one chat as soon as the owner has agreed to connect, then on daily work until there is enough data. Then, after
   calibration and a second yes, trials. Then decisions on real evidence, and accepted "keeps" in the profiles. *Second finish line: judged on real
   use.*

Smallest useful result: T088 alone takes a cost away from every chat. The next: US5 plus US1 in observe mode, where Claude goes through Cheaper safely
and evidence starts to collect.

## Risks and the way back

| Risk | Guard | Way back |
|---|---|---|
| The front door becomes the new single point of failure, or hangs with its port open | Few lines, no dependencies; restarted by the system after a crash, by the engine's watch when it hangs; address changed back by the hook, which wants an answer and not an open port | `CHEAPER_FRONT_DOOR=0`, or `cheaper disconnect claude` |
| A request is sent twice and paid twice | Claim before forwarding; test with a counting provider | same |
| Holding a copy of large requests uses memory | Freed at claim; 64 MB per request and 128 MB in total, above which it streams without take-back | the caps are settings |
| The computer is offline and the check takes Cheaper for dead | The address changes only when the provider can be reached directly | none needed |
| Node is upgraded and its file moves, or the plugin is removed | The hook sees the first, the front door the second; both change the address back. With Node gone altogether nothing can run: connect says beforehand which line to change | By hand, one line |
| A changed address is not picked up by running sessions | T031 tests it; the documentation does not say which way it is for the address | Restart the session. The owner must know this before connecting |
| 50 chats at once overload the one Python process | Line with edited conversations first, new ones without edits, everything taken back after 1 second; the full-load run | Level 2 or 3 by the user |
| Short memory pauses watching for most of a day, so evidence is thin | The view says for what share; holds do not run out for features never tried | A paired run (open question 4) |
| A subscription login is used for something the provider does not allow | No request of Cheaper's own carries it; the installer does not offer to connect | `cheaper disconnect` |
| Edited requests with a subscription login are refused | The first trial is a single conversation | `--no-trials` |
| A user's tool-call limit stops working because its hook is no longer registered | Named at each session start with the command that repairs it | `cheaper install plugin` |
| An edited conversation has to go round the engine and is refused once | Engines are replaced, not stopped; the conversation is not edited again; counted and shown | observe mode |
| Auto mode's safety check is damaged on the way, so Claude refuses actions | Fields, header values and tool-use ids are compared in the lab and in the first real session (FR-068) | `cheaper disconnect` |
| Reading the real session id wakes features that were asleep | A2 lands after the conversation plan; the lab runs before and after | revert A2 |
| Moving shadow work changes what the evidence means | Unsampled is recorded as off; a before-and-after test on verdict rows | `CHEAPER_SHADOW_INLINE=1` |
| Sealing months of history for the first time | Totals compared before anything is removed; 512 MB cap; low priority | Sources stay until the check passes |
| Lab conversations do not look like real ones | Sizes taken from the measured traffic; lab can never keep a feature | none needed |
| A figure from the owner's own use is published | `build.py` writes two files; a test looks for known figures in the public one | Correct the file; history stays |
| Two implementers meet in one file | Lanes above | later one rebases before its first push, merges after |

## Complexity Tracking

| Addition | Why it is needed | Simpler option turned down because |
|---|---|---|
| A front door in the request path | The engine can fail to start, hang or crash, and Claude has no fallback of its own | Undoing the setting after a failure lets requests fail first |
| Claim before forwarding | The only way to take a stuck request back without risking a second charge | Health checks cannot tell whether the engine already sent it |
| A helper process for shadow work | Heavy text work in a thread delays other requests, and the helper's memory can be thrown away | A thread shares the interpreter's lock and its memory growth |
| A line and places in front of the engine's own work | At full load both queues exist anyway, hidden, unfair and up to 600 s long | A higher connection limit alone still lets a claimed request wait |
| Trials by chance | The only way to count a feature on real requests without switching it on for everyone | Before-and-after figures compare different work |
| Two engines for a short time during a replacement | Nothing goes round the engine, so no conversation loses its edits | Stop, then start, breaks each running conversation once |
