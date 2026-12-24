# One id normaliser (spec 006 T002, FR-015, A6)

**What**: `cli/assets/gateway/app/model_discovery.py` no longer has its own `canonical_model_id`. It uses
`pricing.canonical`, the spelling the price list is matched by.

**Why**: the two copies differed. The discovery copy did not strip `global.anthropic.`, so an account whose model
list reports only that form (a partner cloud) never matched an approved candidate and kept the default.

**Affects**: `app.py` imports only `extract_available_ids` and `select_model_map`; neither signature changed.
`select_model_map` behaves as before (changing it is T030).

**Test**: `tests/test_model_discovery.py::test_discovery_uses_the_price_lists_normaliser_for_every_id_and_alias`
(every list id and alias, plain and in `global.`, `us.`, dated and `models/` forms). It failed before the change on
`global.anthropic.claude-fable-5-2`.
