# Batch 4 (Cheaper 3 paste): what was built and how it was tested

**Built, 2026-12-21:** 153 new layers in six families, each with a module, a catalog row, a doc and tests, default off, kill switch
`CHEAPER_LAYER_<ID>`. The catalog went from 124 to 277 rows (unique ids, every `doc` file exists). Family inventories:
`2026-12-21-batch4-{strings,containers,dunders,sampling,context,constants}.md`; each family also has a "built" doc with what was measure-only.
Toggles: the gateway `GET/PUT /api/v1/features`, the desktop panel and the web admin all list the catalog, so every row has a toggle in all three.

**Measure-only (no sound shorter rewrite):** all 22 sampling layers (the API rejects sampling fields on current models), `toolerror_cache`,
`assert_false_remove` (`assert False` raises), the case-method and `translate` chains on a name (idempotence not provable; `swapcase` twice is not
identity because of the German sharp s), repeated `str.maketrans` calls. Paste duplicates are one layer each.

**Test run (blast radius, local through heavy-run, 29 files):** 3640 passed after three fixes, 0 failed.
Failures found on the first run (the first run of never-run tests), each read against its module:
- `sampling_plan._PARAMS` lacked `min_p` and `mirostat_tau`, so an explicit client value was not seen (4 tests): source bug, fixed.
- Context reorder advice saves no tokens, so `est_basis` is None by design (`context_advice` books `BASIS if est else None`): test bug, fixed.
- `memoryview.released` does not exist on Python 3.11: test bug, replaced.
- `test_more_layers_seam` (2) and `test_layers_endpoint` (1) failed only because the real `~/.cheaper/features.json` has `hoist` on; with an empty HOME
  (and `PYTHONUSERBASE` kept) all 17 pass. Environmental, not caused by this batch.

**Not run:** the whole gateway suite, p95 overhead measurement, a real-traffic saving figure (every number is an estimate, chars / 3.5),
the desktop and web suites (they hold no per-layer code), and `copy_collapse` drops intermediate names (safe only if nothing outside the block reads them).
