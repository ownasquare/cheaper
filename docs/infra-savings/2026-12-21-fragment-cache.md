# Fragment cache (`fragment_cache`)

Written 2026-12-21. Spec: owner digest, fragment_cache (fragment 2), digest section D (docs/infra-savings/2026-12-21-owner-layer-specs-digest.md). Group "Tools" in
`layer_catalog.py`. Shared readers: `tool_layer_core.py`.

## What it does

SHADOW ONLY: `pre_forward` returns the caller's own body object in `shadow` and in `on`; it records counts and estimated tokens (chars / 3.5, no tokenizer) and never a text.

Counts paragraphs of 40+ estimated tokens (owner) that repeat inside one request across `system`, assistant text and plain tool results, and the tokens a model-visible 10-token back-reference would save.

## Guardrails as built

The earlier lane (2026-12-21-fragment-set-fragment-cache.md) found that a reference a LOCAL assembler expands before the provider call puts the same bytes on the wire and avoids no billed token; only a label the model reads removes tokens, and that is a lossy rewrite `boilerplate_extract` owns. A user text block (directive) is never read; a block with cache_control is skipped.

Every layer here: kill switch `CHEAPER_LAYER_FRAGMENT_CACHE` = off|shadow|on (default off), `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`;
no routing, fingerprint, effort or `decide` edit; no change to `app.py`; a fault is a counted skip, never an error on the
request; `walk` never reads a user text block, and treats a cache_control block, an error result, a non-plain result, an
unresolved `tool_use` and an orphan `tool_result` as protected.

## Honest numbers

Tokens are chars / 3.5 (no tokenizer in the gateway). Shadow events carry `sums` only; no saving is booked unless the body
changed (only `result_hash`). No measured saving on real traffic exists yet.

## Tests

`cli/assets/gateway/tests/test_tool_layers.py`: the handled case and the left-intact case, shadow/on/off through
`pre_forward`, body-identity checks. Not run under pytest yet (the owner ordered implementation first); hand-run with a
stub runner on 2026-12-21.

## What it touches

tool_layer_core.py, fragment_cache.py; one row in `layer_catalog.py`. Nothing else: the Features tab, `GET/PUT /api/v1/features` and the generic stage in
`more_layers.apply_more` pick it up from the catalog row. A pinned test that counts `LAYERS` or `FEATURES` needs its count
raised in the later test pass.
