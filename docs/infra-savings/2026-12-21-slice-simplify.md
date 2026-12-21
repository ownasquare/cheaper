# slice_simplify: default slice bound elision

Layer `slice_simplify` (kind `code`, group Code text). Module `cli/assets/gateway/app/slice_simplify.py` with the shared helpers in `text_edit.py`. Spec: set-norm set, section 6. Written 2026-12-21.

## What it does

Drops slice bounds that select the same items. Two classes. Same slice object, sound for ANY receiver: a bound written `None` is the omitted bound (`x[None:5]` is `x[:5]`, `x[1:None]` is `x[1:]`, `x[::None]` is `x[:]`). Same items, builtin sequences only: `x[0:]`, `x[::1]`, `x[a:b:1]` and `x[:len(x)]` build a different `slice` object, so they are rewritten only when the receiver is provably a list, tuple, str or bytes.

## Guardrails as built

- Provable receiver: a list/tuple/str/bytes display, or a name bound exactly once in the whole block by a plain `name = <display or list comprehension>` in the same function or module scope as the subscript (a parameter, `+=`, a loop target, an import or any second binding disqualifies it).
- `0` as lower bound only with an absent or positive step; `len(x)` as upper bound only for the same plain name, `len` never rebound, positive or absent step.
- Each edit is re-parsed and its Slice node compared with the expected node; single-line slices only; a tuple of slices (`x[1:2, 3]`) is never edited.
- Under 30 tokens (105 chars) the block is skipped.

## Kill switch and scope

`CHEAPER_LAYER_SLICE_SIMPLIFY` = `off` | `shadow` | `on` (default `off`), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-literal` header (the whole request is skipped). Only python-tagged fences in `system` and user `text` blocks are read, never a
`tool_result`, an assistant turn or another language. It touches no routing, fingerprint, effort or decide code. A fault, growth or
invalid output returns the caller's own text. Results are memoized by content hash, so the output is a pure function of the block.

## Honest numbers

A few characters per slice (`[0:]` to `[:]` saves 1; `[:len(x)]` saves 6). Savings are estimates (characters over 3.5, no tokenizer) and are a separate category from routing savings. Nothing
here was measured on live traffic: no pytest run was made (the owner ordered implementation first).

## Tests

`cli/assets/gateway/tests/test_text_norm_layers.py`: qualifying cases are executed before and after and must agree (oracle), non-qualifying
cases come back byte-identical, the token floor, idempotence, shadow/on/off through `pre_forward`, and the catalog row.

## What it touches

Catalog row in `layer_catalog.py` (so `layer_kit.LAYERS`, `features.FEATURES`, the Features tab and `more_layers.apply_more` pick it up).
