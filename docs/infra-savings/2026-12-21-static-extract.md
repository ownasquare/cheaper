# static_extract: Repeated module-level function extraction

Written 2026-12-21. Spec: the owner's `join 2` set, section B (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-hoist-engine.md`. Module: `cli/assets/gateway/app/static_extract.py`. Catalog row: `layer_catalog.py`.

## What it does

A module-level function pasted again, unchanged, in several python blocks of the session.

Wire form of a later copy: `def slugify(text): ...  # identical to slugify above`

## Guardrails as built

- Counted over the python-fenced blocks of the WHOLE request (system text, then USER text, in order), never a
  `tool_result`, an assistant turn or a thinking block. The first 3 occurrences stay byte-identical; only from the fourth identical copy on.
- A later copy is replaced only by a form the model can resolve from text it still sees in the same request (the
  spec's local cache has no wire path). The result must parse, be shorter, and the line must end in nothing but a comment.
- The pattern key is `ast.dump` with the class name and the receiver masked, so equal definitions on different classes
  match; any difference (a name, a default, a decorator, one statement) is a different pattern and is sent in full.
- Stub bodies (`pass`, `...`, a lone docstring) are never counted. A rewrite that saves less than the comment costs is
  skipped (`skipped.no_gain`). Blocks over 60,000 characters or that do not parse are left alone.
- Pure and prefix-stable: a later copy depends only on earlier text, so earlier messages never change between turns.

## Kill switch and numbers

`CHEAPER_LAYER_STATIC_EXTRACT` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_hoist_layers.py` (shortened after the threshold, unique pattern in full, first
copies identical, pure and prefix-stable, shadow/on/off, session-level counting across messages). Touches only its own
module, `repeat_hoist.py`, `repeat_detect.py` and one catalog row; no routing, fingerprint or app edits.

## Conformance to the owner's spec (2026-12-24)

Spec: `2026-12-21-join-set-spec.md` section 2. It asks for a **static method** repeated across classes to be shortened
after three copies, a unique one sent in full, extractions logged with tokens saved, and a kill switch. Tests:
`cli/assets/gateway/tests/test_static_extract_spec.py`.

| Spec clause | State |
| --- | --- |
| Static methods across classes | **Delivered by another layer.** `static_extract` reads module-level functions only; `staticmethod_extract` (rjust 2 set, same wording) shortens `@staticmethod`. To get the spec behaviour set `CHEAPER_LAYER_STATICMETHOD_EXTRACT`, not this layer's variable. Not duplicated here, so one definition is claimed once. |
| After at least three | Conforms: copies 1 to 3 byte-identical, the fourth is shortened. |
| Unique sent in full | Conforms. |
| Original kept in a local cache | No wire path (the model cannot ask a proxy). The first copies stay in the request instead. |
| Logged with tokens saved | Conforms when `on` and the call succeeds: one `static_extract` row, `tokens_avoided` estimated as characters over 3.5. `shadow` counts and books nothing. No prompt text in the row. |
| Kill switch | Conforms: env `off` (default), `x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`. |
| No prompt text on disk | The layer writes none; its memo is in memory. |
| At most 200 ms added p95 (section 8) | **Not met on large requests.** Cold CPU time, one probe per size under load average 28: 10 KB of python 13 ms, 41 KB 53 ms, 103 KB 130 ms; a 1.1 MB body took 1.7 s p95 wall. Most of the per-function cost is an unneeded `deepcopy` in `repeat_detect.dump` (engine file, not edited). |
| Distinct tagline and dashboard category (section 7) | Partly. The row is separate from routing savings and shown under the layer's name, but the basis `chars_over_3.5_no_tokenizer` is not in `tagline.js` `LAYER_BASES`, so by its code the tagline prints "basis not stated" and no dollars (read, not run). Tagline not edited. |

### Open gaps (both strict `xfail` tests)

1. The spec names this module for static methods (owner: keep the two layers, or rename).
2. **The pointer can be wrong.** With copies v1, v1, v1, then a same-named v2, then v1, the last copy becomes
   "identical to slugify above" while the nearest `slugify` above is v2. The label comes from `repeat_hoist` (engine
   file). Keep the layer `off` or `shadow` until the engine stops rewriting a name that has two bodies.

What else it touches: nothing outside this module's docstring, the new test file and this section. No routing,
fingerprint, effort, engine, tagline or dashboard code.

### Test evidence (2026-12-24)

CI run 51560482935 (`dev` at `cfbb6a65`, `python3 -m pytest cli/assets/gateway/tests -q`): 18 failed, 14854 passed,
2 skipped, 6 xfailed, and no failure names `test_static_extract_spec.py`. `-q` prints no passing names, so that the file
ran is inferred from the directory-wide command. No local pytest run exists (`heavy-run` refused for memory pressure).
