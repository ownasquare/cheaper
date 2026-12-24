# schema_delta: a list of similar JSON objects states its keys once

Layer id `schema_delta`, kind `code` (a pure text rewrite run by the generic stage), group Tools. Module
`cli/assets/gateway/app/schema_delta.py`, tests `cli/assets/gateway/tests/test_schema_delta.py`, spec section 6 of
`2026-12-21-dead-branch-set-spec.md`. Default off. Status: **wired and live behind its switch, `on` rewrites the user text
scope, everything beyond that is shadow measurement only.** No measured saving on real traffic yet.

## What the spec asked for, and what ships

The spec: on later turns send only a schema delta plus "a short reference to the prior schema", with the full schema kept in
a local cache, and skip it when more than 30 percent of keys changed. A reference is only worth sending if the model can
follow it. The model sees nothing the request does not carry, and the gateway cannot answer a question the model asks, so a
pointer to a schema held only in the gateway is a pointer to nothing. That half is therefore **not built as a rewrite**.

What ships rewrites inside ONE text block, which needs no reference:

* A JSON array of three or more objects that mostly share the first row's keys becomes
  `{"columns": [k1, k2, ...], "rows": [[v1, v2, ...], ...]}`. The key list is stated once; each later row sends values only.
* A row whose keys differ from the first row's (other keys, or the same keys in another order) stays a whole object inside
  `rows`, verbatim. A consumer tells the two apart by type: a list is a values row, an object is a full row.
* If more than 30 percent of the rows differ from the first row, the array is left alone (the spec's 30 percent rule, applied
  to rows instead of keys, because a row is what a table row compares against).
* Tables are found in the whole block when the block is JSON, or inside ```` ```json ```` fences of a prose block, at any
  depth up to four containers below the root. A table inside a table cell is not rewritten again: the cell is copied as it is.

## Lossless by construction, then proved

Every cell of a rewritten row is a byte-slice of the original text. Values are never decoded and re-emitted, so numbers
(`1e5`, `-0.0`, `12345678901234567890123`), escapes, unicode, braces inside strings and whitespace inside values come out
exactly as they went in. The only bytes not copied are the key texts of the later rows, the colons, and the whitespace
between tokens. (A later row that spells a key with a different escape, for example `"a"` against `"\u0061"`, is accepted
as the same key and its spelling is replaced by the first row's.)

Then a **mandatory round-trip proof** runs on every rewritten array: the rewrite is parsed, expanded back into objects
(`columns` zipped with each list row, an object row kept) and compared with the original array parsed. The comparison is on a
type-strict canonical text, so `1`, `1.0` and `true` do not compare equal. One failed proof leaves the whole block unchanged
(`skipped: proof_failed`). After the splice the whole block must still parse as JSON and must be shorter.

A block is left unchanged, never partly rewritten, when any of these holds: invalid JSON (including a truncated block);
duplicate keys in any object (json would keep the last one, which is a value change); NaN or Infinity (not JSON); an object
anywhere in it that already has both the keys `columns` and `rows` (the result would be ambiguous, and it also makes the layer
idempotent); the block is under 1,200 characters; or over 200,000 characters. `rewrite_text` never raises: any other fault is
`skipped: error` and the caller's text is returned.

## The saving per table, counted on a worked example

Twenty user rows, six keys (`id`, `name`, `email`, `status`, `created_at`, `plan`), compact JSON, produced and measured with
this module:

* Original 2,495 characters, rewritten 1,585: 910 characters removed.
* The layer's estimate is the key text only. The key sources, quotes included, are 4 + 6 + 7 + 8 + 12 + 6 = 43 characters,
  plus 6 colons = 49 per row; times 20 rows = 980; minus the one header (`"id","name",...` = 43 + 5 commas = 48 characters)
  and the wrapper `{"columns":[],"rows":[]}` (24 characters) = **908 characters**, divided by 4 = **227 estimated tokens**.
  The 2 characters of difference to the 910 actually removed are the original array's own `[` and `]`, which the wrapper
  replaces; the estimate does not claim them, so it under-claims by design.
* The same data pretty-printed with `indent=2` goes from 3,336 to 1,585 characters (1,751 removed) with the same 908 estimated
  key characters: the estimate does not claim the whitespace.

Rule of thumb that follows from the arithmetic: the saving is about `(rows - 1) * key_chars_per_row`. A three-row table with six
40-character keys (the unit-test fixture) removes `3*6*43 - 257 - 24 = 493` characters; the same three rows with short keys
(`id`, `name`) remove nothing worth the wrapper and are left alone by the 400-character floor below.

The estimate uses 4 characters per token on purpose (the other code layers use 3.5): there is no tokenizer in the gateway, and
this figure is booked as an avoided-token estimate, so it errs low. It is recorded with basis `key_chars_removed_div_4`, never
as an observed value.

## Thresholds and where they come from

| constant | value | source |
| --- | --- | --- |
| rows in a table | 3 or more | a two-row table saves one row of keys and the wrapper costs most of it |
| columns | 2 or more | one column is a list of values; the layer would add a wrapper for nothing |
| conforming rows | at least 70 percent | spec: skip when more than 30 percent changed. Integer test `conforming*10 >= 7*total` so 7 of 10 is in and 6 of 10 is out, with no float edge |
| net key characters saved | 400 or more per table | the layer's own constant (`MIN_SAVED_KEY_CHARS`): about 100 tokens net of header and wrapper, so a table that saves less is not worth the changed shape; a judgment, not a measurement |
| block size | 1,200 to 200,000 characters | below, a block cannot hold a table worth the wrapper; above, a deterministic size cap (never a time cap) |
| depth | 4 containers | bounds the walk |
| per-request cap | 2,000,000 examined characters, in document order | a size bound; later blocks are skipped, earlier ones never change |

The first row names the columns. If the first row is the odd one, fewer than 70 percent of the rows match it and the array is left
alone. The layer never searches for a better first row: a choice that looked at the whole array could change when rows are
appended on a later turn, and that would flip an old block between two calls.

## Scope

`CHEAPER_SCHEMA_DELTA_SCOPE`: `text` (default), `tool_result`, or `both`; any other value is `text`.

* `text`: the `system` prompt and the text blocks of USER messages. The model mostly paraphrases user text, it rarely copies it
  back verbatim.
* `tool_result`: the content of `tool_result` blocks (a string, or the text blocks of a list). The model often quotes tool
  output back, so a values-only row is more likely to be copied than a keyed one. That is why it is not the default.
* Assistant text and thinking blocks are never read for rewriting.

## What is shadow-only

In `shadow` mode the layer evaluates **both** scopes and reports them apart in the event (`detail.text`, `detail.tool_result`:
blocks, tables, rows, key characters, characters removed, estimated tokens, skip reasons), whichever scope `on` would use. It
also reports two things it never rewrites:

* **The cross-block repeat.** A later block whose table has the same header as a table in an earlier block of the same request
  (`detail.cross_block_repeats`, and the header characters a values-only second table would save, `detail.cross_block_key_chars`).
  It is only counted: a values-only second table makes the model line positions up with keys that sit thousands of tokens
  earlier, and a back-reference the model cannot resolve is a loss. The spec's "short reference to the prior schema" is the
  same idea and is not built for the same reason.
* **A quote-back probe.** Up to 16 short `"key":value` fragments from the first rows of the tables found (whitespace removed) are
  looked up in the last 200,000 characters of the assistant's own text in the same request (`detail.quote_probes`,
  `detail.quote_hits`). It measures how often the model writes keyed objects back, which is the first risk below. Fragments are
  kept in memory for the length of the call; no prompt text is stored or recorded.

`on` evaluates only the chosen scope and runs neither of the two.

## Prefix stability (what can lose money)

The client re-sends its original history every turn, and the provider caches on the exact bytes of that prefix. The rewrite of a
block is a pure function of that block's own text and the constants of the module: no turn number, no position, no clock, no
size budget that depends on a later block, no state. Turn N+1 therefore reproduces turn N's rewritten bytes for every block that
was already there, and a cached prefix is not moved. The memo (a hash of the block, bounded to 512 entries and 4,000,000
characters) only saves CPU; a test clears it and shows the output does not change. The per-request cap counts blocks in document
order, so a block's decision depends only on the blocks before it, which are the same on the next turn.

One-time costs: switching the layer on or off mid-session, changing the scope, or changing a constant is one cache miss from the
first rewritten block onward. Nothing in the layer depends on the task class or on which message is newest, because either would
flip an older block between two calls.

## Risks

1. **A model reading values-only rows.** The `columns` header is stated once and the model must align each value with its key
   by position. For short tables this is easy and strong models do it reliably, but it is not free: a model asked to quote a
   row back may emit positional lists, or mis-assign a column on a wide table. The 70 percent rule, the 400-character floor and
   the default `text` scope (not tool output the model copies) are the mitigations, and the shadow quote-back probe is how to
   measure it before turning `tool_result` on. No quality measurement exists yet: this is `unverified`.
2. **A caller that parses the request text.** A client that re-reads its own request text expecting the original array is not
   affected (the client keeps its own history); only the model sees the rewritten form.
3. **A shape change inside a rewritten block.** The columns of a later row that spells a key differently are normalized to the
   first row's spelling (see above). Values are never changed.
4. **Prompts that discuss the format.** A block that already contains a `columns` and a `rows` key is left alone, so a prompt
   about this very layout is never rewritten.

## Kill switches

* `CHEAPER_LAYER_SCHEMA_DELTA` = `off` (default) | `shadow` | `on`.
* `CHEAPER_LAYERS_DISABLE=1` forces every layer off.
* Per request: header `x-cheaper-layers-off: schema_delta` (or `all`), and `x-cheaper-literal` (any value), which stands the layer
  down for that request and records `skip:literal`.
* The Features tab / `GET|PUT /api/v1/features` row for `schema_delta` (the catalog row replaced its former "Not wired yet" held
  row).

## How it is wired

One catalog row in `layer_catalog.py` (`kind: "code"`, so it is in `CODE_NAMES` and `RUN_NAMES`), and its `HELD_ROWS` entry is
removed. `more_layers.apply_more` calls the module's `pre_forward(body, provider=, headers=, session=, sink=, env=, model=)`
in `RUN_NAMES` order. The apply event carries `est_tokens_avoided` and `est_basis`, and `more_layers._Sink` books it as a
`layer_events` row only after the provider call succeeded (`flush_code`), exactly like the other code layers. A shadow would-save
is never booked. No edit to `app.py`, `router.py`, `fingerprints_*.py`, `layer_kit.py` or `features.py`.

## Tests

`tests/test_schema_delta.py` (41 cases): known answers derived by hand (3-row, 10-row pretty-printed, mixed key order, rows with
other keys, 30 percent boundary at 3 and 4 of 10, nested table, braces/escapes/unicode, numbers); blocks that must stay unchanged
(duplicate key, NaN, Infinity, truncated JSON, empty, one element, two rows, array of arrays, one column, short block,
`columns`+`rows` already present, oversize, prose); a 500-document seeded property test that every rewrite expands to exactly the
original (and that both outcomes occur, 150 or more rewritten); off/shadow/on, scope, kill switches, literal header, memo and
next-turn reproduction, garbage input, a latency bound under `LATENCY_BUDGET_MS` on 190,000 characters; two negative controls
(a table builder that drops a row is stopped only by the proof, and ships a corrupt rewrite once the proof is stubbed out; the
70 percent rule is what keeps a ragged array whole); and the generic stage plus the catalog row.

Mutations run by hand against the module and caught by name: loosening the 70 percent rule (2 tests), dropping the
`columns`/`rows` guard (1), proof always true (2), duplicate-key rejection off (1), the block-size floor off (1), NaN accepted (2).

## Honest status

Built and unit-tested; not measured on real traffic, not quality-tested against a model. The rewrite is lossless (proved per
array) but "lossless" is a statement about the text, not about how a model reads it. Everything past the single-block table
(the cross-block repeat, any reference to a prior schema) is measure-only and will stay so until a back-reference the model can
resolve exists.
