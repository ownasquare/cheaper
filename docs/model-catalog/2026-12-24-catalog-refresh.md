# Model catalog refresh, 2026-12-24 (spec 006 T001)

## Why

The bundled list marked 27 retired models as eligible for automatic routing, had no long-prompt price for
`gpt-5.5-pro`, billed `gemini-3.6-flash` at twice its current price and could not price Mistral's own API ids.
Spec 006 FR-002, FR-004 and FR-005. `BUNDLED_CATALOG_AS_OF` is now `2026-12-24`. Schema 1; no route target moved.

## What changed (`cli/src/peek/models.js`; `app/model_prices.json` is generated from it)

- **27 retired rows** (9 Anthropic, 11 OpenAI, 7 Mistral): `routingEligible: false`. Prices stay, so old calls
  still price. Anthropic's dates hold for Anthropic's own platforms; some of these still run on partner clouds.
- `gpt-5.5-pro`: above 272,000 input tokens, $60 in and $270 out.
- `gemini-3.6-flash`: $0.75 / $3.75 / $0.075 from 2026-12-15 (the first day we read it) to 2026-12-31.
- Mistral API ids added as aliases: the `-2512`, `-2603`, `-2508`, `-2509`, `labs-` and `open-` forms.
- `grok-4.20`: xAI's three listed ids as aliases (same price).
- **New rows, none an automatic target**: `gpt-6.2-cyber`, `gpt-6-cyber`, `gpt-5.6-cyber`, `gpt-5.5-cyber-preview`,
  `gpt-6-rosalind`, `gpt-rosalind-research`, `gpt-rosalind-discovery`, the OpenAI law and healthcare
  configurations (ten ids), `gpt-5.3-codex` and `gemini-3-flash`. The cyber and Rosalind tiers are our own
  choice, not a reviewed capability judgement. OpenAI calls some law, healthcare and Rosalind prices promotional
  "at least through December 31, 2026", with no end date, so no dated window was written.

## Pages read on 2026-12-24 (raw files, not summaries)

| Vendor | Pages | Changes | Could not read, or not on the page |
|---|---|---|---|
| Anthropic | platform.claude.com/docs/en/about-claude/pricing.md, /models/overview.md, /about-claude/model-deprecations.md | 9 retired | listed Claude prices match; fast, batch and partner prices not compared |
| OpenAI | developers.openai.com/api/docs/pricing.md, /models.md, /deprecations.md, /models/gpt-5.3-codex.md | 11 retired, long price, 17 rows | listed standard prices match; fast, batch and flex not compared |
| Google | ai.google.dev/gemini-api/docs/pricing.md.txt, /models.md.txt, /deprecations.md.txt (redirect to aistudio.google.com) | 3.6 Flash window, 3 Flash row | Gemini 4 cached prices and redirects wait (below) |
| xAI | docs.x.ai/developers/models.md (redirects to docs.grok.com) | grok-4.20 ids | `grok-build-0.1` is not on the page |
| DeepSeek | api-docs.deepseek.com/quick_start/pricing.md | none | peak and off-peak prices do not fit schema 1 |
| Mistral | docs.mistral.ai/inference/pricing.md, /models.md, and the pages of Large 3, Medium 3.5 and Codestral | 7 retired, API ids | Large 3, Medium 3.5, Codestral and Devstral show **no price** on the pages read |
| Moonshot | platform.kimi.ai/docs/models.md, /pricing/chat.md | none | **no price figures**: Kimi prices stay, unverified |
| Meta | dev.meta.ai/docs/pricing-rate-limits | none | read, but Muse figures were not compared; terms not checked |
| Qwen | alibabacloud.com/help/en/model-studio/model-pricing | none | not compared; terms not checked |
| Microsoft | github/docs models-and-pricing.yml | none | MAI prices match; these are GitHub's Copilot rates |

## Prices with no official source today (schema 1 cannot say "no price")

`kimi-k3`, `kimi-k3.1-pro`, `grok-build-0.1`; the older rows of `mistral-large-3`, `mistral-medium-3.5`, `codestral`,
`devstral-2`, `devstral-small-2`, `mistral-nemo` and the Mixtral rows, carried from earlier readings; `claude-3-opus`
and `claude-3-7-sonnet`/`3-5-sonnet`/`3-5-haiku`/`3-haiku` where Anthropic's page no longer lists them. The evidence
rule (T016, T015) removes any price it cannot source.

## Waits for T015 ("Rows due now")

Update, same day: the pages were read again and the DeepSeek and Gemini 4 cached prices went in; see
`2026-12-24-price-reread.md`, which replaces what D03 (cached price) and D06 (peak price) say below.

D03 Gemini 4 cached and cache-write prices; D04, D05 redirects; D06 DeepSeek (`deepseek-flash` stays unpriced
until off-peak prices can be written); D07 Muse; D08 `kimi-k3.1-pro-highspeed` and `kimi-k3.2-flash` (no price);
D10 decommission dates; D11 to D17; D18 retired models with no row (`gpt-5-codex`, `gpt-4-turbo`, `gpt-3.5-turbo`
and others).

## Tests

`cli/test/catalog.test.js` and `cli/assets/gateway/tests/test_catalog_runtime.py` read the hand-written table
`cli/test/fixtures/catalog/retired-2026-12-24.json`. On the previous source the three new JavaScript tests failed
(27 rows approved, `mistral-large-2512` unpriced, no long price).

`peek.test.js` and `policy_parity.test.js` pins were reworked (gpt-5.5-pro long tier, 13 new same-tier pairs); the
anti-saving and same-tier tests now read list price, so they do not flip when the dated Flash prices lapse.

Gateway: `test_app.py` discovery tests now offer live models (retired ones are never chosen), the fingerprint gap list
no longer holds `gpt-5.3-codex`, and the anti-saving parity test reads list price.

**Affects**: every reader of `model_prices.json` (router, `peek`, reports, the tagline). `cheaper-desktop` and
`cheaper-web` copy figures and were not touched.
