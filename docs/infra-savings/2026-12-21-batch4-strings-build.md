# Batch 4, family STRINGS: what was built (24 layers)

Written 2026-12-21 by the batch-4 strings thread. Inventory: `2026-12-21-batch4-strings.md`. Engine: `app/str_fold.py` (new; it
reuses the position helpers of `chain_fold.py` and `text_edit.py` without editing them). Rows: `app/rows_b4_strings.py`. Tests:
`tests/test_b4_strings.py`. Each layer has its own doc `2026-12-21-<id with dashes>.md`.

## The three makers

- CHAIN (10 layers): three or more nested calls of one method. A str-literal receiver is evaluated with Python's own methods and
  replaced by its `repr`, only when shorter. On a name, only zfill (widest literal width stays) and expandtabs (first call stays)
  have a proof and are collapsed; the other eight are measure-only on a name.
- CALL (12 layers): three or more identical pure calls on a literal receiver, each replaced by its value computed by the real
  method; a call that would raise is left alone.
- RUN (2 layers): three or more `x.byteswap()` or `x.release()` statements, only on a name bound once to `array.array(...)` or
  `memoryview(...)` earlier in the same statement list.

Every edit is an exact-span text edit; the edited block is re-parsed and compared with the tree the edit claims to produce.

## Ids built (24)

zfill_collapse, capitalize_collapse, title_collapse, swapcase_collapse, casefold_collapse, upper_collapse, lower_collapse,
expandtabs_collapse, translate_collapse, maketrans_collapse, startswith_collapse, endswith_collapse, string_count_collapse,
string_index_collapse, rfind_collapse, rindex_collapse, partition_collapse, rpartition_collapse, rsplit_collapse,
splitlines_collapse, bytes_split_collapse, bytes_decode_collapse, array_byteswap_collapse, memoryview_release_collapse.

## Measure-only parts (said plainly)

- upper, lower, casefold, capitalize, title, swapcase, translate and maketrans chains on a NAME: no proof of idempotence over every
  Unicode string, so they are counted (`skipped: not_literal`) and never rewritten. The inventory's "swapcase twice is identity"
  is false: `"\u00df".swapcase().swapcase()` is not `"\u00df"`.
- maketrans: three or more identical `str.maketrans(<literals>)` calls are counted (`repeated_maketrans`); a shared name would be a
  new name, which is not allowed. Only the nested `.translate(str.maketrans(...))` chain on a literal is folded. translate_collapse
  also folds maketrans tables; if both layers are on, whichever runs first folds and the other finds nothing.

## Already built, not rebuilt (mapping)

ljust, rjust, center, lstrip, rstrip and join collapse are `ljust_collapse`, `rjust_collapse`, `center_collapse`, `lstrip_collapse`,
`rstrip_collapse`, `join_collapse` (all over `chain_fold.py`). The split set is `split_collapse.py` (indexed chains) and the slice set
is `slice_simplify.py`; both exist and were not touched. The paste's duplicated specs (zfill, partition, splitlines, rsplit) are one
layer each.

## Honest numbers and status

Estimates only (chars over 3.5, no tokenizer), booked as tokens avoided. No real-traffic ceiling was measured; all layers default off.
Tests are written and NOT run: the owner ordered every layer implemented first and tested last. Pinned tests that count `LAYERS` or
`FEATURES` are for the later test pass.
