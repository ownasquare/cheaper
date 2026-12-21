# Layer 1 of the constprop set: `const_prop` (local constant propagation)

Step zero written 2026-12-21 on `origin/dev`, before any code. Spec:
`2026-12-21-constprop-set-spec.md` section 1. Survey: `2026-12-21-constprop-set-survey.md` (sections 2 to 4).
**observed** = read or run in this session; **inferred** = not checked. A grep that matched nothing is written
"my grep did not match". Sections 0 to 3 are the step-zero result. Sections 4 to 7 are filled in after the
code, in later commits of the same PR, and each says so.

## 0. Result up front

- **Not a duplicate of `partial_eval` v1, so a substitution pass is built.** Observed in its worktree
  (`/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/layer-partial-eval`, branch `wt/layer-partial-eval`,
  one doc commit `ac2f737` plus UNCOMMITTED `partial_eval.py` and `test_partial_eval.py`): the module says it
  folds "each maximal, pure integer-literal expression", and is "not an assignment eliminator, no names, no
  calls, no attribute access, no floats, strings or comparisons in v1". `_ev` evaluates only `Constant`,
  `UnaryOp` and `BinOp`. A `Name` is never read, so a literal is never substituted into a later use.
- **`const_fold` is expression-only by its spec** (import-prune spec 4.2: "pure constant sub-expressions").
  Its code is not on disk: `claude/ip-const-fold-88f52d` is 0 commits ahead of `origin/dev` with a clean tree,
  and I found no other worktree for it. Its state beyond that is **unverified**.
- **The two compose by stage order, not by import.** `const_prop` runs first and turns `X * 2` into `30 * 2`;
  the evaluator slot (`partial_eval`, else `const_fold`) then folds `60`. `const_prop` evaluates nothing
  itself, so it needs no evaluator import and nothing unmerged is used.
- **The ceiling is small and sits in the wrong place.** Over this repo's 102 tracked Python files, treating each
  whole file as one block with every scope visible (the best case), the substitutions that shrink by
  `est_tokens` save **556 estimated tokens of 561,645 (0.099%)**. **All 556 are module-level names. Function-local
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

**Method.** Stdlib `ast`, every tracked `*.py` file as ONE block with the whole scope visible. A candidate is a
statement that is a direct child of a module or function body, `NAME = <literal>` (int, float, str, bool, None,
signed number, or a tuple of those), where `NAME` is bound exactly once in that scope, is not declared `global` or
`nonlocal` anywhere beneath it, and the file has no `exec`, `eval`, `globals()`, `locals()`, `vars()` or
`import *`. A use is a later `Name` load outside any nested scope that rebinds the name. A use counts when it
shrinks: `est_tokens(len(name)) > est_tokens(len(literal text))`. The saving is the sum of those differences.
`est_tokens` is `chars / 3.5 + 1`, which the repo documents as deliberately high, so every figure is an
**upper bound on the estimate**, not a token count. The script lands in this PR as `scripts/const_prop_ceiling.py`.

| Corpus (est. tokens of source) | Scope | Candidates | Clean | With a later use | Shrinking uses | Saved (est.) | Share |
|---|---|---|---|---|---|---|---|
| Repo, 102 files (561,645) | module | 383 | 336 | 304 | 230 | **556** | **0.099%** |
| Repo, 102 files | function | 112 | 34 | 34 | **0** | **0** | 0% |
| Repo `app/`, 35 files (249,444) | module | 267 | 234 | 202 | 164 | 397 | 0.159% |
| Repo `app/` | function | 58 | 0 | 0 | 0 | 0 | 0% |
| Python stdlib, 168 files (1,333,701) | module | 526 | 215 | 162 | 357 | 1,145 | 0.086% |
| Python stdlib | function | 391 | 34 | 31 | 4 | 8 | 0.0006% |

Rejections, repo, both scopes: 71 names bound more than once (function accumulators and loop counters), 5 under
`global`, 49 whose literal spans lines. Largest repo hits: `WRITE_ATTEMPTS` (`metrics.py`, 3, seven uses, 28),
`STATUS_SHUT_DOWN` (`fingerprints_openai.py`, thirteen uses, 13), `DEFAULT_CLEAR_AT_LEAST_TOKENS` (`layers.py`, 14).

**What the number means.**

- It is an upper bound: whole files with the full scope visible. The gateway sees fragments, where single binding
  cannot be shown, and v1 never touches a `tool_result`, which is where most code reaches it.
- The class that is safe to inline, a function-local name, is worth **nothing**. The whole saving is module-level
  constant tables, the names that other modules and tests can rebind from outside the block and the ones whose
  names carry the meaning. The assignment stays, so the cost of a wrong guess there is legibility, not behaviour.
- Reach on real traffic is **unmeasured and not measurable from the store** (it keeps no content), so the layer
  counts it itself in shadow (section 7).

## 4. What the layer does and does not do

*Written after the code, in a later commit of this PR.*

## 5. Tests, mutation check and latency

*Written after the code.*

## 6. Touches, wiring and the patch for the owner

*Written after the code. Wiring (`apply_more`, `layer_kit.LAYERS`, the Features row) is its own small PR; nothing
in `app.py`, `router.py`, `fingerprints_*`, `tagline.js` or `dashboard.html` is edited here.*

## 7. What is unverified

- The reach of user-typed Python fences in real traffic (no content in the store).
- Whether a model answers as well with a literal where the name was.
- The state of `const_fold`'s code (none on disk when read).
- That `partial_eval` stays integer-only: its code was uncommitted when read, so it can change.
