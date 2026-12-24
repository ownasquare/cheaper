# with_else_simplify: Constant with-else simplification (with_else_simplify)

Written 2026-12-21 by the constant-branch layer thread against `origin/dev`. Spec: with-else set, section 1. Module:
`cli/assets/gateway/app/with_else_simplify.py` (thin module over `const_branch.py`, `const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_const_branch_layers.py` (and `test_const_eval.py` for the evaluator). Engine doc: `2026-12-21-const-branch-engine.md`.

## What it does

Python has no with-else. The sound neighbour implemented: an `if <pure constant>:` whose taken branch is exactly one `with nullcontext():` collapses to that with-body in one edit. Under 60 tokens (210 chars) skipped.

## How, and the honesty note

The spec says with-else; Python has no with-else. The sound neighbour implemented is the composition of if_else_simplify and with_simplify in one edit: `if <const true>:` whose body is exactly one proven `with nullcontext():` collapses to that with-body (likewise a false `if` whose else is exactly that with). It is a real rewrite but a narrow one, and equals running the two layers in sequence.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needle `"nullcontext"`; blocks under 210 characters are skipped (`short_block`).
- Only a PURE CONSTANT (`const_eval`: literals and arithmetic, no names, calls or attributes, never an operation that would raise) decides anything.
- Every edit is exact-span text, re-parsed, compared with the expected tree, and the whole block re-parsed; any mismatch leaves the code alone (`verify_failed`).
- A dropped branch that bound names, or held `yield`, `await`, `global`, `nonlocal`, is refused unless that is invisible (`scope_effect`, see the engine doc).
- Same name proof as with_simplify.

## Kill switch and toggles

`CHEAPER_LAYER_WITH_ELSE_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|with_else_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; real code rarely has constant conditions, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first). `test_const_branch_layers.py`: a qualifying construct is simplified and the original and rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.

## Spec conformance (2026-12-23)

Audit of the built layer against lstrip-set spec section 6 and section 8 (`2026-12-21-lstrip-set-spec.md`). This doc's
header line names a "with-else set, section 1"; my search of `docs/` found no such spec file, so section 6 of the lstrip
set is the text used here. Tests: `cli/assets/gateway/tests/test_with_else_simplify_spec.py` (run results below).

| Promise | Verdict | Evidence |
|---|---|---|
| With-else with a pure-constant context manager is simplified | **fails as written**, built as the neighbour | Python has no `with ... else` (`ast.parse` raises `SyntaxError`, pinned by test). The layer rewrites `if <constant>:` around one `with nullcontext():` (`const_rules.with_else_rule`), which equals `if_else_simplify` then `with_simplify`. |
| Module `with_else_simplify.py`, taken branch kept, rest removed | holds (for the neighbour) | `app/with_else_simplify.py:14-16`; behaviour checked by executing original and rewrite. |
| Skipped for non-constant managers | **was failing in one case, fixed** | A `from mylib import *` after the `contextlib` import, or `contextlib.nullcontext = X`, could replace the manager while the name proof still passed. `with_else_rule` now refuses both (`unproven_name`). `with_simplify` shares the proof and still has the hole (not this lane's file scope). |
| Skipped for blocks under 60 tokens | holds, with a reading to confirm | `MIN_BLOCK_CHARS = 210` (60 tokens at 3.5 chars) applies to the **whole fenced block**, not to the construct, so a small construct in a padded block is rewritten. |
| The original construct remains in the local cache | **fails** | The memo holds only the rewritten text (`code_layer.py` `process_text`); the gateway has no way for a model to ask for the original. Only the caller's own request still has it. Open owner question (survey section 7, item 4). |
| All simplifications logged with tokens saved | holds, as estimates | One ledger row per applied, successful call (`more_layers.py` `_Sink.flush_code`), `tokens_avoided` = chars removed / 3.5, basis `chars_over_3.5_no_tokenizer`; shadow and failed calls book nothing. |
| Tokens and dollars avoided are separate from routing savings (sections 7 and 8) | holds in the ledger | `layer_events` is its own table with `tokens_avoided` and `dollars_avoided` columns; `Metrics.summary()` is unchanged after a row (test). |
| ... and shown in the peek tagline and dashboard | **fails for dollars, open gap** | The tagline (`cli/src/peek/tagline.js`, `layerSavingsFrom`) and dashboard (`dashboard.html`, `LS_BASES`) print dollars only for bases they list; `chars_over_3.5_no_tokenizer` is not listed (my `git grep` for it matched neither file). Tokens show, dollars do not, for every code-family layer. Both files are outside this lane. |
| Kill switch | holds | `CHEAPER_LAYER_WITH_ELSE_SIMPLIFY`, `CHEAPER_LAYERS_DISABLE=1`, `x-cheaper-layers-off` (`layer_kit.layer_mode`), plus `x-cheaper-literal`; default off. |
| p95 added latency under 200 ms | **fails on a large adversarial block, open gap** | The test's >15,000-character block is under budget. A 55,401-character block with 40 rewrites plus a long tail measured p95 about 3.1 s (20 cold runs, FMP). A profile put the time in per-rewrite whole-tree work: `const_rules._count_binding`, the rebinding walk this pass added, and `ast.dump` in the shared `const_branch` check. |
| Local only, no model call | holds | pure `ast` and string edits; the module imports no HTTP or provider client. |
| No routing, fingerprint or effort code changed | holds | this pass edits `const_rules.py` (one layer rule), one test file, this doc and a board row. |
| No prompt text stored | holds for events and ledger | event `detail` is counts and reason codes (test). The in-process memo does hold rewritten block text in memory, bounded at 4,000,000 characters, never on disk. |

Caveats not in the spec: dollars are valued at the fresh input rate (`token_class="in_tok"` in `flush_code`), while a
block repeated from earlier turns would usually be read from the provider's cache at a lower rate, so the figure is
likely overstated (inferred, not measured on traffic). A `with` that runs before its own `import` would hide the
`NameError` it raises today (not handled).

### Run results

Run on 2026-12-24 on the FMP (`fmp-2022-1`) through heavy-run, at commit `b5063978`:

- `test_with_else_simplify_spec.py`, `test_const_branch_layers.py`, `test_const_eval.py`, `test_code_layer.py`:
  212 passed.
- Mutation check: 15 of 15 mutants caught by the named test, green control after restore.
- Latency: see the p95 row. This is a synthetic block, not real traffic.

Two earlier runs found real gaps, both fixed: one test compared a nested wall-clock field (`timeseries.now`), and
no test failed when the non-constant guard was removed, which would have rewritten `if flag:` to its `else`
branch. The guard is now pinned. The rebinding walk is cached per tree; I measured no speed gain from that.
Not run: the whole gateway suite, CI for these commits, Windows.
