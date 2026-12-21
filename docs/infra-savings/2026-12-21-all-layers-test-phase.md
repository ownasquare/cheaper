# All-layers test phase: what ran, what failed, what was fixed, what was not run

Date: 2026-12-21. Scope: the 186 layers in `2026-12-21-all-layers-ledger.md`, their registry, and the toggle surfaces in
`cheaper-app` (gateway), `cheaper-desktop` and `cheaper-web`. The owner's order was: implement everything first, then run tests,
fix, retest, final sweep. Nothing below ran before every family had landed on `origin/dev`.

## How tests were selected and run

- Every run was through heavy-run (`--local`: the remote hosts lack pytest) on a clean sparse checkout of the exact `origin/dev` tip,
  never the working tree of any thread, with `CHEAPER_FEATURES_FILE` pointed at a path that does not exist so the real
  `~/.cheaper/features.json` is never read.
- Selection by blast radius, computed with grep: batch one is the 19 files that are new or pin the registry
  (`test_code_layer`, `test_chain_fold_layers`, `test_seq_fold_layers`, `test_const_eval`, `test_const_branch_layers`,
  `test_expr_fold_layers`, `test_text_norm_layers`, `test_repeat_hoist_layers`, `test_repeat_text_layers`,
  `test_sampling_plan_layers`, `test_context_advice_layers`, `test_tool_layers`, `test_admin_cors`, `test_layer_adoption`,
  `test_layer_held_rows`, `test_layer_kit`, `test_features`, `test_features_api`, `test_layers_endpoint`). Batch two is the 119 other
  test files that import `layer_kit`, `features`, `more_layers`, `layer_catalog`, `code_layer`, `adopt_adapters`, `admin_cors` or `app`
  (run in three parts of 42, 42 and 35). Together that is 138 of 224 gateway test files.
- Not run, by design: the other 86 gateway test files, which import none of those modules and cannot reach the registry. Not run at
  all: `cli/` node tests (`git diff --stat a9e40af origin/dev -- cli ":(exclude)cli/assets/gateway"` is empty, so nothing outside the gateway
  changed under `cli/`), the measurement and mutation scripts added under `scripts/` (read-only tools, no test), Playwright e2e, Cypress (never run here).

## Results

| Round | Checkout | Result |
|---|---|---|
| 1 | `49886fd` | batch one 1774 passed; batch two 35 failed of 6000+ |
| 2 | `3bfa1bb` | 17 failed, all `test_max_tokens_adapt` |
| 3 | `6d54d7c` | `test_max_tokens_adapt` and the registry files: 1259 passed, 0 failed |
| 4 (final sweep) | `725ea0b`, after `schema_delta` landed | batch one (21 files) 2255 passed; batch two 1638 + 1735 + 2409 passed, 1 xfailed (already xfail); 0 failed; 8037 passed over 139 of 224 gateway test files |

An earlier first run of batch one had 8 failures (see "First run" below). cheaper-web: 49 of 49 (`admin-features`, `worker`, `trackers-data`).
cheaper-desktop: `test-features` (all passed), `test-main-analytics` 6, `test-analytics` 84, `check-deeplink` 27, all passed.

## What failed, and why (every failure read, none filed as pre-existing without a control)

Control: `a9e40af`, the commit before the first harvest merge, the same files and flags in a detached sparse checkout.

| Failures | Cause | Verdict |
|---|---|---|
| 17 in `test_max_tokens_adapt` | 16: the kill-header test sent the name `budget` to both the layer and the reference layer, killing only the reference. 1: `c3f43cc` stopped learning a client-capped turn; the test fed 100000 against a 4096 cap | Identical names at the control, so pre-existing (and the reason dev CI was red). Fixed: names swapped; test fed 4000; new test pins the censored path |
| 10 pins that said "wired is False" | The adoption pass wired those layers (`layer_catalog.ADOPTED`). They failed at the tip and, for `array_trunc` and `loop_unroll`, passed at the control | Introduced by this work. Pins now say wired |
| 5 in `test_budget_allocator` | Never run before. The helper stamped sessions `now=1.0` and the book swept them under the wall clock; one test compared against the catalog while the helper's default usage carried 10 one-hour cache tokens | Test bugs. Fixed: fixed-clock book; explicit `cache_create_1h=0` |
| 1 in `test_midstream_cap` | The run helper turned `usage=None` into the fired default, so the no-usage case never ran | Test bug. Fixed with a sentinel |
| 1 in `test_success_bias` | With arms interleaved, the 50th cheaper row arrives beside 49 control rows, so the look is refused (`insufficient`), correctly | Test built the arms in the wrong order. Fixed; a second assertion pins the refusal |
| 1 in `test_docstring_compress_scope` | The module skips the fetching `tool_use` on purpose (`skip_id`); the test put the name in that call | Test bug. Fixed: the naming call goes before the fetch; a second test pins the skip |
| First run: 8 | Pinned tuples and parameter lists that named individual layers; a Feature row for `success_bias` pointing at a doc never committed | Fixed: registry-derived assertions; `2026-12-20-success-bias.md` written |

No source file was changed to make a test pass. The 12 failing files that do not exist at the control came in with the harvest and had
never been run: their tests were written under the "do not run tests yet" instruction.

## `schema_delta`: a half-built layer finished during the test phase

`schema_delta.py` was a truncated work-in-progress snapshot (the table builder and walker, no proof, memo, modes or entry point) and its
cited doc did not exist; the ledger's name-matching had hidden that. One subagent finished it (`430fa08`): a JSON array of three or more
objects that mostly share the first row's keys becomes `{"columns","rows"}` with every cell a byte-slice of the original and a round-trip
proof per array; the cross-block repeat and a quote-back probe stay measure-only; the spec's "reference to the prior schema" is not built
because the gateway cannot answer a question. Its test file has 41 tests and six hand-made mutants each turned a named test red (the
agent's report, not re-run here). The final sweep above ran its test at `725ea0b`. Not verified: how a model reads values-only rows;
there is no quality test and no real-traffic measurement, which is why the layer defaults to off.

## Browser check (web admin, built-in browser, sandbox gateway)

A throwaway gateway (own HOME, database, token and features file, loopback only, `CHEAPER_ADMIN_ORIGINS` naming the page's origin) and
the static site on a second loopback port. Observed: the page connects; 196 features are listed in groups with the first open; a CORS
preflight from the page's origin is allowed and one from a foreign origin gets no allow header; switching `hoist` to Shadow changed the
counts to "1 shadow, 195 off", the gateway read back `shadow` and the store file was written with mode 600; a held layer
(`cheap_validate`) sits under "Not wired yet" with its reason and a disabled switch; the layout holds at 375 px; dark mode settles
correctly (a capture mid-transition looked broken and was retaken after the transition). Servers stopped, sandbox and token deleted.

## Not verified

- The desktop Features panel in a running Electron window. Its logic is covered by 13 plain-node tests and the `main.js` tests, and its
  page and bridge wiring by a test that reads the files; nobody has looked at the rendered window.
- Safari: it blocks an https page from calling `http://localhost`, so the web admin works only in browsers that treat loopback as secure.
- `admin_cors.py` has not had an independent security review (opt-in, exact origins, no credentials, default off).
- Mutation runs (red-green-red) for most of the new layer tests: the families were hand-checked by their authors; none was re-run here.
- That every layer in `BOOKED_NAMES` books a ledger row after a successful call.
- The 20 held layers: they have a row and a reason but no effect. See `2026-12-21-adoption-table.md`.
