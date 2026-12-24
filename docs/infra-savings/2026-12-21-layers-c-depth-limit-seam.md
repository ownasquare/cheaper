# depth_limit seam: cover note for the decide-path owner (`local_10d3b300`)

Patch: `docs/infra-savings/2026-12-21-layers-c-depth-limit-seam.patch` (a `git apply` patch, **not applied**;
`app.py` is board hard rule 1 ground and this lane did not edit it). Library and doc:
`docs/infra-savings/2026-12-21-layers-c-depth-limit.md`.

## What it changes

| File | Change |
|---|---|
| `app.py` `messages()` | `import depth_limit`, and one call after `more_layers.apply_more` and before `new_raw = json.dumps(up_body)`: `depth_limit.apply_depth(body, headers, req_headers=request.headers, family="anthropic", session=session, model=decision.model)` plus a 5-line comment. The return value is discarded. |
| `app.py` `api_layers` | One key, `"depth_limit": depth_limit.COUNTERS.snapshot()`, in `counters`. Without it the shadow tallies cannot be read from a running gateway. |
| `features.py` | The `depth_limit` row goes from `wired=False` to `wired=True` and its `proof` text changes: it is now called. |
| tests | `test_layers_endpoint.py` (the exact `counters` pin gains `"depth_limit": {}`, the rig resets the counter), `test_features.py` (`LIVE` gains the id, the unwired-set check stops naming it, one refusal row removed), `test_features_api.py` (the editable-set literal gains the id), and a new `test_depth_limit_seam.py` (4 tests through the real route). The first scratch application found the `test_features_api.py` pin and a fixture flaw in the new test (it rebuilt the loop for each post, and the tool ids come from a counter), both fixed. |

`chat_completions()` is not touched: the layer reads an Anthropic Messages body.

## Why it is safe to apply, and what it does not do

- **It reads `body`, not `up_body`.** `body` is the conversation as the client sent it (only `model`
  rewritten); a layer's own edit cannot change what counts as the loop. Neither name is rebound.
- **It cannot change a request.** `apply_depth` returns the caller's own objects, and the call site throws
  its return away. A test sends the same request with the layer off and in shadow and requires the bytes
  sent upstream and the routing row to be equal.
- **It cannot raise.** Any fault is counted as `depth_limit.error` and the request goes on; a test forces
  one and requires a 200 and unchanged bytes.
- **Off by default.** `CHEAPER_LAYER_DEPTH_LIMIT` (`off`, `shadow`, `on`; `on` behaves as `shadow`),
  `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off: depth_limit`, and `x-router-bypass` (which returns
  before this call). `x-cheaper-depth-limit` is stripped by `_fwd_headers` like every `x-cheaper-*`; a test
  checks neither header reaches the provider.
- **No ledger row, no dollars.** Shadow never calls `record_layer_event` (a row with `tokens_avoided > 0`
  would be valued in dollars and read as a saving). Nothing is added to `_record`.
- **No routing change.** `router.py`, `decide`, `fingerprints_*` and effort code are untouched.

## Cost on the critical path (measured 2026-12-21, plain script, a loaded Mac, 25 runs each)

| Loop | Result text | p50 | p95 |
|---|---|---|---|
| 30 rounds x 40 lines | 62 kB | 0.7 ms | 0.9 ms |
| 120 rounds x 80 lines | 499 kB | 6.0 ms | 6.2 ms |
| the 200-round cap, 400 lines per round | about 7 MB | 48.7 ms | 50.2 ms |

It runs synchronously inside the async handler, so those milliseconds block the event loop. They are
inside the 200 ms budget with room; if that matters, the call can move behind `asyncio.to_thread`.

## Why apply it at all

Shadow is the only way to learn the policy's precision (`would_reject.stale` against
`would_reject.novel`), and the store cannot answer that (it holds no tool name or result). The measured
proxy ceiling is 9% to 24% of main-thread spend (doc section 7), so the number is worth having. If the
decision is not to build any reader of the advice, do not apply this.

## Applying and checking

```
git apply --check docs/infra-savings/2026-12-21-layers-c-depth-limit-seam.patch
git apply docs/infra-savings/2026-12-21-layers-c-depth-limit-seam.patch
```

Run `tests/test_depth_limit_seam.py`, `test_layers_endpoint.py`, `test_more_layers_seam.py`,
`test_features.py`, `test_features_api.py`, `test_layer_kit.py` and `test_depth_limit.py` with
`CHEAPER_FEATURES_FILE` pointed at a path that does not exist (the endpoint test otherwise reads the
real `~/.cheaper/features.json`). To measure: set `CHEAPER_LAYER_DEPTH_LIMIT=shadow`, send traffic, read
`GET /api/v1/layers` and take `counters.depth_limit`: `would_reject.stale` over `would_reject` is the hit
rate, `would_reject.novel` the false rejections, `allowed.stale` the misses.

Verification of this patch in a scratch copy (applied, tested, then a control with the call removed that
must fail): see the doc's section 10 for the result.
