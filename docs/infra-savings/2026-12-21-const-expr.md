# const_expr: Repeated constant-expression references

Written 2026-12-21, revised 2026-12-24 (spec audit). Spec: `2026-12-21-concat-set-spec.md` section 2 (the owner's `concat set`).
Module: `cli/assets/gateway/app/const_expr.py`. Detector and engine: `repeat_pydetect.py`, `repeat_hoist.py`
(`2026-12-21-repeat-pydetect-engine.md`). There is no arithmetic evaluator: expressions are compared as `ast.dump` text and never
computed (`const_eval.py` is not used). Catalog row: `layer_catalog.py`.

## What it does and why

A numeric constant expression of 12+ characters (`60 * 60 * 24 * 365 * ...`, maximal only, never inside an f-string) repeated across
the python blocks of one request is sent in full every time. From the fourth copy on it becomes
`SECONDS_3 = ...  # same value as SECONDS_0 above` (label: the assigned name, else the first 24 characters of the expression).

## Spec requirements

| Requirement | Result | Proof (`test_const_expr.py` unless said) |
|---|---|---|
| Track pure constant expressions repeated more than three times | met | `..._becomes_exactly_this_reference...`, the threshold case of `test_cases_that_must_be_left_alone` |
| Session-level table sent once | N/A: every request re-sends the whole history and the model cannot ask a proxy for a table; the reference in the same request is the legend | survey section 2 row 2 |
| Later occurrences replaced with short references | met | the same exact-output test |
| Full expressions remain in the local cache | N/A: no wire path; the first three copies stay in the request itself | exact-output test |
| Unit test: repeated replaced, unique left full | met | here and `test_repeat_text_layers.py` |
| Extractions logged with tokens saved | met | `..._booked_under_its_own_name...`: event layer `const_expr`, net of the added comment |
| Kill switch | met | `test_every_kill_switch_leaves_the_request_alone` |
| Added p95 latency under 200 ms | met by a work budget, see below | `..._work_budget_are_read` pins the bound; the timings below are a measurement, not a test |
| Savings separate from routing savings | met: `layer_events` row under `const_expr` with an estimate basis | same event test |
| No routing, fingerprint or effort edits | met: only this module, its test and this doc | `git diff --stat` |

## Guardrails

- Python-fenced blocks of system and USER text only, never a `tool_result`, assistant turn or thinking block.
- A copy whose line does not end after it (a call argument, a `;`) is left alone, as is a replacement that would not be shorter.
- A name is quoted only if every earlier binding of it is that same expression. **Fixed 2026-12-24:** the shared engine compared only
  candidate expressions, so after `SECONDS_0 = 5` a later copy still became "same value as SECONDS_0 above". Any earlier `=`, `+=`,
  `for`, `del`, `def`, `class`, `import`, parameter or walrus binding of the name now leaves the copy in full.
- Only the first 80,000 characters of python in a request are read (`request_budget` counts skipped blocks). The cut depends only
  on earlier text, so output stays prefix-stable.

## Kill switch

`CHEAPER_LAYER_CONST_EXPR` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE (characters over 3.5).

## Latency (measured 2026-12-24 on the owner's Mac, cold memo, load average about 37, not a CI host)

| Python characters | p50 before the budget | p50 with it | max with it |
|---|---|---|---|
| 15,500 | 30 ms | 24 ms | 28 ms |
| 61,600 | 105 ms | 93 ms | 101 ms |
| 127,000 | 187 ms (max 259) | 114 ms | 117 ms |
| 257,800 | 454 ms (max 626) | 114 ms | 117 ms |

Nine runs per size, so these are p50 and max, not a p95. The other five layers on this engine have no such budget (unmeasured).

## Measured ceiling

Over the 896 tracked `.py` files of this repository (9.4 M characters): 137 candidate expressions, **0** groups repeated four or more
times in one file, **0** characters removed. Real traffic is unmeasured. Expect close to nothing.

## Boundaries and known gaps

- `const_fold` runs first (position 28 of `RUN_NAMES`, this layer 66) and folds the same expression to its value: with `const_fold`
  on, this layer found 0 edits on a five-copy case. It only adds something while `const_fold` is off.
- `const_table` covers literal containers and long strings, not arithmetic. It uses the same labelling and has the same
  rebound-name weakness this layer fixed; it was not changed here.
- Bindings in blocks that do not parse, or in non-python text, are not seen. A model that copies a `...` line into a file would break
  that file: the usual risk of this family, unmeasured.

## Proof so far (2026-12-24)

At `43fc03b3`, Python 3.11.9 on a remote host, with a stand-in for `pytest.mark.parametrize` because that host has no pytest:
`test_repeat_text_layers.py` 98 passed; `test_const_expr.py` 25 passed, 1 failed (the test expected the wrong estimator; corrected
in the next commit and not yet re-run). Removing the rebound-name guard turned both rebinding tests red; removing the work budget
turned the budget test red. **Not obtained:** a real pytest run (the local run waited 30 minutes on memory pressure and never
started) and the other `features` / `more_layers` importer tests.

The gateway's minimum Python is not documented. This module, like `text_edit.py` and `const_scope.py`, names `ast.MatchAs`, which
needs 3.10.

## Touches

`const_expr.py`, `tests/test_const_expr.py`, this doc. Other tests of this module: `tests/test_repeat_text_layers.py`.
