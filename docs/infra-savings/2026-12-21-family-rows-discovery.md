# Family row files: how parallel layer builds register without editing one file

**What changed.** `cli/assets/gateway/app/layer_catalog.py` now appends the rows of every `rows_<family>.py` file beside it
(each exposes `ROWS`, a tuple of the same row dicts `ROWS` holds). A row whose id is already taken, and a file that fails to
import, are skipped, so a broken family can never take the catalog or the gateway down.

**Why.** The all-layers build put every row in one tuple, which made each parallel thread a merge conflict. A family writes
only its own `rows_<family>.py`, its modules, its tests and its docs.

**What it affects.** `layer_kit.LAYERS`, `features.FEATURES`, `more_layers.apply_more`, `GET/PUT /api/v1/features`, the desktop
panel and the web admin page all read the catalog, so a row in a family file shows up in all of them. Nothing else changed.

**Test.** `cli/assets/gateway/tests/test_layer_catalog_family_rows.py` (a family file adds rows; a duplicate id and a broken file are skipped;
the real catalog has unique ids).
