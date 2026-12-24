# method_collapse: Repeated pure-method collapsing

Written 2026-12-21. Spec: the owner's `dict-expand set, section B` (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-local-bind-engine.md`. Module: `cli/assets/gateway/app/method_collapse.py`. Catalog row: `layer_catalog.py`.

## What it does

Three or more identical calls of an allow-listed pure method (upper, lower, strip, replace, startswith, find, count, join, format, get and the like) with simple arguments on the same receiver, in one straight-line run of one function body.

Wire form: `a = (_mc1 := label.replace("alpha-beta-gamma", "delta")) + "1"`, later `b = _mc1 + "2"`.

## Guardrails as built

- Three or more identical occurrences inside ONE maximal run of simple statements of one statement list of one function; later copies sit in later statements; the first copy is evaluated unconditionally (not under and/or, a conditional expression, a chained comparison, a lambda, a comprehension or an f-string).
- From the first statement to the last replaced copy: no assignment to a name the expression reads (the receiver included), no attribute or subscript store, no delete, no await/yield/walrus/lambda/comprehension and no call outside the pure allowlist (len, abs, int, float, str, bool, repr, round, hash, ord, chr, hex, bin, oct, isinstance, divmod, ascii, min/max with two or more arguments, `math.<pure fn>` when `import math` is present, and str-style methods). Otherwise the repeats are only counted in `skipped.measured_repeat` (MEASURE-ONLY for that group).
- No `global`/`nonlocal` in the function, no `# mutable` marker in the block, allowlisted builtin names not rebound, the new name unused anywhere in the block, net gain of 8+ characters (the walrus costs `len(name) + 6`).
- Per block and per function, so it is a pure function of the block: earlier blocks never change. The first copy stays in full inside `(name := ...)` and evaluates exactly where it did, so order, short-circuiting and exceptions are unchanged. A list-returning or object-returning method (split, copy, items) is not on the allowlist, so two copies never alias one object.

## Kill switch and numbers

`CHEAPER_LAYER_METHOD_COLLAPSE` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_text_layers.py` (handled case with an executed oracle (original and rewrite return the same value), guarded cases left intact and measured, shadow/on/off). Touches only its own module, `local_bind.py` and one catalog
row; no routing, fingerprint, `app.py`, `router.py` or tagline edits. Session-level means all text blocks of the request
(system text, then USER text, in order; never a `tool_result` or an assistant turn). The first copy always stays in full
and a later copy depends only on earlier text, so earlier bytes never change between turns and the provider's cached
prefix stays stable.
