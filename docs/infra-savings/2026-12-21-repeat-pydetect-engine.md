# repeat_pydetect: detectors of const_expr, const_table, fmt_spec, type_cache, sig_cache and comment_promote

Written 2026-12-21. Module: `cli/assets/gateway/app/repeat_pydetect.py`. It adds detectors to the `repeat_hoist` request-level
engine (`2026-12-21-repeat-hoist-engine.md`) and one subclass, `UniqueRepeatLayer`.

## Detectors

| layer | pattern key | span a later copy replaces | threshold |
| --- | --- | --- | --- |
| const_expr | `ast.dump` of a maximal numeric constant expression (12+ chars) | the expression | 4th occurrence |
| const_table | `ast.dump` of a constant-leaf container (24+ chars) or a str constant (30+ chars) | the literal | 4th |
| fmt_spec | the f-string or `format()` spec | none (MEASURE-ONLY) | counts beyond the 3rd |
| type_cache | `ast.dump` of an annotation (18+ chars) | a value-less field annotation | 2nd |
| sig_cache | `ast.dump` of the arguments and return annotation | from `(` to the header colon | 2nd |
| comment_promote | the whitespace-normalised comment with a critical marker | the comment | 3rd |

## UniqueRepeatLayer

A back-reference is sound only if it names one earlier thing. `UniqueRepeatLayer` first runs the detector over all blocks of the
request and records the label and position of the first occurrence of each pattern. A copy of pattern K is neither counted nor
rewritten once a DIFFERENT pattern with the same label has its first occurrence ABOVE that copy (two variables called `x` with
different values, two classes both called `Foo` with different fields). The rule reads only text above the copy, so a block added
later can never change an earlier result and the provider's cached prefix stays stable.

## Limits

Python only (python-fenced blocks). The rewrite is validated by the engine: the block must parse and be shorter; the rest of the
line after the span must be blank or a comment. Tests: `cli/assets/gateway/tests/test_repeat_text_layers.py`.
