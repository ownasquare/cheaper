# Tasks: judge every saving feature, keep the machine fast, work whenever Claude is used

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/),
[quickstart.md](quickstart.md)

**Format**: `- [ ] T001 [P] [US1] description with file path`. **[P]** means it can run beside the other tasks of its phase once its *Needs* are
done, because no other open task edits its files. **Lane** letters are the shared files in plan.md, "Who edits which shared file". T086 and T087
were added last, so their numbers are out of order.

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
| **Definition of done** | spec.md, "Definition of done", checked by T085 |

## Who builds a task

One `spec-implementer` agent (Sonnet, medium effort) per task, unless this table says otherwise. A finished test that only has to be run goes to
`test-runner`; a failure comes back to the implementer.

| Tasks | Who |
|---|---|
| T014, T016, T019, T027, T028, T030, T034, T039, T041, T043, T051 | The same agent at high effort: timing, two processes at once, or the safety of a conversation |
| T001 | The coordinator |
| T017, T018, T033, T034, T042, and the patch in T073 | Written by the implementer, applied to `app.py` by the decide-path owner |
| T024, T063, T075, T086 | The thread that owns `cheaper-desktop` |
| T025, T064, T076 | The thread that owns `cheaper-web` |
| The hand check in T054; T059 | `spec-author`, because later work is built from it |
| T080, T081, T082 | Need the owner's answer first |

## Rules for every implementer

1. Read this task, the contract it names, the entity in data-model.md and the alignment board, and add your row to the board as it asks.
2. Work in your own sparse checkout, cut from the newest `origin/dev`. After your first push, merge; never rebase or force-push.
3. Write the test first and see it fail for the right reason. Then the source. Then the document. All three go in one commit.
4. Run only the tests your change can reach, through the shared heavy-run tool. Gateway pytest: `--local --reason "<why>"`. Read the
   summary: more than zero tests, your file named.
5. Edit only the files your task lists. If you need a line in a shared file, send the lane's owner a patch.
6. Never open a session transcript. Never use the real Cheaper folder or Claude settings; use the sandbox. Never print a credential.
7. Write no personal path, account or machine name into the repository. It is public.
8. Report: commit, tests run with counts, what you did not check. A patch handed over is "handed over", not "done".
9. `<date>` in a file name is the day you write it, as year-month-day. Where a task says *First step*, write the answer into its document
   before you write code.

---

## Phase 1: Setup

**Purpose**: land what is already made, and lay down the shared lists so later tasks do not meet in one file.

- [ ] T001 Land the in-flight branches on `origin/dev`: `wt/port-auth`, `wt/fix-anchors` and `wt/replay-features`
  - Files: theirs only, among them `cli/assets/gateway/app/dashboard.html`, `cli/test/profile_dashboard.test.js` and
    `docs/feature-toggles/2026-12-22-savings-profiles.md`; and `specs/001-recovery-ports/tasks.md`. Owner: the coordinator. Lane D for the
    dashboard.
  - Do: check each branch first; it may have moved. The profile switch is committed (`e969f59f` on 2026-12-22). Leave out
    `scripts/replay_features.py`: it reads transcripts and is not evidence (research.md section 8).
  - Test: each branch's own tests. Document: each branch's own.
  - Done when: each commit is an ancestor of the remote `dev`, and T2 to T6 in `specs/001-recovery-ports/tasks.md` are ticked or closed with
    a reason.
- [ ] T002 Register all new commands once in `cli/bin/cheaper.js`
  - Files: `cli/bin/cheaper.js`, `README.md`, `cli/test/cli_help.test.js`; first versions of `cli/src/connect.js`, `cli/src/resources.js`,
    `cli/src/scorecard.js`, `cli/src/build_info.js`. Lane H.
  - Do: final help text and README rows, from the contracts, for `connect`, `disconnect`, `resources`, `scorecard`, `version --json`,
    `gateway serve --service`, `profile on` and `profile off`. Load a module only when its command is called. A first version prints "Not
    available in this build yet." and exits 2; `version --json` prints the version number alone. `profile on` and `profile off` answer with
    the usage text until T073.
  - Test: `cli/test/cli_help.test.js`. Document: the README rows.
  - Done when: help and README name them all, and no later task but T084 needs these three files.
- [ ] T003 [P] Limits file and its two readers: `cli/assets/gateway/app/limits.json`, `cli/assets/gateway/app/limits.py`, `cli/src/limits.js`
  - Contract: machine.md "Limits". Fields: `Limit.id`, `Limit.warn`, `Limit.hard`, `Limit.source`, `Limit.status`.
  - Test: `cli/assets/gateway/tests/test_limits.py`, `cli/test/limits.test.js`, both over the same broken files. Document:
    `docs/machine-cost/limits.md`.
  - Done when: every row of the spec's limit table is there with the same figures and status, and `proposed` never acts in either reader.
- [ ] T004 [P] Store list and reader: `cli/assets/gateway/app/stores.json`, `cli/src/stores.js`
  - Contract: machine.md "Registries". Fields: `Store.path`, `Store.counts_as`, `Store.temporary`, `Store.limit`, `Store.clean`,
    `Store.uninstall`.
  - Do: find stores by reading the code and by running the CLI, hooks and gateway in a sandbox and listing what appears. Start from
    research.md section 6. List the files that later tasks will write too: `connect.json`, `run/runtime.json`, `run/resources.json`,
    `run/hooks.json`, `run/processes/*`, `run/connect.lock`, `plans.db*`, `resources.db*`.
  - Test: `cli/test/stores.test.js`, `cli/assets/gateway/tests/test_stores_listed.py`, each with a planted extra file that must fail.
    Document: `docs/storage/stores.md`.
  - Done when: no file in the sandbox is unlisted, and every temporary store has a limit.
- [ ] T005 [P] Process records and reaper: `cli/src/processes.js`
  - Contract: machine.md "Registries". Fields: `ProcessRecord.started`, `ProcessRecord.role`, `ProcessRecord.max_life_s`.
  - Test: `cli/test/processes.test.js`: orphan ended; reused pid untouched; unknown process untouched; `room()` with too many. Document:
    `docs/machine-cost/processes.md`.
  - Done when: the tests pass on macOS and Linux and no code path reads another program's arguments.
- [ ] T006 [P] Runtime state file: `cli/src/runtime_state.js`
  - Fields: `RuntimeState.engine.state`, `RuntimeState.engine_old`, `RuntimeState.level`, `RuntimeState.counts`, `RuntimeState.upstreams`,
    `RuntimeState.provider_ok`, `RuntimeState.last_error`.
  - Test: `cli/test/runtime_state.test.js`: a half-written file is never seen; stale after 30 seconds; an address query is never stored.
    Document: `docs/routing/runtime-state.md`.
  - Done when: the reader gives a clear answer for missing, broken and stale files.
- [ ] T007 [P] Build identity: `cli/src/build_info.js`
  - Needs: T002. Contract: profile-and-build.md "Identity".
  - Test: `cli/test/build_info.test.js`: a one-byte change in a packaged file changes `content`; a change outside the package does not.
    Document: `docs/local-build/identity.md`.
  - Done when: `cheaper version --json` prints version, commit and content, and `content` equals the gateway's `code_sha` for the same files.

---

## Phase 2: Foundation (blocks the stories, except most of US5)

**Purpose**: honest instruments, the seams in the engine, and the first measurements. No fix for the 1.2 seconds before T011 has explained it.

- [ ] T008 [P] Strict stand-in provider: `scripts/scorecard/strict_provider.py`
  - Contract: scorecard.md "Strict stand-in provider", all seven points. Reuse `scripts/baseline/fake_provider.py` by import; do not edit it.
  - Test: `scripts/scorecard/tests/test_strict_provider.py`: the three self-tests of the contract, and one difference in each thing that must
    arrive as sent. Document: `docs/scorecard/lab-provider.md`.
  - Done when: a changed earlier part is refused with the real wording and an unchanged one passes 40 turns.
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
    everything in shadow. Each hook, 50 times: time and memory.
  - Test: `scripts/scorecard/tests/test_machine_baseline.py` with a planted 50 MB holder. Document: `docs/machine-cost/<date>-baseline.md`.
  - Done when: the document has the figures with machine type, commit and spread over three runs. This is the "before" for every later claim.
- [ ] T013 [P] Can the two switched-on features act on Claude Code? `scripts/scorecard/reach_probe.py`
  - Needs: T008, T009. Do: run `hoist` and `delta` on every shape and count each reason for not acting, once as today and once with the session id
    passed.
  - Test: `scripts/scorecard/tests/test_reach_probe.py`: a planted feature that never acts gives a full count of its one reason. Document:
    `docs/scorecard/<date>-hoist-delta-reach.md`.
  - Done when: the document confirms or corrects research.md section 4 with the counts.
- [ ] T014 [P] Request scope: `cli/assets/gateway/app/request_scope.py`
  - Needs: T003. Contract: request-scope.md "`request_scope.py`", every row and rule.
  - Test: `cli/assets/gateway/tests/test_request_scope.py`: clock from the last body byte to the first provider call; a side call counts as
    waiting and is given up in time; one claim; 409; claims port gone; tail runs once after the answer starts; refusal seen in a streamed 400;
    web socket untouched; the process ends when its parent is killed. Document: `docs/routing/request-scope.md`.
  - Done when: all pass with a small test app, without editing `app.py`.
- [ ] T015 [P] Where each feature edits: `scripts/scorecard/edit_zones.py`, `cli/assets/gateway/app/edit_zones.json`
  - Needs: T009. Fields: `EditZone.zones`, `EditZone.stateful`, `EditZone.module_sha`.
  - Test: `scripts/scorecard/tests/test_edit_zones.py` with one planted feature per zone and one that remembers. Document:
    `docs/scorecard/edit-zones.md`.
  - Done when: every wired feature has a row or is listed as "never edited anything in the lab".
- [ ] T016 Conversation plan and mode: `cli/assets/gateway/app/conversation_plan.py`, `cli/assets/gateway/app/route_mode.py`
  - Needs: T014. Contract: request-scope.md "`conversation_plan.py`" and "`route_mode.py`". Fields: every field of `ConversationPlan`, and
    `Connection.claude.mode`.
  - Test: `cli/assets/gateway/tests/test_conversation_plan.py`: every row of the `mode_for` table and every plan case under "Must be tested", with
    a made-up `edit_zones.json`; limits of 20,000 rows and 7 days. Document: `docs/routing/conversation-plan.md`.
  - Done when: all pass, and a request that only checks a permission gets an observe-mode plan in save mode too.
- [ ] T017 Patches A1 and A2 for `cli/assets/gateway/app/app.py`, with empty `cli/assets/gateway/app/resources_api.py` and
  `cli/assets/gateway/app/scorecard_api.py`
  - Needs: T013, T014, T016. Lane A: written here, applied by the decide-path owner. Contract: request-scope.md "Patches for lane A".
  - Test: `cli/assets/gateway/tests/test_app_seams.py`: features get a session from Claude Code's headers; two agents differ; the raw id is in no
    table; reports keep the session value they have today; the plan exists before the first feature runs, for `layers.py` and
    `more_layers.py`; `code_sha` is in the features answer. Run also `test_app.py`, `test_hoist.py`, `test_delta_context.py`,
    `test_attribution_capture.py`, `test_admin_cors_security.py`, `test_features_api.py`. Document: `docs/routing/app-seams.md`.
  - Done when: applied on `dev` by its owner, and T013 was run again with the result added to its document.
- [ ] T018 Patch A3: remember a failed model discovery and refresh it off the request path, in `cli/assets/gateway/app/app.py`
  - Needs: T011, T017. Lane A. Start from `docs/reliability/2026-12-21-g35-model-discovery-negative-cache.patch`.
  - Test: `cli/assets/gateway/tests/test_model_discovery.py`: a provider that fails discovery adds no waiting to the second request, and none over
    50 ms to the first. Document: section in `docs/reliability/2026-12-21-reliability-and-storage-hardening.md`.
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
  - Needs: T001. Fields: `FinishedWork.commit`, `FinishedWork.proof`. Sources: `docs/alignment/2026-12-22-recovery-ledger.md`, the alignment
    board, and the desktop and website `docs/`.
  - Test: `scripts/local-build/test/finished_work.test.mjs`: every item complete; every commit an ancestor of its repository's `dev`.
    Document: `docs/local-build/finished-work.md`.
  - Done when: each thread in the ledger has an item, or a line in the document that says why it cannot be shown.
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
- [ ] T023 [US5] Check script: `scripts/local-build/check.mjs`
  - Needs: T020, T022. Contract: profile-and-build.md "Check".
  - Test: `scripts/local-build/test/check.test.mjs`: one missing item, one wrong identity. Document: section in `docs/local-build/README.md`.
  - Done when: the report names the missing item, its thread and its commit, and the exit code is 1.
- [ ] T026 [US5] First real run, recorded in `docs/local-build/<date>-first-run.md`
  - Needs: T020 to T024. Do: run quickstart.md US5. Look at each picture. The website shows its identity from T025 on and the dashboard from T058
    on; until then the report says "not shown yet" for them.
  - Test: the check script itself, once on the build and once with one item's proof removed.
  - Done when: every item is "there", or each missing one has a cause (never merged, merged and lost, built from an old folder, proof wrong) and
    a follow-up task for its thread.
- [ ] T025 [P] [US5] Identity on the website admin page: `cheaper-web` `web/admin.html`, `web/js/admin-features.js`
  - Needs: T007, T017. Lane W. Test: `tests/unit/admin-features.test.mjs` there. Document: its `docs/admin/`. No deploy.
  - Done when: the page shows the gateway's `code_sha` from the features answer after connecting, and T023's check passes with it.

**Checkpoint**: what is built is known. Every later story is shown on this build.

---

## Phase 4: User Story 1 - Claude always works, with Cheaper or without it (P1)

**Goal**: automatic routing with a tested way round, in observe mode.

**Independent test**: quickstart.md, US1.

- [ ] T027 [P] [US1] Front door: `cli/src/front_door.js`
  - Needs: T003, T006. Contract: front-door.md "What happens to each request", "Take-back", "Bytes and headers".
  - Test: `cli/test/front_door.test.js` with a made-up keeper and engine and a counting provider: every case under *Take-back*, *Time* and
    *Bytes*, a stop during a stream, and no header value or body text in the log.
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
  - Test: `cli/test/link.test.js`: every case under "Must be tested" that concerns the file and the check, including a deleted installation.
    Document: `docs/routing/connect.md`.
  - Done when: a dead port is undone in under 2 seconds and a live one costs under 100 ms.
- [ ] T028 [US1] One arrangement for every way to start: `cli/src/gateway.js`
  - Needs: T005, T006, T017, T018, T027, T030, T087. Lane C. Contract: front-door.md "Ways to start, stop and restart". `restart` stops and starts
    until T043.
  - Test: `cli/test/gateway.test.js`, `cli/test/doctor.test.js`: every case under *Life* but the replacement, a take-over by the service manager, and
    `CHEAPER_FRONT_DOOR=0`. Document: section in `docs/routing/front-door.md`.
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
- [ ] T031 [US1] Connect, disconnect, status: `cli/src/connect.js`, `cli/src/install.js`
  - Needs: T002, T028, T029, T030. Contract: connect.md, all but "Address check in the hooks".
  - Test: `cli/test/connect.test.js`, `cli/test/install.test.js`: each refusal leaves the file byte-equal, no start-up entry and no new process;
    second run; dry run; status table; install without a terminal connects nothing. Document: `docs/routing/connect.md`.
  - Done when: all pass, and a check with the installed `claude`, a sandbox `CLAUDE_CONFIG_DIR` and T008 shows that a running session follows a
    changed address.
- [ ] T032 [US1] Hooks call the check and report themselves: `cli/assets/plugin/hooks/thrift.js`, `cli/assets/plugin/hooks/hooks.json`,
  `cli/assets/plugin/hooks/inject-tagline-cmd.js`, `cli/assets/plugin/hooks/stop-tagline.js`
  - Needs: T012, T030. Lane F. Fields: `HookTiming.hooks`, `HookTiming.route.through`, `Limit.id` `hook_p95_ms` and `hook_one_ms`.
  - Test: `cli/test/thrift_hooks.test.js`, `cli/test/inject_tagline.test.js`: no extra process; child ended at its limit; timing written; the
    state folder's path written once; address never written; the savings line left out for 24 hours when the limit acts. Document:
    `docs/routing/hooks.md`.
  - Done when: hook time per event is recorded, no hook outlives its limit (FR-054), and the limit of 8 and 12 seconds is lowered only as far as
    T012's figures allow.
- [ ] T033 [US1] Patch A4: pass everything on unchanged, in `cli/assets/gateway/app/app.py`
  - Needs: T017. Lane A.
  - Test: `cli/assets/gateway/tests/test_transparency.py`: address query, `HEAD /api/hello`, error bodies, rate-limit headers, `ping`, unknown fields,
    `safeguards` and `safeguard_results`, tool-use ids, a provider that hangs up. Document: `docs/routing/pass-through.md`.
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
    Claude Code does. Once in observe mode and once in save mode with one byte-changing feature.
  - Test: the file itself. Document: `docs/routing/<date>-fail-safe-proof.md`.
  - Done when: SC-001 holds in observe mode, with the 1.1 seconds measured on the requests that were not claimed; in save mode each conversation
    that went round the engine has at most one refused request; Cheaper itself sent no request twice; and removing the claim makes the test fail.

**Checkpoint**: smallest useful result. Claude goes through Cheaper safely, nothing is changed, evidence collects.

---

## Phase 5: User Story 2 - Cheaper never slows my machine down (P1)

**Goal**: measured limits, shadow work off the path, back-off.

**Independent test**: quickstart.md, US2.

- [ ] T037 [P] [US2] Recorder: `cli/assets/gateway/app/resources.py`
  - Needs: T003, T004, T006, T010, T014. Contract: machine.md "Recorder". Fields: `ResourceSample.memory_mb`, `ResourceSample.level`, every field of
    `Hour`.
  - Test: `cli/assets/gateway/tests/test_resources.py`: sleep gap, clock moved back, null for unreadable, 48-hour and 400-day limits, 5 MB cap, two
    engines at once. Document: `docs/machine-cost/recorder.md`.
  - Done when: its own cost over one hour is under its limit.
- [ ] T038 [P] [US2] Back-off controller: `cli/assets/gateway/app/backoff.py`
  - Needs: T003. Contract: machine.md "Back-off".
  - Test: `cli/assets/gateway/tests/test_backoff.py`: a table of made-up minutes for each limit and direction, no flapping, a longer wait after a
    quick return, pressure, hold by the user across a restart, level 3 without traffic comes down, `proposed` never acts. Document:
    `docs/machine-cost/back-off.md`.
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
  - Done when: applied on `dev`; `/healthz` carries `machine.level`, `machine.recycle` and `openai_upstream`; no classifier call at level 1.
- [ ] T043 [US2] Replace an engine without a gap, and straight through at level 3: `cli/src/engine_keeper.js`, `cli/src/gateway.js`
  - Needs: T028, T042. Lane C. Contract: front-door.md "Replacing the engine"; `gateway restart`.
  - Test: `cli/test/engine_keeper.test.js`, `cli/test/gateway.test.js`: a stream survives; no request goes straight; a second engine that never
    comes up leaves the first; changed engine files lead to one replacement, half-copied ones to none; at most one in 10 minutes for memory. The
    test's own limits file marks the memory limit `calibrated`. Document: section in `docs/routing/engine-keeper.md`.
  - Done when: a planted leak leads to one replacement and every request is answered through an engine.
- [ ] T044 [US2] Soak: `scripts/scorecard/soak.py`
  - Needs: T032, T041, T043. Contract: scorecard.md "Instruments".
  - Test: `scripts/scorecard/tests/test_soak.py`: planted leak, litter and orphan are each reported. Document: `docs/machine-cost/<date>-soak.md`.
  - Done when: 2,000 requests and 200 runs of each hook are recorded with memory, CPU, disk and processes at the start, middle and end.
- [ ] T045 [US2] Calibrate the limits: `cli/assets/gateway/app/limits.json`
  - Needs: T012, T044. Rule: machine.md "Limits". Field: `Limit.status`. The 20 ms of SC-003 are settled here too. Test:
    `cli/assets/gateway/tests/test_limits.py`, `cli/test/limits.test.js`. Document: `docs/machine-cost/<date>-calibration.md`, two machines.
  - Done when: each `proposed` figure is `calibrated` with its measurement, or stays `proposed` with the reason. A figure looser than the spec's
    goes to the owner.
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
  - Done when: all thirteen exist and the sandbox gateway starts with them.
- [ ] T048 [P] [US4] Facts from the code alone: `scripts/scorecard/static_facts.py`
  - Contract: scorecard.md "Instruments".
  - Test: `scripts/scorecard/tests/test_static_facts.py`. Document: `docs/scorecard/<date>-static-facts.md`.
  - Done when: every feature has kind, family, wired or not, stand-down reasons and dimension 11, and the 19 unwired ones and the ten that stand down
    on thinking blocks are listed.
- [ ] T049 [US4] Bench, one process per feature: `scripts/scorecard/feature_bench.py`
  - Needs: T010, T047. Fields: `LabResult.instrument_ok`, `LabResult.features`.
  - Test: `scripts/scorecard/tests/test_feature_bench.py`: slow, busy, leak, litter, orphan and sticky are each caught; `planted_ok` passes. Document:
    `docs/scorecard/bench.md`.
  - Done when: dimensions 4 to 9 come out for the planted set on two runs with the same results.
- [ ] T050 [US4] Conformance through the whole gateway: `scripts/scorecard/conformance.py`
  - Needs: T008, T009, T015, T017, T019, T047. Contract: scorecard.md "Instruments" and "Strict stand-in provider", point 7.
  - Test: `scripts/scorecard/tests/test_conformance.py`: the planted conversation faults, the two reach cases and the one that throws. Document:
    `docs/scorecard/conformance.md`.
  - Done when: dimensions 1, 2 and 10 come out for the planted set, for all seven situations and all nine shapes.
- [ ] T051 [P] [US4] Decision function: `cli/assets/gateway/app/scorecard.py`
  - Needs: T003. Contract: scorecard.md "Decision". Fields: every field of `ScorecardRow`.
  - Test: `cli/assets/gateway/tests/test_scorecard.py`: nine rules, every pair that can meet, lab-only never "keep", `proposed` never fails a
    row, a hold that has ended, a second failure after a repair, the waiting budget, policy file unchanged. Document:
    `docs/scorecard/decision-rule.md`.
  - Done when: `decide` and `fit_budget` are pure, and all cases pass.
- [ ] T052 [P] [US4] What a model change costs inside a conversation: `scripts/scorecard/router_cost.py`
  - Needs: T008, T009. Contract: scorecard.md "The router's row".
  - Test: `scripts/scorecard/tests/test_router_cost.py` with hand-worked cases. Document: `docs/scorecard/<date>-router-cost.md`.
  - Done when: the document gives the prompt length at which a cheaper model costs more, marked `estimated`, and it is handed to the decide-path
    owner. No router change here.
- [ ] T053 [US4] Join, publish: `scripts/scorecard/build.py`
  - Needs: T048 to T052. Contract: scorecard.md "Output". Fields: `ScorecardRow.stale`, `ScorecardRow.first_decided_at`, `ScorecardRow.repair`,
    `LabResult.machine`.
  - Test: `scripts/scorecard/tests/test_build.py`: refuses a void run; row count equals the registry plus three; a second build keeps the first
    date and notices a repair. Document: `docs/scorecard/publishing.md`.
  - Done when: it writes the table, the lists and `scorecard_data.json` for the planted set.
- [ ] T054 [US4] First full run: `docs/scorecard/<date>-scorecard.md`, `cli/assets/gateway/app/scorecard_data.json`,
  `cli/assets/gateway/app/edit_zones.json`
  - Needs: T044, T053. Do: bench, conformance, soak for all features, on a machine with nothing else running. Read ten rows by hand against the
    code, chosen across all decisions.
  - Test: `scripts/scorecard/tests/test_build.py` over the written files.
  - Done when: `instrument_ok` is true, every feature has a decision, none is "keep", and errors found by hand are fixed in the lab and the run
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
  - Needs: T054. Do: for each "fix", one new task here with the failing dimension, module, its test and the same lab run as proof. One task per
    family. Removal candidates go to T080.
  - Test: the families with a "fix" row in `scorecard_data.json` and the families named by the new tasks are the same list.
  - Done when: each "fix" row has a task, and the tasks are reviewed by the stronger model before anyone builds them.

**Checkpoint**: each feature has a reasoned decision. Nothing is kept or removed yet.

---

## Phase 7: User Story 3 - See what it costs and what it saves, side by side (P1)

**Goal**: one view, one sentence.

**Independent test**: quickstart.md, US3.

- [ ] T060 [US3] Resources routes and the sentence: `cli/assets/gateway/app/resources_api.py`, `cli/assets/gateway/app/resources.py`,
  `cli/assets/gateway/app/admin_cors.py`
  - Needs: T017, T032, T037, T038. Contract: machine.md "API". Names: data-model.md "Money". Routes: `GET /api/v1/resources`,
    `PUT /api/v1/resources/level`.
  - Test: `cli/assets/gateway/tests/test_resources_api.py`, `test_admin_cors.py`, `test_admin_cors_security.py`: six rules, two rules that match
    at once, three money kinds never added, missing is null, partly covered period, the file for a stopped engine, a web page may read and may
    not change the level. Document: `docs/machine-cost/resources-and-money.md`.
  - Done when: money equals what the metrics summary and `net_report` give for the same period.
- [ ] T061 [P] [US3] Resources command: `cli/src/resources.js`
  - Needs: T002, T006, T060. Contract: machine.md "Command", `--level` included. Test: `cli/test/resources.test.js`: engine up, stopped, never
    started. Document: `docs/cli/resources.md`.
  - Done when: it never starts the engine and the sentence is the first line.
- [ ] T062 [US3] Machine and money on the dashboard: `cli/assets/gateway/app/dashboard.html`
  - Needs: T058, T060. Lane D.
  - Test: `cli/test/resources_dashboard.test.js`, `tests/e2e/resources.spec.js`: one made-up day per sentence, light, dark, phone and desktop
    sizes. Document: section in `docs/machine-cost/resources-and-money.md`.
  - Done when: the sentence, both columns, the level, the limits that are over and the share of today's sessions that went through Cheaper fit the
    first screen.
- [ ] T063 [P] [US3] The same in the desktop app: `cheaper-desktop` `main.js`, `preload.js`, `src/resources.js`, `renderer/features.js`,
  `renderer/index.html`
  - Needs: T060, T086. Lane K. Test: `scripts/test-features.js` there. Document: its `docs/features/`.
  - Done when: figures equal the route's, and level changes appear within one minute.
- [ ] T064 [P] [US3] The same on the website admin page: `cheaper-web` `web/js/admin-features.js`, `web/admin.html`
  - Needs: T025, T060. Lane W. Test: `tests/unit/admin-features.test.mjs` there. Document: its `docs/admin/`. No deploy.
  - Done when: figures equal the route's.

---

## Phase 8: User Story 6 - Cheaper cleans up after itself (P2)

**Goal**: bounded stores, no leftover processes, visible health.

**Independent test**: quickstart.md, US6.

- [ ] T065 [US6] Housekeeping by the list: `cli/src/maintenance.js`
  - Needs: T004, T028, T035. Lane E. Contract: machine.md "Housekeeping".
  - Test: `cli/test/maintenance.test.js`: each temporary store pruned at its limit; `history` never pruned; waits at level 1; no sealing while
    `room()` is false; 512 MB for sealing.
    Document: `docs/storage/housekeeping.md`.
  - Done when: it runs under `start`, `serve` and the start-up entry.
- [ ] T066 [P] [US6] Sealing within 512 MB: `cli/src/forget.js`
  - Test: `cli/test/compact.test.js`, `cli/test/segment_stream.test.js`, with made-up history of 450 MB. Document: `docs/storage/<date>-sealing.md`.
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
  - Done when: each store shows size and limit, each process age and parent, and a store over its limit is named.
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
  - Test: `cli/assets/gateway/tests/test_profiles_store.py`, `test_profile_transitions.py`, `test_profiles_api.py`,
    `cli/test/profile_cmd.test.js`: every row of the request table, restart, older store files. Document:
    `docs/feature-toggles/2026-12-22-savings-profiles.md`.
  - Done when: all pass, hand-set switches survive, and A7 is applied on `dev`.
- [ ] T074 [US7] Dashboard switch: `cli/assets/gateway/app/dashboard.html`
  - Needs: T062, T073. Lane D.
  - Test: `cli/test/profile_dashboard.test.js`: Speed, off, reload, on, Speed; failed save returns; keyboard; "nothing is switched on" text.
    Document: section in `docs/feature-toggles/2026-12-22-savings-profiles.md`.
  - Done when: checked in light, dark, phone and desktop sizes.
- [ ] T075 [P] [US7] Desktop switch: `cheaper-desktop` `main.js`, `preload.js`, `src/features.js`, `renderer/features.js`, `renderer/index.html`
  - Needs: T063, T073. Lane K. Test: `scripts/test-features.js` there. Document: its `docs/features/`.
  - Done when: same states and words as the dashboard.
- [ ] T076 [P] [US7] Website switch: `cheaper-web` `web/js/admin-features.js`
  - Needs: T064, T073. Lane W. Test: `tests/unit/admin-features.test.mjs` there. Document: its `docs/admin/`. No deploy.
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
  - Needs: T079. Do: only rules 1 and 2 and `observer`. Start with the features that are not wired, and name for each the document that planned to
    connect it.
  - Test: each feature in the list has one of those three rules in `scorecard_data.json`.
  - Done when: the owner's answer is recorded in the file, item by item.
- [ ] T081 [US8] Remove what was approved, one commit per family: `cli/assets/gateway/app/layer_catalog.py`, the named modules and tests
  - Needs: T041, T074, T078, T080 with an approval. Lane B. Do: scorecard.md "Removal" step 3.
  - Test: the family's neighbours, `test_features.py`, `test_layer_adoption.py`, `cli/test/profile_dashboard.test.js`, the class and profile
    goldens. Document: the marker, and the family's own document.
  - Done when: the feature list is shorter by exactly the approved names and T044's soak passes again.

---

## Phase 11: Real traffic and closing

- [ ] T082 Observe-mode run on real Claude Code, recorded in `docs/scorecard/<date>-first-real-run.md`
  - Needs: T036, T041, T061; the owner's agreement; not before 2026-12-27 without paid keys. Do: quickstart.md "Real Claude traffic", with auto mode
    on. Record counts only, no content.
  - Test: steps 3 to 5 of that section.
  - Done when: one session is counted as routed, nothing was refused, auto mode's server check stayed enabled, and the first evidence rows were read
    back.
- [ ] T083 First decisions from real traffic: `docs/scorecard/<date>-scorecard.md`
  - Needs: T054, T082 and the verdict policy's sample sizes. Do: run `build.py` again.
  - Test: `scripts/scorecard/tests/test_build.py` over the written files.
  - Done when: each "hold" has moved or has a new reason and date, and the owner has the list of features that may be kept.
- [ ] T084 [P] README section on what Cheaper costs and how it protects the machine: `README.md`
  - Needs: T002, T045, T061. Lane H. Test: `cli/test/cli_help.test.js`.
  - Done when: every figure in it links to a measurement and nothing unproven is claimed.
- [ ] T085 Run all of quickstart.md on one build and write `docs/scorecard/<date>-closing.md`
  - Needs: all stories.
  - Test: every numbered step of quickstart.md, with its result.
  - Done when: each requirement has its test and result, or is listed as not done, and the spec's "not verified" list is up to date. Then run
    `/speckit-converge`.

---

## Dependencies

```text
Setup (T001 to T007)
   ├─► US5 local build (T020 to T026)        needs only T001 and T007
   └─► Foundation (T008 to T019)
          ├─► US5, website identity (T025)
          ├─► US1 routing (T027 to T036, T086, T087)
          │      └─► US2 machine (T037 to T046)
          │             └─► US3 view (T060 to T064)
          ├─► US4 scorecard (T047 to T059)   its full run needs the soak of US2
          │      └─► US8 removal (T077 to T081), needs the owner
          ├─► US6 clean-up (T065 to T072)    needs T028
          └─► US7 profile (T073 to T076)     needs T001, T042, T056
Real traffic (T082, T083) needs US1, T041, T061 and the owner
```

Lane order, one task at a time in each:

| Lane | Order |
|---|---|
| A | T017, T018, T033, T034, T042, T073 (patch A7) |
| B | T019, T041, T081 |
| C | T028, T029, T043, T046, T068 |
| D | T001, T058, T062, T074 |
| E | T035, T065, T070, T071 |
| F | T032, T067 |
| G | T056, T073, T077 |
| H | T002, T084 |
| I | T040 |
| K | T024, T086, T063, T075 |
| W | T025, T064, T076 |

## Parallel examples

- **At the start**: T003, T004, T005 and T006 together, while T002 is done. T008, T010 and T048 need none of them and can start then too. T014
  follows T003.
- **US5**: T020 and T021 together, and T024 in the desktop repository.
- **US1**: T027, T087 and T030 together, while lane A applies T033 and T034.
- **US2**: T037, T038 and T039 together.
- **US4**: T047, T051 and T052 together, then T049 and T050 together.
- **After T060**: T061, T063 and T064 together, while lane D does T062.

## Order of delivery

1. **First useful result**: Setup, Foundation, US5, US1. Claude goes through Cheaper in observe mode, safely, on a build that is known.
2. **Then the owner's veto**: US2 and US3. From here the cost is visible and limited.
3. **Then the decisions**: US4, and the first removal list.
4. **Then** US6, US7, US8, and real traffic from 2026-12-27.

Stop after any checkpoint: each leaves a working product, and `CHEAPER_FRONT_DOOR=0`, `CHEAPER_SHADOW_INLINE=1` and `cheaper disconnect` lead back.

## Which task meets which requirement

| Requirement | Tasks | Requirement | Tasks |
|---|---|---|---|
| FR-001 | T030, T031 | FR-035 | T060, T061 |
| FR-002 | T031 | FR-036 | T048, T053, T054 |
| FR-003 | T031 | FR-037 | T049, T050, T051, T053, T055, T057, T058 |
| FR-004 | T028, T029, T086 | FR-038 | T051, T056 |
| FR-005 | T027, T087, T036 | FR-039 | T051, T053 |
| FR-006 | T014, T027, T036 | FR-040 | T048, T053 |
| FR-007 | T030, T032 | FR-041 | T047, T053 |
| FR-008 | T028, T031, T035, T086 | FR-042 | T051, T053, T059 |
| FR-009 | T029, T030, T031 | FR-043 | T051, T053, T083 |
| FR-010 | T031, T032, T060, T062 | FR-044 | T048, T051 |
| FR-011 | T027, T033 | FR-045 | T051, T053 |
| FR-012 | T016, T034 | FR-046 | T009 |
| FR-013 | T006, T027 | FR-047 | T040, T051 |
| FR-014 | T015, T016, T019, T043, T050 | FR-048 | T004 |
| FR-015 | T016 | FR-049 | T065 |
| FR-016 | T016, T017 | FR-050 | T066 |
| FR-017 | T014, T016, T060 | FR-051 | T065, T067, T069 |
| FR-018 | T052, T053 | FR-052 | T065 |
| FR-019 | T003, T012, T045 | FR-053 | T005, T014, T039, T068 |
| FR-020 | T010, T032, T037, T042 | FR-054 | T032 |
| FR-021 | T039, T041 | FR-055 | T070 |
| FR-022 | T019 | FR-056 | T071 |
| FR-023 | T038, T041, T042, T043 | FR-057 | T073, T074, T075, T076 |
| FR-024 | T038 | FR-058 | T073 |
| FR-025 | T042, T043 | FR-059 | T073, T074, T075, T076 |
| FR-026 | T037, T038, T060, T061, T062 | FR-060 | T077 |
| FR-027 | T019 | FR-061 | T077, T079, T080, T081 |
| FR-028 | T037 | FR-062 | T078 |
| FR-029 | T012, T046 | FR-063 | T021, T022 |
| FR-030 | T060, T061, T062, T063, T064 | FR-064 | T021 |
| FR-031 | T060 | FR-065 | T007, T017, T024, T025, T058 |
| FR-032 | T060 | FR-066 | T020, T023 |
| FR-033 | T060 | FR-067 | T022, T024 |
| FR-034 | T060 | FR-068 | T008, T016, T033, T034, T050, T082 |

| Outcome | Proven by | Outcome | Proven by |
|---|---|---|---|
| SC-001 | T036 | SC-007 | T061, T062 |
| SC-002 | T031, T082 | SC-008 | T072 |
| SC-003 | T011, T018, T041, T044 | SC-009 | T026 |
| SC-004 | T044 | SC-010 | T071 |
| SC-005 | T036, T050, T082 | SC-011 | T060 |
| SC-006 | T054, T081 | | |

T001 (branches), T002 (commands), T013 (reach of the two features that are on), T084 (README) and T085 (closing run) serve the whole and meet no
single requirement.
