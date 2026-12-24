# local_bind: the engine of pure_collapse, attr_collapse, sub_collapse and method_collapse

Written 2026-12-21. Module: `cli/assets/gateway/app/local_bind.py`. Layers: `pure_collapse`, `attr_collapse`, `sub_collapse`,
`method_collapse` (one thin module each, built on `code_layer.CodeLayer`).

## Why a sibling of repeat_hoist

The owner's spec says the first occurrence stays and later occurrences become "a short local binding". `repeat_hoist` can only
replace a later copy by `...` plus a comment, which is wrong for an expression the program still needs. A sound short binding
needs a name defined at the first use, so this engine rewrites the first copy to an assignment expression and later copies to
the name: `(_ac1 := a.b.c)` then `_ac1`. The assignment expression evaluates in the same place as the original expression,
so evaluation order, short-circuiting and exceptions are unchanged.

## How it decides

`transform(kind)` returns a `(src) -> (new_src, edits, skipped)` function. For every function it takes each maximal run of simple
statements (Expr, Assign, AugAssign, AnnAssign, Return, Assert, Raise; at least three) of every statement list of that function
(nested defs are separate functions). It groups occurrences by `ast.dump`. A group needs three occurrences, an unconditional
first copy and two later copies in later statements; the statements from the first to the last replaced copy must hold no
store to a name the expression reads, no attribute or subscript store, no await/yield/walrus/lambda/comprehension and no
call outside the pure allowlist, plus the guards under "Holes closed". A group that fails a guard is MEASURE-ONLY: it adds its occurrences to `skipped.measured_repeat`.
Groups are accepted whole or not at all (a name whose first copy is dropped would be unbound), longest expression first, and
need a net gain of 8 characters. The new name (`_pc`, `_ac`, `_sc`, `_mc` plus a number) is unused anywhere in the block.

## Properties

Per block and per function: a pure function of the block, memoized by `CodeLayer`, so earlier blocks never change between
turns. Python 3.9+ (assignment expressions, a bare slice node). A `# mutable` comment anywhere in a block, a `global` or
`nonlocal` in the function, and a rebound builtin name all make a group measure-only. Honest limit: an attribute access or an
allow-listed method on an object whose class defines a side-effecting property or method of that name is not detectable; the
`# mutable` marker is the caller's tool for that.

## Holes closed (2026-12-24)

Found by reading, not seen in real traffic. Each had let a rewrite change what the code does; all four layers now
share the guards, so `sub_collapse` no longer carries its own copy.

| Hole | Guard |
|---|---|
| `alias = data`, then `alias \|= {...}` or `+=` between copies | An augmented assignment to a bare name makes the group measure-only (`skipped.alias_augassign`) unless every binding of the name in the function is a literal. `pure` also lets `+= <number>` and `-= <number>` through |
| `client.get(url)` between copies | `.get` is accepted only on an object the repeated expression itself reads from |
| A call with `inplace=` | Measure-only |
| First copy in an `assert` | Measure-only: `python -O` would leave the name unbound |
| First copy in a local's annotation | Measure-only: it is never evaluated |
| `from x import *` | No bare name and no `math` is known to be the builtin. `expr_util.is_builtin` (expand layers: `range`, `sum`, `any` and the rest) answers no for the same reason |

`pure_collapse` keeps its own wider check: an augmented assignment anywhere in a rewritten function leaves the block whole.

Still open (read, not run):

- A repeated `client.get(url)` that is itself the repeated expression is still collapsed by `method_collapse`: by name it
  cannot be told from a `dict.get`. The `# mutable` marker is the caller's tool.
- `+=` of a number on an array type mutates it in place, and `pure` lets it through.
- Other allow-listed method names (`replace`, `count`, ...) on any object are still assumed pure.
- `text_edit.bound_names` users other than this engine were not checked for the star import.

Tests: `cli/assets/gateway/tests/test_engine_rewrite_holes.py` (every hole, each with a case that does rewrite) and
`test_repeat_text_layers.py` (an executed oracle for every layer).
