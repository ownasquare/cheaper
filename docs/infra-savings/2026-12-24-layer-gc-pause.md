# Code layers pause the garbage collector while they parse

2026-12-24. Source: `layer_kit.gc_paused`, used by `CodeLayer.pre_forward` (every layer built on the engine,
including `repeat_hoist.RepeatLayer` subclasses). Test: `cli/assets/gateway/tests/test_gc_pause.py`.

## Why

CI run 51569495854 failed the 200 ms p95 budget for classprop_extract, inst_extract, lstrip_collapse,
rstrip_collapse and with_else_simplify. The samples were bimodal (inst_extract 139 ms or 260 ms, classprop 156 ms
or 290 ms). On the owner Mac the same cold paths ran 16 to 41 full (generation 2) collections in 30 calls, 4 to
8 ms each on a small heap. Inferred: the slow CI samples are those full collections over the large heap of the
whole pytest run. The budgets and assertions are unchanged.

## What it does

The collector is off for the length of one `pre_forward`. Temporary syntax trees are freed by reference
counting, so they no longer age into the old generation and set off full collections. Output bytes are unchanged.
The switch is process wide, counted under a lock, and restores the state it found. Under unbroken overlapping
traffic the pause can last longer than one request; reference cycles wait until it ends.

## Second step: a faster tree walk

The first CI run with the pause (51571534645, a slow runner) passed lstrip, rstrip and with_else, and still failed
classprop_extract (about 255 ms) and inst_extract (about 230 ms) with every sample high, so no longer collections.
`repeat_detect.walk` returns `ast.walk`'s nodes in the same order without its generators, and the repeat detectors,
inst_extract and classprop_extract use it. Test: `tests/test_repeat_walk.py`.
