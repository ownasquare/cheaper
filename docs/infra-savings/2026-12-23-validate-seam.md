# `validate` seam: a patch and a cover note for the decide-path owner

Date: 2026-12-23. Patch: `docs/infra-savings/2026-12-23-validate-seam.patch` (607 lines, 24 hunks, 7 files).
Built on `origin/dev` `24bfc5aa`; `git apply --check` passes there. **It is not applied.** The first version was
written on `43b1fba` and stopped applying when the quota seam (`bddcae4e`, spec 003 task T1) landed in the same
`_SseUsageSniffer` and `_forward` lines; this one keeps both (the sniffer takes `request_headers` and `validate`,
`_line` calls the quota watcher then the validate run). If another seam lands first, use
`git apply --3way` and keep both sides; `specs/003-close-open-threads/tasks.md` already expects that. Board hard rule 1 gives the callers of `decide` one owner (`local_10d3b300`), and this patch edits two
of them: `messages()` and `_forward` in `cli/assets/gateway/app/app.py`. The library, its tests and its doc
(`2026-12-21-validate.md`) are on `dev` already and need no seam to be correct.

## What it does

| Hunk group | File | What |
|---|---|---|
| import | `app.py` | `import cheap_validate` (a module import, never `from cheap_validate import decide`: the router's `decide` stays the name `app.py` binds; a test pins it) |
| plan | `app.py` `messages()` | after the `constrain` block: `cheap_validate.new_run(body, request.headers, ...)` and `make_on_complete`. Reads the caller's own `body` and the ORIGINAL headers; rebinds neither |
| record | `app.py` `_record` | one more guarded `_cv_done(u)` beside `_cd_done(u)` |
| call | `app.py` | `validate=_cv_run` passed to `_forward` |
| helpers | `app.py` | `_validate_out_rate` (catalog output price, for an estimated dollar figure in the row) and `_validate_judge` (below) |
| sniffer | `app.py` `_SseUsageSniffer` | a `validate` slot, a `boundary` flag, and `validate.on_event(obj)` for every parsed event |
| stream | `app.py` `_forward` | `validate.launch()` per chunk (schedules a task, never awaits it); in `on` mode only, at an SSE event boundary, send `cheap_validate.synthetic_ending` and stop reading |
| bookkeeping | `app.py` `_forward` | a cancelled stream keeps `usage_source = "estimate"` and gets `cancelled_by = "validate"`; a judge call still in flight at the end is awaited (bounded, shielded) so its spend is booked |
| catalog | `layer_catalog.py` | the held row `cheap_validate` becomes the seam row `validate` (module `cheap_validate`, states `off` and `shadow`), the same shape `constrain` / `constrained_decode` already has |
| pins | `skip_reasons.json`, `tests/fixtures/features_payload_profile.json`, `test_layer_held_rows.py`, `test_features_api.py` | what a first run of the patch broke, found by comparing a control tree with the patched tree: `skip_reasons.json` pins `layer_catalog.py:430` for the `layer_breaker` emitter and the new row moves it to 441; the profiles payload fixture counts wired and unwired rows (332 to 333, 19 to 18; regenerated with the test's own switch, `CHEAPER_WRITE_PROFILE_FIXTURE=1`, and nothing else in it changed); the held-row count pin goes 13 to 12; one refusal case that named `cheap_validate` now names `budget_allocator`, also held |
| tests | `test_validate_seam.py` (new) | 13 tests through the real route and the real sniffer |

## What each setting does

| `CHEAPER_LAYER_VALIDATE` | `CHEAPER_VALIDATE_JUDGE` | Result |
|---|---|---|
| unset or `off` | any | nothing: `new_run` returns `None`; the stream and the request are byte-identical (tested) |
| `shadow` | unset | the observer and the sentinel run; one row per stream with the funnel stage; **no judge call, no cancel** |
| `shadow` | `1` | the same, plus a judge call after the sentinel fires (billed to the caller); the row says what a cut would have saved and whether it would have cut something; **the stream is never cut** |
| `on` | unset | the same as `shadow`: the default judge gives no verdict, so two signals can never hold |
| `on` | `1` | the only setting that can cut a stream |

The Features tab offers `off` and `shadow` only (the catalog row's states), so the admin switch can never turn the
cancel on. `on` is an environment value.

## Review points (hard rule 1)

1. `body` is never rebound; `up_body` and `headers` are untouched by this layer.
2. `decide` is not shadowed: `app.py` imports the module and calls `cheap_validate.<name>`; no name from it is
   imported (`test_the_seam_never_shadows_the_routers_decide`).
3. Everything on the forwarding path is guarded (`try`/`except Exception`) and bounded: `on_event` is about 2.5
   microseconds per event on a synthetic stream (step zero and the layer doc); the judge is a separate task.
4. The cancel waits for an **SSE event boundary** (`sniffer.boundary`: the last complete line was blank and
   nothing is half-read) and for `cancel_bytes()`, which is `None` unless the mode is `on`, a cut exists, exactly
   one text block is open, no tool block has been seen, tools were not offered and the stream is not complete.
5. After a cut the row is **`estimate`**, never `body`: the provider never sent the final `message_delta`, so its
   cumulative `output_tokens` is unknown. Without that, `_SseUsageSniffer` would have kept the `message_start`
   value and booked a near-zero output cost as a measurement.
6. A cut stream books `tokens_avoided = 0` and `basis = "unmeasured"`: the rest of the answer was never read, so
   nothing honest can be claimed. An operator who has read the shadow rows may enter the measured mean in
   `CHEAPER_VALIDATE_EXPECTED_REMAINING`, which becomes the credit (`basis = "est_calibrated"`).
7. The judge request carries the caller's own forwarded headers. If the caller sent an `anthropic-beta` value the
   small model does not accept, the call fails with a 4xx; that is a missing verdict (counted as `judge.error`),
   not a failure of the stream.
8. With the layer off, `new_run` returns `None` before it touches anything, a counter included. (A first version
   counted "not applicable" before checking the mode and broke `test_layer_seam`'s "off is a no-op" counters;
   the comparison below caught it.)

## Evidence

Run through `heavy-run --local` on 2026-12-23 on the merged tip `24bfc5aa`, the same explicit test files on two
trees, with
`CHEAPER_FEATURES_FILE` pointed at no file (the real `~/.cheaper/features.json` makes `test_layers_endpoint` fail
on this machine). **59 files**, derived by `grep`, not recalled: the importers of `app`
(`grep -lE '^import app$|^from app import|import app as|import app\b' tests/test_*.py`; 44 on the merged tip, 43 without the new seam test) plus
`test_layer_held_rows`, `test_layer_adoption`, `test_layer_catalog_family_rows`, `test_features`,
`test_features_api`, `test_layer_kit`, `test_layers_endpoint`, `test_stores_listed`, `test_profiles`,
`test_profiles_api`, `test_profiles_store`, `test_profile_transitions`, `test_no_account_in_gateway`,
`test_test_isolation`, `test_constrain_route`, `test_constrained_decode` and the five `test_cheap_validate*` files.

| Tree | Result |
|---|---|
| control: `origin/dev` plus this branch's library, tests and scripts (no seam patch) | 1 failed, 4,089 passed |
| patched: the control plus this patch | 1 failed, 4,106 passed (the 13 seam tests and 4 parametrized rows the new catalog row adds) |

Failing ids compared **by name**: the one failure is the same in both,
`tests/test_attribution_capture.py::test_a_switch_change_through_the_put_route_is_logged_with_its_client`. It fails
in the control tree too, so it is not this patch's; its cause was not investigated. Introduced by the patch: none.
Fixed by the patch: none. The first run of the patch on the same files (on the earlier base, before the quota seam) had **9 failures the
control did not** (`test_layer_seam` x6, `test_more_layers_seam`, `test_attribution_classes`,
`test_profiles_api`); those are the three defects named above, fixed here, and they are why this comparison
exists. The comparison was then repeated after the patch was rebuilt on the merged tip, with the result above.

The 13 seam tests (`test_validate_seam.py`, run alone and verbose: 13 passed) pin: off is byte-for-byte a no-op;
shadow changes neither the relayed bytes nor the upstream request and writes one row with `tokens_avoided = 0`;
routing facts are identical with the layer off and on; a request that offers tools never reaches the judge;
`on` without a judge never cuts; `on` with a judge cuts at an event boundary, appends a well-formed ending,
books an `estimate` routing row and an unmeasured layer row, and the judge call carries the caller's credentials
and the small model; a declining or failing judge leaves the stream whole; the shadow run measures a premature cut
on a stream that restates and then goes on; the sniffer's boundary flag; and that `app.decide` is still the
router's.

## Not covered, and not verified

- No real provider, key, judge call or stream: every stream is synthetic and the upstream is a `MockTransport`.
- No mutation check on the seam hunks (the library has one: 29 single-line mutants, see the layer doc).
- Whether closing the upstream connection stops generation and billing is unverified (step zero, section 1).
- CI, Windows and the Node suites were not run. `reviewer` and `reviewer-qa` did not run.
- A first run with a narrower sparse checkout (no `cli/src`, not all of `docs`) produced environment failures that
  appeared in both trees; widening the checkout removed them. The result above is from the wide checkout.

## How to apply, and how to undo

Check first, from the repository root:

```bash
git apply --check docs/infra-savings/2026-12-23-validate-seam.patch
```

Then apply (run it only if the check printed nothing):

```bash
git apply docs/infra-savings/2026-12-23-validate-seam.patch
```

To undo it, run the same `git apply` with `-R` on the same file (written inline here on purpose: it is not a
step after the two above). Apply the patch only after the owner has decided the three questions at the end of
`2026-12-21-validate.md`; applying it with the judge off adds a shadow observer that records the funnel and
changes nothing else.
