# Tasks: judge every saving feature, keep the machine fast, work whenever Claude is used

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md)

**Format**: `- [ ] T001 [P] [US1] description with file path`. **[P]** means it can run beside the other tasks of its phase once its *Needs* are done,
because no other open task edits its files. **Lane** letters are the shared files in plan.md, "Who edits which shared file".

## Rules for every implementer

1. Read this task, the contract it names, the entity in data-model.md and the alignment board. Nothing else is needed.
2. Work in your own sparse checkout, cut from the newest `origin/dev`. After your first push, merge; never rebase or force-push.
3. Write the test first and see it fail for the right reason. Then the source. Then the document. All three go in one commit.
4. Run only the tests your change can reach, through the shared heavy-run tool. Gateway pytest: `--local --reason "<why>"`. Read the summary:
   more than zero tests, your file named.
5. Edit only the files your task lists. If you need a line in a shared file, send the lane's owner a patch.
6. Never open a session transcript. Never use the real Cheaper folder or Claude settings; use the sandbox. Never print a credential.
7. Write no personal path, account or machine name into the repository. It is public.
8. Report: commit, tests run with counts, what you did not check. A patch handed over is "handed over", not "done".

---

## Phase 1: Setup

**Purpose**: land what is already made, and lay down the shared lists so later tasks do not meet in one file.

- [ ] T001 Land the in-flight branches on `origin/dev`: `wt/port-auth`, `wt/fix-anchors`, and the profile switch from `wt/replay-features`
  - Files: theirs only: `cli/assets/gateway/app/dashboard.html`, `cli/test/profile_dashboard.test.js`,
    `docs/feature-toggles/2026-12-22-savings-profiles.md`, and the two branches' own files. Owner: the coordinator.
  - Do: check each branch's state first; it may have moved. Commit the switch in its own worktree. Do not land `scripts/replay_features.py`: it reads
    transcripts and is not evidence (research.md section 8).
  - Test: each branch's own tests, plus `cli/test/profile_dashboard.test.js`.
  - Done when: each commit is an ancestor of the remote `dev`, and T4 and T6 in `specs/001-recovery-ports/tasks.md` are ticked or closed with a reason.
- [ ] T002 Register all new commands once in `cli/bin/cheaper.js`
  - Files: `cli/bin/cheaper.js`, `README.md`, `cli/test/cli_help.test.js`; first versions of `cli/src/connect.js`, `cli/src/resources.js`, `cli/src/scorecard.js`.
  - Do: add `connect`, `disconnect`, `resources`, `scorecard`, `version --json`, `gateway serve --service`, `profile on` and `profile off` with
    final help text and README rows from the contracts. Each first version prints "Not available in this build yet." and exits 2.
  - Test: `cli/test/cli_help.test.js`. Done when: help and README name them all, and no later task needs these three files. Lane H.
- [ ] T003 [P] Limits file and its two readers: `cli/assets/gateway/app/limits.json`, `cli/assets/gateway/app/limits.py`, `cli/src/limits.js`
  - Contract: machine.md "Limits". Fields: data-model.md `Limit.id`, `Limit.warn`, `Limit.hard`, `Limit.source`, `Limit.status`.
  - Test: `cli/assets/gateway/tests/test_limits.py`, `cli/test/limits.test.js`, both over the same broken files. Document: `docs/machine-cost/limits.md`.
  - Done when: every row of the spec's limit table is there with the same figures and status, and `proposed` never acts in either reader.
- [ ] T004 [P] Store list and reader: `cli/assets/gateway/app/stores.json`, `cli/src/stores.js`
  - Contract: machine.md "Registries". Fields: data-model.md `Store.path`, `Store.counts_as`, `Store.temporary`, `Store.limit`, `Store.clean`, `Store.uninstall`.
  - Do: find stores by reading the code and by running the CLI, hooks and gateway in a sandbox and listing what appears. Research.md section 6 is the start.
  - Test: `cli/test/stores.test.js`, `cli/assets/gateway/tests/test_stores_listed.py`, each with a planted extra file that must fail. Document: `docs/storage/stores.md`.
  - Done when: no file in the sandbox is unlisted, and every temporary store has a limit.
- [ ] T005 [P] Process records and reaper: `cli/src/processes.js`
  - Contract: machine.md "Registries". Fields: data-model.md `ProcessRecord.started`, `ProcessRecord.role`, `ProcessRecord.max_life_s`.
  - Test: `cli/test/processes.test.js`: orphan ended; reused pid untouched; unknown process untouched. Document: `docs/machine-cost/processes.md`.
  - Done when: the tests pass on macOS and Linux and no code path reads another program's arguments.
- [ ] T006 [P] Runtime state file: `cli/src/runtime_state.js`
  - Fields: data-model.md `RuntimeState.engine.state`, `RuntimeState.level`, `RuntimeState.counts`, `RuntimeState.upstreams`, `RuntimeState.last_error`.
  - Test: `cli/test/runtime_state.test.js`: half-written file never seen; stale after 30 seconds; an address query is never stored.
  - Document: a section in `docs/routing/front-door.md`. Done when: the reader gives a clear answer for missing, broken and stale files.
- [ ] T007 [P] Build identity: `cli/src/build_info.js`
  - Contract: profile-and-build.md "Identity". Test: `cli/test/build_info.test.js`: a one-byte change in a packaged file changes `content`; a change outside the
    package does not. Document: `docs/local-build/identity.md`.
  - Done when: `cheaper version --json` prints version, commit and content, and `content` equals the gateway's `code_sha` for the same files.

---

## Phase 2: Foundation (blocks the stories)

**Purpose**: honest instruments, the seams in the engine, and the first measurements. No fix for the 1.2 seconds before T011 has explained it.

- [ ] T008 [P] Strict stand-in provider: `scripts/scorecard/strict_provider.py`
  - Contract: scorecard.md "Strict stand-in provider". Reuse `scripts/baseline/fake_provider.py` by import; do not edit it.
  - Test: `scripts/scorecard/tests/test_strict_provider.py` with the three self-tests in the contract. Document: `docs/scorecard/lab.md`.
  - Done when: a changed earlier part is refused with the real wording and an unchanged one passes 40 turns.
- [ ] T009 [P] Made-up conversations: `scripts/scorecard/workloads.py`
  - Contract: scorecard.md "Made-up conversations". Test: `scripts/scorecard/tests/test_workloads.py`: same seed, same bytes; each shape has the headers and
    parts listed; no text comes from outside the file. Document: section in `docs/scorecard/lab.md`.
  - Done when: all nine shapes run against T008 with no gateway between and none is refused.
- [ ] T010 [P] Process sampler: `cli/assets/gateway/app/proc_sample.py`
  - Contract: machine.md "Recorder". Test: `cli/assets/gateway/tests/test_proc_sample.py`: 100 MB allocated shows at least 90 MB more; one second of work shows at
    least 0.8 s; an unreadable process gives null. Document: section in `docs/machine-cost/recorder.md`.
  - Done when: it passes on macOS and Linux, starts no program, and the Windows path has a test with made-up system calls.
- [ ] T011 Explain the 1.2 seconds: `scripts/scorecard/stage_breakdown.py`
  - Needs: T008, T009. Do: sandbox gateway, everything allowed in shadow, 50 requests. Split each request into import, parse and write, model discovery, each
    feature, everything else. Run also with all off, and with discovery answered at once.
  - Test: `scripts/scorecard/tests/test_stage_breakdown.py`: a planted 300 ms wait appears in the right part.
  - Done when: `docs/machine-cost/<date>-stage-breakdown.md` accounts for at least 90% of the time, for the first and later requests separately, and says which of
    research.md section 6's four explanations hold.
- [ ] T012 First machine baseline: `scripts/scorecard/machine_baseline.py`
  - Needs: T008, T009, T010. Do: memory and CPU of today's gateway, idle for 10 minutes and under 500 requests, for all off, default, and everything in shadow.
  - Test: `scripts/scorecard/tests/test_machine_baseline.py` with a planted 50 MB holder.
  - Done when: `docs/machine-cost/<date>-baseline.md` has the figures with machine type, commit and spread over three runs. This is the "before" for every later claim.
- [ ] T013 [P] Can the two switched-on features act on Claude Code? `scripts/scorecard/reach_probe.py`
  - Needs: T008, T009. Do: run `hoist` and `delta` on every shape and count each reason for not acting, once as today and once with the session id passed.
  - Test: `scripts/scorecard/tests/test_reach_probe.py`: a planted feature that never acts gives a full count of its one reason.
  - Done when: `docs/scorecard/<date>-hoist-delta-reach.md` confirms or corrects research.md section 4 with the counts.
- [ ] T014 [P] Request scope: `cli/assets/gateway/app/request_scope.py`
  - Contract: request-scope.md. Test: `cli/assets/gateway/tests/test_request_scope.py`: clock from last body byte to first provider call; one claim; 409; front door gone;
    tail runs once after the answer starts; refusal seen in a streamed 400; web socket untouched.
  - Document: `docs/routing/request-scope.md`. Done when: all pass with a small test app, without editing `app.py`.
- [ ] T015 [P] Where each feature edits: `scripts/scorecard/edit_zones.py`, `cli/assets/gateway/app/edit_zones.json`
  - Needs: T009. Fields: data-model.md `EditZone.zones`, `EditZone.module_sha`. Test: `scripts/scorecard/tests/test_edit_zones.py` with one planted feature per zone.
  - Document: section in `docs/scorecard/lab.md`. Done when: every wired feature has a row or is listed as "never edited anything in the lab".
- [ ] T016 Conversation plan and mode: `cli/assets/gateway/app/conversation_plan.py`, `cli/assets/gateway/app/route_mode.py`
  - Needs: T014, T015. Contract: request-scope.md. Fields: data-model.md `ConversationPlan.key`, `ConversationPlan.features`, `ConversationPlan.mode`,
    `ConversationPlan.origin`, `ConversationPlan.broken`, `Connection.claude.mode`.
  - Test: `cli/assets/gateway/tests/test_conversation_plan.py`: every rule of `mode_for`; restart; changed module; late start; two agents; no session; full disk; limits of
    20,000 rows and 7 days. Document: `docs/routing/conversation-plan.md`.
  - Done when: all pass and the store is in `stores.json` (one-line patch to T004's owner).
- [ ] T017 Patches A1 and A2 for `cli/assets/gateway/app/app.py`, with empty `resources_api.py` and `scorecard_api.py`
  - Needs: T014, T016. Lane A: written here, applied by the decide-path owner. Contract: request-scope.md "Patches for lane A".
  - Test: `cli/assets/gateway/tests/test_app_seams.py`: features get a session from Claude Code's headers; two agents differ; the raw id is in no table; the plan exists before
    the first feature runs, for both features in `layers.py` and in `more_layers.py`. Also `test_app.py`, `test_hoist.py`, `test_delta_context.py`, `test_attribution_capture.py`.
  - Document: `docs/routing/app-seams.md`. Done when: applied on `dev` by its owner and T013 was run again with the result added to its document.
- [ ] T018 Patch A3: remember a failed model discovery and refresh it off the request path, in `cli/assets/gateway/app/app.py`
  - Needs: T017. Start from `docs/reliability/2026-12-21-g35-model-discovery-negative-cache.patch`. Lane A.
  - Test: `cli/assets/gateway/tests/test_model_discovery.py`: a provider that fails discovery adds no waiting to the second request, and none over 50 ms to the first.
  - Document: section in the reliability document. Done when: applied on `dev`.
- [ ] T019 One place for the mode, the deadline and the pin: `cli/assets/gateway/app/layer_kit.py`, `more_layers.py`, `layer_timing.py`, `layer_catalog.py`
  - Needs: T003, T016. Lane B. Contract: request-scope.md "Stage deadline and loading".
  - Test: `cli/assets/gateway/tests/test_stage_deadline.py`; also `test_layer_timing.py`, `test_more_layers.py`, `test_more_layers_order.py`, `test_more_layers_seam.py`.
    Prove that a tripped feature stays on in a conversation that has it, and that an off feature is never imported.
  - Document: section in `docs/routing/conversation-plan.md`. Done when: all pass and T011 run again shows no import on the first request.

**Checkpoint**: requests can be measured, claimed and kept stable. The 1.2 seconds is explained.

---

## Phase 3: User Story 5 - A local build shows the work that was meant to be in it (P1)

**Goal**: one command builds and runs all surfaces apart from the installed copy and checks for finished work.

**Independent test**: quickstart.md, US5.

- [ ] T020 [P] [US5] List of finished work: `docs/local-build/finished-work.json`
  - Needs: T001. Fields: data-model.md `FinishedWork.commit`, `FinishedWork.proof`. Sources: `docs/alignment/2026-12-22-recovery-ledger.md`, the alignment board, and the
    desktop and website `docs/`.
  - Test: `scripts/local-build/test/finished_work.test.mjs`: every item complete; every commit an ancestor of its repository's `dev`.
  - Done when: each thread in the ledger has an item or a line in `docs/local-build/finished-work.md` that says why it cannot be shown.
- [ ] T021 [P] [US5] Build script: `scripts/local-build/build.mjs`
  - Needs: T007. Contract: profile-and-build.md "Build". Test: `scripts/local-build/test/build.test.mjs` with three small made-up repositories: behind, changed, good.
  - Document: `docs/local-build/README.md`. Done when: it builds the three real repositories into an empty folder and `build.json` names their commits.
- [ ] T022 [US5] Run and stop scripts: `scripts/local-build/run.mjs`, `scripts/local-build/stop.mjs`
  - Needs: T021. Contract: "Run". Test: `scripts/local-build/test/run.test.mjs`: free ports, own home, nothing left after stop, real home unchanged.
  - Done when: all surfaces answer and stop leaves no process, port or file.
- [ ] T023 [US5] Check script: `scripts/local-build/check.mjs`
  - Needs: T020, T022. Contract: "Check". Test: `scripts/local-build/test/check.test.mjs`: one missing item, one wrong identity.
  - Done when: the report names the missing item, its thread and its commit, and the exit code is 1.
- [ ] T024 [P] [US5] Identity in the desktop app: `cheaper-desktop` `main.js`, `scripts/test-build-info.js`
  - Needs: T007. Lane K. Done when: the About window shows version, commit and content of the bundled CLI, and `npm test` there includes the new script. Document: its `docs/desktop/`.
- [ ] T025 [P] [US5] Identity on the website admin page: `cheaper-web` `web/admin.html`, `web/js/admin-features.js`, `tests/unit/admin-features.test.mjs`
  - Needs: T007. Lane W. Done when: the page shows the gateway's identity after connecting. Document: its `docs/admin/`. No deploy.
- [ ] T026 [US5] First real run, recorded in `docs/local-build/<date>-first-run.md`
  - Needs: T020 to T025. Do: run quickstart.md US5. Look at each picture.
  - Done when: every item is "there", or each missing one has a cause (never merged, merged and lost, built from an old folder, proof wrong) and a follow-up task for its thread.

**Checkpoint**: what is built is known. Every later story is shown on this build.

---

## Phase 4: User Story 1 - Claude always works, with Cheaper or without it (P1)

**Goal**: automatic routing with a tested way round, in observe mode.

**Independent test**: quickstart.md, US1.

- [ ] T027 [P] [US1] Front door: `cli/src/front_door.js`
  - Needs: T003, T006. Contract: front-door.md, all of it. Test: `cli/test/front_door.test.js` with a made-up engine and a counting provider, every case under "Must be tested".
  - Document: `docs/routing/front-door.md`. Done when: in every failure case each request reaches the provider exactly once.
- [ ] T028 [US1] One arrangement for every way to start: `cli/src/gateway.js`
  - Needs: T005, T006, T017, T018, T027. Lane C. Contract: "Ways to start".
  - Test: `cli/test/gateway.test.js`, `cli/test/doctor.test.js`, new cases for take-over, stop, two starts, `CHEAPER_FRONT_DOOR=0`.
  - Done when: `start` and `serve` give the same process tree, stop frees the port, and housekeeping runs in both.
- [ ] T029 [US1] Start-up entry uses the service form and loads at once: `cli/src/autostart.js`
  - Needs: T028. Lane C. Test: `cli/test/autostart.test.js` with a made-up launchctl, systemctl and schtasks: loaded now, not only at the next login; an entry the user
    switched off stays off. Document: section in `docs/routing/front-door.md`.
  - Done when: the state after enabling is "registered" and loaded, or the message says exactly why not.
- [ ] T030 [P] [US1] Address check and the only code that edits Claude's settings: `cli/assets/plugin/hooks/link.js`
  - Contract: connect.md. First step: the three things to check first, answered in the document. Fields: data-model.md `Connection.claude.enabled`,
    `Connection.claude.wired`, `Connection.claude.previous`, `Connection.claude.last_undo`.
  - Test: `cli/test/link.test.js`: every case under "Must be tested" that concerns the file and the check, including a deleted installation.
  - Document: `docs/routing/connect.md`. Done when: a dead port is undone in under 2 seconds and a live one costs under 100 ms.
- [ ] T031 [US1] Connect, disconnect, status: `cli/src/connect.js`
  - Needs: T002, T028, T030. Contract: connect.md. Test: `cli/test/connect.test.js`: each refusal leaves the file byte-equal; second run; dry run; status table.
  - Done when: all pass, and the first live check with a real `claude` binary and a sandbox `CLAUDE_CONFIG_DIR` shows that a running session follows a changed
    address. A refused login or a 429 is enough proof of where the request went.
- [ ] T032 [US1] Hooks call the check and report themselves: `cli/assets/plugin/hooks/thrift.js`, `hooks.json`, `inject-tagline-cmd.js`, `stop-tagline.js`
  - Needs: T030. Lane F. Fields: data-model.md `HookTiming.hooks`, `HookTiming.route.through`. Test: `cli/test/thrift_hooks.test.js`: no extra process; child ended at its limit; timing written; address never written.
  - Done when: hook time per event is recorded and no hook outlives its limit (FR-054).
- [ ] T033 [US1] Patch A4: pass everything on unchanged, in `cli/assets/gateway/app/app.py`
  - Needs: T017. Lane A. Test: `cli/assets/gateway/tests/test_transparency.py`: address query, `HEAD /api/hello`, error bodies, rate-limit headers, `ping`, unknown fields, a provider that hangs up.
  - Document: section in `docs/routing/front-door.md`. Done when: applied on `dev` and FR-011 is covered line by line.
- [ ] T034 [US1] Patch A5: observe mode, in `cli/assets/gateway/app/app.py`
  - Needs: T016, T017. Lane A. Test: `cli/assets/gateway/tests/test_observe_mode.py`: with every feature on, the provider gets the client's exact bytes and model, and the
    record holds what would have been done. Done when: applied on `dev`; a gateway without `connect.json` behaves as before.
- [ ] T035 [US1] Uninstall undoes the address first: `cli/src/uninstall.js`
  - Needs: T031. Lane E. Test: `cli/test/uninstall_residue.test.js`. Done when: Claude's address is the provider's before anything stops, and the message names the line that stays.
- [ ] T036 [US1] Fail-safe proof: `tests/e2e/fail-safe.spec.js`
  - Needs: T028 to T034. Do: quickstart.md US1 step 2, with the strict provider and streaming. Document: `docs/routing/<date>-fail-safe-proof.md`.
  - Done when: 100 requests, 20 failures, 100 answers, each seen once, at most 1.1 s extra on any; and removing the claim makes the test fail.

**Checkpoint**: smallest useful result. Claude goes through Cheaper safely, nothing is changed, evidence collects.

---

## Phase 5: User Story 2 - Cheaper never slows my machine down (P1)

**Goal**: measured limits, shadow work off the path, back-off.

**Independent test**: quickstart.md, US2.

- [ ] T037 [P] [US2] Recorder: `cli/assets/gateway/app/resources.py`
  - Needs: T003, T004, T010, T014. Contract: machine.md "Recorder". Fields: data-model.md `ResourceSample.memory_mb`, `ResourceSample.level`, `Hour`.
  - Test: `cli/assets/gateway/tests/test_resources.py`: sleep gap, clock moved back, null for unreadable, 48-hour and 400-day limits, 5 MB cap.
  - Document: `docs/machine-cost/recorder.md`. Done when: its own cost over one hour is under its limit.
- [ ] T038 [P] [US2] Back-off controller: `cli/assets/gateway/app/backoff.py`
  - Needs: T003. Contract: "Back-off". Test: `cli/assets/gateway/tests/test_backoff.py`: a table of made-up minutes for each limit and direction, no flapping, pressure, hold by the user, `proposed` never acts.
  - Document: `docs/machine-cost/back-off.md`. Done when: `step` is pure and every row of the contract has a case.
- [ ] T039 [US2] Shadow helper: `cli/assets/gateway/app/shadow_worker.py`
  - Needs: T010, T014. Contract: request-scope.md. Test: `cli/assets/gateway/tests/test_shadow_worker.py`: each row of the rule table, including parent killed and a feature that hangs.
  - Document: `docs/machine-cost/shadow-helper.md`. Done when: no helper is left one minute after its parent dies.
- [ ] T040 [US2] Evidence row waits for the helper: `cli/assets/gateway/app/attribution.py`, `cli/assets/gateway/app/attribution_writer.py`
  - Needs: T039. Lane I. Test: `cli/assets/gateway/tests/test_attribution_capture.py`, `test_attribution_fold.py`: a skipped feature is absent, not silent; verdicts on the same traffic are equal before and after when nothing is skipped.
  - Done when: `POLICY_V` and the row format version are unchanged.
- [ ] T041 [US2] Shadow work leaves the request: `cli/assets/gateway/app/more_layers.py`, `cli/assets/gateway/app/layer_kit.py`
  - Needs: T019, T038 to T040. Lane B. Test: `cli/assets/gateway/tests/test_more_layers_seam.py`, `test_layer_adoption.py`: nothing of a shadow feature runs before the provider call; level 1 stops it; `CHEAPER_SHADOW_INLINE=1` brings the old way back.
  - Done when: T011 run again, everything in shadow, shows a 95th percentile of at most 200 ms. The before and after are in its document.
- [ ] T042 [US2] Patch A6: health answer and recorder start, in `cli/assets/gateway/app/app.py`
  - Needs: T037, T038. Lane A. Test: `cli/assets/gateway/tests/test_app_seams.py`. Done when: applied on `dev`; `/healthz` carries `machine.level` and `machine.recycle`.
- [ ] T043 [US2] Restart on memory, straight through at level 3: `cli/src/front_door.js`, `cli/src/gateway.js`
  - Needs: T028, T042. Lane C. Contract: front-door.md "Looking after the engine". Test: `cli/test/front_door.test.js`, `cli/test/gateway.test.js`: draining lets streams finish; at most one restart in 10 minutes; five crashes lead to `held`.
  - Done when: a planted leak leads to one restart and every request is answered.
- [ ] T044 [US2] Soak: `scripts/scorecard/soak.py`
  - Needs: T041, T043. Test: `scripts/scorecard/tests/test_soak.py`: planted leak, litter and orphan are each reported.
  - Done when: 2,000 requests are recorded in `docs/machine-cost/<date>-soak.md` with memory, CPU, disk and processes at the start, middle and end.
- [ ] T045 [US2] Calibrate the limits: `cli/assets/gateway/app/limits.json`
  - Needs: T012, T044. Rule: machine.md "Limits". Fields: data-model.md `Limit.status`. Document: `docs/machine-cost/<date>-calibration.md`, two machines.
  - Done when: each `proposed` figure is `calibrated` with its measurement, or stays `proposed` with the reason. A figure looser than the spec's goes to the owner.
- [ ] T046 [US2] Stop an idle engine: `cli/src/front_door.js`, `cli/src/gateway.js` (only if T012 shows more than 100 MB idle)
  - Needs: T043, T045. Lane C. Test: `cli/test/front_door.test.js`: stops after 30 minutes, starts at the next session start, first request goes straight through while it starts.
  - Done when: built and measured, or closed with the figure that made it unnecessary.

**Checkpoint**: Cheaper's cost is known, limited and self-correcting.

---

## Phase 6: User Story 4 - Every feature has a scorecard and a decision (P1)

**Goal**: a trusted lab, one row and one decision per feature.

**Independent test**: quickstart.md, US4.

- [ ] T047 [P] [US4] Planted features and the lab's entry point: `scripts/scorecard/planted.py`, `scripts/scorecard/lab_app.py`
  - Needs: T008, T009. Contract: scorecard.md "Planted features". Test: `scripts/scorecard/tests/test_planted.py`: each fault is real when run alone; none appears in the product's feature list.
  - Done when: all twelve exist and the sandbox gateway starts with them.
- [ ] T048 [P] [US4] Facts from the code alone: `scripts/scorecard/static_facts.py`
  - Contract: "Instruments". Test: `scripts/scorecard/tests/test_static_facts.py`. Document: `docs/scorecard/<date>-static-facts.md`.
  - Done when: every feature has kind, family, wired or not, stand-down reasons and dimension 11, and the 19 unwired ones and the ten that stand down on thinking blocks are listed.
- [ ] T049 [US4] Bench, one process per feature: `scripts/scorecard/feature_bench.py`
  - Needs: T010, T047. Fields: data-model.md `LabResult.instrument_ok`, `LabResult.features`. Test: `scripts/scorecard/tests/test_feature_bench.py`: slow, busy, leak, litter and orphan are each caught; `planted_ok` passes.
  - Done when: dimensions 4 to 9 come out for the planted set on two runs with the same results.
- [ ] T050 [US4] Conformance through the whole gateway: `scripts/scorecard/conformance.py`
  - Needs: T008, T009, T015, T017, T019, T047. Test: `scripts/scorecard/tests/test_conformance.py`: the four planted conversation faults and the two reach cases.
  - Done when: dimensions 1, 2 and 10 come out for the planted set, for all seven situations.
- [ ] T051 [P] [US4] Decision function: `cli/assets/gateway/app/scorecard.py`
  - Needs: T003. Contract: "Decision". Fields: data-model.md `ScorecardRow.dimensions`, `ScorecardRow.decision`, `ScorecardRow.rule`, `ScorecardRow.hold_until`, `ScorecardRow.locked`, `ScorecardRow.scorecard_v`.
  - Test: `cli/assets/gateway/tests/test_scorecard.py`: nine rules, every pair that can meet, lab-only never "keep", `proposed` never fails a row, policy file unchanged.
  - Document: `docs/scorecard/decision-rule.md`. Done when: pure, and all cases pass.
- [ ] T052 [P] [US4] What a model change costs inside a conversation: `scripts/scorecard/router_cost.py`
  - Needs: T008, T009. Contract: "The router's row". Test: `scripts/scorecard/tests/test_router_cost.py` with hand-worked cases.
  - Done when: `docs/scorecard/<date>-router-cost.md` gives the prompt length at which a cheaper model costs more, marked `estimated`, and it is handed to the decide-path owner. No router change here.
- [ ] T053 [US4] Join, publish: `scripts/scorecard/build.py`
  - Needs: T048 to T052. Contract: "Output". Fields: data-model.md `ScorecardRow.stale`, `LabResult.machine`. Test: `scripts/scorecard/tests/test_build.py`: refuses a void run; row count equals the registry plus three.
  - Done when: it writes the table, the lists and `scorecard_data.json` for the planted set.
- [ ] T054 [US4] First full run: `docs/scorecard/<date>-scorecard.md`, `cli/assets/gateway/app/scorecard_data.json`, `cli/assets/gateway/app/edit_zones.json`
  - Needs: T053. Do: bench, conformance, soak for all features, on a machine with nothing else running. Read ten rows by hand against the code, chosen across all decisions.
  - Done when: `instrument_ok` is true, every feature has a decision, none is "keep", and errors found by hand are fixed in the lab and the run repeated.
- [ ] T055 [US4] Scorecard routes: `cli/assets/gateway/app/scorecard_api.py`
  - Needs: T017, T051. Test: `cli/assets/gateway/tests/test_scorecard_api.py`: joins live verdicts; stale row; token needed. Done when: both routes answer in the sandbox.
- [ ] T056 [US4] A feature that failed safety cannot be switched on: `cli/assets/gateway/app/features.py`
  - Needs: T001, T051. Lane G. Test: `cli/assets/gateway/tests/test_features_api.py`: `on` refused with the reason, shadow allowed, a profile leaves it out.
  - Document: section in `docs/feature-toggles/`. Done when: all pass.
- [ ] T057 [P] [US4] Scorecard command: `cli/src/scorecard.js`
  - Needs: T002, T055. Test: `cli/test/scorecard.test.js`. Document: `docs/cli/scorecard.md`. Done when: list, one feature, filter and `--json` work, and a stopped engine gives the shipped lab rows.
- [ ] T058 [US4] Scorecard on the dashboard: `cli/assets/gateway/app/dashboard.html`
  - Needs: T055. Lane D. Do: decision and reason beside each feature; detail on click; the long text behind an info icon. Test: `cli/test/scorecard_dashboard.test.js`, `tests/e2e/scorecard.spec.js` in light, dark, phone and desktop sizes.
  - Done when: contrast passes in every theme and the pictures were looked at.
- [ ] T059 [US4] Repair list: `docs/scorecard/<date>-repairs.md`
  - Needs: T054. Do: for each "fix", one new task here with the failing dimension, module, its test and the same lab run as proof. One task per family. Removal candidates go to T080.
  - Done when: each "fix" row has a task, and the tasks are reviewed by the stronger model before anyone builds them.

**Checkpoint**: each feature has a reasoned decision. Nothing is kept or removed yet.

---

## Phase 7: User Story 3 - See what it costs and what it saves, side by side (P1)

**Goal**: one view, one sentence.

**Independent test**: quickstart.md, US3.

- [ ] T060 [US3] Resources route and the sentence: `cli/assets/gateway/app/resources_api.py`, `cli/assets/gateway/app/resources.py`
  - Needs: T017, T037, T038. Contract: machine.md "API". Names: data-model.md "Money". Test: `cli/assets/gateway/tests/test_resources_api.py`: six rules, two rules that match at once, three money kinds never added, missing is null, partly covered period.
  - Document: `docs/machine-cost/resources-and-money.md`. Done when: money equals what the metrics summary and `net_report` give for the same period.
- [ ] T061 [P] [US3] Resources command: `cli/src/resources.js`
  - Needs: T002, T006, T060. Test: `cli/test/resources.test.js`: engine up, stopped, never started. Document: `docs/cli/resources.md`. Done when: it never starts the engine and the sentence is the first line.
- [ ] T062 [US3] Machine and money on the dashboard: `cli/assets/gateway/app/dashboard.html`
  - Needs: T058, T060. Lane D. Test: `cli/test/resources_dashboard.test.js`, `tests/e2e/resources.spec.js`: four made-up days, one per sentence, light, dark, phone and desktop sizes.
  - Done when: the sentence, both columns, the level and the limits that are over fit the first screen.
- [ ] T063 [P] [US3] The same in the desktop app: `cheaper-desktop` `renderer/features.js`, `renderer/index.html`, `scripts/test-features.js`
  - Needs: T060. Lane K. Done when: figures equal the route's, and level changes appear within one minute. Document: its `docs/features/`.
- [ ] T064 [P] [US3] The same on the website admin page: `cheaper-web` `web/js/admin-features.js`, `web/admin.html`, `tests/unit/admin-features.test.mjs`
  - Needs: T060. Lane W. Done when: figures equal the route's. Document: its `docs/admin/`. No deploy.

---

## Phase 8: User Story 6 - Cheaper cleans up after itself (P2)

**Goal**: bounded stores, no leftover processes, visible health.

**Independent test**: quickstart.md, US6.

- [ ] T065 [US6] Housekeeping by the list: `cli/src/maintenance.js`
  - Needs: T004, T028. Lane E. Contract: machine.md "Housekeeping". Test: `cli/test/maintenance.test.js`: each temporary store pruned at its limit; `history` never pruned; waits at level 1; 512 MB for sealing.
  - Document: `docs/storage/housekeeping.md`. Done when: it runs under `start`, `serve` and the start-up entry.
- [ ] T066 [P] [US6] Sealing within 512 MB: `cli/src/forget.js`
  - Test: `cli/test/compact.test.js`, `cli/test/segment_stream.test.js`, with made-up history of 450 MB. Done when: peak memory, time and size before and after are in `docs/storage/<date>-sealing.md`, and totals and identities agree. If it already fits, only the test and the figures are added.
- [ ] T067 [US6] Hooks tidy their own files: `cli/assets/plugin/hooks/thrift.js`
  - Needs: T032. Lane F. Test: `cli/test/thrift_hooks.test.js`: files unused for 7 days go, at most once a day, in under 50 ms. Done when: 1,000 old files are gone after one session start and the current one stays.
- [ ] T068 [US6] Reaper and records in the front door's process: `cli/src/gateway.js`
  - Needs: T005, T028. Lane C. Test: `cli/test/gateway.test.js`: a killed front door's engine is ended by the next start. Done when: every process Cheaper starts has a record.
- [ ] T069 [US6] Limit and daily totals for the metrics store: `cli/assets/gateway/app/metrics.py`
  - Needs: T012. Do: measure bytes per 1,000 calls first. Test: `cli/assets/gateway/tests/test_metrics.py`: totals per day and per feature equal before and after pruning; verdicts over 90 days unchanged.
  - Document: `docs/storage/metrics-retention.md`. Done when: the 400-day figure is confirmed or changed with the measurement, and the owner has seen it.
- [ ] T070 [US6] Health command lists both registries: `cli/src/doctor.js`
  - Needs: T004, T005, T065. Lane E. Test: `cli/test/doctor.test.js`. Done when: each store shows size and limit, each process age and parent, and a store over its limit is named.
- [ ] T071 [US6] Uninstall by the lists: `cli/src/uninstall.js`
  - Needs: T035, T070. Lane E. Test: `cli/test/uninstall_residue.test.js`: only `Store.uninstall = keep` is left, and it is named. Done when: the sandbox holds nothing else.
- [ ] T072 [US6] Ninety days in minutes: `scripts/scorecard/ninety_days.py`
  - Needs: T065 to T069. Test: `scripts/scorecard/tests/test_ninety_days.py`: a planted store without a limit is caught. Document: `docs/storage/<date>-ninety-days.md`.
  - Done when: working data is at most 200 MB, history totals are equal, no process is left.

---

## Phase 9: User Story 7 - Turn the savings profile off, and on again (P2)

**Goal**: one switch, same everywhere, remembers the last choice.

**Independent test**: quickstart.md, US7.

- [ ] T073 [US7] Pause and bring back: `cli/assets/gateway/app/features.py`, `cli/src/profile.js`
  - Needs: T001, T056. Lane G. Contract: profile-and-build.md. Test: `cli/assets/gateway/tests/test_profiles_store.py`, `test_profile_transitions.py`, `test_profiles_api.py`, `cli/test/profile_cmd.test.js`: every row of the request table, restart, older store files.
  - Document: `docs/feature-toggles/2026-12-22-savings-profiles.md`. Done when: all pass and hand-set switches survive. The route change in `app.py`, if one is needed, goes as a patch to lane A.
- [ ] T074 [US7] Dashboard switch: `cli/assets/gateway/app/dashboard.html`
  - Needs: T062, T073. Lane D. Test: `cli/test/profile_dashboard.test.js`: Speed, off, reload, on, Speed; failed save returns; keyboard; "nothing is switched on" text.
  - Done when: checked in light, dark, phone and desktop sizes.
- [ ] T075 [P] [US7] Desktop switch: `cheaper-desktop` `renderer/features.js`, `scripts/test-features.js`
  - Needs: T063, T073. Lane K. Done when: same states and words as the dashboard. Document: its `docs/features/`.
- [ ] T076 [P] [US7] Website switch: `cheaper-web` `web/js/admin-features.js`, `tests/unit/admin-features.test.mjs`
  - Needs: T064, T073. Lane W. Done when: same states and words. Document: its `docs/admin/`. No deploy.

---

## Phase 10: User Story 8 - Features that fail are removed cleanly (P3)

**Goal**: removal that breaks nothing, only with the owner's approval.

**Independent test**: quickstart.md, US8.

- [ ] T077 [US8] Markers for removed features: `cli/assets/gateway/app/tombstones.json`, `cli/assets/gateway/app/features.py`
  - Needs: T073. Lane G. Fields: data-model.md `RemovalMarker.approval`. Test: `cli/assets/gateway/tests/test_tombstones.py`: saved switch ignored, told once; an entry without approval fails.
  - Document: `docs/scorecard/removal.md`. Done when: the planted feature can be removed by the steps in scorecard.md.
- [ ] T078 [P] [US8] Reports keep old history: `cli/assets/gateway/app/attribution_report.py`
  - Needs: T077. Test: `cli/assets/gateway/tests/test_attribution_report.py`: old rows show the old name with "removed". Done when: figures are unchanged by a removal.
- [ ] T079 [US8] Removal list generator: `scripts/scorecard/build.py`
  - Needs: T054, T077. Test: `scripts/scorecard/tests/test_build.py`: names every file, test and document that goes, and every feature that reads a removed one.
  - Done when: `--removal-list` writes a list that a person can approve.
- [ ] T080 [US8] First list for the owner: `docs/scorecard/<date>-removal-list.md`
  - Needs: T079. Do: only rules 1, 2 and `observer`. Start with the unwired features. Done when: the owner's answer is recorded in the file, item by item.
- [ ] T081 [US8] Remove what was approved, one commit per family: `cli/assets/gateway/app/layer_catalog.py`, the named modules and tests
  - Needs: T080 approved. Lane B. Do: scorecard.md "Removal" step 3. Test: the family's neighbours, `test_features.py`, `test_layer_adoption.py`, `cli/test/profile_dashboard.test.js`, the class and profile goldens.
  - Done when: the feature list is shorter by exactly the approved names and T054's soak passes again.

---

## Phase 11: Real traffic and closing

- [ ] T082 Observe-mode run on real Claude Code, recorded in `docs/scorecard/<date>-first-real-run.md`
  - Needs: T036, T041, T061; the owner's agreement; not before 2026-12-27 without paid keys. Do: quickstart.md "Real Claude traffic". Record counts only, no content.
  - Done when: one session is counted as routed, nothing was refused, and the first evidence rows were read back.
- [ ] T083 First decisions from real traffic: `docs/scorecard/<date>-scorecard.md`
  - Needs: T082 and the verdict policy's sample sizes. Do: run `build.py` again. Done when: each "hold" has moved or has a new reason and date, and the owner has the list of features that may be kept.
- [ ] T084 [P] README section on what Cheaper costs and how it protects the machine: `README.md`
  - Needs: T045, T061. Lane H. Done when: every figure in it links to a measurement and nothing unproven is claimed. Test: `cli/test/cli_help.test.js`.
- [ ] T085 Run all of quickstart.md on one build and write `docs/scorecard/<date>-closing.md`
  - Needs: all stories. Done when: each requirement has its test and result, or is listed as not done, and the spec's "not verified" list is up to date. Then run `/speckit-converge`.

---

## Dependencies

```text
Setup (T001-T007)
   └─► Foundation (T008-T019)
          ├─► US5 local build (T020-T026)      needs only T001, T007
          ├─► US1 routing (T027-T036)
          │      └─► US2 machine (T037-T046)
          │             └─► US3 view (T060-T064)
          ├─► US4 scorecard (T047-T059)        soak needs US2
          │      └─► US8 removal (T077-T081)   needs the owner
          ├─► US6 clean-up (T065-T072)         needs T028
          └─► US7 profile (T073-T076)          needs T001, T056
Real traffic (T082-T083) needs US1, T041, T061 and the owner
```

Lane order, one task at a time in each: **A** T017, T018, T033, T034, T042. **B** T019, T041, T081. **C** T028, T029, T043, T046, T068. **D** T001, T058, T062, T074.
**E** T035, T065, T070, T071. **F** T032, T067. **G** T056, T073, T077. **H** T002, T084. **I** T040. **K** T024, T063, T075. **W** T025, T064, T076.

## Parallel examples

- **At the start**: T003, T004, T005, T006, T007 together. T008, T009, T010 and T014 need none of them and can start then too.
- **US5**: T020 and T021 together; T024 and T025 in the sibling repositories at the same time.
- **US1**: T027 and T030 together, while lane A applies T033 and T034.
- **US2**: T037, T038 and T039 together.
- **US4**: T047, T048, T051 and T052 together, then T049 and T050 together.
- **After T060**: T061, T063 and T064 together, while lane D does T062.

## Order of delivery

1. **First useful result**: Setup, Foundation, US5, US1. Claude goes through Cheaper in observe mode, safely, on a build that is known.
2. **Then the owner's veto**: US2 and US3. From here the cost is visible and limited.
3. **Then the decisions**: US4, and the first removal list.
4. **Then** US6, US7, US8, and real traffic as soon as the account allows.

Stop after any checkpoint: each leaves a working product, and `CHEAPER_FRONT_DOOR=0`, `CHEAPER_SHADOW_INLINE=1` and `cheaper disconnect` lead back.
