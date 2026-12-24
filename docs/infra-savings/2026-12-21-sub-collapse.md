# sub_collapse: Repeated subscript collapsing

Written 2026-12-21. Spec: the owner's `gen set, section B` (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-local-bind-engine.md`. Module: `cli/assets/gateway/app/sub_collapse.py`. Catalog row: `layer_catalog.py`.

## What it does

Three or more identical subscripts with a constant or name index on a name or attribute chain (`data["key"]`) in one straight-line run of one function body.

Wire form: `a = (_sc1 := data["customer_account_identifier"]) + 1`, later `b = _sc1 * 2`.

## Guardrails as built

- Three or more identical occurrences inside ONE maximal run of simple statements of one statement list of one function; later copies sit in later statements; the first copy is evaluated unconditionally (not under and/or, a conditional expression, a chained comparison, a lambda, a comprehension or an f-string).
- From the first statement to the last replaced copy: no assignment to a name the expression reads (the receiver included), no attribute or subscript store, no delete, no await/yield/walrus/lambda/comprehension and no call outside the pure allowlist (len, abs, int, float, str, bool, repr, round, hash, ord, chr, hex, bin, oct, isinstance, divmod, ascii, min/max with two or more arguments, `math.<pure fn>` when `import math` is present, and str-style methods). Otherwise the repeats are only counted in `skipped.measured_repeat` (MEASURE-ONLY for that group).
- No `global`/`nonlocal` in the function, no `# mutable` marker in the block, allowlisted builtin names not rebound, the new name unused anywhere in the block, net gain of 8+ characters (the walrus costs `len(name) + 6`).
- Per block and per function, so it is a pure function of the block: earlier blocks never change. The first copy stays in full inside `(name := ...)` and evaluates exactly where it did, so order, short-circuiting and exceptions are unchanged. A store to any subscript or attribute between the copies (`data["k"] = 0`) makes the group measure-only.

Added by `sub_collapse.py` on top of the shared engine (2026-12-24). The whole block is left as it is, counted in
`skipped.unsafe_between`, when between a first copy and the last use of its name:

- a plain name is augmented (`+=`, `|=`, ...) and could be another reference to the container. A name counts as private
  only when every binding of it in the function is a literal (number, string, `None`, tuple of those) or an augmented
  assignment, so a running total from `total = 0` still collapses. Found by reading: `alias = data` then
  `alias |= {...}` made a later copy read the old value;
- `.get(...)` is called on anything but the container itself (`client.get(url)` is pure only by its name);
- a call passes `inplace=`;
- or the first copy sits in an `assert` (removed by `python -O`) or in an annotation (not evaluated for a local), which
  would leave the short name unbound.

## Stated deviation: the first access

Spec 4.2 says the first access is left intact. It is wrapped as `(_sc1 := data["..."])`: the access is still written in
full and evaluates where it did, and the later copies have a name to refer to.

## Spec conformance

Owner spec: `2026-12-21-gen-set-spec.md`. Tests are in `test_sub_collapse_spec.py` unless named. Every "conforms" and
"fixed" line is `unverified` until the tests have run.

| Rule | Status | Proof or reason |
|---|---|---|
| 4.1 repeated access to one container within a block | narrower | One run of simple statements in one function, so the rewrite is provably in order: `local_bind._runs` |
| 4.2 `sub_collapse.py` detects repeated subscripts | conforms | `test_sc1_three_accesses_collapse_and_two_or_one_do_not` |
| 4.2 index kinds | narrower | Constant or name index on a name or attribute chain: `local_bind.is_cand`. `data[-1]` and `data["a"]["b"]` are not read |
| 4.2 first access left intact | narrower | Wrapped, see above: `test_sc4_the_first_access_is_wrapped_and_later_ones_use_the_name` |
| 4.2 later accesses use a short local binding | conforms | same test |
| 4.2 original accesses remain in the local cache | gap outside this lane | No route on the wire; `code_layer.py` keeps a bounded memo of the result, for every layer |
| 4.3 fewer than three accesses skipped | conforms, narrower | Two stay. Three also stay when two are in the first statement, since only a later statement is replaced: `test_sc1_three_accesses_stay_when_two_are_in_the_first_statement`. Net gain under 8 characters is skipped |
| 4.3 mutable containers skipped | fixed | `test_sc2_*`, `test_sc3_*`, and the assert and annotation tests |
| 4.3 unit test: repeated collapse, single stays | conforms | `test_sc1_three_accesses_collapse_and_two_or_one_do_not` |
| 4.3 collapses logged with tokens saved | conforms | `test_savings_are_booked_only_when_applied_and_no_text_is_recorded` |
| 7 ships in the first phase | conforms | Built and wired; off by default |
| 7 tokens and dollars as distinct categories, never blended into routing | gap outside this lane | One ledger row under `sub_collapse`, basis `chars_over_3.5_no_tokenizer`, which `tagline.js` (`LAYER_BASES`) and `dashboard.html` (`LS_BASES`) do not list: tokens show with "basis not stated" and no dollars |
| 8 no routing, fingerprint or effort change | conforms | The commit touches no such file |
| 8 kill switch | conforms | `test_every_kill_switch_leaves_the_callers_body` |
| 8 p95 added latency at most 200 ms | pending | Measured after UNFREEZE, see "Latency" |
| 8 savings attributed separately | conforms | Its own layer name, as in the logging test |
| 8 collapsing is local only | conforms | A text rewrite in the gateway; no model or network call |

## Latency

Not measured yet (no run is allowed during the freeze).

## Gaps outside this lane

- `pure_collapse`, `attr_collapse` and `method_collapse` use the same `local_bind.range_ok`, so by reading they have the
  alias, `.get`, `assert` and annotation holes too. Not run.
- Still assumed pure, here and in the engine: the other allow-listed methods on any object (`find`, `count`, `join`,
  `format`, ...), property getters, and custom `__getitem__` or operator methods.

## Kill switch and numbers

`CHEAPER_LAYER_SUB_COLLAPSE` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_sub_collapse_spec.py` (spec section 4, the wrong-rewrite cases, kill switch, booking):
written, not yet run.

`cli/assets/gateway/tests/test_repeat_text_layers.py` (handled case with an executed oracle (original and rewrite return the same value), guarded cases left intact and measured, shadow/on/off). Touches only its own module, `local_bind.py` and one catalog
row; no routing, fingerprint, `app.py`, `router.py` or tagline edits. Session-level means all text blocks of the request
(system text, then USER text, in order; never a `tool_result` or an assistant turn). The first copy always stays in full
and a later copy depends only on earlier text, so earlier bytes never change between turns and the provider's cached
prefix stays stable.
