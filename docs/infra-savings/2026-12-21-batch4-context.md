# Batch 4, family CONTEXT: 35 new layers (owner's "Cheaper 3" paste, 2026-12-21)

Kind `advise`, group `Context` (or `Tools` for the tool-result ones). Row file: `app/rows_b4_context.py`. Engine: `context_advice.py`
(`Config`, `AdviceLayer`, `Advice`, `candidates`, keep-set); you OWN it for the batch (add block metrics: last_access, frequency, tool_ref_rate,
cumulative cost, dependency strength, field entropy, system-segment view). Read `age_density_drop.py`, `freq_reorder.py`, `recency_reorder.py`,
`density_sum.py`, `eviction_predict.py`, `prompt_drop` and `sum_trigger` first. ADVISORY ONLY: record what it would drop, reorder, truncate,
compress or summarize (counts, sizes, estimated tokens) and never edit the request; the existing pruning layers stay the deciders. The keep-set
(directive, error, open item, cache_control, current turn, user-marked required or position-sensitive, open tool exchanges) is never marked.
All thresholds are PLACEHOLDERS (the owner gave none); say so. Phase two items need cross-turn tracking: use the request body's own history and
the existing history provider, `skip:no_history` when absent. Savings are advice, separate from routing savings.

## Drop / summarize / compress / truncate / evict by one signal
size_sum (large size over low access rate: summarize), last_access_evict (stricter last-access threshold: evict or summarize),
last_access_sum (summarize), last_access_compress (compress), last_access_drop (drop), cost_drop (cumulative token cost over recent value),
zero_ref_drop (zero references, not required: drop), freq_compress2 (low access frequency: extra compression pass), unusedfield_drop (tool-result
fields never referenced, 20+ tokens), fieldentropy_truncate (high-entropy unreferenced fields, results over 40 tokens), toolerror_cache (repeat
tool error of one exception type, 30+ tokens: reference the first), density_value_trunc (low density times low recent value: truncate).
## System-prompt segments (30+ tokens, not keep-forever)
sys_drop (zero references over the last 4 turns), lowfreq_drop (reference frequency under 0.2), lowdensity_drop (unique tokens per total under 0.4),
sys_reorder (higher reference frequency first when it lowers truncation risk).
## Reorder
recency_reorder2 (last-access recency first), freq_reorder2 (access frequency first), recency_freq_reorder (recency times frequency),
dependency_reorder (dependency strength), density_reorder (token density), toolref_reorder (tool-reference rate),
density_recency_reorder (density times recency), freq_tokencount_reorder, freq_recency_reorder (low frequency times high recency weight).
## Combined-score drop / truncate / compress (100+ tokens; keep and required blocks excluded)
toolref_trunc and toolref_compress and lowtoolref_drop (low tool-reference density or rate, 50 or 100 tokens), density_recency_age_drop (low
density-recency product times high age), tool_density_age_drop (low tool-reference density times high age), freq_density_drop (low reference
frequency times high token density), freq_age_drop (low frequency times high age), freq_tokencount_drop, freq_tokencount_truncate.
Duplicates and near-duplicates in the paste are one layer each; list how each id maps to the spec section in the family doc.
Tests `tests/test_b4_context.py`: for each layer a block that should be marked is marked, a recently or often used block is not, a keep-set block
is never marked, the request is byte-identical after `pre_forward`, shadow/on/off. Docs: family doc plus per-layer stubs.
