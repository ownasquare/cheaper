# Serving Kimi (Moonshot K3) as an upstream: design, options and the decision needed

Date: 2026-12-20. Base: `origin/dev` be643b4. Status: **DESIGN ONLY. Nothing in this document is
implemented, and nothing may be until the owner picks an option (section 6).** This follows
`2026-12-20-kimi-routing.md` (landed as `b276f0b`), which made Kimi priced, family-recognised and
vendor-guarded but deliberately not servable.

Hard rule 1 of the thread alignment board applies to every option below: `app.py` calls `decide`,
so the wiring in section 3 is a **patch for the decide-path owner** (Codex session
`local_10d3b300`), not something this thread merges. The contract change (section 2) touches
`models.js`, `pricing.js`, `pricing.py` and `sync-prices.js`, which are not decide-path files, but
options A and B also need a one-line `decide` change and so also need the owner.

What was read to write this (not inferred): `validateCatalogDocument` in `cli/src/peek/models.js`
(route-target loop from line 383), `validate_catalog_document` route-target block in
`cli/assets/gateway/app/pricing.py` (line 220), `_tier_targets_to_buckets` (260) and
`_derive_candidates` (267), `BUNDLED_ROUTE_TARGET` / `ROUTE_TARGET_BY_TIER` /
`ROUTE_CANDIDATES_BY_TIER` / `routeTargetsFor` / `estimateCall` in `pricing.js`, the tier gate in
`cli/scripts/sync-prices.js` (lines 182 to 235), `router.decide`, `_map_family`, and the whole of
`select_model` / `decide_kimi` in `fingerprints_kimi.py`, plus `_compatible_family`,
`_env_model_map`, `_current_model_defaults`, the head of `_account_model_map` and
`chat_completions` in `app.py`. **Not read:** the rest of `_account_model_map` (the discovery
intersection), `scan.js` and `freshness.js` beyond grep hits, and `check-policy-parity.js` beyond
the lines that name `ROUTE_TARGET_BY_TIER` (it builds its model maps from the anthropic, openai and
xai rows at lines 441 to 443; whether any other family is driven was not established).

## 1. What blocks serving Kimi today (observed)

1. **The contract wants three slots per family.** In both validators, `route_targets.<family>` is
   checked for every tier in `TIERS` (`haiku`, `sonnet`, `opus`); a missing slot is "is invalid". A
   slot may name a model of a different tier only if the family publishes **nothing of the slot's
   tier** and the model's tier is **lower** (`reviewedMissingTierFallback`; DeepSeek's `sonnet`
   slot is the one live use). Moonshot publishes `kimi-k3.1-pro` (catalog tier `sonnet`) and
   `kimi-k3` (`opus`). The `haiku` slot has no lower tier to fall back to, so **no valid
   three-slot Moonshot row exists**. Putting K3.1 Pro in `haiku` is rejected by both validators
   ("unsafe tier substitution") and `peek.test.js` "every route-target slot names a model OF THAT
   SLOT'S TIER". It is also the mislabel the brief forbids.
2. **Both catalog ids are `routingEligible: false`**, and the validators reject a route target
   with that flag ("is not approved for routing").
3. **Everything downstream assumes three keys.** `pricing.py::_tier_targets_to_buckets` indexes
   `tiers["haiku"]`; `_derive_candidates` indexes `targets[tier]` for every tier (both would
   `KeyError` on a two-slot family); `pricing.js::tierTargetsFromBuckets` and
   `bucketTargetsFromTiers` do the same; `policy_parity.test.js` lines 75 to 76 assert each
   family's key list equals `TIERS`; `sync-prices.js` fails a family with an empty slot
   ("ROUTE TARGET MISSING").
4. **`router.decide` indexes `model_map[tier]`** for the tier it lands on (final `return`), so a
   map without a `haiku` key raises `KeyError` (a 500) the first time content classifies as
   `haiku`. And `_map_family` returns `None` when **any** of the three slots has no recognised
   family, which **switches the cross-vendor guard off** for that route: an incomplete map does
   not just fail, it silently removes a safety rule. `classify.js::mapFamily` is the JS twin.
5. **`app.py::_compatible_family()` raises** for any `OPENAI_COMPAT_FAMILY` other than openai, xai,
   mistral, deepseek, and `chat_completions` calls `decide(body, CFG, models=openai_models, ...)`.
   **Nothing in `app.py` calls `decide_for_vendor`** (true today for Gemini, Meta and Mistral too),
   so the dispatcher patch (`2026-12-20-kimi-decide-for-vendor.patch`) is not a route.
6. **A tripwire pins the quarantine:**
   `test_kimi_is_catalogued_but_quarantined_and_is_not_a_route_target` asserts
   `"moonshot" not in pricing.ROUTE_TARGETS`. Options A and B turn it red on purpose; that is the
   decision, not a regression.

What a Kimi route can honestly deliver, from `decide_kimi` as built: there are two models and no
cheap one, so the only saving is **kimi-k3 ($3/$15, 1M-in/1M-out basket $18) moved down to
kimi-k3.1-pro ($2/$10, $12)** when no K3 trigger fired, and K3.1 Pro stays itself otherwise.
Routing never lowers a caller below K3.1 Pro because nothing cheaper exists. That bounds the value
of this whole task and should weigh in the owner's choice. (Prices are the brief's, not read from
Moonshot's tables, which were empty in the fetch.)

## 2. Options for the route-target contract

Common to all three: `model_prices.json` is generated by `cli/scripts/sync-prices.js`; every option
that changes the catalog or route targets regenerates it with that script and checks it with
`sync-prices.js --check`. It is never hand-edited.

### Option A: per-family `tiers` subset (a family may omit `haiku`)

`route_targets.moonshot = { sonnet: 'kimi-k3.1-pro', opus: 'kimi-k3' }`, `haiku` absent, and the
flags on both ids flipped to `routingEligible: true`.

| File | Change |
| --- | --- |
| `cli/src/peek/models.js` | The route-target loop validates the tiers **present**: non-empty, canonical order, and a tier may be absent only if the family publishes no model at or below it. `representative` projection check follows. |
| `cli/assets/gateway/app/pricing.py` | Same rule in the Python validator (the two must accept and reject the same documents), plus `_tier_targets_to_buckets` and `_derive_candidates` made tolerant of absent tiers. |
| `cli/src/peek/pricing.js` | `tierTargetsFromBuckets`, `bucketTargetsFromTiers`, the `ROUTE_CANDIDATES_BY_TIER` loop, `routeTargetsFor`, `estimateCall` handle a family with absent slots. |
| `cli/scripts/sync-prices.js` | The tier gate treats an absent slot as legitimate for that family; the entry-count message changes; the generated `route_targets` and `representative` carry two slots for moonshot. |
| `router.py` `decide` / `_map_family`, `classify.js` `routeDecision` / `mapFamily` | **Decide path.** Absent slot means clamp the landed tier **up** to the family's lowest present slot, then the dollar ceiling and tier cap still apply; `_map_family` ignores absent slots instead of returning `None`. Owner patch. |
| Tests touched | `policy_parity.test.js` 65 to 76 (key list equals `TIERS`), `peek.test.js` 449 (slot-tier gate), `catalog.test.js`, `test_catalog_runtime.py`, `test_router_kimi_parity.py` 394 (tripwire, flipped), the three parity gates `npm test` runs (`check-policy-parity.js`, `check-period-parity.js`, `sync-prices.js --check`). |

Gives: Kimi becomes a first-class family: the CLI estimates Kimi savings, `ROUTE_CANDIDATES` and
account discovery cover it, parity gates compare JS and Python decisions for it. Costs: the widest
change in the product's pricing contract, and it forks the contract between old and new
installs: a runtime catalog document carrying a two-slot family is **rejected whole** by every
installed validator that predates the change (which keeps its last-good catalog), so the runtime
catalog cannot carry Moonshot until the fleet has upgraded.

### Option B: an explicit reviewed fallback for the `haiku` slot

Keep three keys: `{ haiku: 'kimi-k3.1-pro', sonnet: 'kimi-k3.1-pro', opus: 'kimi-k3' }`, plus a
new catalog field naming the one reviewed **upward** fallback (for example
`route_fallbacks: { moonshot: { haiku: 'sonnet' } }`), and both ids `routingEligible: true`.

| File | Change |
| --- | --- |
| `models.js` and `pricing.py` | The slot-tier check allows a **higher**-tier model in a slot only when that exact slot is listed in `route_fallbacks` **and** the family publishes nothing at or below the slot. |
| `sync-prices.js` | The same exception, so the ledger gate does not fail it; the exception list is the ratchet (a stale entry fails, as `KNOWN_TIER_MISMATCHES` does). |
| `pricing.js`, `pricing.py` | None to the shape: every consumer still sees three keys. Reporting must name the **served model's catalog tier**, not the slot, for a fallback slot, or the ledger says `haiku` for a `sonnet`-class model. |
| `router.py`, `classify.js` | **No decide change.** The map is complete, so `_map_family` and the index both work. |
| Tests touched | `peek.test.js` 449, `catalog.test.js`, `test_catalog_runtime.py`, `test_router_kimi_parity.py` 394 (flipped), the three parity gates (moonshot enters the driven families if `check-policy-parity.js` iterates them: not established). |

Gives: the smallest data-shape change, no `decide` edit, and the CLI estimator and parity gates
cover Kimi. Costs: it **is** the "haiku slot holds a non-haiku model" thing the brief warned
against, made legal by an exception. The safety it relies on (a caller who named a model is never
upgraded) is the dollar ceiling and tier cap, which do not protect a request that **names no
model**: that one is classified `haiku` and served K3.1 Pro at $12. For a Moonshot-only front end
that is the cheapest thing the family has, so it is arguably the correct answer, but it is a
spend the contract used to forbid by construction and would now permit by exception. Every row the
router reports as `haiku` for Kimi would also need its tier relabelled in `x-router-tier`,
`METRICS` and `scan.js`, a defect class `pricing.js` records having already fixed for Mistral.

### Option C: a separate, non-tiered route path (recommended)

Moonshot is **not** a route-target family. `route_targets` and `representative` stay exactly as
they are (no `moonshot` key), the two ids stay `routingEligible: false`, and the gateway serves
Kimi through `fingerprints_kimi.decide_kimi`, which already chooses between the two models by its
own rules and already hard-blocks K2.

| File | Change |
| --- | --- |
| `models.js`, `pricing.js`, `pricing.py`, `sync-prices.js`, `model_prices.json` | **None.** |
| `fingerprints_kimi.py` | The allowlist of servable ids is `FINGERPRINTS` (already the case); add one test that it equals the catalog's `moonshot` ids, so an id cannot be priced and servable by accident. |
| `app.py`, `router.py` | The wiring in section 3. Decide-path owner patch. `decide` itself is not edited and not called on this route. |
| Tests touched | `test_router_kimi_parity.py` 394 (the tripwire **stays green**), plus new app-level tests (section 5). The parity gates are untouched. |

Gives: nothing in the pricing contract changes, nothing fails open, the tripwire holds, and it
uses the code that already exists and is tested (880 tests, 10 of 10 mutants caught). Costs, stated
plainly: (1) **the CLI estimator cannot price a Kimi counterfactual.** `routeTargetsFor('moonshot')`
is `null`, so `estimateCall` books a passthrough ("no route targets for family") and `peek` will
report **$0 saved** on Kimi rows while the gateway really moves K3 to K3.1 Pro. That is an
understatement, not a fabrication, and it is what `pricing.js` prescribes for a family with no
targets. (2) `decide_kimi` has no JS twin, so the policy-parity gate cannot compare it; its only
guard is its own Python tests. (3) `/healthz` `routable_families` will include `moonshot`, which
makes `scan.js` treat Kimi rows as routable while their estimate is $0.

### Comparison

| | A subset | B reviewed fallback | C separate path |
| --- | --- | --- | --- |
| Pricing contract changed | yes, both validators + 4 consumers | yes, both validators + ledger | no |
| `decide` / `_map_family` edit (owner) | yes (clamp up, tolerate absent) | no | no (not called on this route) |
| Old installs vs a new runtime catalog | reject it whole | reject it whole | unaffected |
| CLI estimates Kimi savings | yes | yes | **no ($0, honest)** |
| Policy parity covers Kimi | yes | yes | no |
| Can a slot be mislabelled | no | **yes, by exception** | no |
| Fails open if mis-wired | yes (guard off on a gap) | no | no (empty map raises, see risk 2) |
| Tripwire test | flips | flips | holds |
| Size | largest | medium | smallest |

## 3. `app.py` wiring (options A to C; shown for C, the others differ only in step 4)

All of this is the decide-path owner's to merge; this thread supplies a patch after the decision.

1. **Family allowlist.** `_compatible_family()` accepts `moonshot`, error text updated, and
   auto-detects it from `OPENAI_UPSTREAM` containing `api.moonshot.ai` or `api.moonshot.cn`.
   Moonshot's OpenAI-compatible base is `https://api.moonshot.ai/v1` (international) or
   `https://api.moonshot.cn/v1` (China); the gateway's `OPENAI_UPSTREAM` is the origin without
   `/v1`, because `OPENAI_CHAT_URL = f"{OPENAI_UPSTREAM}/v1/chat/completions"` and the model list
   is `.../v1/models`, which matches Moonshot's endpoint table. Keys are region-locked, so the
   operator sets the matching origin; the gateway does not guess. (Source: Moonshot docs and
   third-party client docs found by search, **not** read from the vendor's auth section.)
2. **Auth.** None added. `_fwd_headers` already forwards the caller's own `authorization`; the
   caller's `MOONSHOT_API_KEY` goes out as `Authorization: Bearer <key>`. **Bearer is unverified**
   against Moonshot's own header documentation; it is what the OpenAI SDK sends and what the
   client libraries that target Moonshot use. The gateway holds no Moonshot credential.
3. **Env map.** `_env_model_map("moonshot", ...)` returns an empty map under C (no
   `ROUTE_TARGETS["moonshot"]`). The `OPENAI_MODEL_CHEAP/MID/TOP` pins are meaningless for
   Kimi and must be ignored or refused with a startup error naming why. `_account_model_map`'s
   `/v1/models` intersection must be bypassed for this family (its non-empty-map assumption was
   not read to the end; the wiring PR must read it and test the empty case).
4. **`POST /v1/chat/completions`.** Dispatch on the **route's** family, not the requested model's,
   the same shape as the existing `OPENAI_COMPAT_FAMILY == fingerprints_grok.FAMILY` branch:
   ```
   if OPENAI_COMPAT_FAMILY == "moonshot":
       decision = decide_kimi(body, CFG, KimiContext(...))   # instead of decide(...)
   ```
   Dispatching on the requested model (what `decide_for_vendor` does) would send a **nameless**
   request to `decide` with an empty map. `decide_kimi` already treats a nameless request as "no
   ceiling" (K3.1 Pro) and another vendor's model as "no claim, passthrough". Under A and B the
   branch is `decide(..., models=<moonshot map>, vendor=...)` and nothing else in this step
   changes. `body["model"] = decision.model`, the `x-router-*` headers and `_record` are unchanged;
   a `KimiDecision` is a `Decision`, so `METRICS` accepts it. No effort is injected: `WIRE_FIELD`
   is unverified for Kimi and nothing writes it.
5. **`DeprecationError` becomes a clean 410.** `select_model` raises it for any K2 id, including
   ids the catalog does not list (10 ids in the dispatch tests: 4 listed, 6 unlisted). Wrap only the
   decision call:
   ```
   try:
       decision = decide_kimi(...)
   except fingerprints_kimi.DeprecationError as err:
       return JSONResponse(err.to_error_body(), status_code=err.http_status)
   ```
   `http_status` is `410`; `to_error_body()` is `{"error": {"type": "model_retired", "message",
   "model", "successor"}}`, a superset of the OpenAI error shape (`message` and `type` present).
   The request is **not** forwarded upstream and **no tier headers** are set. It must not become a
   500, and it must not be swallowed into a passthrough (the family is closing to new accounts and
   retiring). Two known holes: `x-router-bypass: true` and an unparseable body forward the raw
   request before `decide` runs, so a K2 request on those paths reaches Moonshot untouched; that
   is the bypass's documented meaning and is left alone. Whether a 410 should be written to
   `METRICS` is an open question (see section 6).
6. **Membership and context.** `KimiContext` takes `membership`, `context_tokens`,
   `harness_preference`. The gateway has no source for membership. Default: leave it `None` (the
   gates then do nothing, which is `select_model`'s documented behaviour) and do not invent an env
   var until the owner asks for one.
7. **`/healthz`.** `routable_families` is built from `["anthropic", OPENAI_COMPAT_FAMILY]` and
   will say `moonshot` automatically; `pricing.js::isRoutableFamily` then returns true for it.

## 4. Recommendation

**Option C.** Reasons, in order: it is the only option that changes nothing in the pricing
contract that feeds every dollar figure in the product; it cannot fail open (A's gap disables the
vendor guard, and `_map_family` returns `None` on any unrecognised slot); it needs no `decide`
edit; it keeps the quarantine tripwire meaningful; and the code it routes through is already
written and mutation-tested. The price is real and should be accepted knowingly: **`peek` will
report $0 savings on Kimi rows**, and `decide_kimi` is outside the JS/Python parity gate.

If the owner needs the CLI to estimate Kimi savings, choose **B** over A: it is smaller and needs
no `decide` change, but it requires accepting that a reviewed exception may place a `sonnet`-class
model in the `haiku` slot, and it requires the reporting rule above. A is the principled shape
("a family may omit a tier") and the right long-term contract if more vendors without a small
model arrive, but it is the largest change and the only one that edits the decide path's tier
resolution; it should be its own owner-reviewed PR, not a side effect of Kimi.

Do not do the thing the brief forbids under any option: `kimi-k3.1-pro` stays catalog tier
`sonnet`.

## 5. Tests the implementation must carry (whichever option)

* Moonshot route, K2 id (listed and unlisted): 410 and the `to_error_body()` JSON, upstream never
  called, no `x-router-*` headers. A request with `x-router-bypass` is still forwarded.
* Moonshot route, nameless request: `kimi-k3.1-pro`, no `KeyError`, no 500 (option C: empty map is
  never indexed; assert it).
* Moonshot route, another vendor's model (`gpt-5`, `claude-opus-5`): passthrough with the caller's
  id, never a Kimi model (the vendor guard's principle, here carried by `select_model`).
* Moonshot route, `kimi-k3` named, no trigger: served `kimi-k3.1-pro`; `kimi-k3.1-pro` named with
  `max` effort and upgrades off: stays, `k3_advised` true.
* `OPENAI_COMPAT_FAMILY=moonshot` and each of the other four families: `_compatible_family()` and
  `/healthz` `routable_families` read back, plus the existing xai, mistral and deepseek paths
  unchanged (compared by test name against a control at the same commit).
* Option A or B only: `sync-prices.js --check`, the three parity gates, both validators accept the
  new document and **reject** an upward substitution that is not reviewed (a mutation: delete the
  exception and watch the named test go red).
* Cleanup: the servable-id allowlist equals the catalog's `moonshot` ids.

## 6. Risks, unverified, and the decision

**Risks**

1. **Decide-path ownership.** Every option's wiring is an owner patch; until it merges nothing
   serves Kimi. A and B also edit or depend on tier resolution the owner is actively changing.
2. **Option C's empty map.** Any future code that calls `decide(models=OPENAI_MODELS)` on a
   moonshot route raises `KeyError`. The branch must bypass `decide` entirely and a test must pin it.
3. **A and B fail differently from C.** A mis-specified two-slot family disables the cross-vendor
   guard silently (a map with an unrecognised slot yields no vendor claim).
4. **Value is narrow.** The only saving is K3 to K3.1 Pro; K3.1 Pro callers are never lowered.
5. **The K2 block is a 410 only on the chat route.** `/v1/messages` (Anthropic front end) treats a
   Kimi id as a cross-vendor passthrough, as today.
6. **Moonshot lists K2 as retired by end of December 2026.** After retirement the upstream's own
   error replaces our 410 for callers who use the bypass.

**Unverified**

* K3.1 Pro and K3 **prices**: the vendor page's tables were empty in the fetch; $2/$10 and $3/$15
  are the brief's and third parties'.
* Whether Moonshot accepts `Authorization: Bearer` exactly as the OpenAI SDK sends it (strongly
  expected; the official header section was not read), the `api.moonshot.cn` region split as
  applied to a gateway origin, and `GET /v1/models` behaviour for a K3-less membership.
* Whether `reasoning_effort` is the Kimi wire field. A third-party source lists a separate
  Anthropic-compatible endpoint at `api.moonshot.ai/anthropic`; it was not examined, and this
  design does not use it.
* Whether `check-policy-parity.js` would drive a new family automatically (it names three
  families explicitly at lines 441 to 443).
* The rest of `_account_model_map` (discovery against `/v1/models`) under an empty map.
* `kimi-k3.1-pro-highspeed` and batch pricing: out of scope, still no claim.

**The decision the owner must make**

Which option do we build for serving Kimi as an upstream: **C** (a separate non-tiered path; no
pricing-contract change; `peek` reports $0 on Kimi rows), **B** (a reviewed exception that lets
`kimi-k3.1-pro` sit in the `haiku` slot; CLI estimates work), or **A** (a family may omit `haiku`;
the largest change, needing a decide-path edit)? Or none: leave Kimi priced and guarded only.

Smaller defaults taken unless the owner says otherwise: Bearer pass-through of the caller's key,
no Moonshot credential held by the gateway; no membership source; no effort injection; 410 returned
before any upstream call.

## 7. Decision and implementation (option C chosen, 2026-12-20)

**Decided (owner, 2026-12-20): option C.** Moonshot is not a route-target family; Kimi is served
through `fingerprints_kimi.decide_kimi` on its own route. The pricing contract, `models.js`,
`pricing.js`, `pricing.py`, `sync-prices.js` and `model_prices.json` are **unchanged**, and the
quarantine tripwire (`"moonshot" not in pricing.ROUTE_TARGETS`) stays green.

Split by owner, per board hard rule 1:

* **Merged (this thread's own files):** `test_the_servable_ids_are_exactly_the_catalogue_moonshot_ids`
  in `test_router_kimi_parity.py`. `FINGERPRINTS` is the servable-id allowlist; it must equal the
  catalogue's `moonshot` ids.
* **A patch for the decide-path owner, not merged:**
  `docs/model-catalog/2026-12-20-kimi-upstream-app.patch` (`app.py` plus
  `tests/test_app_kimi_upstream.py`, 30 tests). Apply with
  `git apply docs/model-catalog/2026-12-20-kimi-upstream-app.patch`. What it does, as designed in
  section 3: `OPENAI_COMPAT_FAMILY` accepts `moonshot` (explicit, or detected from
  `api.moonshot.ai` / `api.moonshot.cn`); `chat_completions` calls `decide_kimi` instead of
  `_account_model_map` + `decide` when the route's family is `moonshot`; a K2 id returns
  `err.to_error_body()` with `err.http_status` (410) before any upstream call, any `x-router-*`
  header or any metrics row; `OPENAI_MODEL_CHEAP/MID/TOP` pins are refused at startup on this
  route (`_refuse_moonshot_pins`); the caller's own key is forwarded unchanged; no effort is
  written; `/healthz` reports `moonshot` as routable with an empty `openai_models`.

**Verified** (this Mac's Python 3.11, through `heavy-run --local`, the full gateway directory, at
`origin/dev` 5b871d1 with the patch applied to a clean detached worktree): control 1578 passed, 7
xfailed; patched 1608 passed, 7 xfailed. Compared by test name: nothing missing, nothing changed,
the 30 additions are all in `test_app_kimi_upstream`. Mutation checks on `app.py`, one edit each
(moonshot dropped from the allowlist, the `.cn` origin undetected, the route branch forced off, the
`DeprecationError` catch removed, 410 changed to 400, pins accepted, pins refused on every route):
**7 of 7 killed** (1, 1, 19, 10, 10, 1, 1 red tests); an eighth mutant, the module-level route
constant forced off, survived because the fixture overrode it, which is why the constant was removed
and the branch now reads `OPENAI_COMPAT_FAMILY` at request time like the Grok branch.

**Not verified:** a real request to Moonshot. The tests use a mock upstream, so `Authorization:
Bearer`, the exact `api.moonshot.ai` path, region-locked keys and `GET /v1/models` are the
assumptions of section 3, not facts. No JS code or JS test was touched, so the JS suite was not run
and the three parity gates were not re-run. `peek` still reports $0 saved on Kimi rows (the cost
accepted in option C), and `decide_kimi` still has no JS twin.

**Gates added and gates that cannot be added.** Added: the servable-id allowlist test
(`test_the_servable_ids_are_exactly_the_catalogue_moonshot_ids`, merged) and the 30 app-level tests
(in the patch). **Cannot be added under option C:** a JS/Python policy-parity gate for Kimi, because
`decide_kimi` has no JS port and `peek`'s `estimateCall` has no route targets for `moonshot`, so the
two runtimes are not comparing the same decision; the existing three parity gates are unchanged and
were not re-run (no JS touched). The cost is recorded in `CHANGELOG.md` (Unreleased, Added).

**Applied.** On the owner's instruction ("Apply the patch", 2026-12-20, in answer to whether the
decide-path owner should apply it) the patch was applied to `origin/dev` 83465a4 by the Kimi
thread, with that instruction as the authority for departing from board hard rule 1. It merged
cleanly beside the Meta branch added after it was written. Gateway suite at 83465a4: control 1632
passed, applied 1662 passed, identical by test name; the 7 `app.py` mutants were re-run on the
merged tree, 7 of 7 killed.

**Open items closed (2026-12-20, on the owner's instruction to close them):**

* **Moonshot endpoint and auth, probed without a key.** `GET /v1/models` and
  `POST /v1/chat/completions` on `https://api.moonshot.ai` both exist and answer HTTP 401 with an
  OpenAI-shaped `{"error": {"message", "type"}}`. With no `Authorization` header the error is
  `incorrect_api_key_error` ("Incorrect API key provided"); with `Authorization: Bearer <invalid>`
  it is a different one, `invalid_authentication_error` ("Invalid Authentication"). So the paths
  are right and the server reads the key from a Bearer header. **Still not proven:** that a valid
  key is accepted for `kimi-k3.1-pro` / `kimi-k3`, the `.cn` origin, region-locked keys, and
  `reasoning_effort`. No credential was used or sent; a real call needs the owner's own key.
* **`cheaper-web` changelog page.** `scripts/render-changelog.js --check` exits 2 on the CHANGELOG
  both **before** this lane's first edit (`b6823e9^`) and after it, with the identical message
  ("release heading does not match ... `## Unreleased`", line 10). It is therefore not caused by
  this lane, and the page cannot be checked until the CHANGELOG has a release heading in place of
  `Unreleased`. That belongs to whoever cuts the release.
* **A 410 is counted in `METRICS` (owner, 2026-12-20: "Count 410s", reversing the default I had
  taken).** Each refusal writes one row: tier `passthrough`, the model the caller asked for in both
  model columns, status 410, NULL tokens (no upstream was called), no request id so refusals are not
  de-duplicated. `metrics.row_is_priceable` excludes any non-2xx status ("non_2xx"), so the row adds
  to counts and never to a dollar figure. A metrics failure is swallowed so it cannot turn the 410
  into a 500, and a request sent with `x-router-bypass` is forwarded, not refused, so it is not
  counted. Tests: 4 added (one row per refusal, never priced, metrics failure survives, bypass not
  counted); 5 of 5 mutants on the new code killed (record call removed, status stored as 200, the
  swallow narrowed, tier `haiku`, tokens booked as 0). The dollar-figure test guards
  `row_is_priceable` rather than this code, and no mutant of this code reaches it.
* **No membership source for `KimiContext` (default taken).** The gateway has nothing that knows a
  caller's Kimi Code tier, and `select_model` treats `None` as "no gating" by design. Not built
  rather than invented.

**Still open, and not closable here:** a real Moonshot call with the owner's key; the owner
reversing either default above; `peek` reporting $0 on Kimi rows and `decide_kimi` having no JS twin
(both accepted costs of option C, not defects).
