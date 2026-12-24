# Batch 4, family STRINGS: 24 new layers (owner's "Cheaper 3" paste, 2026-12-21)

All kind `code`, group `Code text`. Row file: `app/rows_b4_strings.py`. Engine: extend `chain_fold.py` or add `lit_call_fold.py`
(your choice; do not edit `seq_fold.py`). Every layer: pure, local, original kept (exact-span edit, re-parsed, compared), skipped when the
chain or run is under three (spec 1.3), skipped when a `#` comment sits inside the cut region, kill switch off|shadow|on default off,
logs tokens avoided (est, chars/3.5) as its own category. NEVER a rewrite that is not value-equal: prove each with an ORACLE (eval original and
rewrite on the literal, compare value and type). If no sound token-saving rewrite exists for a spec, ship it measure-only and say so in its doc.
Already built (skip, map in doc): ljust, rjust, center, lstrip, rstrip, join collapse; split_collapse, slice_simplify exist, read them first.

## Idempotent or composable str to str chains on a literal receiver (fold a chain of 3+ into one literal)
zfill_collapse (`.zfill(n)` chains; spec "string-zfill"), capitalize_collapse, title_collapse, swapcase_collapse (swapcase twice is identity),
casefold_collapse, upper_collapse, lower_collapse, expandtabs_collapse (`.expandtabs(n)` chains), translate_collapse (`.translate(table)` chains,
table a dict literal or `str.maketrans(<literals>)`), maketrans_collapse (3+ identical `str.maketrans(<pure literals>)` in one block share one
module-level name is NOT allowed (no new names): fold only when nested `.translate(str.maketrans(...))` over a literal; else measure-only).

## Non-chainable pure calls on a literal receiver (replace each call by its literal value when the SAME call appears 3+ times in a block)
startswith_collapse, endswith_collapse (bool), string_count_collapse (`.count`), string_index_collapse (`.index`, skip when it would raise),
rfind_collapse, rindex_collapse (skip when it would raise), partition_collapse, rpartition_collapse (3-tuples), rsplit_collapse,
splitlines_collapse (lists; mind keepends and the full separator set), bytes_split_collapse (bytes literal `.split`), bytes_decode_collapse
(`.decode(<literal enc>)`, only utf-8/ascii/latin-1 and only when it decodes cleanly).

## Statement runs on one name
array_byteswap_collapse (a run of N `x.byteswap()` statements becomes N mod 2: only when `x` was bound to `array.array(...)` in the block),
memoryview_release_collapse (a run of `x.release()` keeps one; release is idempotent).

Spec text per layer is in section 1 of each paste: Problem (repeated calls sent in full), Design (`<name>_collapse.py`, rewrite when all
args pure, original stays in the local cache), Guardrails (skip under three; unit test that a chain collapses and a short chain is untouched;
log tokens saved). Duplicated specs (zfill, partition, splitlines, rsplit appear twice) are ONE layer; say so in the doc.
Tests: `tests/test_b4_strings.py` (oracle per layer, short run untouched, comment untouched, shadow/on/off via `pre_forward`).
Docs: one doc per layer or one family doc plus a per-layer stub under `docs/infra-savings/2026-12-21-<slug>.md` (catalog `doc` must exist).
