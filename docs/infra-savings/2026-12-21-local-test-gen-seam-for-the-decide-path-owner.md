# `local_test_gen` seam: cover note for the decide-path owner (`local_10d3b300`)

Board hard rule 1 gives `app.py` handlers to one owner, so this is a **patch and a note, not an edit**.
The patch is `docs/infra-savings/2026-12-21-local-test-gen-seam.patch`. It is **not applied** anywhere.
What the layer is and why it needs this: `2026-12-21-local-test-gen.md` (sections 3, 4 and 5).

## What the patch does

One import and 13 lines in `messages()`, plus one new test file (`test_app_local_test_gen.py`, 13
tests): `+162 -0` over two files.

```text
import local_test_gen                       # after `import learning_store`
...
    # inside messages(), after the Meta block and BEFORE `_account_model_map`:
    _local = local_test_gen.answer(body, req_headers=request.headers, session=session,
                                   record_event=METRICS.record_layer_event, counters=more_layers.COUNTERS)
    if _local is not None:
        return Response(content=_local.content, status_code=_local.status,
                        headers=_local.headers, media_type=_local.media_type)
```

- **Where, and why there.** Before `_account_model_map` (a `GET /v1/models`, 2 s timeout, on a cold
  cache) and the triage call (`ROUTER_MODE=triage`, a provider call): a layer whose point is "no
  provider call" must not make one first. The cost is that no model is routed yet, so the saving row
  has no model and its dollars are NULL (unknown). After `decide` gives a model to value at and pays
  those calls. That is your call (decision 3 in the doc).
- **Off by default.** With `CHEAPER_LAYER_LOCAL_TEST_GEN` unset the call reads the environment once
  and returns `None`. `shadow` only counts. `CHEAPER_LAYERS_DISABLE` and `x-cheaper-layers-off` win.
- **`body` is never rebound or mutated.** `decide`, `_forward`, `_record`, the Meta fallback and
  `chat_completions` are untouched, and no route or response shape changes: the counters ride in
  `more_layers.COUNTERS`, which `/api/v1/layers` already serves as `counters.more`.
- **No routing row is written.** A local answer is not a routed provider call, and a `200` row with
  NULL tokens would be priced as an unknown-usage provider call. One `layer_events` row is written:
  `calls_avoided=1`, a lower-bound `tokens_avoided` (basis `lower_bound_chars_div_4`), `model=None`.
- **What it answers.** A whole-turn anchored, literal-only equality assert, or the boundary values of
  a bounded `int`, in a request with no tools, thinking, stop sequences, history, long system prompt
  or unknown field. Claude Code (always streaming, with tools and a long system prompt) is excluded by
  those gates. Everything else returns `None` and the request goes upstream as before.

## Evidence (FMP host, 2026-12-21, Python 3.11, pytest 9)

- `git apply --check` is clean against this branch's tree, which has `origin/dev` merged in.
- Patched scratch copy: the 13 seam tests pass, and with the handler-area files that import `app`
  (`test_app`, the four `test_app_*` wiring files, `test_more_layers_seam`, `test_layer_seam*`,
  `test_layers_endpoint`, `test_learning_seam`, `test_forward_usage`, `test_auth`, `test_features_api`,
  `test_local_test_gen`): **384 passed, 0 failed**.
- **Red without the change:** with the hook text removed, 7 of the 13 seam tests fail.
- **Mutants of the hook, 7 of 7 killed:** the hook never returns; a model fetch placed before the
  hook; wrong status; wrong media type; counters not shared; request headers dropped; answer headers
  dropped.

## To apply, and what to decide

Apply after this PR is on `dev` (the layer name and the library are in it, and the seam tests need
them): `git apply docs/infra-savings/2026-12-21-local-test-gen-seam.patch`, then run the files above.
Applying it does nothing until `CHEAPER_LAYER_LOCAL_TEST_GEN` is set, and the Features row stays
`wired=False` until you flip it (one word in `features.py`, which is why it is not in the patch).
Decisions are in the doc, section 8: a local reply echoes the requested model id and sends an
estimated `usage` (acceptable on the wire?), dollars unknown versus valued at the requested model, the
hook before or after `decide`, and whether `chat_completions` gets a reply shape.

## Not verified

No real client was pointed at a locally built reply, so whether Claude Code or an SDK accepts an echoed
model id and an estimated `usage` is unknown. The share of real requests that match is unmeasured, so
the saving is unmeasured. Windows and CI were not run. The patch was made against this PR's merge of
`origin/dev`; if `messages()` moved since, the hook is the 13 lines above and can be placed by hand.

