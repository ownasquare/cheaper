# The seam: one call after `decide` in `messages()`

Date: 2026-12-21. Branch: `wt/infra-layers-seam`, stacked on `wt/infra-layers-p0` (PR #9). **Not a PR
against `dev`.** Alignment board rule 1 says the router decide path, and its callers, have one owner,
`local_10d3b300`; every other thread submits a patch. This document is that patch's cover note.

## The patch

Three hunks, all in `cli/assets/gateway/app/app.py`, all in or beside `messages()`:

1. After `CFG = _config_from_env()`: `LAYER_TRIM_CFG = layers.trim_config_from_env()`. Read once at
   import. Off unless `CHEAPER_LAYER_TRIM` is set.
2. After `decide(...)` and `body["model"] = decision.model`, before the body is serialised:
   `up_body, headers, _layers_done = layers.apply_request(body, headers, cfg=LAYER_TRIM_CFG,
   family="anthropic", session=session, model=decision.model, record_event=METRICS.record_layer_event)`,
   then `new_raw = json.dumps(up_body).encode()`. **The edited body has its own name and `body` is never
   rebound** (review finding by the decide-path owner, 2026-12-21): `messages()` later hands `body` to
   `_meta_fallback_for`, and `context_management` is an Anthropic-only field that must not travel to a
   Meta provider. `headers` is rebound, which is safe: `_forward_meta` does not receive it and builds its
   own with `META_GW.headers(...)`.
3. First line of the `_record` closure: `_layers_done(u)`. It cannot raise, and it runs before the routing
   write so a failure in either ledger never skips the other.

`chat_completions()` is **not** edited. Every layer planned so far is Anthropic-only, so the
OpenAI-compatible route would only count skips. It can take the same call later.

## What it does not touch

`decide`, the fingerprints, effort selection, `x-router-*` headers, the routing row, the
`x-router-bypass` path and the non-JSON path. Bypassed and non-JSON requests return before the seam.

## Why a single seam

The gateway forwards what the harness sent. Anything that changes a request has to sit between `decide`
and `_forward`, and `messages()` is the only place both are in scope. One call keeps the edit to the decide
path reviewable in ten seconds, and keeps each layer in its own module behind its own flag.

## Evidence

Run through `heavy-run --local` on Python 3.11 (pytest, httpx, fastapi), on the tree after `origin/dev`
was merged into PR #9 and #9 into this branch. Selected by blast radius, 17 files: `test_layer_seam.py`
(13 tests through the real `/v1/messages` route) and `test_layer_seam_meta.py` (2 tests, the review
regression), the three layer test files from PR #9, and every test file that imports `app.py` or
`metrics.py` (computed with grep): `test_metrics`, `test_forward_usage`, `test_app`, `test_auth`,
`test_app_meta_wiring`, `test_codex_routing`, `test_layer_kit`, `test_reporting`, `test_router`,
`test_router_grok_parity`, `test_router_kimi_parity`, plus `test_router_meta_parity`.

- **855 passed**, 1 deprecation warning from the test client. The decide-path owner independently ran
  278 across nine of these files on a merged scratch tree and saw no failures.
- Properties pinned: with the flag off the upstream body is byte-for-byte the caller's body with only
  `model` changed and no `anthropic-beta` header; with it on, the routed model, the `x-router-*`
  headers and the routing row are identical to the off run; a harness's own `context_management`, a
  request with no tools, `x-router-bypass` and a non-JSON body are forwarded untouched; one layer row is
  written from the provider's answer on the buffered and streamed paths; a failing layer write cannot stop
  the routing row or the response, and the reverse.
- **Mutation check, 7 of 7 caught**, each in a scratch copy with the anchor asserted to occur once and
  the new text asserted present: the completion callback never called, the edited body thrown away, the
  edited headers thrown away, the layer row written after the routing row, the seam ignoring the flag, the
  seam claiming the wrong provider family, and **`body` rebound to the edited copy** (the review finding;
  it turns `test_the_meta_fallback_receives_neither_the_edit_nor_the_beta` red). Each run failed and named
  its guarding test; the pristine control passed (15 tests).
- **The review regression** (`test_layer_seam_meta.py`, from the owner's probe): with the layer on and the
  Meta quota fallback on, the Anthropic call carries `context_management` and the beta header (control: the
  layer ran), the fallback reaches a Meta host (control: it fired), and the Meta call carries neither.
  Against a fake upstream: what a real Meta provider does with an unknown field is unverified.

Not covered: the rest of the gateway suite, CI, `chat_completions()` (unchanged), a real provider call, and
speed. Nothing is deployed and the flag is off.

## Rollback

Revert the three hunks, or leave the flag off. With the flag off the seam returns the caller's own objects
and a no-op callback, so there is nothing to clean up.

## Merge order and conflicts

PR #9 must merge first (this branch uses `layers.py` and `record_layer_event`). Two unmerged branches
touch the same handlers: `wt/gw-safeguards` replaces the `_forward` calls with `safeguards.handle(...)`.
The owner decided on 2026-12-21 to use those branches as source, not to land them, so the seam does not
need to coordinate with that rewrite. Any other thread editing `messages()` will conflict at hunk 2 or 3.

## Lock-step record (sprint-reporter)

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | feasibility doc, with its section 10 correction |
| backlog-groomer | done | board rows and decision log, handoff inventory |
| sprint-planner | done | feasibility doc sections 7 and 8, approved by the owner on 2026-12-21 |
| dev-implementer | done | PR #9 (phase 0) and this branch (seam) |
| reviewer | **not run** | author only so far; the decide-path owner's review is the open gate |
| qa-runner | done, scoped | tests and mutation checks above, with what they did not cover |
| reviewer-qa | **not run** | no independent QA review of the test selection |
| uat-releaser | N/A | nothing is deployed or user-visible; the flag is off |
| auditor | partial | documentation lane: each doc names its sources and gaps; no separate audit pass |
| sprint-reporter | this table | the only record that the lock-step ran, including what did not |
