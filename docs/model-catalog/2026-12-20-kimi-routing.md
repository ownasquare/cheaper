# Kimi (Moonshot K3) routing: fingerprints, model selection, the K2 hard block, and what the brief got wrong

Date: 2026-12-20. Branch: `wt/kimi-routing` (cut from `origin/dev` 92559ba, merged with
`origin/dev` 318a5fe). Status: implemented and tested locally; **not deployed** and **not wired into
the gateway** (see "What this does not do"). The decide-path part is a **patch for the router
owner**, not a merge (see "The decide path").

## What changed

| File | Change |
| --- | --- |
| `cli/assets/gateway/app/fingerprints_kimi.py` (new) | Per-model fingerprints for `kimi-k3.1-pro` and `kimi-k3` (context, efforts, benchmark scores with provenance); the K2-series hard block (`DeprecationError`); `select_model`; effort advice; harness recommendation; provider selection; membership gating; `SPEC_CONFLICTS`. Pure, stdlib plus `router` and `pricing`. |
| `cli/src/peek/models.js`, `model_prices.json` (generated) | `kimi-k3.1-pro` ($2 / $10, cached $0.20) and `kimi-k3` ($3 / $15, cached $0.30) catalogued under a new `moonshot` family, `routingEligible: false`. |
| `cli/src/peek/pricing.js`, `cli/assets/gateway/app/pricing.py` | `detectFamily` / `detect_family` recognise `\bkimi` and `moonshot` as `moonshot`, in lock-step. |
| `docs/model-catalog/2026-12-20-kimi-decide-for-vendor.patch` (new) | The decide-path change as a **patch**, not a merge: a `moonshot` branch in `router.decide_for_vendor` (and a `kimi_ctx` parameter) mirroring the `google` branch, plus `test_router_kimi_dispatch.py` (10 tests). 123 lines; `git apply --check` clean against this branch. |
| `cli/assets/gateway/tests/test_router_kimi_parity.py` (new) | The parity tests, mutation-checked (see "Verification"). |
| `cli/test/peek.test.js` | JS-side family assertions. |

`app.py` and `router.py` are **not touched** by the branch.

## The decide path: a patch, not a merge

The brief asks for "a vendor-dispatch layer consistent with `fingerprints_claude.py`, `_codex`,
`_grok`, `_gemini`, `_qwen` and `_deepseek`". When this work started, `origin/dev` (92559ba) had
**no** such layer: only `fingerprints_grok.py` existed; the Claude and Codex modules and a dispatch
lived on the unmerged `wt/router-v2-codex` line (`068831b`); and no Qwen or DeepSeek module exists on
any branch. The branch was therefore cut from `origin/dev` and not from `068831b`.

While it was being written `origin/dev` advanced: `router.decide_for_vendor` (Gemini) and
`decide_meta` (Meta) landed, and Mistral beside them. `decide_for_vendor` dispatches on
`pricing.detect_family`, the same function the vendor guard uses, so registering `moonshot` there is
the consistent move. **But** the thread alignment board (`docs/alignment/`, hard rule 1, decision log
2026-12-20) gives the router decide path and its callers to one owner (the Codex session, PR #3) and
says every other thread submits a patch and does not merge one. `decide_for_vendor` calls `decide`,
so the 11-line entry is delivered as
`docs/model-catalog/2026-12-20-kimi-decide-for-vendor.patch` for that owner. The branch's
`router.py` is byte-identical to `origin/dev`'s. Everything in the branch works without it:
`decide_kimi` is callable directly and has direct tests.

To apply (it needs this branch's `fingerprints_kimi.py` and `test_router_kimi_parity.py` first):

    git apply docs/model-catalog/2026-12-20-kimi-decide-for-vendor.patch

The patch's behaviour, pinned by its 10 tests: a request naming a Kimi model reaches `decide_kimi`
and returns a `KimiDecision`; a K2-series id **raises** `DeprecationError` out of the dispatcher (by
design, so its first caller must answer `err.http_status` and `err.to_error_body()` and not let it
become a 500; nothing calls the dispatcher today); a request naming no model is never dispatched to
Kimi; every other vendor still takes the unchanged path. Rule 2 of the board (no `cli/src/peek/`
merges until the tagline row lands) is satisfied: that row reads `landed` (`fe72712`).

## What this does not do

* **It is not wired into the gateway.** Nothing in `app.py` calls `decide_for_vendor` (true of the
  Gemini, Meta and Mistral entries too), and the Kimi branch of it is a patch not yet applied, so
  `decide_kimi` is reachable from code and tests and not from a live request. Nothing calls
  `select_model` at request time and
  `OPENAI_COMPAT_FAMILY` still rejects `moonshot`. Serving Kimi as an upstream needs a decision:
  the catalogue's route-target contract requires a haiku-class model per family (a slot may
  only fall back to a **lower** tier) and Moonshot publishes no small model. Labelling K3.1 Pro
  `haiku` to pass that check would mislabel it for every ceiling in the product.
  `test_kimi_is_catalogued_but_quarantined_and_is_not_a_route_target` goes red if someone wires it
  without making that decision.
* **No effort is injected into a request.** The wire field for Kimi is unverified; `WIRE_FIELD`
  is documented and nothing writes it.
* **No batch routing.** Never assumed (see conflict 3).

## What the catalogue change does buy (this is not cosmetic)

Before this change `detect_family("kimi-k3.1-pro")` was `None`. A `kimi-*` request on the
Anthropic route was therefore family-less: the cross-vendor guard in `router.decide()` never
fired and the request was answered by a Claude model. Now it is a passthrough
(`test_a_kimi_request_on_the_anthropic_route_is_a_passthrough_not_answered_by_claude`), and the
dollar ceiling can price Kimi ids (`$12` / `$18` on the router's 1M-in / 1M-out basket).

## Where the brief, the vendor page and the web disagree

Vendor page read 2026-12-20: `platform.kimi.ai/docs/pricing/chat-k3`. **Its price tables came
back empty in the fetched text**, so no dollar figure below was read from the vendor.

| # | Brief | What was found | Handled |
| --- | --- | --- | --- |
| 1 | K3 is used "only when context exceeds 262K or max effort is required". | The page says **all K3-series models have 1,048,576 tokens**; 262,144 is the retired K2 window. So context above 262K is served by K3.1 Pro itself, and `max` is available on K3.1 Pro too. | Implemented **literally** (the brief's test requirement is explicit), as `K3_CONTEXT_THRESHOLD`, and flagged in `SPEC_CONFLICTS`. **Decided 2026-12-20 (owner): keep as written.** |
| 2 | Max-effort work goes to K3. | K3 scores 23.03% on Terminal-Bench 4.1 in Claude Code against 59.70% for K3.1 Pro (the brief's own numbers). Max-effort **coding** routed to K3 gets the weaker coder. | Same: literal, flagged. |
| 3 | "No batch discount exists for K3-series models." | The page: "`kimi-k3.1-pro` and `kimi-k3` support batch inference ... billed at 60% of the standard price." | Router behaviour is identical either way (never batch, never assume a saving: `BATCH_DISCOUNT_ASSUMED = 0.0`). The reported 60% is recorded as data. |
| 4 | K2 retires 2026-12-31. | Page: "plan to retire all K2 series models by the end of December 2026"; no day. A reseller notice dated 2026-12-18 says kimi-k2.5 / k2.6 / k2.7-code are already retired (third party, unverified). | The block never reads the date; it matches the series by pattern. |
| 5 | `kimi-k3.1-pro-highspeed` not mentioned. | Third parties list it at $4 / $20. | Not fingerprinted (exact match only); a request naming it gets "no claim". |
| 6 | Kimi Code CLI "56.7% pass" sits beside K3.1 Pro's TB 4.1 scores. | A FrontierHarness figure, a **different benchmark**, and the brief attributes the 88% cache rate beside it to K3. | Kept on the harness profile, never as a K3.1 Pro score. |
| 7 | mini-swe-agent shown in the K3.1 Pro lineup. | The brief gives a cost (~$3.90/task) and no score. | `score=None`, `cost_per_task_usd=3.90`. |
| 8 | Effort mapping "xhigh" and "medium-high". | This repo's axis is `none/low/medium/high` everywhere (`metrics.normalize_effort`, `app._extract_effort`); `max` / `xhigh` already collapse to `high`. | Kimi's native `low/high/max` kept as data (`KIMI_TO_CHEAPER_AXIS`); the shared axis is not widened. A test pins it. |
| 9 | Membership tiers "Moderato" and "Allegretto". | Not on the page read. | Only those two are ranked; any other name gates nothing. |

## The rules, mapped

| Brief rule | Where |
| --- | --- |
| 1. K3.1 Pro is the default | `select_model` default; `test_default_is_k3_1_pro_...` |
| 2. K3 only for context / max reasoning | `K3_CONTEXT_THRESHOLD`, `max-effort`; **conflicts 1 and 2** |
| 3. Effort mapping, nothing above `max` | `EFFORTS`, `advise_effort`; no `max` is advised on the router's say-so, and `low` is honoured but never advised |
| 4. Harness is an input; per-harness scores | `harness_scores`, `recommend_harness`, `HARNESS_PROFILES` |
| 5. Cheapest provider meeting a 99% uptime bar | `cheapest_provider`; **no provider has a recorded uptime yet, so it returns the vendor reference rate and says why** |
| 6. No batch | conflict 3 |
| 7. Membership gates context | `membership_allows`; the 1M-window gate has no "effective working context" number to apply (the brief gives none), so it simply withholds the K3 context trigger |

Consent (inherited from `router.py`): a model the caller **named** is not upgraded unless
`allow_upgrade_above_requested`; K3 is then reported as `k3_advised` and not applied. A caller who
named K3 can be moved **down** to K3.1 Pro. This is an interpretation of "K3 selected only when
...": the brief does not say what happens to a caller who named K3.1 Pro and asked for `max`.

## Verification

Base for the final run: `origin/dev` d75cfe4 (includes the merged PR #3). Derived test set, stated before
running: the new file; the other gateway files, because `pricing.py` is imported by `app`, `metrics`,
`reporting`, `model_discovery` and `router`; the 13 JS test files that import `models.js` / `pricing.js`
(computed with grep) plus the three parity gates `npm test` runs. Everything ran through `heavy-run`.
Control = a detached worktree at exactly d75cfe4 with no Kimi code (checked: 0 `kimi` hits in its
`models.js`).

| Check | Result |
| --- | --- |
| Gateway suite, control at d75cfe4 | 766 passed, 2 skipped, 0 failed |
| Gateway suite, this branch (merged with d75cfe4) | 880 passed, 2 skipped, 0 failed |
| Identity comparison, by test name | Nothing in the control is missing or changed; the 114 additions are all `test_router_kimi_parity`. |
| Kimi parity file with the decide-path patch applied | 133 passed (114 + the 19 dispatch tests), then green again after every restore |
| `sync-prices.js --check` | price tables in sync; 95 ids agree across JS and Python |
| `check-period-parity.js`, `check-policy-parity.js` | both pass (policy parity 135 prompts x 98 models x 12 combos) |
| JS, the 13 importer files | 459 tests, 457 pass, **2 fail, and both fail identically at the control** |
| Mutation checks (10) | **10 killed, 0 survived**; restores verified by content; patch reversed and tree asserted clean |

The two JS failures are `inject_tagline.test.js` "injects the rendered savings line, never a runnable
command" and `store.test.js` "CONCURRENT MUTATORS: a coverage write can never erase a tombstone". Both
fail by name at the control (d75cfe4, 88 of 90 pass in those two files in both trees) and the second also
failed at the earlier base 92559ba. The store test is a 67-second concurrent-write test whose counts vary
(38, 18 of 40 across runs), so it is load-sensitive. Neither is touched by this change.

Mutations, each a single edit to the line the assertion reads, with the number of tests that went red:
the `moonshot` family pattern removed (27), the K2 block made an exact list instead of a pattern (13),
the context boundary `>` to `>=` (1), the no-upgrade consent rule removed (2), `max` collapsed to `high`
(14), an unmeasured provider counted as meeting the uptime bar (2), the dispatcher branch deleted (16),
an unranked membership treated as below the bar (12), `low` advised for a trivial request (3), K3
applied over a named K3.1 Pro (2).

**Environment notes that cost time and are worth knowing.** (1) A sparse worktree that omits `cli/assets/plugin`
and `cli/bin` fails 32 of these JS tests with ENOENT; a first read of that as "my change broke 32 tests"
would have been wrong, and widening the cone to `cli/` cleared 31 of them. (2) The first baseline run
went to a remote Mac whose Xcode Python has no pytest; its exit 1 measured nothing. (3) zsh does not
word-split an unquoted variable, so a `$FILES` list reached pytest as one path ("no tests ran", exit 4);
a zero there is a fact about the command.

## Not verified

* K3.1 Pro / K3 **prices** (vendor tables empty), the **benchmark numbers**, the **provider
  prices**, and the Cloudflare "cheapest" claim are the brief's and third parties'. Re-read them
  from the live vendor page before the next `CATALOG_AS_OF` bump.
* Whether Kimi accepts `reasoning_effort` (no injection is implemented for that reason).
* Provider uptime: none is recorded, so Rule 5's bar is structurally unmet.
* `max_output_tokens` (1,048,576) is the brief's; the vendor page does not state it.

## Follow-ups

* **Decided (owner, 2026-12-20): keep conflicts 1 and 2 as written.** K3 stays chosen by context above
  262,144 tokens or by `max` effort. The contradiction with Moonshot's page is known and accepted; the
  tests that pin it stay as they are, and `SPEC_CONFLICTS` keeps the record so a later reader sees why.
* **Owner decision:** whether to serve Kimi as an upstream, which needs a route-target contract
  that allows a family with no haiku-class model.
* `wt/router-v2-codex` (`068831b`) must land before any shared vendor-dispatch table exists; if
  it does, `fingerprints_kimi` registers there as a small additive entry.
