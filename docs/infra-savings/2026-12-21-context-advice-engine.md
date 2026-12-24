# Context-advice engine: shared base of eleven advisory scorers

Written 2026-12-21. Module `cli/assets/gateway/app/context_advice.py`. Tests
`cli/assets/gateway/tests/test_context_advice_layers.py`. Playbook: `2026-12-21-layer-build-playbook.md`.

## Why it exists

The owner's section D specs describe eleven layers that read the blocks of a request (age, density, reference
frequency, similarity, size) and say what they would drop, summarize, compress, reorder, merge or evict. They
share all the hard parts: splitting the body into blocks, the features of a block, the idea of "age" in a
gateway with no state and no clock, the keep-set, the history provider, the event. Each layer is therefore
only a pure `score(blocks, config) -> Advice` plus a table of parameters, made into a layer by
`AdviceLayer(name, score, params)`.

| layer | criterion | needs history |
| --- | --- | --- |
| `age_density_drop` | old, dense and unreferenced | no |
| `recency_reorder` | order by last reference turn | no |
| `density_sum` | density / reference rate over a ratio | no |
| `age_compress` | unreferenced for more than N turns | no |
| `window_slide` | near the model's soft threshold, oldest and least relevant | no (needs a known model) |
| `freq_reorder` | system segments by logged reference rate | yes |
| `msg_reorder` | system segments by logged relevance | yes |
| `freq_compress` | low logged reference frequency | yes |
| `sim_merge` | adjacent blocks with high word overlap | no |
| `eviction_predict` | low logged rate and unreferenced for N turns | yes |
| `preflight_budget` | whole request over the soft threshold | no (needs a known model) |

## Advisory only

`pre_forward` returns the caller's own body object in every mode. `shadow` and `on` record the same advice
(`on` as the action `advise`); `off` records nothing. The event carries counts by action, marked and protected
token sizes and the parameters in force, never text. A layer that wants to act later is a different layer that
reads this advice; the pruning layers (`importance_prune`, `prompt_drop`, `relevance_decay`) stay the deciders.

## Blocks and features

`split_blocks(body)` yields one block per text block, tool_use and tool_result of `system` and `messages`
(a system string is read as paragraphs by the two system-reorder layers). Reads only; thinking, image and
document blocks are not scored. Per block: estimated tokens (chars / 3.5), distinct words (3+ characters),
density (tokens per distinct word), turn (human messages so far), keep-set reason, tool partner, references.

## The reference detector and "age"

The gateway is stateless, so age is derived from the body. A block's signature is its rare words (4+
characters, not a stop word, in at most `rare_df` blocks) and its identifiers (snake_case, camelCase, dotted or
path-like, 5+ characters). A later block in a later message references it when it holds an identifier of it, or
`ref_overlap` of its rare words. `last_ref_turn` is the latest human turn of a referencing block (or the
block's own turn), `age` is the current turn minus that. Deterministic: no embeddings, no clock, same body in,
same ages out.

## The keep-set

Never marked: the current turn, directives (user text, `importance_prune`'s pattern), errors, open items,
`cache_control`, `[keep]` / `[required]`, unresolved tool exchanges and the partner of a protected tool block,
and system blocks unless the layer reads them. Position-sensitive blocks (ordered steps, tool blocks, the first
non-system block, `[position]`) are additionally never reordered or merged. The engine checks every returned
mark again, drops duplicates, invalid indexes and unknown actions, and marks tool pairs together.

## History

The four layers that need frequency across requests read it only through `fn(kind, key) -> {"n", "rate"} | None`
(`set_history_provider`, or `history_provider=` on `pre_forward`). Kinds: `ref_rate` and `relevance`; keys
`<task class>:<block sha>` and `<task class>:seg:<segment sha>`. With no provider they record
`skip:no_history`; a record under `min_n` is `skip:history_too_small`. Nothing installs a provider today.

## Honest limits

- Every threshold the owner did not give is a PLACEHOLDER (env `CHEAPER_<LAYER>_<NAME>`), untuned.
- `model_prices.json` has no context window. `window_slide` and `preflight_budget` use `longContext.over` (23 of
  106 models) or an explicit `..._SOFT_TOKENS`, and record `skip:unknown_model` otherwise.
- Density and similarity are word statistics, not meaning. A "dense" block may be a table the user needs.
- A request over 400 blocks is skipped whole; each block is read at its two ends past 60,000 characters.
- Savings are estimates with basis `chars_over_3.5_no_tokenizer_advisory`; none was measured on live traffic.

## Markers are read over the whole block (2026-12-24)

`[keep]` / `[required]` (and `<keep>`, `cheaper:keep`) and `[position]` / `[ordered]` / `[order]` are searched in the
block's whole text. Before, they went through `_probe` (first 4000 and last 1000 characters of a block over 5000), so a
marker in the middle of a long block was missed and the block could be marked or moved. This covers every scorer and
`b4_context`, which read `Block.required` and `Block.position`.

Unchanged: the error, directive and open-item keep-set rules still read the two ends only. Three layers
(`age_compress`, `age_density_drop`, `density_sum`) read the whole block for those themselves; widening them in the
engine is open. Tests: `cli/assets/gateway/tests/test_context_advice_markers.py`.

