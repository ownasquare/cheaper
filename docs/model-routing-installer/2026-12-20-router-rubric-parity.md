# Router rubric parity: what PR #2 became (2026-12-20)

PR #2 (`fix/router-rubric-parity-six`) was opened against `dev` at `8c9df97` to make six changes to
`router.py` and its JS port. While it was open, `origin/dev` landed the same changes through the
Router v2 restructure (pattern lists moved to `fingerprints_claude.py`; `router.py` builds from them),
so the PR conflicted in `router.py`, `classify.js` and `peek.test.js`. The conflicts were resolved by
**taking dev's version of all three files**, because dev's is the later and more complete
implementation. The merge result differs from `dev` in two files only.

## The six changes, and where each stands on dev

| # | Change | On dev |
|---|---|---|
| 1 | Quality floor in `decide()` | already there; unchanged |
| 2 | Routing input is `routable_text` only | already correct; the pin is now a test, below |
| 3 | No code-fence moderate signal | landed on dev (`_moderate_signals`: "THERE IS NO CODE-FENCE SIGNAL, ON PURPOSE"; `classify.js` mirrors it) |
| 4 | Tighten security patterns | landed on dev, differently: `sanitiz` is weak and only "sanitize ... input/query/..." is strong; `crypto` has its trailing boundary |
| 5 | Query-plan / performance Sonnet patterns | landed on dev, with broader shapes than the five originally specified |
| 6 | Rubric parity gate | dev has `tests/test_rubric_corpus_parity.py` (the same 16 examples, anchored to the rubric text and pinning known divergences); this PR adds `tests/test_router_rubric_extras.py` alongside it |

My own `router.py` comment inside `decide()` was dropped: the alignment board gives `decide` a single
owner, and a comment inside it is still an edit to it.

## What this PR now contains

* `cli/assets/gateway/tests/test_router_rubric_extras.py` (41 pass, 3 strict xfail). It overlaps
  dev's corpus test on the 16 examples, and adds checks dev's file does not: the source of `decide()`
  reads `routable_text(body)` and never `extract_text(` (comments stripped); a long system prompt
  cannot escalate; the fence is not a signal and a long fenced paste is one signal; each new
  query-plan pattern fires, and `N+1` is literal; the tightened security terms do not escalate on
  ordinary English but do with corroboration. Three examples remain strict xfails (summarize 6 notes;
  "deadlocks" plural; the sharding design request).
* This document.

## Adjustments made while resolving

* The slow-SQL example's strict xfail started failing as an unexpected pass: dev's patterns now cover
  it. The marker was removed, as strict xfails are meant to force.
* Two sanitize assertions (`sanitization`, `sanitized`) were dropped: dev deliberately narrowed the
  strong form to "sanitize" beside an input-like noun.
* The `\bdiagnos` pattern-shape assertion was weakened to "the medical group is non-empty": dev
  restructured those patterns.

## Open question for the owner

Whether this PR is still worth merging. Its value is the extra assertions above; its source changes
are fully superseded. Closing it is the owner's call.

## Not run

The JS suites and parity gate were not re-run on the merge result: no JS file differs from dev.
Known dev debt (Windows parity gate, Playwright a11y/perf/timezone specs) is unchanged by this PR.

## Update 2026-12-21: dev now owns the same test-file name

A later round of `origin/dev` commits (0a8449a, ca12448, 9f87e99; "rubric parity gate and the tightened cascade",
"seventh fix", "reconcile the rubric parity gate") added its own `test_router_rubric_parity.py` that
covers all 19 rubric examples. The add/add conflict was resolved by keeping dev's file at that path and
renaming this PR's version to `tests/test_router_rubric_extras.py`, unchanged apart from a header note.
All three rubric test files pass together (162 passed, 10 strict xfails). This PR is now only that
extra file and this document; its source changes were already fully superseded.
