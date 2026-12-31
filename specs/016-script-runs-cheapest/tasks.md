# Tasks: Script runs on the cheapest model

**Rules.** Source, test and doc in one commit with explicit paths; land on `dev`, then test. Run only the named tests, by path, through heavy-run. Show each new test red without the change, and run its planted fault. Every test uses a temporary home and never the real `~/.claude` or `~/.cheaper`. No task may edit `app.py`, `router.py` or `model_switch.py`. The repository is public: no private paths, names or dollars spent.
`PL` = `cli/assets/plugin`, `GW` = `cli/assets/gateway`. **[P]** = can run beside the other [P] tasks of its phase; no two write the same file. Default owner: a `spec-implementer` agent per task; running tests goes to a test-runner agent.
**Landing order.** T001, T002 and T003 have one owner. T001 to T005 reach `dev` in **one push**, as one commit per task, T005 last: a changed plugin file without the new version and digest turns `cli/test/inject_tagline.test.js` red, and a new agent in the source that `AGENT_FILES` does not know makes `cheaper status` call a fresh plain install broken, and a hook without its registry row is on with no switch to turn it off. Until that push, each commit is kept safe on the lane's own branch on `origin`.

## Phase 1: text, agent, exception

- [x] **T001** (FR-001, FR-001a, FR-002 to FR-005, FR-007, FR-008, FR-008a, FR-012, FR-014) *high effort* The shared file with its standalone part, the agent and the recorded exception. Files: `PL/hooks/script_rule.js` (new), `PL/agents/cheaper-script-runner.md` (new), `cli/test/script_rule.test.js` (new), `cli/test/loss_policy_text.test.js`, `docs/quality/text-for-the-model.md` (a section for the instruction and what can be lost; the words "a default install now asks for none of them" under Why, the table's row on subagents, and "leaves one policy hook" under Upgrade are no longer the whole truth), `specs/007-zero-loss-compression/spec.md` (one line under FR-019 that names this exception), `docs/plugin/2026-12-29-script-runner.md` (new).
  - Test, text: the instruction at most 800 characters with either agent name, the two forms differ in the name only, one assertion per clause of FR-004; `OFF_LINE` at most 160; no versioned model id in either file.
  - Test, agent: the four fields exactly; tools are Bash and Read only; the description has the condition of FR-003; the body names all four result words, "never edit", "never diagnose" and what to do with a run longer than one shell call.
  - Test, cheapest: `representative.anthropic.cheap` in `GW/app/model_prices.json` is a haiku model, and no Anthropic model in the routing list has a lower input or output price.
  - Test, switch: a table over FR-007: kill switch with a stored `on`; stored on; stored off with the variable on; variable on, off and blank; Quality with and without a stored `on` and with the variable on; no file; damaged file by each of its five forms (not JSON, version 2, no `overrides`, `overrides` a list, `overrides` null), alone and with the variable on; unknown stored word; `profile.members` a list or null.
  - Test, table: `step` for every row of the table in plan section 1.
  - Test, standalone run: through a real node process with a temporary home, start, on, off and "once" as in T002; no agent file gives nothing; settings with the plugin enabled give nothing, with the plugin set to `false` or absent give the line; an event that is not JSON, one without a session id and a home that cannot be written give nothing and exit 0; a damaged state file counts as empty and the line is given; the 51st session drops the oldest; the state file has mode 0600 and holds no session id.
  - Test, exception: the instruction is in the scanned list and matches `smaller_model` and nothing else; removing the exception turns the test red; the agent's description matches no pattern; the same sentence placed in `router-policy.md`, in `THREAD_RULE` or in another agent fails.
  - Planted fault: `model: sonnet` in the agent; then a damaged features file read as on; then told = no on a resume with the switch off. A named test goes red each time. Neighbours: `cli/test/plugin_model_ids.test.js`, `cli/test/opus_offer.test.js`, `cli/test/rule_guard.test.js`.
  - Done when: they pass and the doc has what, why, limits and rollback.

## Phase 2: wiring (T004 and T005 start once T001 is written)

- [x] **T002** (FR-001a, FR-008, FR-008a, FR-009, FR-011) Plugin hook. Files: `PL/hooks/thrift.js`, `cli/test/script_rule_hook.test.js` (new), `cli/test/thrift_hooks.test.js` (`STARTED`, compared exactly in four places, gains the new line on purpose; `CHEAPER_SCRIPT_RUNNER` joins `ENV_KEYS`), `cli/test/rule_diet_hook.test.js` (its exact start text and `ENV_KEYS`, the same way), `cli/test/thrift_budget.test.js` (a budget for the instruction; it pins none today).
  - Test: the line names `adaptive-model-router:cheaper-script-runner`, built from `name` in `plugin.json` and in the agent file, so a rename turns it red; default gives the line once at start and never at the next prompt; start by resume, clear, compact and fork gives it again; a first prompt with no start before it gives it **once**, not twice; on in a running session gives it once; off gives `OFF_LINE` once, then nothing; told, off, then a resume or a compaction gives `OFF_LINE` at the next prompt, and after `clear` nothing; no state folder, a state folder that cannot be written and an event without a session id give the policy and no line; off from the start equals the output of the same hook with the shared file removed, byte for byte, for every start source; shared file missing, or one that throws, keeps the other lines; Quality profile without a choice gives nothing.
  - Planted fault: drop the `scriptTold` record; then reset it on a resume; a named test goes red each time. Neighbours: `cli/test/block_handover.test.js`, `cli/test/spend_notices.test.js`, `cli/test/plan_gate.test.js`, `cli/test/mcp_diet_hook.test.js`, `cli/test/rule_compact_hook.test.js`.
  - Done when: they pass.
- [x] **T003** (FR-015) Plugin version and texts; same owner as T002, right after it, in the shared push. Files: `PL/.claude-plugin/plugin.json` (next free version; description as in plan section 9), `PL/.claude-plugin/content-manifest.json` (old version and digest into `published`, new digest, file count 17 to 19), `PL/README.md` (the two sentences near the top that say nothing moves to a smaller model unasked, the "Three ready-made" agents row, and the switch).
  - Test: `cli/test/inject_tagline.test.js`, `cli/test/loss_policy_text.test.js`.
  - Done when: they pass on the tree merged with `origin/dev`.
- [x] **T004** [P] (FR-010 to FR-012) *high effort* Plain install, uninstall, freshness, state listing. Files: `cli/src/install.js`, `cli/src/paths.js`, `cli/src/uninstall.js`, `cli/src/freshness.js`, `GW/app/stores.json` (rows for `script_rule.js`, `script-rule.json` and `agents/cheaper-script-runner.md`), `cli/test/script_rule_install.test.js` (new), `cli/test/install.test.js` (its upgrade test from 0.4.2 compares the full list of commands at both events, so it changes on purpose; the 0.4.2 policy entry must still go), `cli/test/freshness.test.js` (its hand-built full install gains the two commands and the file).
  - Test, install: default parts into an empty home give the agent, the file and exactly one entry per event; a second run changes nothing; a user's own hooks and agents stay; a path with a space works; the Windows command is checked through an injected platform; with no `node` on the path the policy command still prints the policy.
  - Test, run: the two wired commands, taken from the settings file and run through a shell, give the instruction, the withdrawal and nothing as T001 pins them.
  - Test, plugin after plain: entries, hook file, state file and agent copy are gone; the plugin's line alone remains. Test, plain after plugin: both hooks run for one start and one prompt, and the line comes once, from the plugin; with the plugin set to `false` in the settings it comes once, from the standalone hook.
  - Test, uninstall: nothing is left, also when only the hook file or the state file remained. Test, no unlisted file: `stores.unlisted` is empty after a **plain** install and one run of both commands, and names a planted file. (`cli/test/stores.test.js` installs with the plugin, which drops the standalone parts, so it cannot see these files.) Test, freshness: a missing command, a changed file and a missing agent are each reported with the command that repairs it.
  - Planted fault: recognise only the policy command in `isCheaperHookEntry`; then leave out the check for the enabled plugin. The "one entry", "nothing left" and "plain after plugin" tests go red. Neighbours: `cli/test/uninstall_residue.test.js`, `cli/test/rule_compact_install.test.js`, `cli/test/stores.test.js`, `GW/tests/test_stores_listed.py`.
  - Done when: they pass on a tree merged with T003, which is then pushed as one. No file under `PL` is edited here.
- [x] **T005** [P] (FR-006, FR-007, FR-013, FR-014) Registry row and release gate. Files: `GW/app/features.py`, `docs/release/feature-exceptions.json` (id, reason, owner's words, date), `GW/tests/test_script_runner_feature.py` (new), `GW/tests/test_features.py` (`ON_BY_DEFAULT`), `GW/tests/test_features_api.py`, `GW/tests/test_profiles_api.py`, `GW/tests/test_release_feature_gate.py`, `GW/tests/fixtures/features_payload_profile.json` (rewrite with `CHEAPER_WRITE_PROFILE_FIXTURE=1`; totals go up by one), `CHANGELOG.md`, `README.md` (the "Three tiered sub-agents" row and the switch). In `features.py`, `_state_of` and the `source` line of `describe()` take the new id beside `rule_compact` (plan section 7).
  - Test: on by default, two states, no tier, editable, client side; summary at most 400 and proof at most 600 characters, with "Claude Code", "main session", "not measured" and "can ignore"; for each case in T001's switch table `state` in `describe()` and `isOn` of `script_rule.js` through node are equal, and the table has at least 20 cases with both answers in it; a blank variable shows source `default`; Quality holds it off and a stored `on` wins; every other row's state is unchanged.
  - Planted fault: remove the entry in `feature-exceptions.json`; then the id in `CLIENT_SIDE`; then the id beside `rule_compact` in `_state_of` (the kill-switch case goes red). Neighbours in `GW/tests/`: `test_rule_compact_feature.py`, `test_attribution_classes.py`, `test_every_feature_conformance.py`; `cli/test/features_groups.test.js`, `cli/test/profile_dashboard.test.js`, `cli/test/profile_cmd.test.js`. The copy `cli/test/fixtures/features_payload_profile.json` was already behind the gateway's (351 against 360 features on 2026-12-30) and no test compared them. Fixed 2026-12-30: the copy was refreshed and `cli/test/profile_cmd.test.js` now fails when the two differ. `tests/e2e/features-tab.spec.js` (Playwright): one more switch is on, and it checks the height of the tab and at most ten features on.
  - Done when: they pass.

## Phase 3: whole change

- [x] **T006** (FR-001 to FR-015, with FR-001a and FR-008a) Run the union of the tests named above on one merged commit, then a baseline of any red one at the commit before T001. Files: `docs/plugin/2026-12-29-script-runner.md` (results). Test: `cli/test/script_rule.test.js` and all others named in T001 to T005.
  - Done when: every new test passes, and each remaining red one has the same name and line in the baseline, or is fixed.
- [x] **T007** (FR-016) Proof that the decide path is untouched. Files: `docs/plugin/2026-12-29-script-runner.md`. Test: N/A (a diff check, no behaviour): `git diff --stat` of each commit of this feature over `app.py`, `router.py` and `model_switch.py` in `cli/assets/gateway/app/`.
  - Done when: it lists nothing, with a control path in the same command that does list `features.py`.

## Phase 4: live proof and local release

- [ ] **T008** (FR-001 to FR-004, FR-008; SC-001 to SC-006) Real sessions in a scratch repository with its own configuration folder. Files: `docs/plugin/2026-12-29-script-runner.md` (results). Test: `cli/test/script_rule_hook.test.js` against the installed copy, then by hand:
  - A made-up suite that prints over 8 KB: one passing run, one with 3 planted failures, one log readback, one small command. Then the same three with the switch off, and a switch-off in a running session.
  - First write down the agent's name as Claude Code lists it, for the plugin and for a plain install, and compare it with the line. The configuration folder and `~/.cheaper` are temporary, so that the owner's switch and profile stay as they are.
  - Record per run: helper used or not, its model and first-call input tokens (through Cheaper's own reader, numbers only), its answer against the planted truth, `git status --porcelain` before and after, seconds, and whether it ran in the background, had both its tools and asked for a permission.
  - One command that runs longer than ten minutes: the answer is the true result or UNKNOWN with the log path, never PASS. One told session closed, switched off and resumed: the withdrawal comes at its next prompt. One run with the session's requests going through a sandbox gateway, or `unverified` with the reason.
  - Repeat one run with the plugin replaced by a plain install. If `omitClaudeMd` has no effect in a plugin agent, or the first call is over 50,000 tokens, stop and correct the design before T009.
  - Uses the owner's normal Claude plan; keep it to about ten short sessions. No paid API key.
  - Done when: SC-001 to SC-006 each have a result or `unverified` with the reason.
- [ ] **T009** (SC-008) Install on the owner's Mac from the exact landed commit, as `docs/release/2026-12-26-local-install-from-dev.md` describes. Files: `docs/plugin/2026-12-29-script-runner.md` (readback). Test: `tests/e2e/acceptance` (count its files first; it is the clean-install proof).
  - Note what else the install touches: it always continues into the savings-line blocks of the other tools (that document, "What the install changed").
  - Steps: note the present version, `code_sha` and a hash of `~/.cheaper/features.json`; `cheaper install cli gateway plugin`; `cheaper gateway restart`.
  - Readback: installed plugin version equals source; `GET /api/v1/features` has `script_runner`; `code_sha` changed; `cheaper doctor` 0 failing; a new session shows the line once.
  - The Quality profile is active there and holds the switch off. Store an explicit `on` through the Features tab or route (not by editing the file), read it back, tell the owner how to undo it. The owner's own `test-runner` rule may stay: the text gives way to it.
  - Screenshots of the row and its neighbour, light and dark, at desktop and phone width; open and compare; keep them outside git and note their folder.
  - Done when: each readback is written down.
- [ ] **T010** (SC-008) Desktop app. Repository `cheaper-desktop`, no source change expected; the build bundles this repository's `cli`. Files: `cheaper-desktop/package.json` and lockfile (version only), `cheaper-desktop/docs/` release note. Test: `cheaper-desktop/scripts/verify-bundle.js` (its own test script; that repository has no `tests/` folder), `cheaper-desktop/scripts/test-features.js`, `cheaper-desktop/scripts/test-electron-support.js`.
  - Build from a clean checkout beside the T009 commit (`npm run dist:mac`, never published), replace `/Applications/Cheaper.app` in place, no backup copy.
  - Readback: bundled `features.py` has the row; Electron version; the app starts and stays up for a minute; its Features view shows the row, with a screenshot. The old note "Electron 31.7.7 is killed at launch" is stale; if 45.8.2 is killed too, record the macOS message and stop.
  - Done when: the readback is written down, or the blocker with its evidence.

## Phase 5: public release (blocked: owner)

- [ ] **T011** (SC-008) npm package `cheaper`. **Needs from the owner**: the explicit go-ahead to publish, and a login on this Mac or an `NPM_TOKEN` secret in the repository. Files: `cli/package.json` (new version; 0.4.2 is taken; 0.5.0 is proposed by `docs/release/2026-12-15-npm-readiness.md`), `CHANGELOG.md`, `docs/release/2026-12-29-npm-release.md` (new). Test: `cli/test/install.test.js` against the packed file: `npm pack`, install it into an empty prefix and home, `cheaper install`, then the readback of T009.
  - Before: Linux and Windows CI green on the exact commit (the last three Linux runs were red); the open points of the readiness doc (README, licence, `repository` field) closed or accepted by the owner; the release note lists that all unreleased work of specs 001 to 015 goes out too.
  - After: `npm view cheaper version` and `npx cheaper@latest --version` in an empty home give the new number; the row is on; a plain install gives the line once.
  - Everything that does not need the owner (version, notes, packed-file test) is done first.
  - Done when: the readback is written down. Other deploys: N/A (no hosted service or web source changes).

| Requirement | Task | Requirement | Task |
|---|---|---|---|
| FR-001, FR-001a, FR-002 to FR-005 | T001, T002, T008 | FR-013 | T005 |
| FR-006, FR-007 | T001, T005 | FR-014 | T001, T005 |
| FR-008, FR-008a, FR-009, FR-011 | T001, T002 | FR-015 | T003 |
| FR-010 to FR-012 | T001, T002, T004 | FR-016 | T007 |
| SC-001 to SC-006 | T008 | SC-007 | T007 |
| SC-008 | T009, T010, T011 | | |

## Where each task stands (2026-12-30, Fable review; brought up to date the same day after the install of plugin 0.5.46)

A box is ticked only where the feature doc or CI shows everything its task asks, the planted faults included. "CI" is
the run at `fe175fcd` (plugin 0.5.35): every step ran and passed, and the tests of this feature were read by name. Detail:
[reviews/fable-checklist.md](reviews/fable-checklist.md). T008 and T009 rest on the last two sections of the feature
doc, "Install from `e5ba526b`" and "Checks after the install". Of the max review's findings, M12 and, since
later on 2026-12-30, M11 (`install.js`) are fixed. M16 (`thrift.js`, spec 012) is not: it went to the thread that holds
`thrift.js`. It is older than this feature and belongs to no task here.

| Task | Stands | Why |
|---|---|---|
| T001, T002, T004 | done | Files landed, their tests pass in CI and the doc is written. The planted faults (`reviews/mutations.js`) ran at `960dc9d4`: 23 of 23 killed, the seven of these tasks among them (run by the coordinating thread, recorded in the feature doc). |
| T005 | done | Files landed and its tests pass in CI. Its three planted faults (`reviews/mutations_t005.py`) ran at `1686414b` on a remote Mac: 3 of 3 killed, 19 tests green without them. |
| T003 | done | Version, digest and texts landed; `inject_tagline.test.js` and `loss_policy_text.test.js` pass in CI on the merged tree. |
| T006 | done | Whole CLI, gateway and browser suites passed in CI on one merged commit; nothing red was left to compare with a baseline. |
| T007 | done | No commit since the first of this spec touches the three files; the control path lists `features.py`. |
| T008 | open | Done since the review, with the body of plugin 0.5.46 and the helper named by hand: a passing run, one with 3 planted failures, a log readback, and a command of eleven minutes (first `UNKNOWN` with the log path, never `PASS`; the true result once it ended). Missing: SC-001 and the first half of SC-003 (no live model run in which a session chooses was possible); a real model after a plain install; a told session closed, switched off and resumed with a real model. |
| T009 | open | Installed from `e5ba526b`; read back: plugin 0.5.46 as in the source, `script_runner` on in the features route, `cheaper doctor` 0 failing, screenshots opened, the line once from the installed hook called directly. Missing: the acceptance tests have not passed (a remote run failed because the browser was missing there; a rerun is queued, result unknown); the line in a real new session; a changed `code_sha` (the earlier value was not noted). |
| T010 | open | The installed desktop app is still 0.4.1; its build is queued. No readback yet. |
| T011 | blocked: owner | Waits on the owner's go-ahead to publish and a login or token. |
