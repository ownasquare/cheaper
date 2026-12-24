# Tasks: Zero quality loss

**From**: [spec.md](spec.md), [plan.md](plan.md), [inventory.md](inventory.md). **Reviewed**: [review.md](review.md), 2026-12-24.

**Goal**: with Cheaper the result is no worse than without it, and nothing unproven acts. **Why**: the owner's words at the top of the spec. **Who, scope**: see the spec. **Where**: this repository only.

**Current state**: nothing of this is built, apart from `tool_diet`, which only watches by default and is switched off at install only after a yes (`4d9df89b`, `8d9b94f1`, `472ecf2a`). **Accepted when**
tests A1 to A19 of the spec pass on one commit of `origin/dev`. **Done when** the spec's "Definition of done" holds. T054 needs a key that only the owner can make.

## Rules for every task

- **Who builds**: `spec-implementer` (Sonnet, medium; *high* where marked). Tests only: `test-runner`. A failure goes back to the implementer.
- **Test first.** Write the test, run it on the code before the change, keep the output that shows it fail, then build. The commit message names that failure.
- **Run** through `/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py -- <command>` with explicit test files. Never a whole folder.
- **One commit** holds source, test and document. Push to `dev`, never by force. Own sparse worktree per task, removed afterwards.
- **[P]** may run beside other [P] tasks of the same phase: they share no file. Tasks without it run alone in their phase.
- No session transcript, no paid request outside T054, no spending figure, no change to `specs/005` or `specs/006`, no change to the constants of `feature_verdict.py`.
- **Done** always also means: the listed tests pass, the neighbours named in the task still pass, `git log origin/dev` shows the commit.

`GW` = `cli/assets/gateway`. `T/` = `GW/tests/loss/`.

## Phase 1: know what we have

- [ ] **T001** (FR-001) *high* Check the class of all 351 entries and the outside ids at the code. Files: `GW/app/loss_classes.json` (new), `GW/tests/test_loss_classes.py` (new), `docs/quality/zero-loss.md` (new).
  - Start from inventory.md. For each row read the module's edit function. Where the inventory is wrong, correct it in T003, and list the change in the document. `on_request` stays empty until T019.
  - Test: every registry id and outside id has exactly one known class; no class for an unknown id; an unknown class name is refused; `added` and `user_choice` are used only for ids outside the registry. Planted: remove one id.
  - Done when: the test passes and the document says how many rows changed class.
- [ ] **T002** [P] (FR-008, FR-009, FR-011, FR-012) *high* Corpus, checks and planted faults. Files: `T/corpus.py`, `T/checks.py`, `T/faults.py`, `T/test_checks.py` (all new).
  - Each language, format and text case of FR-008 and "Edge cases"; sizes 0, 1 byte, 60,000 and 60,001 characters, 1 MB, 5 MB; a fixed seed; a digest of the corpus.
  - Also **growing conversations**, each with a conversation id and 5 to 30 requests: the same file read twice and then changed, long logs, errors, tool results, thinking. And whole requests, not only bodies: an address
    with a query, a header sent twice, a body that is a list.
  - Test: each of the four checks passes on an unchanged pair and fails on each planted fault; an edit on a line that occurs twice is caught; the corpus has at least 50 cases per class of
    input; two builds give the same digest. Neighbour: none.
  - Done when: each planted fault, removed one at a time, turns its named test red.
- [ ] **T005** [P] (FR-008) *high* A case in which each feature must act. Needs T002. Files: `T/must_act.py`, `T/test_must_act.py` (new).
  - Why: 154 of 206 features that change content were never seen to act by either probe (research R2). A proof over text that a feature ignores says nothing about it.
  - Take the cases from each feature's own unit tests. Test: with the test exemption, every connected feature that changes content changes its own case, and a feature with no case, or one that ignores it, fails the test by name.
  - Done when: the list of features without a case is empty, or each is named with the reason. Those never get a record.
- [ ] **T003** [P] (FR-013) Permanent inventory tool. Files: `scripts/loss_inventory.py` (new), `GW/tests/test_loss_inventory.py` (new), `inventory.md` in this folder.
  - It loads the registry, switches each feature on alone over the bodies of T002 and T005 and writes the table. `--check` exits 1 if the committed table differs. Needs T001, T002 and T005 for its final run.
  - Test: a fake extra feature makes `--check` fail; the count equals `len(features.FEATURES)`.
  - Done when: `--check` passes on `dev` and the row "the probe did not make it act" is empty, or each such feature is named with the reason.
- [ ] **T004** [P] (FR-017, A8) `wire_exact.py`. Files: `GW/app/wire_exact.py`, `GW/tests/test_loss_wire_exact.py` (new).
  - As plan section 5. Not connected yet; T042 does that.
  - Test: nothing changed gives the same object; the three cases of research R2 give `exact` = false; model changed only: all other values equal, over the corpus; an error gives `raw`; 1 MB
    within 5 ms at the 95th percentile.

## Phase 2: the lock

- [ ] **T010** (FR-002 to FR-005, FR-007, A2, A3) *high* The lock. Needs T001. Files: `GW/app/loss_proof.py`, `GW/app/loss_proofs.json` (empty list), `GW/app/layer_kit.py`, `GW/tests/conftest.py`,
  `GW/tests/test_loss_lock.py`. After spec 005's T001 (`conftest.py`).
  - First list every reader of a switch or of a second setting in `GW/app` (plan section 2 names 18 modules) and add the test that fails on a new one.
  - **The lock works on the answer of `layer_mode`, not on the environment**, so that a caller with its own `env=` and the plan step of spec 002 cannot go round it (review, findings 11 and 12).
  - As plan section 2. Do not land it before T020 is ready: land both in one push, so that a `hoist` switched on by hand goes on working.
  - Test, without the exemption, in a separate process: for one feature per class, `on` by default, profile, screen, file, environment, header, synced setting, `env=` and a stand-in for the plan of spec 002 gives
    `shadow`; the seven of A3 never give `on`; a record with a wrong digest, class, version or a damaged file gives `shadow`; so does a changed data file, a changed live value of a model that the record names (a new row for another model does not), and a second setting at a value that the record does not name; `CHEAPER_LAYERS_DISABLE` gives `off`; `guard` returns the same object when nothing changes; the error path is
    guarded; the package holds no line that sets the exemption.
  - Neighbours: `test_layer_kit.py`, `test_features.py`, `test_features_api.py`, `test_profiles_store.py`, `test_more_layers.py`, `test_layers_endpoint.py`, `test_tool_diet.py`.
  - Done when: a gateway with every environment variable at `on` sends the corpus unchanged, apart from features with a record and, until T042 and T043 land, the model, the query and repeated headers.
- [ ] **T011** (FR-006) Say it. Needs T010. Files: `GW/app/features.py`, `GW/tests/test_loss_listing.py` (new), `docs/feature-toggles/2026-12-21-features-tab.md`.
  - `describe()` gives each feature `loss: {class, proven, missing, limits}` and the state it really runs in. `set_state(..., "on")` without permission returns `not_proven` and writes nothing. `features.py` also belongs to spec
    008 (T035, T061) and 002 (T073): after this task, in turn.
  - Test: both, plus an old file that holds `on`: listed as watching, file untouched. Neighbours: `test_features.py`, `test_features_api.py`, `cli/test/html.test.js`.
- [ ] **T012** [P] (SC-006) Time. Needs T010. Files: `GW/tests/test_loss_latency.py` (new). Marked `wallclock` as spec 005 defines. At most 5 ms at the 95th percentile for 1 MB with all
  features asked for. Done when: the figure is in `docs/quality/proofs/latency.md`.
- [ ] **T013** (FR-029, FR-030, A11) Profile gate. Needs T011. Files: `GW/app/profiles.py`, `GW/app/features.py`, `GW/tests/test_profiles_loss.py` (new), `GW/tests/fixtures/profile_known_answer.json`,
  `GW/tests/fixtures/features_payload_profile.json`, `cli/test/fixtures/features_payload_profile.json`, `docs/feature-toggles/2026-12-22-savings-profiles.md`.
  - Test: set every fact to `measured_real_traffic` and every reviewer to `on` (finding P4): no profile holds a feature without a record; `budget` and `structured_output` leave Speed's waiting list;
    `hoist` and `delta` wait in Quality and Balanced. Do not change names, captions or the store.
  - Neighbours: `test_profiles.py`, `test_profiles_api.py`, `test_profiles_store.py`, `test_profile_transitions.py`, `cli/test/profile_cmd.test.js`, `cli/test/profile_dashboard.test.js`.
- [ ] **T014** [P] (FR-004) The settings read elsewhere. Needs T010. Files: `GW/app/layers.py`, `GW/app/constrained_decode.py`, `GW/tests/test_loss_lock_other.py` (new).
  - `trim` acts only with a record; `terminate_shadow` and `constrain` go on watching. Test: `CHEAPER_LAYER_TRIM=1` adds no `context_management`. Neighbours: `test_layers.py`, `test_layer_seam.py`,
    `test_constrained_decode.py`.

### Act, watch or skip

None of these tasks switches anything on. They come before the first record of a feature that can miss, not before release 0.5.0. **T016 can start on the first day, and should**: evidence that is not stored is lost.

- [ ] **T015** [P] (FR-033 to FR-040, FR-043, FR-044, SC-007, SC-010, A14) *high* The step itself. Files: `GW/app/act_gate.py`, `GW/app/act_rules.json`, `GW/tests/test_act_gate.py`, `docs/quality/act-watch-skip.md` (all new).
  - As plan section 10: facts in, answer out. No clock, network or disk inside; the rules file is read once at start. Not connected yet.
  - Test: the known answers of research R8 (29, 59 and 149 conversations without a miss; 46, 93 and 236 with one; 10, 6 and 4 misses among the latest 50); over 1,000 made-up histories of 300 conversations at half the limit, the look at the latest 50 goes off in fewer than 1 in 20, and the feature goes back to watching fewer than 2 times on average; no conversations never gives `act`, for each profile and 10,000 random rules files; `same` acts at once; a
    feature with proof D uses the figure of its record; a missing fact counts as the worst; a feature with neither a sign nor a comparison never gets `act`; more than 30 days away gives `skip`; high risk uses the stricter
    profile; a new condition is added inside the test without touching another file; one that tries to loosen the answer is ignored; a damaged rules file gives the values of the package.
  - Done when: each condition, taken out one at a time, turns its named test red, and every answer has a reason.
- [ ] **T016** [P] (FR-045, FR-043, A15) *high* **What was watched goes to disk.** Files: `GW/app/attribution.py`, `attribution_codec.py`, `attribution_schema.py`, `attribution_writer.py`, `GW/app/tool_diet.py`, `GW/app/watch_history.py` (new),
  `GW/tests/test_watch_history.py` (new), `docs/attribution/2026-12-24-watch-history.md`.
  - Today (read at `472ecf2a`): the row per request in `call_attr` keeps that `tool_diet` watched, and its outcome and reason. How much it would have removed (`would_drop_tokens_est`) and the sign of a miss (`widened`: a tool
    that would have been left out before is needed now) are in memory only and gone after a restart.
  - Do: (1) the size goes into the slot that the row already has for an estimate; (2) a miss, the task type and the step's answer with its reason (empty until T017) go into the same row, by the schema's own way of adding a column;
    (3) the agent's id goes into a column of its own, salted like the conversation's. `chat` stays as it is, because the Logs tab groups by it. A conversation is the pair, as features already see it (`session_key`). `app.py` keeps the
    features' own key off the disk on purpose; leave that. Requests without a conversation id are not counted as conversations;
    (4) `watch_history` reads the last 30 days into memory in the background and gives counts per feature, settings, task type, model and tool. A request never waits for it.
  - **Only conversations in which the feature would really have acted count.** `tool_diet` stands down with thinking, for example; such a conversation says nothing and must not look like one without a miss.
  - Test: watch, stop the gateway, start it: the counts are the same; a conversation in which the feature stood down is not counted; two agents of one session count as two; a planted miss is found; a locked or missing database means "nothing seen"; the file holds no tool name and no text;
    `cheaper forget` removes it; the size stays inside the table's present limit; with `CHEAPER_ATTRIBUTION=off` nothing is counted, so nothing that can miss acts.
  - Neighbours: `test_attribution_codec.py`, `test_attribution_store.py`, `test_attribution_capture.py`, `test_attribution_fold.py`, `test_attribution_chats.py`, `test_attribution_forget.py`, `test_tool_diet.py`. The constants of
    `feature_verdict.py` stay as they are: that verdict says whether a feature is useful to someone, this record says whether it may act now.
- [ ] **T017** (FR-033, FR-041, A16) *high* Connect it. Needs T010, T011, T015, T016. Files: `GW/app/more_layers.py`, `GW/app/features.py` (the state "watching first"), `GW/tests/test_act_gate_wired.py` (new).
  - One writer at a time for `more_layers.py`: agree the turn with spec 002 (its T019, T041, T095). When its conversation plan exists, the plan asks the step once and keeps the answer; until then the answer is kept per
    conversation id.
  - Test with a made-up feature and record under Balanced: 58 conversations without a miss: watching; 59: the next one acts; about 1 in 10 keeps everything; one miss: it stops in that conversation, the others go on, and new ones follow the test of FR-036; six among the latest 50: new
    conversations watch and the count starts again; a restart changes nothing; the switch that turns everything off works.
  - Done when: with today's records (`hoist`, `delta`, both `same`) the corpus run gives the same bytes as before this task.
- [ ] **T018** (FR-037, FR-042, A16) Misses in the figures. Needs T016. Files: `GW/app/act_cost.py` (new), `GW/app/tool_diet.py`, `GW/tests/test_act_cost.py` (new).
  - The cost of a miss as in FR-037, booked as `tokens_spent` by the feature that caused it. `tool_diet.net_estimate` already charges the rewritten cache; the wasted answer and the lost saving are missing.
  - Test: the figures of research R8 by hand; a conversation with one miss ends below zero and is shown so; no path gives the saving without the cost. Send the row format to spec 008 (its FR-026), whose screens show it.
- [ ] **T019** (FR-021, proof F part 1) *high* A way back for tools that were left out. Needs T010, T015. **Not for 0.5.0.** Files: `GW/app/tool_diet.py`, `GW/app/tool_return.py` (new), `GW/tests/test_tool_return.py` (new),
  `docs/tool-diet/2026-12-21-tool-diet-design.md`.
  - The choice below is written by `spec-author` first, like T053, because both ways are `unverified`; then it is built. (a) The provider's own way to hold tools back and let the model search them (`defer_loading`; `unverified` here, read its documentation on the day). (b) One short tool of Cheaper's
    that lists what was left out, after which the **next** request carries the full set. *Recommended*: (a) where the model supports it. With (b) the harness must not run into a tool that it does not know.
  - Never a second sending behind the user's back (spec 002, FR-006).
  - Test: the request names every tool that was left out and says what it is for; after the model asks, the next request has the client's full list, byte for byte; it works with streaming; nothing is sent twice; without a
    working way back nothing is left out.
  - Done when: part 1 of proof F passes and the class becomes `on_request`. That alone switches nothing on.

## Phase 3: prove by program

- [ ] **T020** (FR-008, A5) *high* `same`: `hoist`, `delta`, alone and together. Needs T002. Files: `scripts/loss_proof_run.py` (new), `T/test_loss_same.py` (new), `GW/app/loss_proofs.json`,
  `docs/quality/proofs/`.
  - `hoist` turns a system string into one text block, and `delta` does the same to a message string; allow exactly that. Both need a conversation id and depend on earlier requests: use the growing conversations. Also cover: a client
    with its own marks, four marks already there, thinking, empty text, a tool with its own mark.
  - Only with the key of T054: compare the provider's own token count of both forms. Its documentation lists counting as free (`unverified`). A difference ends both records.
  - Test: planted faults (one changed letter, a moved mark on another block, a fifth mark) fail. Neighbours: `test_hoist.py`, `test_delta_context.py`, `test_cache_prefix.py`.
  - Done when: both have a record, or a named reason why not. If `hoist` fails, tell the owner: it is on in the maintainer's own settings.
- [ ] **T021** [P] (FR-011, FR-016, A6) *high* `recoverable`, whole results: `ast_diff`, `diff_context`, `var_elision`, `dup_line`, `result_hash`, `tool_result_reuse`, `error_template`, `schema_delta`.
  Needs T002, T005. Files: `GW/app/loss_rebuild_results.py` (new; in the package, because T027 uses it while the gateway runs), `T/test_loss_recoverable.py`.
  - One rebuild function per feature that reads only the sent request. Test: rebuild, edit check, planted wrong pointer, a base that `context_management` clears, a restart in mid-conversation.
  - Done when: each has a result file saying "B passed, D missing", or "failed" with the smallest failing case. **None gets a record that lets it act**: D is missing.
- [ ] **T022** [P] (FR-011) `recoverable`, pointers in user text: the repeat and prose families (`RepeatLayer`, `UniqueRepeatLayer`, `TextLayer` and their variants) and `substring_hoist`. Needs T002, T005. Files:
  `GW/app/loss_rebuild_pointers.py` (new), `T/test_loss_pointers.py`. As T021. Known doubts to test: `template_specialize` and `boilerplate_extract` compare after joining spaces; a masked receiver name.
- [ ] **T023** [P] (FR-009, A4) `rewritten` and `lossy`: a verdict, no repair. Needs T002. Files: `T/test_loss_edit_safety.py`, `T/test_loss_rewritten.py`, `docs/quality/proofs/rewritten.md`.
  - Run `equal_program` and `edit_safe` over all 130 and 16. Test: `type_strip` must fail the edit check; `comment_strip` must fail `equal_program` on its comments.
  - Done when: the document has one line per feature: what differs, and whether D is worth asking for. Recommend removal only through spec 002's list.
- [ ] **T024** (FR-010) Pairs. Needs T010, T020 to T022. Files: `T/test_loss_together.py`, `GW/app/loss_proof.py` (after T010, never beside it). Only combinations named in both records act together; else the first in run order.
- [ ] **T026** [P] (FR-031, A13) The slow folds. Files: `GW/app/seq_fold.py`, `GW/app/container_fold.py`, `GW/tests/test_fold_time_bound.py` (new), `docs/infra-savings/2026-12-21-seq-fold-engine.md`, `docs/infra-savings/2026-12-21-batch4-containers-built.md`.
  - Open today (research R7): `set_add_collapse`, `set_clear_collapse`, `dict_clear_collapse`, `dict_update_collapse`, `reverse_collapse`, `pop_collapse`, and the 20 layers on `container_fold`. Already bounded: `append_collapse`,
    `insert_collapse`, `discard_collapse`, `clear_collapse`; leave their files alone.
  - Fix it in the two engines: check each fold on its own part and the whole block once at the end, or leave a too costly block whole, as `append_collapse` does. The choice may depend on the block only, **never on the
    clock**, so that the same block always gives the same output.
  - Test, for all 30 layers, with blocks of many short runs up to 60,000 characters: added time at most **200 ms** (marked `wallclock` as spec 005 defines), and beside it a test that does not depend on the computer: twice the size
    parses at most three times the characters. The test must fail on today's code for the 26. Small blocks give the same output as before.
  - Then run the same two tests over every other `code` layer and name any that fail. Neighbours: `test_seq_fold_layers.py`, `test_append_collapse.py`, `test_insert_collapse_spec.py`, `test_discard_collapse_spec.py`,
    `test_clear_collapse_spec.py`, `test_b4_containers.py`.
- [ ] **T025** (FR-013, A7) *high* The release check. Needs T003, T010, T020. Files: `scripts/loss_gate.py`, `GW/tests/test_loss_gate.py`, `.github/workflows/ci.yml` (one named step; after spec 005's T001, T003, T020).
  - CI runs proofs A to C again for **every** feature that has a record whenever anything in `GW/app` changes, not only for those that are on.
  - Test: a planted case for each reason in FR-013 gives exit 1 and names it; a clean tree gives 0. The reason that needs the wire (a request changes under default settings) is T029's.
  - Hand `--export` to spec 005's T011. Its T012 only checks that `tool_diet` watches by default.
  - Done when: CI shows the step green on `dev` and red on a test branch with a planted feature.
- [ ] **T027** (FR-016) *high* Rebuild before sending. Needs T021, T022. Files: `GW/app/loss_proof.py` (after T024), `GW/tests/test_loss_rebuild_live.py` (new).
  - For a `recoverable` feature that acted, rebuild and compare inside the stage; if they differ, the original goes out and the event is counted. Test: a planted wrong pointer never leaves the gateway; 1 MB inside the time
    limit of the feature. Needed before the first record of such a feature, not for 0.5.0.
- [ ] **T028** [P] (FR-025; review, finding 1) *high* A laboratory gateway that may act. Needs T010. Files: `scripts/baseline/lab_gateway.py` (new), `scripts/baseline/baseline_sandbox.py`, `GW/tests/test_lab_gateway.py` (new).
  - Why: with the lock, a feature without a proof only watches, also in the comparison that is meant to prove it. Both sides would be the same.
  - A start file outside the package gives the exemption of plan section 2 to the features named on its command line, and only when the provider's address is this computer. T054 adds the one other case, a paid run that T055 let through. Spec 005's T010 uses it for its
    "acting" run.
  - Test: the named feature acts, every other stays locked; the installed package holds no such file and no way to switch the exemption on; without the start file the same environment only watches.
  - Neighbours: `test_baseline_runner.py`.
- [ ] **T029** (FR-014, A1) *high* Nothing changes on the way, by default. Needs T002, T010, T025, T042, T043. Files: `GW/tests/test_loss_default_wire.py` (new), `scripts/scorecard/strict_provider.py` (keeps the raw bytes, the address with its
  query and every header, also repeated ones).
  - Test: the default gateway passes the whole corpus on unchanged: method, address, headers, bytes. Planted: a changed byte, a lost query, a lost second header, another model.

## Phase 4: what people get today

- [ ] **T030** [P] (FR-019, A10) The text for the model. Files: `cli/assets/plugin/hooks/context/router-policy.md`, `hooks/thrift.js`, `hooks/hooks.json`, `skills/*/SKILL.md`, `agents/*.md`,
  `.claude-plugin/plugin.json`, `.claude-plugin/content-manifest.json` (all under `cli/assets/plugin/`), `cli/test/loss_policy_text.test.js` (new), `docs/quality/text-for-the-model.md` (new).
  - As plan section 7. Keep the savings line and the escalation of risky work word for word.
  - The hints to the user (`/compact`, `/clear`, shorter memory files, unused servers) stay, and say in one sentence what is lost: file contents and tool output that the model can no longer see.
  - Test: the default texts hold none of a list of requests for less, `cli/test/fixtures/asks_for_less.json` (new: fewest words, line ranges not whole files, lower effort, Haiku or Sonnet for subtasks, drop tool output); the summary guide is empty unless chosen; a
    planted sentence fails. Neighbours: `thrift_hooks`, `thrift_budget`, `inject_tagline`, `freshness` (`cli/test/*.test.js`).
- [ ] **T031** (FR-019, FR-021) Install. Needs T030. Files: `cli/src/install.js`, `cli/test/install.test.js`, `README.md`.
  - **Done on 2026-12-24** (`4d9df89b`, `472ecf2a`): the tool-diet component names the servers and asks; Enter is no, and without a terminal it changes nothing and says so. Do not build it again.
  - **Open**: (1) the `hook` component adds its text at session start only, and an update removes the old entry. (2) An update names the helper servers that an earlier install switched off without asking, and offers to bring them
    back (`cheaper tools restore` does it). (3) The limits that a person sets (FR-023) say in one sentence what gets lost: also `cli/src/compaction.js` and `cli/test/compaction.test.js`.
  - Test: each of the three, and an upgrade from 0.4.2; an upgrade changes no server by itself.
- [ ] **T032** (FR-019, A10) The rule files of other tools. Needs T030 (its list of forbidden requests). Files: `cli/src/stop_trippin.js`, `cli/test/stop_trippin.test.js`, `cli/test/thrift_budget.test.js`, `docs/model-routing-installer/2026-08-20-stop-trippin-lifecycle-hardening.md`.
  - The part "Spend fewer tokens" (`thriftBody`) leaves the default text for Codex, Cursor, Copilot, Gemini, Grok, OpenCode and Pi. It stays as a choice, `cheaper stop-trippin --thrift`, with a plain warning. An update takes it out
    of files that have it, inside Cheaper's own markers only. The "verify first" part stays word for word.
  - Test: the default text of every target passes the same list of forbidden requests as T030 (one file, `cli/test/fixtures/asks_for_less.json`); text that the user wrote around the block stays byte for byte; an upgrade removes the part.

## Phase 5: model swaps

- [ ] **T040** [P] (FR-018, FR-022, A9) *high* `route_evidence.py`. Files: `GW/app/route_evidence.py`, `GW/tests/test_route_evidence.py` (new), `docs/model-routing-installer/2026-12-24-route-evidence.md`.
  - As plan section 6. It takes a decision and gives one back; it never raises; an error gives the user's model.
  - Also refused: a target that cannot do what the request uses (size, output length, effort, tools, beta functions; unknown counts as cannot), and any request with a risk word. The last human message decides the type;
    after a tool result the model stays the same.
  - Test: no records: every other model in a table of asked and chosen models becomes the asked one, for all paths named in the plan, Opus 5.6 and Fable 5.2 to Opus 5.5 included; an upgrade is not touched; a chat of 500,000 tokens
    whose last message is "go on" stays on its model; the same question before and after a tool result gives the same answer; an answer that names another model than the record ends the record; a valid record permits exactly its own
    row; an ended record, another effort, an unclear task type, a tool loop: refused; the note never counts as a saving.
- [ ] **T041** [P] (FR-022) Measure the choice of task type. Files: `GW/app/task_class.py`, `GW/tests/fixtures/task_types.json` (at least 300 made-up, labelled requests, 40 or more per type, some in other languages),
  `GW/tests/test_task_type_accuracy.py`.
  - Adds `office` and `sort` (sorting into given categories, yes or no). Reports hits and misses per type, against always guessing the most common type. A type under 95% right (`proposed`) may not be used for a swap. The measured
    share, not the count of patterns, is the confidence that a record demands. "Summarize why the lock-free queue deadlocks" must not pass as harmless: risk words win over the type.
  - For a type that is to be used for a swap, 95% must be the *lowest likely* share: of the requests that Cheaper takes for it, none wrong of 59, one of 93, or two of 124. So at least 130 labelled `sort` requests, and 300 of other kinds that
    could be taken for it. Keep the wrong guesses: T053 needs them. No paid call.
  - The labels are written by someone who does not see the patterns. Neighbours: `test_task_class.py`, `test_output_budget.py`.
- [ ] **T042** (FR-015, FR-017, FR-018) *high* Connect both. Needs T004, T010, T040. **A patch for the router's owner**, not a commit. Files: `docs/quality/2026-12-24-app-seam.patch` and its note; target `GW/app/app.py`;
  tests `GW/tests/test_loss_seam.py`.
  - `messages`, `chat_completions`, `_provider_call`, both Meta paths, `success_bias`, triage and Grok effort call `route_evidence`. The three `json.dumps` calls that build a request (`app.py`, lines 1318, 1949 and 2219 at `472ecf2a`) and
    the one in `meta_gateway.prepare_body` become `wire_exact.encode`.
  - Test on a copy with the patch: a request for Opus reaches the stand-in provider as Opus, with the client's bytes; Meta gets `thinking` or no request; `x-router-bypass` sends the exact request (T043).
  - Agree the order with spec 006's patches for the same file (its T022, T030 to T032).
  - Neighbours: `test_app.py`, `test_router.py`, `test_layer_seam.py`, `test_providers.py`, `test_app_meta_wiring.py`, `test_success_bias_seam.py`; `node cli/scripts/check-policy-parity.js --check`.
  - Done when: the owner of the router has applied it and the tests pass on `dev`.
- [ ] **T043** [P] (FR-015, FR-032, SC-009, A17, A18) *high* **What comes back, and what happens when Cheaper fails. First of all tasks, because it may hurt people today.** Needs nothing. A patch for the router's owner, joined with spec
  002's T033 if that has not landed. Files: `docs/quality/2026-12-24-answer-seam.patch` and its note; target `GW/app/app.py`; tests `GW/tests/test_loss_answer.py`, `GW/tests/test_loss_own_fault.py` (new).
  - Do: an answer that the gateway has unpacked loses the label `content-encoding`; the address query goes on, without Cheaper's own token; a header sent twice arrives twice; a streamed answer passes piece by piece on every path,
    also with `x-router-bypass`; a fault before sending (the choice of model, the model list, a body that is no object) sends the original request and counts the event.
  - Test, over a real socket with a stand-in provider: a packed answer is read by `httpx` and by Node's `fetch` on `/v1/messages`, with the bypass, on another path and on `/v1/chat/completions`; the first piece of a stream arrives before the
    last is sent; the two header values; the query; each planted fault reaches the provider with the client's bytes. All of these fail on `472ecf2a` (review, findings 15 to 18).
  - Neighbours: as T042, and `test_quota_seam.py`, which checks the raw stream.

## Phase 6: compare, inside $5

- [ ] **T050** [P] (FR-022) Check the sources of research R3 page by page: figure, effort, model version, date. Files: `specs/007-zero-loss-compression/research.md`. Written by `spec-author`. Done when: each figure is confirmed or struck out.
- [ ] **T051** [P] (FR-006, FR-026) Screens. Needs T011. Files: `GW/app/dashboard.html`, `cli/src/attribution_render.js`, `cli/test/loss_screen.test.js` (new). "Watching: not proven yet" and "watching first: 22 of 59 conversations" (T017), with the class, the missing proof and the last reason behind an
  info button. Reuse the present styles. Spec 008 also changes `dashboard.html` (its T030 sets the order): whoever comes second builds on the landed work. Proof: Playwright pictures, light and dark, wide and narrow, looked at.
- [ ] **T052** [P] (FR-022, FR-024 to FR-027, A12) *high* The comparison tool. Needs T028. Files: `scripts/baseline/loss_paired.py`, `scripts/baseline/loss_tasks/` (made-up tasks), `GW/tests/test_loss_paired.py`.
  - Only this tool writes a loss record. `baseline_analyze.quality_view` stays as it is, for the cost reports, and opens nothing.
  - The pass rule is the score interval of research R5, with its table of known answers as a test. The present runner has one model for all sides; here each side has its own model, effort and thinking.
  - Test with the stand-in provider only: a planted harm of 5 points fails; no harm with enough pairs passes; too few pairs is "not shown", never "passed", also when no pair differs; a feature that did not act gives "void"; a harmful
    version that is not refused gives "void"; a critical task lost once is repeated, and fails the result only as FR-025 says; a changed plan file is refused; a second look at the result is refused; without the confirmation
    flag nothing is sent.
- [ ] **T055** [P] (FR-028, FR-046, SC-008, A19) *high* **The $5 limit.** Files: `scripts/baseline/spend_ledger.py` (new), `scripts/baseline/baseline_exec.py`, `GW/tests/test_spend_cap.py` (new), `docs/attribution/baseline-protocol.md`.
  - As plan section 9. A fixed number in the code; one record of spending for all paid runs of specs 002 and 007, locked while in use, on one computer, outside the repository. Estimate before a run; put the most aside before each
    call; give back only what the provider reports as unused.
  - The present runner is not enough: its limit is per run (`--cap-usd`), is checked after a call at 80%, and does not count a call that was cut off (read).
  - Test, without a network: 1,000 random rounds with lost answers, timeouts, a stop in mid-call, a restart, two runs at once and an unknown model (dearest price): spent plus put aside never passes $5; a flag, a variable or a
    deleted bundle does not raise the limit; a missing or damaged record with earlier runs in the register refuses to start; nothing about spending is written inside the repository, and the field `spend_usd` of the committed
    register stays empty.
  - Neighbours: `test_baseline_runner.py`, `test_baseline_analyze.py`.
- [ ] **T053** (FR-024, FR-047) Plan of the first round. Needs T041, T052, T055. Files: `docs/quality/2026-12-24-first-comparison.md`. Written by `spec-author`.
  - As research R9, in its order: a small pilot that measures the size of the answers and how often two answers differ; the verdict for `sort`, Haiku 5.5 for Opus 5.5, without thinking, with the wrong guesses of T041 mixed in; then what still fits. For each: tasks, scores, margin,
    critical tasks, harmful version, number of pairs, the estimate, and **what the result will not show**.
  - Done when: a dry run with the stand-in provider goes through from start to verdict and its estimate fits into the limit. Send the plan to the owner; the build does not wait for an answer.
- [ ] **T054** (FR-025, FR-028, FR-046) Paid runs, **at most $5 for all of them together** (the owner, 2026-12-24). Open, no longer blocked. Needs T028, T041, T052, T053, T055, and **from the owner**: a key, or one per side, with limits that add
  up to $5. Agents never make, type or print a key.
  - `lab_gateway.py` (T028) learns the paid case here: only for a plan that T055 let through.
  - One pilot, one look at the result. The margin is that of question 2, unless the owner names another one before the run. Then records with `paired`, by the tool only. **The first record for a swap ships only
    after spec 006's T030**, so that a retired or dearer stand-in can never take its place.
  - Done when: the result says pass, fail or "not shown", with its pairs and its limits, on `dev`; no amount spent is in the repository; the keys are switched off.

## Phase 7: finish

- [ ] **T060** Documents: `docs/quality/zero-loss.md` (the rule, how to add a feature, how to renew a record; gathers the notes of T012 and T030), `CHANGELOG.md`, `README.md`. In plain words: which savings stop until they are proven. No spending figure.
- [ ] **T061** (Definition of done 5) Read back from the packed file: install it in an empty home, run the A1 corpus, the lock test and the answer test (A17) there. Needs every task of the smallest useful release below; run it again when the others have landed. File: `docs/quality/proofs/readback.md`.
- [ ] **T062** Review by someone who did not build it: tries to make an unproven feature act in ten ways. Then `/speckit-converge`.

## Which task covers what

| Requirement | Tasks | Requirement | Tasks |
|---|---|---|---|
| FR-001 | T001 | FR-016 | T021, T027 |
| FR-002, FR-003 | T010, T020 | FR-017 | T004, T042 |
| FR-004, FR-005 | T010, T014, T042 | FR-018 | T040, T041, T042 |
| FR-006 | T011, T017, T051 | FR-019 | T030, T031, T032 |
| FR-007 | T010 | FR-020 | T010, T014 (all such features sit behind the lock) |
| FR-008, FR-012 | T002, T005, T020 to T023 | FR-021 | T019, T031 |
| FR-009 | T002, T021 to T023 | FR-022 | T040, T041, T052 |
| FR-010 | T024 | FR-023 | T030, T031, T040 |
| FR-011 | T021, T022 | FR-024 to FR-027 | T028, T052 to T054 |
| FR-013, FR-014 | T003, T025, T029 | FR-028, FR-046, FR-047 | T053, T054, T055 |
| FR-015 | T010, T042, T043 | FR-029, FR-030 | T013, T030, T042 |
| FR-031 | T026 | FR-032 | T043 |
| FR-033 to FR-036, FR-038 to FR-040, FR-044 | T015 | FR-037, FR-042 | T018 |
| FR-041 | T017 | FR-043, FR-045 | T015, T016 |

**On the first day, side by side**: T043, T016, T001, T002, T004, T015, T026, T030, T040, T041, T055. None needs another, and no two of them share a file (T042 and T043 patch the same `app.py`: T043 first).

**After them**: T032 after T030. T005 after T002; T003's final run after T001, T002 and T005. T012, T014 and T028 after T010. T021, T022 and T023 after T005 (each writes its own files; records only through the tool, one after the other).

**One writer at a time**: `loss_proof.py`: T010, T024, T027. `features.py`: T011, T013, T017, and spec 008's T035 and T061. `more_layers.py`: T017 and spec 002's lane B. `tool_diet.py`: T016, T018, T019. `app.py`: patches only, T043, T042, then
spec 008's T011. `install.js`: T031. `zero-loss.md`: T001, T060.

**Smallest useful release**: T001 to T005, T010, T011, T014, T020, T025, T028, T029, T030, T031, T032, T040, T042, T043, T060, T061. With these nothing unproven acts, the request and the answer pass unchanged, and a fault in Cheaper no longer stops
a request. T016 beside them, so that evidence starts to grow. **After it**: T015, T017 and T018 before the first record of a feature that can miss; T041, T052 to T055 for the $5 round; T013, T019, T021 to T024, T026, T027.
