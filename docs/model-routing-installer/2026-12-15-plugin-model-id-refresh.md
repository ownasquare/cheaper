# Plugin model-id refresh (2026-12-15)

## What changed and why

The shipped Claude plugin priced `claude-haiku-4-5` / `claude-sonnet-4-5` / `claude-opus-4-6`
while the live catalog's Anthropic representatives (`cli/assets/gateway/app/model_prices.json`
`representative.anthropic`) are `claude-haiku-4-5` / `claude-sonnet-5` / `claude-opus-5`.
Sonnet was therefore priced at the retired $3/$15 instead of $2/$10.

Files:

- `cli/assets/plugin/skills/adaptive-model-router/SKILL.md`: rate table now haiku 1/5,
  sonnet-5 2/10, opus-5 5/25; example savings line names the current representatives; the
  worked ladder re-derived (Sonnet rung $0.0150, total $0.2570, 6.85x vs direct); the
  Opus->Sonnet break-even churn is 20,167 tokens (was 34,000).
- `references/complexity-rubric.md`: the agreement table rows are labelled by tier
  (Haiku/Sonnet/Opus-tier caller) instead of by id, so they cannot go stale.
  **Inferred, not re-measured:** the 31%/56%/94% figures were measured with the old ids; the
  tier ceiling is the mechanism, but they were not re-run.
- `.claude-plugin/plugin.json` + `content-manifest.json`: 0.3.0 -> 0.3.1, old pair moved into
  `published`, per the repo's plugin versioning convention.
- `cli/test/plugin_model_ids.test.js` (new): fails when the plugin tree or root README names a
  Claude id that is not a current catalog representative, when the SKILL.md rate rows differ
  from the catalog, or when the example savings line names other models. Has a built-in
  red/green control.
- `cli/test/inject_tagline.test.js` (outside the stated ownership, edited out of necessity):
  its figure test hardcoded the old ids; it now reads tier->id from the catalog
  `representative` map. May conflict with catalog-refresh if that session touches the same lines.

README.md contained no model ids, so it is unchanged. Not touched: catalog/pricing/router files,
`cli/src/peek/adapters.js`, `CHANGELOG.md`. `cli/src/freshness.js` has a comment naming
`claude-sonnet-4-5` (not ours).

## Validation

Observed, via heavy-run `--remote-only` on fmp-2022-1, `node --test
cli/test/plugin_model_ids.test.js cli/test/inject_tagline.test.js` at the final tree:
35 tests, 35 pass, 0 fail (includes the content-manifest test, sha `d22a9b1c...`, 11 files).

Red-green-red on the real file: replacing `claude-sonnet-5` with `claude-sonnet-4-5` in
SKILL.md made `plugin_model_ids.test.js` fail 2 of 5 (the representative-id test and the
price-table test); restored, the suite is green again.

Not verified: the rubric's 31%/56%/94% agreement figures were measured with the old ids
and were not re-measured. origin/dev representatives (haiku-4-5 / sonnet-5 / opus-5) were
re-read after a final `git fetch`; if catalog-refresh changes them later, the test goes red
and the table needs updating.

## Follow-ups

- If catalog-refresh changes `representative`, the new test fails until SKILL.md, the example
  line and the rate rows are updated; derived dollar/break-even figures are checked by
  `inject_tagline.test.js`.
- Re-measure the rubric agreement table with current ids.
