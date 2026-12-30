# Tasks: Script runs on the cheapest model

**Rules.** Source, test and doc in one commit with explicit paths; land on `dev`, then test. Run only the named tests, by path, through heavy-run. Show each new test red without the change, and run its planted fault. Every test uses a temporary home and never the real `~/.claude` or `~/.cheaper`. No task may edit `app.py`, `router.py` or `model_switch.py`. The repository is public: no private paths, names or dollars spent.
`PL` = `cli/assets/plugin`, `GW` = `cli/assets/gateway`. **[P]** = can run beside the other [P] tasks of its phase; no two write the same file. Default owner: a `spec-implementer` agent per task; running tests goes to a test-runner agent.
**Landing order.** T001, T002 and T003 have one owner and reach `dev` in **one push**: any changed plugin file without the new version and digest turns `cli/test/inject_tagline.test.js` red. T004 and T005 are written beside them and pushed after them, T005 last, so the list never shows a switch that does nothing.

## Phase 1: text, agent, exception

- [ ] **T001** (FR-001, FR-001a, FR-002 to FR-005, FR-007, FR-012, FR-014) *high effort* The shared file with its standalone part, the agent and the recorded exception. Files: `PL/hooks/script_rule.js` (new), `PL/agents/cheaper-script-runner.md` (new), `cli/test/script_rule.test.js` (new), `cli/test/loss_policy_text.test.js`, `docs/quality/text-for-the-model.md`, `specs/007-zero-loss-compression/spec.md` (one line under FR-019 that names this exception), `docs/plugin/2026-12-29-script-runner.md` (new).
  - Test, text: the instruction at most 800 characters with either agent name, the two forms differ in the name only, one assertion per clause of FR-004; `OFF_LINE` at most 160; no versioned model id in either file.
  - Test, agent: the four fields exactly; tools are Bash and Read only; the description has the condition of FR-003; the body names all four result words, "never edit" and "never diagnose".
  - Test, cheapest: `representative.anthropic.cheap` in `GW/app/model_prices.json` is a haiku model, and no Anthropic model in the routing list has a lower input or output price.
  - Test, switch: a table of the seven cases of FR-007, plus an unknown stored word.
  - Test, standalone run: through a real node process with a temporary home, start, on, off and "once" as in T002; no agent file gives nothing; a bad event, a read-only home and a damaged state file give nothing and exit 0; the 51st session drops the oldest; the state file has mode 0600 and holds no session id.
  - Test, exception: the instruction is in the scanned list and matches `smaller_model` and nothing else; removing the exception turns the test red; the agent's description matches no pattern; the same sentence placed in `router-policy.md`, in `THREAD_RULE` or in another agent fails.
  - Planted fault: `model: sonnet` in the agent; then a damaged features file read as on. A named test goes red each time. Neighbours: `cli/test/plugin_model_ids.test.js`, `cli/test/opus_offer.test.js`, `cli/test/rule_guard.test.js`.
  - Done when: they pass and the doc has what, why, limits and rollback.

## Phase 2: wiring (T004 and T005 start once T001 is written)

- [ ] **T002** (FR-008, FR-009, FR-011) Plugin hook. Files: `PL/hooks/thrift.js`, `cli/test/script_rule_hook.test.js` (new), `cli/test/thrift_budget.test.js` (the measured size, if it is pinned).
  - Test: the line names `adaptive-model-router:cheaper-script-runner`, built from `name` in `plugin.json` and in the agent file, so a rename turns it red; default gives the line once at start and never at the next prompt; start after resume, clear and compact gives it again; on in a running session gives it once; off gives `OFF_LINE` once, then nothing; off from the start equals the output of the same hook with the shared file removed, byte for byte; shared file missing keeps the other lines; Quality profile without a choice gives nothing.
  - Planted fault: drop the `scriptTold` record; the "once" test goes red. Neighbours: `cli/test/thrift_hooks.test.js`, `cli/test/block_handover.test.js`, `cli/test/spend_notices.test.js`, `cli/test/plan_gate.test.js`, `cli/test/rule_diet_hook.test.js`, `cli/test/rule_compact_hook.test.js`.
  - Done when: they pass.
- [ ] **T003** (FR-015) Plugin version and texts; same owner as T002, right after it, in one push so that `dev` never holds a changed plugin with an old version. Files: `PL/.claude-plugin/plugin.json` (next free version, true description), `PL/.claude-plugin/content-manifest.json` (old version and digest into `published`, new digest and file count), `PL/README.md`.
  - Test: `cli/test/inject_tagline.test.js`, `cli/test/loss_policy_text.test.js`.
  - Done when: they pass on the tree merged with `origin/dev`.
- [ ] **T004** [P] (FR-010 to FR-012) *high effort* Plain install, uninstall, freshness, state listing. Files: `cli/src/install.js`, `cli/src/paths.js`, `cli/src/uninstall.js`, `cli/src/freshness.js`, `GW/app/stores.json`, `cli/test/script_rule_install.test.js` (new), `cli/test/install.test.js`, `cli/test/freshness.test.js`.
  - Test, install: default parts into an empty home give the agent, the file and exactly one entry per event; a second run changes nothing; a user's own hooks and agents stay; a path with a space works; the Windows command is checked through an injected platform.
  - Test, run: the two wired commands, taken from the settings file and run through a shell, give the instruction, the withdrawal and nothing as T001 pins them.
  - Test, plugin after plain: entries, file and agent copy are gone; the plugin's line alone remains. Test, uninstall: nothing is left. Test, freshness: a missing command, a changed file and a missing agent are each reported with the command that repairs it.
  - Planted fault: recognise only the policy command in `isCheaperHookEntry`; the "one entry" and "nothing left" tests go red. Neighbours: `cli/test/uninstall_residue.test.js`, `cli/test/rule_compact_install.test.js`, `cli/test/stores.test.js`, `GW/tests/test_stores_listed.py`.
  - Done when: they pass on a tree merged with T003. No file under `PL` is edited here.
- [ ] **T005** [P] (FR-006, FR-007, FR-013, FR-014) Registry row and release gate. Files: `GW/app/features.py`, `docs/release/feature-exceptions.json` (id, reason, owner's words, date), `GW/tests/test_script_runner_feature.py` (new), `GW/tests/test_features.py` (`ON_BY_DEFAULT`), `GW/tests/test_features_api.py`, `GW/tests/test_profiles_api.py`, `GW/tests/test_release_feature_gate.py`, `GW/tests/fixtures/features_payload_profile.json` (rewrite with `CHEAPER_WRITE_PROFILE_FIXTURE=1`; totals go up by one), `CHANGELOG.md`, `README.md`.
  - Test: on by default, two states, no tier, editable, client side; summary at most 400 and proof at most 600 characters, with "Claude Code", "not measured" and "can ignore"; for each case of FR-007 `describe()` and `isOn` of `script_rule.js` through node agree; Quality holds it off and a stored `on` wins; every other row's state is unchanged.
  - Planted fault: remove the entry in `feature-exceptions.json`, then the id in `CLIENT_SIDE`. Neighbours in `GW/tests/`: `test_rule_compact_feature.py`, `test_attribution_classes.py`, `test_every_feature_conformance.py`; `cli/test/features_groups.test.js`, `cli/test/profile_dashboard.test.js`, `cli/test/profile_cmd.test.js`.
  - Done when: they pass.

## Phase 3: whole change

- [ ] **T006** (FR-001 to FR-015) Run the union of the tests named above on one merged commit, then a baseline of any red one at the commit before T001. Files: `docs/plugin/2026-12-29-script-runner.md` (results). Test: `cli/test/script_rule.test.js` and all others named in T001 to T005.
  - Done when: every new test passes, and each remaining red one has the same name and line in the baseline, or is fixed.
- [ ] **T007** (FR-016) Proof that the decide path is untouched. Files: `docs/plugin/2026-12-29-script-runner.md`. Test: N/A (a diff check, no behaviour): `git diff --stat` of each commit of this feature over `app.py`, `router.py` and `model_switch.py` in `cli/assets/gateway/app/`.
  - Done when: it lists nothing, with a control path in the same command that does list `features.py`.

## Phase 4: live proof and local release

- [ ] **T008** (FR-001 to FR-004, FR-008; SC-001 to SC-006) Real sessions in a scratch repository with its own configuration folder. Files: `docs/plugin/2026-12-29-script-runner.md` (results). Test: `cli/test/script_rule_hook.test.js` against the installed copy, then by hand:
  - A made-up suite that prints over 8 KB: one passing run, one with 3 planted failures, one log readback, one small command. Then the same three with the switch off, and a switch-off in a running session.
  - First write down the agent's name as Claude Code lists it, for the plugin and for a plain install, and compare it with the line.
  - Record per run: helper used or not, its model and first-call input tokens (through Cheaper's own reader, numbers only), its answer against the planted truth, `git status --porcelain` before and after, seconds.
  - Repeat one run with the plugin replaced by a plain install. If `omitClaudeMd` has no effect in a plugin agent, or the first call is over 50,000 tokens, stop and correct the design before T009.
  - Uses the owner's normal Claude plan; keep it to about ten short sessions. No paid API key.
  - Done when: SC-001 to SC-006 each have a result or `unverified` with the reason.
- [ ] **T009** (SC-008) Install on the owner's Mac from the exact landed commit, as `docs/release/2026-12-26-local-install-from-dev.md` describes. Files: `docs/plugin/2026-12-29-script-runner.md` (readback). Test: `tests/e2e/acceptance` (count its files first; it is the clean-install proof).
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
| FR-001, FR-001a, FR-002 to FR-005 | T001, T002 | FR-013 | T005 |
| FR-006, FR-007 | T001, T005 | FR-014 | T001, T005 |
| FR-008, FR-009, FR-011 | T002 | FR-015 | T003 |
| FR-010 to FR-012 | T001, T002, T004 | FR-016 | T007 |
| SC-001 to SC-006 | T008 | SC-007 | T007 |
| SC-008 | T009, T010, T011 | | |
