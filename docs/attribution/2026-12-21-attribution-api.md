# Per-feature evidence: the gateway API (`/api/v1/attribution/*`)

Branch `claude/feature-analytics-78805f`, 2026-12-21. Additive: no existing route changes shape. Code:
`app/attribution_api.py` (routes and the parameter grammar), `app/attribution_report.py` (assembly),
`app/attribution_features.py` (one feature row), `app/attribution_fold.py`, `app/attribution_chats.py`,
`app/feature_verdict.py` (the ladder), `app/attribution_value.py` (the estimate interval),
`app/attribution_classes.py` (how each feature books). Tests: `tests/test_attribution_api.py`,
`tests/test_attribution_report.py` and the module tests.

## Routes

| Route | Answer |
| --- | --- |
| `GET /api/v1/attribution/features` | one row per registered feature plus `unregistered[]` (ids seen in the ledger or the per-call record that the registry does not list). Params: `window=all\|7d\|30d\|90d`, `from`, `to` (`YYYY-MM-DD` or epoch seconds), `tz`, `harness`, `served` (model id or `opus\|sonnet\|haiku\|other`), `effort` (the folded value Reports shows: `none\|low\|medium\|high`), `effort_raw` (the level the client sent, including `xhigh` and `max`), `mode=on\|shadow\|any`, `state` (a verdict code or family), `origin=builtin\|learner\|any`, `rank_by=value\|speed\|cost\|low_risk` (a sort plus a filter, never a state change; the word profile belongs to the savings-profiles lane), `limit` (1 to 1000, default 500). |
| `GET /api/v1/attribution/features/{id}` | the row, slices by `by=day\|harness\|served\|effort\|mode` (every slice row, plus the named remainder `unattributed`), the state history, the full skip table, the overhead histogram. 404 `unknown_feature`. |
| `GET /api/v1/attribution/chats` | keyset-paged chat spans: `limit`, `cursor`, `from`, `to`, `harness`. No text of any kind. |
| `GET /api/v1/attribution/timeline` | per feature, the intervals it was on or shadow, from the state log. |
| `GET /api/v1/attribution/bases` | the basis catalog (curated labels plus any label seen, as an estimate). |

Placement rules, each a test: every route is token-gated with the same dependency as `/api/v1/layers`; declared before
the `/{path:path}` proxy catch-all and closed by `/api/v1/attribution/{rest:path}`, which answers an unknown subpath
with a gateway 404 so a typo is never proxied upstream with the caller's key; none is on the admin CORS list (that list
handles `/api/v1/features` by exact path); unknown or malformed parameters are `400 bad_param` (`token`, the auth layer's own parameter, is accepted since 2026-12-23) and the offending value
is never echoed. `GET /healthz` gains the boolean `attribution`; a client asks for these routes only when it is true.
Every answer carries `Cache-Control: no-store`, `X-Cheaper-Attribution-Schema: 1` and `X-Cheaper-Attribution-Coverage:
<calls with a record>/<calls seen>`.

## The feature row (keys)

`id, label, group, origin, books, trait, risk, state_now, source, verdict{code, family, label, action, confidence,
sunset_candidate, sunset_blockers, since, reasons, caveats, progress}, grade{apply, value, overhead, quality},
exposure{seen_on, seen_shadow, eligible, chats, days_observed, days_on, first_seen, last_seen, ever_on,
age_days_in_mode}, action{applied, would_apply, observed, no_change, skipped{plumbing, workload, unclassified}, skip_top,
errors, silent, fire_rate{point, wilson95}, zero_upper95}, effect{booked_rows, tokens_avoided{in_tok, out_tok,
cache_read}, tokens_spent, net_tokens, est_applied_tokens, est_would_tokens, value_usd{lo, hi, stored, unpriced_events,
basis}, spend_fraction{lo, hi, n_ok}, confidence}, cost{overhead_ms{mean, p95, p50, n, coverage}, tok_per_ms},
guardrails, lab, progress, policy_v`. A canonical example is `cli/test/fixtures/attribution-features.json` (owned by the
CLI work). Envelope: `schema, policy_v, instr_v, generated_at, no_total, scope, coverage, thresholds, features,
unregistered, ranking{profile, ids, excluded}, reconcile{identity_checks}`.

## Reconciliation (published and tested)

R1 per layer, on the all-time window, `effect.booked_rows` and `net_tokens` equal `layer_summary()` (the same SQL:
`Metrics._LAYER_AGG_SQL`, so the two cannot drift); a bounded window reads the same aggregate with a `ts` filter and
R1 is only asserted when the window has no upper bound (savings are windowed by booking time, exposure by arrival: R7).
R9 `seen = A + O_est + O_zero + N + S + E + M` for every cell. R3 no key anywhere is named like a total, and no figure
is summed across features or added to routing savings (a scanner runs on every payload and a test shows it can fail).
R2 the slice rows plus the named `unattributed` remainder equal the feature's own totals.

## Not built here (named, not hidden)

`GET /api/v1/attribution/export` and the scorecard file, `GET /probe`, `POST /findings` (the local-model contract),
`POST /reset`, `PUT /config` (retention and holdout), daily rollups and raw-row compaction (`feature_daily`,
`chat_daily`, `verdict_log`), the `enrich=transcript` chat join, and the guardrail comparison (applied calls' error rate
against the others'); `guardrails` is `null`. `coverage.unparsed` and `coverage.other_path` are 0 by construction: the
middleware never reads a body, so a non-JSON call shows up as a `call_attr` row with no decision record, not as a count.

## After the design critic (what this API does differently from the design)

* `rank_by` replaces `profile` (see above); `ranking` carries `rank_by` and `changes_state: false`. Grades are `counted` for
  apply and overhead. The verdict families are `contributing`, `decide`, `fix_first`, `unmeasured`, `waiting`, `inactive`; the two
  contributing codes are `meaningful` and `minor`. Value is a "price range (estimator error not included)".
* `coverage.forget` states how many `cheaper forget` tombstones applied (`chats_excluded`, `calls_excluded`), how many matched
  no recorded chat (a client with no session header cannot be matched) and that the raw session ids in `decisions.session` and
  `layer_events.session` are untouched. The ledger rows of a forgotten chat are left out of `effect` and R1 names them as
  `forgotten_events` instead of hiding the difference from `/api/v1/layers`.
* `coverage.effort_vocabulary` says how many calls have both effort fields and how many differ.
* `guardrails` is the cache-break check: cache-read share of the applied calls against the others, observational, never causal.

## Fields for other surfaces (`Metrics.logs(include_attr=True)`)

Opt-in, default off (every log row and export is unchanged otherwise): `harness` (normalized id or `''`), `harness_basis`
(`x_cheaper_source`, `ua_rule:<id>` or `unknown`; never the user agent), `effort_raw`, `effort_applied` (set only where the
gateway applies a level, today the xAI route; otherwise `None`, never 0), `model_pick` (always `"unknown"`: whether a model was the
harness default or an explicit pick is not recorded anywhere), `provider` and `requested_provider` (from the model id:
the catalog family first, then prefix rules for ids it misses such as `mistral-large-latest`, `kimi-k2.6`, `qwen3-coder`;
`None` when nothing matches), `t_headers_ms`, `t_total_ms`. Code: `app/attribution_logs.py`; tests:
`tests/test_attribution_logs.py`.
