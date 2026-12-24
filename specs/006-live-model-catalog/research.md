# Research: live model catalog

**Date**: 2026-12-24 | **Code read at**: `origin/dev` `cb4bf79c`; F16 on by the review at `4d9df89b` | **Spec**: [spec.md](./spec.md) | **Review**: [review.md](./review.md)

**The brief in short.** *Who*: the implementers and reviewers named in spec.md. *What* and *why*: installed copies learn new, retiring and retired models by themselves. *When*, *where*, *how*: [plan.md](./plan.md).
*Requirements, acceptance criteria, definition of done*: spec.md, in the sections of those names. *Current state*: sections 1, 2 and 4 below.

Labels: *run* = I executed it and read the output. *read* = I read the code or page. *inferred* = follows from the two.
Paths are in `cheaper-app` unless another repository is named. `app/` means `cli/assets/gateway/app/`.

## 1. What already exists

| Piece | Where | What it does |
|---|---|---|
| Authored rows | `cli/src/peek/models.js`, `BUNDLED_CATALOG` | 108 priced models, 27 quarantined, `as_of` 2026-12-15. A person edits a JavaScript file |
| Route targets | `cli/src/peek/pricing.js`, `BUNDLED_ROUTE_TARGET` | One model per tier for 6 vendors |
| Generator and gate | `cli/scripts/sync-prices.js` | Writes `app/model_prices.json` (29 KB); checks that route targets resolve and match their tier; compares price answers from JS and Python |
| Validators | `models.js::validateCatalogDocument`, `app/pricing.py::validate_catalog_document` | Two hand-written copies of the same rules, `schema_version` 1 |
| Remote fetch, CLI | `cli/src/catalog.js` | `cheaper catalog refresh` and `status`. HTTPS, 5 s, 2 MB cap, 3 redirects. Runs only when a person types it |
| Remote fetch, gateway | `app/app.py`, `_catalog_refresh_loop` | At start, then every 24 h. A failure also waits 24 h |
| Channel | `raw.githubusercontent.com/ownasquare/cheaper/main/cli/assets/gateway/app/model_prices.json` | The release branch's copy of the generated file |
| Installed copy | `~/.cheaper/catalog/current.json`, `last-good.json`, `refresh-state.json` | Atomic write, mode 0600, refuses an older `as_of` |
| Account discovery | `app/model_discovery.py`, `app.py::_account_model_map` | Asks the user's provider for its model list and picks the first approved model the account can use |
| Vendor facts | `app/fingerprints_*.py` (10 files) | Effort levels, contexts, lifecycle dates (Mistral), status labels (OpenAI), a hard block (Kimi K2), own price tables (Meta, Qwen, DeepSeek with peak hours and a holiday list "written from memory") |
| Other choosers | `decide_gemini`, `decide_kimi`, `decide_qwen`, `decide_meta`, `meta_fallback_route`, `app.py::_provider_decision` | Pick models from their own files or from `ROUTE_TARGETS`, without asking the catalog whether the model still exists |
| Other model tables | `app/effort_downgrade.py`, `app/cache_prefix.py`, `app/model_switch.py`, `router.py::_FALLBACK_MODELS`, `cli/assets/plugin/skills/adaptive-model-router/SKILL.md` | Model ids written in code or text |
| A direct reader | `app/context_advice.py::_price_rows` | Opens the bundled `model_prices.json` itself, so it never sees a fetched list |
| Reseller prices | `app/provider_prices.py`, `cli/src/peek/provider_prices.js` | One sheet a day from OpenRouter and Hugging Face. For an OpenRouter call the vendor's price is used first (F32) |
| Desktop | `cheaper-desktop` bundles `../cheaper-app/cli`; `scripts/verify-bundle.js` fails the check when the catalog is over 45 days old | No list of models of its own. Its window shows the gateway's dashboard; `renderer/index.html` is loaded by no window |
| Web | `cheaper-web/web/js/trackers.js` | A hand-kept mirror. Its `catalogAsOf` is 2026-09-09 |
| Earlier design | `docs/superpowers/plans/2026-09-09-runtime-model-catalog.md`, `docs/model-catalog/*.md` | Quarantine rule and exact-id pricing. Both are kept by this spec |

## 2. What is missing or broken

- **F1. No released Cheaper can fetch a catalog.** *run*: npm's latest is 0.4.2 (2026-08-19). Its package answers 404 for `src/catalog.js` and
  200 for `src/peek/models.js`, whose `CATALOG_AS_OF` is 2026-08-09. The fetcher is in source on `main` and `dev`, unpublished.
  Desktop's latest release is v0.4.1 (2026-08-10).
- **F2. The channel is stale, so every refresh fails.** *run*: the live URL serves `as_of` 2026-09-09 with 88 models. Installing those bytes with `dev`'s
  code raises "catalog would roll back the active catalog". A gateway built from `dev` and running on a real machine reports `source: bundled`,
  `refresh_error: ValueError`; that this is the same refusal is *inferred*. `main` is 2,390 commits behind `dev`, and only a release moves it.
- **F3. Nothing watches the vendors.** *read*: every refresh so far was a person or an agent reading pages by hand. `.github/workflows/` has no scheduled job.
- **F4. Same-day documents replace each other.** *run*: a copy of the current document without the two Claude 5.6 rows, same `as_of`, was accepted.
  The model count fell from 108 to 106 and `claude-opus-5-6` stopped having a price. Order is by date only.
- **F5. Last-good is never read.** *run*: with a broken `current.json` and a valid, newer `last-good.json`, both runtimes used the bundled catalog.
  A search of `cli/` found writers of that file and no reader.
- **F6. The two validators disagree.** *run*: `"cacheRead": null` passes in JS and fails in Python.
- **F7. A third id normaliser differs.** *run*: `model_discovery.canonical_model_id` does not strip `global.anthropic.`; `pricing.canonical` does.
- **F8. Retired models may still be chosen.** *run*: 27 rows whose vendor says the model is retired (section 4) have `routingEligible: true`, so they are in the
  fallback candidates. The schema has no lifecycle field.
- **F9. Fallback ignores price.** *run*: for an account without `claude-opus-5-5`, discovery picks `claude-fable-5` ($10/$50 per million tokens against $4/$20).
  For OpenAI without `gpt-5.6-sol` it picks `gpt-5.5-pro` ($30/$180). The router's dollar ceiling still limits this when the model the caller named has a price.
- **F10. An unknown model can be upgraded.** *run*, `router.decide`, defaults, upgrades off: `claude-sonnet-6` and `claude-nova-1` (invented ids) with hard text are both sent to
  `claude-opus-5-5`, and with light text to `claude-haiku-5-5`. No tier and no price means no ceiling. `claude-sonnet-5-6` behaved this way until its row was added on 2026-12-23.
- **F11. Real API ids have no price.** *run*: `mistral-large-2512`, `mistral-small-2603`, `ministral-8b-2512` and `deepseek-flash` are the vendors' own ids and do not resolve,
  because the catalog uses marketing names for them.
- **F12. No signature.** *read*: the reader trusts HTTPS and whoever can write the branch. Neither `main` nor `dev` has branch protection or ruleset (*run*, GitHub API: "Branch not protected", and an empty ruleset list).
- **F13. The gateway reads the whole response before it checks the size.** *read*: `_refresh_catalog_once`.
- **F14. A model's purpose is nowhere.** *read*: no field says what a model is for.
- **F15. "Priority" is priced at 1.8 times for every model.** *run*: OpenAI's Fast table lists 2.0 times for the GPT-6 line, 2.5 for `gpt-5.5` and 1.75 for `gpt-4.1`.
  That `priority` is billed as Fast is *inferred* from the deprecations page, which names them together.

**Found by the review** (single probes on `4d9df89b`, Node 20, Python 3.11, empty home folder):

- **F16. A row without a price counts as priced.** *run*: with `in` and `out` taken out of a row, `is_priceable` and `isPriceable` say yes; then Python raises `KeyError: 'in'`, JavaScript gives `NaN`, and `estimateCall` books a saving of -0.0006. Outside the pricing
  files themselves, 16 files in `app/` and 5 in `cli/src` call these functions, and most read "a row came back" as "it has a price".
- **F17. The router cannot take an empty slot.** *run*: with `None` in the top slot, `decide` answers with the model `None`. With the slot missing it raises `KeyError`. In both cases `_map_family` gives nothing, the rule against other vendors' models is off, and `grok-4.3` on the
  Claude route is answered by `claude-haiku-5-5`. `_triage_tier` reads `["haiku"]` before its `try` (*read*).
- **F18. Discovery keeps a retired target.** *run*: `select_model_map` returns the listed target when the account's list is unknown, empty, or has none of the candidates.
- **F19. A newer model is answered by an older one at the same price.** *run*: hard text for `claude-opus-5-6` goes to `claude-opus-5-5` ($24 against $24 on the router's basket), and for `claude-sonnet-5-6` to `claude-sonnet-5-5`. Nothing is saved.
- **F20. Prices without an official source.** *read*: the comment above Kimi's rows says the figures come from other sites; `fingerprints_meta.py` and `fingerprints_qwen.py` say "not verified against a provider price page"; the Gemini 4 comment says the same, though Google's page now
  confirms them. xAI's page does not list `grok-build-0.1`, which is a route target (*read* 2026-12-24).
- **F21. Fixed factors are wrong in places.** *run* against the vendors' pages: `gpt-5.5` as priority $9.00 per million in, OpenAI's Fast table $12.50; as flex $5.00, OpenAI $2.50; cached input of `gemini-3.1-pro` in a batch $0.10, Google $0.20 (the same as outside a batch). OpenAI's page says that
  priority was renamed Fast on 2026-07-30, which settles F15's open point.
- **F22. History is priced again on every read.** *read*: `metrics.py`, `store.py` and `derive.js` keep tokens and the day, and ask today's list for the price of that day.
- **F23. The gateway watches one file.** *read*: `reload_catalog_if_changed` looks at `current.json` only, and it parses and checks a changed file inside the request (`_current_model_defaults`).
- **F24. The gateway does not keep what kind of call it was.** *read*: the `decisions` table has no speed, service tier or region, so a fast call is shown at the normal price, which for Opus 5.5 is half. The chat readers do keep speed and service tier.
- **F25. Two Claude generations count the same text differently.** *read*, Anthropic's price page: Claude 4.7 and later give "approximately 30% more tokens for the same text". *worked out*: `claude-opus-4-6` answered by `claude-opus-5-5` is booked as 20% saved, and costs about 4% more for the same
  text. For `claude-sonnet-4-6` to `claude-sonnet-5-5` the real saving is about 13% and not 33%.
- **F26. A listing alone changes who answers.** *run*: `claude-nova-1` (invented) with a price and no tier, the row the watch job would add by itself, has easy requests sent to `claude-haiku-5-5`.
- **F27. Nine of the 18 slots have no stand-in that costs no more than the target**, once the 27 retired rows are out: Claude cheap and top, Google cheap, xAI cheap and top, all three of DeepSeek, Mistral middle (*run*).
- **F28. Python accepts a signature that Node refuses.** *run*: a valid 3072-bit signature plus the modulus, still 384 bytes long, passes the `pow` comparison and fails in Node.
- **F29. A 24-hour timer stands still while a Mac sleeps.** *run*: Python's monotonic clock here is `mach_absolute_time()`, and `asyncio` waits on that clock. That this clock stops during sleep is Apple's documentation, *not tried*.
- **F30. The process registry refuses new kinds of process.** *read*: `processes.js` knows four roles and throws on others; its clean-up ends any child whose parent is gone.
- **F31. Workflows here cannot open pull requests.** *run*, GitHub API: `can_approve_pull_request_reviews` is false; the default token is read-only. `main` is still at `as_of` 2026-09-09 with 88 models.

- **F32. A call through OpenRouter is priced as if the vendor had sold it.** *read*: `resolve_model` asks the vendor's row first, because "OpenRouter forwards vendor ids at the vendor's list price". *run*, OpenRouter's public list on 2026-12-24: `mistral-5-flash` $0.084 and
  `mistral-5-nano` $0.042 per million in, against $0.21 and $0.105 in the catalog, so 2.5 times too much; `mistral-nemo` 5 times.

Two things that looked broken and are not: Anthropic discovery already asks for 1,000 models (`?limit=1000`), and unknown ids are unpriceable on purpose.

## 3. Official sources, checked 2026-12-24

All were fetched without a login. "Markdown" means the vendor serves a plain-text version of the page, which is far safer to parse than HTML.

| Vendor | Models and prices | Lifecycle | Format | Note |
|---|---|---|---|---|
| Anthropic | `platform.claude.com/docs/en/about-claude/pricing.md`, `/models/overview.md` | `/about-claude/model-deprecations.md` | Markdown tables | `GET /v1/models` returns `lifecycle`, `deprecated_at`, `retires_at`, `capabilities`; needs a key |
| OpenAI | `developers.openai.com/api/docs/pricing.md`, `/models.md` | `/api/docs/deprecations.md` | Markdown tables | Many tables per page (Standard, Fast, Batch, Flex): the heading decides |
| Google | `ai.google.dev/gemini-api/docs/pricing.md.txt`, `/models.md.txt` (now redirect to `aistudio.google.com/docs/`) | `/deprecations.md.txt` | HTML tables inside Markdown | Cells contain a bare `<=`. A tag stripper deletes the long-context price |
| xAI | `docs.x.ai/developers/models.md` (redirects to `docs.grok.com`) | none found | Markdown tables | The language-models endpoint also returns prices, aliases and the long-context threshold; needs a key |
| DeepSeek | `api-docs.deepseek.com/quick_start/pricing.md` | same page, footnotes | Markdown tables | Prices depend on the hour |
| Mistral | `docs.mistral.ai/inference/pricing.md`, `/models.md` | `/models.md`, "Deprecated & retired models" | Markdown tables | Gives real API ids and both dates |
| Moonshot | `platform.kimi.ai/docs/models.md` | same page | Markdown | The price tables came back **empty** in `docs/pricing/chat.md`, as on 2026-12-20: prices stay `unverified` |
| Meta | `dev.meta.ai/docs/pricing-rate-limits` | same page | HTML | Muse models; Llama not listed there |
| Alibaba (Qwen) | `alibabacloud.com/help/en/model-studio/model-pricing` | not looked for | HTML, 0.5 MB | Prices differ by region. No official figure is transcribed here |
| Microsoft MAI | `github/docs` `data/tables/copilot/models-and-pricing.yml` | promo dates in footnotes | YAML | GitHub's rates, used as the only seller |

- `robots.txt` for the first seven documentation hosts allows these paths. Meta, Alibaba and each site's terms of use were **not checked**.
- `openrouter.ai/api/v1/models` is a reseller's list. It may raise a question about a price. It is never a source for one: on 2026-12-24 it showed Mistral 5 Flash and Nano at
  40% of Mistral's own list price.
- Pages can contain text addressed to AI agents (Google's and Moonshot's do). A collector parses named tables and ignores everything else.
- Anthropic's model list: "`retired` models appear only when `retired` is requested explicitly", and a past `retires_at` on a deprecated model means "retirement is overdue, not that it has occurred" (*read*, API reference). So the gateway's present request
  shows a retired model by leaving it out.
- Two hosts had moved by 2026-12-24: `ai.google.dev` to `aistudio.google.com` and `docs.x.ai` to `docs.grok.com`. Both pairs belong on the host list.
- Partner clouds: Anthropic's page sends readers to AWS and Google Cloud for their prices, and says that regional endpoints there cost 10% more. The dates on its deprecation page hold for Anthropic's own platforms only.

## 4. The refresh due now

Compared with `dev`'s catalog. **Checked by script**: every Claude price on Anthropic's page (23 models, all equal), every Grok price below 200k tokens (all equal), input, output and cached
price of every OpenAI text model on the Standard table (all equal). **Compared by eye**: Google, Mistral, DeepSeek, Moonshot, Meta. **Not compared**: Qwen, the fast and batch tables. The review read the pages of Anthropic, OpenAI, Google, xAI, DeepSeek, Mistral and Moonshot again on the
same day, most of them through a summarising tool, so its additions below are leads for T015 and not evidence.

Each row here is a line of tasks.md, "Rows due now", with the task that closes it.

### Prices and rows that are wrong or absent

| Row | Now in catalog | Official page says | Source |
|---|---|---|---|
| `gpt-5.5-pro` | no long-context price | above 272k input: $60 in, $270 out | OpenAI pricing |
| `gemini-3.6-flash` | $1.50 / $7.50 / $0.15 | $0.75 / $3.75 / $0.075 through 2026-12-31, then the catalog's price. No start date given | Google pricing |
| `gemini-4-carbon`, `-neon`, `-hydrogen`, `gemini-helium` | no cached price | $0.20, $0.15, $0.075, $0.075 | Google pricing. The owner's 2026-12-21 choice kept these rows without a cached price; see spec D4 |
| `gemini-4-argon` | alias of Carbon with Carbon's older price until 2026-11-30 | calls route to Carbon at Carbon's price from 2026-12-15 | Google deprecations |
| `gemini-2.5-pro` | $1.25 / $10 | from 2026-12-01 served and billed as `gemini-3.8-flash` | Google deprecations |
| `gemini-2.5-flash` | $0.30 / $2.50 | from 2026-12-01 served and billed as `gemini-3.5-flash-lite` (same input and output price) | Google deprecations |
| `gemini-3.7-flash`, `gemini-3.5-flash` | own prices | requests route to `gemini-3.8-flash` and `gemini-3.6-flash`. Billing rate and start date not stated: `unverified` | Google deprecations |
| `deepseek-flash` | absent | peak $0.30 / $1.20 / $0.006; off-peak half | DeepSeek pricing |
| `deepseek-v4-flash` | $0.14 / $0.28 / $0.0028 | retired name, billed as `deepseek-flash` | DeepSeek pricing |
| `deepseek-v4-pro` | $0.435 / $0.87 / $0.003625 | peak $1.32 / $3.96 / $0.044; off-peak half | DeepSeek pricing |
| `muse-wonder-1.0` | in a separate table | $4 / $20 / $0.20 | Meta pricing |
| `muse-spark-1.1`, `-1.2`, `-1.3` | same | $1.25 / $4.25 / $0.15 | Meta pricing |
| `muse-ember-1.1` | same | $0.07 / $0.35 / $0.002 | Meta pricing |
| `muse-ember-1.0` | same | $0.10 / $0.50 / $0.004; over 200k input $0.30 / $1.50 / $0.012 | Meta pricing |

| `gemini-4-carbon`, `-neon`, `-hydrogen` | no cache-write price | from 2027-01-12 cache writes cost 1.25 times the input price of the service tier | Google pricing (review) |
| `kimi-k3`, `kimi-k3.1-pro` | $3 / $15 / $0.30 and $2 / $10 / $0.20 | no figures shown on Moonshot's page, read twice | Moonshot pricing; the present figures have no official source |
| `grok-build-0.1` | $1 / $2 / $0.20, a route target | not on the page | xAI models (review) |
| `claude-opus-4-8` | fast price $10 / $50 | the fast table has Opus 5.6, 5.5 and 5 but not 4.8 | Anthropic pricing (review) |
| `claude-3-opus`, `claude-3-7-sonnet`, `claude-3-5-sonnet`, `claude-3-5-haiku`, `claude-3-haiku` | prices from an older page | no longer on the page | Anthropic pricing (review) |
| all rows | priority = 1.8 times, batch = 0.5 times, flex = normal | own tables for Fast, Ultrafast, Batch and Flex; not every model is in each | OpenAI, Google, Anthropic pricing (review) |
| rows of Anthropic (4.6 and later) and OpenAI (released since 2026-03-05) | no regional price | 1.1 times for US-only or regional processing | Anthropic, OpenAI pricing (review) |

Figures are US dollars per million tokens: input / output / cached input. Meta rows must also be compared with `fingerprints_meta.py`.

### Models that exist and have no row

`gpt-5.6-cyber`, `gpt-6-cyber`, `gpt-6.2-cyber`, `gpt-rosalind-research` (restricted access), `gpt-5.3-codex` (deprecated), `kimi-k3.1-pro-highspeed`, `gemini-3-flash-preview`,
and `kimi-k3.2-flash`, which Moonshot documents but does not sell on its platform yet: today's only confirmed **upcoming** text model. Prices for these were not read: `unverified`.
Image, audio, video, embedding, moderation and robotics models are listed by the vendors and are out of scope.

**Retired and without a row** (review): the vendors' lifecycle pages name more retired text models than the catalog has, among them `gpt-5-codex`, `gpt-5.1-codex`, `gpt-5.2-codex`, `gpt-4-turbo`, `gpt-4`, `gpt-3.5-turbo`. A caller who names one gets no date and no successor from Cheaper.

### Retired: 27 rows marked as routable

- **Anthropic** (9): `claude-opus-4-1`, `claude-opus-4`, `claude-sonnet-4-5` (2026-11-30), `claude-sonnet-4`, `claude-3-7-sonnet`, `claude-3-5-sonnet`, `claude-3-5-haiku`, `claude-3-haiku`, `claude-3-opus`.
  Some still run on Bedrock or Google Cloud, which keep their own dates.
- **OpenAI** (11): `gpt-5`, `gpt-5-mini`, `gpt-5-nano`, `gpt-5-pro`, `o3`, `o3-pro` (2026-12-11); `o1`, `o1-pro`, `o3-mini`, `o4-mini`, `gpt-4.1-nano` (2026-10-23).
- **Mistral** (7): `magistral-medium`, `magistral-small`, `devstral-2`, `mistral-nemo` (2026-07-31), `devstral-small-2` (2026-03-31), `mixtral-8x7b`, `mixtral-8x22b` (2025-03-30).
  The two Magistral models are still on the price page, so the vendor's pages conflict; the deprecation table wins.

### Being decommissioned

| Model | Date | Vendor's replacement |
|---|---|---|
| `codestral` (25.08) | 2026-12-31 | none named |
| Kimi K2 series | "end of December 2026", no day | `kimi-k3.1-pro` |
| `gpt-4o`, `gpt-4o-mini`, `gpt-4.1`, `gpt-4.1-mini` | 2027-01-14 | `gpt-6-luna` |
| `claude-opus-4-5` | 2027-01-22 | `claude-opus-5-6` or `claude-opus-5-5` |
| `gpt-5.1`, `gpt-5.3-codex` | 2027-04-01 | `gpt-6.2-sol` |
| `gpt-5.4-nano` | 2027-04-01 | `gpt-6-luna` |
| `mistral-large-3`, `mistral-medium-3.5` | 2027-04-30 | `mistral-large-4` |
| `gemini-3.1-flash-lite` | 2027-05-07, earliest | `gemini-3.5-flash-lite` |
| `claude-mythos-preview` | to be announced | not read |

### Current route targets

- None of the 18 slots points at a retired model, except DeepSeek's two `deepseek-v4-flash` slots (a retired name that still works).
- `grok-build-0.1` (xAI cheap slot) is not on xAI's model page. Whether it still answers is `unverified`.
- Vendors now recommend newer models than Cheaper's targets: `claude-opus-5-6` and `claude-sonnet-5-6` at the same price as today's 5.5 targets; `gpt-6.2-sol`, `gpt-6.1-terra` and
  `gpt-6-luna`, all cheaper than today's OpenAI targets. Moving a target is a reviewed choice (spec D1).

## 5. Design choices

| Question | Choice | Why | Rejected |
|---|---|---|---|
| Where the live catalog lives | A data-only branch `catalog` in `ownasquare/cheaper`, read through the raw URL | Moves without a release, is public, keeps history, costs nothing, adds no new company to the request | `main` (moves only with a release: F2). `cheaper.app` (a production deploy each time). A paid host |
| Where the key works | Only in runs of `main`; `dev` is read as data | Many agents push to `dev` all day, and whoever can change a workflow that has the key can take it | A run on every push to `dev` (the first draft) |
| Signature | RSA-3072, PKCS#1 v1.5, SHA-256, in one file with the data | Node verifies it natively. Python can verify it with the standard library: raise to the exponent, compare the whole padded block. One file cannot be half-updated by a cache | Ed25519 (not in Python's standard library, needs a new package). GitHub attestations (heavy verifier). A separate signature file (the cache can serve old data with a new signature) |
| Order of versions | An integer `revision`, plus `as_of` as a day | Fixes F4. The desktop account contract needs `as_of` to stay a calendar day | Date only |
| Who collects | A scheduled GitHub Action with fixed parsers per vendor | Repeatable and reviewable | An AI model reading the pages (can invent an id or a price) |
| What is automatic | Only changes that cannot make a request dearer or weaker, change what is sent, or change the past: a new unapproved row, a retirement at least 14 days ahead, small price changes seen twice, and on approved rows only upwards | The owner must not be the bottleneck, and a wrong route target costs users money | Everything automatic; nothing automatic; the first draft's wider list, which let a new API id, a redirect in the past or four price steps a day through |
| Who stands in for a target | The cheapest usable one that costs less than the model the caller named | Protects the caller, and leaves a stand-in in more slots (F27) | "No dearer than the target" |
| A price without an official page | Left out | The owner's rule: accurate, even if lower | Showing it with the label "unverified" |
| Lifecycle | Dates in the data, state worked out when read | An offline machine still stops choosing a model on its retirement day | A stored state that is wrong between refreshes |

**Limits of GitHub's scheduler** (*read*, GitHub documentation): scheduled workflows run only from the default branch, which here is `main`, and in a public repository they are disabled
after 60 days without activity. Both shape the plan.

## 6. Not verified

- Whether production `cheaper.app` shows the old web figures; only `cheaper-web` `origin/dev` was read.
- Prices for Moonshot and Qwen, and for the rows marked `unverified` above.
- Terms of use of the vendor sites. The dates partner clouds use.
- Whether any vendor accepts the catalog's marketing-style ids as aliases.
- Meta's and Alibaba's pages were not opened by the review. The review's vendor figures came through a summarising tool, Anthropic's price and deprecation pages and its API reference apart, which were read in full.
- Whether GitHub lets a branch rule of a personal repository make an exception for its own job. O4 needs none.
- No test suite was run for this document. The commands marked *run* were single probes against `cb4bf79c`, those of the review against `4d9df89b`.
