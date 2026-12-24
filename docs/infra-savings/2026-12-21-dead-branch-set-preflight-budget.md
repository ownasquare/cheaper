# preflight_budget, phase two: feasibility, calibration and when it must refuse

Lane: layer 5 of the dead-branch set (spec section 5, survey sections 2 and 5 point 5). Kind of result: a feasibility
doc, a ledger measurement and its script. **observed** means read in this repo or run here; **inferred** means reasoned
from observed facts; **unverified** means not checked. Figures were read from the local event store on 2026-12-24 (07:16 UTC).

## 1. Result

1. **The library, its tests and its catalog row already landed**, as an advisory scorer on the shared context-advice
   engine (`3598583c`; `cli/assets/gateway/app/preflight_budget.py`; row at `layer_catalog.py:148`). Spec 003 T4
   (`33aa0354`) then added the estimate-against-provider-tokens pairing and `scripts/preflight_calibration.py`. This lane
   builds no second `preflight_budget.py`: the name would collide, and the brief's "Feature row, `wired=False`, add to
   `layer_kit.LAYERS`" is the pre-catalog mechanism, superseded by one catalog row per layer. Marked N/A, not skipped.
2. **The soft threshold the landed layer uses does not exist for almost every Claude model.** `soft_limit` reads
   `longContext.over`, a price threshold. Of 29 Claude ids in `model_prices.json`, one has it (`claude-haiku-5-5`, 100000).
   In the ledger 394 of 142,392 Claude calls (0.28%) have a limit; the other 99.72% would record `skip:unknown_model`.
3. **Where it does exist it is a cost threshold, not a fit gate.** All 394 ledger calls on `claude-haiku-5-5` are over
   100000 (median 428,601). A layer that marks blocks to get under a price tier is `marginal_resize`, not this layer.
4. **The estimate cannot be calibrated from the ledger**: a row holds tokens, never a request size. The provider's own
   conversion (about 2.5 characters per token on the current tokenizer) puts `chars / 3.5` about 29% LOW, not "deliberately
   high". Sensitivity to that premise is large: a fit gate at 90% of the window fires on 2,282 opus calls if the estimate is
   exact and on 20 if it runs at 0.71x.
5. **Real headroom is small.** Opus calls at or over 90% of the documented 1M window: 2,282 of 116,656 (1.96%); at or over
   95%: 844 (0.72%). Sonnet 35 of 18,672 (0.19%). Fable 50 of 3,935 (1.27%).
6. **A rejection is not observable and its cost is not documented.** The ledger writes `status: 200` for every row. The
   provider pages I read say a 400 "prompt is too long" is returned only when the input alone exceeds the window, and say
   nothing about whether it is billed. The "unbilled" in the survey stays an inference.
7. **It runs at position 112 of 315, not last**, so 99 of the 181 code-kind layers edit the body after its estimate.
8. **v1 stays advisory. An `on` action that drops blocks must not be built** until the gates in section 9 hold. The honest
   saving is a saved retry, not tokens; section 8 says why a drop can cost more than it saves.

## 2. What landed, what this PR adds

| | Where | State |
|---|---|---|
| Scorer, keep-set, events | `preflight_budget.py`, `context_advice.py` | on `origin/dev`, advisory, off by default |
| Paired estimate against provider tokens | `preflight_budget.py` `post_usage`, `scripts/preflight_calibration.py` | on `origin/dev`, **not live**: `more_layers` keeps a layer's after-call context only for `ADOPTED` layers (the strict xfail `test_the_gateway_stage_calls_the_calibration` pins it) |
| Ledger headroom, soft-limit coverage, estimate sensitivity | `scripts/preflight_ledger_headroom.py` (this PR) | read-only, counts and ratios only |
| Known-answer test, mutation check | `tests/test_preflight_ledger_headroom.py`, `scripts/preflight_ledger_headroom_mutation_check.py` (this PR) | 8 tests; 12 of 12 mutants caught |
| This doc | here | answers the brief's (a) to (f) |

This PR touches no `app.py`, `router.py`, fingerprint, `more_layers.py`, `layer_catalog.py`, `layer_kit.py` or `features.py`.
It wires nothing.

## 3. (a) Insertion point, and why this is a size gate and not a ranker

Observed: the generic stage in `more_layers.apply_more` (`more_layers.py` around lines 302 to 317) runs every catalog layer in
`layer_catalog.RUN_NAMES` order through `call_layer`. `preflight_budget` is index 112 of 315 (my import of `layer_catalog`).
It is a gate by trigger: `score` returns `skip:under_threshold` unless the whole-request estimate exceeds the limit, and
only then asks the engine which blocks would free the excess. It never runs for a request that fits.

Two departures from what the survey asked for (section 3: "`preflight_budget` last, it measures what will be sent"):

* **Order.** 99 of the 181 `kind: code` rows (`CODE_NAMES`) come after it, among 202 later layers. Their edits shrink the body
  after it measured, so its estimate is high by whatever they remove. The landed doc says the same ("layers that edit the
  body after this one in the stage will skew the ratio"). The catalog's owner would have to move it; I did not.
  A "code row edits the body" reading is inferred (I did not read `code_layer.py`).
* **Ranking.** The brief said it never scores turns the way `prune` does. The landed ordering is fewest references, then
  oldest, then densest: coarse, but a ranking. It is acceptable only because the layer is advisory.

## 4. (b) Boundary with the neighbouring layers

Read from each layer's spec and catalog row; the module bodies of the first five were not read.

| Layer | What it does | The line |
|---|---|---|
| `quota_scheduler` | rate-limit headroom: delay, switch model, soft-stop | about requests per minute and waste, never size |
| `budget_allocator` | per-turn ceiling from a session budget (catalog: "advice for other layers, no request entry") | relative, spend-driven; this is absolute, window-driven |
| `marginal_resize` | drops blocks whose cost over the long-context price tier is not worth it | **the landed soft limit is this layer's threshold** (item 3 of the result) |
| `context_pack` | scores every block and packs to a window budget (catalog: "a scorer that returns a plan and records no event") | scores always; this fires only when over |
| `importance_prune` | scores turns by overlap with the current request | relevance; this has none |
| `branch_prune` | drops branches unreferenced for N turns | reference-driven, not size-driven |
| `packing` | provider-specific `cache_control` lifetimes (catalog: edits breakpoints) | cache layout, not content |
| `trim` (`layers.py`) | asks the provider to clear old tool results with a `context_management` edit | **the right mechanism for "too big"**: the provider does it, and it keeps the thinking-prefix check valid |
| `decompose` | splits one oversized task across cheap-model calls | takes a `windows` table from its caller; nothing in the repo supplies one |

## 5. (c) Calibration against the ledger

Source: `store.fold` over the local event store, population of `traffic_analysis` (claude-code rows with provider-reported
usage, 2xx): 143,184 calls from 186,332 folded rows; 43,148 rows of other harnesses excluded; 0 non-2xx rows seen.
`tin` is `in + cr + c5 + c1 + cu`, the provider's own prompt size. Windows are the documented ones (section 6).

| family | calls | tin p50 / p90 / p99 / max | window known | at or over 75 / 90 / 95% | over the window | soft limit known | 90% gate fires, estimate 1.00x / 0.71x |
|---|---|---|---|---|---|---|---|
| opus | 117,018 | 281,064 / 710,338 / 938,428 / 1,761,499 | 116,656 | 9,203 / 2,282 / 844 | 53 | 0 | 2,282 / 20 |
| sonnet | 21,002 | 186,382 / 363,972 / 658,244 / 961,736 | 18,672 | 83 / 35 / 5 | 0 | 0 | 35 / 0 |
| fable | 3,935 | 437,310 / 746,962 / 913,020 / 1,500,620 | 3,935 | 382 / 50 / 14 | 3 | 0 | 50 / 2 |
| haiku | 437 | 428,601 / 499,851 / 547,380 / 1,000,000 | 437 | 3 / 3 / 3 | 3 | 394 (all over) | 3 / 3 |
| other | 792 | 286,733 / 420,897 / 711,494 / 977,554 | 0 | none | none | 13 | none |

Not mapped to a window (counted, never guessed): `claude-opus-5-6` 362, `claude-sonnet-5-6` 2,330, `gemini-3-8-flash` 779,
`gpt-6-astra` 13.

**What this does not give: the estimate error.** The brief asked for the distribution of estimate against real, by
family. That needs a request size and a real figure in one record, and the ledger has only the second
(`cli/src/peek/emit.js` writes tokens, never a size). It is not computable here, and I did not use raw transcripts. Instead:

* **Sensitivity** (the last column): the same calls under an estimate at 0.71x and 1.00x of the real figure. The 0.71 is
  the provider's own rough conversion, "1M tokens is roughly 2.5M Unicode characters on the current tokenizer" (Models
  overview), against the 3.5 the code assumes: 2.5 / 3.5 = 0.714. Models before Opus 4.7 fit about 750k words in 1M tokens,
  so the premise "deliberately high" was true for them and is probably not for the models in this ledger (all 4.7 or later).
  **Unverified on this traffic**: the provider's figure is a prose rule of thumb, and tool JSON and code differ.
* **The channel that will measure it** is T4's pairing, once wired. It records estimate and provider tokens per family and
  ratio bucket from a `shadow` run. Until `preflight_budget` is adopted by the stage, it records nothing.
* No local tokenizer for Claude exists. The cl100k and o200k tables found in a VS Code extension are OpenAI's; they say
  nothing about Claude's counts.

**Ledger anomaly, unresolved.** 59 returned calls show a prompt over the documented window (opus 53, fable 3, haiku 3;
haiku's three are exactly 1,000,000 on a 200K-listed model). Either the window is larger than documented for some variant
(a `[1m]` suffix is stripped before lookup, so it is not that) or those rows overstate the prompt. Cause unverified. It
means the window table is a hypothesis until a real 400 is seen.

## 6. (d) Where a model's context window lives

Not in this repo for Claude. Observed: `model_prices.json` has no window (23 of 108 rows carry `longContext.over`, a price
threshold; the 29 Claude ids give one), `fingerprints_claude.py` has none, and `model_discovery.py` reads none. Other
vendors' fingerprint modules do carry windows (`context_window`, `context_tokens`, `ctx_api`), so the shape exists.
The honest sources:

1. **The provider's table**, hand-maintained and dated: what `preflight_ledger_headroom.py` uses (1M for Opus 4.6 to 5.5,
   Sonnet 4.6 to 5.5, Haiku 5.5, Fable and Mythos; 200K for Opus 4, 4.1, 4.5, Sonnet 4, 4.5, Haiku 4.5). A model the table
   does not name has no window, never a family guess: `opus-5-6` and `sonnet-5-6` are unmapped today.
2. **The Models API.** `GET /v1/models` returns `max_input_tokens` and `max_tokens` per model (Models overview). It needs
   the caller's credential and a network call, so it is a refresh job, not a request-path read. Not called here.

## 7. (e) What a "prompt is too long" rejection costs

From the context-windows page: if the input alone exceeds the window the API returns a 400 `invalid_request_error`
("prompt is too long") on every model. On Claude 4.5 and newer, input plus `max_tokens` over the window is accepted and
generation stops with `stop_reason: "model_context_window_exceeded"`. So the only hard failure is input alone over the
window, and only that case is a pre-flight's business.

* **Billing of that 400: unverified.** The errors page and the context-windows page say nothing about it. The survey's "a
  provider rejects it unbilled" is an inference nobody has checked against a bill.
* **How often it happened: unobservable here.** The emitter writes 200 for every row and a rejected request leaves no usage
  row. The gateway's own `decisions` table does keep non-200 statuses (96 rows, statuses 200 and 429, no 400), which is the
  only place a rejection would appear; 96 rows is too few to say anything.
* **Token counting is free and exact-ish.** `POST /v1/messages/count_tokens` is free, rate-limited (5,000 to 20,000 requests
  per minute by tier), "an estimate" that skips cache logic, and rejects server tools, the MCP connector and `url` or `file`
  sources. It would give the real figure, at the price of one extra provider round trip carrying the client's credential
  and the whole prompt. That breaks the 200 ms budget and the consent boundary on every request, so the only defensible use
  is sampled calibration in `shadow`. Not called; no provider call was made by this lane.
* **What the saving is.** Not tokens. A request that would have been rejected costs a retry and the user's time. The ledger
  shows 0.72% of opus calls within 5% of the window and no failures, which fits a client that compacts its own history
  (inferred; the ledger only holds calls that returned).

## 8. (f) Summarize, drop or mark, and when it must refuse

No local model exists, so "summarize" is out. v1 is mark only (what the landed layer does). Dropping is out until section 9,
for three reasons, each observed or computed:

* **A drop rewrites the cache.** Cache reads are 98.2% of input tokens (the survey's figure from the board; not re-derived here). On `claude-opus-5-5` the catalog prices a
  cache read at $0.20 per million and a 5-minute write at $5. Dropping a block near the front of a 900,000-token history
  rewrites the tail: up to $4.50 against $0.18 to read it, about $4.32 per rewrite, to avoid a retry that costs nothing
  documented.
* **It can break the request.** `layers.py` records that changing `system`, `tools` or an earlier message after a thinking
  block was produced fails the provider's preserved-thinking check (a 400 on some models). The engine has no thinking
  or `context_management` refusal (my grep of `context_advice.py` for those words matched only an unrelated comment).
* **Dropping a block the user needs is worse than a rejected request.** A rejection is loud and recoverable; a silent drop
  produces a confident answer from missing context.

It must refuse (return the caller's own body, record a `skip:` reason) when any of these holds:

| Condition | Landed engine today |
|---|---|
| model has no documented window and no soft limit | yes, `skip:unknown_model` |
| provider is not Anthropic, body is not a Messages body, over 400 blocks | yes |
| a block is in the keep-set (current turn, directive, error, open item, `cache_control`, `[keep]`, `[required]`, open tool exchange, system) | yes, never marked |
| the request carries an image or document (the estimate omits them, so "would not fit" cannot be a lower bound) | counted as not estimated; no refusal |
| thinking blocks in history, or `context_management` already on the body | **no** |
| the estimate is not a proven lower bound (the real / estimate ratio is uncalibrated) | **no** |
| the drop would move a cache breakpoint and the net is a loss | **no** |
| the work would exceed the 200 ms budget | not measured |

## 9. What must be true before any `on` action exists

1. T4's pairing is wired (adopt the layer in the stage) and a `shadow` run has produced a ratio table by family. That
   gives a measured lower bound for real / estimate.
2. A window source exists in the catalog (the dated table or a refresh job), so `skip:unknown_model` stops being the answer
   for 99.7% of Claude calls, and the threshold is a window, not a price tier.
3. The layer sits after the body-editing layers, so it measures what will be sent.
4. The three refusals marked "no" above exist, each with a test that fails without it.
5. The drop is priced net of the cache rewrite (survey rule 2), and only counted when the alternative is a failed request.

Until then the advisory layer is correct and harmless, and the better tool for "too big" is the provider's own
`context_management` edit or server-side compaction (documented for Claude 4.6 and later).

## 10. Proof

* `python3 scripts/preflight_ledger_headroom.py --summary` reproduces section 5 on a machine with the store.
* `cli/assets/gateway/tests/test_preflight_ledger_headroom.py`: 8 tests, every expected value computed by hand from a
  twelve-call fixture with boundary rows at exactly the window, exactly the soft limit, and 85% of the window. Run through
  heavy-run with the two landed controls, `test_preflight_calibration.py` and `test_context_advice_layers.py`: 71 passed,
  1 xfailed (T4's own strict xfail).
* `python3 scripts/preflight_ledger_headroom_mutation_check.py`: control 8 passed; **12 of 12 mutants caught by the named
  test**. The first run left one survivor (a gate loosened from 90% to 80%) because no fixture row sat between them; the
  85% row fixed it.

## 11. Not verified

* The estimate error on real requests (needs the wired pairing and a shadow run).
* That a rejected request is unbilled.
* The 59 rows over the documented window, and whether any variant has a larger window.
* The provider's chars-per-token conversion on this traffic; windows were read from the provider's table, which could not be
  re-read afterwards (the docs server disconnected).
* Any real provider call, `count_tokens` latency, and the `/v1/models` response.
* Whether a code-kind row edits the body (inferred from the catalog's naming, `code_layer.py` unread).
* Neighbour module bodies for `quota_scheduler`, `budget_allocator`, `marginal_resize`, `context_pack` and `importance_prune`.

## 12. What it touches

New files only: this doc, the script, its test and its mutation check. No landed file changes. The catalog owner would own
the order change (section 3) and the adoption (section 9, item 1); the engine's owner would own the three refusals.
