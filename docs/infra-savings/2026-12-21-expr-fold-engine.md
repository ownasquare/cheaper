# expr-fold engine: the proved exact-span expression and statement edits behind fifteen code layers

Written 2026-12-21 by the expression-fold layer thread against `origin/dev`. Layers: `const_fold`, `bool_simplify`, `paren_reduce`, `fmt_simplify`, `format_collapse`, `incr_collapse`, `concat_collapse`, `fstring_simplify`, `tuple_expand`, `gen_expand`, `list_expand`, `dict_expand`, `lambda_simplify`, `cf_flatten`, `num_compress` (one doc each, `2026-12-21-<id>.md`). Tests: `cli/assets/gateway/tests/test_expr_fold_layers.py`. Sibling engines: `2026-12-21-code-layer-engine.md`, `2026-12-21-const-branch-engine.md`.

## Modules (all under `cli/assets/gateway/app/`)

- `expr_edit.py`: `Cand(target, text, check)`, `Ctx`, `make_transform(finder)`. The replacement text is spliced over the target's exact source span (bare, else parenthesised); the block is re-parsed and its `ast.dump` must equal the original tree with the same swap made in the tree. Outermost candidates are tried together (one parse), else one at a time. Refused before trying: a span holding `#`, inside an f-string, on a line marked `# keep|exact|symbolic|explicit|literal`, or not strictly shorter.
- `expr_util.py`: `lit(value)` (source text only when `ast.literal_eval` returns the same type and repr, so `nan`/`inf` never), `evaluate_with(node, env)` (substitute constants for names, then `const_eval.evaluate`), `is_builtin(tree, name)` (nothing in the block binds the name).
- `expr_rules_a.py` (const_fold, bool_simplify, num_compress), `expr_rules_b.py` + `expr_fmt.py` (fmt_simplify, format_collapse, fstring_simplify), `expr_rules_c.py` (concat_collapse, lambda_simplify), `expr_expand.py` (list_expand, gen_expand, dict_expand), `expr_stmt.py` (statement runs: incr_collapse, tuple_expand), `paren_reduce.py` (tokenize pass, whole-block `ast.dump` proof), `cf_flatten.py` (const_branch machinery).
- `const_eval.py` is NOT modified: names are replaced by constants in a copy of the expression first, so every bound and refusal of the evaluator applies.

## What the proof does and does not establish

The expected-tree compare proves the TEXT says what the finder meant. That the finder's value equals the original's is each rule's own obligation, discharged by computing it with Python on validated literals (`const_eval` refuses names, calls, attributes and anything that would raise) and round-tripping it with `lit`. Where no sound shorter form exists the layer implements the sound form and says so: `incr_collapse` needs a preceding `n = <int literal>`, `concat_collapse` needs a provably-str left operand, `fstring_simplify` folds only fully-constant f-strings (positions inside f-strings are unreliable before 3.12), `gen_expand` replaces only a generator consumed once by a builtin. The expansion layers rarely fire (a comprehension of a call never qualifies, long elements grow) and the engine refuses growth.

## Overlap

`const_fold` subsumes pieces of `bool_simplify`, `fmt_simplify` and `lambda_simplify` for constants; `cf_flatten` is the elif-aware superset of `if_else_simplify`. Each is an independent kill switch, so enabling several is harmless: the second finds nothing left.
