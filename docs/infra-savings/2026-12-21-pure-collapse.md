# pure_collapse: Repeated pure-call collapsing

Written 2026-12-21. Spec: the owner's `class-hoist set, section B` (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-local-bind-engine.md`. Module: `cli/assets/gateway/app/pure_collapse.py`. Catalog row: `layer_catalog.py`.

## What it does

Three or more identical calls to a pure builtin or math function with the same simple arguments, in one straight-line run of one function body.

Wire form: `a = (_pc1 := round(self.config.scale * self.config.offset, 2)) + 1`, later `b = _pc1 * 2`.

## Guardrails as built

- Three or more identical occurrences inside ONE maximal run of simple statements of one statement list of one function; later copies sit in later statements; the first copy is evaluated unconditionally (not under and/or, a conditional expression, a chained comparison, a lambda, a comprehension or an f-string).
- From the first statement to the last replaced copy: no assignment to a name the expression reads (the receiver included), no attribute or subscript store, no delete, no await/yield/walrus/lambda/comprehension and no call outside the pure allowlist (len, abs, int, float, str, bool, repr, round, hash, ord, chr, hex, bin, oct, isinstance, divmod, ascii, min/max with two or more arguments, `math.<pure fn>` when `import math` is present, and str-style methods). Otherwise the repeats are only counted in `skipped.measured_repeat` (MEASURE-ONLY for that group).
- No `global`/`nonlocal` in the function, no `# mutable` marker in the block, allowlisted builtin names not rebound, the new name unused anywhere in the block, net gain of 8+ characters (the walrus costs `len(name) + 6`).
- Per block and per function, so it is a pure function of the block: earlier blocks never change. The first copy stays in full inside `(name := ...)` and evaluates exactly where it did, so order, short-circuiting and exceptions are unchanged. Arguments must be names, constants, attribute or subscript chains, unary and binary operators of those, or another pure call.

## Kill switch and numbers

`CHEAPER_LAYER_PURE_COLLAPSE` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_text_layers.py` (handled case with an executed oracle (original and rewrite return the same value), guarded cases left intact and measured, shadow/on/off). Touches only its own module, `local_bind.py` and one catalog
row; no routing, fingerprint, `app.py`, `router.py` or tagline edits. Session-level means all text blocks of the request
(system text, then USER text, in order; never a `tool_result` or an assistant turn). The first copy always stays in full
and a later copy depends only on earlier text, so earlier bytes never change between turns and the provider's cached
prefix stays stable.

## Audit against the owner's spec, section 4 (lane 4, 2026-12-24)

"Observed" is read in the code or test named; "inferred" was not run. No test, probe or mutation was run for this audit:
the owner's rule is to test only after landing, and pushes were frozen.

| Requirement | Verdict | Basis |
|---|---|---|
| Skipped under three calls | met | observed: `len(items) < 3` and two later copies required (`local_bind._groups`); two-copy test |
| Only functions marked pure | met as a fixed allowlist | observed: `local_bind._PURE_FUNCS`, `min`/`max`, `math`. No user marker such as `@pure` is read |
| First call intact, later calls a short binding | met; the first is wrapped `(_pc1 := call)` | observed |
| Non-pure call left intact | met; a repeated non-pure call had no test, added | observed (code); new test unrun |
| Unique input left in full | met | observed |
| Result is constant | gap found and closed (below) | inferred from the code; new tests unrun |
| Originals remain in the local cache | not as written: the memo holds the rewritten text only | observed: `code_layer._memo_put` |
| Kill switch, env and header | met | observed: `layer_kit.layer_mode`, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off` |
| Logged with tokens saved | met, an estimate (chars / 3.5) | observed: `code_layer.pre_forward` |
| Dollars as a separate category | **not met** | observed: basis `chars_over_3.5_no_tokenizer` is in neither `LAYER_BASES` nor `LS_BASES`, so no dollars show |
| Attributed apart from routing | met: its own layer event | observed |
| p95 at most 200 ms | unverified | blocks are capped at 60,000 characters; no per-request cap, no measurement |
| No routing, fingerprint or effort change | met | observed: imports are `ast`, `code_layer`, `local_bind` |

### Gap closed: in-place operator on an alias

`local_bind.range_ok` rejects stores to the names a call reads. `other = items` ... `other += more` stores to neither,
yet changes `len(items)`, so later copies would have read a stale value. `pure_collapse` now leaves a block in full when
a rewritten function also has an augmented assignment to a bare name, except `+=` / `-=` of a numeric literal. This is
conservative (the whole block, wherever the operator sits). Limit: array types mutate under `+= 1` too.

## Patch notes for files this lane does not own

1. `local_bind.range_ok`: the same alias gap applies to `attr_collapse`, `sub_collapse` and `method_collapse` (inferred,
   not run). Fix there: reject `ast.AugAssign` with a `Name` target in the range, with the same numeric exception; the
   guard in `pure_collapse.py` can then go.
2. `cli/src/peek/tagline.js` `LAYER_BASES` and `dashboard.html` `LS_BASES`: add a row for
   `chars_over_3.5_no_tokenizer` so every code layer's dollars can be shown (spec section 7).
