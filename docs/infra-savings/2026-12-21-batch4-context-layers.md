# Batch 4 context family: 34 of 34 layers built (owner's "Cheaper 3" paste, 2026-12-21)

Inventory: `2026-12-21-batch4-context.md`. Playbook: `2026-12-21-layer-build-playbook.md`. Rows: `app/rows_b4_context.py`.
Shared code: `app/b4_context.py` (metrics and three rule helpers); engine: `app/context_advice.py`.

## Count

The inventory header says 35 layers; the names it lists are 34 (12 + 4 + 9 + 9). No 35th was invented. If the paste held one
more, it was not named in the inventory and is not built.

## Engine changes (context_advice.py, additive, existing layers unchanged)

- `truncate` joins `RAW_ACTIONS` and `est_saved` (an in-place cut of one block, estimated like a compression).
- `AdviceLayer(..., pairs=False)` skips the tool-pair closure for an in-place edit of one result.
  Every earlier layer keeps `pairs=True`, so its marks are unchanged.

## Metrics (b4_context.metrics, all derived from the request)

turns and refs (the engine's reference detector), freq (reference turns / turns carried), recent (reference turns in the
last 3), recency (1 / (1 + age)), cost (tokens x turns carried), dep (summed overlap of referencers), info (distinct /
total words), tool_refs / toolrate / tooldens (references from tool_use blocks). History: the layers on system segments
use the history provider's logged `ref_rate` when one is installed and the request's own turns otherwise; the layers on
message blocks need only the request.

## Duplicates and near-duplicates (each id is one layer)

- `recency_reorder2` is a near-duplicate of `recency_reorder`; it differs only in the tie-break (reference count).
- `freq_reorder2` orders message blocks from the request; `freq_reorder` orders system segments from logged history only.
- `freq_compress2` derives frequency from the request; `freq_compress` reads logged history only.
- `last_access_*` (evict, sum, compress, drop) are four thresholds on one signal; `zero_ref_drop` is `last_access_drop`
  without the age floor of 6 and with its own of 2.
- `freq_tokencount_drop` and `freq_tokencount_truncate` are one rule with two thresholds and two actions.
- `toolref_compress` / `lowtoolref_drop` / `tool_density_age_drop` / `toolref_trunc` share the tool-reference signal.
- `toolerror_cache` is MEASURE ONLY: a tool error is keep-set, so it is never marked.

## Layers

| id | group | what it advises | file |
| --- | --- | --- | --- |
| `size_sum` | Context | Marks a large block (size) that the conversation rarely comes back to (low access rate) as a summary candidate. | `app/size_sum.py` |
| `last_access_evict` | Context | The stricter last-access threshold: a block untouched for 8+ turns is an evict candidate, or a summary candidate if it was ever referenced. | `app/last_access_evict.py` |
| `last_access_sum` | Context | A block not referenced for 4+ turns is a summary candidate. | `app/last_access_sum.py` |
| `last_access_compress` | Context | A block not referenced for 3+ turns is a compression candidate. | `app/last_access_compress.py` |
| `last_access_drop` | Context | A block untouched for 6+ turns that was never referenced is a drop candidate; a block that was referenced once is left to the summary layers. | `app/last_access_drop.py` |
| `cost_drop` | Context | Cumulative token cost (tokens x turns the block has been resent) divided by its recent value (references in the last 3 turns). | `app/cost_drop.py` |
| `zero_ref_drop` | Context | Zero references, not required: drop. The reference test is the engine's shared detector (an identifier or two rare words in a later message). | `app/zero_ref_drop.py` |
| `freq_compress2` | Context | Low access frequency: an extra compression pass. Differs from freq_compress, which reads only a logged history rate and records skip:no_history without one; this reads the request's own turns. | `app/freq_compress2.py` |
| `unusedfield_drop` | Tools | Tool-result fields never referenced afterwards. Reads the JSON keys and value sizes of a tool result (no value text is recorded) and only top-level fields of an object. | `app/unusedfield_drop.py` |
| `fieldentropy_truncate` | Tools | High-entropy fields (identifiers, digests, encoded blobs) nobody referenced, in results over 40 tokens. | `app/fieldentropy_truncate.py` |
| `toolerror_cache` | Tools | Repeat tool errors of one exception type. Errors are in the keep-set, so this layer only measures how many repeats and tokens a reference to the first error would cover. | `app/toolerror_cache.py` |
| `density_value_trunc` | Context | Low information density (repeated words) times low recent value (no reference in the last 3 turns). | `app/density_value_trunc.py` |
| `sys_drop` | Context | System segments with zero references over the last 4 turns. A segment holding a directive (always, never, must, ...) is keep-set and is never marked by a drop layer. | `app/sys_drop.py` |
| `lowfreq_drop` | Context | System segments referenced in under 20 percent of the turns. A segment holding a directive (always, never, must, ...) is keep-set and is never marked by a drop layer. | `app/lowfreq_drop.py` |
| `lowdensity_drop` | Context | System segments whose unique words per total words is under 0.4 (unique tokens per total). A segment holding a directive (always, never, must, ...) is keep-set and is never marked by a drop layer. | `app/lowdensity_drop.py` |
| `sys_reorder` | Context | Higher reference frequency first when it lowers truncation risk. A length cap cuts the tail of the system prompt, so the advice is only recorded when moving the often-referenced segments earlier removes a share of that risk. | `app/sys_reorder.py` |
| `recency_reorder2` | Context | A near-duplicate of recency_reorder (last-access recency first). It differs only in the tie-break: blocks last referenced in the same turn are ordered by how many later blocks referred to them, instead of by request order. | `app/recency_reorder2.py` |
| `freq_reorder2` | Context | Message blocks by access frequency derived from the request itself. freq_reorder orders SYSTEM segments from a logged history rate only; this one needs no history. | `app/freq_reorder2.py` |
| `recency_freq_reorder` | Context | recency (1 / (1 + turns since last referenced)) times access frequency | `app/recency_freq_reorder.py` |
| `dependency_reorder` | Context | Dependency strength is the summed identifier and rare-word overlap of the later blocks that reference a block: the blocks others build on come first. | `app/dependency_reorder.py` |
| `density_reorder` | Context | Token density read as information density: repeated text (a log, a table of near-identical rows) goes later than varied prose. | `app/density_reorder.py` |
| `toolref_reorder` | Context | the rate at which later tool calls referred to them (per turn carried) | `app/toolref_reorder.py` |
| `density_recency_reorder` | Context | information density times recency | `app/density_recency_reorder.py` |
| `freq_tokencount_reorder` | Context | access frequency per 100 estimated tokens | `app/freq_tokencount_reorder.py` |
| `freq_recency_reorder` | Context | The inventory reads 'low frequency times high recency weight'; implemented literally as recency x (1 - frequency), so a block touched recently but not yet relied on goes first and an old unused block does not. | `app/freq_recency_reorder.py` |
| `toolref_trunc` | Context | Low tool-reference density, 50+ tokens. | `app/toolref_trunc.py` |
| `toolref_compress` | Context | Low tool-reference rate, 100+ tokens. | `app/toolref_compress.py` |
| `lowtoolref_drop` | Context | Low tool-reference rate, 100+ tokens. A block somebody else referred to is left to the summary layers, so a drop needs zero references of any kind. | `app/lowtoolref_drop.py` |
| `density_recency_age_drop` | Context | Low density-recency product times high age. | `app/density_recency_age_drop.py` |
| `tool_density_age_drop` | Context | Low tool-reference density times high age. | `app/tool_density_age_drop.py` |
| `freq_density_drop` | Context | Low reference frequency times high token density (a repetitive block). | `app/freq_density_drop.py` |
| `freq_age_drop` | Context | Low reference frequency times high age. | `app/freq_age_drop.py` |
| `freq_tokencount_drop` | Context | Low reference frequency times high token count. | `app/freq_tokencount_drop.py` |
| `freq_tokencount_truncate` | Context | Low reference frequency times high token count, truncate rather than drop. | `app/freq_tokencount_truncate.py` |

## Not done, on purpose

Nothing here edits a request; a pruning layer would have to act on the advice. No routing, effort or `decide` change.
Thresholds are placeholders. Tests were written but not run (the owner ordered tests last); the pinned tests that count
`LAYERS` or `FEATURES` are repaired in the later test pass.
