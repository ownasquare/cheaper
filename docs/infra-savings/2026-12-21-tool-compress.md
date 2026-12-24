# By-type tool result reduction (`tool_compress`)

Written 2026-12-21. Spec: owner digest, tool_compress (constant-propagation 4), digest section D (docs/infra-savings/2026-12-21-owner-layer-specs-digest.md). Group "Tools" in
`layer_catalog.py`. Shared readers: `tool_layer_core.py`.

## What it does

SHADOW ONLY: `pre_forward` returns the caller's own body object in `shadow` and in `on`; it records counts and estimated tokens (chars / 3.5, no tokenizer) and never a text.

`reduce` keeps the first 5 and last 5 items of a long JSON list plus a count, the keys of a JSON object with long values replaced by a size note, and the error/warning lines plus head and tail of a log. The recorder counts results of 200+ tokens it would shorten by at least 25 percent and the tokens saved.

## Guardrails as built

No rewrite, for two reasons. The spec's 'full result stays cached' has no wire path (the gateway runs no tool), so a reduced result is recoverable only by re-running the tool; and `nonllm_compress` already owns the one wired, decide-once rewrite of a tool result, so a second rewriter would fight it. Earlier boundary doc: 2026-12-21-constprop-set-tool-compress.md. Read, Edit, MultiEdit, Write, NotebookEdit, TodoWrite are never counted (`CHEAPER_TOOL_COMPRESS_FULL_TOOLS` adds more).

Every layer here: kill switch `CHEAPER_LAYER_TOOL_COMPRESS` = off|shadow|on (default off), `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`;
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

tool_layer_core.py, tool_compress.py; one row in `layer_catalog.py`. Nothing else: the Features tab, `GET/PUT /api/v1/features` and the generic stage in
`more_layers.apply_more` pick it up from the catalog row. A pinned test that counts `LAYERS` or `FEATURES` needs its count
raised in the later test pass.
