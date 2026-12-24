# Official pricing pages read again, 2026-12-24 (spec 006 T015, the part schema 1 can hold)

**What changed** (`cli/src/peek/models.js`; `app/model_prices.json` is generated from it):

| Row | Before | Now (in / out / cached read, per 1M) | Page |
|---|---|---|---|
| `deepseek-v4-flash` | 0.14 / 0.28 / 0.0028 | 0.30 / 1.20 / 0.006, peak; billed as `deepseek-flash` | api-docs.deepseek.com/quick_start/pricing.md |
| `deepseek-v4-pro` | 0.435 / 0.87 / 0.003625 | 1.32 / 3.96 / 0.044, peak | same |
| `deepseek-flash` | no row | 0.30 / 1.20 / 0.006, peak; not approved | same |
| `gemini-4-carbon`, `-neon`, `-hydrogen`, `gemini-helium` | cached read at input price | 0.20, 0.15, 0.075, 0.075 | ai.google.dev/gemini-api/docs/pricing.md.txt |

Each old price stays in a window up to 2026-12-23, so earlier calls price as before. Carbon is the exception for
2026-12-01 to 2026-12-23: its one window covers its older price to 11-30, so cached reads of those days now use $0.20.

**Why**: DeepSeek's two route-target prices were less than half of today's page, and Google publishes the Gemini 4
cached prices (spec 006 D4).

**Affects**: every reader of `model_prices.json`. `deepseek-flash` now has a price and a tier, so the router treats a
request for it like any haiku-tier DeepSeek model (same price as `deepseek-v4-flash`). No route target moved.
`policy_parity.test.js`'s pinned pair count moved from 110 to 113 (three $0.00 pairs for the new row).

**Proof**: `cli/test/catalog_refresh_facts.test.js` reads `cli/test/fixtures/catalog/facts-2026-12-24.json`: 96 rows
transcribed from the pages (address and day), 32 rows named as having no official source. It failed on the list
before this change.

**Pages read** (raw files): Anthropic price, models and deprecation; OpenAI price, models, deprecations and
GPT-5.3-Codex; Google price, models and deprecations; xAI models and Composer 2.5; DeepSeek; Mistral price and models;
Moonshot models and chat price; Meta price (Muse wonder, spark and ember figures match `fingerprints_meta.py`);
GitHub's MAI table. Alibaba's Qwen page was fetched and **not compared**. Vendors' terms were not checked.

**Not met: "no source means unpriced".** 32 rows still carry a price no official page shows today. Schema 1 requires a
price on every row, and the rule that removes them is T016 with T013 and T014, which are not built. The list is in the
facts file under `unsourced`; `grok-build-0.1` in it is still a route target. `claude-opus-4-8`'s fast price is also
no longer on Anthropic's page (D13) and stays.

**Still open** (T015 is not done):

- DeepSeek off-peak prices: a call outside 01:00-04:00 and 06:00-10:00 UTC on Chinese working days costs half of what
  is shown. Needs `offPeak` (T013, T014) and an official holiday list.
- Moving DeepSeek's two `deepseek-v4-flash` slots to `deepseek-flash` waits for the decide-path owner.
- Redirects with their dates (`gemini-2.5-pro`, `-2.5-flash`, `-3.5-flash`, `-3.7-flash`), the Gemini 4 cache-write
  price from 2027-01-12, Muse rows, rows for the models without one, decommission dates, batch, flex, fast and
  regional prices, `tokenFactor`, `due.json`, `EVIDENCE_REQUIRED`.
- **No second agent or person has compared 20 rows with the live pages**, which T015 asks for.
