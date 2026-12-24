# Incremental tool results (`incremental_tools`)

Written 2026-12-21. Spec: owner digest, incremental_tools (second-wave 4), digest section D (docs/infra-savings/2026-12-21-owner-layer-specs-digest.md). Group "Tools" in
`layer_catalog.py`. Shared readers: `tool_layer_core.py`.

## What it does

SHADOW ONLY: `pre_forward` returns the caller's own body object in `shadow` and in `on`; it records counts and estimated tokens (chars / 3.5, no tokenizer) and never a text.

Records results of at least 2,000 estimated tokens (owner) from non-atomic tools that a manifest (path or command, size, lines, shape, top keys) would replace, the tokens that saves, and a per-tool miss rate.

## Guardrails as built

A miss is a later call with the same tool and input as an eligible result (the model asking again for the full thing). A tool with at least 5 eligible results (placeholder) and a miss rate above the owner's 10 percent is counted off and excluded. Atomic tools (name contains edit, write, todo, notebook; `CHEAPER_INCREMENTAL_TOOLS_ATOMIC` adds more) are skipped. NOT BUILT: the 'model asks for a range' half, because the model has no range tool and the gateway runs none.

Every layer here: kill switch `CHEAPER_LAYER_INCREMENTAL_TOOLS` = off|shadow|on (default off), `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`;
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

tool_layer_core.py, incremental_tools.py; one row in `layer_catalog.py`. Nothing else: the Features tab, `GET/PUT /api/v1/features` and the generic stage in
`more_layers.apply_more` pick it up from the catalog row. A pinned test that counts `LAYERS` or `FEATURES` needs its count
raised in the later test pass.
