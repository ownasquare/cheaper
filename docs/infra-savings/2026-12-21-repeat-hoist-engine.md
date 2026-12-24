# repeat_hoist: the engine of the fourteen repeated-definition layers

Written 2026-12-21. Modules: `cli/assets/gateway/app/repeat_hoist.py` (engine), `repeat_detect.py` (detectors and the
layer table), one thin module per layer. Tests: `cli/assets/gateway/tests/test_repeat_hoist_layers.py`.
Layers: inst_extract, magic_extract, static_extract, staticmethod_extract, classmethod_extract, method_extract,
classprop_extract, classstatic_extract, decorator_extract, class_hoist, valid_extract, assert_extract (measure-only),
log_extract, lambda_to_def. Each has its own doc `2026-12-21-<id-with-hyphens>.md`.

## Why a new engine

`code_layer.CodeLayer` rewrites block by block, so it cannot know that a definition already appeared in an earlier block.
The spec asks for the opposite: the same pattern repeated across classes or blocks is sent in full for its first copies and
shortened afterwards. `repeat_hoist.RepeatLayer` is a `CodeLayer` subclass with the same surface (`pre_forward`,
`process_text`, `process_body`, `transform_source`, `post_usage`, `clear_memo`) whose `process_body` collects every
python fence of the request (system text first, then USER text, in order) into ONE ordered list and rewrites that list.

## "Session-level" without a session

The API is stateless: every request carries the whole conversation, so "session" means that ordered block list. A
detector yields candidates; the engine counts them in order and keeps the first N copies byte-identical (N = 3, class_hoist
4). A later copy is shortened using only text above it, so appending a turn never changes the bytes of earlier messages
and the provider's cached prefix stays stable. The output is a pure function of the ordered blocks (no clock, no budget),
memoized by a hash of the whole list (bounded by entries and characters like the CodeLayer memo).

## Wire form

The spec keeps the original in a local cache; there is no wire path for the model to ask for it. A later copy therefore
becomes a form the model resolves from text it still sees: the body (or call arguments, or assigned value) is replaced by
`...` plus a trailing comment naming the first occurrence, e.g. `def __repr__(self): ...  # identical to Point.__repr__
above`. Valid Python, so the block still parses. The original is not kept anywhere (only the bounded memo of the result).

## Safety checks in the engine

A candidate inside an already rewritten span is ignored; a rewrite must save more than the comment costs; the end of the
line must hold only a comment (so a `;` statement never loses its tail); each block must parse and be shorter, else it is
returned unchanged; a block over 60,000 characters or that does not parse is skipped and counted. Stubs are never counted.
Any exception returns the caller's text. A layer with no sound wire form (assert_extract) is measure-only: repeats beyond the
threshold are counted in `skipped.measured_repeat` and nothing changes.

## A reference must be true from where it stands (2026-12-24)

`methods` and `class_attrs` no longer mask the enclosing class name in the pattern key. Before, `return C3(...)` in
`C3` matched `return C0(...)` in `C0` and was replaced by "identical to C0.make above", which tells the model that
`C3.make` returns a `C0`. The same happened to `default = K4.build()` ("same value as K0.default above"), in
`inst_extract`, `magic_extract`, `staticmethod_extract`, `classmethod_extract`, `method_extract`, `classprop_extract`,
`classstatic_extract` and the engine detector under `class_hoist` (which already guarded itself). `class_attrs` also
leaves a value in full when it reads a name its own class body binds (skip `class_local`, the rule `class_hoist` uses).
Bodies that name one same class everywhere still collapse. The receiver name stays masked. Tests:
`cli/assets/gateway/tests/test_repeat_self_reference.py`.

Still open: a label is `Class.name` only, so two nested `Meta` classes give an ambiguous "Meta.x above"
(`class_hoist` uses the full path), and a rewritten span drops the comments inside it.

## Honest limits

Replacing a body by `...` is lossy as program text (the comment is the contract), and comments inside later copies are
dropped. Savings are estimates (characters over 3.5). Labels name the class and member (`Point.__repr__`); two classes
with one name make `above` ambiguous but never wrong. Nothing here touches routing, fingerprints, `app.py` or the tagline.
