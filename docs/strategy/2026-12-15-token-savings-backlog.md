# Token-savings backlog, from the catalog audit

Date: 2026-12-15. Source: the per-item tags in `2026-12-15-token-savings-catalog.md`. They were audited against:

- cheaper-app `origin/dev` at `8c9df97`
- cheaper-desktop `main` at `e85c5c2` (read-only; its `origin/dev` is the same commit)

Item numbers (#N) refer to that catalog. `gateway/` is a symlink to `cli/assets/gateway`.

## How much of the list Cheaper can own, and how much is done

**By product.** Each item is counted once, under the product that would deliver it.

| Product | done | partial | missing | not reachable | total |
|---|---|---|---|---|---|
| Gateway (bucket a: rewrites the request or response) | 2 | 5 | 47 | — | 54 |
| Plugin / hooks / installed rules (bucket b) | 3 | 4 | 9 | — | 16 |
| CLI (bucket c, reporting) | 2 | 8 | 2 | — | 12 |
| Desktop (bucket c, cheaper-desktop) | 0 | 1 | 2 | — | 3 |
| Not reachable by Cheaper (bucket d) | — | — | — | 40 | 40 |
| **Total** | **7** | **18** | **60** | **40** | **125** |

**85 of the 125 items are ones Cheaper can own.** That is buckets a, b and c together. Of those 85:
- 7 are done.
- 18 are partial.
- 60 are still needed.

**Where existing work lives.** An item can count in more than one product, so these columns overlap.

| Product | items done there | items partly there |
|---|---|---|
| Gateway | 4 (#1, #14, #117, #124) | 12 |
| CLI | 2 (#117, #124) | 5 |
| Desktop | 2 (#117, #124) | 2 (#116, #120) |
| Plugin / hooks | 3 (#4, #75, #82) | 3 |

**Risk flags on the 54 gateway (a) items.** An item can carry more than one flag.

| Flag | Items | Meaning |
|---|---|---|
| `cache` | 25 | The rewrite changes the prompt-cache prefix, so it must be deterministic and sticky per session. |
| `context` | 18 | It could drop context the model needs. |
| `key-only` | 14 | The dollar saving exists only on API-key traffic. |

On subscription traffic, the gateway still sees the request, because the caller's `authorization` header is
forwarded (`app.py:318`), but the saving is quota, not dollars.

**Owner lanes for the 78 missing and partial items:**

| Lane | Items | Catalog numbers |
|---|---|---|
| gw-optimizer | 27 | 2, 3, 8, 9, 12, 13, 17, 18, 19, 21, 22, 29, 30, 32, 34, 35, 38, 39, 40, 41, 47, 54, 55, 59, 60, 67, 125 |
| gw-cache-guard | 19 | 10, 11, 23, 24, 25, 27, 31, 58, 74, 79, 85–89, 92–95 |
| plugin-hooks | 12 | 33, 43, 49, 50, 61, 63, 64, 65, 68, 69, 80, 81 |
| cli-ascii-report | 8 | 28, 57, 76, 114, 116, 118, 119, 122 |
| providers | 8 | 5, 6, 7, 15, 16, 90, 96, 123 |
| desktop-app | 3 | 115, 120, 121 |
| all-harnesses | 1 | 91 |

Unassigned: none.

**The ranking is a judgement, not a measurement.** No savings figure below was measured. The only measured
numbers on hand are the router's own figures: the docstring at `cli/assets/gateway/app/router.py:20-37` puts the
heuristic at AUC 0.517, and the pricing ratios (cache read 0.1x, cache write 1.25x or 2.0x, batch 0.5x) are in
`docs/savings-tagline/2026-08-07-reasoning-aware-routing-spec.md` §0. Each item is ranked by expected savings
(how many calls it touches times the price weight it changes) multiplied by feasibility (code size, risk, and
whether a correct-answer check exists).

**Lanes.** Lane scope comes from each linked session's title and is **inferred from the lane name** unless a
sibling note says more:

| Lane | Scope (from the session title) |
|---|---|
| desktop-app | desktop app and menu-bar/tray savings |
| cli-ascii-report | printable ASCII spend and savings report |
| providers | OpenRouter, Hugging Face, any model |
| all-harnesses | close coverage gaps on every harness |
| e2e-proof | prove Cheaper works end to end, npm readiness |
| catalog-refresh | add new models to the catalog |

An item marked "no lane" is new work.

---

## B1. Cache-aware routing: don't switch models on a warm prefix (#19, #29, #30)

- **Expected savings:** high. Routing swaps `body["model"]` per request (`app.py:713`). A different model cannot
  read the previous model's prompt cache, so a downgrade inside a session can turn 0.1x cache reads into 1.25x
  cache writes. `metrics.py:127-160` (`cache_state_indeterminate`) already admits the router can cause this. It
  withholds the savings claim, but it does not avoid the cost.
- **Feasibility:** medium.
- **Files:** `cli/assets/gateway/app/router.py` (`decide()`), `app.py` (`messages()`, which has `session` and
  usage), `metrics.py`.
- **Acceptance:**
  - When the previous call in the same session on a model had `cache_read > 0`, and that model is still
    allowed by the ceiling and floor, the router keeps it (sticky per session).
  - Once a session's cost from cache rebuilds goes above what the downgrade saves, the router stops switching.
  - The reason string says why.
- **Test:** unit tests on `decide()` with a session-history stub, covering a warm prefix, a cold prefix, and a
  ceiling violation. A replay of recorded metrics rows, comparing the sum of
  `cache_create_*` × price before and after.
- **Lane:** gw-optimizer.

## B2. Cut Cheaper's own per-turn overhead (#29, #43, #49, #107)

- **Expected savings:** high per user, every turn.
  - `cli/assets/plugin/hooks/hooks.json` runs `cat router-policy.md` (3,322 bytes) on SessionStart AND on
    every `UserPromptSubmit`, and also runs `inject-tagline-cmd.js` on every prompt.
  - The text is the same every turn, so it is the item-49 pattern, and Cheaper ships it.
- **Feasibility:** high (configuration plus text).
- **Files:** `cli/assets/plugin/hooks/hooks.json`, `hooks/context/router-policy.md`,
  `skills/adaptive-model-router/SKILL.md` (457 lines), the rule body in `cli/src/stop_trippin.js:41+`.
- **Acceptance:**
  - The policy is injected once per session, or only a short (under 300 bytes) reminder is sent per prompt.
  - The tagline injection stays per turn but carries only the line.
  - Byte counts are measured before and after and recorded in the doc.
- **Test:** a hook test asserting the per-prompt output is at most N bytes. A transcript check showing the
  routing behaviour still holds over a session (e2e-proof can carry it).
- **Lane:** plugin-hooks. Coordinate with all-harnesses, which touches the tagline wiring.

## B3. Meter the triage call and guard its cost (#3, #125)

- **Expected savings:** medium. Its value is honesty, which is what makes the savings line trustworthy.
  - `_triage_tier` (`app.py:414-440`) makes a paid Haiku call per request in `ROUTER_MODE=triage` and never
    calls `METRICS.record`.
  - So the savings figure omits the cost of the classifier that produced it.
- **Feasibility:** high.
- **Files:** `app.py` (`_triage_tier`, `messages()`), `metrics.py` (a row kind or column for overhead),
  `reporting.py` / `cli/src/peek/render.js` (net savings).
- **Acceptance:**
  - Every triage call is recorded as overhead.
  - Reported savings are net of it.
  - Triage is skipped when the requested model is already the cheapest tier, because sorting can save nothing
    there.
- **Test:** a gateway test with a mocked upstream counting recorded rows: one triage row plus one routed row,
  and net savings equal to gross savings minus the triage cost. A test that the skip rule fires for a request
  on the Haiku tier.
- **Lane:** gw-optimizer. e2e-proof should then prove the net figure end to end.

## B4. Route and record Message Batches (#10)

- **Expected savings:** high for anyone batching (0.5x price, and tier routing on top).
  - Batch is priced (`pricing.py:688`, `cli/src/peek/models.js:547`).
  - But `/v1/messages/batches` falls through to the catch-all `passthrough` (`app.py:1352`): it is not routed,
    and it is not recorded.
- **Feasibility:** medium. Each request in the batch needs `decide()`, and results arrive asynchronously.
- **Files:** `app.py` (a new batch route before the catch-all), `metrics.py` (a `service_tier=batch` row).
- **Acceptance:**
  - Each batch request's model is decided like `/v1/messages`.
  - Usage is recorded when results are fetched, and priced at the batch rate.
  - The `x-router-bypass` header still works.
- **Test:** a gateway test that a batch create has every `params.model` rewritten, plus a test that a results
  fetch records priced rows.
- **Lane:** gw-cache-guard.

## B5. Opt-in thinking and effort cap (#8, #67)

- **Expected savings:** medium to high, because thinking tokens bill as output (5x).
  - The spec already exists: `docs/savings-tagline/2026-08-07-reasoning-aware-routing-spec.md`, with
    `CHEAPER_EFFORT_MODE` defaulting to `observe`.
  - It has 0 implementation hits in `cli/assets/gateway/app` or `cli/src`.
  - Today `_extract_effort` (`app.py:75-90`) only records it.
- **Feasibility:** medium. The spec is written; this item implements it.
- **Files:** `app.py`, `router.py`, `pricing.py`.
- **Acceptance:** as the spec states. The default is off (observe); in enforce mode, `budget_tokens` is capped
  for requests classed as simple and never for hard ones.
- **Test:** the spec's own test list.
- **Lane:** gw-optimizer.

## B6. Cache hit-rate reporting and a prefix-churn alert (#28, #120, #57)

- **Expected savings:** indirect but broad: it makes the biggest win visible (catalog's "likely biggest wins"
  #2). Cache tokens are already stored per row (`app.py:735`, `metrics.py:666`).
- **Feasibility:** high.
- **Files:** `reporting.py` (add a hit-rate measure, by harness), `cli/src/reports.js`,
  `cli/src/peek/render.js`, `dashboard.html`.
- **Acceptance:**
  - Hit rate, computed as cache_read ÷ (cache_read + cache_create + fresh input), is shown per harness and per
    session.
  - The report flags a session whose `cache_create` repeats on most calls.
- **Test:** a reporting unit test on fixture rows with a known rate, and a fixture session that triggers the
  flag.
- **Lane:** cli-ascii-report (terminal view) and desktop-app (live gauge, #120). The gateway measure is new work
  either lane can consume.

## B7. Spend budgets and caps (#85, #79, #93)

- **Expected savings:** high in the tail. It stops runaway loops. No route in `app.py` enforces a budget, and
  every `budget` hit is a millisecond wait or a `budget_tokens` read.
- **Feasibility:** medium. The decisions are what the scope is (per harness or per session) and what to return
  over the cap.
- **Files:** `app.py`, `metrics.py` (a running total per scope), CLI config.
- **Acceptance:**
  - An opt-in daily or session cap, set per harness source.
  - A warning header at 80% of the cap.
  - Over the cap, a 429-style error with a clear message.
  - Concurrency is limited per source.
  - The default is off.
- **Test:** gateway tests driving recorded spend across the cap, plus a concurrency test with N parallel
  requests.
- **Lane:** gw-cache-guard.

## B8. Close the non-stream disconnect gap (#92)

- **Expected savings:** low to medium, on cancelled non-stream calls. The streaming path closes upstream on
  `GeneratorExit` (`app.py:960-964`); the non-stream path awaits the full response (`app.py:979`).
- **Feasibility:** high.
- **Files:** `app.py` (`_forward`).
- **Acceptance:** a client disconnect during a non-stream call cancels the upstream request, and whatever usage
  is known is recorded.
- **Test:** an ASGI test that disconnects mid-request and asserts the upstream mock saw a cancel.
- **Lane:** gw-cache-guard.

## B9. Visibility gaps: cost-jump alert, costliest prompts, project dimension, weekly tips (#121, #116, #114, #118, #122)

- **Expected savings:** medium, by changing habits. What exists today:
  - Period-over-period is display only (`cli/src/reports.js:328`).
  - "Biggest opportunities" (`render.js:436`) lists downgrade misses, not the costliest prompts.
  - `_DIMS` (`reporting.py:1154`) has no project or task-kind dimension.
- **Feasibility:** high for each piece.
- **Files:** `reporting.py`, `cli/src/reports.js`, `cli/src/peek/render.js`, `cli/src/peek/store.js`.
- **Acceptance:**
  - A ranked list of the top N calls by spend.
  - A `project` dimension, derived from the transcript's cwd where the harness records it.
  - A per-session cost-per-turn jump flag above a stated threshold.
  - A `cheaper reports --weekly` text with rule-based tips.
- **Test:** reporting unit tests on fixtures for each, plus a CLI snapshot test.
- **Lane:** cli-ascii-report (inferred: terminal report). The tray piece (#115) goes to desktop-app.

## B10. Rate-limit-aware fallback and queueing (#11, #88)

- **Expected savings:** medium. Wasted retries are recorded but unpriced (`store.py:570`); there is no fallback.
- **Feasibility:** low to medium. Within one vendor, the only fallback is a lower tier. Crossing vendors
  conflicts with the vendor guard (`router.py:~650-685`), so this is a product decision.
- **Files:** `app.py` (`_forward`), `router.py`.
- **Acceptance:**
  - On a 429 or `overloaded_error`, retry once on the next cheaper allowed tier, never below the quality floor.
  - Otherwise queue with backoff.
  - The row records both attempts.
- **Test:** a mocked upstream returning 429 then 200, asserting the tier walk and the records.
- **Lane:** gw-cache-guard; providers for any cross-provider part.

## B11. Pre-send size check and estimate (#58, #89, #119)

- **Expected savings:** medium in the tail. Nothing checks size before a call goes out.
- **Feasibility:** medium. Exact counts need the provider's count_tokens endpoint, which is itself a call.
- **Files:** `app.py`, `cli/src` (a new `cheaper estimate`).
- **Acceptance:**
  - A warning header when the request body is more than K× the session's median size.
  - `cheaper estimate --tokens N --model M` prints the cost per tier from the catalog.
- **Test:** unit tests with fixture sizes, plus a CLI test.
- **Lane:** gw-cache-guard (the size check); cli-ascii-report (`cheaper estimate`).

## B12. Provider breadth: OpenRouter, Hugging Face, free tiers, cheapest provider per model, spend by provider (#5, #6, #15, #123, #7)

- **Expected savings:** potentially high for low-stakes work.
- **Current state:**
  - `OPENAI_COMPAT_FAMILY` is a closed list (`app.py:188-201`).
  - The vendor guard refuses cross-vendor substitution as a stated position.
  - The only OpenRouter handling is a prefix strip for pricing (`models.js:422`).
- **Lane:** **providers** owns this. Do not duplicate it. Local models (#7) fit the same mechanism and should be
  raised with that lane.

## B13. Escalate-on-failure cascade (#2)

- **Expected savings:** medium.
- **Feasibility:** low. The gateway has no correctness check on an answer, and a weak check makes the cascade
  cost more than it saves. The router's own measured AUC (`router.py:20-28`) argues against cheap verdicts.
  Today the skill's Step 3 re-escalation is harness-side only.
- **Files:** `app.py`, `router.py`.
- **Acceptance:** an opt-in mode that re-sends to the next tier only on objective failure signals: an empty
  completion, `stop_reason` of max_tokens, or invalid JSON when a schema was requested. It never fires on
  stream calls already delivered.
- **Test:** mocked upstream tests for each signal.
- **Lane:** gw-optimizer.

## B14. Smarter routing inputs (#12, #13, #16, #17)

- **Expected savings:** unknown. The router docstring warns that more regex did not improve ranking (20 designs
  measured).
- **Feasibility:** low.
- **Approach:** learn from outcomes (#12) only with a measured replay harness like the one behind the AUC
  figures. Route by task kind (#13), to specialised endpoints (#16), or to smaller-context tiers (#17) only
  after that.
- **Lane:** gw-optimizer. Park this until B1–B3 land.

## B15. Gateway-side context and output rewriting (#22–25, #27, #31, #35, #38, #40, #55, #59, #60, #74, #86, #90, #91, #94–96, #18)

- **Expected savings:** varies.
- **Feasibility:** low, and the risk is high. Each of these changes the meaning of what was sent, and the
  gateway currently sends the body unchanged apart from the model id. That is a property worth keeping.
- **Recommendation:** do not start any of these without a per-item design that proves the change cannot alter
  the answer. Exact response caching (#24) is the least risky, as an opt-in for requests at temperature 0. In
  coding traffic, its hit rate is unmeasured.
- **Lane:** gw-optimizer (#18, #22, #35, #38, #40, #55, #59, #60); gw-cache-guard (#24, #25, #27, #31, #74, #86, #94–96). #90 goes to providers; #91 goes to all-harnesses.

## B16. Harness guidance the plugin doesn't give yet (#33, #61, #63, #65, #68, #69, #81)

- **Expected savings:** medium. These are output-length habits, and output is the 5x token.
- **Feasibility:** high, but it conflicts with B2 if done badly. Put this guidance in the on-demand skill or a
  rules file, not in the per-prompt hook.
- **Files:** `cli/assets/plugin/skills/adaptive-model-router/SKILL.md`, or a new on-demand skill.
- **Acceptance:** each habit is covered in on-demand text, and the per-prompt hook bytes do not grow (B2's
  test).
- **Test:** a hook byte-size test, plus grep the skill for each habit.
- **Lane:** plugin-hooks. #91 (a compaction threshold per harness) goes to all-harnesses.

---

## Partial items already covered by instruction only (no code change planned)

| # | What exists |
|---|---|
| 50, 64 | `router-policy.md:5` and `SKILL.md:267` tell the model to brief subagents short and ask them for short results. |
| 80 | `cheaper stop-trippin` installs "verify first" rules. |
| 87 | Ledger idempotency only. The gateway never retries, so there is no double billing for it to prevent. |

These are fine as they are, subject to B2's size reduction.

## Verification of this audit

- 125 items were tagged, each exactly once with status, bucket, where-done and lane. The counts are 7 done,
  18 partial, 60 missing and 40 not reachable, and they sum to 125.
- The first pass had 58 "not Cheaper's job". 18 of them were reclassified once the gateway and the plugin
  counted as delivery routes:
  - into (a) gateway: #9, #21, #32, #34, #39, #41, #47, #54
  - into (b) plugin/hooks: #33, #43, #49, #61, #63, #65, #68, #69, #81
  - into (c) reporting: #76, as partial
  - #91 was already "missing"; only its bucket and lane were added.
- #115 is no longer unverified. cheaper-desktop was read: it has a static tray tooltip (`main.js:659`) and
  `setTitle` has 0 hits.
- Evidence was read at `8c9df97`. Between `c35196e` and `8c9df97`, only `cli/src/peek/adapters.js`, `fsutil.js`,
  tests and one doc changed. None of them is cited by line number here.
- Not read in full: `metrics.py`, `store.py` and `reporting.py` beyond the cited sections; `cli/src/install.js`
  and `tagline_install.js`; `cli/scripts/`. A status resting on those files cites a specific line instead.
