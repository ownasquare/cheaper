# Model catalog refresh — 2026-12-15

Branch `wt/catalog-refresh`, cut from `origin/dev` `db7be20`. The bundled floor
(`BUNDLED_CATALOG_AS_OF`) moved from `2026-09-09` to `2026-12-15`.

## Why

On `db7be20`, `resolveModel()` (`cli/src/peek/models.js`) and `resolve_model()`
(`cli/assets/gateway/app/pricing.py`) both returned null for `claude-opus-5-5`,
`claude-sonnet-5-5`, `claude-haiku-5-5` and `claude-fable-5-2`. Calls to Anthropic's
current models therefore priced at $0, and the router could not classify them.

There was a second problem in the router. Its dollar ceiling compares the requested
model with the tier target on a 1M-in/1M-out basket. Opus 5.5 is $24 on that basket and
the old opus target, `claude-opus-5`, is $30. So a caller naming the newer model would see
a target priced above its own model. `router.py` records that exact shape as the
quality-collapse precondition.

## Sources (all fetched 2026-12-15)

| Provider | Page |
|---|---|
| Anthropic | https://platform.claude.com/docs/en/about-claude/pricing, https://platform.claude.com/docs/en/about-claude/models/overview, https://platform.claude.com/docs/en/about-claude/model-deprecations |
| OpenAI | https://developers.openai.com/api/docs/pricing (read twice), https://developers.openai.com/api/docs/deprecations |
| Google | https://aistudio.google.com/docs/pricing, https://aistudio.google.com/docs/models (redirect targets of ai.google.dev) |
| xAI | https://docs.grok.com/developers/models (redirect target of docs.x.ai) |
| Mistral | https://docs.mistral.ai/models/, /models/mistral-large-4-0, /models/mistral-small-4-0-26-03, https://mistral.ai/pricing |
| DeepSeek | https://api-docs.deepseek.com/quick_start/pricing |

Every rate below was transcribed from these pages. None is recalled, averaged or derived
from a sibling model, except where the existing `ratesFor` rescale already reproduces a
published figure. For example, OpenAI's long-context 30-minute write equals
`lc.in × cacheWrite/in` for every GPT-6.x row.

## What changed

### Rows added

All prices are USD per 1M tokens. Each row lists `routingEligible` (whether the router may pick it).

- **`claude-opus-5-5`**: opus tier, routing-eligible.
  - In $4, out $20. Cache read $0.20, which is Anthropic's 0.05x footnote. 5-minute write $5, 1-hour write $8.
  - Fast mode $8 in / $40 out.
- **`claude-sonnet-5-5`**: sonnet tier, routing-eligible.
  - In $2, out $10. Cache read $0.10 (0.05x). Writes $2.50 / $4.
- **`claude-haiku-5-5`**: haiku tier, routing-eligible.
  - In $0.10, out $0.50. Cache read $0.01. Writes $0.125 / $0.20.
  - Prompts over 100,000 tokens bill at $0.50 / $2.50 / $0.05.
  - Anthropic counts cache reads and writes toward the 100k threshold. Both runtimes already do (`inputTotal()` / `total_in`).
- **`claude-fable-5-2`**: opus tier, quarantined.
  - In $8, out $40. Cache read $0.20 (0.025x). Writes $10 / $16. Fast mode $16 / $80.
- **`claude-mythos-5-2`**: opus tier, quarantined. Same rates as Fable 5.2.
  - The id comes from the model-deprecations page.
  - The model has limited availability.
- **`gpt-6.3-astra`, `gpt-6.2-astra`**: opus tier, quarantined.
  - In $8, out $40, cached $0.40, 30-minute write $10.
  - Above 272k: $16 / $60 / $0.80.
- **`gpt-6.2-sol`, `gpt-6.1-sol`**: opus tier, quarantined.
  - In $2, out $10, cached $0.10, write $2.50.
  - Above 272k: $4 / $15 / $0.20.
- **`gpt-6-sol`**: opus tier, quarantined.
  - In $2, out $10, cached $0.20, write $2.50.
  - Above 272k: $4 / $15 / $0.40.
- **`gpt-6.1-terra`**: sonnet tier, quarantined.
  - In $1, out $5, cached $0.05, write $1.25.
  - Above 272k: $2 / $7.50 / $0.10.
- **`gpt-6-luna`**: haiku tier, quarantined.
  - In $0.10, out $0.50, cached $0.01, write $0.125.
  - Above 272k: $0.20 / $0.75 / $0.02.
- **`gemini-4-carbon`**: opus tier, quarantined. In $4, out $20, cached $0.20.
  - Alias `gemini-4-argon`. Google deprecated Argon and routes its calls to Carbon at Carbon rates.
- **`gemini-4-neon`**: this refresh read sonnet tier, In $3, out $15, cached $0.15. **Superseded on landing:** the catalog keeps the Antigravity block's opus tier and no cache rate (see "Landing on origin/dev").
- **`gemini-4-hydrogen`**: this refresh read haiku tier, In $1.50, out $7.50, cached $0.075. **Superseded on landing:** the catalog keeps the Antigravity block's sonnet tier and no cache rate (see "Landing on origin/dev").
- **`grok-4.7`**: opus tier, quarantined.
  - In $2, out $6, cached $0.50.
  - At 200k prompt tokens and above: $4 / $12 / $1.
- **`mistral-large-4`**: opus tier, quarantined. In $0.70, out $2.10, cached $0.07.
  - Alias `mistral-large-4-0`.

A **tier** is a capability class, not a price. Here is where each tier came from:

- **GPT-6.x** follows the existing 5.6 naming: astra and sol are opus, terra is sonnet, luna is haiku.
- **Gemini 4** follows Google's own wording:
  - Carbon: "Our most capable reasoning model".
  - Neon: "Frontier-level intelligence with fast end-to-end task completion".
  - Hydrogen: "speed and efficiency for everyday coding".
- **Quarantined rows** are priced, so peek and the gateway report real dollars. They cannot become route targets until a reviewed catalog change approves them. This follows the convention `gpt-6-astra` and the 3.8/3.7/4.6 rows already used.

### Row corrected: `gpt-5.6-sol`

- `db7be20` changed this row from $5/$30/$0.50/$6.25 to $4/$20/$0.40/$5, and changed its long tier to $8/$30/$0.80.
- The 2026-09-09 doc cites no source for that edit.
- OpenAI's page, read twice on 2026-12-15, shows **$5/$30/$0.50/$6.25 and above 272k $10/$45/$1**. It carries no price-change notice.
- The $4/$20/$0.40/$5 figures match OpenAI's *Fast tier* row for `gpt-6-sol`, which suggests a transcription slip.
- The row is restored to the published sheet. This reprices historical sol calls to the only rate the vendor has ever published.

### Route targets (`BUNDLED_ROUTE_TARGET` in `cli/src/peek/pricing.js`)

- **anthropic**: `claude-haiku-4-5 / claude-sonnet-5 / claude-opus-5` → **`claude-haiku-5-5 / claude-sonnet-5-5 / claude-opus-5-5`**.
  - Anthropic's overview names these as the current models and recommends Opus 5.5 for most work. None has a retirement date before September 2027.
  - Each is the cheapest Claude in its tier on the rank basket: haiku $3.00 (the 1M-input basket crosses Haiku 5.5's long tier), sonnet $12, opus $24.
  - So no caller naming a current Claude can see a target priced above its own model, which retires the collapse precondition. The one exception is the retired `claude-3-haiku` ($1.50 on the basket). It was already above-target under the old `claude-haiku-4-5` ($6) target, and it receives no new traffic.
  - `router.py`'s `_FALLBACK_MODELS` literals, used only when the pricing import fails, were moved in step. A test pins them equal.
- **openai cheap**: `gpt-5-mini` → **`gpt-5.6-luna`**.
  - OpenAI's deprecations page lists `gpt-5-mini` as shut down on 2026-12-11.
  - The page names `gpt-6.1-terra` as the replacement, but that model is sonnet-tier and quarantined, so it cannot fill the haiku slot.
  - `gpt-5.6-luna` is the newest routing-approved haiku-tier OpenAI model on the pricing page. It has no deprecation listing.
- All other families are unchanged. See the follow-ups below.

### Normalization

- Both `normalizeId()` (JS) and `normalize_id()` / the validator's copy (Python) now strip a Bedrock `global.anthropic.` prefix.
- This covers ids such as `global.anthropic.claude-fable-5-2`, which is Anthropic's published Bedrock id. The old regex accepted only two-letter region prefixes.

## Files

- `cli/src/peek/models.js`: rows, `as_of`, header note, `global.` prefix.
- `cli/src/peek/pricing.js`: route targets.
- `cli/assets/gateway/app/model_prices.json`: regenerated with `node cli/scripts/sync-prices.js`. `--check` passes and reports "cross-runtime parity: 105 ids agree".
- `cli/assets/gateway/app/pricing.py`: `global.` prefix in both normalizers.
- `cli/assets/gateway/app/router.py`: fallback literals.
- `cli/test/catalog.test.js`, `cli/assets/gateway/tests/test_catalog_runtime.py` and `test_router.py`: new tests.
- `gateway/` is a symlink to `cli/assets/gateway`, so `diff -r` is identical by construction.

## Tests

- **Guard test** (`NEWEST_BY_FAMILY`, in both runtimes).
  - It lists every family's newest official ids with their tier, pinned by hand rather than read from the catalog.
  - A list read from the catalog resolves by construction, so it could never catch the gap this refresh fixed.
- **Rate tests.** They check the Claude 5.5 and Fable 5.2 rates, the 100k boundary of Haiku 5.5's long-context tier, the `global.` prefix, and the restored gpt-5.6-sol row.
- **Router tests.**
  - The tier models are the 5.5 family, and the fallback equals them.
  - An auto-escalated request naming `claude-opus-5-5`, `claude-fable-5-2` or `claude-opus-5` is served `claude-opus-5-5` at opus.
  - A trivial request on `claude-sonnet-5-5` downgrades to `claude-haiku-5-5`.

Results and the red-green check are recorded at the end of this file.

## Unverified or not changed (follow-ups)

- **DeepSeek: not changed, catalog now understates.**
  - The page prices every model by time of day. Off-peak is half of peak, and peak is 01:00–04:00 and 06:00–10:00 UTC on weekdays.
  - Current rates:
    - `deepseek-flash` (V4.1): $0.15 / $0.30 in, $0.60 / $1.20 out.
    - `deepseek-v4-pro`: $0.66 / $1.32 in, $1.98 / $3.96 out.
  - `deepseek-v4-flash` is retired. DeepSeek still accepts it and bills it at Flash rates.
  - The schema has no time-of-day field. Picking either rate would be wrong for part of every day, so the rows were left at their 2026-09-09 values.
  - Needs a schema decision.
- **`gemini-3.6-flash`.** The page now shows $0.75 / $3.75 / $0.075 "through December 31, 2026", then $1.50 / $7.50 / $0.15.
  - No start date is given. A `window` with only `until` would reprice all earlier history, so the row is unchanged.
  - Calls made today are overstated by 2x until 2027-01-01, when the catalog becomes correct again.
- **Gemini 4 cache writes** cost 1.25x input from 2027-01-12. A per-model dated cache-write change has no schema field, so it is not encoded.
- **The Gemini 2.5 Pro / 2.5 Flash base models** have no pricing section on the page any more; both are deprecated and rerouted by Google. Their rows are kept for historical pricing.
- **`grok-build-0.1`**, the xAI cheap target, is not listed on xAI's models page, and no deprecation page was found. It stays the target because xAI publishes no other haiku-tier model, and the validator forbids an upward substitute.
- **Mistral targets.** `mistral-medium-3.5` (mid) and `mistral-large-3` (top) are deprecated, with retirement on 2027-04-30. They stay the targets until `mistral-large-4` is reviewed for routing.
  - The floating `mistral-large` API alias is deliberately not mapped.
  - No Mistral Medium successor was found.
- **OpenAI deprecations.** `gpt-5`, `gpt-5-nano`, `gpt-5-pro`, `o3` and `o3-pro` shut down on 2026-12-11. `gpt-5.1` and `gpt-5.4-nano` shut down on 2027-04-01.
  - Their rows are kept for historical pricing. None is a route target.
- **Fable 5.1 / Mythos 5.1 quarantine** is unchanged. Releasing them, or Fable 5.2, as targets is a separate reviewed change.
- **GPT-6.x promotion** is a separate reviewed change, as is OpenAI's 12-hour cache write. The schema has a field for Anthropic's 1-hour write only.
- **The Gemini pricing fetch was partly truncated on the first pass.** The rows used here (Gemini 4, 3.6, 3.1 Pro, the flash-lite models) were re-read verbatim in offset chunks.

## Results (2026-12-15)

All runs went through `heavy-run` on fmp-2022-1 with explicit test paths. Records are under `/Volumes/Harness-Cache/harness/heavy-run/runs/`.

- **Baseline at `db7be20`** (detached worktree, no change):
  - JS: 446/446 passed (`20261215T144655-73156`).
  - Python: 461 passed (`20261215T155536-60211`).
- **The first branch run had 17 JS failures and 3 Python failures. None of them occurs at the baseline, so this change introduced all of them.**
  - Each one was a pinned figure or fixture date that the new rows legitimately change. Examples: the opus representative's list price ($30 to $24), same-tier substitution savings, and fixture `as_of` dates that are now older than the bundled catalog.
  - Each figure was re-derived from catalog arithmetic (`8e7d49d`, `550a325`). No assertion was loosened.
- **Branch, JS** (catalog, peek, peek_reconciliation, policy_parity tests): 449/449 passed. `sync-prices.js --check` reported "price tables are in sync" and `check-policy-parity` reported "routing policy is in sync" (`20261215T151030-97661`).
- **Branch, Python at `550a325`** (nine gateway test files: catalog_runtime, router, app, forward_usage, metrics, reporting, store_parity, export_fmt, auth): 468 passed (`20261215T161849-98422`).
- **Red-green check.** The `claude-sonnet-5-5` row was removed from both `models.js` and `model_prices.json`, as an uncommitted change in the worktree.
  - Both guards then failed:
    - JS: `claude-sonnet-5-5 must resolve (newest anthropic model is unpriceable)`.
    - Python: `FAILED test_every_family_newest_official_id_resolves_with_its_tier`, `claude-sonnet-5-5 (newest anthropic) is unpriceable`.
    - Record: `20261215T180527-76399`.
  - After `git checkout --` restored the two files, both rows were back (1 JS / 1 JSON) and the worktree was clean.
- **Not run:** the full suites (excluded by policy), Cypress, and any live gateway traffic.

## Landing on origin/dev (2026-12-21)

This branch (7 commits, never pushed) was 61 commits behind `origin/dev` when it landed. The merge
was done in a separate worktree, `wt/land-catalog-refresh`, so the refresh's own worktree was not touched.

What the merge changed beyond a textual merge, and why:

- **Duplicate Gemini 4 ids.** Both sides added `gemini-4-carbon`, `-neon` and `-hydrogen`, with different
  tiers (this refresh: neon sonnet, hydrogen haiku, with cache rates, read from Google's page; `origin/dev`:
  neon opus, hydrogen sonnet, no cache rate, from the owner's Antigravity spec, tiers pinned by
  `test_router_gemini_parity.py`). Git merged both cleanly, leaving three ids defined twice, which priced them
  twice and read 103 / 89 / $2161.30 in the same-tier pins. The `origin/dev` entries were kept because they were
  already landed and tested. **Decided (owner, 2026-12-21): keep `origin/dev`'s tiers** (carbon opus, neon opus, hydrogen sonnet,
  no cache rates). The refresh's sonnet / haiku readings are superseded. Tiers decide what these models are
  capped to and which callers they substitute for, so reopening this means re-pinning the same-tier totals.
- **Pinned totals** in `policy_parity.test.js` re-derived on the merged tree: 94 / 78 / $2072.30
  (`origin/dev` alone: 76 / 60 / $2041.50), reconciled pair by pair in the test's comment.
- **`test_codex_routing.py`** asserted that an OpenAI caller on `gpt-5-mini` is served `gpt-5-mini`, true only while
  that was the cheap target. `gpt-5-mini` shut down on 2026-12-11 and the target is now `gpt-5.6-luna`.
- **`router.py` carries a fallback-model constant change** (`_FALLBACK_MODELS` to the 5.5 ids). It is not
  `decide` logic, but `decide` reads it; the decide-path owner (alignment board rule 1) should see it.
