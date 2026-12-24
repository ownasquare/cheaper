# Batch 4 sampling family: 22 plan layers

Inventory: `2026-12-21-batch4-sampling.md`. Row file `cli/assets/gateway/app/rows_b4_sampling.py`; modules `app/<id>.py`; tests
`cli/assets/gateway/tests/test_b4_sampling.py`; one doc per layer (`2026-12-21-<id with dashes>.md`).

**Engine change (`sampling_plan.py`, owned for this batch).** New rule `remaining` and Spec field `budget` (`ctx` or `out`); `Facts` gained
`ctx_tokens`, `assistant_turns`, `max_tokens` (defaults keep every existing constructor valid) from `size_facts(body)`, which counts string
lengths and message roles only: no assistant turn and no tool_result is read. `ctx` remaining = 1 - estimated request over `_WINDOW`
(placeholder 200000 tokens); `out` remaining = share of `max_tokens` left after assistant-turn count times `_OUT_PER_TURN` (placeholder 300).
Both adjust below `_MIN_RATE` (placeholder 0.2). The existing rules (`det`, `anneal`, `length`, `class_rate`, ...) are unchanged, so the earlier
sampling layers behave as before (`test_existing_layers_keep_their_behaviour`).

| Group | Ids (param, step, bound) |
| --- | --- |
| Length (rule `anneal`, threshold 20 user turns, one extra step per further turn) | length_presence, length_topk, length_minp, length_typicalp, length_eta, length_mirostat, length_topa, length_mirostat_eta |
| Repetition rate (rule `class_rate`, history kind `repeat_rate`) | repetition_freq |
| Remaining context | remaining_ctx_presence, _frequency, _topp, _repetition, _topk |
| Remaining output | remaining_out_presence, _frequency, _topp, _topk, _mirostat, _typicalp, _minp, _topa |

**Length rule note.** The earlier `length_*` ids (length_topp, length_freq, length_temp) record ONE step past their threshold; this batch's
ids use the inventory wording "an extra step per further turn", which is the `anneal` rule with threshold 20. Same name prefix, different rule.

**All 22 are record-only.** The API rejects sampling fields on current models; most of these parameters (min_p, typical_p, mirostat_*,
eta_cutoff, top_a, the penalties, repetition_penalty) have no Messages API field at all. Nothing is sent, no token is saved, and
`est_tokens_avoided` stays empty. Defaults are off; assumed baselines are labelled in each doc, and a parameter with no sensible default
(presence/frequency for the length layer, eta_cutoff, top_a) records `skip:no_baseline` until `CHEAPER_<ID>_BASELINE` is set.

**Paste duplicates not shipped:** remaining_ctx_presence (+0.1 cap 1.0), remaining_out_topk (-5), remaining_out_typicalp (floors 0.1, 0.05),
remaining_out_minp (floor 0.01). Not run: the owner ordered every layer implemented first and tested last, so no test has been executed.
