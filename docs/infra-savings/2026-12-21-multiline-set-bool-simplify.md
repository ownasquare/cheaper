# Layer 6 of the multi-line set: `bool_simplify` (boundary doc, no code)

Step zero written 2026-12-20 (Pacific) on `origin/dev` `523cc00`. Spec: `2026-12-21-multiline-set-spec.md` section 6.
Survey: `2026-12-21-multiline-set-survey.md` (sections 1, 3, 4). **observed** = read or run in this session;
**inferred** = not checked.

## 0. Result

**Nothing is left of this layer. It ends here as a boundary doc: no module, no `features.py` row, no `LAYERS` name.**

- **Ceiling (observed).** Over 1,412 Python files and 21.9 MB (this repo, the stdlib, pip and setuptools) there are
  **3** boolean sites that a rewrite could change exactly, worth **21 characters** in total (0.0001% of characters, at
  most 1 site per file). Under the brief's own rule (leave a call, an attribute or an unresolved name) the two sites
  in this repo are skipped, which leaves 1 site and 11 characters.
- **Boundary (observed).** Pure constants belong to `const_fold`, `partial_eval`, `const_prop` and `dead_branch`. The
  only slice outside them is boolean identities, and section 3 shows that slice is empty in real code.
- A `BoolOp` case costs about 15 lines in whichever analyzer lands first, if the owner ever wants it. See section 5.

## 1. Boundary against the siblings (observed)

Commands: `git fetch`; a loop over every local and remote ref (190 refs) listing `cli/assets/gateway/app/` for the
module names `bool_simplify`, `const_fold`, `const_prop`, `dead_branch`, `partial_eval`, `dead_code`, `ws_norm` and the
other five layers of this set, with a positive control (`layer_kit.py` present on 150 of the 190 refs, via
`bash -c` because zsh does not word-split `$refs`); `git show` of the unmerged branches; `git status` in sibling
worktrees. Sibling worktrees were read only. Scope: committed refs, plus file names in sibling worktrees.

| Sibling | State | Boolean ground | Result for me |
|---|---|---|---|
| `bool_simplify` | on no ref (0 of 190) | none | nothing to collide with |
| `partial_eval` (batch C) | unmerged, `wt/layer-partial-eval` `49cd6f1`, 611 lines | integer literals only: its `_int()` is `type(v) is int` "excludes bool"; no comparisons, no names; fenced Python in user text only; span edits plus an `ast.dump` verification gate | **booleans are not covered**, and it is the analyzer to extend if one is wanted |
| `const_fold` (import-prune set, spec 4) | no module on any ref; `ip-const-fold-88f52d` clean, no commits | "pure constant sub-expressions replaced with their computed result" | owns `not True`, `True and False`, `1 == 1`: **0 occurrences** in all corpora below |
| `const_prop` (constprop set, spec 1) | no module on any ref; `cp-const-prop-66889d` clean | a name bound once to a literal, replaced by it | owns `flag and True` once `flag` is a known literal |
| `dead_branch` (dead-branch set, spec 1) | no module on any ref; worktree holds one untracked `scripts/dead_branch_ceiling.py` (name seen, not read) | constant-false conditions: "a literal or a name bound once to a literal" | owns `if False and f():`, the leading-constant form (1 site, section 3) |
| `ternary_flat`, `cf_flatten` | `ternary_flat` doc on `origin/dev` (grep for boolean: 0 matches); `cf_flatten` spec only. The intern survey (line 71) says this layer touches the same ground as its layers 1, 4 and 5 | constant-condition ternary and if/else | own constant tests; `True if c else False` with an unknown `c` is nobody's and has 0 sites in boolean context |
| `paren_reduce`, `try_simplify`, `dead_code` | not boolean | parentheses, try/except, unreachable code | none |

The spec says none of this was specified before; the survey's table already marked the overlap. That reading holds.

## 2. Premise checks (survey section 4, `bool_simplify`)

| Premise | Result |
|---|---|
| Python only, by stdlib `ast`; anything else is a no-op | **Settled yes.** `ast` is already used by `partial_eval` and `dead_code` on their unmerged branches. Other languages need a parser per language and their own truthiness rules, which is an owner decision on a dependency, not started. Text proxy over this repo's 108 `js`, `mjs`, `ts`, `sh` and `sql` files for `&& true`, `\|\| false`, `true &&`, `false \|\|`: **0 hits** (positive control matched). |
| `x and True` is not `x` | **Observed on 3.11.0.** `(x and True)` is `True` for a truthy `x`, so outside a boolean context the rewrite changes the value. Inside `if` the truth value and the `__bool__` call count are equal. **`not (x and True)` against `not x` calls `__bool__` 2 times against 1 for a falsy `x`**: the rewrite keeps the truth value, not the call count. |
| Boolean context is `if`, `while`, `assert`, `not`, a ternary test, a comprehension filter | **Corrected.** An operand of `and` / `or` is not a boolean context unless the whole `BoolOp` is one: `(a and "x") or (b and "y")` returns the deciding operand. My first broadened pass counted those operands as boolean context and reported 63 exact sites; 61 were value-select idioms. The fixed census reports 3 (the 2 repo sites and the leading-constant one). |
| Leave anything with a call, an attribute or an unresolved name | **Applied, and narrower than it reads.** The identity rewrites keep the other operand in place, so their exactness needs no purity. Purity matters only for `x or True` to `True`, which drops the evaluation of `x`; there the operand must be a literal, which is `const_fold` ground. The rule only removes the two repo sites (they contain `e.get(...)` and a subscript). |
| Exact-match edit hazard | Not reached, since there is no site worth a rewrite. If it were built: `tool_result` never, user `text` fences only, as `partial_eval` does. |
| Shared analyzer | **None has landed.** `partial_eval` is unmerged and integer-only; `const_fold`, `const_prop` and `dead_branch` have no code. I wrote no parser. |
| Prefix stability, kill switches, p95, `shadow` | N/A: no code. A future build memoizes by content hash and takes `CHEAPER_LAYER_BOOL_SIMPLIFY`. |

## 3. Measured ceiling (observed; `ast` and a text cross-check; no transcripts read)

**Method.** `ast.parse` every `.py`; for each `BoolOp`, `not`, ternary, `if`, `while`, `assert` and comprehension
filter, classify any `ast.Constant` operand by position (leading or later), by identity or dominant element and by
context (boolean or value). Characters saved = the node's source length minus the rewritten length. **Control:** fixtures with 18 known sites (`and True`, `or None`, `True or f()`, `not not x`, `True if a else False`, `1 == 1`,
`while 1`, `not (a and True)`, `not (e.get("k") or 0)` and `(a and True) or b` as a value context; 23 sites in four
files) reproduced the expected counts after each fix, and **five mutations of the script each changed the fixture
output** (identity test inverted, `if` context dropped, `and`/`or` operands made a boolean context, constant filter
narrowed to `True`/`False`, `not` context dropped). The fifth survived until I added the `not` fixtures, which are the
form of the two repo sites. The script is in the dispatcher's shared notes folder, not in the repo.
Python 3.11.0. Test directories excluded from the stdlib and site-packages walks, not from the repo.

| Corpus | Files | Characters | Exact, boolean context | Leading constant | Value-select idioms (not exact) | Pure-constant expressions |
|---|---|---|---|---|---|---|
| this repo, `origin/dev` `9fb307c` | 102 | 1,965,548 | 2 (10 chars, both with a call) | 0 | 265 (`x or 0`, `x or ""`) | 0 |
| stdlib 3.11.0 proxy | 601 | 11,014,299 | 0 | 1 (`textwrap.py:460`, `if 0 and margin:`, 11 chars; the whole body is dead, which is `dead_branch` ground) | 139 | 0 |
| pip 22.3 + setuptools 65.5.0 proxy | 709 | 8,911,653 | 0 | 0 | 199 | 0 |
| **total** | **1,412** | **21,891,500** | **2** | **1** | **603** | **0** |

Also counted and not rewritable: 626 later constants after an evaluation (almost all `x or <default>`), 6 `not not x` and
6 `True if c else False` outside a boolean context (they are `bool(...)`, not `x`), and 388 `while True` / `while 1`
loops (live loops, nothing to simplify); 2 `while 0` loops in the stdlib are `dead_branch` ground.

**Cross-check, separate instrument.** A text grep of the stdlib for `and True|or False|True and|False or|or True|and
False|not not` returns 34 lines; I read them: all are docstrings or comments (`ipaddress.py:1497`, `subprocess.py:127`,
...), so the AST zero for executed code agrees. The same grep on this repo returns 0.

**Estimate.** 21 characters is about 6 tokens at `layer_kit.est_tokens`' 3.5 characters per token, which is below
that estimator's resolution, so it is not reported as a measurement. The spec's 80-token floor never matters.

## 4. Why it is empty

Booleans that are written by hand are already minimal; code that has `x and True` is rare because nobody writes it.
Constants appear next to booleans as value defaults (`x or 0`, `a and "s"`), and there the rewrite is wrong. What a
machine could still fold (`not True`, `1 == 1`) is a pure constant, and the siblings own it by spec.

## 5. What is not verified, and what would reopen it

- **Live traffic.** The store has no content and I read no transcripts, so what users paste into prompts is unmeasured.
  The proxies are installed Python, not a prompt sample. Run `partial_eval`'s shadow counters first if this matters.
- Code in other repos, other versions of Python, and non-Python code (0 text hits in this repo's 108 files only).
- Real tokens (no tokenizer in the gateway) and dollars. Model behaviour on a simplified boolean.
- Siblings that landed after the ref scan, which ran at an earlier tip than `523cc00`.
- **For the owner, optional, not applied:** if a measurement on real prompts shows boolean sites, add a `BoolOp` case
  (leading constant, and the boolean-context identities, nothing else) to whichever of `partial_eval` or `const_fold`
  lands first, with the `__bool__` caveat above stated in its doc. Until then close this layer.
- **For the `partial_eval`, `const_fold` and `dead_branch` owners, not applied:** the census above is the ceiling for
  the boolean half of your layers; `dead_branch` should treat `if 0 and ...` as constant false, one site in 11 MB.

Touches no `decide`, `router.py`, `fingerprints_*`, effort code, `app.py` handler, tagline or dashboard code.
