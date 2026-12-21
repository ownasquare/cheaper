# dead_branch: step zero, boundary and measured ceiling (no layer code)

Written 2026-12-21 against `origin/dev` `1df0129`, branch `claude/layer-dead-branch-0a22cd`. Spec:
`2026-12-21-dead-branch-set-spec.md` section 1; survey: `2026-12-21-dead-branch-set-survey.md` (sections 2, 5 point 1).
**observed** = read or run in this session; **inferred** = not checked; **unmeasured** = the data cannot answer it.

## 0. Result up front

**No `dead_branch.py` is built.** No `Feature` row, no `layer_kit.LAYERS` name, no `apply_more` stage, no `app.py` patch.
The survey's own rule applies ("a layer whose ceiling is near zero ends at a doc"), and here the ceiling is zero.

- **What is left after the siblings is nothing sound (observed).** The one ground that no sibling's code covers is an
  `if <literal>:` that has an `else` or `elif`, and `while <false literal>:`. Over **3,585 real Python files and about
  9.06 million tokens** (chars / 4) there are **0** of the first and **2** of the second, and both are the stdlib's
  `while False: yield None` generator idiom (`_collections_abc.py`, 259 and 312), which it is **unsound to remove**
  (section 4). **0 of 3,585 files** clear a net-positive gate (25 tokens after a 20-token marker). Counting names bound once to a
  literal as constant, 2 do, and both are flag names, which the survey excludes (section 3).
- **The survey's boundary reading is half right (observed).** "Reachability" (code after `return`, `raise`, `break`,
  `continue`, and `if False:` with no else) is `dead_code`'s, not left over; and `partial_eval` removes **no** branch (it
  folds integer expressions and says "not a dead-branch or import remover"). Section 2 has the table.
- **A finding for the `dead_code` owner (observed, section 4):** its draft at `34dd89e` strips a `yield` that follows a
  `return`, so the copy the model is shown no longer matches a generator function (nothing executes; the file on disk is
  untouched). Not applied; reported. Also: `cf_flatten`, `ternary_flat` and `bool_simplify` defer constant conditions to
  `dead_branch`, so no lane owns them in code now.
- **Unmeasured:** how much code reaches a model in a `tool_result` versus user text, and whether a later `tool_use`
  needs text that exists only in a removed arm (section 5). Neither can change the ceiling, which is zero for all code.
- **Reopen** only on a corpus that shows 1% or more of files clearing the gate (section 8).

## 1. Insertion point (observed, `origin/dev` `1df0129`)

- `more_layers.apply_more` (line 108): `modes` is built at line 115, `sink = _Sink(...)` at 123, `cur, ctx_h, ... = body, None, ...`
  at 124, and the hoist/delta block starts at 134. A `dead_branch` stage would sit between 124 and 134, after
  `dead_code` and before `comment_strip`, hoist and delta (survey section 3). Not written.
- `layer_kit.LAYERS` (lines 43 to 55) is now eleven names, one per line; `layer_mode()` returns `off` for any name not in
  it. `LATENCY_BUDGET_MS = 200.0` is at line 62. Nothing here is edited.

## 2. Boundary against the siblings (observed)

| Sibling | State read | Ground it takes | Left for `dead_branch` |
|---|---|---|---|
| `dead_code` | worktree `layer-dead-code-c6128b`, 4 commits `5acfb32` to `34dd89e`, no PR | in the `tool_result` of a whole-file `.py` Read: statements after `return`/`raise`/`continue`/`break`; `if False:`/`if 0:` with no else; unused imports. Its own ceiling: 0.000% on this repo | nothing |
| `partial_eval` | PR 47, module 611 lines | folds pure integer expressions in user fences; its docstring: "Not a dead-branch or import remover (sibling `dead_code` owns that)". Ceiling 0.002% to 0.005% | nothing (it removes no branch) |
| `const_fold`, `cf_flatten`, `ternary_flat`, `bool_simplify` | boundary docs on `origin/dev`, no code | constant expressions, conditions and ternaries; each describes constant conditions as `dead_branch`'s ground. `cf_flatten`: 0 sites in this repo, 85 in the stdlib, all test code. `ternary_flat`: 0 and 30, parser fixtures | the same zero, measured again below |
| `const_prop` | PR 75, 521 lines, ceiling about 0.1% | names bound once to a literal, in pasted code | `if FLAG:` after propagation, not a branch remover |

**The survey's reading, corrected:** "the constant-condition half duplicates `partial_eval` and `const_fold`" is wrong in code
(`partial_eval` takes no branch), and "reachability remains for you" is wrong too (`dead_code` has it). What no sibling
covers is `if <literal>` with an `else`, `elif <literal>`, and `while <false literal>`. That is small, and section 3 shows
it is empty.

## 3. Measured ceiling (observed, `scripts/dead_branch_ceiling.py` on this branch)

Method: stdlib `ast` over `*.py` source, vendored and test directories skipped, one pass per file, a dead region is never
searched again so nothing counts twice. Counts and sizes only; no path or text is printed or stored. Tokens are chars / 4,
low on purpose. A file counts as a hit only when its residual saves 25 tokens after a 20-token marker.

| Corpus | Files | Tokens | `const_if_else` | `while_false` | `after_terminator` | `false_if_no_else` | `name_bound_once` | Hits |
|---|---|---|---|---|---|---|---|---|
| this repo (non-test) | 99 | 462,609 | 0 | 0 | 0 | 0 | 0 | 0 |
| CPython 3.11 stdlib | 656 | 2,691,161 | 0 | 2 (11 tokens) | 0 | 0 | 21 (279 t) | 0 |
| pip and setuptools | 705 | 2,000,448 | 0 | 0 | 1 (10 t) | 0 | 3 (702 t) | 0 |
| `local-coding-agents` | 1,461 | 1,206,317 | 0 | 0 | 0 | 0 | 0 | 0 |
| `warrior-army-core` | 102 | 178,705 | 0 | 0 | 0 | 0 | 0 | 0 |
| `fortune-media-empire` | 298 | 1,049,161 | 0 | 0 | 0 | 0 | 0 | 0 |
| `beladed-developer-tools` | 264 | 1,471,373 | 0 | 0 | 0 | 0 | 0 | 0 |
| **all** | **3,585** | **9,059,776** | **0** | **2** | **1** | **0** | **24** | **0** |

Not parsed, counted: 73 files with a syntax error (72 in `local-coding-agents`), 8 over the 200,000-character cap. Counting names bound once to a literal as constant (the survey's wider
definition), 2 of 3,585 files clear the gate, both flag names (section 4).

- **Instrument checks.** A planted fixture with one of every category passes in the tool's own `--selftest` (and a test
  proves the selftest fails when the classifier is blind). An independent `grep` for `if|elif` on a literal outside test
  directories finds 3 lines in this repo (all in the tool's own fixture) and 1 in the stdlib (`doctest.py:2583`, inside a
  string), 0 elsewhere; the AST count of `const_if_else` is 0 in every corpus, which agrees. `cf_flatten` independently
  found 85 literal-condition sites in the stdlib, all in test code, which these runs skip by design.
- **What a naive "constant" would have hit.** Branches guarded by `TYPE_CHECKING` (67), `sys.version_info`/`sys.platform`/
  `os.name` (426) and `__debug__` (19) are not constant for every reader. The stdlib's 213 and pip's 211 version and
  platform guards are 1.5% and 1.7% of their tokens, about 75,000 tokens in all: about 75 times what `name_bound_once`
  could ever remove (981 tokens, 0.011%). The survey's exclusion list is what keeps the layer from deleting code the reader needs.
- **JavaScript and TypeScript (no parser in the tree, so out of v1).** A grep for `if (<literal>)` outside tests and
  vendored folders: 0 lines in this repo's 102 JS/TS files and in `beladed-corporate-react` (about 13,500) and
  `beladed-live-react` (about 3,400); 60 in `local-coding-agents`, 49 of them under `artifacts/` (generated build
  copies) and `docs/implementation`, the other 11 not located. Shapes were not inspected.

## 4. Premise checks and soundness traps (observed unless marked)

| Premise (survey 5, point 1) | Result |
|---|---|
| Python only, stdlib `ast`; no JS or TS parser | **Holds.** `ast` is in the stdlib and parsed 3,585 of the 3,658 files it tried (72 of the 73 failures are in one repo); no JS parser is in the tree. Other languages end at the grep count in section 3. |
| "Constant false" is a literal or a name bound once; never `TYPE_CHECKING`, `__debug__`, `sys.version_info`, `sys.platform`, a flag name | **Holds, and it is what decides the ceiling.** Literal: 0. Name bound once: 24 constructs, 981 tokens, 0.011%, and the survey excludes flag names; with those counted, 2 files clear the
  gate, `pip/_vendor/__init__.py` (`DEBUNDLED = False`, one 656-token block) and `idlelib/colorizer.py` (`DEBUG = False`, 15
  one-line arms), both flag names. The guards it excludes are about 75 times larger (section 3). |
| A removal shifts line numbers: a marker costs tokens, nothing leaves a gap | `dead_code` keeps every surviving line's own number and adds one marker (its doc: about 34 tokens, break-even about 60 removed tokens per file). **No file in 3,585 holds 45 tokens of literal-condition residual (25 net plus a 20-token marker).** The marker alone ends it. |
| Skip under 150 tokens, on a parse failure, or at a bound | Moot: nothing to skip. 73 files do not parse and are counted, not hidden. |
| Latency under 200 ms at p95 (measured with `layer_kit.timed`) | **The analysis would fit:** `classify` over 3,086 parsed files (stdlib, pip and two repos) is p50 0.49 ms, p95 5.5 ms, max 49.3 ms. This is the offline tool, not a layer on the request path. |

**Removing a dead arm is not always inert (observed by running it; pinned by `SoundnessTraps` in the test file).**
1. A `yield` in code that never runs still makes the function a generator. The stdlib uses it on purpose:
   `while False: yield None` in `_collections_abc.py` (`__iter__`, `__reversed__`), the only two residual hits. Remove it and the
   function returns `None` instead of an iterator.
2. A dead assignment still makes its name local. `x = 5`, then `def f(): if False: x = 1; return x` raises
   `UnboundLocalError`; with the arm removed it returns 5.
3. Inferred, not run: a `global` or `nonlocal` declaration, an `import`, a `def` or a `class` in a dead arm bind or declare
   names the same way.
So a sound remover must refuse any arm that holds a yield, a binding or a declaration. That stricter rule only shrinks
the zero above.

**Finding for the `dead_code` owner (observed; not applied, the layer is theirs).** I ran a copy of `dead_code.py` at
`34dd89e` (from `git show`, in a scratch folder; the worktree was not touched):
`_analyse("import os\ndef g():\n    return\n    yield\n")` returns `ok` with range `(4, 4)`, so the `yield` is stripped and
`g` stops being a generator (`list(g())` becomes `list(None)`, a `TypeError`). `_analyse("def f():\n    if False:\n        x = 1\n    return x\n")`
returns `ok` with range `(2, 3)`, which removes the binding. The re-parse check passes both, because both results are
valid Python. Suggested guard: leave an arm or tail that contains `Yield`, `YieldFrom`, `Global`, `Nonlocal`, an import or
a name binding. Its `on` mode touches only the first whole-file read, which limits exposure and does not make the strip sound.

## 5. Code in `tool_result` versus user text, and quote-back (unmeasured)

- **Not measurable from the ledger.** `scripts/traffic_analysis.py` projects tokens and prices per call and no block type
  or content; the writer refuses a prompt fragment (the `partial_eval` doc, section 0, reads the same projection).
- **Not measured from transcripts.** The secret-safe rule allows raw session history only through a named, tested
  sanitizer that discards tool-output bodies; this question needs the bodies, and the one named sanitizer
  (`claude-session-triposcope.py`) discards them, so it cannot answer it. I wrote none. The `partial_eval` lane stopped at
  the same line.
- **No shadow counter exists to ask live traffic**, because no layer was built.
- **An unmerged lead, not run:** `scripts/tool_result_share.py`, an untracked 277-line file in the `nonllm-compress` worktree.
  Its docstring says it is a sanitizer over `~/.claude/projects` transcripts that emits only counts, sizes and tool names, with
  canary tests. It reports `tool_result` sizes by tool, so it could bound how much arrives as a Read result. It cannot say
  whether a result is code, what user text holds, or whether a model quotes a removed arm. Not landed, so not relied on.
- **Structure, observed in this harness** (`dead_code` step zero): a Read comes back as a numbered listing and an Edit copies
  `old_string` from what was shown, so a removed arm that the model later quotes breaks an exact match and the retry costs
  more than the saving. That risk is real and unmeasured.
- **Why it does not change the result:** the ceiling is zero for all Python code, however much of it a model sees and in
  whichever block. The default scope the survey proposes (user text and `system`) therefore does not need to be chosen.

## 6. Tests and mutation check (observed)

- `cli/assets/gateway/tests/test_dead_branch_ceiling.py`: 23 tests, plain `unittest` so both runners collect it. Run directly
  with the stdlib runner: 23 OK. Under pytest 9.0.2 through `heavy-run --remote-only` on the FMP host at commit `31d7bd3cdc`
  (Python 3.11 framework path, explicit test path; this doc was the staged tree's one local change): `23 passed in 0.07s`,
  exit 0, record `/Volumes/Harness-Cache/harness/heavy-run/runs/20261221T033343-35547`. An earlier run at `ed1b9424ff`
  passed 22 of 22, before the second hit gate and its test were added.
- `scripts/dead_branch_ceiling_mutants.py`: the control runs 23 tests clean, then 16 one-line mutants (arms swapped, a
  terminator dropped, `while True` counted, a rebound name taken for a flag, `TYPE_CHECKING` unrecognised, the dead tail
  searched, the marker made free, test directories walked, syntax failures uncounted, an empty corpus passing, a selftest
  that cannot fail, `not` of a literal ignored, the newline uncounted, `if False` without else treated as residual,
  nested statements unvisited, flag-guarded arms left out of the wider gate). **16 of 16 are killed by the test named for each.** Each mutant's old text occurs exactly once.
- The spec's unit test ("a constant-false branch is removed and a live branch is preserved") has nothing to test: no
  remover exists. The tests that stand nearest are the two polarity tests (the dead arm of `if False ... else` is the body, of
  `if True ... else` the else arm) and the planted fixture.
- Kill switches (env, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`), a `Feature` row and p95 on the request path:
  N/A, no layer. `layer_mode()` already returns `off` for a name not in `LAYERS`, and none was added.
- Tokens and dollars: nothing is logged, so nothing is valued; `record_layer_event` is not called.

## 7. Not verified

- Reach: how much Python a model reads in this harness, in which block, and how often a model quotes back text from a
  removed arm (section 5).
- Real traffic. The corpora are linted libraries and this owner's own repos, which are cleaner than a legacy codebase; a
  corpus that is not cleaner is the one case where the answer could differ.
- Code under test directories (skipped here; `cf_flatten` found 85 literal conditions in the stdlib's tests) and any
  language but Python.
- Tokens are chars / 4, not a tokenizer; dollars are not computed.
- Names bound once inside a function. `_flags` reads module-level bindings only, so a function-local `flag = False` followed by
  `if flag:` (the survey's "same block" form) is not counted. Conditions built from several parts (`if 0 and x`) are the
  `bool_simplify` and `const_fold` ground and are not counted either.
- The 11 of 60 JS matches in `local-coding-agents` that were not located, and the shape of the other 49.
- `dead_code`, `partial_eval`, `const_prop` and the docs were read at the commits named; any of them may have moved since.

## 8. What would reopen it

Run `python3 scripts/dead_branch_ceiling.py --corpus <label>=<dir>` on a corpus the owner expects a model to read. Reopen
only if 1% or more of its files clear the net gate in `const_if_else` plus `while_false` (the "hits" column; the `with names bound once` line adds flag-guarded arms, which the survey still excludes), and only
after the `dead_code` owner decides whether branch removal stays in that lane. A future builder keeps these constraints:
Python only through `ast`; refuse an arm that holds a yield, a binding or a declaration; never treat `TYPE_CHECKING`,
`__debug__`, `sys.version_info`, `sys.platform` or a flag name as constant; memoize by content hash so the cached prefix
never moves; and give up on a parse failure or a bound. "The original remains in the local cache" has no wire path (the
model cannot ask a proxy for anything), so it is a measurement aid, not a recovery.

## 9. Files, scope and process

In the PR: this doc, `scripts/dead_branch_ceiling.py`, `scripts/dead_branch_ceiling_mutants.py` and
`cli/assets/gateway/tests/test_dead_branch_ceiling.py`. Not touched: `layer_kit.py`, `features.py`, `more_layers.py`,
`app.py`, `router.py`, `fingerprints_*`, effort code, `cli/src/peek/tagline.js`, `dashboard.html`. The lock-step ran as
survey, plan, implement (the measurement tool), test and mutation; reviewer, `qa-runner`, `reviewer-qa`, UAT, auditor
and the account team read are N/A here, recorded in the board's Process deviations table.
