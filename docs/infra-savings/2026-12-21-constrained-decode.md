# `constrain`: the shadow grammar-completion detector (layer 2)

Date: 2026-12-21. Module `cli/assets/gateway/app/constrained_decode.py`, tests
`cli/assets/gateway/tests/test_constrained_decode.py`. Why it is a detector and not a decoder, and why it
was built although the measured ceiling is tiny, is in `2026-12-21-constrain-step-zero.md`: a proxy sees
streamed text and no logits; the provider already constrains decoding for callers who ask; and on the
owner's own traffic the text after the last grammar-valid token was about 0.0065 % of output tokens. The
owner chose to build the detector anyway (2026-12-21, "Build shadow detector"), to measure gateway-served
traffic, which that offline replay could not.

Labels: **observed** = read or run in this lane. **inferred** = follows from observed facts, no control run.
**unverified** = not checked. No model call was made.

## 0. Status

| Piece | State |
|---|---|
| `constrained_decode.py` | built; pure, incremental, injectable, **shadow only** (no `on`), never raises |
| `test_constrained_decode.py` | 48 tests, hand-computed expectations |
| Mutation check | see section 8 |
| A caller in the gateway | **wired (2026-12-21)**: `constrained_decode.plan` is called once in `messages()` and its observer rides the stream sniffer (section 6) |
| `layer_kit.LAYERS` entry and `Feature` row | `layer_catalog.SEAM_ROWS` (id `constrain`, `wired=True`, states `off` and `shadow`); the `HELD_ROWS` entry is gone |
| Real traffic | **none measured**: no gateway-served text exists to shadow |

## 1. What it watches

Only a request that **declares** a grammar. `task_class.py` has no class with a grammar, so nothing is
inferred from a prompt or a task class.

| Declaration | Grammar |
|---|---|
| header `x-cheaper-grammar: json`, or `output_config.format.type == "json_schema"` | `json`: the first JSON object with a key, or array of two or more, found while it streams |
| header `x-cheaper-grammar: label:a\|b\|c` (at most 16 words of at most 32 characters) | `label`: the whole reply is one of the words, case-insensitive, confirmed by the character after it |
| anything else (an unknown name, a label grammar with no usable word) | `Unconstrained`: observes nothing; counted as `constrain.unknown_grammar` |

Off unless `CHEAPER_LAYER_CONSTRAIN` is `shadow`. A configured `on` is treated as `shadow` and counted
(`constrain.on_clamped_to_shadow`), because nothing here can act. `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-layers-off` header (`all` or `constrain`) win. The header is read from the ORIGINAL request
headers, since `_fwd_headers` strips every `x-cheaper-*` before the upstream call.

It watches **streamed** Anthropic answers only. A buffered answer is counted (`constrain.not_streaming`)
and never read. A `tool_use` block anywhere in the answer stands the observer down (`skipped: tool_use`),
the same rule the terminate sentinel uses, because a cut inside a tool call would corrupt an agent step.

## 2. What it records

The observer buffers text only until the first value closes (or 64k characters), then keeps counts. Per
stream, `result()` returns:

| Field | Meaning |
|---|---|
| `status` | `would_fire`: a value closed live and non-blank text followed it. `no_fire`: nothing followed, no value, or the value was found only after the stream ended. `incomplete`: the stream did not end. `skipped`: a `tool_use` block, an answer over 64k with no value yet, or a fault |
| `reason` | `value_closed_then_text`, `value_closed_then_end`, `no_value`, `final_scan_only`, `stream_not_finished`, `tool_use`, `too_long`, `error` |
| `via` | `live` (the scanner saw it close in-stream) or `final_scan` (found only once the stream was over: a cut could not have happened, so it is never a saving) |
| `chars_total`, `pre_chars`, `value_chars`, `chars_after` | counts of characters; `chars_after` is non-blank characters after the value |
| `tokens_after_est` | `chars_after // 4`, an estimate (the sentinel's own figure) |
| `output_tokens` | the provider-reported count, or null |
| `feeds`, `feed_ms_total`, `feed_ms_max` | the observer's own cost, from the `layer_kit` timer |

One `layer_events` row per watched stream, `layer = "constrain"`, `basis = "shadow_estimate"`,
**`tokens_avoided = 0` on purpose** (in shadow nothing was avoided; so no saving query and no dollar figure
can pick it up). The would-be figures are in `detail`. The field names match the terminate sentinel's, so
`Metrics.layer_shadow_summary("constrain")` reads these rows with no change to `metrics.py`; a test runs a real
`Metrics` over five streams and checks every total. Counters (`constrain.seen`, `.declared.header`,
`.declared.output_config`, `.no_grammar`, `.unknown_grammar`, `.not_streaming`, `.would_fire`, `.no_fire`,
`.skipped`, `.incomplete`, `.record_error`, `.error`) share `layers.COUNTERS`, which `GET /api/v1/layers` shows.

## 3. How to read it, and what would justify an `on` mode

`share_of_analysed_output` from `layer_shadow_summary("constrain")` is `tokens_after_est` over the provider's
`output_tokens` for the analysed streams. Its numerator is a text estimate and its denominator includes
thinking, so it errs low. Multiply it by the declared-grammar calls' share of output spend, and by output's
share of spend (9.8 % on the owner's ledger). My bar for building a stream-cancel (not the owner's): the
product at or above **1 % of total spend**, over at least 1,000 analysed streams. On the owner's traffic that
product was about 0.0006 %. Nothing in the gateway can act on this number yet.

## 4. The accounting

- **Tokens and dollars are separate.** `tokens_after_est` and `would_avoid_usd_est` are separate fields of
  `detail`; neither is added to routing savings or to any layer saving.
- **Dollars use the OUTPUT rate.** `would_avoid_usd_est` is `pricing.cost_of_model(model, out_tok=...)`, or
  null when the model is not priced (unknown stays unknown). `record_layer_event` values a saving with
  `cache_read` or `in_tok` only, so a future mode that PERSISTS an output-token saving would be valued at
  an input rate, too low. It needs an output class in `metrics.py`: an owner decision, not made here.
- **Net of cache effects.** Closing a stream adds no cache write or miss (inferred: the prompt cache is
  written when the request is processed). The estimate is therefore gross and says so in `est_basis`.
  Whether a closed connection stops the provider billing generation is **unverified**.

## 5. Privacy, faults and latency

- **No text is stored.** Rows and counters hold counts, offsets and the grammar name (not a label word).
  A test streams a sentinel string through both grammars and asserts it is in no row and no counter.
- **Never raises, fails closed.** Every public entry point is guarded. A fault (a grammar that throws, a
  failing recorder, a malformed body) leaves the stream alone and is counted (`constrain.error`,
  `.record_error`) or shown as `skipped: error`. The fallback for an unknown grammar is `Unconstrained`.
- **Bounded work.** At most 8 candidate start positions; an answer over 64k characters with no value yet is
  skipped and its buffer dropped; after a value closes only a counter runs.
- **Latency (observed, this Mac, worst of 5 runs; the budget is 200 ms p95):**

| Shape | Feeds | p95 per feed | Max per feed | Total |
|---|---|---|---|---|
| a value, then a 60k-character tail, 80-character chunks | 751 | 0.003 ms | 0.031 ms | 2.1 ms |
| 8 junk candidates of 7k each, 500-character chunks | 113 | 0.040 ms | 0.056 ms | 0.9 ms |
| 30,000 unclosed `[`, 1000-character chunks | 30 | 0.263 ms | 0.308 ms | 6.0 ms |
| 5,000 characters of prose, one at a time | 5,000 | 0.001 ms | 0.038 ms | 6.2 ms |
| 60k inside an unclosed string, 4096-character chunks | 15 | 0.070 ms | 0.100 ms | 0.6 ms |

  The worst p95 is about 760 times under the budget. A test asserts p95, max and total each stay under
  `LATENCY_BUDGET_MS` on these shapes. Timing on a loaded CI machine was not measured.

## 6. The seam (applied 2026-12-21)

The held patch is now on `dev`, ported onto the catalog architecture. The generic request stage cannot host this layer
(it watches the RESPONSE stream and has no `pre_forward`), so it is a catalog **seam row** and one small `app.py` seam, never
the router `decide` path, `router.py` or `fingerprints_*.py`:

1. `layer_catalog.SEAM_ROWS` holds the row (`constrain`, module `constrained_decode`, group Observation, states `off` and
   `shadow`); `layer_kit.LAYERS` and `features.FEATURES` are built from it, so the Features tab, the desktop panel and the web
   admin list it as wired. `constrained_decode` left `HELD_ROWS`. It is not in `RUN_NAMES`: the stage never calls it.
2. `app.py` `messages()`: `constrained_decode.plan(body, request.headers, stream=..., ...)` returns `(observer, on_complete)`,
   `_forward(..., observer=)` hands the observer to `_SseUsageSniffer(constrain=)`, which feeds it the same text deltas it feeds
   the sentinel; `usage["constrain_shadow"]` is stored at the end of the stream and `_record` calls the completion hook.
   Every call into the layer is isolated (`_SseUsageSniffer._watch`, a `try` around `plan`, the result read and the hook), so a
   fault in it cannot reach the relayed bytes, the usage parse or the routing row.
3. Off (the default), non-streaming, or no declared grammar: `plan` returns `(None, _noop)`, nothing is read, counted or
   written, and the request and the relayed stream are byte-identical to the layer-free gateway.
4. Tests: `test_constrain_route.py` (17: the real route and sniffer, including an observer that raises while reading, in
   `result`, a raising `plan` and a raising hook) and the registered-and-mode-agrees test in `test_constrained_decode.py`.

## 7. Overlaps (observed on `origin/dev` and in the sibling worktrees, 2026-12-21)

| Layer | Boundary |
|---|---|
| `terminate_shadow` (shipped) | Independent and side by side: both read the same `text_delta`s, both write a shadow row with `tokens_avoided = 0`. The sentinel measures the tail after a closing fence for prose answers; this one measures the tail after a declared grammar's value. Neither depends on the other |
| `structured_output` (sibling, not landed) | It owns the request side and the `stop_sequences` field. This layer never reads or sets `stop_sequences`, so there is no collision; a stream that ends on a stop sequence still ends with `message_stop` (inferred, not tested) |
| `short_answer` (batch C layer 5), `stop_opt` | Specs only. Their local-constraint premise fails as step zero says; if either wants to know how much text follows a short answer, this observer's rows answer it |
| `cheap_validate` (layer 3 of this set) | It would cancel; this layer cannot. The cancel seam is the same handler code |

<!--END-3-->
