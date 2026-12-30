# High review checklist: spec 016, script runs on the cheapest model

- Pass: review chain step 2 (high effort), independent of the author
- Model: Claude Opus 5.6 (`spec-author`), effort high
- Reviewed commit: `224eec41` (spec set), source read after merging `origin/dev` at `789c2a48`
- Date: 2026-12-30
- Resume rule: start at the first unticked line; redo a ticked one only if that item changed.

Severity: S1 = would ship broken or unsafe; S2 = would mislead the builder or leave a promise untested; S3 = wording.

## The spec set

- [ ] A1 `spec.md`: every required section present; requirements testable; no private data
- [ ] A2 `research.md`: each claim against its source
- [ ] A3 `plan.md`: files, contracts, rollback
- [ ] A4 `tasks.md`: files, tests, done conditions, one writer per file, landing order
- [ ] A5 `analyze.md` and `checklists/requirements.md`: statements still true

## Source claims

- [ ] B1 `cli/assets/plugin/` hooks, including `thrift.js`, and `hooks.json`
- [ ] B2 `cli/src/install.js`, `paths.js`, `uninstall.js`, `freshness.js`
- [ ] B3 `cli/assets/gateway/app/features.py`
- [ ] B4 `cli/assets/gateway/app/model_prices.json` and the cost formulas
- [ ] B5 `cli/test/loss_policy_text.test.js` and the other named tests
- [ ] B6 other readers of the feature list, the hook list and the plugin's file list (computed by grep)

## Behaviour

- [ ] C1 Agent frontmatter: model alias, effort, tools, `omitClaudeMd`; plugin agent naming (documentation)
- [ ] C2 On and off semantics, defaults, plan or profile gating
- [ ] C3 Once-only injection, including resume, compact and subagents
- [ ] C4 Plugin and plain install both present
- [ ] C5 Fail-open
- [ ] C6 Install, upgrade, uninstall, a user's own file of the same name

## Consistency

- [ ] D1 The constitution
- [ ] D2 Spec 007 FR-019
- [ ] D3 Newer work on `origin/dev` that touches the same files
- [ ] D4 Tests that could not fail
- [ ] D5 Release path: version, changelog, docs, what "installed and released" needs

## Closing

- [ ] E1 `spec.md` "Reviews" records this pass
- [ ] E2 Committed, pushed, and read back on `origin/dev`
