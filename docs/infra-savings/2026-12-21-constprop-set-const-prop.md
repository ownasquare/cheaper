# Layer 1 of the constprop set: `const_prop` (local constant propagation)

Step zero written 2026-12-21 on `origin/dev`, before any code. Spec:
`2026-12-21-constprop-set-spec.md` section 1. Survey: `2026-12-21-constprop-set-survey.md` (sections 2 to 4).
**observed** = read or run in this session; **inferred** = not checked. A grep that matched nothing is written
"my grep did not match". Sections 0 to 3 are the step-zero result (first written in commit `c4d56b4`, before any
code); sections 4 to 7 were written after the code and the tests.

## 0. Result up front

- **Not a duplicate of `partial_eval` v1, so a substitution pass is built.** Observed first in its worktree
  (`layer-partial-eval`: one doc commit `ac2f737` and then-uncommitted code) and again in PR 47 (open, branch
  `wt/layer-partial-eval`, head `cee3621`): the module says it folds "each maximal, pure integer-literal
  expression", and is "not an assignment eliminator, no names, no calls, no attribute access, no floats, strings
  or comparisons in v1". `_ev` evaluates only `Constant`, `UnaryOp` and `BinOp`. The PR's added lines hold 0
  `ast.Name` and 0 `ast.Assign` (positive control, same command: 3 `ast.Constant`), so a `Name` is never read and
  a literal is never substituted into a later use.
- **`const_fold` is expression-only by its spec** (import-prune spec 4.2: "pure constant sub-expressions").
  Its code is not on disk: `claude/ip-const-fold-88f52d` is 0 commits ahead of `origin/dev` with a clean tree,
  I found no other worktree for it, and `gh pr list --state all` shows no PR for it (the only fold or const match
  in the title or branch is #51, "constrained decoding"). Its state beyond that is **unverified**.
- **The two compose by stage order, not by import.** `const_prop` runs first and turns `X * 2` into `30 * 2`;
  the evaluator slot (`partial_eval`, else `const_fold`) then folds `60`. `const_prop` evaluates nothing
  itself, so it needs no evaluator import and nothing unmerged is used.
- **The ceiling is small and sits in the wrong place.** Over this repo's 114 tracked Python files, treating each
  whole file as one block with every scope visible (the best case), the substitutions that shrink by
  `est_tokens` save **571 estimated tokens of 612,282 (0.093%)**. **All 571 are module-level names. Function-local
  names, the only class a fragment could prove single-bound, save 0.** Section 3 has the numbers and the method.
- v1 is kept narrow on purpose: same ground as `partial_eval` (fenced Python in a user `text` block, in a
  message that classifies as explain, summarize or review), never a `tool_result`, never deletes the
  assignment, off by default, `wired=False`. Whether it is ever worth wiring is the owner's call after the
  shadow counters (section 7).

## 1. Boundaries with siblings (read-only, 2026-12-21)

| Sibling | Their ground | Mine | Collision |
|---|---|---|---|
| `partial_eval` (layers-c, `local_5c6f550b`) | Pure integer-literal expressions in fenced Python in user text; a verify gate; no names, no assignment removal | Substituting a literal for a `Name` that has one binding | None in v1. If their later versions add names, theirs wins by the earlier-spec rule and this layer folds into it |
| `const_fold` (import-prune, `local_93798b1f`) | Pure constant sub-expressions (spec 4.2), code not on disk | Same as above | None by spec. Strict duplicate of `partial_eval` per the import-prune survey, so I do not import it |
| `dead_code` (`local_84856826`) | `tool_result` of whole-file `Read`: code after a terminator, `if False`, unused imports | Never `tool_result` | Disjoint by location |
| `fmt_simplify` (this set) | Format strings whose arguments are literals | Bare name uses, f-strings skipped | Disjoint: a use inside an f-string is left alone here |
| `var_elision`, `type_strip`, `docstring_compress` | Annotations, docstrings, unchanged variables | None | They run after mine and see my output |

One parser, one run-finder: `fmt_simplify` shares the `ast` walker with this layer. Neither exists on `origin/dev`,
so the later thread imports the earlier one's function; nothing is imported today.

## 2. Premise checks (survey section 4)

| Premise | Result |
|---|---|
| "A fragment cannot show a name is unreferenced outside the block" | **True; v1 never deletes the assignment.** The saving is per use only. |
| "The original stays in the local cache" | **No wire form.** The gateway has no tool loop and no route the model can call, so the original cannot be fetched. The guarantee is replaced by scope: only blocks the model is unlikely to edit by exact match (next row). |
| Exact-match edits (survey 4, "code the model must quote back") | **Never a `tool_result`.** A harness copies `old_string` from what the model was shown, so a file read must stay byte-identical. User-text fences only, and only in a message whose own prose classifies as explain, summarize or review. Line-number prefixes of `Read` output never arise. |
| Prefix stability | The output is a pure function of the block text (memo by SHA-256, bounded). No clock, no counter, no later turn. |
| Replace only when shorter by `est_tokens` | **Yes, per use:** `est_tokens(len(name)) > est_tokens(len(literal))` and at least 2 characters shorter. `TIMEOUT` to `30` shrinks; `DEFAULT_GREETING` to a 40-character string does not. |
| Scope hazards | `global`, `nonlocal`, a name bound twice (loop, branch, augmented assignment, `del`, walrus, `for` target, `with`, `except as`, import, `def`, `class`), comprehension and class scopes, `exec`, `eval`, `globals()`, `locals()`, `vars()`, `import *`: each rejects the name or the block (section 4). |
| Fidelity marker | `x-cheaper-literal` as a header or inside the block, as `partial_eval` proposes. Nothing has landed on `origin/dev`, so I implement it and say so. |
| Names carry meaning | `WRITE_ATTEMPTS` to `3` loses what the 3 is for. The behaviour is identical and the legibility is lower. **That cost is unmeasured.** |

## 3. The measured ceiling (survey section 4: "measure foldable uses first; expect near zero")

**Method.** `scripts/const_prop_ceiling.py` (in this PR) runs the layer's OWN analysis, so the number cannot drift
from the code, over every tracked `*.py` file as ONE block with the whole scope visible: the best case. A
*candidate* is a name that passes every single-binding and literal rule of section 4; it is *unprofitable* when the
literal is not shorter than the name by `layer_kit.est_tokens` and by 2 characters; a *use* counts when it survives
the site rules. The saving is `est_tokens(name) - est_tokens(literal)` per use. `est_tokens` is `chars / 3.5 + 1`,
which the repo documents as deliberately high, so each figure is an **upper bound on an estimate**, not a token
count; no real tokenizer was run. Run `python3 scripts/const_prop_ceiling.py --stdlib` to reproduce (the repo
rows move as the repo moves; these were read on the merged tree, 2026-12-21).

| Corpus (est. tokens of source) | Scope | Candidates | Unprofitable | Shrinking uses | Saved (est.) | Share |
|---|---|---|---|---|---|---|
| Repo, 114 tracked files (612,282) | module | 303 | 172 | 232 | **571** | **0.093%** |
| Repo, 114 tracked files | function | 35 | 35 | 0 | **0** | 0% |
| Repo `app/`, 37 files (260,495) | module | 201 | 93 | 166 | 410 | 0.157% |
| Repo `app/` | function | 0 | 0 | 0 | 0 | 0% |
| Python stdlib, 168 files (1,333,701) | module | 209 | 24 | 355 | 1,143 | 0.086% |
| Python stdlib | function | 32 | 28 | 4 | 8 | 0.0006% |

(53 stdlib files and 1 repo file are skipped as `risky`: `exec`, `eval`, `globals()` or `import *`. The step-zero
commit `c4d56b4` quoted 556 of 561,645 from a looser scratch script that also counted tuples and skipped no
site; this table supersedes it, and the two agree to 3%.)

**What the number means.**

- It is an upper bound: whole files with the full scope visible. The gateway sees fragments, where single binding
  cannot be shown, and v1 never touches a `tool_result`, which is where most code reaches it.
- The class that is safe to inline, a function-local name, is worth **nothing** in this repo and 8 estimated
  tokens in 1.3 million. All of the saving is module-level constant tables: the names other modules and tests can
  rebind from outside the block, and the names that carry the meaning (`WRITE_ATTEMPTS`, `STATUS_SHUT_DOWN`).
  The assignment stays, so a wrong guess there costs legibility, not behaviour.
- Reach on real traffic is **unmeasured and not measurable from the store** (it holds no content), so the layer
  counts it itself in shadow (section 7). Even at 100% reach the ceiling is about one token in a thousand of
  Python source, before the class gate and the 2,000-character floor remove most blocks.

## 4. What the layer does and does not do

`cli/assets/gateway/app/const_prop.py`. Entry points: `propagate(text)` (pure, one block), `rewrite_body(body,
rewrite=..., headers=...)` (one request), `pre_forward(body, ..., mode=None)` returning `(body, ctx)` and
`post_usage(ctx, usage, sink=...)`, the same shapes `output_budget` uses, so the wiring PR is a few lines.

**A name is propagated only when all of these hold** (each is a named test in `test_const_prop.py`):

- the statement is `NAME = <literal>` directly in a module or function body (not in a branch, loop, `try` or
  `with`), and the literal is an int, float, str, bool, None or a signed number, on one line; a string must be a
  single token (`"a" "b"` is not inlined); bytes, f-strings, tuples, lists and calls are not literals here;
- the name is bound exactly once in that scope: no second assignment, augmented assignment, `del`, `for`, `with`,
  `except as`, import, `def`, `class`, `match` capture, parameter or walrus; and no `global`, `nonlocal` or walrus
  of it anywhere beneath;
- the block has no `exec`, `eval`, `globals()`, `locals()`, `vars()` or `import *`, and parses as a whole;
- the literal is shorter than the name by `layer_kit.est_tokens` and by at least 2 characters.

**A use is replaced** when it is a later `Name` load, outside any nested scope that rebinds the name (a parameter,
a comprehension target, a class body that binds it), outside f-strings, annotations and match patterns, and not
at a site where the literal would change meaning: a call target, an attribute or subscript base for numbers, a
signed number under `**`. After the edit the block is re-parsed and its `ast.dump` must equal the original with
exactly those `Name` nodes swapped for their literal; any difference returns the original block.

**Gates:** a block under 2,000 characters (about 500 tokens) or over 100,000 is left alone; so is a block
carrying `x-cheaper-literal`, and a request carrying that header. Only fenced Python tagged `python`, `py`,
`python3` or `py3` in a USER `text` block, in a message whose own prose (fences removed) classifies as explain,
summarize or review. Never a `tool_result`, an assistant turn, `system` or `tools`.

**Switches:** off by default. `CHEAPER_LAYER_CONST_PROP` (off, shadow, on), `CHEAPER_LAYERS_DISABLE` and the
`x-cheaper-layers-off` header (`all` or `const_prop`) all win, including over an explicit `mode`. The name is not
in `layer_kit.LAYERS` until the wiring PR, so `layer_mode` says off until then.

**Accounting:** tokens only. `est_tokens_avoided` is saved characters over 4 with `est_basis="chars_over_4"`,
written only in `on`, and `post_usage` writes it only after the provider reported usage. `shadow` keeps the
would-be figure in `detail` and records no savings field. Dollars are valued by `record_layer_event`.

## 5. Tests, mutation check, real-code sweeps and latency

Run through `heavy-run.py --local` on 2026-12-21 (Python 3.11.0, `CHEAPER_FEATURES_FILE` pointed at an absent
path so the leaked home file cannot turn `test_layers_endpoint` red).

- **`test_const_prop.py`: 55 tests, 55 passed.** 25 of them are the hazard table: a name that is rebound by an
  augmented assignment, branch, loop target, `del`, walrus (also inside a comprehension), `global`, `nonlocal`,
  `globals()`, `exec`, `import *`, `with`, `except as`, import, `def`, `class`, an annotated rebind, a chained or
  tuple target, a non-literal, a list, bytes, an f-string value, an implicit concatenation or a dunder name is
  never touched. The positive tests assert exact output text and, where the snippet can run, that both versions
  produce the same values.
- **Mutation check: 25 mutants, 25 killed, each by the test named for it** (the control run, unmutated, passed 55).
  The driver copies the gateway tree, breaks one line `const_prop.py` reads (the single-binding count, the
  `global` guard, the risky-call guard, each shadowing rule, the position guard, the `**`, attribute, call and
  identity sites, the profit rule, the f-string and annotation skips, the one-token string check, the verify
  gate, the memo, the byte offsets, the user-only filter, the class gate, shadow rewriting, the kill switch,
  the literal header, the usage source, the CRLF fence, fault isolation) and requires that test to go red.
- **Real code.** A test pushes every `app/*.py` and `tests/*.py` through `propagate` and requires that none fails
  the verification gate and every rewritten file still compiles. A sweep of 248 stdlib files, run by hand and not
  committed, rewrote 53 of them; all 53 recompile. **That sweep found a real defect:** `random.py` and `email/charset.py` raised
  `SyntaxWarning: "is" with a literal` because `x is NAME` became `x is 1`, and an identity test against a
  literal is not the same test. `x is NAME` is now never rewritten (a named test and a mutant cover it); a second
  sweep gave zero new warnings.
- **Latency (spec: p95 under 200 ms).** `propagate` over 95 real gateway files of 2,000 to 100,000 characters,
  memo cleared before each (the cold path): **p50 5.9 ms, p95 34.8 ms, max 83.7 ms** (the largest, `store.py`, is
  53,581 characters). A repeat is a SHA-256 and a dictionary hit. Measured on a loaded Mac (load average 15 to
  24), through `layer_kit.timed`; `test_p95_overhead_is_far_under_the_latency_budget` asserts the budget.
- **Blast radius, derived by grep** (`layer_kit`, `features`, `more_layers`, `const_prop`, `LAYERS` and the two
  API routes in the tests): 19 files, 905 tests. **888 passed, 17 failed, and all 17 are in
  `test_max_tokens_adapt.py`** (one `est.samples == 31` assertion and 16 cases of
  `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination[budget-...]`), a sibling's file that does not
  import `const_prop`. **Control, run on a tree without this change:** the same files
  (all but `test_const_prop.py`, which does not exist there) at the merge-base `ea492b179`, from a whole
  `git archive` that holds no `const_prop`: 829 passed, 17 failed, and the 17 failing ids are identical by name to
  the 17 above (introduced: none, fixed: none, common: 17). So those 17 are **pre-existing**, not caused by this
  change. The first control attempt archived too little, hit a collection error (`fmt_simplify_ceiling` lives in
  `scripts/`), ran zero tests and compared against nothing; it was discarded, and the script now refuses a control
  that ran fewer than 500 tests. The 59 extra passes here are this PR's 55 tests plus 4 that are inferred (not
  checked) to be cases parametrized over `layer_kit.LAYERS`, which gains a name.
- **CI, read back 2026-12-21:** all four checks on PR 75 (two Ubuntu "Test suite", two Windows) fail on one node
  test, `no script spawns a LITERAL interpreter name`, whose message names `cli/scripts/thread-watchdog.js`
  (`spawnSync('python3`), a file this branch does not touch (it changes the nine files listed in section 6). The
  same test fails with the same message on the Windows run `50775841514` and on the 12 most recent completed
  dev Ubuntu runs. The failed-step log does not show whether the gateway pytest step ran after it, so CI says
  nothing either way about these tests; the local control above does.

## 6. What it touches, and the wiring that is NOT in this PR

New files: `cli/assets/gateway/app/const_prop.py`, `cli/assets/gateway/tests/test_const_prop.py`,
`scripts/const_prop_ceiling.py` and this doc. The **last commit is the registry commit** and reverts alone:
`layer_kit.LAYERS` gains `const_prop` (one name per line), `features.py` gains a Feature row with `wired=False`
(the Features tab lists it and refuses a write with `not_wired`), and three pinned tests are made extensible
(`test_layer_kit.py`, `test_features.py`, `test_layers_endpoint.py`) in the same words PR 47 (`partial_eval`) uses,
so the second of two merges conflicts only on adjacent lines ("keep both", survey section 3). A consequence
that is not an edit: `/api/v1/layers` now lists `const_prop: off`.

Not touched: `router.py`, `fingerprints_*`, `app.py`, `more_layers.py`, `tagline.js`, `dashboard.html`.

**Wiring (its own small PR, for whoever owns `apply_more`).** One call and one hook, nothing else:

- in `apply_more`, `cur, ctx_c = const_prop.pre_forward(cur, provider=family, headers=req_headers,
  session=session, sink=sink, env=env)` just before the evaluator slot (`partial_eval`, else `const_fold`), after
  `run_cache_layers`, so hoist and delta still digest the client's original turns; add `const_prop` to `modes`;
- in `on_complete`, `const_prop.post_usage(ctx_c, norm, sink=sink)`, and one `layer_events` row from its `observe`
  event: `tokens_avoided = est_tokens_avoided`, `basis = "chars_over_4"`. Pick `token_class` and say which:
  `cache_read` (what `partial_eval` uses; a rewritten block in history is re-read from the cache every turn, so
  it understates) or `in_tok` for a block in the last user turn. This layer stores no dollar figure.

Order of effect on tokens: `const_prop` first, then the evaluator folds what it exposes (`X * 2` to `30 * 2` to
`60`). The two are measured separately; the second saving is the evaluator's, not this layer's.

## 7. What is unverified

- **Reach on real traffic.** The event store holds no content, so how much Python users paste into fences is
  unknown; the shadow counters (`fences`, `fence_chars`, `fences_gated_out`, `fences_changed`) answer it once wired.
- **Answer quality.** Whether a model shown `3` answers as well as one shown `WRITE_ATTEMPTS`. Not measured.
- **A real provider run.** Nothing here reached a provider; the rewrite is proved by parse equality and by running
  both versions of the test snippets, not by a model's answer.
- **Other interpreters.** Tested on Python 3.11.0. The `ast` column offsets and the tokenizer differ on 3.12+; the
  gate re-parses every result, so a mismatch returns the original, but that path was not run there.
- **`const_fold`'s code** (none on disk when read) and whether `partial_eval` stays integer-only (PR 47 is open and
  can change). If either gains name propagation, this layer folds into it.
- **A merge with PRs 28, 34, 38, 44, 47, 48, 49 and 53**, which edit the same registry lines; resolved by keeping both.
