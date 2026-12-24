# Generator set: spec conformance of six landed layers

**Branch**: `wt/gen-set-lanes` | **Created**: 2026-12-24 | **Status**: ready for six lanes
**Source spec (owner text)**: `docs/infra-savings/2026-12-21-gen-set-spec.md`, called "the owner spec" below; `§` means a
section of it. Code read at `6e275555` (`origin/dev`). Nothing was run: findings marked *read* come from reading the code.

## Who, why, when, where
- **Who**: the dispatcher thread starts six lanes, one per layer, and reviews their reports. Users affected: nobody until
  someone switches a layer on, because all six are off by default.
- **Why**: the owner asked for six layers with exact thresholds, guardrails and unit tests. All six exist, built by
  the all-layers thread. Four of their docs (`log_extract`, `temp_anneal`, `sub_collapse`, `tool_batch`) cite a one-line digest,
  not the owner's text, and none of the six records a rule-by-rule check against it.
- **When**: now, all six in parallel. A lane edits files only its own layer uses, so no lane waits for another.
- **Where**: this repository only. Modules in `cli/assets/gateway/app/`, tests in `cli/assets/gateway/tests/`, docs in
  `docs/infra-savings/`. No hosted environment and no deployment is involved.
- **How**: read, compare, write, land, then test. `plan.md` has the approach and owners, `tasks.md` the work per lane.
- **Owner's landing rule, verbatim**: "the minute they are done with writing source code, tests and docs, they must
  immediately commit their changes, merge to origin/dev, and only run tests after all work has landed in origin/dev, not
  before. Do not raise a PR until after source, tests, and docs are committed and pushed to origin/dev. No exceptions."

## What: scope
- **In**: for each layer, compare the module with its owner section and with §7 and §8; close gaps that fit in the lane's own
  files (source, test and doc together); record what is narrower than the owner text and why.
- **Out**: new layers, changed defaults, turning anything on, applying a temperature, executing or merging tool calls.
- **Must not be touched**: shared engines (`expr_edit.py`, `expr_expand.py`, `repeat_detect.py`, `repeat_hoist.py`,
  `sampling_plan.py`, `local_bind.py`, `tool_layer_core.py`, `const_branch.py`, `const_rules.py`, `const_eval.py`,
  `code_layer.py`), shared family tests, `LAYERS`, `FEATURES`, `apply_more`, `app.py`, `router.py`, `fingerprints_*`,
  effort code, `cli/src/peek/tagline.js`, `dashboard.html`, the alignment board.

## Current state, all six (read)
- `docs/infra-savings/2026-12-21-gen-set-survey.md` is out of date where it says no module exists and `LAYERS` is one line.
- Each layer has a module, one row in `layer_catalog.py`, a doc, a "BUILT, wired" ledger row and cases in a shared family test.
- Kill switches: `CHEAPER_LAYER_<NAME>` off, shadow or on (default off), `CHEAPER_LAYERS_DISABLE=1`, and the request header
  `x-cheaper-layers-off`.
- The four code layers (`gen_expand`, `log_extract`, `sub_collapse`, `match_simplify`) book one ledger row under their own
  name, only when the rewrite was applied and the call succeeded. Shadow books nothing. Tokens are characters over 3.5.
- **Display gap for §7, owned by the dispatcher, not by a lane**: that row's basis, `chars_over_3.5_no_tokenizer`, is missing
  from `LAYER_BASES` in `tagline.js` and from `LS_BASES` in `dashboard.html`. By reading, the tagline prints the layer's tokens with "basis not stated" and no
  dollars. Lanes repeat this in one line and do not investigate it again.
- `temp_anneal` and `tool_batch` book nothing: neither has an honest token estimate. §7 is N/A for them, for that reason.
- Every layer call is already timed: `layer_timing.py`, `GET /api/v1/layers/timing`, a 200 ms budget and a breaker.
- "The original stays in the local cache" has no route on the wire: the model cannot ask a proxy for it. The engines keep a
  bounded memo of the result. This is a recorded deviation for every layer, not a gap to close.

## Findings per layer (read, not run: the lane confirms each with a test)

| Layer | Matches the owner text | Narrower on purpose | Possible gap |
|---|---|---|---|
| `gen_expand` §1 | 5 elements expand and 6 do not (`len(vals) > limit`, limit 5) | Only as the sole argument of a builtin that reads it once, or of `str.join`, and only when shorter. A free-standing generator is lazy and single-use, so a list would change behaviour | The family test uses `range(50)`, so 5 against 6 is unpinned. A `# keep` line is honoured by the engine but untested here |
| `log_extract` §2 | Three copies stay whole; the fourth is shortened. That fits §2.3, "after ... at least three times" | Only identical calls count, and only the arguments are shortened | §2.2, "more than twice", could mean the third copy. The receiver test is "contains `log`", so `dialog.info(...)` also matches |
| `temp_anneal` §3 | Step 0.02, floor 0.1, original kept for retry | Records only. Skips when the client sent a temperature, and for `code_fix` and `code_gen` requests | `CHEAPER_TEMP_ANNEAL_FLOOR=0` plans below 0.1, but §3.3 says never. The doc calls the 6-turn threshold the owner's; §3 gives no number |
| `sub_collapse` §4 | Fewer than three accesses are left alone; `# mutable` and any store between the copies block it | The first copy must sit in an earlier statement than the other two, inside one straight run of three or more simple statements in a function, and the net gain must be 8 characters or more | The first access is wrapped as `(_sc1 := ...)`, not left as is. A change through an alias (`alias = data`, then `alias \|= {...}`) passes the guard, so a later copy could read a stale value |
| `tool_batch` §5 | Advice only; edits nothing. A pair seen dependent even once is not recommended | It counts pairs called in consecutive turns, because the gateway cannot merge calls | See the four points below |
| `match_simplify` §6 | Constant subject only; blocks under 280 characters (80 tokens) skipped; other patterns left alone | Single literal and `_` patterns; `\|` belongs to `match_const_simplify` | The floor applies to the whole code block, not to the match statement. Behaviour with both rows on is untested |

`tool_batch`, possible gaps:
1. Values under 3 characters are ignored, so a call that uses id `7` from the previous result counts as independent.
2. Only the call just before is compared. After a turn with calls A1 and A2, a call that depends on A1 counts as independent.
3. A new user message between two calls is not noticed, although such calls could never have shared a turn.
4. §5.2 rests on pairs called *together*. Pairs in one turn are never counted, and the event says how many kinds qualify, not
   which pair was recommended.

## Requirements
- **R1 Conformance record.** The layer's doc gains a "Spec conformance" table: one line per rule in its owner section, §7 and
  §8, marked `conforms`, `narrower` (with the reason), `fixed` or `gap outside this lane`, each naming a test or a code line.
- **R2 Spec tests.** `tests/test_<layer>_spec.py` holds the unit test the owner asks for in the layer's guardrails, tests at
  the exact thresholds, and one test for each question in the lane's task group. Every "nothing changed" assertion has a
  partner case that does change.
- **R3 Kill switch.** Unset, `off`, `CHEAPER_LAYERS_DISABLE=1` and the header naming the layer each return the caller's own
  body object, no context and no event. The same body in `shadow` does record an event.
- **R4 Latency.** p95 added time is measured with the memo cleared before each call, over at least 200 calls, and written in
  the doc with the input size and the machine. Over 200 ms at 20,000 characters (`temp_anneal`: 100 turns; `tool_batch`: 500
  call pairs) means `LANE OPEN`. Over it only at the largest size is a reported gap. No wall-clock assertion is committed,
  because shared machines would make it flaky.
- **R5 Savings.** Code layers: through `more_layers.apply_more` with the layer on, a successful call books exactly one row
  under the layer's name with `tokens_avoided` above 0; shadow books none. Planner and advice layers book none.
- **R6 Failure modes.** A body of the wrong shape, code that does not parse and a block over 60,000 characters (for
  `tool_batch`, more than 2,000 tool blocks) come back unchanged with a counted skip. Nothing raises.
- **R7 Privacy.** A marker string placed in the request appears in no event. Tool names are logged only as a digest.
- **R8 Pinned behaviour.** Before changing source, the lane reads the family-test cases for its layer. A change that
  contradicts one of them, or needs a file from "must not be touched", is written down and reported, not made.
- **R9 Same defaults.** The layer stays off by default; its catalog `id`, `kind` and `group` do not change.

## Acceptance criteria
1. Each doc's "Spec conformance" table covers every sentence of the layer's design and guardrails sections, §7 and §8 (R1).
2. `test_<layer>_spec.py` and the layer's family test pass at a commit that is on `origin/dev`; the pytest summary line is
   quoted in the report (R2, R3, R5, R6, R7).
3. The new tests can fail: with the pre-lane module, or with one named guard line broken, a named test goes red (R2).
4. The doc states the measured p95 (R4).
5. `git diff --name-only` for the lane's own commits lists only the four allowed files (R8, R9).

## Definition of done
Source, test and doc are on `origin/dev` and read back; the tests ran after that, at that commit; the doc's "Tests" section
says what ran in place of "not yet run"; gaps outside the lane are listed in the doc and the report; the lane's worktree is
removed; the report starts `LANE DONE` or `LANE OPEN` and names what was not verified. Correct source with no change is a
valid result: the lane then lands the test file and the doc.

## Risks and rollback
- A stricter guard means fewer rewrites, so a lower estimated saving. That is acceptable: a wrong rewrite is worse.
- Other sessions work in the same engines and family tests. The new test file per lane avoids that conflict.
- Rollback: revert the lane's commit. No data, setting or default changes, so nothing else needs undoing.

## Not verified
No test was run for this spec. Not read: `match_const_simplify.py`, `const_branch.py`, `const_eval.py` and
`text_edit.py`. No saving on real traffic is known for any of the six.
