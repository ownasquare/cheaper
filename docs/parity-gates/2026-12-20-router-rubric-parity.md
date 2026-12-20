# Router rubric parity: the gate, and seven fixes

**Date:** 2026-12-20 · **Branch:** `fix/router-rubric-parity` (off `main` at `ebe63f1`) · **Surface:** `cli/assets/gateway/app/router.py`, `cli/src/peek/classify.js`, `cli/assets/gateway/tests/test_router_rubric_parity.py`

## What changed

`references/complexity-rubric.md` is the policy a model is told to apply; `router.py` is
the regex cascade that decides the same question for API traffic. They had drifted because
nothing compared them (rubric, "Where this rubric and the shipped gateway DISAGREE", item
6). This change adds that comparison and closes the disagreements it lists.

| # | Fix | Result |
|---|-----|--------|
| 1 | Hard auto-escalate signal is a floor the requested-model ceiling cannot push below | **Already true at `ebe63f1`.** `decide()` already sets `floor = tier if hard`. Checked over every catalog id × min_tier × hard text × allow_upgrade (924 decisions): 0 downgrades below the requested tier, 0 upgrades above it with upgrades off. No logic changed; a comment states the invariant and `test_the_hard_floor_*` pins it. |
| 2 | Length rule measures the user turn only | **Already true.** `decide()` -> `routable_text(body)` -> `_content_tier` -> `_moderate_signals`; the system prompt, earlier turns, assistant prose and tool results never reach it. Comments pin it; `test_the_length_rule_measures_the_user_turn_only` fails if `extract_text` is reintroduced (mutation-checked). |
| 3 | Bare code-fence moderate signal removed | `_CODE_FENCE` and its branch deleted, no replacement. |
| 4 | Tightened domain words | `sanitiz` moved STRONG -> weak `security`. `crypto` closed on the right (cryptocurrency no longer matches). `diagnos` -> `diagnos(?:is\|es\|ed)\b`. `contract` and `lock` were already closed on both sides; pinned by test, not rewritten. |
| 5 | Query-plan / performance sonnet patterns | Five patterns added to `_SONNET_PATTERNS`. They are moderate signals: one alone still routes haiku. |
| 6 | Parity gate | `test_router_rubric_parity.py`. |
| 7 | Close the rubric shapes 1-6 left open | Strong: `deadlock(?:s\|ed\|ing)` (added beside the original, which is untouched) and `consistency model`. Sonnet: `quer(y\|ies) (is\|are) slow`, `suggest(ing)? (an? )?(index(es)?\|indices)`, `action items?`. Mirrored in `classify.js` and the parity corpus. |

## Why classify.js changed too

`cli/src/peek/classify.js` is the Node port of `router.py`, and
`cli/scripts/check-policy-parity.js` (GATE 2) requires the two runtimes to give the same
(tier, model) answer. Changing `router.py` alone would have turned that gate red, so the
pattern changes (3, 4, 5, 7) are mirrored there. The gate's corpus gained 21 probes for the
changed words; it reports 177,288 decisions agreeing across both runtimes.

## Existing tests edited, and why

* `test_router.py::test_quality_is_not_regressed_on_canonical_hard_requests`: the sample
  `we need to sanitize this input before it reaches the query` encoded `sanitiz` as
  STRONG, which fix 4 deliberately removes. The sample now carries a risk cue
  (`...to prevent injection reaching the query`). The bare form is asserted NOT hard in the
  new file.
* `cli/test/peek.test.js`: asserted that long-AND-fenced is two independent signals. A
  fence is no longer a signal, so it now asserts that long-AND-fenced stays haiku and that
  long-AND-a-lexical-signal reaches sonnet.

## The rubric says 16 worked examples; it enumerates 19

Counted from the file: 10 in the tier sections, 3 in the section-2 table, 6 in the
section-3 table. All 19 are in the gate, plus one synthetic coupled-volume case.

## Known disagreements (strict xfail, not weakened)

Fix 7 retired four of the five original gaps (summarize, slow SQL, "deadlocks", sharding
design); strict xfail forced their markers out the moment the router agreed. One remains:
jointly constrained long context (Tier 3). The cascade has no notion of coupling and no
pattern honestly adds one, so it stays a strict xfail rather than a fitted pattern.

Fix 7 is deliberately narrow and fits the rubric's own sentences. Each new sonnet pattern
is one moderate signal and still needs a second to reach sonnet; `deadlock` inflections and
`consistency model` are strong, but only because they are specific technical terms. It does
not claim the ranking improved: router.py's measured AUC (~0.5) still says the cascade is not
a difficulty oracle.

## Validation

* `pytest cli/assets/gateway/tests` (gateway package): baseline at `ebe63f1` was 2 failed,
  458 passed. After: 2 failed, 570 passed, 2 xfailed. The same two tests fail both times
  (`test_reporting.py::test_the_periods_response_carries_lifetime_legacy_and_comparisons`,
  `test_store_parity.py::test_the_historical_leg_and_the_counterfactual_do_not_share_a_date`;
  the latter is the promo-window price, 18.0 vs 12.0).
* `node --test` on `peek`, `policy_parity`, `peek_reconciliation`, `html`: baseline at
  `ebe63f1` was 4 failed of 263; after, the same 4 failed of 263, identical names.
* `node cli/scripts/check-policy-parity.js`: green before and after.
* Mutation check on the new file: re-adding the fence signal, restoring `sanitiz` to
  STRONG, reopening `crypto`, reverting `diagnos`, routing on `extract_text` and deleting
  a new sonnet pattern each turn it red; dropping each of the five fix-7 patterns also turns a test red. One mutant survives by design: lowering `floor`
  to the requested tier is a documented no-op (see the comment in `decide()`).

## Not verified

* Hosted/production behaviour: this is a local routing-core change; nothing was deployed.
* The rubric's own "Where this rubric and the shipped gateway DISAGREE" section is stale
  against the scored classifier and was not edited here.
