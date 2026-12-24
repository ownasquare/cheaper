# Batch 4, family DUNDERS: 27 new layers (owner's "Cheaper 3" paste, 2026-12-21)

Kind `code`, group `Code text`. Row file: `app/rows_b4_dunders.py`. Engine: `repeat_detect.py` (`SPECS`, `methods(...)`) and
`repeat_hoist.RepeatLayer`. You OWN `repeat_detect.py` for the batch: add a `methods_named(<dunder>)` selector and register one SPECS entry per
layer, so every layer is the usual thin module (`repeat_detect.build("<id>")`). Read `inst_extract.py`, `magic_extract.py`,
`classprop_extract.py` and `repeat_hoist.py` first. Existing `magic_extract` extracts ANY dunder and `classprop_extract` any property accessor;
the new layers are the per-name toggles the owner asked for, so they must detect ONLY their own method name and must not double-extract with
the generic ones (document how the generic layer and the named layer interact when both are on: the named layer runs and the generic one sees
the already-shortened block).

Every layer: a session-level extraction of a repeated definition. It applies only after the SAME normalized method body has appeared at least
THREE times (spec 2.3, threshold 3), later occurrences become a short application of the shared method, the original stays in the local cache, a
unique method is sent in full, tokens avoided are logged as their own category, kill switch default off. Honesty rule: if the hoist reference
cannot be expressed as valid, value-equal Python (a method body that closes over class-specific names), the layer must leave that method intact
and count it as `skipped:class_specific`.

Ids (the paste's section 2, one per dunder): init_extract (`__init__`), del_extract (`__del__`, appears twice), repr_extract (`__repr__`,
three times), eq_extract (`__eq__`, twice), hash_extract (`__hash__`, twice), len_extract (`__len__`, three times), getitem_extract,
setitem_extract, enter_extract (`__enter__`), call_extract (`__call__`), bool_extract (`__bool__`), iter_extract (`__iter__`), setattr_extract,
delattr_extract, getattribute_extract, format_extract (`__format__`), ne_extract, lt_extract, le_extract, ge_extract, gt_extract, add_extract,
sub_extract, plus dunder_extract (the first paste's generic "dunder-method", a normalized body that appears more than twice, limited to the
methods that no named layer owns), setter_extract (`@x.setter`), deleter_extract (`@x.deleter`), getter_extract (`@x.getter`).
Duplicated paste specs are ONE layer each (say so in the doc).

Tests `tests/test_b4_dunders.py`: per layer, a block with the method repeated three times is shortened (oracle: the shortened program defines
equal behaviour, check by executing both and calling the method), a block with a unique method or only two copies is untouched, shadow/on/off,
and generic-versus-named interaction. Docs: one family doc plus a per-layer stub under `docs/infra-savings/2026-12-21-<slug>.md`.
