# concat_collapse: String concatenation collapsing (concat_collapse)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: concat set, section 1. Module: `cli/assets/gateway/app/concat_collapse.py` (thin module over `expr_edit.py`, `expr_rules_c.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

Adjacent str literals in a `+` chain of three or more are merged into one literal, but only when everything to their left is provably a str (a str literal, an f-string, or a name bound exactly once to a str literal): `"a" + "b" + x` and `s + "a" + "b"` fold, `x + "a" + "b"` for an unknown x does not (its __add__ may differ).

## How, and the honesty note

`a + b + c` is `(a + b) + c`. Two adjacent str literals merge only when everything to their left is provably a str: a str literal, an f-string, or a name bound exactly once in the block by `name = <str literal>`, written directly in the body of the same module, function or class as the use, on an earlier line. `x + 'a' + 'b'` for an unknown `x` is NOT rewritten (the spec's own example): `x.__add__` or `'a'.__radd__` may return anything, so `x + 'ab'` is a different program. The new chain is checked structurally (its flattened operands must be exactly the intended ones) and by re-parse.

Example: `'a' + 'b' + x` becomes `'ab' + x`; `s = 'q'` then `s + 'a' + 'b'` becomes `s + 'ab'`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Chains under three operands are skipped. The spec says "shorter than three concatenations"; this build, the survey and the catalog row read it as three operands.
- A line marked `# keep|exact|symbolic|explicit|literal` is left alone (the spec's "marked as needing the original form").
- A multi-line chain is written back on one line, which shifts the line numbers below it inside that fence. Only system and user text is rewritten, never a `tool_result`, so read-tool line numbers are not touched.
- The spec says the original chain stays "in the local cache". The model cannot ask the gateway for it, so no wire path exists; only the bounded memo of results is kept. No `"".join` is built: it is not shorter than `a + b + c`.

## Kill switch and toggles

`CHEAPER_LAYER_CONCAT_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|concat_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Gaps closed on 2026-12-24 (this layer's lane)

1. **Unsound "provably str".** `_str_names` took any name bound exactly once anywhere in the block, so `def g(): s = 'q'` made `return s + 'a' + 'b'` in another function (a global `s`) fold, and so did a class attribute, a read above the assignment, an `if` binding and a `from m import *`. The binding must now be a direct statement of the same scope, above the use; a star import disables names.
2. **Latency.** The name analysis walked the whole tree once per candidate name (quadratic). It now walks once, and only when a chain of three or more holds a name. Measured on this Mac, unprofiled: 54k-character worst case (1,500 chains) 178 ms, typical 21k block 17 ms. The rest of the worst case is the shared engine (parse, parent map, proof); results are memoized by content hash. This is one machine and no traffic p95.
3. No test named this layer's guardrails or logging: `tests/test_concat_collapse.py` now does.

## Boundary with the sibling layers

`const_fold` already folds a literal-only prefix (`'a' + 'b' + x` becomes `'ab' + x`, run on 2026-12-24); it does not fold `s + 'a' + 'b'` for a name `s`. So what is only this layer's is a chain whose prefix is a name or an f-string.

## Measured ceiling

Over this repository's 896 parseable tracked Python files (9,437,453 characters) on 2026-12-24: 877 `+` chains of three or more operands, 42 with three or more str literals, **2 files changed and 10 characters removed**. `git log -p --all -- '*.py'` shows 37 added lines with three quoted pieces joined by `+` (a pattern count, not a parse). The saving is close to zero, as the survey expected. No live traffic was measured.

## Limits

A fence is a fragment: a dynamic rebinding (`globals()`, `exec`) or a definition outside the fence is invisible to the analysis.

## Tests

`cli/assets/gateway/tests/test_concat_collapse.py` (this layer: known answers, unprovable prefixes, short and marked chains, kill switches, event, tool_result, latency) and the shared `test_expr_fold_layers.py`. Results are recorded on the alignment board row.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
