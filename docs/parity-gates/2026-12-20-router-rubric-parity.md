# Router rubric parity: the gate, and what is left after dev's merge

**Date:** 2026-12-20 · **Branch:** `fix/router-rubric-parity` · **Surface:** `cli/assets/gateway/tests/test_router_rubric_parity.py`, `cli/scripts/check-policy-parity.js`

## What this adds

`references/complexity-rubric.md` is the policy a model applies; `router.py` is the regex cascade that decides the
same question for API traffic. Nothing compared them, so they drifted (rubric, "Where this rubric and the shipped
gateway DISAGREE", item 6). `test_router_rubric_parity.py` is that comparison: every worked example in the rubric,
the tier the rubric assigns it, and the `hard` (auto-escalate) flag. If `decide()` drifts from the rubric again, a
test in that file goes red.

`decide()` is driven with a caller on the opus tier so the requested-model ceiling can never cap a verdict, and
`hard` is read from `_content_tier`, because `Decision` does not carry it.

## The six original fixes, and where each stands

| # | Fix | Status |
|---|-----|--------|
| 1 | Hard signal is a floor the requested-model ceiling cannot push below | **Already true** at `ebe63f1`: `decide()` sets `floor = tier if hard`. Checked over every catalog id x min_tier x hard text x allow_upgrade (924 decisions): 0 downgrades below the requested tier, 0 upgrades above it. Pinned by `test_the_hard_floor_*`. |
| 2 | Length check is user-turn only | **Already true** (`routable_text`). Pinned by `test_the_length_rule_measures_the_user_turn_only`, which fails if the full conversation is routed on (mutation-checked). |
| 3 | Drop the bare code-fence signal | Landed on `origin/dev` in `fab9433`. Pinned here by `test_a_code_fence_is_not_a_moderate_signal`. |
| 4 | Tighten `sanitiz`, `crypto`, `diagnos` (and check `contract`, `lock`) | Landed on `origin/dev` in `fab9433`, in dev's form: bare `sanitiz` is weak, but the verb with an object ("sanitize this input") stays strong. `contract` and `lock` were already closed on both sides. Pinned here. |
| 5 | Query-plan / performance sonnet patterns | Landed on `origin/dev` in `fab9433`, in dev's form (it covers the rubric's slow-SQL example; the cache pattern is `cache hit rate`). Pinned here. |
| 6 | The parity gate | This branch. |

## Status after merging `origin/dev` (cc7ce34)

Dev had landed its own form of fixes 3-5 and moved the vocabulary into `fingerprints_claude.py`, so the merge took
dev's `router.py`, `classify.js`, `peek.test.js` and `test_router.py` whole. What this branch still adds on top of
dev: the parity gate, its 21 probes in `check-policy-parity.js` (so a divergence between the two runtimes on these
words is caught), and these docs.

## The rubric says 16 worked examples; it enumerates 19

Counted from the file: 10 in the tier sections, 3 in the section-2 table, 6 in the section-3 table. All 19 are in
the gate, plus one synthetic coupled-volume case.

## Known disagreements (strict xfail, not weakened)

Four cases are open and each is a strict `xfail`, which turns red the moment the router starts agreeing, so the list
can only shrink on purpose. Three have a proposed patch (below). The fourth, jointly constrained long context
(rubric Tier 3), stays open: the cascade has no notion of coupling and no pattern honestly adds one.

| Case | Why it fails | Proposed patch |
|---|---|---|
| *Summarize these 6 meeting notes into themes with action items* (Tier 2) | one moderate signal against a two-signal band; lowering the band was measured anti-predictive | a sonnet pattern `\baction items?\b` |
| *...our service deadlocks under load...* (Tier 3) | `\bdeadlock\b` does not match the plural | a strong pattern `\bdeadlock(?:s\|ed\|ing)\b`, beside the original |
| *Design the sharding and consistency model...* (Tier 3) | `sharding` is one weak domain with no risk cue | a strong pattern `\bconsistency model\b` (a multiword term, which meets the STRONG bar) |

### Fix 7: proposed patch, not applied

The three patterns above go in `fingerprints_claude.py` (`STRONG_PATTERNS`, `SONNET_PATTERNS`) and in the matching
lists in `classify.js`, so `check-policy-parity.js` stays green. **They are not applied on this branch.** The board's
hard rule 1 gives the decide path one owner (`local_10d3b300`), and that owner's pattern edits land through its own
PR; applying them is that owner's call. When they are applied, the three matching `_GAPS` entries turn red under
strict xfail, which is the cue to delete their markers.

Measured on this branch before dev's restructure (not re-measured on dev's files): the patch closed those three
cases, the parity gate stayed green over 177,288 decisions, and removing any one of the five patterns that version
used turned a test red. Like fixes 3-5 it fits the rubric's own sentences; it does not claim the ranking improved
(the cascade is still AUC ~0.5, per `router.py`'s docstring).

## Validation (on the merged state, `219e233` plus the K2-K4 commits)

* Gateway `pytest cli/assets/gateway/tests`: **853 passed, 2 skipped, 7 xfailed** (the 7 are the four open cases'
  tier and hard-flag tests).
* `node --test` on `peek`, `policy_parity`, `peek_reconciliation`, `html`: **263 of 263 passed**.
* `node cli/scripts/check-policy-parity.js`: green, 195,600 decisions agree across both runtimes.
* Mutation check on the gate (run on the earlier base): re-adding the fence signal, restoring `sanitiz` to strong,
  reopening `crypto`, reverting `diagnos`, routing on `extract_text`, and deleting a new sonnet pattern each turned
  a named test red. One mutant survives by design: lowering `floor` to the requested tier is a documented no-op in
  `decide()`. These mutations were not re-run on dev's restructured files.
* The two pytest failures and four Node failures seen at the old baseline `ebe63f1` are not present on merged dev.
  That is observed; which dev commit fixed them was not established.

## Not verified

* Hosted or production behaviour; nothing was deployed.
* The rubric's own "Where this rubric and the shipped gateway DISAGREE" section is stale against the scored
  classifier and was not edited.
