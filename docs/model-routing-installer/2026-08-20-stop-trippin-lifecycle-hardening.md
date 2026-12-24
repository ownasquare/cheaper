# 2026-08-20 — Stop-trippin lifecycle hardening

## Outcome

All five findings in the 2026-08-20 review handoff are fixed in the local Cheaper CLI
checkout. The change is implemented and tested but is not pushed, published to npm, or
deployed.

## What was read

- The complete review handoff and its acceptance criteria.
- The stop-trippin writer/scanner, installer, uninstaller, dispatcher/help, paths, and
  their focused tests.
- The complete README and changelog command contracts.
- The complete sandbox contract in `cli/test/autostart.test.js` before including that
  file in final validation.
- Current branch and working-tree state immediately before the final validation run.

## Findings addressed

| Review finding | Implemented contract | Regression proof |
| --- | --- | --- |
| Malformed markers could delete intervening user text on a second reinstall | One shared marker-range validator accepts only exactly one ordered start/end pair. Missing, reversed, or duplicate markers fail without writing on install or remove. | Two refused reinstalls, malformed removal, duplicate blocks, and exact byte preservation. |
| Codex was enumerated as a history root but its current JSONL envelope was unreadable | Narrative parsing now allowlists Codex `response_item` message envelopes and `input_text` / `output_text` blocks, while tool calls/results and non-user/assistant roles remain excluded by shape. | Synthetic current Codex scan counts one correction, redacts a credential-shaped narrative value, and emits neither tool-result text nor the secret. |
| Missing or unknown `--harness` widened or silently no-op'd | A missing, flag-shaped, conflicting, or unknown selector is a hard error before target selection or writing. | CLI tests assert exit 1 and no Codex/Grok files; valid one-target and explicit all-target paths are separately proved. |
| Default install included stop-trippin but status and uninstall did not | Install, exact readback, scoped uninstall, and default uninstall now share the programmatic apply/status contract. Malformed uninstall becomes a failed row and preserves the file. | Installer and uninstaller inventories, absent/current/removed status, default/scoped removal, and malformed-state preservation are tested. |
| Dispatcher, help, and README disagreed; literal `stop-strippin` did not dispatch | `stop-trippin`, `stop-strippin`, `stop-tripping`, and `trippin` share one dispatcher path. Install accepts the literal flag/component alias. HELP and README name the exact default set: skill+agents+hook+gateway+cli+stop-trippin; autostart remains opt-in. | Each spelling installs and removes in a sandbox HOME; every documented alias answers scoped help; README/HELP parity and lifecycle inventories are asserted independently. |

## Additional integration correction

The generic installer wires savings taglines after component installation. That wiring can
create new harness instruction directories (`~/.grok`, `~/.cursor`, and others), expanding
the detected stop-trippin target set after its first pass. The installer now refreshes the
rules once after tagline wiring, so an immediately following `cheaper status` reads the
completed final harness set rather than truthfully reporting a partial installation.

The stop-trippin component function also no longer has an unnecessary `async` declaration.
The old shape made the synchronous component runner print `[object Promise]` instead of the
installation summary.

## Validation

Focused derived suite (not the full repository suite):

```text
node --test --test-concurrency=1 test/stop_trippin.test.js test/install.test.js test/cli_help.test.js test/autostart.test.js
tests 120, pass 120, fail 0, duration 5.1s
```

Additional checks:

- CommonJS syntax checks for `stop_trippin.js`, `install.js`, `uninstall.js`, and
  `bin/cheaper.js`: all exit 0.
- `npm run check:periods`: exit 0; JS/Python period bounds, offsets, and window placement
  agree across the reported corpus.
- `npm run check:policy`: exit 0; 144,180 routing decisions agree across runtimes.
- `npm pack --dry-run`: exit 0; the shipped file list includes `src/stop_trippin.js` and
  the modified dispatcher/installer/uninstaller sources through the package's existing
  `bin` and `src` inclusions.
- `git diff --check`: exit 0.

The full CLI suite, gateway pytest suite, Playwright suite, a real private-history scan,
published npm artifact, push, and deployment were deliberately not run. The user requested
the handoff findings be fixed; no release or external publication was requested.

## Test-isolation incident and restoration

One newly written default-uninstall subprocess test initially used a fake `HOME`, but on
macOS the launchd label is per-user rather than HOME-scoped. It therefore unloaded the real
Cheaper login entry and stopped the gateway. The test was immediately replaced with an
in-process uninstaller call whose autostart boundary is stubbed, matching the repository's
existing safety pattern.

The real state was restored and read back:

- LaunchAgent registered and loaded in launchd.
- Exact pre-test interpreter restored:
  `/Users/fortunevieyra/.nvm/versions/node/v22.23.2/bin/node`.
- Gateway running as pid 38728 on port 8787 at final readback.
- `cheaper autostart status` still exits 1 because the current shell resolves `node` through
  `/opt/homebrew/bin/node` while the recorded NVM executable remains present. The output
  explicitly says the baked executable still exists and works; the registered/loaded and
  gateway-running facts were independently read back.

## Repository state

Work began on `main` at local commit `d3238dc`, one commit ahead of `origin/main` at
`ebe63f1`. The existing local feature commit was preserved. This hardening is a second
scoped local commit; its hash is reported in the completion handoff rather than embedded in
the commit that contains this document.

## 2026-12-24: "Spend fewer tokens" is a choice

The section left the default block (spec 007 T032): it asks for less, which can lower quality. `stop-trippin --thrift`
writes it with a warning and a mark inside the block; later installs keep a marked section and remove an unmarked one.
`--no-thrift` removes it. Text outside the markers is never changed. See
[text-for-the-model](../quality/text-for-the-model.md); tests `cli/test/stop_trippin.test.js`, `loss_policy_text.test.js`.
