# class_hoist: Repeated class attribute hoisting

Written 2026-12-21. Spec: the owner's `class-hoist 1` set, section B (`docs/infra-savings/2026-12-21-owner-layer-specs-digest.md`).
Engine: `2026-12-21-repeat-hoist-engine.md`. Module: `cli/assets/gateway/app/class_hoist.py`. Catalog row: `layer_catalog.py`.

## What it does

A plain class-body assignment whose whole statement repeats; only the assigned value is shortened.

Wire form of a later copy: `TABLE = ...  # same value as A.TABLE above`

## Guardrails as built

- Counted over the python-fenced blocks of the WHOLE request (system text, then USER text, in order), never a
  `tool_result`, an assistant turn or a thinking block. The first 4 occurrences stay byte-identical; only from the FIFTH identical copy on (a pattern must appear four times).
- A later copy is replaced only by a form the model can resolve from text it still sees in the same request (the
  spec's local cache has no wire path). The result must parse, be shorter, and the line must end in nothing but a comment.
- The pattern key is `ast.dump` of the whole assignment. The class name is masked only when the statement names it
  outside the value (an annotation such as `list[Foo]`, which stays in place); a value that names its class is left in
  full. Any other difference is a different pattern and is sent in full.
- Stub bodies (`pass`, `...`, a lone docstring) are never counted. A rewrite that saves less than the comment costs is
  skipped (`skipped.no_gain`). Blocks over 60,000 characters or that do not parse are left alone.
- Pure and prefix-stable: a later copy depends only on earlier text, so earlier messages never change between turns.

Added 2026-12-24, in `class_hoist.py` (three cases where "same value as" was false or lossy; not a proof of every case,
see the patch notes):

- A value that reads a name its own class body binds, names its own class, `__class__`, a private `__x` or a bare
  `super()` is left in full (`skipped.class_local`). Before this, `total = base * 3` in two classes with different
  `base` was reported to the model as the same value.
- A value holding a comment is left in full (`skipped.comment`); the rewrite deleted it.
- A nested class is labelled by its path (`Book.Meta.ordering`), so different `Meta` classes are not one label.

## Kill switch and numbers

`CHEAPER_LAYER_CLASS_HOIST` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and
`x-cheaper-literal` for full fidelity. Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed
over 3.5, no tokenizer, no measured saving on real traffic yet; a separate category from routing savings.

## Tests and what it touches

`cli/assets/gateway/tests/test_repeat_hoist_layers.py` (shortened after the threshold, unique pattern in full, first
copies identical, pure and prefix-stable, shadow/on/off, session-level counting across messages). Touches only its own
module, `repeat_hoist.py`, `repeat_detect.py` and one catalog row; no routing, fingerprint or app edits.
`cli/assets/gateway/tests/test_class_hoist.py` pins the 2026-12-24 guards, the fifth-copy boundary, the disable-all
switch and the event's token estimate with its basis.

## Audit against the owner's spec, 2026-12-24

Verdicts were read from the code; the runs behind the tests and latency rows are under "Measured".
"Observed" means the code line was read or the run was made.

| Requirement (spec sections 1, 7, 8) | Verdict | Basis |
| --- | --- | --- |
| Only after four appearances (1.3) | met, stricter: four stay in full, the fifth is the first replaced | observed, `repeat_hoist._rewrite_block` `n <= threshold` |
| "More than three times" (1.2) | open reading: a fourth copy is not shortened. All repeat layers read "after N" this way | observed; owner's call, threshold lives in `repeat_detect.SPECS` |
| Repeated replaced by a reference, unique left in full | met | observed; tests exist |
| Session-level table sent once | differs: no table; later copies point at the first copy, which stays in the request. A proxy on a stateless API has nowhere else to send a table from | observed, `repeat_hoist` docstring |
| Full attributes remain in the local cache | differs: nothing extra is stored; the client keeps and resends its own history | observed |
| Hoistings logged with tokens saved | met: estimate (characters / 3.5) with its basis, booked only when applied and the call succeeded | observed, `more_layers._Sink.flush_code` |
| Tokens and dollars as distinct categories (7) | met in the ledger (`layer_events`); not met on screen: tagline and dashboard do not list this basis, so they show tokens and no dollars | observed: `git grep` finds the basis in neither; `LAYER_BASES`, `LS_BASES` |
| Not blended with routing savings (7, 8) | met: its own `layer_events` rows | observed |
| Kill switch (8) | met: env, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`, `x-cheaper-literal`; default off | observed, `layer_kit.layer_mode`, `CodeLayer.pre_forward` |
| No routing, fingerprint or effort change (8) | met: imports are `repeat_detect`, `repeat_hoist`, `text_edit` | observed |
| p95 at most 200 ms (8) | **not met for large requests**: within it to about 200 KB of python, over it above about 235 KB (interpolated); 576 ms at 681 KB | observed, see Measured |
| Local only (8) | met: no network or model call | observed |

## Patch notes for files this lane does not own

- `repeat_hoist._State.first` keeps one label per pattern. If one `Class.attr` path is defined with two different values
  in two blocks of a request, "same value as X above" can be read as the nearer one. It affects every repeat layer. A fix
  is to skip a later copy when its label has also been seen with another key.
- The dollar display for code layers needs `chars_over_3.5_no_tokenizer` in `LAYER_BASES` (`cli/src/peek/tagline.js`)
  and `LS_BASES` (`dashboard.html`); another session holds that work.
- Not checked by `class_local`: a name from an enclosing function or the module (two functions that each define a
  class reading their own `base`), and a name bound by a `def`, import or `except` nested inside an `if`, `try` or loop
  of the class body.
- `repeat_hoist` parses the whole request's blocks on every new block, with no total bound. That keeps this layer over
  200 ms on large requests whatever the detector does. A whole-request size cut is not a fix: it would change earlier
  rewrites once a session grew past it and break the cached prefix.
- `repeat_detect.dump()` deep-copies the node even when there is nothing to mask.
- `repeat_detect._stmt_lists` reads `ast.match_case`, which does not exist before Python 3.10: on 3.9 two
  `lambda_to_def` tests fail, so that layer is likely silently inert there (cause inferred).
- "Same value" means the same expression text. A call that returns something new each time (`uuid4()`, `next(c)`) is
  still treated as equal; purity cannot be read from the source.

## Measured, 2026-12-24

At `origin/dev` `453363a5`, on the remote test machine (FMP), through heavy-run.

- pytest 9.0.2, Python 3.11: `test_class_hoist.py`, `test_repeat_hoist_layers.py`, `test_attribution_classes.py`,
  `test_profiles.py`: **236 passed**.
- Red control (the module as it was before these fixes, on the current engine): **5 of 10 new cases fail** (the comment,
  the nested label, and the private-name, `__class__` and self-naming values; the last differs only in the skip
  reason). The other five pass: three pin older behaviour, and two class-local cases are now also caught by the shared
  detector (`125d9e72`, landed while this lane was open).
- Latency, cold memo, `pre_forward`, Python 3.9.6, synthetic text that is all classes, 40 runs a size. "Shared" is the
  layer as it was before (the engine's detector); "module" is now.

| Python in the request | shared p95 | module p95 |
| --- | --- | --- |
| 10 KB | 19.8 ms | 9.3 ms |
| 50 KB | 93.3 ms | 43.7 ms |
| 100 KB | 184.3 ms | 85.6 ms |
| 200 KB | 364.5 ms | 169.3 ms |
| 681 KB | not measured on this engine | 575.6 ms |

The first version of the 2026-12-24 guards cost about 30 % on top of the engine (212.9 ms p95 at 100 KB); `475725ad`
removed that. Not measured: Python 3.11 latency, real traffic, CI.
