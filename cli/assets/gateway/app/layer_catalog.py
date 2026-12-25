"""layer_catalog: the single table of the token-saving layers built from the owner's layer specs.

WHY A TABLE
-----------
Each layer needs the same four registrations: a name in `layer_kit.LAYERS` (so `layer_mode` can read its
switch), a `Feature` row (so the Features tab, `GET/PUT /api/v1/features`, the desktop panel and the web admin
page list and flip it), a doc, and a place in the request pipeline. Written by hand for ~180 layers that is
~720 edits in four shared files, and every one of them a merge conflict. Here a layer is ONE row; `layer_kit`
and `features` build their entries from it, and `more_layers.apply_more` runs the `code` rows in one generic stage.

This module imports nothing from the gateway (it is imported by `layer_kit` and `features`, which import each
other lazily), so it can never create an import cycle. A row is plain data:

    id      the layer name and the module name (`importlib.import_module(id)`)
    label   the Features tab label
    group   the Features tab group
    summary one honest sentence: what it does
    spec    where the owner's spec defines it
    kind    "code"    a pure Python-source rewrite run by `code_layer.CodeLayer` (generic apply_more stage)
            "plan"    a sampling-parameter planner (shadow-only, write-gated like temp_adapt)
            "advise"  an advisory scorer over context blocks or tools (shadow, never edits the request)
    doc     the layer's doc under docs/infra-savings/

Rows are appended before the sentinel comment below; nothing else in this file needs editing.
"""
from __future__ import annotations

import importlib
import inspect
import time
from typing import Any, Optional

import layer_timing                # imports nothing from the gateway: no cycle with layer_kit

ROWS: tuple = (
    {'id': 'lstrip_collapse', 'label': 'Local repeated string-lstrip collapsing (lstrip_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.lstrip(...)` calls on one string is folded to one literal when the receiver is a str literal, or to one call when every link repeats the same pure arguments.', 'spec': 'lstrip set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-lstrip-collapse.md'},
    {'id': 'rstrip_collapse', 'label': 'Local repeated string-rstrip collapsing (rstrip_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.rstrip(...)` calls on one string is folded to one literal when the receiver is a str literal, or to one call when every link repeats the same pure arguments.', 'spec': 'rstrip set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-rstrip-collapse.md'},
    {'id': 'ljust_collapse', 'label': 'Local repeated string-ljust collapsing (ljust_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.ljust(...)` calls is folded to one literal on a literal receiver, or to the single call with the largest width when every link has the same fill.', 'spec': 'ljust set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-ljust-collapse.md'},
    {'id': 'rjust_collapse', 'label': 'Local repeated string-rjust collapsing (rjust_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.rjust(...)` calls is folded to one literal on a literal receiver, or to the single call with the largest width when every link has the same fill.', 'spec': 'rjust set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-rjust-collapse.md'},
    {'id': 'center_collapse', 'label': 'Local repeated string-center collapsing (center_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.center(...)` calls is folded to one literal on a literal receiver, or to one call when every link repeats the same pure arguments.', 'spec': 'center set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-center-collapse.md'},
    {'id': 'join_collapse', 'label': 'Local repeated string-join collapsing (join_collapse)', 'group': 'Code text', 'summary': 'A nested chain of three or more `sep.join(...)` calls over str literals is folded to one literal.', 'spec': 'join set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-join-collapse.md'},
    {'id': 'insert_collapse', 'label': 'Repeated list-insert collapsing (insert_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.insert(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'insert set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-insert-collapse.md'},
    {'id': 'append_collapse', 'label': 'Repeated list-append collapsing (append_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.append(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'append set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-append-collapse.md'},
    {'id': 'set_add_collapse', 'label': 'Repeated set-add collapsing (set_add_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.add(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'add set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-set-add-collapse.md'},
    {'id': 'discard_collapse', 'label': 'Repeated set-discard collapsing (discard_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.discard(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'discard set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-discard-collapse.md'},
    {'id': 'clear_collapse', 'label': 'Repeated list-clear collapsing (clear_collapse)', 'group': 'Code text', 'summary': 'Three or more `.clear()` calls on a list, with only pure additions between, become one list construction when the list is bound just before; otherwise only the last clear and what follows survive. A `# keep` comment in the block leaves it alone.', 'spec': 'clear set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-clear-collapse.md'},
    {'id': 'set_clear_collapse', 'label': 'Repeated set-clear collapsing (set_clear_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.clear(...)` calls on a set bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Operations made dead by a later `.clear()` on a proven set are dropped.', 'spec': 'clear set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-set-clear-collapse.md'},
    {'id': 'dict_update_collapse', 'label': 'Repeated dict-update collapsing (dict_update_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.update(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'update set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-dict-update-collapse.md'},
    {'id': 'dict_clear_collapse', 'label': 'Repeated dict-clear collapsing (dict_clear_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.clear(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Operations made dead by a later `.clear()` on a proven dict are dropped.', 'spec': 'clear set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-dict-clear-collapse.md'},
    {'id': 'reverse_collapse', 'label': 'Repeated list-reverse collapsing (reverse_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.reverse(...)` calls on a list bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone. Three or more `.reverse()` calls on a proven list collapse to none or one by parity.', 'spec': 'reverse set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-reverse-collapse.md'},
    {'id': 'pop_collapse', 'label': 'Repeated dict-pop collapsing (pop_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `.pop(...)` calls on a dict bound by a literal in the same block are folded into one assignment of the final literal, only when shorter; a sequence with a comment such as `# keep` is left alone.', 'spec': 'pop set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-pop-collapse.md'},
    {'id': 'if_else_simplify', 'label': 'Constant if-else simplification (if_else_simplify)', 'group': 'Code text', 'summary': 'An if-else whose condition is a pure constant (const_eval) keeps only the taken branch, dedented, and drops the if-else syntax and the untaken branch; a false `if` with no else is removed. Skipped for blocks under 60 tokens (210 chars), non-constant conditions and one-line bodies.', 'spec': 'if-else set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-if-else-simplify.md'},
    {'id': 'while_else_simplify', 'label': 'Constant while-else simplification (while_else_simplify)', 'group': 'Code text', 'summary': '`while <false constant>: ... else: E` becomes E; `while <true constant>: B else: E` loses its else clause, only when B has no `break` that targets the loop. Under 70 tokens (245 chars) skipped.', 'spec': 'while-else set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-while-else-simplify.md'},
    {'id': 'for_else_simplify', 'label': 'Constant for-else simplification (for_else_simplify)', 'group': 'Code text', 'summary': "A for-else over a literal empty iterable (`()`, `[]`, `''`, `{}`) has a dead body and an else that always runs, so the whole statement becomes the else block. Under 70 tokens (245 chars) skipped.", 'spec': 'for-else set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-for-else-simplify.md'},
    {'id': 'try_simplify', 'label': 'Constant try-except simplification (try_simplify)', 'group': 'Code text', 'summary': 'A try-except whose body is only pass, constant expressions and constant-to-name assignments (so it cannot raise) keeps the body and drops the try/except; any call, attribute, subscript, name read, division, else or finally leaves the block alone. Under 60 tokens (210 chars) skipped.', 'spec': 'try-except set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-try-simplify.md'},
    {'id': 'finally_simplify', 'label': 'Constant finally simplification (finally_simplify)', 'group': 'Code text', 'summary': 'A finally block that is only `pass` or constant expressions runs nothing, so `try: B finally: pass` becomes B and a finally is dropped from a try-except. Sound whatever B does (return, break, continue included). Under 50 tokens (175 chars) skipped.', 'spec': 'finally set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-finally-simplify.md'},
    {'id': 'match_simplify', 'label': 'Constant match simplification (match_simplify)', 'group': 'Code text', 'summary': 'A match statement over a pure-constant subject keeps the body of the first case whose single literal (or `_`) pattern matches with no guard or a constant-true one, dedented; with no match it is removed. Any other pattern before the match leaves it alone. Needs Python 3.10+ syntax. A code block under 80 tokens (280 chars) is skipped.', 'spec': 'match set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-match-simplify.md'},
    {'id': 'match_const_simplify', 'label': 'Constant-subject match simplification (match_const_simplify)', 'group': 'Code text', 'summary': 'Same engine as match_simplify (one shared implementation) but it also accepts an `|` of literal patterns such as `case 1 | 2:`. Needs Python 3.10+ syntax. Under 80 tokens (280 chars) skipped.', 'spec': 'match-const set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-match-const-simplify.md'},
    {'id': 'with_simplify', 'label': 'Constant with simplification (with_simplify)', 'group': 'Code text', 'summary': "Python has no constant context manager, so the sound form is implemented: `with nullcontext():` / `with contextlib.nullcontext():` with no `as`, proven to be contextlib's own import in the same block, becomes its dedented body. Under 50 tokens (175 chars) skipped.", 'spec': 'with set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-with-simplify.md'},
    {'id': 'with_else_simplify', 'label': 'Constant with-else simplification (with_else_simplify)', 'group': 'Code text', 'summary': 'Python has no with-else. The sound neighbour implemented: an `if <pure constant>:` whose taken branch is exactly one `with nullcontext():` collapses to that with-body in one edit. Under 60 tokens (210 chars) skipped.', 'spec': 'with-else set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-with-else-simplify.md'},
    {'id': 'ternary_flat', 'label': 'Constant ternary flattening (ternary_flat)', 'group': 'Code text', 'summary': 'A conditional expression `a if c else b` whose condition is a pure constant becomes the taken branch (parenthesised when the proved edit needs it). Under 40 tokens (140 chars) skipped.', 'spec': 'ternary set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-ternary-flat.md'},
    {'id': 'ternary_to_if', 'label': 'Ternary to if-else rewriting (ternary_to_if)', 'group': 'Code text', 'summary': '`name = a if c else b` and `return a if c else b` become an if/elif/else statement only when that text is shorter. It practically never is, so in practice this layer counts `not_shorter` candidates and rewrites nothing. Under 40 tokens (140 chars) skipped.', 'spec': 'ternary-to-if set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-ternary-to-if.md'},
    {'id': 'await_simplify', 'label': 'Constant await measurement (await_simplify)', 'group': 'Code text', 'summary': 'MEASURE ONLY: counts `await <pure constant>` in the event detail and rewrites nothing, because awaiting a constant raises TypeError and no rewrite preserves the program.', 'spec': 'await set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-await-simplify.md'},
    {'id': 'const_fold', 'label': 'Constant folding (const_fold)', 'group': 'Code text', 'summary': 'A pure-constant arithmetic, string, comparison, boolean or conditional expression (const_eval: literals only, nothing that could raise) is replaced by the literal Python itself computes, only when the text is shorter. `2 ** 10 + 1` becomes `1025`; `x + 1 * 2` becomes `x + 2`. Expressions on a line marked `# keep`/`# exact`/`# symbolic`, inside f-strings, or holding a comment are left alone.', 'spec': 'import-prune set, section 4', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-const-fold.md'},
    {'id': 'bool_simplify', 'label': 'Boolean simplification (bool_simplify)', 'group': 'Code text', 'summary': 'A pure-constant boolean sub-expression (comparison, not, and/or) becomes True/False or its exact value, and a LEADING constant operand of and/or is resolved: `True and x` becomes `x`, `0 and x` becomes `0` (x is never evaluated either way). A trailing constant is never dropped (`x and True` is not `x`). Under 80 tokens (280 chars) skipped.', 'spec': 'multi-line set, section 6', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-bool-simplify.md'},
    {'id': 'paren_reduce', 'label': 'Redundant parenthesis removal (paren_reduce)', 'group': 'Code text', 'summary': 'A grouping pair of parentheses is removed only when the re-parsed text has an `ast.dump` identical to the original block, so `x = (a * b) + c` loses it and `(a + b) * c` keeps it. Calls, subscripts and def parentheses are never candidates; a pair holding a comment or on a line marked `# keep`/`# explicit` stays. Under 60 tokens (210 chars) skipped.', 'spec': 'array-trunc set, section 6', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-paren-reduce.md'},
    {'id': 'fmt_simplify', 'label': 'Constant format folding (fmt_simplify)', 'group': 'Code text', 'summary': "A `.format(...)` or `%` call on a LITERAL template whose arguments are pure constants is replaced by the string it produces (Python's own formatting; attribute or index fields, `%(name)s`, `*` widths, the locale-dependent `n` type and huge widths are refused). Unresolved placeholders are never rewritten: the whole call folds or nothing does.", 'spec': 'constant-propagation set, section 6', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-fmt-simplify.md'},
    {'id': 'format_collapse', 'label': 'Format chain collapsing (format_collapse)', 'group': 'Code text', 'summary': 'A chain of three or more `.format(...)` or `%` links over a literal template with pure-constant arguments is folded to one string literal (the all-literal tier only: a chain over a variable is left alone). Chains under three are skipped.', 'spec': 'format set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-format-collapse.md'},
    {'id': 'incr_collapse', 'label': 'Increment collapsing (incr_collapse)', 'group': 'Code text', 'summary': 'Three or more consecutive `n += <int>` / `n -= <int>` statements on one name collapse to a single `n += <sum>`, but only when the statement just before is `n = <int literal>` (so n is provably an exact int; for an unknown n a float rounds differently and `__iadd__` may run code, so those are never touched).', 'spec': 'format set, section 4', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-incr-collapse.md'},
    {'id': 'concat_collapse', 'label': 'String concatenation collapsing (concat_collapse)', 'group': 'Code text', 'summary': 'Adjacent str literals in a `+` chain of three or more are merged into one literal, but only when everything to their left is provably a str (a str literal, an f-string, or a name bound exactly once to a str literal): `"a" + "b" + x` and `s + "a" + "b"` fold, `x + "a" + "b"` for an unknown x does not (its __add__ may differ).', 'spec': 'concat set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-concat-collapse.md'},
    {'id': 'fstring_simplify', 'label': 'Constant f-string folding (fstring_simplify)', 'group': 'Code text', 'summary': "An f-string whose every interpolation is a pure constant becomes a plain string literal (`f'v{1+1}'` becomes `'v2'`). An f-string that still holds a non-constant placeholder is left whole, because expression positions inside f-strings are unreliable before Python 3.12. Under 40 tokens (140 chars) skipped.", 'spec': 'dict-expand set, section 6', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-fstring-simplify.md'},
    {'id': 'tuple_expand', 'label': 'Small tuple-unpacking expansion (tuple_expand)', 'group': 'Code text', 'summary': 'A tuple unpacking of up to 4 pure constants into plain names becomes `a=1;b=2;c=3` only when that is shorter (it usually is for ints and short strings, never for long values). Larger unpackings, starred targets and non-constant sources are skipped.', 'spec': 'tuple set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-tuple-expand.md'},
    {'id': 'gen_expand', 'label': 'Small generator expansion (gen_expand)', 'group': 'Code text', 'summary': "A generator expression over a small constant source (5 elements or fewer), as the sole argument of sum/min/max/any/all/sorted/list/tuple/set/frozenset (builtin) or a str literal's join, is replaced by the list literal it would yield, only when shorter. A free-standing generator is never replaced (it is lazy and one-shot).", 'spec': 'gen set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-gen-expand.md'},
    {'id': 'list_expand', 'label': 'Small list-comprehension expansion (list_expand)', 'group': 'Code text', 'summary': 'A list comprehension over a small constant iterable (6 elements or fewer: a tuple, list, str or builtin range) whose element expression and filters are pure constants is replaced by the list literal it builds, only when that is shorter. A comprehension of a call such as `str(x)` never qualifies.', 'spec': 'list-expand set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-list-expand.md'},
    {'id': 'dict_expand', 'label': 'Small dict-comprehension expansion (dict_expand)', 'group': 'Code text', 'summary': 'A dict comprehension over a small constant source (5 items or fewer) whose key and value are pure constants is replaced by the dict literal it builds (duplicate keys resolved as Python does), only when shorter.', 'spec': 'dict-expand set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-dict-expand.md'},
    {'id': 'lambda_simplify', 'label': 'Immediately-invoked lambda simplification (lambda_simplify)', 'group': 'Code text', 'summary': '`(lambda x, y=2: x * y + 1)(3)` is replaced by its value when the arguments, defaults and body are all pure constants (const_eval substitution), only when shorter. A lambda with free names, calls or non-constant arguments is left alone. Under 30 tokens (105 chars) skipped.', 'spec': 'tuple set, section 6', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-lambda-simplify.md'},
    {'id': 'cf_flatten', 'label': 'Constant if/elif chain flattening (cf_flatten)', 'group': 'Code text', 'summary': 'An if/elif/else chain with pure-constant conditions is flattened to what can still run: a first constant condition inlines the taken arm; otherwise every constant `elif` is decided (a false arm is deleted, a true arm becomes the else and later arms are deleted), keeping the non-constant arms untouched. Same proved machinery as if_else_simplify, which only decides from the first condition. Under 100 tokens (350 chars) skipped.', 'spec': 'intern set, section 5', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-cf-flatten.md'},
    {'id': 'num_compress', 'label': 'Numeric literal compression (num_compress)', 'group': 'Code text', 'summary': 'An int or float literal is rewritten as the shortest text of the identical value AND type: ints choose decimal or hex, floats plain, `.5`, `5.` or scientific (`1000000.0` becomes `1e6`, `0.0001` becomes `1e-4`). Strings are never touched; a line marked `# exact`/`# keep` is left alone. Ints rarely shrink (no exact shorter form below 2**64).', 'spec': 'intern set, section 3', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-num-compress.md'},
    {'id': 'string_intern', 'label': 'String literal interning (string_intern)', 'group': 'Code text', 'summary': 'A str literal of 16+ characters used 2+ times in a python block becomes a module-level constant `_S1 = "..."` defined in the SAME block before its first use, every use then naming it, only when the block is shorter and the tree with the names put back equals the original. Never for f-strings, docstrings, `__all__`, annotations or match patterns. The spec\'s local expansion has no wire path, so the definition stays in the block.', 'spec': 'intern set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-string-intern.md'},
    {'id': 'multiline_collapse', 'label': 'Multi-line string collapsing (multiline_collapse)', 'group': 'Code text', 'summary': 'A str literal spread over lines (implicit concatenation, or a triple-quoted string) is rewritten as one single-line literal of the identical VALUE (checked with literal_eval), only when shorter. Docstrings, f-strings, bytes and literals with a comment between pieces are left alone.', 'spec': 'multi-line set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-multiline-collapse.md'},
    {'id': 'ws_norm', 'label': 'Whitespace normalization (ws_norm)', 'group': 'Code text', 'summary': 'In python-tagged fences, runs of blank lines collapse to one and trailing spaces are stripped, never inside a multi-line string literal (found with tokenize) and never in a block marked `# literal` or `# exact`; the tree is compared before and after. Python fences only: other languages are left alone. Under 50 tokens (175 chars) skipped.', 'spec': 'fragment set, section 4', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-ws-norm.md'},
    {'id': 'comment_strip', 'label': 'Comment stripping (comment_strip)', 'group': 'Code text', 'summary': 'Python `#` comments (found with tokenize, so a `#` inside a string is never touched) are removed; a comment containing keep or essential, a shebang, an encoding line or a tool pragma (noqa, type:, pylint, mypy, fmt:) stays. Python fences only, not other languages. Under 80 tokens (280 chars) skipped.', 'spec': 'dead-branch set, section 4', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-comment-strip.md'},
    {'id': 'slice_simplify', 'label': 'Default slice bound elision (slice_simplify)', 'group': 'Code text', 'summary': '`x[None:5]`, `x[1:None]`, `x[::None]` drop the None bounds (the identical slice object, so sound for any receiver). `x[0:]`, `x[::1]`, `x[:len(x)]` are dropped only when the receiver is provably a builtin list, tuple, str or bytes (a display, or a name bound once by a plain assignment in the same scope); otherwise left alone. Under 30 tokens (105 chars) skipped.', 'spec': 'set-norm set, section 6', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-slice-simplify.md'},
    {'id': 'dict_norm', 'label': 'Duplicate dict key removal (dict_norm)', 'group': 'Code text', 'summary': 'In a dict display of 6+ entries, a repeated constant key is deduplicated the way Python does (first position, last value) when every value of that key is a plain literal; no sorting (it saves nothing and changes iteration order). Dicts under 6 keys, with `**`, or with non-literal duplicate values are left alone.', 'spec': 'dict-norm set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-dict-norm.md'},
    {'id': 'split_collapse', 'label': 'Indexed split chain folding (split_collapse)', 'group': 'Code text', 'summary': '`"...".split(a)[i].split(b)[j].split(c)[k]` on a str literal receiver (three or more indexed links) is evaluated and replaced by the resulting literal, only when shorter. Bare chained splits are an AttributeError and do not exist. A chain on a non-literal receiver, or one that would raise, is only counted, never rewritten (measure-only), so the layer rarely fires.', 'spec': 'split set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-split-collapse.md'},
    {'id': 'dead_branch', 'label': 'Dead branch removal (dead_branch)', 'group': 'Code text', 'summary': '`if <constant false>:` with no else, and statements after an unconditional return, raise, continue or break in the same block, are deleted as whole lines (or become `pass` when alone) unless they bind a name used elsewhere or hold yield, await, global or nonlocal. Under 150 tokens (525 chars) skipped; blocks reading their own namespace are skipped.', 'spec': 'dead-branch set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-dead-branch.md'},
    {'id': 'import_prune', 'label': 'Unused import pruning (import_prune)', 'group': 'Code text', 'summary': 'Top-level standard-library imports whose bound name appears nowhere in the block (as a Name or as a word in any string) are removed; third-party, relative, `__future__`, star, `__all__`, try/if-nested and marked (keep, noqa) imports are never touched, because importing runs code. Under 100 tokens (350 chars) skipped; blocks reading their own namespace are skipped.', 'spec': 'import-prune set, section 1', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-import-prune.md'},
    {'id': 'inst_extract', 'label': 'Repeated instance-method extraction (inst_extract)', 'group': 'Code text', 'summary': 'An instance method (a class-body function other than a classmethod, staticmethod, property accessor, dunder or `cls`-receiver method; other decorators are part of the pattern) whose whole definition, with the receiver name masked, repeats across classes. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`def area(self): ...  # identical to Square.area above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'lstrip 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-inst-extract.md'},
    {'id': 'magic_extract', 'label': 'Repeated magic-method extraction (magic_extract)', 'group': 'Code text', 'summary': 'A dunder method (`__repr__`, `__eq__`, `__hash__`, ...) whose definition repeats across classes. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`def __repr__(self): ...  # identical to Point.__repr__ above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'format 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-magic-extract.md'},
    {'id': 'static_extract', 'label': 'Repeated module-level function extraction (static_extract)', 'group': 'Code text', 'summary': 'A module-level function pasted again, unchanged, in several python blocks of the session. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`def slugify(text): ...  # identical to slugify above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'join 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-static-extract.md'},
    {'id': 'staticmethod_extract', 'label': 'Repeated staticmethod extraction (staticmethod_extract)', 'group': 'Code text', 'summary': 'A `@staticmethod` whose definition repeats across classes. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`@staticmethod def parse(raw): ...  # identical to A.parse above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'rjust 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-staticmethod-extract.md'},
    {'id': 'classmethod_extract', 'label': 'Repeated classmethod extraction (classmethod_extract)', 'group': 'Code text', 'summary': 'A `@classmethod` whose definition (receiver `cls` masked) repeats across classes. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`@classmethod def create(cls, **kw): ...  # identical to A.create above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'ljust 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-classmethod-extract.md'},
    {'id': 'method_extract', 'label': 'Repeated class-method extraction (cls receiver) (method_extract)', 'group': 'Code text', 'summary': "The owner's `class-method` kind: a method whose first parameter is `cls` but which has no `@classmethod` (a metaclass method, `__new__`, `__init_subclass__`). Real `@classmethod` is classmethod_extract. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`def __new__(cls, *a): ...  # identical to A.__new__ above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.", 'spec': 'split 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-method-extract.md'},
    {'id': 'classprop_extract', 'label': 'Repeated class property extraction (classprop_extract)', 'group': 'Code text', 'summary': 'A `@property` (also cached_property, `.setter`, `.getter`, `.deleter`) whose definition repeats across classes. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`@property def name(self): ...  # identical to A.name above`), from the fourth identical copy on. A body that names its own class, `super()` or a private name is sent in full, and a setter, getter or deleter pointer says which one it means. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'rstrip 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-classprop-extract.md'},
    {'id': 'classstatic_extract', 'label': 'Repeated class-level static attribute extraction (classstatic_extract)', 'group': 'Code text', 'summary': 'A class-level static member (`ClassVar[...]` annotated, `__slots__`, `__match_args__`) whose whole statement repeats across classes. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`__slots__ = ...  # same value as A.__slots__ above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'center 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-classstatic-extract.md'},
    {'id': 'decorator_extract', 'label': 'Repeated decorator extraction (decorator_extract)', 'group': 'Code text', 'summary': 'A decorator CALL with arguments (for example `@retry(times=3, delay=2.0)`) repeated identically on several functions or classes; only the argument list is shortened. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`@retry(...)  # same arguments as @retry on fetch above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'tuple 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-decorator-extract.md'},
    {'id': 'class_hoist', 'label': 'Repeated class attribute hoisting (class_hoist)', 'group': 'Code text', 'summary': 'A plain class-body assignment whose whole statement repeats; only the assigned value is shortened. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`TABLE = ...  # same value as A.TABLE above`), from the FIFTH identical copy on (a pattern must appear four times). The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'class-hoist 1 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-class-hoist.md'},
    {'id': 'valid_extract', 'label': 'Repeated validation guard extraction (valid_extract)', 'group': 'Code text', 'summary': 'A guard `if <test>: raise X(<args>)` with no else, repeated identically; the test stays, only the raise arguments are shortened. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`if not isinstance(x, int): raise TypeError(...)  # identical guard to "not isinstance(x, int)" in f above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'class-hoist 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-valid-extract.md'},
    {'id': 'assert_extract', 'label': 'Repeated assertion measurement (assert_extract)', 'group': 'Code text', 'summary': 'MEASURE ONLY. A repeated `assert` carries its meaning where it stands, so no wire form is sound and nothing is rewritten; repeats past the third are counted. Nothing is rewritten; the event detail carries `skipped.measured_repeat`.', 'spec': 'dict-expand 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-assert-extract.md'},
    {'id': 'log_extract', 'label': 'Repeated logging call extraction (log_extract)', 'group': 'Code text', 'summary': 'A logging call statement (`logger.info(...)`, receiver name containing `log`) repeated identically; only the arguments are shortened. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`logger.info(...)  # identical call to logger.info in load above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.', 'spec': 'gen 2 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-log-extract.md'},
    {'id': 'lambda_to_def', 'label': 'Repeated lambda reuse (lambda_to_def)', 'group': 'Code text', 'summary': "`name = lambda ...` repeated in one statement list of one scope. The spec's separate def would rewrite the first copies, so the sound prefix-stable form is reuse of the first name: `g = f`. A later copy keeps its signature or head and gets `...` plus a comment naming the first occurrence (`g = f  # same lambda as f above`), from the fourth identical copy on. The first copies stay byte-identical; the python blocks of the whole request (system and user text) are read in order, so earlier bytes never change between turns.", 'spec': 'ljust 6 set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-lambda-to-def.md'},
    {'id': 'const_expr', 'label': 'Repeated constant-expression references (const_expr)', 'group': 'Code text', 'summary': 'A numeric constant expression of 12+ characters (`60 * 60 * 24 * 365 * 100 * ...`) seen three times in the python blocks of one request keeps those copies in full; the fourth and later become `...  # same value as NAME above`, only when shorter, only when the label names one value, and only at the end of a line. Never rewritten inside f-strings.', 'spec': 'concat set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-const-expr.md'},
    {'id': 'const_table', 'label': 'Repeated constant-table references (const_table)', 'group': 'Code text', 'summary': 'A literal dict/list/tuple/set of constants (24+ chars) or a long string constant (30+ chars) seen three times in the python blocks of one request keeps those copies in full; the fourth and later become `...  # same value as NAME above`, only when shorter, only when the label names one value, and only at the end of a line.', 'spec': 'dict-norm set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-const-table.md'},
    {'id': 'fmt_spec', 'label': 'Repeated format-spec measurement (fmt_spec)', 'group': 'Code text', 'summary': 'MEASURE ONLY: counts f-string format specs and `format(x, "spec")` specs repeated beyond the third time in `skipped.measured_repeat` and rewrites nothing, because a spec lives inside a replacement field where no back-reference form is sound.', 'spec': 'dict-update set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-fmt-spec.md'},
    {'id': 'pure_collapse', 'label': 'Repeated pure-call collapsing (pure_collapse)', 'group': 'Code text', 'summary': 'Three or more identical calls to a pure builtin or math function on the same arguments in one straight-line run of one function body: the first copy becomes `(_pc1 := call)` and later copies `_pc1`, only when no assignment to an argument name, no heap store and no non-pure call lies between and the net saving is 8+ characters; otherwise the repeats are only counted.', 'spec': 'class-hoist set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-pure-collapse.md'},
    {'id': 'attr_collapse', 'label': 'Repeated attribute-access collapsing (attr_collapse)', 'group': 'Code text', 'summary': 'Three or more identical attribute chains (`self.config.settings.timeout`) in one straight-line run of one function body: the first copy becomes `(_ac1 := chain)` and later copies `_ac1`, only when no assignment to a name in the chain, no attribute or subscript store and no non-pure call lies between and the net saving is 8+ characters; otherwise the repeats are only counted.', 'spec': 'tuple set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-attr-collapse.md'},
    {'id': 'sub_collapse', 'label': 'Repeated subscript collapsing (sub_collapse)', 'group': 'Code text', 'summary': 'Three or more identical constant-index subscripts (`data["key"]`) in one straight-line run of one function body: the first copy becomes `(_sc1 := data["key"])` and later copies `_sc1`, only when no assignment to a name in the expression, no attribute or subscript store, no augmented assignment to a name that may be the container and no non-pure call lies between, the first copy is not in an `assert` or an annotation, and the net saving is 8+ characters; otherwise the repeats are only counted.', 'spec': 'gen set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-sub-collapse.md'},
    {'id': 'method_collapse', 'label': 'Repeated pure-method collapsing (method_collapse)', 'group': 'Code text', 'summary': 'Three or more identical calls of an allow-listed pure str-style method (`label.replace(...)`) on the same receiver in one straight-line run of one function body: the first copy becomes `(_mc1 := call)` and later copies `_mc1`, only when the receiver is not reassigned, no heap store and no non-pure call lies between, no `# mutable` marker is present and the net saving is 8+ characters; otherwise the repeats are only counted.', 'spec': 'dict-expand set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-method-collapse.md'},
    {'id': 'type_cache', 'label': 'Repeated type-annotation references (type_cache)', 'group': 'Code text', 'summary': 'A type annotation of 18+ characters already sent in full once in the request: a later value-less field annotation becomes `name: ...  # same type as Cls.field above`, only when shorter and the label names one annotation. Parameter and return annotations are only counted (no sound reference form fits mid-line).', 'spec': 'list-expand set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-type-cache.md'},
    {'id': 'sig_cache', 'label': 'Repeated function-signature references (sig_cache)', 'group': 'Code text', 'summary': 'A function whose parameters, defaults and return annotation equal an earlier one already sent in full: the header from `(` to the colon becomes `(*_, **__):  # same signature as Cls.f above`, which stays valid Python, only when shorter, the label names one signature and the body starts on a later line.', 'spec': 'array-trunc set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-sig-cache.md'},
    {'id': 'comment_promote', 'label': 'Repeated critical-comment references (comment_promote)', 'group': 'Code text', 'summary': 'A comment carrying IMPORTANT, NOTE:, WARNING or CRITICAL repeated more than twice in the python blocks of one request keeps its first two copies; the third and later become `# repeat of "first 24 chars..." above`, only when shorter and unambiguous. Comments without a marker are never read.', 'spec': 'array-trunc set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-comment-promote.md'},
    {'id': 'alias_control', 'label': 'Import alias shortening in comments (alias_control)', 'group': 'Code text', 'summary': 'In a comment of the same python block, the full name of a module imported once as `import pkg as alias` becomes the alias (`numpy.linalg` to `np.linalg`) when shorter. It never changes an import or any code, skips imports marked `# full name`, paths, URLs and directive comments.', 'spec': 'dict-norm set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-alias-control.md'},
    {'id': 'template_specialize', 'label': 'Repeated filled-template references (template_specialize)', 'group': 'Prompt text', 'summary': 'A prose line of 60+ characters that carries filled values (a digit, a quoted string, a CamelCase name or a path) and has appeared twice in full in the system and user text of one request: the third and later identical copies become `[same as "first 24+ chars..." above]`, only when shorter and when the quoted head is unique. Never inside code fences or inline code.', 'spec': 'intern set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-template-specialize.md'},
    {'id': 'boilerplate_extract', 'label': 'Repeated boilerplate-paragraph references (boilerplate_extract)', 'group': 'Prompt text', 'summary': 'A prose paragraph of 40+ tokens (140 chars) repeated more than twice in the system and user text of one request: the third and later copies become `[same paragraph as "first 24+ chars..." above]`, but a copy is replaced only once the repeats seen so far would save 80 tokens (280 chars) in total. Never inside code fences or inline code.', 'spec': 'fragment set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-boilerplate-extract.md'},
    {'id': 'entity_coref', 'label': 'Entity coreference after a full mention (entity_coref)', 'group': 'Prompt text', 'summary': 'After one full mention in prose, a repeated file path becomes `.../basename` and a qualified dotted name `...Class.method`, only when that tail names one of the entities seen above and the text is 8+ characters shorter. Never inside code fences, inline code or URLs.', 'spec': 'dead-branch set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-entity-coref.md'},
    {'id': 'url_short', 'label': 'Repeated long-URL references (url_short)', 'group': 'Prompt text', 'summary': 'A URL of 40+ characters already written in full earlier in the system or user text of one request becomes `[=URL "unique head..."]`; shorter URLs, URLs inside code, and URLs whose head cannot be made unique stay in full. A key-to-URL map has no wire path, so the reference quotes the first occurrence.', 'spec': 'list-expand set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-url-short.md'},
    {'id': 'synonym_compress', 'label': 'Verbose-phrase compression (synonym_compress)', 'group': 'Prompt text', 'summary': 'A curated dictionary of 40 verbose phrases (`in order to` to `to`, `due to the fact that` to `because`) applied as a final pass over prose only: never inside code fences, inline code, a double-quoted span, or a text marked `[literal]`. Stateless: each text is rewritten alone.', 'spec': 'dead-branch set, section B', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-synonym-compress.md'},
    {'id': 'mirostat_eta_adapt', 'label': 'Mirostat-eta reduction for deterministic requests (mirostat_eta_adapt)', 'group': 'Sampling', 'summary': 'For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from temp_adapt.deterministic_signals) it records lowering mirostat_eta by 0.1 to no lower than 0.01. Open-ended requests keep the original value.', 'spec': 'lstrip 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-mirostat-eta-adapt.md'},
    {'id': 'eta_adapt', 'label': 'Eta-cutoff reduction for deterministic requests (eta_adapt)', 'group': 'Sampling', 'summary': 'For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from temp_adapt.deterministic_signals) it records lowering eta_cutoff by 0.05 to no lower than 0.01. Open-ended requests keep the original value.', 'spec': 'join 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-eta-adapt.md'},
    {'id': 'topa_adapt', 'label': 'Top-a reduction for deterministic requests (topa_adapt)', 'group': 'Sampling', 'summary': 'For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from temp_adapt.deterministic_signals) it records lowering top_a by 0.1 to no lower than 0. Open-ended requests keep the original value.', 'spec': 'rstrip 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-topa-adapt.md'},
    {'id': 'topk_adapt', 'label': 'Top-k reduction for deterministic requests (topk_adapt)', 'group': 'Sampling', 'summary': 'For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from temp_adapt.deterministic_signals) it records lowering top_k by 20 to no lower than 10. Open-ended requests keep the original value.', 'spec': 'dict-expand 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-topk-adapt.md'},
    {'id': 'typicalp_adapt', 'label': 'Typical-p reduction for deterministic requests (typicalp_adapt)', 'group': 'Sampling', 'summary': 'For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from temp_adapt.deterministic_signals) it records lowering typical_p by 0.1 to no lower than 0.5. Open-ended requests keep the original value.', 'spec': 'split 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-typicalp-adapt.md'},
    {'id': 'topk_anneal', 'label': 'Top-k annealing over a long session (topk_anneal)', 'group': 'Sampling', 'summary': 'Once a conversation has more than 6 user turns (counted from the request body) it records moving top_k by -5 per further turn, never past 10.', 'spec': 'format 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-topk-anneal.md'},
    {'id': 'freq_anneal', 'label': 'Frequency-penalty annealing over a long session (freq_anneal)', 'group': 'Sampling', 'summary': 'Once a conversation has more than 6 user turns (counted from the request body) it records moving frequency_penalty by +0.03 per further turn, never past 1.', 'spec': 'concat 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-freq-anneal.md'},
    {'id': 'presence_anneal', 'label': 'Presence-penalty annealing over a long session (presence_anneal)', 'group': 'Sampling', 'summary': 'Once a conversation has more than 6 user turns (counted from the request body) it records moving presence_penalty by +0.02 per further turn, never past 1.', 'spec': 'dict-update 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-presence-anneal.md'},
    {'id': 'temp_anneal', 'label': 'Temperature annealing over a long session (temp_anneal)', 'group': 'Sampling', 'summary': 'Once a conversation has more than 6 user turns (counted from the request body) it records moving temperature by -0.02 per further turn, never past 0.1.', 'spec': 'gen 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-temp-anneal.md'},
    {'id': 'topp_anneal', 'label': 'Top-p annealing over a long session (topp_anneal)', 'group': 'Sampling', 'summary': 'Once a conversation has more than 6 user turns (counted from the request body) it records moving top_p by -0.01 per further turn, never past 0.6.', 'spec': 'class-hoist 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-topp-anneal.md'},
    {'id': 'length_topp', 'label': 'Top-p second-threshold reduction (length_topp)', 'group': 'Sampling', 'summary': 'Once a conversation has more than 20 user turns it records ONE step of -0.02 on top_p, never past 0.5 (the second, longer-session threshold).', 'spec': 'ljust 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-length-topp.md'},
    {'id': 'length_freq', 'label': 'Frequency-penalty second-threshold reduction (length_freq)', 'group': 'Sampling', 'summary': 'Once a conversation has more than 20 user turns it records ONE step of -0.02 on frequency_penalty, never past 0 (the second, longer-session threshold).', 'spec': 'rjust 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-length-freq.md'},
    {'id': 'length_temp', 'label': 'Temperature second-threshold reduction (length_temp)', 'group': 'Sampling', 'summary': 'Once a conversation has more than 20 user turns it records ONE step of -0.03 on temperature, never past 0.05 (the second, longer-session threshold).', 'spec': 'center 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-length-temp.md'},
    {'id': 'rep_adapt', 'label': 'Repetition-penalty raise for looping task classes (rep_adapt)', 'group': 'Sampling', 'summary': 'For a task class whose logged rate (loop_rate) is at least 0.25 on at least 200 requests it records moving repetition_penalty by +0.25, never past 1.2. With no history provider it records skip:no_history.', 'spec': 'tuple 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-rep-adapt.md'},
    {'id': 'freq_adapt', 'label': 'Frequency-penalty raise for repetitive task classes (freq_adapt)', 'group': 'Sampling', 'summary': 'For a task class whose logged rate (repeat_rate) is at least 0.25 on at least 200 requests it records moving frequency_penalty by +0.2, never past 1. With no history provider it records skip:no_history.', 'spec': 'list-expand 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-freq-adapt.md'},
    {'id': 'complexity_temp', 'label': 'Temperature reduction for low-complexity requests (complexity_temp)', 'group': 'Sampling', 'summary': 'For a low-complexity request (no code fence, under 400 characters, none of the complexity keywords) it records lowering temperature by 0.2, never below 0.1.', 'spec': 'dict-update 5, phase two set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-complexity-temp.md'},
    {'id': 'length_prior', 'label': 'Typical-length note for short-answer task classes (length_prior)', 'group': 'Sampling', 'summary': 'For a task class whose logged median output is under 120 tokens it records adding one short system note of the typical length. It never changes the request.', 'spec': 'dict-norm 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-length-prior.md'},
    {'id': 'stop_opt', 'label': 'Tested per-vendor extra stop sequences (stop_opt)', 'group': 'Sampling', 'summary': "For a vendor with an explicitly tested entry in sampling_plan.VENDOR_STOPS (empty today) it records the extra stop sequences it would append to the caller's own list, which is always kept. The table is meant to be updated only from logged early stops.", 'spec': 'import-prune 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-stop-opt.md'},
    {'id': 'stop_extend', 'label': 'Per-class stop sequence that ended most past answers (stop_extend)', 'group': 'Sampling', 'summary': "For a task class where one stop sequence ended at least 70 percent of prior answers (history kind stop_end, 200+ answers) it records appending that stop sequence to the caller's own list.", 'spec': 'array-trunc 3 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-stop-extend.md'},
    {'id': 'short_answer', 'label': 'Ultra-short answers for proven short-query classes (short_answer)', 'group': 'Sampling', 'summary': 'For a short single-line question classed yes_no, status or lookup, whose class has a logged short-answer success rate of at least 90 percent (history kind short_success, 200+ answers), it records the stop sequence it would append to constrain the answer to one line.', 'spec': 'batch C 5 set, section C', 'kind': 'plan', 'doc': 'docs/infra-savings/2026-12-21-short-answer.md'},
    {'id': 'age_density_drop', 'label': 'Old high-density block drop advice (age_density_drop)', 'group': 'Context', 'summary': 'ADVISORY. A block that nothing later refers to, is at least 4 turns old and has 3+ estimated tokens per distinct word is recorded as a drop (or, under twice that density, summary) candidate. Never edits the request; the keep-set (directive, error, open item, cache_control, current turn, required, open tool exchanges) is never marked. Thresholds are placeholders.', 'spec': 'lstrip 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-age-density-drop.md'},
    {'id': 'recency_reorder', 'label': 'Most-recently-referenced-first reorder advice (recency_reorder)', 'group': 'Context', 'summary': 'ADVISORY. Records how many text blocks would change slot if the blocks were ordered by the turn they were last referenced, most recent first. Position-sensitive blocks (ordered steps, tool blocks, the first block, a [position] marker) are never moved. Never edits the request.', 'spec': 'format 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-recency-reorder.md'},
    {'id': 'density_sum', 'label': 'Density-to-reference-rate summary advice (density_sum)', 'group': 'Context', 'summary': 'ADVISORY. A block whose density divided by its recent reference rate is over a threshold is recorded as an earlier-summary candidate: a dense block nobody refers to scores high, a dense block referenced every turn does not. Never edits the request. Thresholds are placeholders.', 'spec': 'join 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-density-sum.md'},
    {'id': 'age_compress', 'label': 'Old-block extra compression advice (age_compress)', 'group': 'Context', 'summary': 'ADVISORY. A block unreferenced for more than 6 turns (placeholder) and 80+ estimated tokens is recorded as a candidate for an additional summarize-or-truncate pass, with the estimated tokens it would free. Never edits the request.', 'spec': 'class-hoist 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-age-compress.md'},
    {'id': 'window_slide', 'label': 'Near-capacity sliding-window advice (window_slide)', 'group': 'Context', 'summary': "ADVISORY. When the estimated request is at 80 percent (placeholder) of the model's soft input threshold, the oldest blocks with little relevance to the current turn are recorded as drop or summary candidates until it would be back under 70 percent. Unknown model: skip:unknown_model. Never edits the request.", 'spec': 'tuple 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-window-slide.md'},
    {'id': 'freq_reorder', 'label': 'Reference-frequency system-segment reorder advice (freq_reorder)', 'group': 'Context', 'summary': 'ADVISORY. Records how many system-prompt segments would move if those most often referenced for the task class came first. The frequency comes from an injectable history provider or, with CHEAPER_FREQ_REORDER_LOCAL_HISTORY=1, an in-memory count of lexical references; with neither it records skip:no_history. The original order is kept. Never edits the request.', 'spec': 'rstrip 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-freq-reorder.md'},
    {'id': 'msg_reorder', 'label': 'Relevance system-segment reorder advice (msg_reorder)', 'group': 'Context', 'summary': 'ADVISORY. Records how many system-message segments would move if they were ordered by their logged relevance to the task class. The relevance comes only from an injectable history provider; with none it records skip:no_history. The original order is kept. Never edits the request.', 'spec': 'dict-expand 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-msg-reorder.md'},
    {'id': 'freq_compress', 'label': 'Low-reference-frequency compression advice (freq_compress)', 'group': 'Context', 'summary': 'ADVISORY. A block whose logged reference frequency is under 0.1 (placeholder) is recorded as a candidate for a stronger compression pass. The frequency comes only from an injectable history provider; with none it records skip:no_history. Never edits the request.', 'spec': 'center 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-freq-compress.md'},
    {'id': 'sim_merge', 'label': 'Adjacent similar-block merge advice (sim_merge)', 'group': 'Context', 'summary': 'ADVISORY. Two adjacent text blocks of one role with 0.8+ (placeholder) word overlap are recorded as a merge (shared content once plus unique suffixes), only when it would save 50 or more estimated tokens. Never edits the request.', 'spec': 'rjust 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-sim-merge.md'},
    {'id': 'eviction_predict', 'label': 'Low-reference-rate eviction advice (eviction_predict)', 'group': 'Context', 'summary': 'ADVISORY. A block unreferenced for 3+ turns whose logged reference rate is under 0.05 (placeholder) is recorded as an eviction (or, near the threshold, summary) candidate. The rate comes only from an injectable history provider; with none it records skip:no_history. Never edits the request.', 'spec': 'constant-propagation 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-eviction-predict.md'},
    {'id': 'preflight_budget', 'label': 'Pre-flight request budget advice (preflight_budget)', 'group': 'Context', 'summary': "ADVISORY. Estimates the whole request (chars / 3.5 plus the tool schema) against the model's soft input threshold from model_prices.json and records how many of the lowest-priority blocks it would drop to get under it, keeping every required block. Unknown model: skip:unknown_model. Never edits the request.", 'spec': 'dead-branch 5, phase two set, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-preflight-budget.md'},
    {'id': 'tool_batch', 'label': 'Independent tool-pair batching advice (tool_batch)', 'group': 'Tools', 'summary': 'ADVISORY. Recommends tool pairs issued together or in consecutive turns with no data dependence (seen 2+ times, never once dependent) and counts the turns that batching them would have saved. The gateway cannot merge calls, so it only records and edits nothing.', 'spec': 'tool_batch gen 5, phase two, set section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-tool-batch.md'},
    {'id': 'default_elide', 'label': 'Always-default tool argument advice (default_elide)', 'group': 'Tools', 'summary': 'ADVISORY. Counts tool arguments that equalled their schema default on every one of the last 5 calls (3+ calls, never required) and the history tokens they cost. Whether the user asked for the value is never read, so nothing is edited.', 'spec': 'default_elide ljust 5, phase two, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-default-elide.md'},
    {'id': 'incremental_tools', 'label': 'Manifest-first large tool result advice (incremental_tools)', 'group': 'Tools', 'summary': 'ADVISORY. Records tool results of 2,000+ estimated tokens from non-atomic tools that a manifest (path, size, shape) would replace, the tokens saved, and the per-tool re-ask miss rate (a tool above 10 percent is counted off). No range tool exists for the model, so nothing is edited.', 'spec': 'incremental_tools second-wave 4, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-incremental-tools.md'},
    {'id': 'tool_compress', 'label': 'By-type tool result reduction advice (tool_compress)', 'group': 'Tools', 'summary': 'ADVISORY. Records how many tool results of 200+ tokens (lists, objects, logs; not Read/Edit/Write) a by-type reducer would shorten and the tokens saved. The full result is not recoverable by the model and nonllm_compress owns the wired rewrite, so this edits nothing.', 'spec': 'tool_compress constant-propagation 4, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-tool-compress.md'},
    {'id': 'result_fingerprint', 'label': 'Repeated deterministic tool call advice (result_fingerprint)', 'group': 'Tools', 'summary': 'ADVISORY. For a tool call made more than once, records repeats whose results were byte-identical every time (a call whose repeats ever differ is counted non-deterministic and left alone). The gateway cannot skip a call, so nothing is edited; result_hash rewrites the same bytes.', 'spec': 'result_fingerprint import-prune 5, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-result-fingerprint.md'},
    {'id': 'result_hash', 'label': 'Repeated tool result back-reference (result_hash)', 'group': 'Tools', 'summary': 'A tool result of 100+ estimated tokens identical to an earlier result in the same request becomes a one-line back-reference to it. Decided once, in the last user message, reproduced byte for byte, self-disabled per tool above a 10 percent re-ask rate; stands down on thinking-checked models and context_management. Shadow is the control.', 'spec': 'result_hash concat 5, section D', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-result-hash.md'},
    {'id': 'fragment_cache', 'label': 'Repeated fragment advice (fragment_cache)', 'group': 'Tools', 'summary': 'ADVISORY. Counts paragraphs of 40+ estimated tokens that repeat inside one request (system, assistant text, tool results; never user text). A reference expanded locally avoids no billed token, so nothing is edited; only the model-visible saving is estimated.', 'spec': 'fragment_cache fragment 2, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-fragment-cache.md'},
    {'id': 'skeleton_reuse', 'label': 'Stable structural block advice (skeleton_reuse)', 'group': 'Tools', 'summary': "ADVISORY. Counts system blocks and tool definitions byte-identical to the session's previous request (digests only). No by-reference wire form exists, so nothing is edited; cache_prefix owns the cacheable head.", 'spec': 'skeleton_reuse fourth-wave 3, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-skeleton-reuse.md'},
    {'id': 'request_collapse', 'label': 'Identical in-flight request join (request_collapse)', 'group': 'Tools', 'summary': 'LIBRARY + SHADOW, SEAM NOT WIRED. Records an identical request (same fingerprint, no latency-sensitive header) arriving within 500 ms of another. Serving one upstream result to both needs a forwarding-path seam in app.py, owned by the decide-path owner, so nothing is joined.', 'spec': 'request_collapse fourth-wave 5, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-request-collapse.md'},
    {'id': 'model_race', 'label': 'Cheap-versus-next-tier race eligibility (model_race)', 'group': 'Tools', 'summary': 'LIBRARY + SHADOW, SEAM NOT WIRED. Records whether a request (explain, review, light code fix; not latency-sensitive) would be raced and the extra input tokens the second call would bill. The cost model, the 20 percent overrun auto-disable and the cancel plan are tested; two-upstream forwarding and stream cancellation need app.py, so no race is run.', 'spec': 'model_race net-new 4, section D', 'kind': 'advise', 'doc': 'docs/infra-savings/2026-12-21-model-race.md'},
    {'id': 'schema_delta', 'label': 'Similar-object array as columns and rows (schema_delta)', 'group': 'Tools', 'summary': 'A JSON array of 3+ objects that mostly share the first row\'s keys, in one text block of 1,200+ characters, is rewritten as {"columns": [...], "rows": [[...]]} so the keys are stated once. Every value is a byte-slice of the original and each rewrite is round-trip proved, else the block is untouched. Scope text (default), tool_result or both; shadow measures both and the cross-block repeat, which is never rewritten.', 'spec': 'dead-branch set, section 6', 'kind': 'code', 'doc': 'docs/infra-savings/2026-12-21-dead-branch-set-schema-delta.md'},
    # @@NEXT-ROW@@
)

# Libraries that exist and have NO sound entry in the request path today (the adoption pass, docs/infra-savings/
# 2026-12-21-adoption-table.md, records the evidence for each). Each still gets a Feature row so the Features tab,
# the desktop panel and the web admin list it with its reason; the row is `wired=False` and never editable, so a
# switch can never claim an effect it does not have. A layer leaves this list when it gains a `pre_forward` and
# moves to ADOPTED or ROWS.
HELD_ROWS: tuple = (
    {"id": "budget_allocator", "label": "Session budget allocator (budget_allocator)", "why": "advice for other layers, no request entry"},
    {"id": "cheap_validate", "label": "Cheap-model stream validator (cheap_validate)", "why": "it watches the response stream, which the request stage cannot see"},
    {"id": "context_pack", "label": "Context-window packing (context_pack)", "why": "a scorer that returns a plan and records no event"},
    {"id": "elision", "label": "Predictive tool-call elision (elision)", "why": "an observer; the client harness runs the tools"},
    {"id": "external_memory", "label": "External conversation memory (external_memory)", "why": "a per-session store with its own ingest and no mode switch"},
    {"id": "field_prune", "label": "Tool-result field pruning (field_prune)", "why": "a library nothing calls"},
    {"id": "packing", "label": "Provider-specific prompt packing (packing)", "why": "it edits cache_control lifetimes, whose order against hoist and delta those layers own"},
    {"id": "prefetch_elide", "label": "Prefetch elision (prefetch_elide)", "why": "a pure library with no entry"},
    {"id": "presence_adapt", "label": "Presence-penalty planner (presence_adapt)", "why": "it needs the family, served model and tier that only the decide path knows"},
    {"id": "prompt_drop", "label": "System-prompt segment dropping (prompt_drop)", "why": "a phase-two library with no pre_forward"},
    {"id": "template_select", "label": "Cost-aware prompt-template selection (template_select)", "why": "it picks a system-prompt template for the decide path"},
    {"id": "regex_simplify", "label": "Regex literal simplification (regex_simplify)", "why": "a pure library with no request stage: its measured ceiling is near zero, so it has no mode and no counters"},
    {"id": "env_collapse", "label": "Environment-lookup collapsing (env_collapse)", "why": "a shadow measurement and exact-span planner with no entry point in the request path"},
)


def held_kwargs(row: dict) -> dict:
    """The keyword arguments `features.Feature` takes for one held row: not wired, not live, on/off only."""
    why = row["why"]
    return dict(id=row["id"], label=row["label"], group="Not wired yet",
                summary="Library only, not callable from the request path yet: " + why + ".",
                states=("off", "on"), env=env_name(row["id"]), live=False, wired=False,
                proof="Held, not wired: " + why + ". See the adoption table for the evidence.",
                docs="docs/infra-savings/2026-12-21-adoption-table.md")


# ---------------------------------------------------------------------------------------------
# SEAM ROWS. A layer that is wired by its OWN small call in `app.py` rather than by the generic request stage,
# because what it watches is not the request body (here the response stream). It has no `pre_forward`, so it is
# NOT in `NAMES` or `RUN_NAMES` and the stage never calls it; it does get a Feature row (wired, live), a name in
# `layer_kit.LAYERS` (so `layer_mode` answers for it) and a doc. `module` is the importable module when it differs
# from the layer id (the id is the name `layer_kit` and the env variable use).
# ---------------------------------------------------------------------------------------------
SEAM_ROWS: tuple = (
    {"id": "constrain", "module": "constrained_decode", "label": "Grammar-completion detector (constrain, shadow only)",
     "group": "Observation", "states": ("off", "shadow"), "doc": "docs/infra-savings/2026-12-21-constrained-decode.md",
     "summary": "Observer only: for a request that declares a grammar (the x-cheaper-grammar header, or "
                "output_config.format), notes when the streamed JSON value or label closed and how much "
                "text followed. It cannot suppress a token or close the stream.",
     "proof": "Shadow estimates only; no saving is claimed or recorded. On one user's Claude Code "
              "traffic the text after the last grammar-valid token was about 0.0065% of output tokens; "
              "gateway-served traffic with a declared grammar is unmeasured until the flag has run."},
    # Wired by the one call `success_bias.seam(...)` in the /v1/messages handler, around `router.decide` (its
    # keyword-only `bias_tier`). It changes the MODEL, not the body, so the generic stage cannot run it.
    {"id": "success_bias", "module": "success_bias", "label": "Success-rate model preference (success_bias)",
     "group": "Model choice", "states": ("off", "shadow", "on"), "doc": "docs/infra-savings/2026-12-20-success-bias.md",
     "summary": "Serves a small, randomised share of eligible Claude requests one tier cheaper (sonnet to haiku in "
                "practice) and widens that share only while a non-inferiority bound says the cheaper tier is not "
                "worse. Never an auto-escalate, triage, passthrough, code fix or code generation request. `on` does "
                "nothing until an operator sets CHEAPER_SUCCESS_BIAS_TAU and ROUTER_LEARNING=record.",
     "proof": "Wired, default off. Shadow counts eligible requests and changes nothing. The outcome proxy (retry "
              "similarity) is unvalidated, the thresholds are placeholders and there is no real-traffic data, so "
              "no saving is measured; the dollar figure per request is a labelled gross estimate."},
)
SEAM_NAMES: tuple = tuple(r["id"] for r in SEAM_ROWS)


def seam_kwargs(row: dict) -> dict:
    """The keyword arguments `features.Feature` takes for one seam row."""
    return dict(id=row["id"], label=row["label"], group=row["group"], summary=row["summary"],
                states=tuple(row["states"]), env=env_name(row["id"]), live=True, wired=True,
                proof=row["proof"], docs=row["doc"])



def _family_rows(have: set) -> tuple:
    """Rows kept in `rows_<family>.py` files beside this module (each exposes `ROWS`). One file per family means
    parallel layer builds never edit the same file. A row whose id is already taken, or a file that fails to import, is skipped."""
    import glob
    import os
    out: list = []
    for path in sorted(glob.glob(os.path.join(os.path.dirname(os.path.abspath(__file__)), "rows_*.py"))):
        try:
            mod = importlib.import_module(os.path.basename(path)[:-3])
            rows = tuple(getattr(mod, "ROWS", ()))
        except Exception:
            continue
        for r in rows:
            if isinstance(r, dict) and r.get("id") and r["id"] not in have:
                have.add(r["id"])
                out.append(r)
    return tuple(out)


ROWS = ROWS + _family_rows({r["id"] for r in ROWS})
NAMES: tuple = tuple(r["id"] for r in ROWS)
BY_ID: dict = {r["id"]: r for r in ROWS}
CODE_NAMES: tuple = tuple(r["id"] for r in ROWS if r.get("kind") == "code")

# ---------------------------------------------------------------------------------------------
# ADOPTION (docs/infra-savings/2026-12-21-adoption-table.md). Older libraries that already have a
# request-body entry point run in the SAME generic stage as the catalog rows. `ADOPTED` is every id
# the stage runs beyond `NAMES`; `NEW_ROWS` registers the ones that had no Feature row before.
# ---------------------------------------------------------------------------------------------
_DOC = "docs/infra-savings/2026-12-21-{}.md"
NEW_ROWS: tuple = (
    {'id': 'diff_context', 'label': 'Repeated file read as a line diff (diff_context)', 'group': 'Tools', 'kind': 'code',
     'summary': 'A later read of a file already read in the same request is replaced by the lines that changed.',
     'spec': 'import-prune set, layer 2', 'doc': _DOC.format('import-prune-set-diff-context')},
    {'id': 'set_norm', 'label': 'Python set-literal deduplication (set_norm)', 'group': 'Code text', 'kind': 'code',
     'summary': 'Duplicate elements of a set literal in fenced Python are cut; the order is never changed.',
     'spec': 'setnorm set, layer 1', 'doc': _DOC.format('setnorm-set-set_norm')},
    {'id': 'temp_adapt', 'label': 'Adaptive temperature planner (temp_adapt)', 'group': 'Output length', 'kind': 'plan',
     'summary': 'Plans a lower temperature for deterministic requests and records it; writes nothing without the write gate.',
     'spec': 'fragment set, section 3', 'doc': _DOC.format('fragment-set-temp-adapt')},
    {'id': 'prompt_compress', 'label': 'System-prompt compression scorer (prompt_compress)', 'group': 'Tools', 'kind': 'advise',
     'summary': 'Scores which system-prompt segments are irrelevant to the task class; never writes the system prompt.',
     'spec': 'split set, section 5', 'doc': _DOC.format('split-set-prompt-compress')},
    {'id': 'tool_result_reuse', 'label': 'Repeated tool result reuse (tool_result_reuse)', 'group': 'Tools', 'kind': 'code',
     'summary': 'A repeated, policy-allowed tool result is replaced by a back-reference to its earlier copy.',
     'spec': 'tool-result reuse', 'doc': _DOC.format('tool-result-reuse')},
    {'id': 'rewrite', 'label': 'Local query rewriting (rewrite)', 'group': 'Code text', 'kind': 'code',
     'summary': 'A deterministic compressor over the user-visible part of a prompt; version 1, rule based.',
     'spec': 'net-new spec, section 1', 'doc': _DOC.format('query-rewrite')},
    {'id': 'except_extract', 'label': 'Repeated exception handler measurement (except_extract)', 'group': 'Code text', 'kind': 'advise',
     'summary': 'Counts repeated except handlers an extraction could save; shadow measurement only.',
     'spec': 'setnorm set', 'doc': _DOC.format('setnorm-set-except-extract')},
    {'id': 'sum_trigger', 'label': 'Cost-per-reference block ranking (sum_trigger)', 'group': 'Tools', 'kind': 'advise',
     'summary': 'Ranks tool results and assistant text by cost per reference; advisory, shadow only.',
     'spec': 'array-trunc set, section 5', 'doc': _DOC.format('array-trunc-set-sum-trigger')},
    {'id': 'incremental_inject', 'label': 'Large tool-result manifests (incremental_inject)', 'group': 'Tools', 'kind': 'code',
     'summary': 'Replaces a large Read or Grep result with a short manifest, the same manifest on every later turn; the model '
                'fetches a part through the harness\'s own Read or Grep. Never touches an error, an atomic tool, a thinking '
                'session or a result under 2,000 tokens. Different from incremental_tools, which only advises.',
     'spec': 'second-wave layer 4 (incremental tool-result injection)', 'doc': _DOC.format('incremental-inject'),
     'proof': 'The gateway cannot run a slice request itself (phase two), so the saving depends on the model fetching a part '
              'instead of the whole; the follow-up rate, the share of traffic without thinking and the quality effect are '
              'unmeasured. Shadow counts what it would do and changes nothing. Default off; estimates are characters over four.'},
    {'id': 'tool_diet', 'label': 'Heavy-tool diet (tool_diet)', 'group': 'Tools', 'kind': 'code',
     'summary': 'Counts the helper-server tools (Chrome DevTools, Desktop Commander, from tool_diet_registry.json) a request '
                'carries that nothing in the conversation asks for. Shadow only counts. On leaves them out of a request '
                'that asks for no thinking, has none in its history and would keep at least one tool; it is opt-in.',
     'spec': 'tool-diet design', 'doc': 'docs/tool-diet/2026-12-21-tool-diet-design.md',
     'default': 'shadow',
     'proof': 'Dropping tools edits the head of the cached prefix, which the provider says invalidates the whole cache, '
              'so it stands down on thinking. Shadow measures how often it could fire. No measured saving on '
              'real traffic yet; sizes are estimates at 4 characters a token. Watch-only by default (owner, 2026-12-24).'},
)
NEW_NAMES: tuple = tuple(r["id"] for r in NEW_ROWS)
NEW_BY_ID: dict = {r["id"]: r for r in NEW_ROWS}
# Layers whose mode is not "off" when no switch is set. `layer_kit`, `features` and the stage all read this one map.
DEFAULTS: dict = {r["id"]: r["default"] for r in NEW_ROWS if r.get("default")}

# Ids whose own module exposes `pre_forward(body, *, ...)` (module level, or a documented default instance).
ADOPTED_DIRECT: tuple = (
    "max_tokens_adapt", "topp_adapt", "loop_unroll", "structured_output", "type_strip", "branch_prune",
    "block_merge", "ast_diff", "prefix_fork", "var_elision", "dup_line", "docstring_compress",
    "partial_eval", "substring_hoist", "parallelism_throttle", "const_prop", "tokenizer_norm",
    "dead_code", "early_exit", "pre_inject", "cluster",
    "diff_context", "set_norm", "temp_adapt", "prompt_compress", "tool_result_reuse", "rewrite",
    "incremental_inject", "tool_diet")
# Ids reached through a thin adapter in `adopt_adapters.py` (the module has a sound body-level API but no pre_forward).
ADAPTER_IDS: tuple = ("error_template", "path_norm", "array_trunc", "model_switch", "effort_downgrade",
                      "depth_limit", "pattern", "except_extract", "sum_trigger")
ADOPTED: tuple = ADOPTED_DIRECT + ADAPTER_IDS
RUN_NAMES: tuple = NAMES + ADOPTED      # every layer the generic stage may run, in run order

# id -> module, where the module name differs from the id.
STAGE_MODULE: dict = {"cluster": "cluster_reuse", "tool_result_reuse": "tool_result_cache",
                      "rewrite": "query_rewrite", **{i: "adopt_adapters" for i in ADAPTER_IDS}}

# Adopted layers whose APPLY event is booked as a `layer_events` row by `more_layers._Sink`, exactly like a
# catalog `code` layer: body rewrites whose pre_forward emits `apply` with `est_tokens_avoided` AND `est_basis`
# and that book nothing themselves. Every other adopted layer is counted only (planners, observers) or books its
# own rows through its `post_usage` (ast_diff, substring_hoist, ...), so booking it here would count it twice.
BOOKED_NAMES: tuple = ("type_strip", "dup_line", "docstring_compress", "set_norm", "error_template", "path_norm")

# Adopted layers whose `post_usage` must run even when the provider call failed (it releases a slot).
POST_ALWAYS: tuple = ("parallelism_throttle",)

PROOF = {
    "code": "Unit-tested pure rewrite, default off, shadow first. The saving is an estimate (chars / 3.5, "
            "no tokenizer); no measured saving on real traffic yet.",
    "plan": "Planner only: it records the value it would set and writes nothing (the API rejects sampling "
            "fields on current models). No measured saving.",
    "advise": "Advisory scorer: it records what it would drop, reorder or summarize and never edits a "
              "request. No measured saving.",
}


def env_name(layer_id: str) -> str:
    return "CHEAPER_LAYER_" + layer_id.upper()


def feature_kwargs(row: dict, modes: tuple) -> dict:
    """The keyword arguments `features.Feature` takes for one row (`features` passes its own MODES)."""
    kind = row.get("kind", "code")
    return dict(id=row["id"], label=row["label"], group=row.get("group", "Code text"), summary=row["summary"],
                states=modes, env=env_name(row["id"]), live=True, wired=True,
                proof=row.get("proof") or PROOF.get(kind, PROOF["code"]), docs=row["doc"],
                default=row.get("default", "off"))


def load(name: str) -> Optional[Any]:
    """The layer module for a catalog name, or None when it cannot be imported (a broken layer must never
    take the gateway down: the caller counts it and moves on)."""
    try:
        mod = importlib.import_module(STAGE_MODULE.get(name, name))
        if name in ADAPTER_IDS:
            return mod.STAGES.get(name)          # a namespace with a `pre_forward` (adopt_adapters.py)
        return mod
    except Exception:
        return None


# ---------------------------------------------------------------------------------------------
# The generic call. A module's `pre_forward` takes the standard keywords it needs; one with a bare
# `**kw` (the default-instance wrappers) is given only the four every such method accepts.
# ---------------------------------------------------------------------------------------------
_SIGS: dict = {}
_VAR_KW_SAFE = ("headers", "env", "session", "sink")


def _params(fn: Any) -> tuple:
    got = _SIGS.get(fn)
    if got is None:
        try:
            ps = list(inspect.signature(fn).parameters.values())
            named = frozenset(p.name for p in ps if p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY))
            var = any(p.kind is p.VAR_KEYWORD for p in ps)
        except (TypeError, ValueError):
            named, var = frozenset(), False
        got = _SIGS[fn] = (named, var)
    return got


def _pick(fn: Any, kw: dict, skip: int = 1) -> dict:
    named, var = _params(fn)
    if var:
        return {k: v for k, v in kw.items() if k in _VAR_KW_SAFE or k in named}
    return {k: v for k, v in kw.items() if k in named}


# module name -> layer id, for modules that serve exactly one layer. A module shared by several ids (the adapters)
# is left out: the module cannot say which of them faulted, and naming one would blame the wrong layer.
_LAYER_OF: dict = {m: i for i, m in STAGE_MODULE.items() if list(STAGE_MODULE.values()).count(m) == 1}


def _evidence(fn: str, *args: Any) -> None:
    """The per-call evidence hooks (docs/attribution), fail-open: no module, no context, a fault: nothing changes."""
    try:
        import attribution
        getattr(attribution, fn)(*args)
    except Exception:
        pass


def call_layer(mod: Any, body: Any, *, count: Any = None, feature: Optional[str] = None, **kw: Any) -> tuple:
    """`(body, ctx)` from `mod.pre_forward`, passing only the keywords it accepts. Never raises: a fault or a
    return that is not `(dict_body, ctx)` leaves the caller's body and is counted (`more.error`,
    `more.layer_shape_error`) through `count`, a `Counters.bump`-like callable. `feature` is the layer id, under
    which a conversation's plan may keep a tripped layer on."""
    def bump(key: str) -> None:
        try:
            if count is not None:
                count(key)
        except Exception:
            pass
    # Every call is timed, and a layer that has broken the latency budget three times in a minute is skipped
    # for five minutes (readiness gaps G15 and G22): the request goes on untouched, the same as the layer
    # being off. A fault in the timing itself never reaches the request.
    name = str(getattr(mod, "__name__", "layer")).rsplit(".", 1)[-1]
    lname = _LAYER_OF.get(name, name)                          # the layer id, for the evidence record
    try:
        if not layer_timing.TIMING.allow(name, feature or lname):
            bump("more.layer_budget_skip")
            _evidence("note_skip", (lname,), "layer_breaker")     # skip:layer_breaker, so the layer is not read as silent
            return body, None
    except Exception:
        pass
    t0 = time.perf_counter()
    try:
        fn = getattr(mod, "pre_forward", None)
        if not callable(fn):
            bump("more.layer_shape_error")
            _evidence("note_error", lname)
            return body, None
        out = fn(body, **_pick(fn, kw))
    except Exception:
        bump("more.error")
        _evidence("note_error", lname)                            # a fault in the layer's own call: outcome E for it
        return body, None
    finally:
        try:
            layer_timing.TIMING.record(name, (time.perf_counter() - t0) * 1000.0)
        except Exception:
            pass
    if not (isinstance(out, tuple) and len(out) == 2 and isinstance(out[0], type(body))):
        bump("more.layer_shape_error")
        _evidence("note_error", lname)
        return body, None
    return out[0], out[1]


def call_post(mod: Any, ctx: Any, usage: Any, *, count: Any = None, **kw: Any) -> None:
    """After the call: the module's `post_usage(ctx, usage, ...)` with the keywords it accepts, or, for an adapter
    whose ctx is an `on_complete` callback, `ctx(usage)`. Never raises."""
    try:
        fn = getattr(mod, "post_usage", None)
        if callable(fn):
            fn(ctx, usage, **_pick(fn, kw))
        elif callable(ctx):
            ctx(usage)
    except Exception:
        try:
            if count is not None:
                count("more.record_error")
        except Exception:
            pass
