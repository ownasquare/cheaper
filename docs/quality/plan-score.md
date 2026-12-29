# The plan score

Spec 011 ([specs/011-spend-notices/spec.md](../../specs/011-spend-notices/spec.md), FR-011 to FR-013). Code:
`cli/src/plan_score.js`, dispatched by `cli/bin/cheaper.js`. Tests: `cli/test/plan_score.test.js` with fixtures in
`cli/test/fixtures/plan_score/`.

## Why

A plan that misses success criteria or tasks costs a second round of work. The owner asked for a rating and coverage
check, with 0.80 on a scale of 0 to 1 as the line for "good enough" (2026-12-29).

## Use

`cheaper plan-score <feature-dir> [--min 0.80] [--json]` reads `spec.md`, `plan.md` and `tasks.md`. It writes nothing
and uses no network. Exit 0 means it passes (at or above the minimum and all three files exist), 1 that it does not,
2 a wrong argument, a file over 2 MB or a directory with none of the three files.

## The parts

| Part | Weight | Counted |
|---|---|---|
| A success criteria | 0.25 | `- **SC-001** ...` items with a digit or code span once ids are removed |
| B traceability | 0.25 | `- **FR-001** ...` items covered by a task (a range counts), or by a table cell whose next cell names a task |
| C acceptance scenarios | 0.15 | user stories with Given, When, Then; without story headings, whether spec.md has one |
| D files and tests | 0.25 | each `- [ ] T001` task: half for a file path, half for a test path or `Test: N/A (reason)` |
| E nothing open | 0.10 | 0 if a file is missing or a `[NEEDS CLARIFICATION` marker is outside a code span |

The total is rounded down to two decimals. Fenced code and HTML comments are not read. Findings hold a code, an id, a
file and a line; no text from the documents.

## Limits

The score shows that things are written down, not that they are right, and does not replace a review. The weights and
the minimum are `proposed`: nobody has checked them against finished work. Any word with a slash between name
characters counts as a file path (so `and/or` does). Specs written in another layout score low without being judged.

## What else it touches

The plugin's plan gate (`cli/assets/plugin/hooks/thrift.js`) runs this command and reads `--json` with
`schema: "cheaper.plan_score/1"`; a change to that shape needs the gate changed with it. Constitution principle IX
names the command. `README.md` lists it.
