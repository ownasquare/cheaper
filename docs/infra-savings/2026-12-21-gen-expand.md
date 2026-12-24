# gen_expand: Small generator expansion (gen_expand)

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Spec: `2026-12-21-gen-set-spec.md`, section 1. Module: `cli/assets/gateway/app/gen_expand.py` (thin module over `expr_edit.py`, `expr_expand.py`, `const_eval.py` and `code_layer.py`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py` and `test_gen_expand_spec.py`. Engine doc: `2026-12-21-expr-fold-engine.md`.

## What it does

A generator expression over a small constant source (5 elements or fewer), as the sole argument of sum/min/max/any/all/sorted/list/tuple/set/frozenset (builtin) or a str literal's join, is replaced by the list literal it would yield, only when shorter. A free-standing generator is never replaced (it is lazy and one-shot).

## How, and the honesty note

A generator over a small constant source (5 elements or fewer: a tuple, list, str or builtin `range`) whose element expression and filters are pure constants is evaluated and replaced by the list literal it would yield, ONLY when it is the sole argument of a consumer that reads it once, in order: `sum min max any all sorted list tuple set frozenset` (the name must be the builtin: nothing in the block binds it) or `'sep'.join(...)` on a str literal. A free-standing generator is lazy and one-shot, so replacing it would change its type and is never done. Growth is refused by the engine.

Example: `sum(i * 2 for i in range(5))` becomes `sum([0, 2, 4, 6, 8])`.

## Guardrails, as built

- Python-tagged fences only, system and user text only; `x-cheaper-literal` skips a request. Needles keep a non-matching block to one substring test.
- Every edit is proved: re-parsed and compared with the expected tree (`verify_failed` on any mismatch), the whole block re-parsed, and a result that is not shorter is refused (`no_gain`). The output is a pure function of the text, memoized by content hash.
- Threshold 5 elements.
- More than 8 generator expressions in one block: the block is left alone (cost bound, see "Latency").
- After `from x import *` no builtin name is trusted (`expr_util.is_builtin`, `06f9e3ca`), so those consumers and `range` stay. `join` on a str literal over a literal source still expands: an import cannot rebind it.

## Kill switch and toggles

`CHEAPER_LAYER_GEN_EXPAND` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the request header `x-cheaper-layers-off: all|gen_expand` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin page list it from one catalog row in `layer_catalog.py`. Shadow records what `on` would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5` with basis `chars_over_3.5_no_tokenizer`, an estimate booked as `tokens avoided`, separate from routing savings. No prompt text is recorded. No measured ceiling on real traffic exists yet; this construct is uncommon in real prompts, which is why the layer is default-off and shadow-first.

## Spec conformance

Checked 2026-12-24 by reading the code against the owner spec (`2026-12-21-gen-set-spec.md`).
"Test" names are in `test_gen_expand_spec.py`, run as recorded under "Tests".

| Owner rule | Verdict | Evidence |
|---|---|---|
| §1.2 A module detects generator expressions whose source is a small constant | narrower | Sources read: a tuple or list of constants, a str literal, `range` of int constants (`expr_expand.source_values`). A name bound to a constant is not followed. Element and filters must be pure constants. Only as the sole argument of a reading builtin or `str.join`, only when shorter. A block with more than 8 generator expressions is left alone (see "Latency"). |
| §1.2 Default threshold 5 elements | narrower | 5 expands, 6 stays (`test_five_elements_expand_and_six_stay`). Fixed at 5 with no setting, so the output depends only on the text. |
| §1.2 The generator is replaced with an explicit list or sequence | conforms | A list literal (`test_every_consumer_gets_the_same_value_from_the_list`). |
| §1.2 The original generator remains in the local cache | narrower | The memo keeps only the rewritten text, and the model has no way to ask a proxy for the original. The same for every layer. |
| §1.3 Skipped for generators larger than the threshold | conforms | `test_five_elements_expand_and_six_stay`. The source is counted, not what a filter keeps (`test_the_size_counted_is_the_source_not_what_the_filter_keeps`). |
| §1.3 Skipped for content marked as needing the generator form | conforms | `# keep`, `exact`, `symbolic`, `explicit` or `literal` on a line of the expression (`test_a_marked_line_keeps_the_generator`); the `x-cheaper-literal` header skips a request. `# generator` is not a mark. |
| §1.3 A unit test: small expands, larger is intact | conforms | `test_five_elements_expand_and_six_stay`. |
| §1.3 All expansions are logged with tokens saved | conforms | One event per call, one ledger row when applied and the call succeeded (`test_the_gateway_stage_books_tokens_saved_only_when_it_applied`). An estimate, chars / 3.5. |
| §7 Generator expansion ships first | conforms | Built; off by default. |
| §7 Logging and temperature follow; batching is phase two | N/A | Other layers. |
| §7 Tokens and dollars avoided are distinct categories in the tagline and dashboard | gap outside this lane | See "Gaps outside this lane". |
| §7 No layer's savings are blended into routing savings | conforms | The row is booked under `gen_expand` (`more_layers._Sink.flush_code`). |
| §8 No routing, fingerprint or effort code is modified | conforms | This module imports only `code_layer`, `expr_edit`, `expr_expand`. |
| §8 Every layer has a kill switch | conforms | `test_every_kill_switch_leaves_the_callers_body`. |
| §8 At most 200 ms added p95 | conforms up to 20,000 characters; gap at 60,000 | 155 ms at 20,000 and 460 ms at 60,000 with 8 generators. See "Latency". |
| §8 All savings are attributed separately | conforms | As for §7 above. |
| §8 Local-only constraints on expansion are absolute in v1 | conforms | Pure functions of the text; no network or file access in the module or its imports' transform path. |

### Is expanding only a sole builtin or `join` argument the right narrowing?

Yes. A generator is lazy and can be read once; a list is neither. `g = (i for i in (1, 2))` followed by `next(g)` fails on a
list, and a second read of a list yields the items again (`test_a_free_standing_generator_behaves_differently_from_a_list`,
`test_a_generator_that_may_not_be_read_once_by_a_builtin_stays`). A builtin that reads its only argument once, in order,
gives the same value for either. A shadowed name, a second argument or a keyword leaves that guarantee, so those stay.

It is stricter than needed in places: `for x in (...)`, `enumerate`, `zip`, `dict(...)` and `sum(gen, 10)` are not expanded.
One limit cannot be closed: a `sum` or `range` rebound outside the fenced block is invisible to the proof.

## Gaps outside this lane

- The basis `chars_over_3.5_no_tokenizer` is missing from `LAYER_BASES` (`tagline.js`) and `LS_BASES` (`dashboard.html`), so
  no dollars are shown for this layer (spec `004`, follow-up D1; not re-checked here).
- Closed 2026-12-24: `expr_util.is_builtin` now answers no after `from x import *`, so `list_expand` and `dict_expand`
  are covered too. This module's own guard stays.
- On Python below 3.10, `const_scope._binds_here` raises (`ast.MatchAs` is missing), so every layer that asks
  `is_builtin` rewrites nothing and counts `error`. CI and the image are 3.11.
- `expr_util.is_builtin` walks the whole tree on every call, which is why this module needs a cap.
- `expr_expand.source_values` calls `len(range(...))`, which raises for an enormous range. The engine then returns the whole
  block unchanged, so other expansions in that block are lost. Nothing is rewritten wrongly.

## Latency

p95 in ms, measured 2026-12-24 at `4b8c9377`, Python 3.11.0, arm64 remote Mac (FMP), `process_text` with the memo cleared before
each call, 200 calls (100 where marked `*`, the 45 s limit per case).

| Block size | no generator | 1 | 8 | over the cap (122 / 497 / 1495) |
|---|---|---|---|---|
| 5,000 | 6 | 17 | 42 | 2 |
| 20,000 | 21 | 63 | 155 | 9 |
| 60,000 | 62 | 189 | 460 `*` | 29 |

Over 200 ms only at 60,000 characters, the engine's largest block. The added time is per python block, so a request with several
large blocks adds them up. Before the two bounds in this module (at `c4f788ea`): 435 ms at 20,000 characters with 10 generators
and 25 s with 497. The bounds: the replacement keeps the call's parentheses so all edits are proved at once, and a block with more
than 8 generator expressions is left alone (counted as `too_many_generators`). 16 measured 279 ms at 20,000, hence 8.

## Tests

Run 2026-12-24 at `4b8c9377` on `origin/dev`, Python 3.11.0, through heavy-run: `test_gen_expand_spec.py` and
`test_expr_fold_layers.py`, `182 passed`. With the star-import check in `expr_util.is_builtin` and the generator cap both broken,
three named tests failed (the two `test_a_star_import_keeps_a_generator_that_needs_a_builtin` cases and
`test_a_block_over_the_generator_cap_is_left_alone_and_counted`); both files were then restored. The family test runs the original
and the rewrite and compares outcomes, checks non-qualifying constructs byte for byte, idempotence, and shadow/on/off through
`pre_forward`.

## What else it touches

`layer_catalog.py` (one row); `features.py` and `layer_kit.LAYERS` are generated from it. Nothing in routing, fingerprints or effort.
