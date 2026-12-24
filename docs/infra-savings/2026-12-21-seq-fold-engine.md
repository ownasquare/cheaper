# seq_fold: the shared engine of the ten sequence-collapse layers

Written 2026-12-21 by the seq-fold build thread against `origin/dev`. Module: `cli/assets/gateway/app/seq_fold.py`
(pure; `make_transform(method, kind, dead=, parity=)` returns the `src -> (new_src, edits, skipped)` transform that
`code_layer.CodeLayer` runs). Layers: `insert_collapse`, `append_collapse`, `set_add_collapse`, `discard_collapse`,
`clear_collapse`, `set_clear_collapse`, `dict_update_collapse`, `dict_clear_collapse`, `reverse_collapse`,
`pop_collapse` (one doc each, same date). Tests: `cli/assets/gateway/tests/test_seq_fold_layers.py`.

## Why

Code that builds a container one statement at a time (`xs = []` then `xs.append(..)` many times) is sent in full although
the end state fits in one literal. Spec sections 1 of the ten sets: collapse a sequence of three or more calls on the
same container; leave shorter ones alone and leave a container "needing incremental modification" alone.

## The three rewrites

- FOLD: `name = <literal or empty constructor>` followed by three or more `name.<method>(<pure literal args>)`
  statements becomes `name = <final literal>`. The final value is computed by executing only those validated
  statements (Assign and literal-argument calls, builtins limited to list, set, dict), rendered deterministically (sets
  sorted by their element text, so the cached prefix does not move with the hash seed), evaluated again and compared.
- DEAD-DROP (the three clear layers): three or more `.clear()` calls interleaved with pure additions on one name keep the
  last `.clear()` and what follows it; nothing reads the name in between, so everything earlier is dead.
- PARITY (`reverse_collapse`): three or more `.reverse()` calls on a proven list keep none or one by parity.

## Guardrails

- Literal means int, str, bool, None, negative int and tuples, lists, sets, dicts of those; no float, bytes or names.
- A proven receiver (dead-drop and parity) has every binding of the name in the block as an Assign of that kind, one
  earlier in the same statement list; parameters, globals, loop targets, imports and walrus targets disprove it.
- `list(...)`, `set()` and `dict()` are trusted only when the block never rebinds those names.
- Statements must sit alone on whole lines; any comment (`# keep` is reported as `keep`) or backslash leaves the run alone.
- Edits are exact-span; each is applied in isolation, re-parsed and its `ast.dump` compared with the expected tree.
- Skip reasons counted: `short_run`, `keep`, `comment`, `layout`, `not_provable`, `would_raise`, `unrenderable`,
  `oracle_mismatch`, `no_gain`, `verify_failed`.

## Honest numbers and switches

Saving is `chars / 3.5` (no tokenizer) and booked as tokens avoided, not routing savings. Each layer has its own switch
`CHEAPER_LAYER_<ID>` (off, shadow, on; default off), the `x-cheaper-layers-off` header and `CHEAPER_LAYERS_DISABLE`.

## What it touches

Nothing in routing, fingerprints or effort. Each layer is one catalog row in `layer_catalog.py`.
Written, not yet run: the owner ordered every layer implemented before any test run.
