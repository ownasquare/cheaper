# Router rubric parity: six fixes (2026-12-20)

Branch `fix/router-rubric-parity-six`, cut from `dev` at `8c9df97`. Base file blob
`cli/assets/gateway/app/router.py` = `734b952cfe22dfc23572b27cd330ab9eedb9fe23` (matches the request).

## What changed, and why

| # | Fix | State | Measurement rationale (from the file's own block comments / the rubric) |
|---|-----|-------|------------------------------------------------------------------------|
| 1 | Quality floor in `decide()` | **Already on dev, verified intact, no edit.** `floor = tier if hard else min_tier`; the requested-model cap does not lower the floor; the dollar walk-down stops at `rank(floor)`; `triage_tier == "opus"` arms `hard`. | router.py NOTE under the ceiling: lowering the floor survived mutation testing untouched (0 of 72 states differ). |
| 2 | Routing input is `routable_text` only | **Already correct.** Added a PINNED comment in `decide()` and a test that reads the code of `decide()` (comments stripped) for `routable_text(body)` and no `extract_text(`. | `routable_text` docstring: whole-conversation routing was a ratchet, 89.9% of ~47,000 calls routed opus, 2.03% saved; the human turn alone took it to 28.7%. |
| 3 | Delete the bare code-fence moderate signal and `_CODE_FENCE` | Done. `_CODE_FENCE` had exactly two references in `router.py` (definition, one use) and none elsewhere in the repo outside `classify.js`. | Rubric: "classify the task, not the formatting"; "drop the bare code-fence escalation". A fenced 4,000-char paste was one of two signals that bought the mid tier. |
| 4 | Tighten security patterns | **Partly a no-op, and one deliberate deviation** (see below). | Rubric section 3 false-positive table, re-measured against current code. |
| 5 | Five query-plan / performance Sonnet patterns | Done; `N+1` is written `\bN\+1\b` (see below). | Rubric item 5; each is one signal, so `min_moderate_signals=2` still demands corroboration. |
| 6 | `tests/test_router_rubric_parity.py` | Done. 16 rubric examples through `decide()` plus per-fix tests. | Rubric closing item 6: the two policies drifted because nothing compared them. |

Mirrored into `cli/src/peek/classify.js` for fixes 3, 4 and 5, because `check-policy-parity.js`
requires the Python and JS classifiers to agree on every probe.

## Where the request's premises did not match the file

* **`sanitiz` was in `_STRONG_PATTERNS`, not the weak security group.** Moving it to the weak
  group (needs a risk cue or a second domain) breaks the existing
  `test_quality_is_not_regressed_on_canonical_hard_requests["we need to sanitize this input
  before it reaches the query"]`, which has no risk cue. Resolution: strong pattern narrowed to
  `\bsanitiz(?:e|es|ed|ing|ation)\b` (so "sanitizer" no longer matches), and
  `\bsanitizers?\b` added to the weak `security` group, where it needs corroboration. This is the
  only one of the rubric section-3 false positives that was still live.
* **`contract`, `lock`, `diagnos` already had the boundaries asked for** (`\bcontract\b` does not
  match "contractor"; `\block...\b` does not match "clock"/"block"; `\bdiagnos` has its leading
  boundary and is a deliberate stem). No change; pinned by a test. `architecture`, `contract`,
  `lock`, `cryptocurrency` and `diagnos` do not escalate on the rubric's section-3 examples today
  because the weak/strong split already gates them. Only `crypto` got a trailing boundary
  (`cryptocurrency` no longer counts as the security domain).
* **Line numbers in the request do not match this file** (for example `decide` is at line ~621,
  not 397). The blob SHA does match, so changes were located by content.
* **`N+1` unescaped is a quantifier** (matches "N1"), so it is `\bN\+1\b`.

## The one existing test that had to change

`cli/test/peek.test.js` asserted `` '```\n' + 'x'.repeat(5000) + '\n```' `` routes sonnet
("long AND fenced is two independent signals"). That is exactly the behaviour fix 3 removes, so
it now asserts haiku, and a second assertion (`'refactor this: ' + 'x'.repeat(5000)` -> sonnet)
keeps the "two independent signals" rule covered. No Python test needed changing.

## Parity-gate result and known divergences

Sixteen examples = the rubric's ten tiered worked examples + the six section-3 ordinary requests.
(The rubric says "16 worked examples" without listing them as one set; this reading is an
assumption.) Twelve agree. Four do not, and are **strict xfails** so they stay visible and turn
red the day they are fixed. The rubric was not edited to match:

* Tier 2 "Summarize these 6 meeting notes..." (one moderate signal, needs two).
* Tier 2 "Walk through why this SQL query is slow and suggest indexes." (none of the new
  patterns match this phrasing).
* Tier 3 "Our service deadlocks under load..." (`\bdeadlock\b` does not match "deadlocks").
* Tier 3 "Design the sharding and consistency model..." (one weak domain, no cue).

## Validation

* `pytest cli/assets/gateway/tests` (via heavy-run, local): 514 passed, 4 xfailed.
* New test file run against dev's unmodified router (extracted copy): 17 failed, 24 passed, 4
  xfailed, so the new tests do detect fixes 3, 4, 5.
* `node --test cli/test/peek.test.js cli/test/policy_parity.test.js`: 118 passed.
* `node cli/scripts/check-policy-parity.js --check`: 160,740 decisions agree across both runtimes.
* Not run: the full `npm test` chain (`sync-prices`, period parity, remaining `node --test test/`
  files, CLI `--help`). Not deployed; no hosted surface involved.

## Not in this PR

`fingerprints_codex.py` and the retry-rate learning loop are the next cycle. An earlier
capability-router draft (`fingerprints.py`, `ROUTER_MODE=capability`) was set aside and is not
part of this change.
