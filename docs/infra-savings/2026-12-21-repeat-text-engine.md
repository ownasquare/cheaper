# repeat_text and repeat_prose: the prose engine of template_specialize, boilerplate_extract, entity_coref, url_short, synonym_compress

Written 2026-12-21. Modules: `cli/assets/gateway/app/repeat_text.py` (reader and `TextLayer`), `repeat_prose.py` (the five rewrites and the table).
Sibling of `repeat_hoist` (python blocks); this one reads PROSE.

## What it reads

The request texts in order: system text, then USER text; never a `tool_result`, an assistant turn or a thinking block. In each text only
prose: not fenced code (backtick or tilde; an unclosed fence runs to the end), not inline code spans, not indented code lines
(four spaces or a tab). A rewrite function never sees code and cannot edit it.

## Contract

The first copy of anything stays in full; a later copy depends only on EARLIER text (a reference quotes a head that no other earlier
item shares), so earlier bytes never change between turns and the provider's cache prefix is stable. The output is a pure function of
the ordered list, memoized by a hash of the whole list. Wire form: a back-reference quoting the first occurrence, or a recognisable
shortened name that appears in full above. The spec's local cache or key map has no wire path, so none is used. A text over 400,000
characters is skipped whole. Savings are estimates (chars / 3.5).

## Layers

| layer | unit | acts from | wire form |
| --- | --- | --- | --- |
| template_specialize | prose line, 60+ chars, with a filled value | 3rd identical copy | `[same as "head..." above]` |
| boilerplate_extract | paragraph, 140+ chars | 3rd copy, once repeats seen so far save 280 chars | `[same paragraph as "head..." above]` |
| entity_coref | file path, qualified dotted name | 2nd mention, tail unique | `.../basename`, `...Class.method` |
| url_short | URL, 40+ chars | 2nd copy, head unique | `[=URL above "head..."]` |
| synonym_compress | 40 curated phrases | stateless | the shorter phrase |

Tests: `cli/assets/gateway/tests/test_repeat_text_layers.py`.
