# The seams in `app.py` (patches A1 and A2)

Spec 002, task T017; `specs/002-feature-evaluation/contracts/request-scope.md`, "Patches for lane A".

## What it is and why

`request_scope.py` (T014) and `conversation_plan.py` (T016) were on `dev` with nothing calling them. These patches
make `app.py` call them, so that a real Claude session can run through Cheaper: the request is claimed from the front
door before a provider is asked, a subscription login is never used for Cheaper's own calls (FR-071), and every
conversation has a plan before a feature runs (FR-014, FR-015).

`app.py` belongs to the decide-path owner (alignment board, hard rule 1). **A1 is applied** (2026-12-24), on the
owner's word as an exception for these two patches; the decide-path owner has not reviewed it. The board's decision
log has the wording. A1 does not edit `decide` or `router.py`.

| File | What it is |
|---|---|
| `app-seams-a1.patch` | A1. `app.py`, and the three tests that pin what A1 changes. Applied |
| `app-seams-a2.patch` | A2. `app.py` only, on top of A1. **Held: it contradicts spec 003, see below** |
| `cli/assets/gateway/app/resources_api.py`, `scorecard_api.py` | Empty routers, committed. Their own tasks fill them |
| `cli/assets/gateway/tests/test_app_seams.py` | The T017 test, committed. Skipped while a patch is not applied |

Apply, from the repository root, after `git apply --check` on each:

```
git apply docs/routing/app-seams-a1.patch
```

A2 (`app-seams-a2.patch`) goes on top of A1 with the same command, and only after the question below is answered.
Both applied cleanly to `origin/dev` at `e95b2e25`.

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

## The question that holds A2

The contract (2026-12-22) gives `layers.apply_request` and `more_layers.apply_more` a hash of Claude Code's session and
agent ids whenever there is no `x-session-id`. Spec 003 R2 (2026-12-23, later, on `dev` with its tests) gives them such
a key **only with `CHEAPER_CLAUDE_SESSION_KEY` on, default off** (AC2), and lists turning it on as the owner's decision.
A2 as written turns it on for those two calls. With A2 applied, four tests in `test_session_key.py` fail:

- `test_the_real_route_gives_hoist_a_session_only_with_the_flag_on`
- `test_the_flag_off_hands_every_layer_an_empty_session`
- `test_every_layer_and_learning_call_gets_the_same_key`
- `test_two_agents_of_one_session_get_two_keys`

The ruling needed: does A2 replace spec 003's flag for these two calls (then those tests change with it), or is A2
dropped because `attribution.session_key` already does its job when the flag is on? Neither spec was edited.

Also in A2 as written: the hash is 32 hex of SHA-256 and is not salted, unlike `session_key`'s; `success_bias`,
`learning_store` and `constrained_decode` keep today's value, so with the flag on they and the two layer calls get
different keys.

## Before applying: what changes for a user

- **The classifier (`ROUTER_MODE=triage`) is asked only with an API key.** A subscription or unrecognised login gets
  the router's own decision.
- **With a key it now has a deadline**: 800 ms from the last body byte, model discovery included (discovery alone may
  take 2 s until patch A3). After that the router decides without it.
- Every routed request writes or reads `plans.db` beside `features.json`, with SQLite on the event loop. The time it
  takes is not measured.
- `trim` follows the plan. In today's `edit_zones.json` it changes parameters only, so it stays as configured except on
  a permission check, and the kill header now reaches it. If `layers.py` changes without a new lab run, `trim` counts as
  byte-changing and a conversation that began without it goes on without it.
- No other feature changes yet: `layer_kit` calls `mode_for` only after T019.
- Without `CHEAPER_FRONT_URL` there is no claim and no parent watch. With it, a refused claim is answered 503, empty.
- The provider mounts (`/openrouter/v1` and the rest) make no plan.

## Tests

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

No real provider, login, front door or Claude Code session. CI. Whether a layer's own files (other than `metrics.db`
and `plans.db`) keep the session value. T013 was not run again: the task asks for that once the owner has applied the
patch.
