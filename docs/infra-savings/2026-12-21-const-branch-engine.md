# Constant-branch engine: const_eval, const_scope, const_branch, const_rules

Written 2026-12-21 by the constant-branch layer thread against `origin/dev`. Serves twelve layers: `if_else_simplify`,
`while_else_simplify`, `for_else_simplify`, `try_simplify`, `finally_simplify`, `match_simplify`, `match_const_simplify`,
`with_simplify`, `with_else_simplify`, `ternary_flat`, `ternary_to_if`, `await_simplify` (one doc each, same folder).
Tests: `test_const_eval.py`, `test_const_branch_layers.py` (written, not yet run: the owner ordered implementation first).

## The four modules

- `const_eval.py`: a safe pure-constant evaluator over `ast`. Literals (str, int, float, bool, None), unary and binary
  arithmetic, comparisons (chains, `in`, `is` only against None or between bools), `and`/`or`/`not` with exact
  short-circuit values, the conditional expression, tuples. No names, calls, attributes, subscripts, f-strings, bytes,
  complex; no `eval`/`exec`. Anything that would raise (`1/0`, `'a' < 1`) or exceed the bounds (200 nodes, depth 24,
  4096 bits, 4096 chars) is `UNKNOWN`. A later layer family can import `evaluate`, `truthiness`, `is_known`.
- `const_scope.py`: may a region be deleted? Python decides local names at compile time, so dropping a dead `x = 1`
  can turn a local into a global, and a dead `yield` makes a generator. The check refuses a region holding `global`,
  `nonlocal`, `yield`, `await`, `async for/with`, `import *`; at module level any other region is fine; inside a
  def or class every name the region binds must be bound elsewhere in the scope or not be mentioned elsewhere
  (`scope_effect` otherwise). It over-approximates, so an error only refuses.
- `const_branch.py`: the edit machinery. Plans: `inline` (replace a statement by one block, dedented), `elif` (promote),
  `clause` (cut a trailing `else:`/`finally:`), `delete`, `text` (new statement text) and expression `span` edits.
  Lines inside multi-line strings are never re-indented; comments inside the taken block travel with it; comments in a
  dropped block go with it. One-line bodies are left alone. Each edit is re-parsed and its `ast.dump` compared with the
  original tree changed the same way (`verify_failed` otherwise); the loop re-parses the whole block after every edit,
  so nesting resolves one level per pass (cap 40 edits).
- `const_rules.py`: the per-construct decisions, one rule per layer; the thin layer modules only choose a rule, a
  needle and the token floor (`min_block_chars` = tokens x 3.5).

## Where the owner's spec was reshaped, exactly

- `while_else`: only the two sound forms. `for_else`: only a literal empty iterable.
- `try_simplify`: the spec's "exception type is a pure constant" is not what makes the rewrite sound; a body that cannot
  raise is. A handler type is never evaluated when nothing is raised, so it is accepted when it is a Name, Attribute,
  constant or tuple of those.
- `finally_simplify`: a no-op finally is sound whatever the body does, so the spec's return/break/continue proviso is
  not checked.
- `with_simplify`: there is no constant context manager; `nullcontext()` is rewritten only when the block itself imports it
  and binds the name once. `with_else_simplify`: there is no with-else; it is the one-edit composition of if_else and
  with (a real rewrite, narrower than both).
- `ternary_to_if`: implemented, but the length guard means it rewrites nothing in practice; it counts `not_shorter`.
- `await_simplify`: measure only. `await <constant>` raises TypeError; no sound rewrite exists.

## Honest numbers and switches

Estimates are chars / 3.5 (no tokenizer). Every layer is default-off, kill-switched (`CHEAPER_LAYER_<NAME>`,
`x-cheaper-layers-off`, `CHEAPER_LAYERS_DISABLE`), local only, and registered by one catalog row. No routing,
fingerprint or `app.py` change.

## Batched edits (match rules)

Added 2026-12-24. The one-edit loop parses the block, makes one edit, proves it with a second parse and two tree dumps,
and starts again, so 40 edits in a 20,000-character block took 384 ms at p95 (`match_simplify`, spec section 8 allows
200 ms). A rule that sets `batch_node` (the two match rules only) now makes every edit it can from one parse and proves
them together.

It gives the same text, edit count and skip counts as the one-edit loop, because:

- a match rule reads only its own statement, so an edit elsewhere cannot change its answer;
- the one test that reads other code, `dead_region_ok`, runs on the tree as already edited;
- a pass stops after editing a statement that held another match, and after any edit that follows a `scope_effect`
  refusal, so the next parse rescans from the top as before;
- the 40-edit cap is kept;
- if the combined proof fails, the block is redone one edit at a time.

Every other rule (`if`, `while`, `for`, `try`, `finally`, `with`, ternary) is unchanged and still parses per edit. A
rule that reads other code, as the `nullcontext` rules do, must not set `batch_node`.

Tests: `tests/test_const_branch_batch.py` counts parses and compares both paths on hand-written and seeded random
programs. 

Run on `FMP-2022-1`, 2026-12-24:

- The 12 test files that name the engine or a module importing it, at `c102f946`: `3 failed, 700 passed, 1 skipped`.
  One failure was a wrong parse bound in the new test, fixed in the next commit. The other two are in
  `test_if_else_simplify_spec.py` (a 200 ms timing test and an undefined `worst_block`); both failed by the same names
  with the engine files from before this change.
- After the fix, at `d7dd858a`, the new file, `test_match_simplify_spec.py` and `test_const_branch_layers.py`:
  `117 passed`.
