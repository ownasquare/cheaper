# Batch 4, family dunders: 27 layers built

Written 2026-12-21. Inventory: `2026-12-21-batch4-dunders.md`. Row file: `cli/assets/gateway/app/rows_b4_dunders.py`. Tests: `cli/assets/gateway/tests/test_b4_dunders.py` (written, not run: the owner ordered implementation first).

Layers (all kind `code`, group `Code text`, threshold 3, default off): `init_extract`, `del_extract`, `repr_extract`, `eq_extract`, `hash_extract`, `len_extract`, `getitem_extract`, `setitem_extract`, `enter_extract`, `call_extract`, `bool_extract`, `iter_extract`, `setattr_extract`, `delattr_extract`, `getattribute_extract`, `format_extract`, `ne_extract`, `lt_extract`, `le_extract`, `ge_extract`, `gt_extract`, `add_extract`, `sub_extract`, `dunder_extract`, `setter_extract`, `deleter_extract`, `getter_extract`.

How they differ from the generic layers: each detects only its own name (`repeat_detect.methods_named`, `methods_other_magic`, `accessors`), and a method that
closes over class-specific names (own class name, `super()` with no arguments, `__class__`, mangled privates) is left intact and counted `skipped.class_specific`.
`dunder_extract` takes every dunder no named layer owns. Paste specs listed twice are one layer each. Engine change: `repeat_hoist.Cand` gained `skip` (default empty).
Honest numbers: estimates only (chars removed / 3.5), no measured saving on real traffic yet. Measure-only: none; every layer has a sound wire form.
