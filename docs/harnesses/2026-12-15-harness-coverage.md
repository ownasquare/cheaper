# Harness coverage: detection, routing truth, Pi scope (2026-12-15)

Branch `wt/harness-coverage`, cut from `origin/dev` `c35196e`; `origin/dev` `8c9df97`
(`wt/harness-adapters`) merged in. The matrix is in `2026-12-15-harness-coverage-matrix.md`.

## What changed and why

### `cli/src/harnesses.js`

- **Removed the `agent` row.** On the owner's Mac, `command -v agent` resolves to a symlink to
  the Grok CLI download (observed: `readlink $(command -v agent)` returned
  `../downloads/grok-1.0.106-macos-aarch64`). So "Agent" was a false positive. The row was added
  as `cursor-agent` (bin `cursor-agent`).
- **Cline** gained bin `cline` (observed on PATH; it was `bin: null`) and VS Code storage
  `globalStorage/saoudrizwan.claude-dev`.
- **Cody** is detected by `globalStorage/sourcegraph.cody-ai`.
- **Zed** and **Warp** gained their macOS data directories.
- **Continue** gained bin `cn`.
- **New rows:** Goose and Qwen Code, with paths from CodeBurn's provider docs (doc-derived).
- **Amazon Q** no longer uses bin `q`, a name other tools also use.
- **Bolt, v0, Replit** are now `support: 'cloud-only'` and are never detected.
- Detect-only rows say `detect-only` instead of `experimental`.
- **New `ROUTES` and `GATEWAY_WIRES`.** For each harness they record the wire format it can be
  pointed at, and whether the gateway serves that wire (`/v1/messages`, `/v1/chat/completions`).
  `detectHarnesses()` now returns `support` and `route`.

### `cli/src/install.js`

- Prints "cloud-only, no local client" for those rows instead of "not detected".

### `cli/src/peek/adapters.js`

- Pi's dir is now `~/.pi/agent/sessions`. The generic collector opens every `.json` under the
  harness dir, and `~/.pi` holds `agent/auth.json`.
- A new `home: '~/.pi'` field keeps Pi detected when only `~/.pi` exists, through the new
  `home` check in `isInstalled`.

## Tests

- `cli/test/harness_coverage.test.js` (new): sandbox HOME and PATH. It covers:
  - an empty machine detects nothing;
  - `agent` detects nothing;
  - `cursor-agent`, `cline`, Cody storage and `~/.continue` are each detected;
  - cloud-only rows are never detected;
  - every wire marked routable is a real `@app.post` in the bundled gateway source;
  - Codex and Gemini are pinned as not routable.
- `cli/test/peek_pi_scope.test.js` (new): a synthetic session produces a record (positive
  control), and a `messages`-shaped `agent/auth.json` produces none. A mutation run that restores
  `dir: '~/.pi'` must turn the auth test red.
- The full results of the selected set are in the handoff.

## Not done, and why

The full list is in the matrix gaps.

- **Not done: Codex `/v1/responses` and Gemini routing.** These are gateway lane work.
- **Not done: per-harness routing proof.** It needs each real client run against the gateway
  (e2e-proof lane). Every "yes" in the Route column comes from the tool's own docs, read on
  2026-12-15, and none has been run.
- **Copilot CLI moved from "cannot route" to "documented route".** It has
  `COPILOT_PROVIDER_BASE_URL`.
- **Not attempted: Continue peek.** The token log has no prompt text, and an empty text is classified
  as Haiku-routable, which would claim savings without evidence.
- **Not done: SQLite harnesses** (OpenCode 2.x, Zed, Goose, Warp, Cursor). They need a SQLite
  dependency, which is the owner's call.
- **No harness promoted out of `experimental` in peek.** None of them gained a test proving
  real-format token parsing in this lane.

## Follow-up items from the savings backlog (2026-12-16)

### #91: one compaction threshold for every harness (`cli/src/compaction.js`, `cheaper compaction`)

| Harness | Setting written | Unit | Source (read 2026-12-16) |
|---|---|---|---|
| Claude Code | `settings.json` `env.CLAUDE_AUTOCOMPACT_PCT_OVERRIDE` | `"70"` (percent) | code.claude.com/docs/en/env-vars, verbatim |
| Gemini CLI | `~/.gemini/settings.json` `model.compressionThreshold` | `0.7` (fraction) | geminicli.com/docs/cli/settings, verbatim |
| OpenCode | `~/.config/opencode/opencode.json` `compaction.buffer` | `"30%"` (share kept free) | opencode.ai/docs/config, verbatim |

Report-only harnesses, each with its reason:
- **Pi:** `compaction.reserveTokens` counts tokens, so a percentage needs the window size.
- **Codex:** `model_auto_compact_token_limit` is also a token count, its docs were only partly read,
  and Cheaper does not edit TOML.
- **Qwen:** docs only partly read.
- **Copilot and Cline:** no threshold is documented.
- **Goose:** its docs were unreachable.
- **Grok:** not checked.

Safety rules:
- With no `--at`, the command only reports.
- Files that are not strict JSON are reported and left alone.
- Writes are atomic and keep the file mode.
- The first pre-Cheaper value is kept in `~/.cheaper/compaction-state.json`.
- `--remove` restores that value only if the current value is still the one Cheaper wrote.
- Cheaper never chooses the percentage.
- It is not part of `install --all`.

Name collision to know about: `cheaper compact` (an existing command in `forget.js`) compacts
Cheaper's own event store. It is unrelated to this command.

Tests: `cli/test/compaction.test.js` covers:
- report-only;
- `--dry-run`;
- the unit for each harness;
- other settings preserved;
- JSONC (JSON with comments) left untouched;
- restore and remove;
- a user-changed value left alone;
- bad input rejected.

`cli_help.test.js` covers the new help entry and its README row.

### B2, the tagline part only (`cli/src/tagline_install.js`)

- The managed block that `cheaper taglines` writes into the instruction files of Codex, Grok,
  Pi, Copilot, Gemini, OpenCode and Cursor went from 1,054 bytes to 423.
- Those files are loaded on every turn.
- The command string is unchanged.
- `tagline_install.test.js` now asserts the block is under 500 bytes and still carries its rules.
- The plugin's per-prompt hook (`router-policy.md`, `inject-tagline-cmd.js`) belongs to the
  plugin-hooks lane. That lane was told about this change on 2026-12-16.
