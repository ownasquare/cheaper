# code_layer: the shared engine for the local code-text layers

Written 2026-12-21 by the all-layers orchestrator thread against `origin/dev`. Files: `cli/assets/gateway/app/code_layer.py`
(engine), `cli/assets/gateway/tests/test_code_layer.py` (its tests). Ledger: `2026-12-21-all-layers-ledger.md`.

## What it is, and why it exists

About eighty of the layers in the owner's specs are the same shape: read the Python in a request's fenced code, rewrite one
construct into a shorter equivalent, report the characters removed. Before this file each such layer (see `set_norm.py`,
465 lines) carried its own fence reader, request walk, memo, mode switch and event. That is the same code written many
times, and a fix to one copy never reached the others. `code_layer.CodeLayer` owns all of it; a layer supplies only a pure
`transform(src) -> (new_src, edits, skipped)` and the strings a block must contain (`needles`).

## Rules it enforces for every layer (spec sections 0 and 8)

- **Kill switch.** `CHEAPER_LAYER_<NAME>` off, shadow or on (default off), `CHEAPER_LAYERS_DISABLE`, the per-request header
  `x-cheaper-layers-off`, and the caller's `x-cheaper-literal` header for full fidelity. All through `layer_kit.layer_mode`.
- **Local only, additive.** It imports `layer_kit` and nothing from the router, app, store or metrics: no routing, fingerprint
  or effort-level code is touched (board hard rule 1).
- **Where it reads.** Fences tagged python, py, python3 or py3 in `system` text and USER text blocks. Never a `tool_result`
  (the model copies `old_string` from what it was shown, so a rewritten file read breaks a later exact-match edit), never an
  assistant turn, never untagged text.
- **Fail closed.** A fault, a block over 60,000 characters, a block under the layer's `min_block_chars`, a transform that does
  not make the text shorter, or output that is not valid Python all return the caller's own text, counted in `skipped`.
- **Pure and memoized.** No clock, position or budget enters a decision; the memo (512 entries, 4,000,000 characters) keeps the
  output identical on every turn so the provider's cached prefix does not move.
- **Honest numbers.** Tokens are `chars / 3.5` and the event names its basis `chars_over_3.5_no_tokenizer`; the saving is an
  estimate and `post_usage` records nothing observed. "The original stays in the local cache" has no wire path, so the memo is
  the only copy and the event carries counts and sizes, never prompt text.
- **Latency.** `needles` skip hashing and parsing on blocks that cannot hold the construct; the event records `overhead_ms`
  against the 200 ms budget of spec section 8.

## Tests (`test_code_layer.py`)

Python fences only; user and system text only; untouched body is the caller's own object; fault, growth and invalid output;
`min_block_chars`; memo purity (the transform runs once); `off` records nothing; `shadow` never changes the body; `on`
applies and the event holds counts not text; the literal header and the kill header. Not run yet: the owner ordered
implementation of every layer before any test run.

## What it affects

Nothing existing: new modules only. Later layers (`chain_fold` and the `*_collapse` family, constant-condition simplifiers)
import it and register in `layer_catalog.py`; wiring into `more_layers.apply_more` is one generic stage.
