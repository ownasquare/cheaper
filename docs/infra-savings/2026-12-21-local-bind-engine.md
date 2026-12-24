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
call outside the pure allowlist. A group that fails a guard is MEASURE-ONLY: it adds its occurrences to `skipped.measured_repeat`.
Groups are accepted whole or not at all (a name whose first copy is dropped would be unbound), longest expression first, and
need a net gain of 8 characters. The new name (`_pc`, `_ac`, `_sc`, `_mc` plus a number) is unused anywhere in the block.

## Properties

Per block and per function: a pure function of the block, memoized by `CodeLayer`, so earlier blocks never change between
turns. Python 3.9+ (assignment expressions, a bare slice node). A `# mutable` comment anywhere in a block, a `global` or
`nonlocal` in the function, and a rebound builtin name all make a group measure-only. Honest limit: an attribute access or an
allow-listed method on an object whose class defines a side-effecting property or method of that name is not detectable; the
`# mutable` marker is the caller's tool for that.

Tests: `cli/assets/gateway/tests/test_repeat_text_layers.py` (an executed oracle for every layer).
