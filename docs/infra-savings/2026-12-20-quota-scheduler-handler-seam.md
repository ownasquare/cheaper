# Quota scheduler feed: a patch for the decide-path owner

Date: 2026-12-20. Board rule 1 gives the router decide path, and its callers, one owner (`local_10d3b300`), so
this thread does not edit `app.py`. This note and `2026-12-20-quota-scheduler-handler-seam.patch` are the
proposal. Layer doc: `2026-12-20-quota-scheduler.md`. Feasibility and numbers: `2026-12-20-quota-scheduler-feasibility.md`.

**Applied on 2026-12-23** (spec 003, T1) from the stored patch at `3b416206`, unchanged. Observation only and off by default;
`decide()` and its callers are not touched. 217 tests passed with it (the eight files under Verification).
`cheap_validate` had not landed. The text below is the record of the proposal.

## The patch

Ten added lines in `cli/assets/gateway/app/app.py`, and one new test file, `tests/test_quota_seam.py`. It is
built against `origin/dev` `09151ef3ab` (2026-12-23) and needs `quota_scheduler.py`, which is on `origin/dev`. It was
rebuilt once: the version made on 2026-12-20 stopped applying (`patch failed: app.py:42`) when the sniffer gained
the `constrain` observer, so a patch like this goes stale within hours and is rebuilt against the tip you apply it to
(`git apply --check` first).

| Where | Added | Why |
|---|---|---|
| imports | `import quota_scheduler` | the module is stdlib plus `layer_kit` and `output_budget` only |
| `_forward`, streaming branch, after `usage["request_id"]` | `quota_scheduler.note_response(usage, upstream.headers, request.headers)` | copies the allow-listed rate-limit headers into `usage` |
| `_forward`, buffered branch, same place | the same call | the same, for a non-streaming call, and for a 429 |
| `_SseUsageSniffer.__init__`, `__slots__` | a `request_headers` argument and `self.quota = quota_scheduler.new_waste_watch(request_headers)` | `None` while the layer is off for the request |
| `_SseUsageSniffer._line`, after `typ = obj.get("type")` | `quota_scheduler.watch_event(self.quota, obj)` | feeds each text delta, marks a `tool_use` block unsafe, completes at `message_stop` |
| `_forward`, the sniffer's `finally` | `quota_scheduler.finish_waste_watch(usage, sniffer.quota)` | leaves `usage["quota_waste"]`, numbers and codes, never text |
| the sniffer's construction | `_SseUsageSniffer(request.headers)` | the per-request switch and kill header live there |

Everything the layer does with that data happens in `more_layers.apply_more` and its `on_complete`, which
`_record` already calls as `_more_done(u)`. So there is no second callback and no change to `_record`.

## What it cannot change

* **The relayed bytes.** The watcher only reads what the sniffer already parses. A test sends a looping,
  signing-off stream with the layer in `shadow` and asserts the client got every upstream byte.
* **Anything while the layer is off** (the default). `note_response` and `new_waste_watch` each do one mode read and
  return; `usage` gains no key. A test asserts it.
* **The routing decision, the fingerprints, effort, `_record`, the Meta fallback.** None is touched.
* **A secret.** `note_response` copies only the thirteen documented rate-limit header names, clipped to 64
  characters, plus the NAMES of rate-limit-looking headers. A test sends `x-api-key` and `set-cookie` and asserts
  neither appears.

## What this patch does not do, and the call that is yours

`decide()` already returns `delay`, `downgrade` or `soft_stop` with a reason, and the soft-stop hint is a body edit
the layer can make itself (a small follow-up PR in `more_layers`). The other two change a request in flight, and the
numbers in the feasibility doc say how to think about them.

* **`delay`.** Interactive calls are a median 5.6 s apart and 27% are under 2 s, so a delay is wall-clock time the
  user waits, and the spec bounds a layer at 200 ms. `decide` returns it only for a request marked
  `x-cheaper-background` and never for `x-cheaper-urgent`. Nothing in this repository sends either marker.
  Acting on it is an `await asyncio.sleep(decision.delay_s)` before `_forward`, which needs a client first.
* **`downgrade`.** A routing decision, so it is yours. Rate limits are per model row (Anthropic's rate-limit page),
  so a cheaper model relieves the limiting pool only when it is in a different row. Resolve the target through
  the router's public names (`router.TIERS`, `router.canonical_tier`, `router.rung_for`) before `decide` runs,
  so there is one decision.
* **Abort the stream.** Re-reading the prompt on a retry costs a median 4,933 output-token equivalents against a
  503-token median answer, so an abort plus a retry loses money for almost every answer. If you want the saving
  at all, close the stream cleanly once `WasteDetector.verdict == "abort"` (end it with a synthesised
  `message_delta` and `message_stop`) and do not retry; that changes what the client sees. It is not in the patch
  and not built. Whether the provider stops billing at a client disconnect is unverified.

## Verification (observed; heavy-run `--local`, 2026-12-23, tested commit `09151ef3ab` = `origin/dev`)

* **The patch applies and the tests around it pass.** `git apply --check` passed. With the patch applied to a copy of
  that commit's gateway, `test_quota_seam.py` (4 tests, counted in the file: `-q` prints no names), `test_forward_usage.py`, `test_app.py`, `test_more_layers_seam.py`,
  `test_layer_shadow.py`, `test_layer_shadow_route.py`, `test_quota_scheduler.py` and `test_quota_stage.py`:
  **217 passed**. No failure, so there is no by-name baseline to compare.
* **The layer as landed.** 15 selected test files: those that name the layer or pin `LAYERS` or the features
  listing, plus 8 of the roughly 23 test files that import `more_layers`; the other importers were not run
  (own two, `layer_kit`, `features`, `features_api`, `layers_endpoint`, `output_budget`, `more_layers` x3,
  `attribution_classes`, `profiles`, `layer_adoption`, `layer_timing`, `prefetch`): **1,782 passed**. The mutation
  check (`scripts/mutation_check_quota_scheduler.py`, 19 mutants): **19 of 19 caught by their named test**, control 73
  passed.
* **What went wrong once, and why it is not the patch.** The first run of the patch's own test file failed 3 of 4 with
  `httpx.StreamConsumed`: a response built from bytes is read at construction, so `aiter_raw` cannot stream it. The test
  now returns an async generator in 700-byte chunks, which also puts chunk boundaries inside SSE lines.
* **Not verified:** any real upstream call (the header values in the tests are the documented names, not captured
  traffic); the soft-stop hint's effect on answer quality; whether the provider stops billing at a disconnect; the CI
  run of any of this.
