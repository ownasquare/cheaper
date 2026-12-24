# Tasks: judge every saving feature, keep the machine fast, work whenever Claude is used

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/),
[quickstart.md](quickstart.md)

**Corrected 2026-12-24** for newer decisions of the owner: T064, T074, T083 and the rule before T082. Reasons: spec.md, FR-030, FR-059, FR-072 and FR-074.

**Format**: `- [ ] T001 [P] [US1] description with file path`. **[P]** means it can run beside the other tasks of its phase once its *Needs* are
done, because no other open task edits its files. **Lane** letters are the shared files in plan.md, "Who edits which shared file". T086 to T100
were added later, so their numbers are out of order. Go by the phases and *Needs*, not by the numbers. T064 was dropped; its number is not used again.

## The brief in short

| Point | Answer |
|---|---|
| **Why** and **what** | Judge every saving feature on real savings and on its cost to the machine, fix or remove the bad ones, and make Cheaper work whenever Claude is used, without ever breaking it. Scope and reasons: spec.md, "The brief" |
| **Who** | "Who builds a task", below |
| **When** | "Dependencies" and "Order of delivery", below |
| **Where** | The files in each task. This repository, `cheaper-desktop` and `cheaper-web` |
| **How** | The contract named in each task |
| **Current state** | No task has been started. spec.md, "Current state" |
| **Requirements** | The table at the end says which task meets which |
| **Acceptance criteria** | "Done when" in each task; for a story, its scenarios in spec.md |
| **Definition of done** | spec.md, "Definition of done". Two finish lines: *built*, checked by T085, and *judged on real use*, checked by T100 |

## Who builds a task

One `spec-implementer` agent (Sonnet, medium effort) per task, unless this table says otherwise. A finished test that only has to be run goes to
`test-runner`; a failure comes back to the implementer.

| Tasks | Who |
|---|---|
| T014, T016, T019, T027, T028, T030, T034, T039, T041, T043, T051, T091, T094, T095 | The same agent at high effort: timing, two processes at once, or the safety of a conversation |
| T001 | The coordinator |
| T017, T018, T033, T034, T042, T092, and the patch in T073 | Written by the implementer, applied to `app.py` by the decide-path owner |
| T024, T063, T075, T086 | The thread that owns `cheaper-desktop` |
| T025, T076 | The thread that owns `cheaper-web` |
| The hand check in T054; T059 | `spec-author`, because later work is built from it |
| T080, T081, T082, T098, T099 | Need the owner's answer first |

## Rules for every implementer

1. Read this task, the contract it names, the entity in data-model.md and the alignment board, and add your row to the board as it asks.
2. Work in your own sparse checkout, cut from the newest `origin/dev`. After your first push, merge; never rebase or force-push.
3. Write the test first and see it fail for the right reason. Then the source. Then the document. All three go in one commit.
4. Run only the tests your change can reach, through the shared heavy-run tool. Gateway pytest: `--local --reason "<why>"`. Read the
   summary: more than zero tests, your file named.
5. Edit only the files your task lists. If you need a line in a shared file, send the lane's owner a patch.
6. Never open a session transcript. Never use the real Cheaper folder or Claude settings; use the sandbox. Never print a credential.
7. Write no personal path, account or machine name into the repository. It is public. Nor any figure from a person's own use: how many requests, chats
   or tokens, when, or what they cost (FR-074). Lab figures are fine.
8. Report: commit, tests run with counts, what you did not check. A patch handed over is "handed over", not "done".
9. `<date>` in a file name is the day you write it, as year-month-day. Where a task says *First step*, write the answer into its document
   before you write code.

---

## Phase 0: At once

**Purpose**: take away a cost that every chat pays today, and learn how much routing can reach. Neither task needs anything else. Neither changes the
owner's installed plugin: the owner installs when they want to.

- [ ] T088 [US2] **The first task.** No process of Cheaper at a tool call unless its limit is on (FR-070)
  - Files: `cli/assets/plugin/hooks/hooks.json`, new `cli/assets/plugin/hooks/limit-tool-calls.json` and
    `cli/assets/plugin/hooks/limit-tool-output.json`, `cli/assets/plugin/hooks/thrift.js`, `cli/assets/plugin/.claude-plugin/plugin.json`,
    `cli/assets/plugin/.claude-plugin/content-manifest.json`, `cli/assets/plugin/README.md`, `cli/src/install.js`, `cli/src/freshness.js`. Lane F.
    Needs: nothing.
  - Now: `hooks.json` registers `PreToolUse` for every tool and `PostToolUse` for `Bash|mcp__.*`. `thrift.js` does nothing in either unless
    `CHEAPER_MAX_TOOL_CALLS` or `CHEAPER_TOOL_OUTPUT_CAP` is above 0, and both are 0 by default. `CHEAPER_SESSION_TOKEN_CAP` works in the prompt hook
    and needs neither.
  - First step: with the installed `claude`, a sandbox `CLAUDE_CONFIG_DIR` and a made-up plugin, check two things. That the `hooks` list in
    `plugin.json` loads a file beside `hooks/hooks.json`, as the plugin manifest reference says. And that an installed copy follows a changed version:
    the plugin's README says the copy is kept by version, the reference says that a plugin from a local folder is loaded in place.
  - Do: (1) move the two entries out of `hooks.json` into the two new files. (2) One pure function in `install.js`, `pluginManifestFor(manifest,
    limits)`: adds a file to `hooks` only for a limit above 0 and then a suffix to the version, so that the copy is taken again. `buildMarketplace()`
    uses it. `limits` come from the command's environment, else from `env` in Claude's settings file, which is only read. (3) `freshness.js` compares
    with the same function, or `doctor` would call a correct installation stale. (4) At `SessionStart`, when a limit is on and its file is not in the
    manifest, one line to the user: the limit is not enforced until `cheaper install plugin` has run. (5) Raise the plugin version. `wt/fix-anchors`
    (T001) raises it too: whoever lands second takes the next number and moves the other's digest into `published`. Add nothing to Claude's settings.
  - Test: `cli/test/thrift_hooks.test.js` (its lines about both hooks in `hooks.json` change), `cli/test/inject_tagline.test.js`,
    `cli/test/install.test.js`, `cli/test/freshness.test.js`: no limit gives no tool-call hook; each limit alone gives its own hook only; both; a
    limit switched on later is named at the next session start; the cap still denies the call after the last one allowed; a fresh installation with
    and without a limit is "up to date". Document: `docs/routing/hooks.md`.
  - Done when: all pass, and a sandbox session with default settings that calls a tool starts no process of Cheaper between its prompt and its stop.
- [ ] T089 [US1] Count sessions by day and app, before anything is routed (FR-010)
  - Files: `cli/assets/plugin/hooks/thrift.js`, new `cli/src/sessions.js` and `cli/scripts/session-count.js`, plugin version and manifest as in T088.
    Lane F. Needs: T088.
  - First step: find what tells a hook which app started the session (an environment variable of Claude Code; its name and values are to be checked in
    a sandbox session, not taken from memory). What it cannot tell is null and counts as unknown.
  - Do: the session-start hook adds `HookTiming.route` with `app`, and `HookTiming.started_day`, to the state file it already writes. It writes the
    folder's path to `run/hooks.json` when that changed. `sessions.js` counts those files by day and app; the script prints the counts of the last
    days and the two shares, "not connected" for now.
  - Test: `cli/test/thrift_hooks.test.js`, new `cli/test/sessions.test.js`: terminal, editor, desktop and unknown; a resumed session counts once a
    day; 50 sessions starting at once lose none; no session id, folder or prompt in the output. Document: `docs/routing/session-count.md`, without any
    figure from a person's use.
  - Done when: all pass and the script prints a count in a sandbox. The owner's own figures appear only on their screen.

---

## Phase 1: Setup

**Purpose**: land what is already made, and lay down the shared lists so later tasks do not meet in one file.

- [ ] T001 Land the in-flight branches on `origin/dev`: `wt/port-auth`, `wt/fix-anchors` and `wt/replay-features`
  - Files: theirs only, among them `cli/assets/gateway/app/dashboard.html`, `cli/test/profile_dashboard.test.js` and
    `docs/feature-toggles/2026-12-22-savings-profiles.md`; and `specs/001-recovery-ports/tasks.md`. Owner: the coordinator. Lane D for the
    dashboard.
  - Do: check each branch first; it may have moved. The profile switch is committed (`e969f59f` on 2026-12-22). Leave out
    `scripts/replay_features.py`: it reads transcripts and is not evidence (research.md section 8). `wt/fix-anchors` changes the plugin's version, and
    so does T088.
  - Test: each branch's own tests. Document: each branch's own.
  - Done when: each commit is an ancestor of the remote `dev`, and T2 to T6 in `specs/001-recovery-ports/tasks.md` are ticked or closed with
    a reason.
- [ ] T002 Register all new commands once in `cli/bin/cheaper.js`
  - Files: `cli/bin/cheaper.js`, `README.md`, `cli/test/cli_help.test.js`; first versions of `cli/src/connect.js`, `cli/src/resources.js`,
    `cli/src/scorecard.js`, `cli/src/build_info.js`. Lane H.
  - Do: final help text and README rows, from the contracts, for `connect` (with `--save` and `--trials`), `disconnect`, `resources`, `scorecard`,
    `version --json`, `gateway serve --service`, `profile on` and `profile off`. Load a module only when its command is called. A first version prints
    "Not available in this build yet." and exits 2; `version --json` prints the version number alone. `profile on` and `profile off` answer with the
    usage text until T073.
  - Test: `cli/test/cli_help.test.js`. Document: the README rows.
  - Done when: help and README name them all, and no later task but T084 needs these three files.
- [ ] T003 [P] Limits file and its two readers: `cli/assets/gateway/app/limits.json`, `cli/assets/gateway/app/limits.py`, `cli/src/limits.js`
  - Contract: machine.md "Limits". Fields: every field of `Limit`.
  - Test: `cli/assets/gateway/tests/test_limits.py`, `cli/test/limits.test.js`, both over the same broken files. Document:
    `docs/machine-cost/limits.md`.
  - Done when: every row of the spec's limit table is there with the same figures and status, `proposed` never acts in either reader, and `calibrated`
    without both figures in `Limit.measured` is read as `proposed`.
- [ ] T004 [P] Store list and reader: `cli/assets/gateway/app/stores.json`, `cli/src/stores.js`
  - Contract: machine.md "Registries". Fields: every field of `Store`.
  - Do: find stores by reading the code and by running the CLI, hooks and gateway in a sandbox and listing what appears. Start from
    research.md section 6. List the files that later tasks will write too: `connect.json`, `run/runtime.json`, `run/resources.json`,
    `run/hooks.json`, `run/processes/*`, `run/connect.lock`, `plans.db*`, `resources.db*`, `trials.json`, `trials.db*`, `scorecard.json`.
  - Test: `cli/test/stores.test.js`, `cli/assets/gateway/tests/test_stores_listed.py`, each with a planted extra file that must fail.
    Document: `docs/storage/stores.md`.
  - Done when: no file in the sandbox is unlisted, and every temporary store has a limit.
- [ ] T005 [P] Process records and reaper: `cli/src/processes.js`
  - Contract: machine.md "Registries". Fields: every field of `ProcessRecord`.
  - Test: `cli/test/processes.test.js`: orphan ended; reused pid untouched; unknown process untouched; `room()` with too many. Document:
    `docs/machine-cost/processes.md`.
  - Done when: the tests pass on macOS and Linux and no code path reads another program's arguments.
- [ ] T006 [P] Runtime state file: `cli/src/runtime_state.js`
  - Fields: every field of `RuntimeState`.
  - Test: `cli/test/runtime_state.test.js`: a half-written file is never seen; stale after 30 seconds; an address query is never stored.
    Document: `docs/routing/runtime-state.md`.
  - Done when: the reader gives a clear answer for missing, broken and stale files.
- [ ] T007 [P] Build identity: `cli/src/build_info.js`
  - Needs: T002. Contract: profile-and-build.md "Identity".
  - Test: `cli/test/build_info.test.js`: a one-byte change in a packaged file changes `content`; a change outside the package does not.
    Document: `docs/local-build/identity.md`.
  - Done when: `cheaper version --json` prints version, commit and content, and `content` equals the gateway's `code_sha` for the same files.
- [ ] T090 [P] Prices of the current models: `cli/src/peek/models.js`, and `cli/assets/gateway/app/model_prices.json` through
  `cli/scripts/sync-prices.js`
  - Lane P. Needs: nothing. Now: the table has rows up to the 5.5 models and none for the current 5.6 ones, so their requests cannot be priced.
  - Do: take ids, prices, cache prices and dates from the provider's official models and pricing pages, and name the pages and the day in the row's
    source. Never from memory. A new model stays `routingEligible: false`; making it a target is the decide-path owner's choice. List for that owner
    the other tables that stop at 5.5: `model_switch.py`, `effort_downgrade.py`, `cache_prefix.py`.
  - Test: `cli/test/catalog.test.js`, `cli/test/policy_parity.test.js`, `cli/test/provider_prices.test.js`, `cli/test/plugin_model_ids.test.js`, and
    the gateway's pricing tests; `node cli/scripts/sync-prices.js --check`. One case: a model that is in no table gives tokens and no dollar figure,
    not zero. Document: `docs/peek/` beside the existing price document.
  - Done when: every model that the official page lists as current has a row, both files agree, and no routing decision changes.

---

## Phase 2: Foundation (blocks the stories, except most of US5)

**Purpose**: honest instruments, the seams in the engine, and the first measurements. No fix for the 1.2 seconds before T011 has explained it.

- [ ] T008 [P] Strict stand-in provider: `scripts/scorecard/strict_provider.py`
  - Contract: scorecard.md "Strict stand-in provider", all seven points. Reuse `scripts/baseline/fake_provider.py` by import; do not edit it.
  - Test: `scripts/scorecard/tests/test_strict_provider.py`: the three self-tests of the contract, and one difference in each thing that must
    arrive as sent. Document: `docs/scorecard/lab-provider.md`.
  - Done when: a changed earlier part is refused with the real wording, an unchanged one passes 40 turns, and it keeps 200 slow answers open at once.
- [ ] T009 Made-up conversations: `scripts/scorecard/workloads.py`
  - Needs: T008. Contract: scorecard.md "Made-up conversations".
  - First step: run the installed `claude` once against T008 with a made-up key, a made-up prompt and a sandbox `CLAUDE_CONFIG_DIR`. Write down
    field names, header names and the fixed words of its first `system` block. Keep no other text.
  - Test: `scripts/scorecard/tests/test_workloads.py`: same seed, same bytes; each shape has the headers and parts listed; no text comes from
    outside the file. Document: `docs/scorecard/lab-conversations.md`.
  - Done when: all nine shapes run against T008 with no gateway between and none is refused.
- [ ] T010 [P] Process sampler: `cli/assets/gateway/app/proc_sample.py`
  - Contract: machine.md "Recorder".
  - Test: `cli/assets/gateway/tests/test_proc_sample.py`: 100 MB allocated shows at least 90 MB more; one second of work shows at least 0.8 s;
    `started` of a process begun by the test is within 2 seconds of the time it was begun; an unreadable process gives null. Document:
    `docs/machine-cost/recorder.md`.
  - Done when: it passes on macOS and Linux, starts no program, and the Windows path has a test with made-up system calls.
- [ ] T011 Explain the 1.2 seconds: `scripts/scorecard/stage_breakdown.py`
  - Needs: T008, T009. Do: sandbox gateway, everything allowed in shadow, 50 requests. Split each request into import, parse and write, model
    discovery, each feature, everything else. Run also with all off, and with discovery answered at once.
  - Test: `scripts/scorecard/tests/test_stage_breakdown.py`: a planted 300 ms wait appears in the right part. Document:
    `docs/machine-cost/<date>-stage-breakdown.md`.
  - Done when: the document accounts for at least 90% of the time, for the first and later requests separately, and says which of the four
    explanations in research.md section 6 hold.
- [ ] T012 First machine baseline: `scripts/scorecard/machine_baseline.py`
  - Needs: T008, T009, T010. Do: memory and CPU of today's gateway, idle for 10 minutes and under 500 requests, for all off, default, and
    everything in shadow. The waiting added by the bare gateway, for the 20 ms of SC-003. Each hook, 50 times: time, CPU and memory.
  - Test: `scripts/scorecard/tests/test_machine_baseline.py` with a planted 50 MB holder. Document: `docs/machine-cost/<date>-baseline.md`.
  - Done when: the document has the figures with machine type, commit and spread over three runs. This is the "before" for every later claim.
- [ ] T013 [P] Can the two switched-on features act on Claude Code? `scripts/scorecard/reach_probe.py`
  - Needs: T008, T009. Do: run `hoist` and `delta` on every shape and count each reason for not acting, once as today and once with the session id
    passed.
  - Test: `scripts/scorecard/tests/test_reach_probe.py`: a planted feature that never acts gives a full count of its one reason. Document:
    `docs/scorecard/<date>-hoist-delta-reach.md`.
  - Done when: the document confirms or corrects research.md section 4 with the counts.
- [ ] T014 [P] Request scope: `cli/assets/gateway/app/request_scope.py`
  - Needs: T003. Lane J. Contract: request-scope.md "`request_scope.py`", every row and rule; front-door.md "The front door looks after itself" for
    `watch_parent`.
  - First step: the form of the login header for a key and for a subscription, from the official documentation. Never read a real one.
  - Test: `cli/assets/gateway/tests/test_request_scope.py`: key, subscription and unknown login, and no side call without a key; a front door that
    stops answering is ended after three misses and a sleeping computer causes none; clock from the last body byte to the first provider call; a side
    call counts as waiting and is given up in time; one claim; 409; claims port gone; tail runs once after the answer starts; refusal seen in a
    streamed 400; web socket untouched; the process ends when its parent is killed. Document: `docs/routing/request-scope.md`.
  - Done when: all pass with a small test app, without editing `app.py`.
- [ ] T015 [P] Where each feature edits: `scripts/scorecard/edit_zones.py`, `cli/assets/gateway/app/edit_zones.json`
  - Needs: T009. Fields: `EditZone.zones`, `EditZone.stateful`, `EditZone.module_sha`.
  - Test: `scripts/scorecard/tests/test_edit_zones.py` with one planted feature per zone and one that remembers. Document:
    `docs/scorecard/edit-zones.md`.
  - Done when: every wired feature has a row or is listed as "never edited anything in the lab".
- [ ] T016 Conversation plan and mode: `cli/assets/gateway/app/conversation_plan.py`, `cli/assets/gateway/app/route_mode.py`
  - Needs: T014. Lane J. Contract: request-scope.md "`conversation_plan.py`" and "`route_mode.py`". Fields: every field of `ConversationPlan`, and
    `Connection.claude.mode`.
  - Test: `cli/assets/gateway/tests/test_conversation_plan.py`: every row of the `mode_for` table and every plan case under "Must be tested", with a
    made-up `edit_zones.json`; levels 1 and 2, a trip, a switch and a profile change leave a plan alone; a refusal of an unedited conversation is not
    counted; limits of 20,000 rows and 7 days. Document: `docs/routing/conversation-plan.md`.
  - Done when: all pass, and a request that only checks a permission gets an observe-mode plan in save mode too.
- [ ] T091 The line and the places: `cli/assets/gateway/app/room.py`, and its calls in `cli/assets/gateway/app/request_scope.py` and
  `cli/assets/gateway/app/conversation_plan.py`
  - Needs: T014, T016. Lane J. Contract: request-scope.md "Line and connections (`room.py`)", every row and rule. Fields: `ConversationPlan.short`,
    `RuntimeState.places`.
  - Test: `cli/assets/gateway/tests/test_room.py`: every case under *Room* in "Must be tested", with a small test app and a provider that holds its
    answers. Document: `docs/routing/line-and-connections.md`.
  - Done when: all pass, and taking away "edited first" or giving the last 40 places to everyone each makes a named test fail.
- [ ] T017 Patches A1 and A2 for `cli/assets/gateway/app/app.py`, with empty `cli/assets/gateway/app/resources_api.py` and
  `cli/assets/gateway/app/scorecard_api.py`
  - Needs: T013, T014, T016. Lane A: written here, applied by the decide-path owner. Contract: request-scope.md "Patches for lane A".
  - Test: `cli/assets/gateway/tests/test_app_seams.py`: features get a session from Claude Code's headers; two agents differ; the raw id is in no
    table; reports keep the session value they have today; the plan exists before the first feature runs, for `layers.py` and
    `more_layers.py`; `code_sha` is in the features answer. Run also `test_app.py`, `test_hoist.py`, `test_delta_context.py`,
    `test_attribution_capture.py`, `test_admin_cors_security.py`, `test_features_api.py`. Document: `docs/routing/app-seams.md`.
  - Done when: applied on `dev` by its owner, and T013 was run again with the result added to its document.
- [ ] T092 Patch A8: connections of the shared client, in `cli/assets/gateway/app/app.py`
  - Needs: T017, T091. Lane A. Contract: request-scope.md A8. Now: `app.py:483` makes the client with the library's defaults, 100 connections and up
    to 600 seconds of waiting.
  - Test: `cli/assets/gateway/tests/test_app_seams.py`: 150 answers held open and one more request leaves at once; with all places taken nothing is
    claimed and nothing waits over 1.1 seconds; every use of the client in the source is of a known kind. Document: section in
    `docs/routing/line-and-connections.md`.
  - Done when: applied on `dev`, and the 150 hold on macOS with the number of open files a login service gets.
- [ ] T018 Patch A3: remember a failed model discovery and refresh it off the request path, in `cli/assets/gateway/app/app.py`
  - Needs: T011, T017. Lane A. Start from `docs/reliability/2026-12-21-g35-model-discovery-negative-cache.patch`.
  - Test: `cli/assets/gateway/tests/test_model_discovery.py`: a provider that fails discovery adds no waiting to the second request, and none over 50
    ms to the first; with a subscription login or an unknown one no discovery is made. Document: section in
    `docs/reliability/2026-12-21-reliability-and-storage-hardening.md`.
  - Done when: applied on `dev`.
- [ ] T019 One place for the mode, the deadline and the pin: `cli/assets/gateway/app/layer_kit.py`, `cli/assets/gateway/app/more_layers.py`,
  `cli/assets/gateway/app/layer_timing.py`, `cli/assets/gateway/app/layer_catalog.py`
  - Needs: T003, T011, T016. Lane B. Contract: request-scope.md "Stage deadline and loading".
  - Test: `cli/assets/gateway/tests/test_stage_deadline.py`; also `test_layer_kit.py`, `test_layer_timing.py`, `test_more_layers.py`,
    `test_more_layers_order.py`, `test_more_layers_seam.py`. Prove that a tripped or switched-off feature stays on in a conversation that has it,
    and that an off feature is never imported. Document: section in `docs/routing/conversation-plan.md`.
  - Done when: all pass and T011 run again shows no import on the first request.

**Checkpoint**: requests can be measured, claimed and kept stable. The 1.2 seconds is explained.

---

## Phase 3: User Story 5 - A local build shows the work that was meant to be in it (P1)

**Goal**: one command builds and runs all surfaces apart from the installed copy and checks for finished work.

**Independent test**: quickstart.md, US5.

- [ ] T020 [P] [US5] List of finished work: `docs/local-build/finished-work.json`
  - Needs: T001. Fields: `FinishedWork.state`, `FinishedWork.commit`, `FinishedWork.proof`, `FinishedWork.reason`, `FinishedWork.owner`,
    `FinishedWork.next_step`. Contract: profile-and-build.md "The list".
  - Do: start from every thread, branch and pull request that was meant for this build, in all three repositories:
    `docs/alignment/2026-12-22-recovery-ledger.md`, the alignment board, the desktop and website `docs/`, remote branches that hold commits `dev` does
    not, open pull requests. The ledger alone is not enough: it says that some were not checked. For work that is not finished: tell the coordinator,
    who has it finished and landed first. Only what cannot be done now stays `unfinished`.
  - Test: `scripts/local-build/test/finished_work.test.mjs`: every item complete for its state; every landed commit an ancestor of its repository's
    `dev`; no thread of the ledger is missing. Document: `docs/local-build/finished-work.md`, with how the list was made and what was searched.
  - Done when: each thread, branch and pull request found has exactly one line, and none is `unfinished` without reason, owner and next step.
- [ ] T021 [P] [US5] Build script: `scripts/local-build/build.mjs`
  - Needs: T007. Contract: profile-and-build.md "Build".
  - Test: `scripts/local-build/test/build.test.mjs` with three small made-up repositories: behind, changed, good. Document:
    `docs/local-build/README.md`.
  - Done when: it builds the three real repositories into an empty folder and `build.json` names their commits.
- [ ] T024 [P] [US5] Identity and sandbox guard in the desktop app: `cheaper-desktop` `main.js`, `scripts/test-build-info.js`
  - Needs: T007. Lane K. Contract: profile-and-build.md "Identity" and "Run".
  - Do: the About window shows version, commit and content of the bundled CLI. With `CHEAPER_SANDBOX=1` the app registers neither the `cheaper://`
    address nor the login item.
  - Test: `scripts/test-build-info.js` there, added to its `npm test`. Document: its `docs/desktop/`.
  - Done when: both hold in a development run.
- [ ] T022 [US5] Run and stop scripts: `scripts/local-build/run.mjs`, `scripts/local-build/stop.mjs`
  - Needs: T021, T024. Contract: profile-and-build.md "Run".
  - Test: `scripts/local-build/test/run.test.mjs`: free ports, own home, nothing left after stop, real home unchanged. Document: section in
    `docs/local-build/README.md`.
  - Done when: all surfaces answer, and stop leaves no process, port or file.
- [ ] T023 [US5] Check script and the one command: `scripts/local-build/check.mjs`, `scripts/local-build/up.mjs`
  - Needs: T020, T022. Contract: profile-and-build.md "Check" and the `up.mjs` row. `up` builds, runs and checks (FR-063).
  - Test: `scripts/local-build/test/check.test.mjs`, `scripts/local-build/test/up.test.mjs`: one missing item, one wrong identity, unfinished threads
    named; `up` stops at the first failure and leaves nothing half started. Document: section in `docs/local-build/README.md`.
  - Done when: one command goes from nothing to a checked build, the report names a missing item with its thread and commit, and the exit code is then
    1.
- [ ] T026 [US5] First real run, recorded in `docs/local-build/<date>-first-run.md`
  - Needs: T020 to T024. Do: run quickstart.md US5 with `up.mjs`. Look at each picture. The website shows its identity from T025 on and the dashboard
    from T058 on; until then the report says "not shown yet" for them.
  - Test: the check script itself, once on the build and once with one item's proof removed.
  - Done when: every item is "there", or each missing one has a cause (never merged, merged and lost, built from an old folder, proof wrong) and
    a follow-up task for its thread; and every unfinished thread is named in the report (SC-009).
- [ ] T025 [P] [US5] Identity on the website admin page: `cheaper-web` `web/admin.html`, `web/js/admin-features.js`
  - Needs: T007, T017. Lane W. Test: `tests/unit/admin-features.test.mjs` there. Document: its `docs/admin/`. No deploy.
  - Done when: the page shows the gateway's `code_sha` from the features answer after connecting, and T023's check passes with it.

**Checkpoint**: what is built is known. Every later story is shown on this build.

---

## Phase 4: User Story 1 - Claude always works, with Cheaper or without it (P1)

**Goal**: automatic routing with a tested way round, in observe mode.

**Independent test**: quickstart.md, US1.

- [ ] T027 [P] [US1] Front door: `cli/src/front_door.js`
  - Needs: T003, T006. Contract: front-door.md "What happens to each request", "Take-back", "Bytes and headers", and the last two rows of "The front
    door looks after itself" with a made-up `undo` and `pluginPresent`.
  - Test: `cli/test/front_door.test.js` with a made-up keeper and engine and a counting provider: every case under *Take-back*, *Time*, *Room*,
    *Login*, *Itself* and *Bytes*, a stop during a stream, `/healthz` answered while the engine is stuck, and no header value or body text in the log.
    Document: `docs/routing/front-door.md`.
  - Done when: in every failure case a request that was not claimed reaches the provider exactly once.
- [ ] T087 [P] [US1] Engine keeper: `cli/src/engine_keeper.js`
  - Needs: T003, T006. Contract: front-door.md "Looking after the engine", without the replacement (T043) and the idle stop (T046).
  - Test: `cli/test/engine_keeper.test.js` with a made-up engine and clock: slow start, three failed checks, crash waits, five crashes, no
    Python, stop. Document: `docs/routing/engine-keeper.md`.
  - Done when: every state in `RuntimeState.engine.state` is reached and left in a test.
- [ ] T030 [P] [US1] Address check and the only code that edits Claude's address: `cli/assets/plugin/hooks/link.js`
  - Contract: connect.md "Undoing" and "Address check in the hooks". Fields: every field of `Connection`; `RuntimeState.provider_ok`.
  - First step: the points under "To check first" in connect.md.
  - Test: `cli/test/link.test.js`: every case under "Must be tested" that concerns the file and the check: dead, stuck with an open port, offline in
    three ways, Node's file moved, a deleted installation. Document: `docs/routing/connect.md`.
  - Done when: a dead or stuck front door is undone in under 2 seconds, an offline computer changes nothing, and a live one costs under 100 ms.
- [ ] T028 [US1] One arrangement for every way to start: `cli/src/gateway.js`
  - Needs: T005, T006, T017, T018, T027, T030, T087, T092. Lane C. Contract: front-door.md "Ways to start, stop and restart" and "The front door looks
    after itself". `restart` stops and starts until T043; `restart --stuck` ends a front door that does not answer. Hands `link.undo` and the plugin
    check of `freshness.js` to the front door, and raises the number of files both processes may open.
  - Test: `cli/test/gateway.test.js`, `cli/test/doctor.test.js`: every case under *Life* but the replacement, every case under *Itself* with real
    processes, a take-over by the service manager, and `CHEAPER_FRONT_DOOR=0`. Document: section in `docs/routing/front-door.md`.
  - Done when: `start` and `serve` give the same process tree, stop puts Claude's address back and frees the port, and housekeeping runs in both.
- [ ] T029 [US1] Start-up entry uses the service form and loads at once: `cli/src/autostart.js`
  - Needs: T028. Lane C. Contract: front-door.md, the paragraph "Start-up entry".
  - Test: `cli/test/autostart.test.js` with a made-up launchctl, systemctl and schtasks: loaded now, not only at the next login; an entry the user
    switched off stays off. Document: section in `docs/routing/front-door.md`.
  - Done when: the state after enabling is "registered" and loaded, or the message says exactly why not; and `Background` was measured against
    `Standard`.
- [ ] T086 [P] [US1] The desktop app starts and stops the same arrangement: `cheaper-desktop` `main.js`
  - Needs: T024, T028. Lane K. Contract: front-door.md "Ways to start", the desktop row.
  - Test: `scripts/test-gateway-log.js`, `scripts/test-gateway-external.js`, `scripts/test-gateway-deps.js` and `scripts/check-deeplink.js`
    there, which expect the old command today. Document: its `docs/desktop/`.
  - Done when: the app and `cheaper gateway start` give the same process tree; quitting puts Claude's address back first; a gateway the app did
    not start keeps running.
- [ ] T031 [US1] Connect, disconnect, status: `cli/src/connect.js`
  - Needs: T002, T003, T028, T029, T030, T089. Lane J. Contract: connect.md, all but "Address check in the hooks" and `--trials` (T095).
  - Test: `cli/test/connect.test.js`, `cli/test/install.test.js`: each refusal leaves the file byte-equal, no start-up entry and no new process;
    `--save` is refused while a memory, CPU or disk limit is `proposed`; the message about a removed Node names file, key and value; second run; dry
    run; status table with both shares; `install` neither connects nor offers to (open question 8). Document: `docs/routing/connect.md`.
  - Done when: all pass, and a check with the installed `claude`, a sandbox `CLAUDE_CONFIG_DIR` and T008 shows that a running session follows a
    changed address. If it does not follow it, stop: the owner has to know before anyone connects that a dead front door then means restarting open
    sessions.
- [ ] T032 [US1] Hooks call the check and report themselves: `cli/assets/plugin/hooks/thrift.js`, `cli/assets/plugin/hooks/hooks.json`,
  `cli/assets/plugin/hooks/inject-tagline-cmd.js`, `cli/assets/plugin/hooks/stop-tagline.js`
  - Needs: T012, T030, T089. Lane F, plugin version and manifest as in T088. Fields: `HookTiming.hooks`, `HookTiming.route.through`, `Limit.id`
    `hook_p95_ms` and `hook_one_ms`.
  - Do: each hook, the two of a tool-call limit included, reports its time, CPU, peak memory and the size of the text it gave to Claude when it ends
    (FR-070). Reports of hooks that end at once must not overwrite each other.
  - Test: `cli/test/thrift_hooks.test.js`, `cli/test/inject_tagline.test.js`: no extra process; child ended at its limit; report written, a planted 50
    MB and a planted second of CPU seen; text size counted; address never written; the savings line left out for 24 hours when the limit acts.
    Document: `docs/routing/hooks.md`.
  - Done when: every hook run is recorded, no hook outlives its limit (FR-054), and today's limits of 8 and 12 seconds stay until `hook_one_ms` is
    calibrated (T045).
- [ ] T033 [US1] Patch A4: pass everything on unchanged, in `cli/assets/gateway/app/app.py`
  - Needs: T017. Lane A.
  - Test: `cli/assets/gateway/tests/test_transparency.py`: address query, `HEAD /api/hello`, error bodies, rate-limit headers, `ping`, unknown fields,
    `safeguards` and `safeguard_results`, tool-use ids, a provider that hangs up; a made-up login and key leave as they came, only to their provider,
    and are in no file, log or error text of the sandbox (FR-071). Document: `docs/routing/pass-through.md`.
  - Done when: applied on `dev` and FR-011 is covered line by line.
- [ ] T034 [US1] Patch A5: observe mode and permission checks, in `cli/assets/gateway/app/app.py`
  - Needs: T016, T017. Lane A. Contract: request-scope.md, A5.
  - Test: `cli/assets/gateway/tests/test_observe_mode.py`: with every feature on, the provider gets the client's exact bytes and model and no
    other paid request; no row says a feature acted; every booked saving is zero. A permission check, in both forms, leaves as it came in save
    mode too. Document: `docs/routing/observe-mode.md`.
  - Done when: applied on `dev`, and a gateway without `connect.json` behaves as before for every other request.
- [ ] T035 [US1] Uninstall undoes the address first: `cli/src/uninstall.js`
  - Needs: T031. Lane E. Test: `cli/test/uninstall_residue.test.js`. Document: section in `docs/routing/connect.md`.
  - Done when: Claude's address is the provider's before anything stops, and the message names the line that stays.
- [ ] T036 [US1] Fail-safe proof: `tests/e2e/fail-safe.spec.js`
  - Needs: T028 to T034. Do: quickstart.md US1 steps 2 and 4, streaming, with the strict provider and a client that repairs and repeats a request as
    Claude Code does. Once in observe mode and once in save mode with one byte-changing feature. Then the front door itself: killed, stuck with an
    open port, and offline.
  - Test: the file itself. Document: `docs/routing/<date>-fail-safe-proof.md`.
  - Done when: SC-001 holds in observe mode, with the 1.1 seconds measured on the requests that were not claimed; in save mode each conversation that
    went round the engine has at most one refused request; Cheaper itself sent no request twice; after a killed front door it answers again within 15
    seconds or the address is the provider's at the next prompt; and removing the claim makes the test fail.

**Checkpoint**: smallest useful result. Claude goes through Cheaper safely, nothing is changed, evidence collects.

---

## Phase 5: User Story 2 - Cheaper never slows my machine down (P1)

**Goal**: measured limits, shadow work off the path, back-off.

**Independent test**: quickstart.md, US2.

- [ ] T037 [P] [US2] Recorder: `cli/assets/gateway/app/resources.py`
  - Needs: T003, T004, T006, T010, T014. Contract: machine.md "Recorder". Fields: `ResourceSample.memory_mb`, `ResourceSample.level`, every field of
    `Hour` and `SessionDay`, `HookTiming.hooks`.
  - Test: `cli/assets/gateway/tests/test_resources.py`: sleep gap, clock moved back, null for unreadable, 48-hour and 400-day limits, 5 MB cap, two
    engines at once; hooks' reports added up once each; requests while watching was paused; kinds of login as counts. Document:
    `docs/machine-cost/recorder.md`.
  - Done when: its own cost over one hour is under its limit.
- [ ] T038 [P] [US2] Back-off controller: `cli/assets/gateway/app/backoff.py`
  - Needs: T003. Contract: machine.md "Limits" (its table) and "Back-off". Field: `Limit.max_level`.
  - Test: `cli/assets/gateway/tests/test_backoff.py`: a table of made-up minutes for each limit and direction; the highest level of each limit;
    waiting far over its hard limit for an hour stays at 2; only the restart limit, memory, CPU and the user reach 3; no flapping; the good time
    doubles after a quick return, up to two hours; pressure, hold by the user across a restart, level 3 without traffic comes down, `proposed` never
    acts. Document: `docs/machine-cost/back-off.md`.
  - Done when: `step` is pure and every row of the contract has a case.
- [ ] T039 [P] [US2] Shadow helper: `cli/assets/gateway/app/shadow_worker.py`
  - Needs: T005, T010, T014. Contract: request-scope.md "`shadow_worker.py`".
  - Test: `cli/assets/gateway/tests/test_shadow_worker.py`: each row of the rule table, including parent killed and a feature that hangs; the
    record it writes is one that `cli/src/processes.js` accepts. Document: `docs/machine-cost/shadow-helper.md`.
  - Done when: no helper is left one minute after its parent dies.
- [ ] T040 [US2] Evidence row waits for the helper: `cli/assets/gateway/app/attribution.py`, `cli/assets/gateway/app/attribution_writer.py`
  - Needs: T039. Lane I. Contract: request-scope.md, "Evidence row".
  - Test: `cli/assets/gateway/tests/test_attribution_capture.py`, `test_attribution_fold.py`: a skipped feature is absent, not silent; verdicts
    on the same traffic are equal before and after when nothing is skipped. Document: section in
    `docs/attribution/2026-12-21-feature-evidence.md`.
  - Done when: `POLICY_V` and the row format version are unchanged.
- [ ] T041 [US2] Shadow work leaves the request: `cli/assets/gateway/app/more_layers.py`, `cli/assets/gateway/app/layer_kit.py`
  - Needs: T019, T038, T039, T040. Lane B.
  - Test: `cli/assets/gateway/tests/test_more_layers_seam.py`, `test_layer_adoption.py`: nothing of a shadow feature runs before the provider
    call; level 1 stops it; `CHEAPER_SHADOW_INLINE=1` brings the old way back. Document: section in `docs/machine-cost/shadow-helper.md`.
  - Done when: T011 run again shows at most 200 ms at the 95th percentile with everything in shadow and at most 20 ms with everything off
    (SC-003). The before and after are in its document.
- [ ] T042 [US2] Patch A6: health answer and recorder start, in `cli/assets/gateway/app/app.py`
  - Needs: T037, T038. Lane A. Test: `cli/assets/gateway/tests/test_app_seams.py`. Document: section in `docs/routing/app-seams.md`.
  - Done when: applied on `dev`; `/healthz` carries `machine.level`, `machine.recycle`, `places` and `openai_upstream`; no classifier call at level 1.
- [ ] T043 [US2] Replace an engine without a gap, and straight through at level 3: `cli/src/engine_keeper.js`, `cli/src/gateway.js`
  - Needs: T028, T042. Lane C. Contract: front-door.md "Replacing the engine"; `gateway restart`.
  - Test: `cli/test/engine_keeper.test.js`, `cli/test/gateway.test.js`: a stream survives; no request goes straight, and none reaches the second
    engine before it is ready; a second engine that never comes up leaves the first; changed engine files lead to one replacement, half-copied ones to
    none; at most one in 10 minutes for memory. The test's own limits file marks the memory limit `calibrated`. Document: section in
    `docs/routing/engine-keeper.md`.
  - Done when: a planted leak leads to one replacement and every request is answered through an engine.
- [ ] T044 [US2] Soak: `scripts/scorecard/soak.py`
  - Needs: T032, T041, T043. Contract: scorecard.md "Instruments".
  - Test: `scripts/scorecard/tests/test_soak.py`: planted leak, litter and orphan are each reported. Document: `docs/machine-cost/<date>-soak.md`.
  - Done when: 2,000 requests and 200 runs of each hook are recorded with memory, CPU, disk and processes at the start, middle and end.
- [ ] T093 [US2] Full load: `scripts/scorecard/full_load.py` (FR-069, SC-012)
  - Needs: T008, T009, T010, T032, T041, T043, T047, T092. Can be written beside T044; the two runs never share a machine at the same time. T047
    stands in a later phase but needs only T008 and T009. Contract: scorecard.md "Instruments" and *Full load* under "Must be tested". Fields: every
    field of `LoadResult`.
  - Do: 50 made-up chats with sub-agents and real hook processes, 150 answers under way, five requests a second for ten minutes, one moment in which
    all 50 send, ten chats already edited by a planted feature, everything else in shadow. Again with a planted slow feature. No real provider.
  - Test: `scripts/scorecard/tests/test_full_load.py` on a small copy: passes as built; fails when "served first" is taken away; fails with 100
    connections; a planted 50 MB in a hook is seen. Document: `docs/machine-cost/<date>-full-load.md`.
  - Done when: SC-012 holds, SC-003 holds at full load too, and memory and CPU of every process, hooks included, are in the document. A missed limit
    goes to the owner with its figure.
- [ ] T045 [US2] Calibrate the limits: `cli/assets/gateway/app/limits.json`
  - Needs: T012, T044, T093. Rule: machine.md "Limits". Fields: `Limit.status`, `Limit.measured`. The 20 ms of SC-003 are settled here too. Test:
    `cli/assets/gateway/tests/test_limits.py`, `cli/test/limits.test.js`. Document: `docs/machine-cost/<date>-calibration.md`, two machines.
  - Done when: each `proposed` figure is `calibrated` with a measurement for one chat and one at full load, or stays `proposed` with the reason. A
    figure looser than the spec's goes to the owner. Save mode stays refused while a memory, CPU or disk limit is `proposed`.
- [ ] T046 [US2] Stop an idle engine: `cli/src/engine_keeper.js`, `cli/src/front_door.js` (only if T012 shows more than 100 MB idle)
  - Needs: T043, T045. Lane C. Test: `cli/test/engine_keeper.test.js`, `cli/test/front_door.test.js`: stops after 30 minutes, not while a
    dashboard is open; any new connection starts it; the first request goes straight while it starts. Document: section in
    `docs/routing/engine-keeper.md`.
  - Done when: built and measured, or closed with the figure that made it unnecessary.

**Checkpoint**: Cheaper's cost is known, limited and self-correcting.

---

## Phase 6: User Story 4 - Every feature has a scorecard and a decision (P1)

**Goal**: a trusted lab, one row and one decision per feature.

**Independent test**: quickstart.md, US4.

- [ ] T047 [P] [US4] Planted features and the lab's entry point: `scripts/scorecard/planted.py`, `scripts/scorecard/lab_app.py`
  - Needs: T008, T009. Contract: scorecard.md "Planted features".
  - Test: `scripts/scorecard/tests/test_planted.py`: each fault is real when run alone; none appears in the product's feature list. Document:
    `docs/scorecard/lab.md`.
  - Done when: all fourteen exist and the sandbox gateway starts with them.
- [ ] T048 [P] [US4] Facts from the code alone: `scripts/scorecard/static_facts.py`
  - Contract: scorecard.md "Instruments".
  - Test: `scripts/scorecard/tests/test_static_facts.py`. Document: `docs/scorecard/<date>-static-facts.md`.
  - Done when: every feature has kind, family, wired or not, stand-down reasons and dimension 11, and the 19 unwired ones and the ten that stand down
    on thinking blocks are listed, and so are the features without a facts row (122 on 2026-12-22, `EvidenceRecord`).
- [ ] T049 [US4] Bench, one process per feature: `scripts/scorecard/feature_bench.py`
  - Needs: T010, T047. Fields: every field of `LabResult` but reach, safety and tools.
  - Test: `scripts/scorecard/tests/test_feature_bench.py`: slow, busy, leak, litter, orphan and sticky are each caught; `planted_ok` passes. Document:
    `docs/scorecard/bench.md`.
  - Done when: dimensions 4 to 9 come out for the planted set on two runs with the same results.
- [ ] T050 [US4] Conformance through the whole gateway: `scripts/scorecard/conformance.py`
  - Needs: T008, T009, T015, T017, T019, T047. Fields: `LabResult.features`: reach, safety and tools. Contract: scorecard.md "Instruments" and "Strict
    stand-in provider", point 7.
  - Test: `scripts/scorecard/tests/test_conformance.py`: the planted conversation faults, the two reach cases and the one that throws. Document:
    `docs/scorecard/conformance.md`.
  - Done when: dimensions 1, 2 and 10 come out for the planted set, for all seven situations and all nine shapes.
- [ ] T051 [P] [US4] Decision function: `cli/assets/gateway/app/scorecard.py`
  - Needs: T003. Contract: scorecard.md "Decision", `EXTRA_ROWS` included. Fields: every field of `ScorecardRow`.
  - Test: `cli/assets/gateway/tests/test_scorecard.py`: nine rules, each way into rules 1 and 3, every pair that can meet, lab-only and watched never
    "keep", 0.1 to 1% of spend light and not light, `proposed` never fails a row, a hold that has ended, one whose time does not run, a fault that
    cannot be corrected, a second failure after a repair, the waiting budget, policy file unchanged. Document: `docs/scorecard/decision-rule.md`.
  - Done when: `decide` and `fit_budget` are pure, and all cases pass.
- [ ] T052 [P] [US4] What a model change costs inside a conversation: `scripts/scorecard/router_cost.py`
  - Needs: T008, T009. Contract: scorecard.md "The router's row".
  - Test: `scripts/scorecard/tests/test_router_cost.py` with hand-worked cases. Document: `docs/scorecard/<date>-router-cost.md`.
  - Done when: the document gives the prompt length at which a cheaper model costs more, marked `estimated`, and it is handed to the decide-path
    owner. No router change here.
- [ ] T053 [US4] Join, publish: `scripts/scorecard/build.py`
  - Needs: T048 to T052. Contract: scorecard.md "Output". Fields: `ScorecardRow.stale`, `ScorecardRow.first_decided_at`, `ScorecardRow.repair`,
    `LabResult.machine`.
  - Test: `scripts/scorecard/tests/test_build.py`: refuses a void run; the rows are exactly the registry plus `EXTRA_ROWS`; a second build keeps the
    first date and notices a repair; a made-up ledger with known counts, dates and amounts, none of which is in a published file (FR-074); an
    unapproved percentage neither. Document: `docs/scorecard/publishing.md`.
  - Done when: it writes the public table, the lists (features over a `proposed` limit included), `scorecard_data.json` and the local `scorecard.json`
    for the planted set.
- [ ] T054 [US4] First full run: `docs/scorecard/<date>-scorecard.md`, `cli/assets/gateway/app/scorecard_data.json`,
  `cli/assets/gateway/app/edit_zones.json`
  - Needs: T044, T053. Do: bench, conformance, soak for all features and for each row of `EXTRA_ROWS`, on a machine with nothing else running. Read
    ten rows by hand against the code, chosen across all decisions.
  - Test: `scripts/scorecard/tests/test_build.py` over the written files.
  - Done when: `instrument_ok` is true, every row has a decision, none is "keep", and errors found by hand are fixed in the lab and the run
    repeated.
- [ ] T055 [US4] Scorecard routes: `cli/assets/gateway/app/scorecard_api.py`
  - Needs: T017, T051. Test: `cli/assets/gateway/tests/test_scorecard_api.py`: joins live verdicts; stale row; token needed. Document:
    `docs/scorecard/api.md`.
  - Done when: both routes answer in the sandbox.
- [ ] T056 [US4] A feature that failed safety cannot be switched on: `cli/assets/gateway/app/features.py`
  - Needs: T001, T051. Lane G. Field: `ScorecardRow.locked`.
  - Test: `cli/assets/gateway/tests/test_features_api.py`: `on` refused with the reason, shadow allowed, a profile leaves it out. Document:
    `docs/feature-toggles/<date>-safety-lock.md`.
  - Done when: all pass.
- [ ] T057 [P] [US4] Scorecard command: `cli/src/scorecard.js`
  - Needs: T002, T055. Test: `cli/test/scorecard.test.js`. Document: `docs/cli/scorecard.md`.
  - Done when: list, one feature, filter and `--json` work, and a stopped engine gives the shipped lab rows.
- [ ] T058 [US4] Scorecard on the dashboard: `cli/assets/gateway/app/dashboard.html`
  - Needs: T001, T055. Lane D. Do: decision and reason beside each feature; detail on click; the long text behind an info icon. The page's foot shows
    the build identity from the features answer (FR-065).
  - Test: `cli/test/scorecard_dashboard.test.js`, `tests/e2e/scorecard.spec.js` in light, dark, phone and desktop sizes. Document:
    `docs/scorecard/dashboard.md`.
  - Done when: contrast passes in every theme and the pictures were looked at.
- [ ] T059 [US4] Repair list: `docs/scorecard/<date>-repairs.md`
  - Needs: T054. Do: for each "fix", first judge whether the fault can be corrected without losing the saving, and how (`ScorecardRow.dimensions`,
    `correctable`). If not, write the reason and who judged it; rule 1 then makes it a removal candidate. Else one new task here with the failing
    dimension, module, its test and the same lab run as proof. One task per family, the largest estimated saving first. Removal candidates go to T080.
  - Test: the families with a "fix" row in `scorecard_data.json` and the families named by the new tasks are the same list.
  - Done when: each "fix" row has a task, and the tasks are reviewed by the stronger model before anyone builds them.

- [ ] T094 [P] [US4] Trials: who gets a feature, and what it removed: `cli/assets/gateway/app/trials.py` (FR-072)
  - Needs: T009, T047. Contract: request-scope.md "Trials (`trials.py`)", every row and rule. Fields: every field of `Trial`.
  - Test: `cli/assets/gateway/tests/test_trials.py`: every case under *Trials* in "Must be tested". The planted feature `planted_known` removes
    exactly 1,000 tokens. Document: `docs/scorecard/trials.md`, with how a person can check a count by hand.
  - Done when: `plan_trials` and the choice of an arm are pure but for the random source, which is passed in; nothing acts without consent; and no
    text is in the store.
- [ ] T095 [US4] Trials act: `cli/assets/gateway/app/conversation_plan.py`, `cli/assets/gateway/app/more_layers.py`, `cli/src/connect.js`
  - Needs: T031, T041, T050, T091, T094. Lanes B and J. Contract: request-scope.md "How a plan is made or read", 5; connect.md, `--trials`. Fields:
    `ConversationPlan.arm`, `Trial.consent`.
  - Test: `cli/assets/gateway/tests/test_trials.py`, `test_conversation_plan.py`, `test_more_layers_seam.py`, `cli/test/connect.test.js`: an arm
    survives a restart, a switch and levels 1 and 2; a feature on trial that is `off` elsewhere acts only in its own conversations; removed tokens are
    booked once, after the answer; `--yes` and `--save` alone start no trial; `--no-trials` stops new ones and leaves running conversations alone.
    Document: section in `docs/scorecard/trials.md`.
  - Done when: all pass, and a run of T050 with a trial on shows no refusal in the seven situations.
- [ ] T096 [P] [US4] From an accepted "keep" to the evidence record: `scripts/scorecard/accept_keep.py` (FR-073)
  - Needs: T053. Contract: scorecard.md "Output", *From "keep" to a profile*. Fields: `EvidenceRecord`.
  - Test: `scripts/scorecard/tests/test_accept_keep.py` on copies of the files, and `cli/assets/gateway/tests/test_profiles.py`: an accepted feature
    is on in each allowed profile; without the record nothing changes; no approval, not a "keep" and no facts row are each refused with what is
    missing; a thirteenth is named as not fitting. Document: `docs/scorecard/accepting.md`.
  - Done when: all pass on a planted feature, and no real record was changed.

**Checkpoint**: each feature has a reasoned decision. Nothing is kept or removed yet.

---

## Phase 7: User Story 3 - See what it costs and what it saves, side by side (P1)

**Goal**: one view, one sentence.

**Independent test**: quickstart.md, US3.

- [ ] T060 [US3] Resources routes and the sentence: `cli/assets/gateway/app/resources_api.py`, `cli/assets/gateway/app/resources.py`
  - Needs: T017, T032, T037, T038, T090. Contract: machine.md "API". Names: data-model.md "Money". Routes: `GET /api/v1/resources`,
    `PUT /api/v1/resources/level`. Fields: `HookTiming.hooks`, `SessionDay`, `Hour.requests_paused`, `Connection.claude.observing_since`.
  - Test: `cli/assets/gateway/tests/test_resources_api.py`, `test_admin_cors.py`, `test_admin_cors_security.py`: seven rules, two rules that match at
    once, the same sentence for all four periods, observe mode never says that it saves; three money kinds never added; side costs of each kind; a
    model without a price; a subscription login; ratios only with proven or billed dollars; missing is null; partly covered period; the paused share;
    `review` in each case; both shares of sessions; the file for a stopped engine; a web page reaches neither route. Document:
    `docs/machine-cost/resources-and-money.md`.
  - Done when: money equals what the metrics summary and `net_report` give for the same period.
- [ ] T061 [P] [US3] Resources command: `cli/src/resources.js`
  - Needs: T002, T006, T060. Contract: machine.md "Command", `--level` and `--keep-watching` included. Test: `cli/test/resources.test.js`: engine up,
    stopped, never started; the question after observing. Document: `docs/cli/resources.md`.
  - Done when: it never starts the engine, the sentence is the first line, and it prints within 2 seconds.
- [ ] T062 [US3] Machine and money on the dashboard: `cli/assets/gateway/app/dashboard.html`
  - Needs: T058, T060. Lane D.
  - Test: `cli/test/resources_dashboard.test.js`, `tests/e2e/resources.spec.js`: one made-up day per sentence, light, dark, phone and desktop
    sizes. Document: section in `docs/machine-cost/resources-and-money.md`.
  - Done when: the sentence, both columns, side costs, the level, the limits that are over, both shares of today's sessions and, when it is due, the
    question after observing fit the first screen.
- [ ] T063 [P] [US3] The desktop window shows it: `cheaper-desktop` `scripts/test-features.js`
  - Needs: T062, T086. Lane K. Now: `main.js` loads the gateway's dashboard into the window (`loadURLWithToken(win.webContents, dashUrl(tab))`). No
    window loads `renderer/`, and two tests there already say so. So T062 is the desktop's view too, and nothing is built twice.
  - Test: `scripts/test-features.js` there: the window's address is the dashboard's, and the dashboard it loads holds the resource view. Document: its
    `docs/features/`.
  - Done when: the test fails if the window loads a file of its own, and a picture of the desktop window with the view was looked at.
- T064 was dropped: the website does not show resource figures (FR-030). Savings and usage on the web are spec 008, tasks T070 to T073 there (2026-12-24).

---

## Phase 8: User Story 6 - Cheaper cleans up after itself (P2)

**Goal**: bounded stores, no leftover processes, visible health.

**Independent test**: quickstart.md, US6.

- [ ] T065 [US6] Housekeeping by the list: `cli/src/maintenance.js`
  - Needs: T004, T028, T035. Lane E. Contract: machine.md "Housekeeping".
  - Test: `cli/test/maintenance.test.js`: each temporary store pruned at its limit; `history` never pruned; the newest backup of each settings file
    stays; waits at level 1 and under memory pressure; no sealing while `room()` is false; a sealing process over 512 MB in all is ended and has
    removed nothing. Document: `docs/storage/housekeeping.md`.
  - Done when: it runs under `start`, `serve` and the start-up entry.
- [ ] T066 [P] [US6] Sealing within 512 MB: `cli/src/forget.js`
  - Test: `cli/test/compact.test.js`, `cli/test/segment_stream.test.js`, with 500 MB of made-up history. Document: `docs/storage/<date>-sealing.md`.
  - Done when: peak memory, time and size before and after are in the document, and totals and identities agree. If it already fits, only the test and
    the figures are added.
- [ ] T067 [US6] Hooks tidy their own files: `cli/assets/plugin/hooks/thrift.js`
  - Needs: T032. Lane F. Test: `cli/test/thrift_hooks.test.js`: files unused for 7 days go, at most once a day, in under 50 ms. Document:
    `docs/storage/hook-files.md`.
  - Done when: 1,000 old files are gone after one session start and the current one stays.
- [ ] T068 [US6] Reaper and records in the front door's process: `cli/src/gateway.js`
  - Needs: T005, T043. Lane C. Test: `cli/test/gateway.test.js`: a killed front door's engine is ended by the next start. Document: section in
    `docs/machine-cost/processes.md`.
  - Done when: every process Cheaper starts has a record.
- [ ] T069 [P] [US6] Limit and daily totals for the metrics store: `cli/assets/gateway/app/metrics.py`
  - Needs: T012. Do: measure bytes per 1,000 calls first.
  - Test: `cli/assets/gateway/tests/test_metrics.py`: totals per day and per feature equal before and after pruning; verdicts over 90 days unchanged.
    Document: `docs/storage/metrics-retention.md`.
  - Done when: the 400-day figure is confirmed or changed with the measurement, and the owner has seen it.
- [ ] T070 [US6] Health command lists both registries: `cli/src/doctor.js`
  - Needs: T004, T005, T065. Lane E. Test: `cli/test/doctor.test.js`. Document: `docs/cli/doctor.md`.
  - Done when: each store shows size and limit, each process age and parent, a store over its limit is named, and so is housekeeping that has not run
    for 7 days, with why.
- [ ] T071 [US6] Uninstall by the lists: `cli/src/uninstall.js`
  - Needs: T035, T070. Lane E. Test: `cli/test/uninstall_residue.test.js`: only stores with `Store.uninstall` `keep` are left, and each is named.
    Document: `docs/storage/uninstall.md`.
  - Done when: the sandbox holds nothing else.
- [ ] T072 [US6] Ninety days in minutes: `scripts/scorecard/ninety_days.py`
  - Needs: T065 to T069. Test: `scripts/scorecard/tests/test_ninety_days.py`: a planted store without a limit is caught. Document:
    `docs/storage/<date>-ninety-days.md`.
  - Done when: working data is at most 200 MB, history totals are equal, no process is left.

---

## Phase 9: User Story 7 - Turn the savings profile off, and on again (P2)

**Goal**: one switch, same everywhere, remembers the last choice.

**Independent test**: quickstart.md, US7.

- [ ] T073 [US7] Pause and bring back: `cli/assets/gateway/app/features.py`, `cli/src/profile.js`, and patch A7 for `cli/assets/gateway/app/app.py`
  - Needs: T001, T042, T056. Lane G; the patch goes to lane A. Contract: profile-and-build.md "Profile switch".
  - Test: `cli/assets/gateway/tests/test_profiles_store.py`, `test_profile_transitions.py`, `test_profiles_api.py`, `cli/test/profile_cmd.test.js`:
    every row of the request table, restart, older store files, `by_hand` and `not_fitting` with thirteen kept features. Document:
    `docs/feature-toggles/2026-12-22-savings-profiles.md`.
  - Done when: all pass, hand-set switches survive, and A7 is applied on `dev`.
- [ ] T074 [US7] Dashboard switch: `cli/assets/gateway/app/dashboard.html`
  - Needs: T062, T073. Lane D.
  - Test: `cli/test/profile_dashboard.test.js`: Speed, off, reload, on, Speed; failed save returns; keyboard; "nothing is switched on" text; on the
    paid plan a feature switched on by hand is named, with the action that stops everything (free plan: 008 T035); kept features that did not fit are named. Document: section in
    `docs/feature-toggles/2026-12-22-savings-profiles.md`.
  - Done when: checked in light, dark, phone and desktop sizes.
- [ ] T075 [P] [US7] The desktop window shows the switch: `cheaper-desktop` `scripts/test-features.js`
  - Needs: T063, T074. Lane K. As T063: the dashboard's switch is the desktop's. Test: `scripts/test-features.js` there: the dashboard it loads holds
    the switch. Document: its `docs/features/`.
  - Done when: Speed, off, on was done by hand in the desktop window of a local build, and the picture was looked at.
- [ ] T076 [P] [US7] Website switch: `cheaper-web` `web/js/admin-features.js`
  - Needs: T025, T073. Lane W. Test: `tests/unit/admin-features.test.mjs` there. Document: its `docs/admin/`. No deploy.
  - Done when: same states and words as the dashboard.

---

## Phase 10: User Story 8 - Features that fail are removed cleanly (P3)

**Goal**: removal that breaks nothing, only with the owner's approval.

**Independent test**: quickstart.md, US8.

- [ ] T077 [US8] Markers for removed features: `cli/assets/gateway/app/tombstones.json`, `cli/assets/gateway/app/features.py`
  - Needs: T073. Lane G. Field: `RemovalMarker.approval`.
  - Test: `cli/assets/gateway/tests/test_tombstones.py`: saved switch ignored, told once; an entry without approval fails. Document:
    `docs/scorecard/removal.md`.
  - Done when: the planted feature can be removed by the steps in scorecard.md.
- [ ] T078 [P] [US8] Reports keep old history: `cli/assets/gateway/app/attribution_report.py`
  - Needs: T077. Test: `cli/assets/gateway/tests/test_attribution_report.py`: old rows show the old name with "removed". Document: section in
    `docs/scorecard/removal.md`.
  - Done when: figures are unchanged by a removal.
- [ ] T079 [US8] Removal list generator: `scripts/scorecard/build.py`
  - Needs: T054, T077. Test: `scripts/scorecard/tests/test_build.py`: names every file, test and document that goes, and every feature that reads
    a removed one. Document: section in `docs/scorecard/publishing.md`.
  - Done when: `--removal-list` writes a list that a person can approve.
- [ ] T080 [US8] First list for the owner: `docs/scorecard/<date>-removal-list.md`
  - Needs: T079. Do: only what the lab may decide: rules 1 and 2, the "same text" way into rule 3, and `observer`. Start with the features that are
    not wired, and name for each the document that planned to connect it.
  - Test: each feature in the list has one of those rules in `scorecard_data.json`.
  - Done when: the owner's answer is recorded in the file, item by item.
- [ ] T081 [US8] Remove what was approved, one commit per family: `cli/assets/gateway/app/layer_catalog.py`, the named modules and tests
  - Needs: T041, T074, T078, T080 with an approval. Lane B. Do: scorecard.md "Removal" step 3.
  - Test: the family's neighbours, `test_features.py`, `test_layer_adoption.py`, `cli/test/profile_dashboard.test.js`, the class and profile
    goldens. Document: the marker, and the family's own document.
  - Done when: the feature list is shorter by exactly the approved names and T044's soak passes again.

---

## Phase 11: Real traffic and closing

Two finish lines. *Built* ends with T085. *Judged on real use* ends with T100 and answers the owner's first question. Everything here writes only what
FR-074 allows into the repository: decisions, rules, steps, lab figures and yes or no. Counts, amounts and dates of use never go into it.

- [ ] T082 First real conversation in observe mode, recorded in `docs/scorecard/<date>-first-real-run.md`
  - Needs: T036, T041, T061, T090; the owner's agreement. Do: quickstart.md "Real Claude traffic", part 1, with auto mode on.
  - Test: steps 3 to 5 of that part.
  - Done when: the session is counted as routed, nothing was refused, auto mode's server check stayed enabled before and after the first answer, and
    the first evidence rows were read back. The document says so with yes or no for each, and no figure.
- [ ] T084 [P] README section on what Cheaper costs and how it protects the machine: `README.md`
  - Needs: T002, T045, T061. Lane H. Test: `cli/test/cli_help.test.js`.
  - Done when: every figure in it links to a lab measurement and nothing unproven is claimed.
- [ ] T085 **First finish line: built.** Run all of quickstart.md but the real-use parts 2 and 3 on one build and write
  `docs/scorecard/<date>-closing.md`
  - Needs: all stories but T081, and T082.
  - Test: every numbered step of quickstart.md up to there, with its result.
  - Done when: each point of "Built" in the spec's definition of done has its proof, each requirement has its test and result or is listed as not done
    with the reason, and the spec's "not verified" list is up to date. The work is then called "built, not judged on real use". Then run
    `/speckit-converge`.
- [ ] T097 Observe on daily work until there is enough data (FR-012)
  - Needs: T082, T062, T085; the owner's agreement to leave it on. Do: quickstart.md "Real Claude traffic", part 2. Nobody watches or prompts: the
    product itself has to ask.
  - Test: `review.due` became true for one of its two reasons, the question was seen in the view, and the answer was kept.
  - Done when: the owner has seen what watching found and has chosen to save, go on or disconnect. Rule 3 may already end features that only watching
    can judge. Document: `docs/scorecard/<date>-observed.md`, with the choice and the list of decisions that changed.
- [ ] T098 Trials: one conversation, then a share of new ones (FR-072)
  - Needs: T045 with the memory, CPU and disk limits calibrated, T054, T095, T097; the owner's yes to saving and, separately, to trials (open question
    3). Do: quickstart.md, part 3.
  - Document: `docs/scorecard/<date>-trials.md`. Test: `Trial.first_done` became true after one edited conversation of ten turns without a refusal;
    only then did a second conversation get a feature.
  - Done when: each feature that was tried has a count with its possible error, or was stopped with a reason, and the figures were read back in
    `cheaper scorecard` on the owner's computer. If the provider refuses the first conversation: trials end, the owner is told, and the document says
    what follows for logins of that kind.
- [ ] T083 Decisions from real use: `docs/scorecard/<date>-scorecard.md`
  - Needs: T054, T098 and the verdict policy's sample sizes. Do: run `build.py` again. The paired run that shows whether one feature lowers the whole
    bill costs money, so it is not a task: it needs its own go-ahead and stays inside the $5 for all runs together (open question 4, limit of 2026-12-24). Until then `ScorecardRow.bill` says `not_known_yet`, never "no effect".
  - Test: `scripts/scorecard/tests/test_build.py` over the written files.
  - Done when: each "hold" has moved or has a new reason and date, or says that its time does not run and why; every feature that was tried rests on
    step 2 or 3 or is a removal candidate; and the owner has the list of features that may be kept.
- [ ] T099 Accepted "keeps" reach the profiles (FR-073): `cli/assets/gateway/tests/fixtures/layer_class_facts.json`,
  `cli/assets/gateway/app/layer_class.py`, `cli/assets/gateway/tests/golden/profile_on_sets.json`, `docs/scorecard/accepted.json`
  - Needs: T083, T096; the owner's approval by name. Lane R. Do: `accept_keep.py` for each, one commit each, through review. A feature without a facts
    row gets one first. Then a local build with `up.mjs`.
  - Test: `cli/assets/gateway/tests/test_profiles.py`, `test_profile_transitions.py`, and the check of the local build. Document:
    `docs/scorecard/accepting.md`.
  - Done when: on that build each accepted feature is on in each profile it is allowed in, for a new conversation; or the scorecard says that no
    feature passed.
- [ ] T100 **Second finish line: judged on real use**: a section in `docs/scorecard/<date>-closing.md`
  - Needs: T083, T099. Test: each point of "Judged on real use" in the spec's definition of done.
  - Done when: each point has its proof or is listed as not done with the reason. One of them is that the view showed resources beside money during a
    real day with many chats at once. The owner confirms that in words; the figures stay with them.

---

## Dependencies

```text
At once (T088, T089)                             need nothing
Setup (T001 to T007, T090)
   ├─► US5 local build (T020 to T026)           needs only T001 and T007
   └─► Foundation (T008 to T019, T091, T092)
          ├─► US5, website identity (T025)
          ├─► US1 routing (T027 to T036, T086, T087)
          │      └─► US2 machine (T037 to T046, T093)
          │             └─► US3 view (T060 to T063)
          ├─► US4 scorecard (T047 to T059, T094 to T096)   its full run needs the soak of US2
          │      └─► US8 removal (T077 to T081), needs the owner
          ├─► US6 clean-up (T065 to T072)       needs T028
          └─► US7 profile (T073 to T076)        needs T001, T042, T056
First real conversation (T082) ─► built (T085)
   ─► observe on daily work (T097) ─► trials (T098) ─► decisions (T083) ─► profiles (T099) ─► judged on real use (T100)
      each arrow of the second line needs the owner
```

Lane order, one task at a time in each:

| Lane | Order |
|---|---|
| A | T017, T092, T018, T033, T034, T042, T073 (patch A7) |
| B | T019, T041, T095, T081 |
| C | T028, T029, T043, T046, T068 |
| D | T001, T058, T062, T074 |
| E | T035, T065, T070, T071 |
| F | T088, T089, T032, T067 |
| G | T056, T073, T077 |
| H | T002, T084 |
| I | T040 |
| J | T014, T016, T091, T031, T095 |
| K | T024, T086, T063, T075 |
| P | T090 |
| R | T099 |
| W | T025, T076 |

T095 is in two lanes, B and J. It starts when both are free.

## Parallel examples

- **At the start**: T088 first, alone in lane F. Beside it, by other implementers: T003, T004, T005, T006, T008, T010, T048 and T090. None of them
  shares a file with another. T001 is the coordinator's, T002 is lane H's. T089 follows T088, T014 follows T003.
- **US5**: T020 and T021 together, and T024 in the desktop repository.
- **US1**: T027, T087 and T030 together, while lane A applies T033 and T034.
- **US2**: T037, T038 and T039 together. T093 can be written while T044 runs.
- **US4**: T047, T051, T052 and T094 together, then T049 and T050 together.
- **After T060**: T061, while lane D does T062.

## Order of delivery

1. **At once**: T088. Every chat starts fewer processes. T089 shows how much of the owner's work routing can reach, before the rest is built.
2. **First useful result**: Setup, Foundation, US5, US1. Claude goes through Cheaper in observe mode, safely, on a build that is known.
3. **Then the owner's veto**: US2 with the full-load run, and US3. From here the cost is visible and limited.
4. **Then the decisions**: US4, and the first removal list.
5. **Then** US6, US7, US8. *Built.*
6. **Then** observing, trials and "keeps", each after the owner's yes. *Judged on real use.*

Stop after any checkpoint: each leaves a working product, and `CHEAPER_FRONT_DOOR=0`, `CHEAPER_SHADOW_INLINE=1` and `cheaper disconnect` lead back.

## Which task meets which requirement

| Requirement | Tasks | Requirement | Tasks |
|---|---|---|---|
| FR-001 | T030, T031 | FR-035 | T060, T061 |
| FR-002 | T031 | FR-036 | T048, T053, T054 |
| FR-003 | T031 | FR-037 | T049, T050, T051, T053, T055, T057, T058 |
| FR-004 | T014, T028, T029, T086 | FR-038 | T051, T056 |
| FR-005 | T027, T087, T036 | FR-039 | T051, T053 |
| FR-006 | T014, T027, T036, T091, T092 | FR-040 | T048, T053 |
| FR-007 | T027, T028, T030, T032, T036 | FR-041 | T047, T053 |
| FR-008 | T028, T031, T035, T086 | FR-042 | T051, T053, T059 |
| FR-009 | T029, T030, T031 | FR-043 | T051, T053, T083 |
| FR-010 | T031, T032, T037, T060, T062, T089 | FR-044 | T048, T051 |
| FR-011 | T027, T033 | FR-045 | T051, T053 |
| FR-012 | T016, T034, T060, T061, T062, T097 | FR-046 | T009 |
| FR-013 | T006, T027 | FR-047 | T040, T051 |
| FR-014 | T015, T016, T019, T043, T050, T095 | FR-048 | T004 |
| FR-015 | T016 | FR-049 | T065, T066, T070 |
| FR-016 | T016, T017 | FR-050 | T066 |
| FR-017 | T014, T016, T060 | FR-051 | T065, T067, T069 |
| FR-018 | T052, T053 | FR-052 | T065 |
| FR-019 | T003, T012, T045, T093 | FR-053 | T005, T014, T039, T068 |
| FR-020 | T010, T032, T037, T042 | FR-054 | T032 |
| FR-021 | T039, T041 | FR-055 | T070 |
| FR-022 | T014, T019, T027, T091 | FR-056 | T071 |
| FR-023 | T038, T041, T042, T043 | FR-057 | T073, T074, T075, T076 |
| FR-024 | T038 | FR-058 | T073 |
| FR-025 | T042, T043 | FR-059 | T073, T074, T075, T076 |
| FR-026 | T037, T038, T060, T061, T062 | FR-060 | T077 |
| FR-027 | T019 | FR-061 | T077, T079, T080, T081 |
| FR-028 | T037 | FR-062 | T078 |
| FR-029 | T012, T046 | FR-063 | T021, T022, T023 |
| FR-030 | T060, T061, T062, T063 | FR-064 | T021 |
| FR-031 | T032, T060, T062, T090 | FR-065 | T007, T017, T024, T025, T058 |
| FR-032 | T060 | FR-066 | T020, T023, T026 |
| FR-033 | T060 | FR-067 | T022, T024 |
| FR-034 | T037, T060, T090 | FR-068 | T008, T016, T033, T034, T050, T082 |
| FR-069 | T045, T091, T092, T093; T031 (save mode waits) | FR-072 | T094, T095, T098; T051, T053 (the step in each row) |
| FR-070 | T088; T032 (reports), T060 (side cost) | FR-073 | T096, T099, T073 (names that did not fit) |
| FR-071 | T014, T018, T027, T033 | FR-074 | T053; T082, T083, T097, T098 (what they write) |

| Outcome | Proven by | Outcome | Proven by |
|---|---|---|---|
| SC-001 | T036 | SC-007 | T061, T062 |
| SC-002 | T031, T089, T097 | SC-008 | T072 |
| SC-003 | T011, T018, T041, T044, T093 | SC-009 | T020, T026 |
| SC-004 | T044, T093 | SC-010 | T071 |
| SC-005 | T036, T050, T082, T098 | SC-011 | T060, T094, T098 |
| SC-006 | T054, T081 | SC-012 | T093 |

T001 (branches), T002 (commands), T013 (reach of the two features that are on), T084 (README), T085 and T100 (closing) serve the whole and meet no
single requirement.

The tests that the spec's second acceptance table asks for: `test_full_load.py` T093; `thrift_hooks.test.js` T088 and T032; `test_transparency.py`
T033 and `front_door.test.js` T027; `test_trials.py` T094 and T095; the profile tests T096 and T099; `test_build.py` T053.
