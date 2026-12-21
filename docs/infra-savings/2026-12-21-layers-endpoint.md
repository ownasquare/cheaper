# `GET /api/v1/layers`: reading what the layers did

Date: 2026-12-21. Status: on `dev`, read-only, token-gated.

## Why it exists

After the "more" seam landed (`e5d2ac4`), the reason given for landing it was that `shadow` mode would let real
traffic say whether the layers are worth keeping. That was not yet true: nothing in the gateway exposed
`layers.COUNTERS` (the trim seam's tallies), `more_layers.COUNTERS` (this seam's) or `Metrics.layer_summary`
(the `layer_events` totals). A layer in `shadow` recorded its decisions into memory no one could read. This route
is that reader. It covers both seams, not just the "more" one.

## What it returns

`modes` (each layer's mode as this process reads it now), `trim_enabled`, `counters` (`trim`, `more`: in-process
tallies, reset on restart, labelled `counters_scope`), `events` (`Metrics.layer_summary`, optionally scoped by
`?session=` and `?since=` epoch seconds; a bad `since` is a 400, an empty one is ignored) and `estimated_layers`
(`delta`, `hoist`).

## Rules it keeps

- **Token-gated** like every other usage route; added to `test_auth.GATED`, so the 401 without a token, the header
  and the query-string forms are all covered by the existing matrix.
- **Declared before the `/{path:path}` catch-all**, which would otherwise proxy it to the provider. A test asserts
  the upstream saw no request.
- **No totals across layers.** `events` holds rows for trim, delta and hoist only, and delta and hoist rows are NET
  ESTIMATES (basis `net_cache_estimate`) while trim's are the provider's own gross figure. Adding them is adding two
  different things, so the response names the estimated layers and sums nothing itself. budget and prefetch claim no
  saving and write no row; read them in `counters.more` (`budget.apply`, `budget.skip:has_tools`, `prefetch.noop`...).
- Read-only: one `SELECT` through `layer_summary`, on a worker thread like `/analytics/v1`.

## How to measure with it

Set `CHEAPER_LAYER_BUDGET=shadow`, `CHEAPER_LAYER_HOIST=shadow`, `CHEAPER_LAYER_DELTA=shadow` and
`CHEAPER_LAYER_PREFETCH=shadow`, send traffic, then read `counters.more`. In `shadow` the layers decide and count
but change nothing, so `budget.shadow` says how many requests the hint would have reached, `delta.shadow` and
`hoist.shadow` how many would have been marked, and `prefetch.*` how often a prediction was made. Moving a layer to
`on` then gives the second group; `layer_events` rows (delta, hoist) carry the provider-reported cache usage.

## Files and proof

`app/app.py` (one `import layer_kit`, one route), `app/more_layers.py` (`ESTIMATED_LAYERS`),
`tests/test_layers_endpoint.py`, `tests/test_auth.py` (one path added to `GATED`). Tests and the mutation check are
recorded in the board row and the landing commit message.

## Not verified

- A running gateway: every test is in-process against a fake upstream.
- That `counters.more` is enough to decide anything. For budget it now holds the outcome too: per group (`on`
  hinted, `shadow` unhinted control) and task class, `budget.out_n.<group>.<class>` and `budget.out_sum.<group>.<class>`
  are the count and the sum of provider-reported output tokens, so each mean is one division. Counts and sums only, no
  text. A call whose output tokens are unknown adds to neither. Delta and hoist write `layer_events` rows with the
  provider's cache usage in `detail`. Whether the difference between the two means is large enough to matter, and
  whether the shorter answers are as good, is not measured here: there is no quality measure.
