# Batch 4, family SAMPLING: 22 new layers (owner's "Cheaper 3" paste, 2026-12-21)

Kind `plan`, group `Sampling`. Row file: `app/rows_b4_sampling.py`. Engine: `sampling_plan.py` (`Spec`, `PlanLayer`); you OWN it for the batch
(add rule `remaining` and a `budget` field: `ctx` = remaining context window = soft input limit minus the estimated request, `out` = remaining
output = max_tokens minus what the session already used, estimated from the body; plus rule `repeat_window` if class_rate cannot express it).
Read `length_topp.py`, `topk_anneal.py`, `rep_adapt.py`, `temp_adapt.py` and `presence_adapt.py` first. Shadow-first and write-gated exactly like
them: record the value it WOULD set, write nothing unless the caller passes the write gate (the API rejects sampling fields on current models,
say so in every doc). Never lower below the floor or raise above the cap. The original value stays available for retry. Log every adjustment.

## Length-based (after the second threshold, 20 user turns, an extra step per further turn; floor)
length_presence (presence_penalty, -0.02, floor 0.0), length_topk (top_k, -4, floor 8), length_minp (min_p, -0.01, floor 0.005),
length_typicalp (typical_p, -0.02, floor 0.4), length_eta (eta_cutoff, -0.01, floor 0.005), length_mirostat (mirostat_tau, -0.1, floor 0.5),
length_topa (top_a, -0.02, floor 0.0), length_mirostat_eta (mirostat_eta, -0.02, floor 0.005). Test: a very long session is reduced, a moderate one is not.
## Repetition rate
repetition_freq (frequency_penalty +0.05, cap 2.0, when the logged n-gram repetition rate over the recent window of this task class is over a
placeholder threshold; no history provider means `skip:no_history`; a high window raises it, a low one does not).
## Remaining CONTEXT budget (below a placeholder fraction of the window)
remaining_ctx_presence (+0.05, cap 2.0; the paste also has +0.1 cap 1.0, note it as a variant), remaining_ctx_frequency (+0.05, cap 2.0),
remaining_ctx_topp (top_p -0.05, floor 0.5), remaining_ctx_repetition (repetition_penalty +0.1, cap 2.0), remaining_ctx_topk (top_k -10, floor 1).
## Remaining OUTPUT budget
remaining_out_presence (+0.1, cap 1.0), remaining_out_frequency (+0.1, cap 2.0), remaining_out_topp (-0.05, floor 0.5), remaining_out_topk (-10,
floor 1; paste variant -5), remaining_out_mirostat (mirostat_tau -0.1, floor 2.0), remaining_out_typicalp (-0.05, floor 0.9; paste variants floor
0.1 and 0.05), remaining_out_minp (-0.05, floor 0.05; variant floor 0.01), remaining_out_topa (-0.05, floor 0.1).
Paste duplicates with different numbers are ONE layer with the first spec's numbers; list the variants in the doc as not shipped.
Tests `tests/test_b4_sampling.py` (low remaining adjusts, high does not, floor and cap hold, shadow/on/off, no write without the gate).
Docs: one family doc plus a per-layer stub under `docs/infra-savings/2026-12-21-<slug>.md`.
