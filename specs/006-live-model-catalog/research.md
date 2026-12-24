# Research: live model catalog

**Date**: 2026-12-24 | **Code read at**: `origin/dev` `cb4bf79c` | **Spec**: [spec.md](./spec.md)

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
| Vendor facts | `app/fingerprints_*.py` (10 files) | Effort levels, contexts, lifecycle dates (Mistral), status labels (OpenAI), a hard block (Kimi K2), own price tables (Meta, Qwen) |
| Other model tables | `app/effort_downgrade.py`, `app/cache_prefix.py`, `app/model_switch.py`, `router.py::_FALLBACK_MODELS`, `cli/assets/plugin/skills/adaptive-model-router/SKILL.md` | Model ids written in code or text |
| Desktop | `cheaper-desktop` bundles `../cheaper-app/cli`; `scripts/verify-bundle.js` fails the check when the catalog is over 45 days old | No list of models of its own |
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

## 4. The refresh due now

Compared with `dev`'s catalog. **Checked by script**: every Claude price on Anthropic's page (23 models, all equal), every Grok price below 200k tokens (all equal), input, output and cached
price of every OpenAI text model on the Standard table (all equal). **Compared by eye**: Google, Mistral, DeepSeek, Moonshot, Meta. **Not compared**: Qwen, the fast and batch tables.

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

Figures are US dollars per million tokens: input / output / cached input. Meta rows must also be compared with `fingerprints_meta.py`.

### Models that exist and have no row

`gpt-5.6-cyber`, `gpt-6-cyber`, `gpt-6.2-cyber`, `gpt-rosalind-research` (restricted access), `gpt-5.3-codex` (deprecated), `kimi-k3.1-pro-highspeed`, `gemini-3-flash-preview`,
and `kimi-k3.2-flash`, which Moonshot documents but does not sell on its platform yet: today's only confirmed **upcoming** text model. Prices for these were not read: `unverified`.
Image, audio, video, embedding, moderation and robotics models are listed by the vendors and are out of scope.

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
| Signature | RSA-3072, PKCS#1 v1.5, SHA-256, in one file with the data | Node verifies it natively. Python can verify it with the standard library: raise to the exponent, compare the whole padded block. One file cannot be half-updated by a cache | Ed25519 (not in Python's standard library, needs a new package). GitHub attestations (heavy verifier). A separate signature file (the cache can serve old data with a new signature) |
| Order of versions | An integer `revision`, plus `as_of` as a day | Fixes F4. The desktop account contract needs `as_of` to stay a calendar day | Date only |
| Who collects | A scheduled GitHub Action with fixed parsers per vendor | Repeatable and reviewable | An AI model reading the pages (can invent an id or a price) |
| What is automatic | Only changes that cannot make a request dearer or weaker: a new unapproved row, a retirement, small price changes seen twice | The owner must not be the bottleneck, and a wrong route target costs users money | Everything automatic; nothing automatic |
| Lifecycle | Dates in the data, state worked out when read | An offline machine still stops choosing a model on its retirement day | A stored state that is wrong between refreshes |

**Limits of GitHub's scheduler** (*read*, GitHub documentation): scheduled workflows run only from the default branch, which here is `main`, and in a public repository they are disabled
after 60 days without activity. Both shape the plan.

## 6. Not verified

- Whether production `cheaper.app` shows the old web figures; only `cheaper-web` `origin/dev` was read.
- Prices for Moonshot and Qwen, and for the rows marked `unverified` above.
- Terms of use of the vendor sites. The dates partner clouds use.
- Whether any vendor accepts the catalog's marketing-style ids as aliases.
- No test suite was run for this document. The commands marked *run* were single probes against `cb4bf79c`.
