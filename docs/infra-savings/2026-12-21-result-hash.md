# Result hash (`result_hash`)

Written 2026-12-21. Spec: owner digest, result_hash (concat 5), digest section D (docs/infra-savings/2026-12-21-owner-layer-specs-digest.md). Group "Tools" in
`layer_catalog.py`. Shared readers: `tool_layer_core.py`.

## What it does

BODY REWRITE, default off, shadow first (`CHEAPER_LAYER_RESULT_HASH`).

A tool result of 100+ estimated tokens (owner) whose text is byte-identical to an EARLIER result in the same request becomes `[Cheaper: identical to the result of tool call <id> above (<n> characters); content unchanged.]`. The first result stays in full.

## Guardrails as built

Follows nonllm_compress.py exactly. DECIDED ONCE, only in the last user message, kept under a digest of id and text, reproduced byte for byte on every later request; a reference is reproduced only while the earlier result it names is still in the request with the same digest, else the block is sent in full and counted `unstable`. Decisions are staged and committed after the body is built. A MISS (the model re-issuing the identical call in the next turn) above 10 percent, with 20 references (placeholder sample), stops new references for that tool; kept ones keep being reproduced. Stands down on a thinking-checked model, `context_management`, non-Anthropic and over 3,000,000 result characters. Never rewritten: an error result, non-plain content, cache_control, an unknown tool, a user text block. Saving: new blocks at weight 1.0, re-sent ones at 0.1 (assumed cached), labelled gross, booked only when `apply` (catalog kind `code`). Runs before the cache layers and nonllm_compress in `apply_more`, so those see the shortened bytes.

Every layer here: kill switch `CHEAPER_LAYER_RESULT_HASH` = off|shadow|on (default off), `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`;
no routing, fingerprint, effort or `decide` edit; no change to `app.py`; a fault is a counted skip, never an error on the
request; `walk` never reads a user text block, and treats a cache_control block, an error result, a non-plain result, an
unresolved `tool_use` and an orphan `tool_result` as protected.

## Honest numbers

Tokens are chars / 3.5 (no tokenizer in the gateway). Shadow events carry `sums` only; no saving is booked unless the body
changed (only `result_hash`). No measured saving on real traffic exists yet.

## Tests

`cli/assets/gateway/tests/test_tool_layers.py`: the handled case and the left-intact case, shadow/on/off through
`pre_forward`, body-identity checks; for result_hash a two-turn byte-for-byte reproduction check. Not run under pytest yet (the owner ordered implementation first); hand-run with a
stub runner on 2026-12-21.

## What it touches

tool_layer_core.py (walk), result_hash.py, nonllm_compress.stand_down_reason; one row in `layer_catalog.py`. Nothing else: the Features tab, `GET/PUT /api/v1/features` and the generic stage in
`more_layers.apply_more` pick it up from the catalog row. A pinned test that counts `LAYERS` or `FEATURES` needs its count
raised in the later test pass.
