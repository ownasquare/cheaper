# set_norm (set-normalization set, layer 1): step zero, ceiling and verdict

Written 2026-12-21 by the `set-norm` lane (side session of the set-normalization dispatcher; worktree `set-norm`, branch
`wt/set-norm`). Spec: `2026-12-21-setnorm-set-spec.md` section 1. Survey: `2026-12-21-setnorm-set-survey.md` sections 3
to 5. Labels: **observed** = a command or a file read in this lane, quoted; **inferred** = reasoned, not run;
**unverified** = not checked. Code read at `origin/dev` `c3cf03a` (worktree base); the census re-run at `43591b5c7214`.

## 1. Verdict

1. **Sorting is dropped.** It cannot remove a token (section 2, P1) and it is a behaviour risk (section 2, P3).
2. **Deduplication holds in principle and its ceiling is about zero.** Over every committed version of this repo's
   Python, 0 of 57 distinct set literals with 5 or more elements hold two identical elements. Over the Python standard
   library plus its `site-packages` (a second, public corpus) 1 of 81 does, and removing it saves 9 bytes, about 2
   tokens, in 39.7 MB (2.3 parts in ten million). Even a literal that was one-fifth duplicates could save at most 0.02%
   of Python bytes, because set literals of 5 or more elements are only 0.04% to 0.1% of them (section 3).
3. **The layer stays off.** What ships is the pure library `set_norm.py` (exact-span deduplication, shadow first, never
   raises), its tests, and the census script, so the number can be re-measured on any corpus. No `apply_more` stage, no
   `app.py` change. Recommendation: leave `set_norm` off and unwired unless a measurement of real traffic, which this lane
   could not make (section 6), shows a share above the bound in section 3.

## 2. Premise checks

Each spec premise (section 1 of the spec) and each survey item (section 5, item 1), with the evidence.

| # | Premise | Verdict | Evidence |
|---|---|---|---|
| P1 | "Unsorted elements add tokens" (1.1) | **fails** | A permutation of the same elements has the same characters and the same separators. The only token estimate in the gateway, `layer_kit.est_tokens` (`layer_kit.py:300`), is a function of the character count, so every permutation gets the same figure by construction (observed, read). A real tokenizer can differ by a token at a boundary; none exists in the gateway (`requirements.txt` lists fastapi, uvicorn, httpx, tzdata, pytest; `import tiktoken` raised `ModuleNotFoundError`), so that residue is **unverified** and is not a saving anyone could claim. |
| P2 | "Duplicate elements add tokens" (1.1) | **holds, tiny** | A removed duplicate costs its text plus one separator: the one real removable duplicate in the corpora below is `"anyOf"` twice in a seven-element set, 9 bytes, about 2 tokens at chars/3.5 (an estimate, no tokenizer). |
| P3 | Sort "the remaining elements" (1.2) | **dropped; it is unsafe** | Observed on CPython 3.11.0: for a set built from names, `{a, b, c, d}` (1, 9, 17, 25) iterates as `[1, 25, 9, 17]` and `{d, c, b, a}` as `[25, 1, 17, 9]`, so a permutation changes iteration order; for an all-constant literal it does not (`[1, 17, 25, 9]` both ways, because CPython folds it). Elements are evaluated in source order (`{f(3), f(1), f(2)}` ran `[3, 1, 2]`). Sorting is a behaviour change for non-constant sets, bought for no saving. |
| P4 | What is sorting for? | **nothing** | The only use found is a canonical form for hashing. The memo is keyed by the hash of the block's own text (a pure function of content), so it needs none. Not built. |
| P5 | "The original set remains in the local cache" (1.2) | **fails as a recovery path** | The model cannot ask a proxy for anything, so a cached original cannot be fetched. The only copy kept is a bounded in-memory memo of the result, a measurement aid and the thing that keeps the output identical on every turn. Nothing derived from a prompt goes to disk (owner's question on prompts on disk is open). |
| P6 | "Skip sets under 5 elements" (1.3) | **holds** | Kept at 5. At 2 the repo census is still 0, and the only 2 extra hits in the corpora are `{1, 1}` and `{'o','o'}` in CPython's own tests (`test_peepholer.py` bug 11510 and `test_genericpath.py`), duplicates written on purpose: deduplicating them defeats the test (observed, read). |
| P7 | "Content marked as order-sensitive" (1.3) | **moot** | Nothing is sorted, so nothing is order-sensitive. The survey's literal marker, `x-cheaper-literal`, is not in any gateway code on `origin/dev` (observed: `git grep` over `cli/assets` found none; it matched 5 docs). The library honours the header when present, so a later marker needs no change here. |
| P8 | "Dedupe by value" | **rejected; by AST** | `1`, `1.0` and `True` are one element at runtime and three pieces of text. Elements are equal only when `ast.dump` of the two nodes is equal. Across all three corpora **0** sets held two elements equal by value and different as text, so the safeguard costs nothing measurable and a test pins it. |
| P9 | Mixed element types | **no sort, no question** | Survivors keep source order. |
| P10 | "A dict `{}` is not a set" | **holds** | `ast.Dict` is a different node. A test feeds `{'a': 1, 'a': 1, ...}` and an empty `{}` and checks nothing changes. |
| P11 | Step zero: set-handling path and insertion point (spec section 0) | **none exists** | No gateway module touches an `ast.Set`: `git grep -c -E "ast\.(parse\|Set)"` over `cli/assets/gateway/app` matched 0 files on `origin/dev` `8cf4058`, while the same-shaped control `lk\.(timed\|header)` matched 6; outside the docs the pattern appears only in `tests/test_prefetch.py` and `scripts/fmt_simplify_ceiling.py`. `more_layers.apply_more` has no stage that rewrites existing text (read: hoist and delta place `cache_control`, budget appends a sentence, prefetch observes), so the first rewriting stage is new ground. The natural slot is a body stage after `slice_simplify`, before `env_collapse` (survey order). Not wired here. |
| P12 | Minimum Python | **3.9** | `Dockerfile` is `python:3.11-slim`; `zoneinfo` (`periods.py`) needs 3.9; `end_lineno`, which the edits use, needs 3.8. Tests ran on 3.11.0 only. |
| P13 | "Logged with tokens saved" (1.3) | **holds, as an estimate** | The `LayerEvent` carries `est_tokens_avoided` with `est_basis="chars_over_3.5_no_tokenizer"`, counts only, no text. In shadow it is "would have saved", never a measurement. |
| P14 | Spec section 7 "local and immediately measurable" | **holds** | It was measured (section 3); the answer is near zero. |
| P15 | Latency under 200 ms at p95 (spec 8) | **see section 5** | Measured with `layer_kit.timed`. |

## 3. The ceiling, measured

`scripts/set_norm_census.py` (added here) parses every Python source in a corpus with `ast` and runs the library's own
scanner over each set literal. It prints counts, sizes and hashes only. A literal that repeats across file versions is
counted once (hash of its AST). Run in this worktree on 2026-12-21 against `origin/dev` `43591b5c7214`:

```bash
python3 scripts/set_norm_census.py --ref origin/dev --stdlib --json
python3 scripts/set_norm_census.py --ref origin/dev --stdlib --json --min-elements 2
```

| observed | repo tree at `origin/dev` | repo history (every committed `.py` blob in every ref of the clone) | standard library with its `site-packages` |
|---|---|---|---|
| Python files, bytes | 111, 2,100,104 | 622 distinct blobs, 16,430,861 | 2,450 (1 unparsed), 39,691,026 |
| set literals (occurrences / distinct) | 94 / 80 | 624 / 201 | 878 / 560 |
| distinct with 5 or more elements | 22 | 57 | 81 |
| bytes those literals occupy, share of all Python bytes | 2,214 (0.105%) | 6,080 (0.037%) | 21,168 (0.053%) |
| of those, holding two identical elements | **0** | **0** | **2**, of which **1** removable |
| duplicates removed, bytes, estimated tokens | 0, 0, 0 | 0, 0, 0 | 1, 9, 2 |
| share of Python bytes removed | 0 | 0 | 2.3e-7 |
| equal by value, different as text (`1` and `1.0`) | 0 | 0 | 0 |

With the threshold at 2 (`--min-elements 2`) the repo is still 0 in the tree (65 distinct literals) and in the history
(152), and the standard library goes to 3 removable (16 bytes, about 4 tokens); the two extra are the deliberate test
inputs in P6. The one removable literal with 5 or more elements is `_NEED_DETAILS = {"anyOf", "oneOf", "anyOf", ...}` in
setuptools' `_validate_pyproject/error_reporting.py:27`, a copy-paste slip. The other identical pair in a 5-element set
(`test_statistics.py:3000`) is an element class the library never removes. The instrument was checked both ways: a planted
duplicate is found (a three-file control reported 1 removable, 2 bytes), and the standard library produced a real hit.

**Bound.** 0 of 57 history literals gives a 95% upper bound of 3/57 = 5.3% of literals of 5 or more elements (rule of
three, an approximation); 0 of 22 in the tree gives 13.6%. Independent of prevalence: literals of 5 or more elements
are 0.037% to 0.105% of Python bytes, so a layer that removed one fifth of every one of them, which no measured corpus
comes near, would save at most about 0.02% of Python bytes. **Not in the bound:** how much of real input is Python in
user text or `system` (unmeasured: the `decisions` table holds token counts, tier, model, status, cache split, session
and request id, no content, `metrics.py:495-530`), and how a model's behaviour changes. Both corpora are cleaner than
user code may be: the repo history is a Python gateway written in a few weeks, the standard library is mature.

## 4. The quote-back hazard (survey section 5)

- **What fails.** The model copies `old_string` from what it was shown. If a set literal in its view lacks a duplicate
  that the file on disk has, an exact-match edit whose `old_string` spans that literal fails, and the retry costs more
  than the 2 tokens saved. Separately, a user who pastes a set and asks why it holds a duplicate is asking about the
  thing the layer removes (inferred; no user was asked).
- **Where v1 acts.** User `text` blocks and `system` text only, never `tool_result`. A file read arrives in a
  `tool_result`, so the main source of code is out of scope by construction, and the layer is inert on it.
- **Line-number prefixes.** File reads here carry `N<TAB>code` (observed: this lane's own Read results). Such text does
  not parse as Python (a leading number and tab is a `SyntaxError`), so even if `tool_result` were in scope the library
  returns it unchanged, counted `skipped.parse`; a test pins it. Handling it would need strip, edit and restore, with the
  original line numbers kept on the surviving lines (gaps) or every later line reference shifts. Not built: the ceiling
  in section 3 does not pay for it.
- **Not measured, deliberately.** The survey asks for a shadow count of later `tool_use` inputs that contain text that
  exists only in the original. It needs real traffic (no raw transcripts were used), and with a ceiling this low the
  hazard has nothing to protect. If a future measurement of real traffic finds a share worth chasing, that instrument is
  the first thing to build; the library already keeps the removed spans' sizes, never their text.

## 5. What ships

`cli/assets/gateway/app/set_norm.py`, `cli/assets/gateway/tests/test_set_norm.py`, `scripts/set_norm_census.py`, this
doc. Design points, each pinned by a named test (results are recorded in the closing section when the tests are run):
`ast` supplies positions only and the text is edited as exact byte spans (never `ast.unparse`); a duplicate is cut with
the separator in front of it; a set with a comment, a parenthesised element, a continuation or an element class other
than literal, name or dotted attribute is skipped; every edited set is re-parsed and compared by `ast.dump` with the
original minus the removed elements, and the whole block is re-parsed; any fault returns the caller's text; the result
is memoized by content hash so the output is the same on every turn (prefix stability); shadow records counts, never
changes the body; the three kill switches are the shared ones (`CHEAPER_LAYER_SET_NORM`, `CHEAPER_LAYERS_DISABLE=1`,
header `x-cheaper-layers-off`).

## 6. Not measured, not verified

Real traffic: the share of input that is Python in user text or `system`, the rate of sets with duplicates in users'
own code, any effect on a model's answers or edits. Any real tokenizer count (`chars/3.5` is the gateway's own
estimate, `layer_kit.est_tokens`). Python other than 3.11.0. Any language other than Python (no JS or TS parser is in
the tree; a JavaScript `new Set([...])` is out of scope). The cache effect of toggling the mode mid-session: a block
that was sent once unedited and is then edited moves the prefix once (inferred).

## 7. Boundaries with sibling layers (reuse only what has landed)

| Sibling | Boundary |
|---|---|
| `dict_norm` (PR #39, boundary doc) | Dict literals. It measured 0 duplicate keys in 6,571 literals and 0 gain from sorting, which carries over here. A dict is `ast.Dict`, never touched. |
| `set_add_collapse` (dict-update set) | Statements `s.add(x); s.add(y)`, a different node; its survey says layer 1 owns the finder and it imports it. This library is a run-free literal edit and exports nothing it needs. |
| `array_trunc` | JSON arrays in `tool_result`, not Python sets. |
| `tokenizer_norm` (PR #34), whitespace and `dup_line` | They normalise whitespace or collapse duplicate lines blindly. A duplicated element on its own line is also a duplicate line; this is the AST-aware version of the same cut. |
| `partial_eval`, `const_fold` (PR #47) | They fold constant expressions; this removes a repeated element. No shared code. |
| `slice_simplify`, `env_collapse`, `except_extract` (this set) | Same rule for Python edits (positions from `ast`, exact-span edits). Each lane copied about 30 lines; nothing here is imported by them. |
