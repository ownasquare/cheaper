# while_else_simplify: Constant while-else simplification (while_else_simplify)

Written 2026-12-21 by the constant-branch layer thread against `origin/dev`. Spec: while-else set, section 1. Module:
`cli/assets/gateway/app/while_else_simplify.py` (thin module over `const_branch.py`, `const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_const_branch_layers.py` (and `test_const_eval.py` for the evaluator). Engine doc: `2026-12-21-const-branch-engine.md`.

## What it does

`while <false constant>: ... else: E` becomes E; `while <true constant>: B else: E` loses its else clause, only when B has no `break` that targets the loop. Under 70 tokens (245 chars) skipped.

## How, and the honesty note

`while <false>: B else: E` becomes E. `while <true>: B else: E` loses only its else clause: the else runs only when the condition turns false, which never happens, so it is dead when B has no `break` that targets this loop (breaks in nested loops' bodies and in nested defs do not count; a break in an inner loop's else does).

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needle `"while"` (no trailing space, so `while(0):` is seen); blocks under 245 characters are skipped (`short_block`).
- Only a PURE CONSTANT (`const_eval`: literals and arithmetic, no names, calls or attributes, never an operation that would raise) decides anything.
- Every edit is exact-span text, re-parsed, compared with the expected tree, and the whole block re-parsed; any mismatch leaves the code alone (`verify_failed`).
- A dropped branch that bound names, or held `yield`, `await`, `global`, `nonlocal`, is refused unless that is invisible (`scope_effect`, see the engine doc).
- A loop with a targeting `break` keeps its else (`has_break`).
- A `while` with no else is not a candidate.

## Kill switch and toggles

`CHEAPER_LAYER_WHILE_ELSE_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|while_else_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; real code rarely has constant conditions, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first). `test_const_branch_layers.py`: a qualifying construct is simplified and the original and rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.

## Conformance to the owner's spec (2026-12-24)

Checked against section 6 (and 7 and 8) of `2026-12-21-join-set-spec.md`. New tests: `cli/assets/gateway/tests/test_while_else_simplify_spec.py`. Run at `cfbb6a65` by Linux CI (run 51560482935), which runs the whole gateway directory: 14,854 passed and 18 failed, none of the 18 in this layer's test files. Not run on this Mac (heavy-run refused at memory pressure 2) or on a remote (no pytest there). The timings below come from this Mac; CI's runners were slower on other layers' latency tests, so the 200 ms budget is unverified there.

### Closed here (`while_else_simplify.py`)

- **`while(0):` was skipped.** The needle was `"while "`, so a text with no spaced `while ` anywhere never reached the transform. It is now `"while"`.
- **Cost per block was unbounded in practice.** The engine re-parses the block after every edit. 40 constructs in 7.3k characters took 256 ms on this Mac, over the 200 ms budget. A block with (constant while-else count + 1) x characters over `MAX_WORK_CHARS` (120,000) is now left whole and counted as `work_bound`. The slowest block measured under the bound took 104 ms. This bounds one block, not a request with many blocks.

### Conforms

- Constant condition: the taken branch stays, the untaken branch and the `else` syntax go. Non-constant conditions are untouched.
- Kill switches: `CHEAPER_LAYER_WHILE_ELSE_SIMPLIFY=off` (also the default), `CHEAPER_LAYERS_DISABLE=1`, `x-cheaper-layers-off: while_else_simplify` or `all`.
- Each applied call books `tokens_avoided` under this layer's own name (`more_layers.flush_code`), apart from routing savings.
- No prompt text is put in the event or the ledger row.

### Gaps that need another owner

- **The 70-token floor lets smaller blocks through (section 6.3).** 245 characters is 70 tokens at the repo estimate of 3.5 characters per token. On 2,195 line-aligned 245-character windows of the gateway's own Python, a local cl100k table counted a median of 61 tokens (5th percentile 49, 95th 77) and 83% were under 70; o200k gave the same median and 82%. That is about 4.0 characters per token, which would put the floor near 280. These are OpenAI tokenizers used as a proxy and Claude's count is unverified. Every code layer uses the same 3.5 conversion and the catalog text names 245, so the constant is unchanged.
- **Dollars are not shown (section 7).** The event basis is `chars_over_3.5_no_tokenizer`, which `LAYER_BASES` in `cli/src/peek/tagline.js` does not list, so the tagline prints tokens and no dollars for this layer. Same for every `code_layer` layer.
- **Original not kept (section 6.2).** The engine memo holds the rewritten text, not the original; the engine doc explains why there is no wire path back.
- **Missed saving.** `const_rules.while_rule` keeps the `else` of `while True:` when the body has a `break`. That `else` can never run: the condition never turns false and `break` skips it. Changing it needs the engine owner and `test_const_branch_layers.py`, which pins the current behaviour.
