# The seams in `app.py` (patches A1 and A2)

Spec 002, task T017; `specs/002-feature-evaluation/contracts/request-scope.md`, "Patches for lane A".

## What it is and why

`request_scope.py` (T014) and `conversation_plan.py` (T016) were on `dev` with nothing calling them. These patches
make `app.py` call them, so that a real Claude session can run through Cheaper: the request is claimed from the front
door before a provider is asked, a subscription login is never used for Cheaper's own calls (FR-071), and every
conversation has a plan before a feature runs (FR-014, FR-015).

`app.py` belongs to the decide-path owner (alignment board, hard rule 1). **Both seams are in `app.py`** (2026-12-24),
on the owner's word as an exception for these two patches; the decide-path owner has not reviewed them. The board's
decision log has the wording. Neither edits `decide` or `router.py`.

| File | What it is |
|---|---|
| `app-seams-a1.patch` | A1. `app.py`, and the three tests that pin what A1 changes. Applied as written |
| `app-seams-a2.patch` | A2 as first written. **Superseded: not applied, and it must not be.** See below |
| `cli/assets/gateway/app/resources_api.py`, `scorecard_api.py` | Empty routers, committed. Their own tasks fill them |
| `cli/assets/gateway/tests/test_app_seams.py` | The T017 test. A tree without a patch skips its tests |

## A8 and A3

| File | What it is |
|---|---|
| `app-seams-a8.patch` | A8 (T092), the shared client's connections. `app.py` only. Applied 2026-12-24. `line-and-connections.md` |
| `app-seams-a3.patch` | A3 (T018), model discovery. `app.py` only. Applied 2026-12-24. `../reliability/2026-12-21-reliability-and-storage-hardening.md` |

A8 goes first (it must land before a front door does), then A3; each also applies alone. Their tests skip on a tree
without the patch; `CHEAPER_REQUIRE_SEAMS=1` turns the skips off.

## What A1 does

- `RequestScopeMiddleware`, added after `AttributionMiddleware`, inside the host and CORS guards.
- `on_provider_request` on the shared `httpx` client; `watch_parent()` at start-up, stopped at shut-down.
- `conversation_plan.begin()` in `/v1/messages` and `/v1/chat/completions`, after the body is parsed.
- The triage classifier goes through `request_scope.side_call`.
- `layers.apply_request` gets `conversation_plan.trim_config(LAYER_TRIM_CFG)`.
- `GET /api/v1/features` answers `code_sha` too.
- `resources_api.router` and `scorecard_api.router` are included before the catch-all.
- Not in the contract's list: `_or_original` lets `ClaimRefused` through. Without this the classifier's refused claim
  was taken for a fault in Cheaper, counted as `own_fault`, logged with a stack trace and relayed.

The tests in the patch: the triage test in `test_app.py` now logs in with a made-up API key, and
`test_features_api.py` and `test_profiles_api.py` expect `code_sha` (the profile fixture does not hold it).

## A2: spec 003's rule was chosen

The spec 002 contract (2026-12-22) gave `layers.apply_request` and `more_layers.apply_more` a hash of Claude Code's
session and agent ids whenever there is no `x-session-id`. Spec 003 R2 (2026-12-23) gives them such a key **only with
`CHEAPER_CLAUDE_SESSION_KEY` on, default off**. The owner was asked which, and confirmed spec 003 (2026-12-24).

As applied, `feature_session` in `_routed_messages` is `attribution.session_key(request.headers)`, the same value as
`layer_session`, and only the two layer calls take it by that name. So:

- **A2 changes no behaviour over A1.** It names the value the two layers key on.
- The patch's own hash (32 hex of unsalted SHA-256) and its `_feature_session` helper are not used. Spec 003's tests
  require the two calls to get exactly `session_key`'s salted `cc:` value, so that part of the patch could not be kept.
- Every session-keyed caller now gets one key; the difference the patch would have made between them is gone.
- Turning the setting on by default is still the owner's decision (spec 003).

## What changes for a user

- **The classifier (`ROUTER_MODE=triage`) is asked only with an API key.** A subscription or unrecognised login gets
  the router's own decision.
- **With a key it now has a deadline**: 800 ms from the last body byte, model discovery included (since patch A3 it
  takes at most 40 ms of that). After that the router decides without it.
- Every routed request writes or reads `plans.db` beside `features.json`, with SQLite on the event loop. The time it
  takes is not measured.
- `trim` follows the plan. In today's `edit_zones.json` it changes parameters only, so it stays as configured except on
  a permission check, and the kill header now reaches it. If `layers.py` changes without a new lab run, `trim` counts as
  byte-changing and a conversation that began without it goes on without it.
- No other feature changes yet: `layer_kit` calls `mode_for` only after T019.
- Without `CHEAPER_FRONT_URL` there is no claim and no parent watch. With it, a refused claim is answered 503, empty.
- The provider mounts (`/openrouter/v1` and the rest) make no plan.

## Tests

As applied (2026-12-24), on `fmp-2022-1` through heavy-run with `CHEAPER_FEATURES_FILE` empty, over 61 files (every
gateway test that imports `app`, the T017 list, `test_session_key.py`, `test_request_scope.py`,
`test_conversation_plan.py`). Control: `3aab743a`, unpatched.

| Tree | Result |
|---|---|
| Control | 3 failed, 2 errors, 4816 passed, 16 skipped (all 16 in `test_app_seams.py`) |
| A1 and A2 | 4 failed, 2 errors, 4832 passed. Three failures and both errors have the control's names; the fourth was a fault in a new form of the seam test, fixed |

After that fix `test_app_seams.py` and `test_session_key.py` passed, 25 of 25, none skipped. The names that fail in both
trees: four in `test_net_report.py` (flaky on that machine, "unable to open database file") and
`test_test_isolation.py::test_every_listed_store_variable_points_at_scratch_not_the_real_directory` (the empty
`CHEAPER_FEATURES_FILE` of this run is what it reports).

The A2 case that reads every table used to pass with no layer row written at all. It now needs one.

`scripts/scorecard/reach_probe.py` was run again on the patched tree: the same counts as before in every arm and at
both sizes (`docs/scorecard/2026-12-24-hoist-delta-reach.md`).

### Before the patches were applied

`test_app_seams.py` is skipped while `app.py` does not mention `request_scope` or `conversation_plan` (A1), or
`feature_session` (A2). `CHEAPER_REQUIRE_SEAMS=1` turns the skips off.

Run on `fmp-2022-1` through heavy-run, over 54 files: every test that imports `app`, the T017 list and nearby modules.
Base `e95b2e25`.

| Tree | Result |
|---|---|
| Unpatched | 3 failed, 1 error, 4207 passed, 17 skipped (16 of them in `test_app_seams.py`) |
| A1 | 4 failed, 1 error, 4220 passed, 3 skipped (2 of them the A2 tests) |
| A1 and A2 | 8 failed, 1 error, 4218 passed: the four above and the four in `test_session_key.py` |

Two of the failures in those three runs came from the sparse checkout they ran in, not from the code:
`test_providers.py::test_node_and_python_price_provider_ids_to_the_cent` and
`test_stores_listed.py::test_the_gateway_writes_no_unlisted_file` run `node` on files under `cli/src`, which was not
checked out. With it checked out, both files pass unpatched (45 passed) and with A1 (both files and
`test_app_seams.py`: 59 passed, 2 skipped), so A1 writes no file that `stores.json` does not list.

`test_net_report.py` is flaky on that machine ("unable to open database file"; which of its tests fail differs from
run to run, unpatched too). Its cause is not known.

With `CHEAPER_REQUIRE_SEAMS=1` on the unpatched tree 14 of the 16 failed; the two that passed describe today's
behaviour. Removing the `begin` call from `/v1/messages` in an A1 copy turned three tests red.

## Not verified

No real provider, login, front door or Claude Code session. A review by the decide-path owner. Whether a layer's own
files (other than `metrics.db` and `plans.db`) keep the session value. The time `plans.db` adds to a request.
