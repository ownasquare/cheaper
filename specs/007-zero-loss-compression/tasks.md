# Tasks: Zero quality loss

**From**: [spec.md](spec.md), [plan.md](plan.md), [inventory.md](inventory.md)

**Goal**: with Cheaper the result is no worse than without it, and nothing unproven acts. **Why**: the owner's words at the top of the spec. **Who, scope**: see the spec. **Where**: this repository only.

**Current state**: nothing of this is built. **Accepted when** tests A1 to A13 of the spec pass on one commit of `origin/dev`. **Done when** the spec's "Definition of done" holds, T054 apart, which waits for the owner.

## Rules for every task

- **Who builds**: `spec-implementer` (Sonnet, medium; *high* where marked). Tests only: `test-runner`. A failure goes back to the implementer.
- **Test first.** Write the test, run it on the code before the change, keep the output that shows it fail, then build. The commit message names that failure.
- **Run** through `/Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py -- <command>` with explicit test files. Never a whole folder.
- **One commit** holds source, test and document. Push to `dev`, never by force. Own sparse worktree per task, removed afterwards.
- **[P]** may run beside other [P] tasks of the same phase: they share no file. Tasks without it run alone in their phase.
- No session transcript, no paid request, no spending figure, no change to `specs/005` or `specs/006`.
- **Done** always also means: the listed tests pass, the neighbours named in the task still pass, `git log origin/dev` shows the commit.

`GW` = `cli/assets/gateway`. `T/` = `GW/tests/loss/`.

## Phase 1: know what we have

- [ ] **T001** (FR-001) *high* Check the class of all 351 entries and the outside ids at the code. Files: `GW/app/loss_classes.json` (new), `GW/tests/test_loss_classes.py` (new), `docs/quality/zero-loss.md` (new).
  - Start from inventory.md. For each row read the module's edit function. Where the inventory is wrong, correct it in T003, and list the change in the document.
  - Test: every registry id and outside id has exactly one known class; no class for an unknown id; an unknown class name is refused; `added` and `user_choice` are used only for ids outside the registry. Planted: remove one id.
  - Done when: the test passes and the document says how many rows changed class.
- [ ] **T002** [P] (FR-008, FR-009, FR-011, FR-012) *high* Corpus, checks and planted faults. Files: `T/corpus.py`, `T/checks.py`, `T/faults.py`, `T/test_checks.py` (all new).
  - Each language, format and text case of FR-008 and "Edge cases"; sizes 0, 1 byte, 60,000 and 60,001 characters, 1 MB, 5 MB; a fixed seed; a digest of the corpus.
  - Test: each of the four checks passes on an unchanged pair and fails on each planted fault; an edit on a line that occurs twice is caught; the corpus has at least 50 cases per class of
    input; two builds give the same digest. Neighbour: none.
  - Done when: each planted fault, removed one at a time, turns its named test red.
- [ ] **T003** [P] (FR-013) Permanent inventory tool. Files: `scripts/loss_inventory.py` (new), `GW/tests/test_loss_inventory.py` (new), `inventory.md` in this folder.
  - It loads the registry, switches each feature on alone over the bodies of T002 and writes the table. `--check` exits 1 if the committed table differs. Needs T001 and T002 for its final run.
  - Test: a fake extra feature makes `--check` fail; the count equals `len(features.FEATURES)`.
  - Done when: `--check` passes on `dev` and the row "the probe did not make it act" is empty, or each such feature is named with the reason.
- [ ] **T004** [P] (FR-017) `wire_exact.py`. Files: `GW/app/wire_exact.py`, `GW/tests/test_loss_wire_exact.py` (new).
  - As plan section 5. Not connected yet; T042 does that.
  - Test: nothing changed gives the same object; the three cases of research R2 give `exact` = false; model changed only: all other values equal, over the corpus; an error gives `raw`; 1 MB
    within 5 ms at the 95th percentile.

## Phase 2: the lock

- [ ] **T010** (FR-002 to FR-005, FR-007) *high* The lock. Needs T001. Files: `GW/app/loss_proof.py`, `GW/app/loss_proofs.json` (empty list), `GW/app/layer_kit.py`, `GW/tests/conftest.py`,
  `GW/tests/test_loss_lock.py`. After spec 005's T001 (`conftest.py`).
  - First list every reader of a switch in `GW/app` (plan section 2) and add the test that fails on a new one.
  - As plan section 2. Do not land it before T020 is ready: land both in one push, so that a `hoist` switched on by hand goes on working.
  - Test, without the exemption, in a separate process: for one feature per class, `on` by default, profile, screen, file, environment and header gives `shadow`; the seven of A3 never give `on`; a
    record with a wrong digest, class, version or a damaged file gives `shadow`; `CHEAPER_LAYERS_DISABLE` gives `off`; `guard` returns the same object when nothing changes; the error path is
    guarded; the package holds no line that sets the exemption.
  - Neighbours: `test_layer_kit.py`, `test_features.py`, `test_features_api.py`, `test_profiles_store.py`, `test_more_layers.py`, `test_layers_endpoint.py`, `test_tool_diet.py`.
  - Done when: a gateway with every environment variable at `on` sends the corpus unchanged, apart from features with a record.
- [ ] **T011** (FR-006) Say it. Needs T010. Files: `GW/app/features.py`, `GW/tests/test_loss_listing.py` (new), `docs/feature-toggles/2026-12-21-features-tab.md`.
  - `describe()` gives each feature `loss: {class, proven, missing, limits}` and the state it really runs in. `set_state(..., "on")` without permission returns `not_proven` and writes nothing.
  - Test: both, plus an old file that holds `on`: listed as watching, file untouched. Neighbours: `test_features.py`, `test_features_api.py`, `cli/test/html.test.js`.
- [ ] **T012** [P] (SC-006) Time. Needs T010. Files: `GW/tests/test_loss_latency.py` (new). Marked `wallclock` as spec 005 defines. At most 5 ms at the 95th percentile for 1 MB with all
  features asked for. Done when: the figure is in `docs/quality/zero-loss.md`.
- [ ] **T013** (FR-029, FR-030) Profile gate. Needs T011. Files: `GW/app/profiles.py`, `GW/app/features.py`, `GW/tests/test_profiles_loss.py` (new), `GW/tests/fixtures/profile_known_answer.json`,
  `GW/tests/fixtures/features_payload_profile.json`, `cli/test/fixtures/features_payload_profile.json`, `docs/feature-toggles/2026-12-22-savings-profiles.md`.
  - Test: set every fact to `measured_real_traffic` and every reviewer to `on` (finding P4): no profile holds a feature without a record; `budget` and `structured_output` leave Speed's waiting list;
    `hoist` and `delta` wait in Quality and Balanced. Do not change names, captions or the store.
  - Neighbours: `test_profiles.py`, `test_profiles_api.py`, `test_profiles_store.py`, `test_profile_transitions.py`, `cli/test/profile_cmd.test.js`, `cli/test/profile_dashboard.test.js`.
- [ ] **T014** [P] (FR-004) The settings read elsewhere. Needs T010. Files: `GW/app/layers.py`, `GW/app/constrained_decode.py`, `GW/tests/test_loss_lock_other.py` (new).
  - `trim` acts only with a record; `terminate_shadow` and `constrain` go on watching. Test: `CHEAPER_LAYER_TRIM=1` adds no `context_management`. Neighbours: `test_layers.py`, `test_layer_seam.py`,
    `test_constrained_decode.py`.

## Phase 3: prove by program

- [ ] **T020** (FR-008, A5) *high* `same`: `hoist`, `delta`, alone and together. Needs T002. Files: `scripts/loss_proof_run.py` (new), `T/test_loss_same.py` (new), `GW/app/loss_proofs.json`,
  `docs/quality/proofs/`.
  - `hoist` turns a system string into one text block; allow exactly that. Also cover: a client with its own marks, four marks already there, thinking, empty text, a tool with its own mark.
  - Test: planted faults (one changed letter, a moved mark on another block, a fifth mark) fail. Neighbours: `test_hoist.py`, `test_delta_context.py`, `test_cache_prefix.py`.
  - Done when: both have a record, or a named reason why not. If `hoist` fails, tell the owner: it is on in the maintainer's own settings.
- [ ] **T021** [P] (FR-011, FR-016, A6) *high* `recoverable`, whole results: `ast_diff`, `diff_context`, `var_elision`, `dup_line`, `result_hash`, `tool_result_reuse`, `error_template`, `schema_delta`.
  Needs T002. Files: `T/rebuild_results.py`, `T/test_loss_recoverable.py`.
  - One rebuild function per feature that reads only the sent request. Test: rebuild, edit check, planted wrong pointer, a base that `context_management` clears, a restart in mid-conversation.
  - Done when: each has a result file saying "B passed, D missing", or "failed" with the smallest failing case. **None gets a record that lets it act**: D is missing.
- [ ] **T022** [P] (FR-011) `recoverable`, pointers in user text: the repeat and prose families (`RepeatLayer`, `UniqueRepeatLayer`, `TextLayer` and their variants) and `substring_hoist`. Needs T002. Files:
  `T/rebuild_pointers.py`, `T/test_loss_pointers.py`. As T021. Known doubts to test: `template_specialize` and `boilerplate_extract` compare after joining spaces; a masked receiver name.
- [ ] **T023** [P] (FR-009, A4) `rewritten` and `lossy`: a verdict, no repair. Needs T002. Files: `T/test_loss_edit_safety.py`, `T/test_loss_rewritten.py`, `docs/quality/proofs/rewritten.md`.
  - Run `equal_program` and `edit_safe` over all 130 and 16. Test: `type_strip` must fail the edit check; `comment_strip` must fail `equal_program` on its comments.
  - Done when: the document has one line per feature: what differs, and whether D is worth asking for. Recommend removal only through spec 002's list.
- [ ] **T024** (FR-010) Pairs. Needs T020 to T022. Files: `T/test_loss_together.py`, `GW/app/loss_proof.py`. Only combinations named in both records act together; else the first in run order.
- [ ] **T026** [P] (FR-031, A13) The slow folds. Files: `GW/app/seq_fold.py`, `GW/app/container_fold.py`, `GW/tests/test_fold_time_bound.py` (new), `docs/infra-savings/2026-12-21-seq-fold-engine.md`, `docs/infra-savings/2026-12-21-batch4-containers-built.md`.
  - Open today (research R7): `set_add_collapse`, `set_clear_collapse`, `dict_clear_collapse`, `dict_update_collapse`, `reverse_collapse`, `pop_collapse`, and the 20 layers on `container_fold`. Already bounded: `append_collapse`,
    `insert_collapse`, `discard_collapse`, `clear_collapse`; leave their files alone.
  - Fix it in the two engines: check each fold on its own part and the whole block once at the end, or leave a too costly block whole, as `append_collapse` does. The choice may depend on the block only, **never on the
    clock**, so that the same block always gives the same output.
  - Test, for all 30 layers, with blocks of many short runs up to 60,000 characters: added time at most **200 ms** (marked `wallclock` as spec 005 defines), and beside it a test that does not depend on the computer: twice the size
    parses at most three times the characters. The test must fail on today's code for the 26. Small blocks give the same output as before.
  - Then run the same two tests over every other `code` layer and name any that fail. Neighbours: `test_seq_fold_layers.py`, `test_append_collapse.py`, `test_insert_collapse_spec.py`, `test_discard_collapse_spec.py`,
    `test_clear_collapse_spec.py`, `test_b4_containers.py`.
- [ ] **T025** (FR-013, FR-014, A1, A7) *high* The release check. Needs T003, T010, T013, T020. Files: `scripts/loss_gate.py`, `GW/tests/test_loss_gate.py`, `GW/tests/test_loss_default_wire.py`,
  `.github/workflows/ci.yml` (one named step; after spec 005's T001, T003, T020).
  - Test: a planted case for each reason in FR-013 gives exit 1 and names it; a clean tree gives 0; the default gateway, through `scripts/scorecard/strict_provider.py`, sends the corpus unchanged.
  - Hand `--export` to spec 005's T011, and this verdict to its T012: **`tool_diet` has not passed; its default becomes `shadow`** (owner question 3).
  - Done when: CI shows the step green on `dev` and red on a test branch with a planted feature.

## Phase 4: what people get today

- [ ] **T030** [P] (FR-019, A10) The text for the model. Files: `cli/assets/plugin/hooks/context/router-policy.md`, `hooks/thrift.js`, `hooks/hooks.json`, `skills/*/SKILL.md`, `agents/*.md`,
  `.claude-plugin/plugin.json`, `.claude-plugin/content-manifest.json` (all under `cli/assets/plugin/`), `cli/test/loss_policy_text.test.js` (new), `docs/quality/zero-loss.md`.
  - As plan section 7. Keep the savings line and the escalation of risky work word for word.
  - Test: the default texts hold none of a list of requests for less (fewest words, line ranges not whole files, lower effort, Haiku or Sonnet for subtasks, drop tool output); the summary guide is empty unless chosen; a
    planted sentence fails. Neighbours: `thrift_hooks`, `thrift_budget`, `inject_tagline`, `freshness` (`cli/test/*.test.js`).
- [ ] **T031** (FR-019, FR-021) Install. Needs T030. Files: `cli/src/install.js`, `cli/test/install.test.js`, `README.md`.
  - The `hook` component adds its text at session start only, and an update removes the old entry. The tool-diet component names the servers and asks; without a terminal it does nothing and says so. **This
    changes a decision of the owner's: hold this half until question 3 is answered.** Test: both, and an upgrade from 0.4.2.
  - The limits that a person sets (FR-023) say in one sentence what gets lost: also `cli/src/compaction.js` and `cli/test/compaction.test.js`.

## Phase 5: model swaps

- [ ] **T040** [P] (FR-018, FR-022, A9) *high* `route_evidence.py`. Files: `GW/app/route_evidence.py`, `GW/tests/test_route_evidence.py` (new), `docs/model-routing-installer/2026-12-24-route-evidence.md`.
  - As plan section 6. It takes a decision and gives one back; it never raises; an error gives the user's model.
  - Test: no records: every other model in a table of asked and chosen models becomes the asked one, for all paths named in the plan, Opus 5.6 to 5.5 included; an upgrade is not touched; a valid record permits exactly its own
    row; an ended record, another effort, an unclear task type, a tool loop: refused; the note never counts as a saving.
- [ ] **T041** [P] (FR-022) Measure the choice of task type. Files: `GW/app/task_class.py`, `GW/tests/fixtures/task_types.json` (at least 300 made-up, labelled requests, 40 or more per type, some in other languages),
  `GW/tests/test_task_type_accuracy.py`.
  - Adds `office`. Reports hits and misses per type, against always guessing the most common type. A type under 95% right (`proposed`) may not be used for a swap.
  - The labels are written by someone who does not see the patterns. Neighbours: `test_task_class.py`, `test_output_budget.py`.
- [ ] **T042** (FR-015, FR-017, FR-018) *high* Connect both. Needs T004, T010, T040. **A patch for the router's owner**, not a commit. Files: `docs/quality/2026-12-24-app-seam.patch` and its note; target `GW/app/app.py`;
  tests `GW/tests/test_loss_seam.py`.
  - `messages`, `chat_completions`, `_provider_call`, both Meta paths, `success_bias`, triage and Grok effort call `route_evidence`; both `json.dumps` calls become `wire_exact.encode`.
  - Test on a copy with the patch: a request for Opus reaches the stand-in provider as Opus, with the client's bytes; Meta gets `thinking` or no request; `x-router-bypass` as before.
  - Agree the order with spec 006's patches for the same file (its T022, T030 to T032).
  - Neighbours: `test_app.py`, `test_router.py`, `test_layer_seam.py`, `test_providers.py`, `test_app_meta_wiring.py`, `test_success_bias_seam.py`; `node cli/scripts/check-policy-parity.js --check`.
  - Done when: the owner of the router has applied it and the tests pass on `dev`.

## Phase 6: compare, then stop

- [ ] **T050** [P] (FR-022) Check the sources of research R3 page by page: figure, effort, model version, date. Files: `specs/007-zero-loss-compression/research.md`. Written by `spec-author`. Done when: each figure is confirmed or struck out.
- [ ] **T051** [P] (FR-006, FR-026) Screens. Needs T011. Files: `GW/app/dashboard.html`, `cli/src/attribution_render.js`, `cli/test/loss_screen.test.js` (new). "Watching: not proven yet", with the class and the missing proof behind an
  info button. Reuse the present styles. Spec 008 also changes `dashboard.html` (its T030 sets the order): whoever comes second builds on the landed work. Proof: Playwright pictures, light and dark, wide and narrow, looked at.
- [ ] **T052** [P] (FR-024, FR-025, FR-027, A12) *high* The comparison tool. Files: `scripts/baseline/loss_paired.py`, `scripts/baseline/loss_tasks/` (made-up tasks), `GW/tests/test_loss_paired.py`.
  - Test with the stand-in provider only: a planted harm of 5 points fails; no harm with enough pairs passes; too few pairs is "not shown", never "passed"; one lost critical task fails; a changed plan file is refused; without the
    confirmation flag nothing is sent.
- [ ] **T053** (FR-021, FR-024) Plan of the first round. Needs T041, T052. Files: `docs/quality/2026-12-24-first-comparison.md`. For `tool_diet` (with tasks that need the tool and do not name it) and Sonnet for Opus on office work: tasks, scores,
  margin, a pilot of 100 pairs to measure *d*, number of pairs, time. **Send it to the owner. Nothing runs.**
- [ ] **T054** (FR-028) Paid runs. **Blocked**: needs the owner's word (questions 2 and 5). Then records with `paired`, by the tool only.

## Phase 7: finish

- [ ] **T060** [P] Documents: `docs/quality/zero-loss.md` (the rule, how to add a feature, how to renew a record), `CHANGELOG.md`, `README.md`. In plain words: which savings stop until they are proven. No spending figure.
- [ ] **T061** (Definition of done 5) Read back from the packed file: install it in an empty home, run the A1 corpus and the lock test there. Needs all of phases 1 to 5. File: `docs/quality/proofs/readback.md`.
- [ ] **T062** Review by someone who did not build it: tries to make an unproven feature act in ten ways. Then `/speckit-converge`.

## Which task covers what

| Requirement | Tasks | Requirement | Tasks |
|---|---|---|---|
| FR-001 | T001 | FR-016 | T021 |
| FR-002, FR-003 | T010, T020 | FR-017 | T004, T042 |
| FR-004, FR-005 | T010, T014, T042 | FR-018 | T040, T042 |
| FR-006 | T011, T051 | FR-019 | T030, T031 |
| FR-007 | T010 | FR-020 | T010, T014 (all such features sit behind the lock) |
| FR-008, FR-012 | T002, T020 to T023 | FR-021 | T025, T031, T053 |
| FR-009 | T002, T021 to T023 | FR-022 | T040, T041, T052 |
| FR-010 | T024 | FR-023 | T031, T040 |
| FR-011 | T021, T022 | FR-024 to FR-028 | T052 to T054 |
| FR-013, FR-014 | T003, T025 | FR-029, FR-030 | T013, T030, T042 |
| FR-015 | T010, T042 | FR-031 | T026 |

**At the same time**: T002 and T004 beside T001; T003's code too, its final run after them. After T010: T012 and T014. After T002: T021, T022, T023 (each writes its own files; records only through the tool, one after the other).
T026, T030, T040 and T041 need nothing from phase 2 and can start on the first day.

**Smallest useful release**: T001, T002, T010, T011, T020, T025, T030, T040, T042. With these, nothing unproven acts.
