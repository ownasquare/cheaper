# freq_reorder: system segments most often referenced for the task class come first

Written 2026-12-21. Kind `advise`, group `Context`, spec "rstrip 5, phase two" (owner layer specs digest, section D).
Engine, block splitting, reference detector, keep-set, history provider and events:
`cli/assets/gateway/app/context_advice.py` (see `2026-12-21-context-advice-engine.md`). Module:
`cli/assets/gateway/app/freq_reorder.py`. Tests: `cli/assets/gateway/tests/test_context_advice_layers.py` and
`cli/assets/gateway/tests/test_freq_reorder_spec.py`. Audit against the spec: "Spec conformance (2026-12-24)" below.

## What it does

Records how many system-prompt segments would change slot if those most often referenced for the task class came first.

It is ADVISORY. `pre_forward` always returns the caller's own body object and records counts, sizes and
estimated tokens in the event (never text). The existing pruning layers stay the deciders.

## How it decides

A segment is a system text block or, for a system string, a paragraph (a paragraph under 80 characters joins the next). Its rate comes from the injectable history provider or, only when none is given and `CHEAPER_FREQ_REORDER_LOCAL_HISTORY=1`, from this module's own in-memory history (below). The provider is `fn('ref_rate', '<task class>:seg:<segment sha>') -> {'n': int, 'rate': 0..1}` with `n >= min_n`. Segments with history are ordered by rate (highest first) among the slots they already hold; segments without history keep their slot. When a move is advised the detail carries the advised order (`order`), the same segments in request order (`original_order`), both as block indexes and capped at 100, `original_order_kept: true`, and `est_prefix_tokens_invalidated`. The request is never edited, so a retry already sends the original order.

The local history (opt-in, default off) is in memory only, bounded, and holds hashes and booleans, never text. It maps (task class, segment sha) to conversation id (sha of the first user text) to "a later message referenced this segment". The rate is the share of conversations where that is true, `n` is the number of conversations, and `min_n` still applies. The request being scored is recorded after its own advice. "Referenced" is the engine's lexical detector: a PROXY for relevance, not an outcome label, and the detail says `history: local_lexical_reference`. A conversation counts once per task class however often it is re-sent. The history is lost on restart.

## Guardrails as built

- Never edits the request, in `shadow` or in `on`.
- Never marks a keep-set block: the current turn (the last human message and everything after it), a user
  directive, an error, an open item, a block with `cache_control`, a block marked `[keep]` or `[required]`
  (or carrying a `keep` / `required` flag), the unresolved half of a tool exchange and the partner of a
  protected tool block, and system blocks (the two system-reorder layers read them). The engine re-checks
  every mark a scorer returns, so a scorer fault cannot mark one.
- A tool_use and its tool_result are marked together or not at all.
- With no provider and the local history off, two or more movable segments record `skip:no_history`; records below `min_n`
  give `skip:history_too_small`; fewer than two movable segments give `skip:single_segment`. No number is ever invented.
- Position-sensitive segments are never moved: an ordered step at the start of the segment, or a `[position]`, `[ordered]`,
  `[order]`, `[keep]` or `[required]` marker anywhere in its full text.
- The shared engine reads these markers only from the first 4,000 and last 1,000 characters of a text over 5,000, so this
  module searches the full text itself. The other layers on that engine still have the gap.

## Kill switch and modes

`CHEAPER_LAYER_FREQ_REORDER` = `off` (default) | `shadow` | `on`. Also the `x-cheaper-layers-off` header
(this name or `all`), `CHEAPER_LAYERS_DISABLE`, and `x-cheaper-literal` (the request is skipped, counted as
`skip:literal`). `on` records the action `advise`, `shadow` the action `shadow`; neither changes the body.
A request over 400 blocks, a non-Anthropic provider or a body of another shape records a `skip:` reason.

## Parameters

Every threshold the owner did not give is a PLACEHOLDER. It is read from the variable named below and
clamped to its range; none of them was tuned on real traffic.

| variable | default | range | status |
| --- | --- | --- | --- |
| `CHEAPER_FREQ_REORDER_MIN_TOKENS` | 40 | 1 to 100000 | PLACEHOLDER |
| `CHEAPER_FREQ_REORDER_RARE_DF` | 3 | 1 to 50 | PLACEHOLDER |
| `CHEAPER_FREQ_REORDER_REF_OVERLAP` | 2 | 1 to 20 | PLACEHOLDER |
| `CHEAPER_FREQ_REORDER_MAX_MARKS` | 50 | 1 to 400 | PLACEHOLDER |
| `CHEAPER_FREQ_REORDER_MIN_N` | 50 | 1 to 10000000 | PLACEHOLDER |

`CHEAPER_FREQ_REORDER_LOCAL_HISTORY` is a switch, not a threshold: `1` (or `true`, `yes`, `on`) turns the local history on,
default off. It remembers at most `MAX_KEYS` = 256 (task class, segment) pairs and `MAX_CONVERSATIONS` = 256 conversations per
pair, dropping the least recently seen. Both are PLACEHOLDER constants, and a `MIN_N` above 256 can never be met by it.

## Honest numbers

Nothing installs a provider today, so with the local history off (the default) this layer never advises a move in production:
it records `skip:no_history`, or `skip:single_segment` when fewer than two segments are movable. With it on, advice needs
`min_n` conversations of one task class first. Tokens are chars / 3.5, there is no tokenizer in the gateway, and the event says
so (detail `basis` is `chars_over_3.5_no_tokenizer_advisory`; `est_tokens_avoided` and `est_basis` stay empty, because a reorder
saves no tokens). The event detail carries `marked`, `by_action`, `marked_tokens`, `protected` (counts by keep-set reason),
`refused`, `params`, `thresholds: "placeholder"`, and, when a move is advised, `order`, `original_order` and
`est_prefix_tokens_invalidated`. The gateway's own sink keeps the action, the mode and the overhead, not the detail. The module also
writes one WARNING line per advised reordering to the logger `cheaper.freq_reorder` (both orders and the prefix estimate, no
text). It is a warning only so that it shows: the shipped gateway's default logging drops INFO from that logger.

## Tests

- `test_freq_reorder_orders_system_segments_by_logged_reference_rate`
- `test_freq_reorder_reads_a_system_string_as_segments_and_spares_ordered_steps`

Both are in `test_context_advice_layers.py`. Also covered for every layer in that file: the body returned untouched in
`shadow` and `on`, and `off` recording nothing. The kill switches and the keep-set are covered there through the shared engine.
The spec tests are in `test_freq_reorder_spec.py` and are listed per requirement in the table below.

## What it touches

A catalog row in `layer_catalog.py` (kind `advise`, group `Context`) is its whole registration: the generic
stage in `more_layers.apply_more` calls its `pre_forward`. It changes no routing, fingerprint, effort or
`decide` path, and no file outside its module, its row, its tests and this doc.

## Spec conformance (2026-12-24)

Audit of the built layer against sections 5, 7 and 8 of `2026-12-21-rstrip-set-spec.md`. "Before" is the code at `8b5e08b0`.
Test names are in `test_freq_reorder_spec.py`. "Fix" marks a test that fails without the change; "guardrail" marks behaviour
that already held, so its test fails only if the behaviour is removed.

**Status (2026-12-24, at `7281af1c`, a commit from before `dev` was rewritten that day):** run on FMP with `/usr/local/bin/python3.11` through heavy-run.
The eight files (`test_freq_reorder_spec.py`, `test_context_advice_layers.py`, `test_layer_kit.py`, `test_features.py`,
`test_features_api.py`, `test_layers_endpoint.py`, `test_layer_catalog_family_rows.py`, `test_catalog_runtime.py`):
1507 passed, 0 failed. Mutation check: breaking each of nine lines of this module, and the engine's sort direction, turned
named spec tests red (10 of 10); the unchanged control passed 17 of 17. pytest came from a temporary copy of this Mac's.
The full-suite and CI results were not read.

| Requirement | Current behaviour (file:symbol) | Gap / verdict | Test |
|---|---|---|---|
| 5.2 track how often each segment was relevant to the task class, and order by it | `context_advice.py:history_reorder` sorts by `ref_rate` for `task_class.classify`; `more_layers.py:_apply_more` passes no history provider and none is installed | **Gap: nothing was tracked**, so production never advised a move. Closed only by opt-in: `freq_reorder.py:LocalHistory` counts it under `CHEAPER_FREQ_REORDER_LOCAL_HISTORY=1`, used only when no other provider is given. It never calls `set_history_provider`, because other layers (`freq_compress`, `eviction_predict`, the `b4_context.py` set) read the same global | fix: `test_local_history_counts_a_conversation_once_and_moves_the_referenced_segment`; guardrail: `test_local_history_is_off_unless_opted_in` |
| 5.2 the local history stays small and private | `freq_reorder.py:LocalHistory`, `MAX_KEYS`, `MAX_CONVERSATIONS`; not built before | holds: in memory, 256 pairs by 256 conversations at most, hashes and booleans only | fix: `test_local_history_is_bounded_and_holds_no_text` |
| 5.3 position-sensitive segments never move | `context_advice.py:split_blocks` finds the marker through `_probe`, the first 4,000 and last 1,000 characters of a text over 5,000 | **Gap (reproduced by the spec-writing agent at `8b5e08b0`, not re-run):** a 6,610-character segment with `[position]` in the middle was advised from slot 0 to slot 2; `[keep]` and `[required]` were missed the same way. `freq_reorder.py:score` now checks the full text | fix: `test_a_position_marker_anywhere_in_a_long_segment_pins_it` |
| 5.3 a high-frequency segment moves forward, a low-frequency one does not | `context_advice.py:history_reorder`: highest rate first, ties keep request order, segments without history keep their slot | holds, as advice. A low-rate segment never moves forward; it can be displaced to a later slot | guardrail: `test_a_high_rate_segment_moves_forward_and_a_low_rate_one_does_not` |
| 5.2 the original order remains available for retry | `context_advice.py:AdviceLayer.pre_forward` returns the caller's own body; the detail said only `original_order_kept: true` | holds, because nothing is reordered. **Gap in the record:** the order itself was missing; the detail now carries `original_order` | fix: `test_the_original_order_and_prefix_cost_are_recorded_and_the_body_is_untouched` |
| Cost of a reorder is visible (survey section 5) | not recorded before | **Gap.** The detail now carries `est_prefix_tokens_invalidated`: the estimated tokens of every block from the earliest moved slot on. An estimate, see the limits | fix: same test |
| 5.3 all reorderings are logged | `more_layers.py:_Sink.record` bumps `freq_reorder.advise` (or `.shadow`) and `attribution.py:note_event` keeps the action and overhead, not the order | **Gap, closed in code:** `freq_reorder.py:_LoggingSink` writes both orders in a WARNING line. A test checks that the record is emitted at that level; that it is visible in a running gateway is unverified. Whether one warning per advised request is acceptable is an owner decision. The line is not stored anywhere else | fix (the log line), guardrail (the count): `test_a_reorder_is_logged_through_apply_more_with_no_token_saving` |
| 8 kill switches: `CHEAPER_LAYER_FREQ_REORDER`, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`, `x-cheaper-literal` | `layer_kit.py:layer_mode` gives `off` for the first three (no event); the literal header records `skip:literal` | holds. A request stopped by any of the four does not feed the local history either | guardrail: `test_every_kill_switch_stops_it` |
| 8 adds no more than 200 ms at p95 | `layer_kit.py:LATENCY_BUDGET_MS`, `timed`; the request is skipped whole over 400 blocks | **Not met in the worst case** (table below), met on the smaller shapes. p95 on real traffic is unmeasured | guardrail: `test_overhead_stays_under_200ms_p95` (an ordinary request only) |
| 7 and 8 tokens and dollars are separate categories, never blended into routing savings | `est_tokens_avoided` is None for a reorder and `freq_reorder` is not in `layer_catalog.BOOKED_NAMES`, so no ledger row is written | holds: there is no saving to show in the tagline or dashboard | guardrail: `test_a_reorder_is_logged_through_apply_more_with_no_token_saving` |
| 8 no routing, fingerprint or effort code | the change edits `freq_reorder.py`, the summary text of its row in `layer_catalog.py`, its new test file and this doc. `task_class` is read, not changed | holds, by reading the diff | none (read the diff) |
| 7 phase two: needs frequency tracking across turns | catalog row `spec` says phase two; default `off` | holds. The opt-in history is that tracking in its smallest form, not a promotion to an applied layer | none (a sequencing statement) |

### What still separates this from the spec

- **It advises and never applies.** The spec says segments are reordered. The same text in another order has the same token
  count, and `system` is an early region of the provider's cache prefix, so a real reorder would save nothing and could turn
  cache reads into misses. Applying it needs an owner decision and a measured quality gain.
- **Relevance is a lexical proxy.** A later message sharing rare words or identifiers with a segment is not proof that the
  segment helped. The gateway has no outcome label.
- **No persistence.** The local history belongs to one process and is lost on restart, so several gateway processes do not
  share it and `min_n` may never be reached.
- **Conversation identity is approximate.** Two conversations that open with the same first user text count as one. The task
  class comes from the last user turn, so one conversation can count once under each of several classes. How often either
  happens is unmeasured.
- **A segment whose text changes is a new segment.** A date or a path inside it changes its sha and restarts its count.
- **Segments with `cache_control` are protected.** A client that marks its system blocks can leave fewer than two movable segments
  (`skip:single_segment`). How often that happens on real traffic is unmeasured.
- **The scorer is no longer pure.** `score` and `advise` pin marked blocks in the request's own block list and, when the
  local history is opted in, record into it. The engine's description of a scorer as pure does not hold for this one.
- **The 200 ms budget is broken by dense large requests.** `pre_forward`, 20 runs each on FMP, 399 blocks, local history on:

  | identifiers shared by every block | request characters | p95 |
  |---|---|---|
  | 0 | 131,153 | 33 ms |
  | 8 | 162,595 | 91 ms |
  | 64 | 385,475 | 474 to 490 ms |

  `context_advice.split_blocks` alone measured 473 ms on the third shape, so the cost is the shared engine's reference pass
  (`_references`), and every advisory layer on that engine has it. Proposed patch, for the engine's owner: cap how many later
  blocks one identifier can link to. The shape is synthetic; how often real requests look like it is unmeasured.
- **No retry path was built,** and none is needed while the body is untouched.
- **The order is kept only in the log line,** not in the evidence record or a table.
- **`est_prefix_tokens_invalidated` is not a measured cache loss.** It assumes the text after the moved slot was cached, includes
  the current turn, and does not count images.
- `min_n` and the history bound are untuned. The effect of a reorder on answer quality is unmeasured.

### The pillars

- **Speed:** the added work is bounded by the 400-block limit and the history bound; the full-text marker check is one linear
  scan per segment. No request waits on disk or network.
- **Reliability:** a fault inside scoring becomes `skip:error` (`AdviceLayer.advise`) and the caller's body is forwarded.
- **Consistency:** the same body and the same history give the same advice; ties keep request order. The advice can differ between
  processes and after a restart, because the history does.
- **Redundancy:** N/A. The history is disposable advice data that no request depends on, so losing it costs only the count.

### The change in brief

- **Who:** the rstrip-set `freq_reorder` lane builds it for gateway operators who opt in; another thread reviews the PR.
- **What and why:** close the gaps above, under the owner's rule that a built layer is proved against its spec. Out of scope:
  `context_advice.py`, the other advisory layers, any edit of a request, any persistence.
- **Where:** `cli/assets/gateway/app/freq_reorder.py`, its row's summary in `cli/assets/gateway/app/layer_catalog.py`,
  `cli/assets/gateway/tests/test_freq_reorder_spec.py`, this doc.
- **When:** per request in the generic stage of `more_layers.py:_apply_more`, only when the layer is `shadow` or `on`.
- **How and rollback:** everything is inside the module, around the engine's `history_reorder` and event sink. Unset `CHEAPER_FREQ_REORDER_LOCAL_HISTORY`, or set
  the layer `off`; a restart clears the history. Nothing is stored, so there is nothing to migrate.
- **Acceptance:** every row with a test passes, and each "fix" test goes red when its own fix is removed. Remove one fix at a
  time: against the whole old module every test errors in the shared fixture (it uses `LOCAL`), which proves nothing.
- **Done when:** `test_freq_reorder_spec.py` and `test_context_advice_layers.py` pass, code, tests and this doc are on `origin/dev`, the
  status line above holds the result, and what stays unmeasured is still labelled so.
