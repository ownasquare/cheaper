# with_simplify: Constant with simplification (with_simplify)

Written 2026-12-21 by the constant-branch layer thread against `origin/dev`. Spec: with set, section 1. Module:
`cli/assets/gateway/app/with_simplify.py` (thin module over `const_branch.py`, `const_rules.py`, `const_eval.py`, `const_scope.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_const_branch_layers.py` (and `test_const_eval.py` for the evaluator). Engine doc: `2026-12-21-const-branch-engine.md`.

## What it does

Python has no constant context manager, so the sound form is implemented: `with nullcontext():` / `with contextlib.nullcontext():` with no `as`, proven to be contextlib's own import in the same block, becomes its dedented body. Under 50 tokens (175 chars) skipped.

## How, and the honesty note

Python has no constant context manager, so the closest sound form is implemented: `with nullcontext():` / `with contextlib.nullcontext():` with no arguments and no `as` becomes its body. `nullcontext` enters and exits as a no-op, so the body is equivalent. The name is trusted only when the same block imports it (`from contextlib import nullcontext` or `import contextlib`) at module level and binds that name exactly once.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needle `"nullcontext"`; blocks under 175 characters are skipped (`short_block`).
- Only a PURE CONSTANT (`const_eval`: literals and arithmetic, no names, calls or attributes, never an operation that would raise) decides anything.
- Every edit is exact-span text, re-parsed, compared with the expected tree, and the whole block re-parsed; any mismatch leaves the code alone (`verify_failed`).
- A dropped branch that bound names, or held `yield`, `await`, `global`, `nonlocal`, is refused unless that is invisible (`scope_effect`, see the engine doc).
- No import in the block, an `as` target, an argument, or several items leaves it alone (`unproven_name` or no candidate).
- A `from x import *` other than contextlib's, or an assignment or `del` of any `.nullcontext` attribute, leaves the whole block's
  `with nullcontext()` statements alone (`unproven_name`). Added 2026-12-24.
- `async with` is not handled.

## Kill switch and toggles

`CHEAPER_LAYER_WITH_SIMPLIFY` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|with_simplify` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; real code rarely has constant conditions, which is why the layer is default-off and shadow-first.

## Tests

Written, not yet run (the owner ordered implementation first). `test_const_branch_layers.py`: a qualifying construct is simplified and the original and rewrite are EXECUTED with the same outcomes; a non-qualifying construct is byte-identical (with a check that the transform really ran); the token floor; shadow/on/off and the literal header through `pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.

## Audit against the owner's spec (class-hoist set, sections 6 to 8), 2026-12-24

"Observed" means read in the source. The audit was written before anything ran; the run after landing is recorded below.

| Requirement | Verdict | Basis |
|---|---|---|
| 6.2 constant manager: keep the body, drop `with` and the manager | met in the only sound Python form, `nullcontext()` with no `as` | observed |
| 6.2 original statement remains in the local cache | not met as written: the gateway memo holds only the rewrite; the original stays in the client's own history and there is no retrieval path | observed (`code_layer.py` header) |
| 6.3 non-constant manager skipped | gap found and closed: `_binds_here` does not count `import *` or an attribute store, and `with_rule` did not call `_may_be_rebound`, so a replaced `nullcontext` could be rewritten | observed |
| 6.3 blocks under 50 tokens skipped | met: the python fence must be at least 175 characters (the whole block, not the statement alone) | observed |
| 6.3 test: constant simplified, non-constant intact | met in `test_const_branch_layers.py` | observed; passed at `c2202424` |
| 6.3 logged with tokens saved | met: `LayerEvent.est_tokens_avoided`, basis `chars_over_3.5_no_tokenizer` | observed |
| 7 dollars avoided as its own category in tagline and dashboard | GAP, not in this lane: neither `LAYER_BASES` (tagline.js) nor `LS_BASES` (dashboard.html) names this basis | observed; effect (dash instead of dollars) inferred |
| 8 savings attributed separately from routing | events carry the layer name | inferred |
| 8 kill switch | env mode, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`, `x-cheaper-literal` | observed |
| 8 p95 at most 200 ms | unverified: needle check, memo and a 60,000 character per-block bound; up to 40 re-parses per block and no whole-request budget; not measured | inferred |
| 8 no routing, fingerprint or effort change | met: only this module, its tests and docs | observed |

**Closed later the same day** by the code-layer estimate dollars work (`2026-12-24-code-layer-estimate-dollars.md`): both
tables now name this basis. The note as first written (tagline and dashboard are off limits to this lane): add `chars_over_3.5_no_tokenizer: { label: 'characters/3.5 estimate', estimate: true }`
to both tables. It affects every code-text layer. Lane 2 reported the same gap.

Smaller limits, left as they are: a comment on the `with` line is dropped with the header; the import check does not check
that the import comes before the statement; `async with` is not handled.

`tests/test_with_simplify.py` covers the rebinding cases (they fail without the change), the two kill switches and the logged figures.

### Run after landing, at `1efcaea8` (2026-12-24)

- The first pytest try on this Mac did not run (memory pressure 2 for the 30 minute wait).
- Later, at `c2202424` on the FMP (`/usr/local/bin/python3`, 3.11): `test_with_simplify.py`, `test_const_branch_layers.py`,
  `test_with_else_simplify_spec.py` and `test_attribution_classes.py`, **120 passed**. With the module from before this change,
  `test_with_simplify.py` gave 4 failed (the four rebinding cases) and 7 passed.
- A throwaway standard-library check on a remote host (Python 3.10 or newer): the module before this change rewrote all four
  rebinding cases; the module after it leaves all four intact (`unproven_name`) and still rewrites the three proven forms.

### Patch note: Python 3.9 (shared engine, not this lane)

On Python 3.9.6 `const_scope._binds_here` raises `AttributeError: module 'ast' has no attribute 'MatchAs'`, so this layer changes
nothing there (it fails closed, counted as `skip: error`). Guard the `MatchAs`, `MatchStar` and `MatchMapping` checks with
`getattr(ast, ...)`. Other layers that use `const_scope` are likely affected (not checked). Whether 3.9 is supported was not checked.
