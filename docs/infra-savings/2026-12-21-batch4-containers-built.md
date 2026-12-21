# Batch 4, containers family: what was built (2026-12-21)

Inventory: `2026-12-21-batch4-containers.md`. Engine: `cli/assets/gateway/app/container_fold.py` (new; `seq_fold.py` is untouched, so
every existing layer behaves exactly as before). Rows: `cli/assets/gateway/app/rows_b4_containers.py` (20 rows, loaded by
`layer_catalog`). Tests: `cli/assets/gateway/tests/test_b4_containers.py` (written, not run: the owner ordered every layer
implemented first and tested last).

## Built (20 layers, one doc each: `2026-12-21-<id with dashes>.md`)

Lists: sort_collapse, extend_iter_collapse, index_collapse, count_collapse, list_pop_collapse, copy_collapse, list_extend_collapse.
Sets: set_update_collapse, set_union_collapse, set_intersection_collapse, set_difference_collapse, set_symdiff_collapse.
Dicts: dict_get_collapse, popitem_collapse.
Deque and Counter: deque_clear_collapse, deque_appendleft_collapse, deque_append_collapse, deque_rotate_collapse,
deque_popleft_collapse, counter_update_collapse.

## Already built, skipped (mapping of the inventory's duplicates and neighbours)

set_clear_collapse, dict_clear_collapse, clear_collapse (list clear), dict_update_collapse, insert_collapse (list insert),
discard_collapse (set discard), pop_collapse (DICT pop), set_add_collapse and append_collapse exist and were not rebuilt. The paste's
duplicates map to one layer each: set-update x3 = set_update_collapse, popitem x2 = popitem_collapse, list-extend x3 =
list_extend_collapse (a distinct-operand merge) with extend_iter_collapse (identical operands, repeat form), set-difference x2 and
intersection x2 = one layer each. List `.pop()` (no key) is list_pop_collapse, separate from the dict pop_collapse.

## The rewrite forms (all pure, exact-span, re-parsed and ast-compared)

- FOLD: `x = <literal>` then three or more ops on `x`; the original statements are executed and the final value rendered. Used for
  every layer whose ops are order-dependent (pop, popitem, popleft, rotate, sort).
- MERGE: ops on a proven container that is not bound just above merge into one op with the combined operand (union, intersection,
  difference, symmetric difference, concatenation, summed counts, `extend`/`extendleft` for deque appends). The first op's syntax is
  kept, so a rebinding form (`s = s | {..}`) never turns into an in-place one.
- DEAD: deque `.clear()` runs drop the never-raising ops before the last clear.
- KEEP-ONE: identical `.sort()` repeats on a closed-world literal list.
- CONSTANT: `.index/.count/.get` of a literal on a never-mutated literal container, same call three times, becomes the value.
- COPY: copy-of-copy chains drop intermediate names that nothing else mentions.

## Measure-only parts, said plainly

No layer here is measure-only as a whole. Parts with no sound rewrite are not attempted: a deque rotate on a deque not built just
above (the length is unknown), a popitem or popleft run on a container not built just above (the order and emptiness are unknown),
`.get` of a missing key without a default, and a `.get` whose value is a list or dict (aliasing). `deque` and `Counter` are only
trusted when the block imports them from `collections` itself.

## Numbers and risks

Savings are chars-over-3.5 estimates logged as their own category. The one assumption beyond the existing family is copy_collapse:
it removes intermediate NAMES, which is value-equal inside the block but treats the block as the whole program (the dead-drop
layers make the same assumption about reads between statements).
