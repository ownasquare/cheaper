# Batch 4, family CONSTANTS: 26 layers on two engines

Written 2026-12-21 by the batch-4 constants thread. Inventory: `2026-12-21-batch4-constants.md`. Rows: `cli/assets/gateway/app/rows_b4_constants.py`
(loaded by `layer_catalog.py`, see `2026-12-21-family-rows-discovery.md`). Tests: `cli/assets/gateway/tests/test_b4_constants.py` (written, not run:
the owner ordered every layer implemented first). Every layer is a thin module over `code_layer.CodeLayer`; kill switch
`CHEAPER_LAYER_<ID>` off|shadow|on, default off.

## The two engines

- `const_flow.py` (control flow on constants): decision rules over `const_branch.Site` (plans proved by `const_branch.attempt`), the
  `# keep` guard, `dedent_group` (a text plan that splices two statement groups), `make_unroll_transform` (loop_unroll with a loop-kind
  filter; `loop_unroll.unroll` gained an optional `kinds` argument, default unchanged), and `assert_transform` (measure only).
- `ctor_fold.py` (constant constructors): a finder per layer yields `(node, new text, options)`; `edit` proves it. Proofs: the called name is
  a builtin not rebound anywhere in the block, or a stdlib class imported once at module level; the edit is an exact-span text edit whose
  re-parse equals the tree with the node swapped for the finder's `expect` node; an ORACLE evaluates old and new (empty builtins, proven names
  only) but ONLY when the target is a pure literal shape: the proven constructor itself over literals, no nested call, no attribute but its own
  `module.Class` callee, at most 400 chars; any other target (for example `[a.b()] + [1]`) is never evaluated, so request text cannot run and they must agree in type, value and repr; the new text must be shorter; `# keep` or any `#`
  inside the span skips it.

## The 26 ids

Control flow (10): if_elif_simplify, if_const_simplify, while_const_simplify, while_true_simplify, try_else_simplify, for_range_simplify,
range_unroll, for_seq_simplify, for_else_const_simplify, assert_false_remove (MEASURE ONLY: `assert False` raises, it is not dead code).
Constructors (16): const_dict_simplify, const_list_simplify, const_tuple_pack, tuple_unpack_elide, const_bytearray_pack, const_slice_pack,
const_frozenset_pack, const_range_pack, const_namedtuple_pack, const_complex_pack, const_fraction_simp, const_decimal_simp,
const_datetime_simp, const_pathlib_simp, const_uuid_simp, const_bytes_simp.

## Mapping of the paste's duplicates

if_elif_simplify (listed three times) is one layer. const_bytearray_simp is const_bytearray_pack; const_frozenset_simp is const_frozenset_pack;
const_complex_simp is const_complex_pack. if_const_simplify overlaps `if_else_simplify` on a bare constant `if` (it is the narrower sibling with a
lower floor); for_range_simplify, range_unroll and for_seq_simplify share loop_unroll and differ in loop kind and bound.

## Honest limits

No tokenizer: savings are chars/3.5 estimates. Floors the spec leaves open (while_true_simplify, for_range_simplify, for_seq_simplify,
assert_false_remove: 50 tokens; the constructors: 15 tokens, tuple_unpack_elide 20) are the builder's choice and are written in each doc. Unrolling
rarely shrinks code, so the unroll layers fire rarely and loops with calls are never unrolled. Import proofs need the import in the same fenced
block; a block that names `Fraction` without importing it is left alone. A `# keep` inside any `for` loop of a block stops the unroll layers
for that block.
