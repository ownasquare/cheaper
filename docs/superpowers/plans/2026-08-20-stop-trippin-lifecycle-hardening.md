# Stop Trippin Lifecycle Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make stop-trippin safe under malformed state, compatible with current Codex transcripts, fail-closed for scoped writes, complete across install/status/uninstall, and consistent across aliases, help, and README.

**Architecture:** Keep rule generation and harness-specific file behavior in `cli/src/stop_trippin.js`, but expose small programmatic apply/status helpers so install and uninstall do not scrape CLI output. Parse transcript envelopes by explicit allowlisted shapes, and make malformed managed-marker state a hard non-mutating failure. Preserve the existing CLI structure while adding regression tests at the writer, subprocess, installer, lifecycle, and documentation boundaries.

**Tech Stack:** Node.js CommonJS, built-in `node:test`, filesystem-backed temporary homes, Markdown documentation.

---

### Task 1: Add failing safety and Codex-envelope tests

**Files:**
- Modify: `cli/test/stop_trippin.test.js`

- [x] **Step 1: Add malformed-marker repeat and removal tests**

Add tests that create an unmatched start marker followed by `# Important user section`, call `upsertMdBlock` twice, and assert both calls either refuse without mutation or preserve the user section. Add the same preservation assertion for `removeTarget`.

- [x] **Step 2: Add current Codex transcript tests**

Use a current-format record with `type: 'response_item'`, `payload.type: 'message'`, `payload.role: 'assistant'`, and an `output_text` block. Assert it yields narrative, while developer messages, `function_call`, `function_call_output`, Claude `tool_use`, and Claude `tool_result` shapes yield none.

- [x] **Step 3: Add fail-closed harness-selector subprocess tests**

Run `bin/cheaper.js` with a temporary HOME containing `.codex` and `.grok`. Assert `stop-trippin --harness` and `stop-trippin --harness codexx` both exit nonzero and create no managed files; assert valid Codex targeting writes only Codex.

- [x] **Step 4: Run the focused test and observe the intended failures**

```bash
node --test --test-concurrency=1 test/stop_trippin.test.js
```

Expected: the new malformed-marker, Codex-envelope, and selector tests fail against commit `d3238dc`.

### Task 2: Make managed writes and target selection fail closed

**Files:**
- Modify: `cli/src/stop_trippin.js`
- Test: `cli/test/stop_trippin.test.js`

- [x] **Step 1: Add one marker-range validator**

Implement a helper that returns `null` only when both markers are absent, returns one range only when exactly one start and one end appear in order, and throws without writing for every malformed or duplicate state.

- [x] **Step 2: Use the validator for install and removal**

Make both `upsertMdBlock` and `removeTarget` consume the same validated range so neither can pair markers across blocks or delete intervening user text.

- [x] **Step 3: Validate explicit harness selectors**

Reject a missing value, a flag-shaped value, conflicting `--harness`/`--all-harnesses`, and an unknown harness key. Set a nonzero process exit and write nothing.

- [x] **Step 4: Add a programmatic apply result**

Return per-target successes/failures from an `apply()` helper. Keep `run()` as the printing CLI adapter and propagate any failed target as a nonzero result.

- [x] **Step 5: Run focused tests to green**

```bash
node --test --test-concurrency=1 test/stop_trippin.test.js
```

Expected: all stop-trippin safety and selector tests pass.

### Task 3: Parse Codex history without opening tool payloads

**Files:**
- Modify: `cli/src/stop_trippin.js`
- Test: `cli/test/stop_trippin.test.js`

- [x] **Step 1: Allowlist message envelopes**

Accept Claude records only through `record.message` and Codex records only through `record.type === 'response_item'`, `record.payload.type === 'message'`. Continue accepting only user/assistant roles.

- [x] **Step 2: Allowlist narrative block types**

Read Claude `text`/`thinking` and Codex `input_text`/`output_text`. Ignore every other content or payload type wholesale.

- [x] **Step 3: Test full scan integration in a fake Codex history root**

Write one current-format correction and one tool-result record under a temporary `.codex/sessions` tree, capture `scan --json`, and assert exactly one finding with no tool payload text.

- [x] **Step 4: Run focused tests to green**

```bash
node --test --test-concurrency=1 test/stop_trippin.test.js
```

Expected: Codex positive, negative, and scan-integration tests pass.

### Task 4: Complete install, status, and uninstall lifecycle

**Files:**
- Modify: `cli/src/stop_trippin.js`
- Modify: `cli/src/install.js`
- Modify: `cli/src/uninstall.js`
- Modify: `cli/bin/cheaper.js`
- Modify: `cli/test/install.test.js`
- Modify: `cli/test/stop_trippin.test.js`

- [x] **Step 1: Add exact installed-state inspection**

Expose a status helper that inspects every detected target and reports installed only when its owned file or managed block exactly matches the current generated rule.

- [x] **Step 2: Use programmatic apply in install**

Make the install component call `apply()` directly, throw if any target fails, and return a meaningful summary instead of `0`.

- [x] **Step 3: Add uninstall component support**

Add `stop-trippin` to `uninstall.js` and remove detected rules through the same programmatic apply helper. A malformed target must produce a failed uninstall row and preserve the file.

- [x] **Step 4: Print status in CLI output**

Add a `stop-trippin` row to `install.status()` and `cheaper status`, backed by exact readback rather than file existence alone.

- [x] **Step 5: Add lifecycle tests**

Assert default install includes the component, status changes from absent to installed, scoped/default uninstall removes it, and malformed state makes uninstall fail without data loss.

- [x] **Step 6: Run lifecycle tests**

```bash
node --test --test-concurrency=1 test/stop_trippin.test.js test/install.test.js test/autostart.test.js
```

Expected: all selected lifecycle tests pass.

### Task 5: Unify command aliases, help, README, and completion evidence

**Files:**
- Modify: `cli/bin/cheaper.js`
- Modify: `cli/src/install.js`
- Modify: `cli/test/cli_help.test.js`
- Modify: `README.md`
- Modify: `CHANGELOG.md`
- Create: `docs/model-routing-installer/2026-08-20-stop-trippin-lifecycle-hardening.md`

- [x] **Step 1: Add the literal compatibility alias everywhere**

Dispatch `stop-strippin`, accept `install stop-strippin` and `install --stop-strippin`, and document it as an alias of `stop-trippin`.

- [x] **Step 2: Expose the command and corrected default set in HELP**

List stop-trippin/stop-strippin, scan behavior, harness flags, removal, and the exact `--all` components: skill, agents, hook, gateway, cli, stop-trippin.

- [x] **Step 3: Correct README and changelog**

Add the top-level command row, correct `--all`, document status/uninstall behavior, and record the hardening fixes without claiming publication.

- [x] **Step 4: Strengthen parity tests independently of HELP**

Assert the required stop-trippin aliases are actually dispatched and that HELP/README contain the canonical command and literal compatibility alias. Assert installer and uninstaller component inventories contain the lifecycle key.

- [x] **Step 5: Run the derived explicit test set**

```bash
node --test --test-concurrency=1 test/stop_trippin.test.js test/install.test.js test/cli_help.test.js test/autostart.test.js
```

Expected: all named tests pass with zero failures.

- [x] **Step 6: Run syntax and package parity checks**

```bash
node --check cli/src/stop_trippin.js
node --check cli/src/install.js
node --check cli/src/uninstall.js
node --check cli/bin/cheaper.js
npm --prefix cli run check:periods
npm --prefix cli run check:policy
```

Expected: every command exits 0.

- [x] **Step 7: Record final repository evidence**

Document changed files, reasons, test output, branch state, unrun validation, and deployment/publication status in `docs/model-routing-installer/2026-08-20-stop-trippin-lifecycle-hardening.md`.

- [x] **Step 8: Commit the validated scoped change**

```bash
git add CHANGELOG.md README.md cli/bin/cheaper.js cli/src/install.js cli/src/stop_trippin.js cli/src/uninstall.js cli/test/cli_help.test.js cli/test/install.test.js cli/test/stop_trippin.test.js docs/model-routing-installer/2026-08-20-stop-trippin-lifecycle-hardening.md docs/superpowers/plans/2026-08-20-stop-trippin-lifecycle-hardening.md
git commit -m "fix(stop-trippin): complete safe harness lifecycle"
```

Expected: one new local commit containing only the scoped implementation, tests, and documentation; no push or deployment.
