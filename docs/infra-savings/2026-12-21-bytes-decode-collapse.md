# bytes_decode_collapse: Three or more identical `<bytes literal>.decode(<utf-8|ascii|latin-1>)` calls in a block that decode cleanly are each replaced by the str literal

Written 2026-12-21 by the batch-4 strings thread against `origin/dev`. Spec: bytes set, section 1 (owner's "Cheaper 3" paste). Module:
`cli/assets/gateway/app/bytes_decode_collapse.py` (thin module over `str_fold.py` and `code_layer.py`). Row: `app/rows_b4_strings.py`. Tests:
`cli/assets/gateway/tests/test_b4_strings.py`. Family doc: `2026-12-21-batch4-strings-build.md`.

## What it does

Three or more identical `<bytes literal>.decode(<utf-8|ascii|latin-1>)` calls in a block that decode cleanly are each replaced by the str literal.

## Guardrails, as built

- Fewer than three links, calls or statements are skipped (`short_chain` / `short_run`).
- A real `#` comment in the edited region (found with `tokenize`), an f-string and a block over 60 000 characters are skipped.
- Text outside a python-tagged fence, tool results and assistant turns are never read; the `x-cheaper-literal` header skips a request.
- A call that would raise (an empty separator, a missing index, bytes that do not decode) is left alone, since replacing it would hide the exception. An integer value that is negative, or that is the receiver of an attribute (`3 .bit_length()`), is parenthesised. Calls inside an f-string are skipped. The edited block is re-parsed and its whole tree compared with the original tree where each call is swapped for its literal (`verify_failed` otherwise).

## Kill switch and toggles

`CHEAPER_LAYER_BYTES_DECODE_COLLAPSE` is `off` (default), `shadow` or `on`; `CHEAPER_LAYERS_DISABLE=1` forces every layer off and the
request header `x-cheaper-layers-off: all|bytes_decode_collapse` turns it off for one request. The Features tab, `GET/PUT /api/v1/features`, the
desktop Features panel and the web admin page list it from one catalog row (`rows_b4_strings.py`). Shadow records what `on`
would have saved and changes nothing.

## Honest numbers

No tokenizer in the gateway: the saving is `chars / 3.5`, the event names its basis (`chars_over_3.5_no_tokenizer`), it is an
estimate booked as `tokens avoided`, a separate category from routing savings. No prompt text is recorded, only counts and
sizes. The ceiling on real traffic has not been measured: the construct is rare in real code, so the layer ships default-off
and shadow-first. Measure-only parts are stated above and never change a request.

## Tests

`test_b4_strings.py`: an oracle executes the original and the rewrite and compares value, type and `repr`; the short or guarded
case is untouched; shadow, on and off through `pre_forward`; text outside a python fence is untouched. Also `test_a_decode_with_an_unlisted_encoding_is_left_alone`.
Written, not yet run: the owner ordered every layer implemented before any test run.

## What else it touches

`layer_catalog.py` loads `rows_b4_strings.py`; `features.py` and `layer_kit.LAYERS` are generated from the catalog; one generic
stage in `more_layers.apply_more` runs it. Nothing in routing, fingerprints or effort selection (board hard rule 1).
