# Batch 4, family CONTAINERS: 20 new layers (owner's "Cheaper 3" paste, 2026-12-21)

All kind `code`, group `Code text`. Row file: `app/rows_b4_containers.py`. Engine: `seq_fold.py` (statement runs on one name; you OWN this file
for the batch, extend `KINDS`/`DEAD` for `deque` and `Counter` and add sort/copy/get semantics; keep every existing layer's tests green by
reading `tests/` that import it). Rules as in the strings family: pure, original kept, exact-span edits re-parsed, run under three skipped,
`# keep` comment skips, kill switch default off, oracle test per layer (execute original and rewrite on the same literal start, compare final
container and return values), tokens avoided logged as its own category. No sound token-saving rewrite means measure-only, said in the doc.
Already built, skip and map in the doc: set_clear_collapse, dict_clear_collapse, clear_collapse (list clear), dict_update_collapse,
insert_collapse (list insert), discard_collapse (set discard), pop_collapse (DICT pop), set_add_collapse, append_collapse. Read them first.

## Lists
sort_collapse (3+ `x.sort()` runs on one list: the later sorts are no-ops when the key and reverse are identical and nothing mutates between),
extend_iter_collapse (3+ `x.extend(<same pure iterable>)`: becomes one `x.extend(...)` of the repeated literal only when shorter),
index_collapse (LIST `.index(<literal>)` repeated on a literal list, replaced by the integer), count_collapse (LIST `.count`),
list_pop_collapse (3+ `x.pop()` on a literal list bound just above: becomes one slice assignment or a smaller literal),
copy_collapse (3+ `y = x.copy()` chained: copies of copies fold to one), list_extend_collapse (3+ `x.extend([...])` literals merge into one).
## Sets
set_update_collapse (3+ `s.update(<literal>)` merge to one), set_intersection_collapse, set_difference_collapse, set_union_collapse,
set_symdiff_collapse (3+ operations with literal operands fold into one operand or one literal, order-safe), 
## Dicts
dict_get_collapse (3+ `d.get(<same pure literal key>)` on a literal dict replaced by the value; skip a missing key unless a literal default),
popitem_collapse (3+ `d.popitem()` on a literal dict: LIFO order, becomes the remaining literal; measure-only if order cannot be proven).
## Deque and Counter
deque_clear_collapse, deque_appendleft_collapse, deque_append_collapse, deque_rotate_collapse (rotations add modulo len; only when the length
is known from a literal `deque([...])`), deque_popleft_collapse, counter_update_collapse (3+ `c.update(<literal iterable or mapping>)` into one).

Spec section 4 of each paste: Problem (a sequence of the same operation on one container is sent in full), Design (`<name>.py` detects the
sequence and rewrites it as one construction when later modifications are pure; original stays in the local cache), Guardrails (skip under
three, skip when marked as needing incremental construction, unit test collapses a run and leaves a short run, log tokens saved).
Duplicates in the paste (set-update x3, popitem x2, list-extend x3, list-clear, set-difference x2, intersection x2) are ONE layer each.
Tests `tests/test_b4_containers.py`; one doc per layer or a family doc plus per-layer stubs (the catalog `doc` file must exist).
