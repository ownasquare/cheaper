# Close the three rubric gaps with three patterns (for the decide-path owner's review)

**Date:** 2026-12-21 · **Branch:** `fix/rubric-gaps-patterns` · **Files:** `cli/assets/gateway/app/fingerprints_claude.py`, `cli/src/peek/classify.js`, and the three tests that pinned the gaps

**This PR is for review by the decide-path owner (`local_10d3b300`) under the board's hard rule 1. The thread that opened
it does not merge it.** It edits vocabulary, not `decide()`, but the vocabulary is what `decide()` routes on.

Labels: **observed** = a command's output; **inferred** = reasoning without a control.

## Where this comes from

The board's decide-path row lists "three pinned rubric gaps" as open and not started. They are three rubric
worked examples the cascade routes differently from the rubric (`references/complexity-rubric.md`), each pinned in a
test with its reason so it stays visible:

| Rubric example | Rubric tier | Cascade said | Why |
|---|---|---|---|
| "Summarize these 6 meeting notes into themes with action items." | sonnet | haiku | one moderate signal (`summar`) against `min_moderate_signals = 2` |
| "Our service deadlocks under load ... Find it." | opus | haiku | `\bdeadlock\b` does not match "deadlocks" |
| "Design the sharding and consistency model ..." | opus | haiku | `sharding` is one weak domain with no risk cue |

## The patch

* `STRONG_PATTERNS`: `\bdeadlock(?:s|ed|ing)\b` (added beside the original, which is untouched) and the multiword
  `\bconsistency model\b` (a multiword term meets the STRONG bar).
* `SONNET_PATTERNS`: `\baction items?\b`, the second moderate signal the summarize sentence carries. **The band
  threshold is not touched**: lowering it to 1 was measured anti-predictive (see `router.py`'s notes).
* Mirrored in `classify.js` so `check-policy-parity.js` stays green.

## Observed on current `dev` (`8bf78d7` plus this change)

* Gateway suite: **1878 passed, 2 xfailed, 0 failed.** The 2 xfails are the one permanent gap (jointly constrained
  volume, which the cascade cannot see). Before the pin updates below, exactly three tests failed, and they were
  the three that pin these gaps.
* `check-policy-parity.js`: **237,600 decisions agree** across both runtimes. Node (`peek`, `policy_parity`,
  `peek_reconciliation`, `html`): **265 of 265**.
* Tests changed: `test_rubric_corpus_parity.py` (`KNOWN_DIVERGENCES` empty, agreement 16 of 16),
  `test_codex_routing.py` (the OpenAI fingerprint inherits this vocabulary, so its three pinned divergences close
  too; the test is renamed `test_all_sixteen_ported_rubric_examples_agree`), and `test_router_rubric_parity.py`
  (three strict-xfail entries removed; look-alike tests added: `deadline`, `consistency check`, `action figure`).

## What this does not claim

* **No ranking improvement.** The cascade is still AUC ~0.5 as a difficulty predictor (`router.py`'s docstring).
  These patterns fit the rubric's own sentences; a different sentence of the same shape may still miss.
* **Effect on real traffic is unmeasured.** `deadlock(?:s|ed|ing)` and `consistency model` add hard (opus) triggers,
  so they can only raise the tier on text containing them; how often that happens on real traffic was not measured.
* **The OpenAI route changes too**, for the reason above. That is a consequence the owner should weigh.

## Not verified

* CI on this PR. Mutation results are in the PR text.

## Update after PR #2 merged

PR #2 added `test_router_rubric_extras.py`, which pins the same three gaps as strict xfails. On the merged tree they XPASSed and CI went red (3 failed, 2073 passed, 2 xfailed). The three markers are removed there; the file's docstring now says none remain. Observed: that file plus `test_router_rubric_parity`, `test_rubric_corpus_parity` and `test_codex_routing` give 239 passed, 2 xfailed (the permanent coupled-volume gap) on the merged tree.
