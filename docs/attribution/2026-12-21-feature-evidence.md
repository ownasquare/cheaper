# Feature evidence: which features did something, for whom, and what to do about the ones that did not

Branch `claude/feature-analytics-78805f`, 2026-12-21. This is the umbrella document for the expansion of the existing
analytics (`/analytics/v1`, `/api/v1/layers`, the Reports tab) to the level of ONE FEATURE. The pieces have their own
docs; this file says what the whole is for, what was decided, and what is still the owner's call.

## The owner's request, as testable requirements

| Ask | Where it is answered |
| --- | --- |
| Across the board, which features were on (now or at some point) and saved tokens, with harness, model, reasoning level and the chat's start, end, kick-off and response time, never chat content | `call_attr` rows (`2026-12-21-attribution-capture.md`), `feature_state_log`, the read API (`2026-12-21-attribution-api.md`) |
| An EXPANSION of what exists: every new number reconciles with the totals already shown | savings read through the same SQL as `/api/v1/layers`; identity checks are published in every response (`reconcile.identity_checks`) |
| A feature that never did anything must be obvious quickly, so it can be turned off or sunset | the verdict engine (`policy-v1.md`): 22 closed verdicts, minimum samples, sunset gates, observe-only layers never misjudged |
| Estimates are labelled estimates | every value is an interval (lower bound for headlines, upper bound for retirement) with a grade; the word "saved" never sits beside an estimate |
| Results feed the Speed, Balanced and Quality profiles | `profile=` is a sort plus a filter over the working families (a lens, never a composite score); contract note for the profiles lane |
| Real-world tests with real Claude as the baseline | `scripts/baseline/` and `baseline-protocol.md`: a runner with spend fences, an analyzer with seeded simulations, a cost estimate; NOTHING has been run against a real model |
| The local learning model writes into the same attribution | a contract only (design section 11): ids `learn_<kind>_<hash>`, the same `layer_events` and `call_attr` funnel; not built here |

## What a verdict means (short)

`working` (saving, modest): fires and is worth keeping. `decide` (mismatch, silent_inert, shadow_found_nothing,
shadow_would_save, net_negative, negligible, marginal, tune): the evidence supports a change. `fix_first`
(blocked_plumbing, faulting, uninstrumented, booking_defect): the gateway could not act or could not record; this says
nothing about whether the feature works. `unmeasured` (unmeasurable, observer_active): it acts or observes but records
no value. `waiting` (collecting, exposure_unknown, no_traffic): not enough evidence yet, with a progress meter.
`inactive` (not_wired, routing, never_on): nothing to judge. Nothing is ever switched off by the code: the existing
Off/Shadow/On control in the same row is the only switch.

How fast "never did anything" becomes obvious (policy v1): stood down for a plumbing reason after 50 calls; "never
fired" needs 300 eligible calls (exact one-sided 95% bound 0.994%) and 3 days to show, 7 days and 14 days in the
current mode to raise the sunset flag. At about 1,240 calls a day (the design's survey rate; inferred) the call count
arrives within a day and the 7-day gate dominates. A light user sees the same verdict later, with a visible meter.

## Honest limits

* One user's own A/B can only resolve very large effects (the design measured 34.5% at a coefficient of variation of
  1.0 over 264 chats split 50/50). "Does it work" is therefore answered by pre-registered real-Claude lab runs shipped
  as data; "does it fire on my traffic, at what latency, is anything alarming" is answered from the user's own counts.
* Answer quality is never measured outside the lab. Every row says so.
* Capture is on by default (`CHEAPER_ATTRIBUTION=off` turns it off). It stores counts, enums and salted short hashes
  and nothing else; see the privacy section of the capture doc. Decision D1 below.

## Decisions that are the owner's (from the design; numbering follows its section 19, which was not available to the
build, so only the ones its sections 0 to 14 name are listed)

* **D1** capture default-on (the data is local and content-free) or default-off.
* **D2** retention of raw `call_attr` rows (keep everything until chosen; the design recommends 90 days once rollups exist).
* **D3** re-calibrate the policy thresholds after the first 1,000 real calls or two weeks of dogfood (they are
  starting points, none derived from data).
* **D4** the stricter two-sided zero bound (about 381 calls instead of 299).
* **D6** how a learned strategy becomes switchable (a runtime registry file) rather than read-only.
* **D7** any upload of any figure off the machine (the product copy says "nothing is sent anywhere" at about 14 places).
* **D9** whether the web admin console may read evidence (it would need the admin CORS list widened: NOT done here).
* **D13** the optional `count_tokens` calibration sampler (default off).
* **D14** whether lab results are published on the methodology page.
* **D15 and D17** pre-existing content exceptions the design neither fixes nor worsens (`peek.json` prompt snippets,
  raw session ids in `decisions.session` and `layer_events.session`) and how `cheaper forget` should treat `call_attr`.
* **D16** the tagline's per-chat dollar clause prices layer estimates at the fresh-input rate, which conflicts with the
  interval rule; owned by the Tagline row (board rule 2).
