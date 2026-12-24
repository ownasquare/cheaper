# Code-text layers show their avoided dollars, labelled as an estimate

2026-12-24. Spec: section 7 of the six-layer spec (tokens and dollars avoided in the peek tagline and the dashboard).

## What was wrong

The code-text layers record the basis `chars_over_3.5_no_tokenizer` (`code_layer.BASIS`). `LAYER_BASES`
(`cli/src/peek/tagline.js`) and `LS_BASES` (`cli/assets/gateway/app/dashboard.html`) did not name it, so both
surfaces showed the tokens with "basis not stated" and withheld the dollars.

## Price class

`Metrics.record_layer_event` defaults to `cache_read`, but these rows do not use the default. The only writer of this
basis that I found is `_Sink.flush_code` in `more_layers.py`, which passes `token_class="in_tok"`: the fresh input
rate. It books the catalog's code layers and the adopted text layers in `layer_catalog.BOOKED_NAMES` (including
`set_norm`, which defines the same string). Hence the label **characters/3.5 estimate, fresh input rate**.

## What changed

- One row in each of the two tables, the same label, `estimate: true`.
- One sentence in the dashboard's layer info popover: what the estimate is, and that it reads high.
- No change to pricing, the ledger or any layer.

Unchanged: an unknown basis, a mixed basis, an unpriced event or a layer that also spent tokens shows no dollars.

## Limit: the figure is likely high

The rows value removed text at the fresh input rate. Text that stays in a conversation is mostly read from the
provider's prompt cache on later calls, at a lower rate (measured share of input tokens read from cache on this
maintainer's store: 98.2%, `2026-12-21-step-one-traffic-measurement.md`). The label says which rate was used; whether
`flush_code` should use the cache-read rate is a pricing decision for the gateway's owner and is not made here.

## Affected

`layerSavingsFrom` / `layerSentence` (closing tagline) and `lsNormalize` / `lsHtml` (dashboard panel).

## Tests

- `cli/test/layer_display_bases.test.js`: four added tests (the scanned basis has a row; tagline dollars and label;
  dashboard dollars and label; no dollars when spent, unpriced, mixed or unknown). The existing test still pins the two
  tables as equal.
- `cli/assets/gateway/tests/test_code_layer_estimate_rate.py`: drives `flush_code` into a real ledger and checks the
  dollars are the fresh input rate, not the cache-read rate.

Status: written, **not run** (owner rule: tests run after landing, and pushing is frozen for a history rewrite). The
commit's pre-commit hook runs `cli/test/tagline.test.js`, which does not cover the new assertions. The table's key
and source-scan patterns now allow a `.`, which this basis contains.

The attribution tab has its own basis catalog (`attribution_chats.BASES`), used there for label text only
(`attrBasisText`). It has no row for this basis, so it shows the raw name; not changed.

Red control, not yet run: without the two table rows, three of the new JavaScript tests should fail (the row exists,
tagline dollars, dashboard dollars). The no-dollars test and the Python test pass either way; the Python test's red
control is changing `in_tok` to `cache_read` in `flush_code`.

## First run after landing

At `5ab39dbc` three tests in `cli/test/attribution_dashboard_markup.test.js` failed: its snapshot
(`fixtures/attribution-flag-off.snapshot.json`) pins the layer panel's markup, including the info popover that gained a
sentence here. With the sentence removed the file passed 7 of 7, so the sentence was the cause. The snapshot now holds
that sentence in `ls` and `lsOpen`, and nothing else in it changed.
