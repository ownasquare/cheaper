# `cheaper estimate` — cost before a job runs (backlog B11, #119)

**Status:** implemented on branch `wt/report-insights` (2026-12-15). Not published to npm.

```
cheaper estimate --tokens 400k --out 20k --model claude-opus-5
cheaper estimate --tokens 1.2M            # every family's cheap / mid / top route target
cheaper estimate --tokens 50000 --json    # schema cheaper.estimate/1
```

- Each tier is priced at `pricing.ROUTE_TARGET_BY_TIER[family][tier]`, the model Cheaper would really route to,
  using `pricing.costOfModel` over the active catalog. With `--model`, the model itself is priced too, and each
  tier shows how much less (or MORE) it would cost.
- Counts are what you supply (`400k`, `1.2M` and `12,000` are all accepted). Nothing is tokenized, and fresh
  input is assumed, with no cache discount.
- A model the catalog does not know prints "no published rate", never `$0.00`.
- Tests: `cli/test/insights.test.js`. The prices are asserted equal to `costOfModel` for the same tokens, so a
  catalog refresh does not break them.
- Not done here: the gateway-side pre-send size warning (#58, #89). That belongs to the gw-cache-guard lane.
