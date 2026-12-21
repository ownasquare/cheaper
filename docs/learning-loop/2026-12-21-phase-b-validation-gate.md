# Learning loop, phase B: the validation tooling (2026-12-21)

Branch `feat/learning-loop-phase-b`, **stacked on `feat/learning-loop-phase-a` (PR #13)** because the
report reads the table phase A writes. Implements the offline half of phase B in
`docs/learning-loop/2026-12-20-retry-rate-learning-loop-design.md` sections 8 and 10. Read-only; changes
no routing and no database.

## State today, plainly

**There is nothing to validate yet.** PR #13 is not merged, the seam patch is not applied, nothing sets
`ROUTER_LEARNING`, and no `learning.db` exists on this machine. This PR delivers the tooling and proves it
on synthetic databases. It does **not** say anything about whether the re-ask proxy works, and the gate may
yet say it does not.

## What ships

| File | What |
|---|---|
| `scripts/learning_report.py` | `report`, `template`, `gate`. Opens the database `mode=ro`; cannot write. |
| `cli/assets/gateway/tests/test_learning_report.py` | 40 tests, known-answer, hand-computed. |
| this document | runbook, limits, errata |

It lives in `scripts/` beside `traffic_analysis.py` and is not shipped in the gateway package.

## Runbook (the owner's steps)

1. **Collect.** The decide-path owner applies `2026-12-21-learning-seam.patch` (PR #13), then
   `ROUTER_LEARNING=record` on the gateway. Let real traffic accumulate (design section 10: "N weeks").
2. **Gate item 1, coverage.** `python3 scripts/learning_report.py report`. A turn counts only once it is
   older than 24 hours (it has had its chance to be followed). Needs at least 100 settled turns for any
   verdict. Bar: 50% of settled turns have a successor.
3. **Gate item 2, agreement with you.** `learning_report.py template --n 100 --out turns.csv --key-out
   key.json`. `turns.csv` lists 100 turns by id and **when** the turn and its successor happened, with the
   served model, and **never the similarity** (a labeller who sees the proxy agrees with it). For each row
   put `reask`, `accepted` or `unsure` in `label`. **Do not open `key.json`**: it holds which rows came
   from the high-similarity stratum.
4. **Judge.** `learning_report.py gate --labels turns.csv --key key.json`. Prints each threshold's agreement
   with a 95% interval, the cross-fitted figure, and `phase_c_may_start`.

## The labelling problem (a decision for you)

The database holds **no prompt text**, deliberately (phase A). So step 3 asks you to find each turn in your
own history by the timestamps and decide whether the next turn was a re-ask. That is 100 judgements made
from memory of your own sessions, and it is the weakest link in this whole gate. Two ways to make it
cheaper, **neither built, because both change what phase A promised**:

1. **A temporary plaintext sample mode:** the gateway keeps the text of a small random sample of turns on
   disk, for you to read while labelling, then deletes it. Strictly more private data than phase A holds.
2. **Label from the harness transcripts.** Not built: raw session history can replay credential-bearing tool
   output, and the workspace rules forbid reading it except through a named, tested sanitizer.

I took neither. Say if you want either one.

## What the tool refuses to overclaim

* **Stratified sample, re-weighted.** Re-asks are rare, so half the 100 come from `sim_next >= 0.5` and half
  from below. The key records stratum sizes, and `gate` weights by them so the agreement is for the
  population, not the sample. Hand-checked: 9 of 10 high and 10 of 10 low, population 100 and 900, gives
  0.99 weighted against 0.95 unweighted.
* **Cross-fitted threshold.** The best threshold is chosen on the same labels it is scored on, so the
  in-sample figure is optimistic. `gate` also chooses a threshold on half the labels and scores the other
  half, both ways; a PASS needs both figures at 85%. With about 50 labels per half this is noisy, and the
  tool says so.
* **Enough of each class.** At least 100 labelled turns and at least 20 non-unsure of **each** owner class,
  else `INSUFFICIENT_DATA`. A sample with 10 re-asks cannot test whether the proxy finds re-asks.
* **Items 3 and 4 are never reported as passing.** See the erratum.

## Erratum to the design: the gate was one list but two phases

Section 8 lists four items as one gate that must pass "before anything influences routing". Items 3 (the
holdout effect) and 4 (an offline price check of the would-be floor) cannot be computed in phase B: item 3
needs the randomized arm that **phase C** creates, item 4 needs the floor that **phase D** creates. Read
literally the design is circular (phase C needs the gate; the gate needs phase C's data). The tool resolves
it this way and says so in its output: **items 1 and 2 gate phase C; items 3 and 4 gate phase D.**

## A finding about item 1

Every conversation's last turn can never have a successor, so coverage is mostly the share of turns that
are not last turns. One-shot calls and sub-agent runs are single-turn conversations: of the 645,014 rows in
the existing event store, 53% were sub-agent rows. So item 1 may fail for a structural reason (the bar) and
not because the proxy is poor. The report states the share of single-turn conversations and the share of
settled turns that ended a conversation next to the verdict, and leaves the call to you.

## Validation

* 40 tests pass. They cover read-only behaviour and the missing-database error, the Wilson interval, every
  branch of the coverage verdict (pass, fail, exactly at the bar, too few turns, empty), settling, the sweep
  counts with an inclusive boundary, the histogram, cell minimums, the template (blind, stratified,
  deterministic, empty), label parsing, the gate (perfect agreement, disagreement, too few labels, a rare
  class, unsure, unknown ids, stratum weights, the cross-fit), the phase gate, the CLI round trip, and one
  test that fills the table through the real `observe_request` so phase A and phase B cannot drift apart.
* Ten deliberate breaks in a scratch copy, **all caught by a named test**: the coverage denominator, the
  bar's boundary, the sweep boundary, the template exposing the similarity, an unstratified template, weights
  ignored, `unsure` counted as accepted, the verdict ignoring the cross-fit, items 3 and 4 reported as
  passing, and the database opened read-write.
* Not verified: any behaviour on real data; that a 16-slot sketch separates re-asks from follow-ups; the
  effective-sample-size interval for weighted agreement (a standard approximation, not checked against an
  exact method); CI on this branch.
