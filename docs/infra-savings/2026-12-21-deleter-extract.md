# deleter_extract: Repeated `@x.deleter` accessor extraction

Written 2026-12-21. Family doc: `2026-12-21-batch4-dunders-family.md`. Spec: the owner's "Cheaper 3" paste, section 2 (dunders), threshold 3.
Engine: `2026-12-21-repeat-hoist-engine.md`. Module: `cli/assets/gateway/app/deleter_extract.py`. Detector: `repeat_detect.py`. Row: `app/rows_b4_dunders.py`.

## What it does

Only a property `@x.deleter` method; getters and setters of other kinds are left to classprop_extract or their own toggle. It is the per-name toggle of `classprop_extract` for the `@x.deleter` accessor: a method whose normalized definition (class name and receiver masked)
has appeared at least three times in the python blocks of the request is shortened from the fourth identical copy on. The paste listed some
specs twice (the first paste's generic "dunder-method" and the per-name ones); each is ONE layer here.

Wire form of a later copy: `def __repr__(self): ...  # identical to Point.__repr__ above` (decorators and signature stay, only the body changes).

## Guardrails as built

- Counted over the python-fenced blocks of the WHOLE request (system text, then USER text, in order), never a `tool_result`, an assistant turn or a thinking block.
- The first 3 copies stay byte-identical; a unique method or only two copies is sent in full. Stub bodies (`pass`, `...`, a lone docstring) are never counted.
- Honesty: a method whose body names its own class, uses a zero-argument `super()`, `__class__` or a name-mangled private (`self.__x`) cannot be
  read from another class unchanged, so it is left intact and counted as `skipped.class_specific` (it never counts toward the threshold).
  This is stricter than `classprop_extract`, which has no such check.
- The result must parse, be shorter and the line must end in nothing but a comment; a rewrite saving less than the comment costs is `skipped.no_gain`.
- Interaction with `classprop_extract` (and `inst_extract`/`classprop_extract` where they overlap): when both are on, whichever runs first shortens the later
  copies and the other then sees stub bodies (`...`), which it never counts, so nothing is extracted twice. This layer detects ONLY its own name.
- Pure and prefix-stable: a later copy depends only on earlier text, so earlier messages never change between turns. No routing, effort or decide edits.

## Kill switch and numbers

`CHEAPER_LAYER_DELETER_EXTRACT` = off | shadow | on (default off), the `x-cheaper-layers-off` header, `CHEAPER_LAYERS_DISABLE`, and `x-cheaper-literal`.
Shadow records what `on` would remove. Savings are an ESTIMATE: characters removed over 3.5, no tokenizer, no measured saving on real traffic yet;
a separate category from routing savings. Overhead: one substring test per text without the needle, one `ast.parse` per python block otherwise.

## Tests and what it touches

`cli/assets/gateway/tests/test_b4_dunders.py` (oracle by executing the original and the shortened program, a unique or two-copy method untouched, class-specific
method untouched, shadow/on/off through `pre_forward`, generic-versus-named interaction). Touches its own module, `repeat_detect.py` (selector + SPECS entry),
`repeat_hoist.py` (the optional `Cand.skip` field, default off, existing layers unchanged) and its row in `rows_b4_dunders.py`.
