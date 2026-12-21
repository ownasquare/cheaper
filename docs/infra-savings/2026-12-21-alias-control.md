# alias_control: Import alias shortening in comments

Written 2026-12-21. Spec: the owner's `dict-norm set, section B` (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `(none: a single CodeLayer transform)`. Module: `cli/assets/gateway/app/alias_control.py`. Catalog row: `layer_catalog.py`.

## What it does

In a comment of the same python block, the full dotted name of a module imported once as `import pkg.mod as alias` becomes the alias (`numpy.linalg` to `np.linalg`) when the alias is shorter.

Wire form: `# uses np.linalg here`: only comment text is edited; the import line and every line of code are byte-identical (the test compares `ast.dump` before and after).

## Guardrails as built

- The owner's spec reads `prefer the shortest unambiguous import alias, keep a unique alias short, expand a colliding one`. Changing what the code imports would change the program, so this build never does: it only shortens MENTIONS of the full name inside comments, and it skips when the alias could be ambiguous (bound twice, module imported twice, the module's first name bound elsewhere).
- An import line carrying `# full name`, `# no alias`, `# keep`, `# literal` or `# exact` is skipped. `from x import y as z` is never read. Directive comments (`type:`, `noqa`, `pragma`, `pylint`, `fmt:`) and anything that looks like a path, a URL or a file name (`numpy/`, `numpy.org`, `numpy.py`) are left alone.
- Per block, pure, memoized; the saving is a few characters per mention, so it is small by nature.
- Pure and prefix-stable: the output is a pure function of the ordered blocks; the first copies are never touched.

## Kill switch and numbers

`CHEAPER_LAYER_ALIAS_CONTROL` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_text_layers.py` (handled comment shortened with the code identical (ast.dump equal), full-name marker and double import skipped, shadow/on/off). Touches only its own module, `code_layer.py` and one catalog
row; no routing, fingerprint, `app.py`, `router.py` or tagline edits. Session-level means all text blocks of the request
(system text, then USER text, in order; never a `tool_result` or an assistant turn). The first copy always stays in full
and a later copy depends only on earlier text, so earlier bytes never change between turns and the provider's cached
prefix stays stable.
