# comment_strip (dead-branch set, layer 4): step zero, boundary, measurement, design

Thread: side session `local_13c1181f` of the dead-branch dispatcher. Spec section 4 and survey sections 2, 3, 5 (point 4):
`2026-12-21-dead-branch-set-spec.md`, `-survey.md`. Code read at `origin/dev` `0cc4eac` (rebased from `96dd963`).
**observed** = read in git or run here; **inferred** = reasoned, not checked; **unmeasured** = no instrument exists.

## 0. Verdict

A sound v1 exists, and it is narrow. `comment_strip` v1 removes unmarked `#` comments from fenced Python in user `text`
and `system` blocks, by stdlib `tokenize`, and nothing else. It ships as a library with no caller (`wired=False`), off
by default, with a shadow mode that counts. `tool_result` is out of scope (section 3.3: about one edit hunk in four has
a comment on its old side). No other language is claimed (section 5). What it can save on real traffic is **unmeasured**:
the gateway stores no request text, so the share of comments in user text versus tool results cannot be read from any
stored data. The library carries the counters that measure it once a seam calls it (section 3.4).

## 1. Insertion point (a), confirmed (observed)

- `more_layers.apply_more` (`more_layers.py:103-161`) returns `(body, headers, on_complete)`, acts only for
  `family == "anthropic"` and a dict body (`:108`), and isolates each stage's fault with `COUNTERS.bump("more.error")`.
  Stage order today: cache layers hoist and delta (`:119-129`, via `cp.run_cache_layers`), budget (`:134-139`), prefetch
  (`:140-145`).
- `comment_strip` is a body transform and goes before the cache stage, with the other code shrinkers (survey section 3:
  `dead_branch`, then `comment_strip`, then prose layers, then hoist, delta, budget). The cache layers then digest the
  text we send, which is the same on every turn, so their next-call comparison is not broken.
- **Wiring trap for whoever lands the seam:** `modes` at `more_layers.py:110` is a hard-coded dict of four names
  (`hoist`, `delta`, `budget`, `prefetch`), and `:111-112` returns early when all four are `off`. A new stage that is not
  in that dict is skipped whenever those four are off. The wiring PR must add the name there. This PR does not edit
  `more_layers.py` (survey section 3: library, tests and doc first, wiring as its own small PR).
- `layer_kit.LAYERS` is one line (`layer_kit.py:43`); `layer_mode` returns `off` for a name not in it (`:98-99`).
  **Existing tests pin it and fail when a name is added:** `test_layer_kit.py:30-31` (exact tuple, `len == 6`) and
  `test_features.py:53` (`{f.id for f in FEATURES if f.states == MODES} == set(LAYERS)`); `test_features.py:58` pins the
  unwired set to `{"cascade", "decompose"}`. The last commit, which adds the name, edits those lines. Every sibling does
  the same, so expect conflicts on exactly those lines and keep all names.
- `features.FEATURES` is a tuple of frozen `Feature` rows (`features.py:81` on). This PR adds one row with `wired=False`.
- `Metrics.record_layer_event(... token_class ...)` values dollars on the served model's rate and treats any
  `token_class` other than `"cache_read"` as `in_tok` (`metrics.py:787`). The library passes tokens and a basis, never a price.

## 2. Boundary with the siblings (b)

Read-only: `git log origin/dev..HEAD --stat` and a file scan over every worktree (observed 2026-12-21).

| Sibling | State seen | Boundary |
|---|---|---|
| `docstring_compress` (worktree `modest-wescoff-7c5cde`, session `local_b7fdfcb8`) | `docstring_compress.py`, 805 lines, untracked there; its header says "Comments are NOT touched: `comment_strip` owns them". | **Agreed in chat, recorded here.** It owns Python docstrings only; I own `#` comments. It built no comment dropping, so nothing to merge or unwind. Rules it asked for, which I adopt: the marker `cheaper: keep` (I also keep `keep` and `essential`, the spec's words); a block's decision depends only on `messages[0..i]`, with no timing-dependent skip; my dropped lines are counted apart from its. If I ship no stripping at all it takes multi-line comment blocks as a follow-up. It notes the dispatcher or owner may overrule the split, since spec section 2 gives it comments. |
| `dead_code` (`71657ae`, worktree `layer-dead-code-c6128b`) | `dead_code.py`, 546 lines, one commit. Edits the `tool_result` of a `Read` of a whole `.py` file: unused top-level imports and unreachable statements. Leaves comments (its only comment handling is to keep `noqa` and `type:` on an import line). | Disjoint scope (its `tool_result`; my user `text` and `system`) and disjoint edit (statements and imports; I remove comment tokens only). The two compose in either order because each result is checked against the AST. |
| `partial_eval` (worktree `layer-partial-eval`, 611 lines) | Folds integer-literal expressions in fenced Python in USER messages, by source span, so "comments, docstrings, quoting and layout survive". Skips a multi-line span in case it holds a comment. | Same scope as mine (fenced Python in user text), different edit. Run mine first and more of its spans are comment-free; run it first and my strip still verifies. It uses the marker `x-cheaper-literal` (a header, or the same string inside a block); I honour both and go no further. |
| `type_strip`, `const_fold`, `import_prune`, `dead_branch` | My file scan did not match `type_strip.py`, `const_fold.py`, `import_prune.py` or `dead_branch.py` in any worktree. | Nothing to state yet. `type_strip` removes annotation tokens and `dead_branch` removes statements; neither removes comments. |

## 3. Measurement (c): what can be measured from here

### 3.1 What cannot be

The gateway stores no request text (step-one doc; survey rule 6); the ledger holds usage per call. So **the split of
comments between `tool_result` and user text on real traffic is unmeasured**, and so is **how often a later `tool_use`
input needs text that exists only in the original**. I did not read harness transcripts (no sanitiser is authorised, and
the task said no raw transcripts). I asked the `nonllm-compress` thread for the counts from its `tool_result_share.py`
and did not wait; if it answers, its numbers go in a follow-up, not here. The figures below are proxies over this
repository's own text and history, counts only, no snippet reproduced. The instrument is a scratch script (not
committed) running the same `tokenize` pipeline the module uses, on Python 3.11.0.

### 3.2 Proxy A: comment share of Python code (this repo's 102 tracked `.py` files, all over the 80-token gate)

| Area | Files | Characters | Comment share of characters | Removable share (markers kept) |
|---|---|---|---|---|
| all | 102 | 1,965,548 | **16.4%** (5,061 comments) | **17.6%** (4,801 comments, 4,172 full-line) |
| gateway app | 35 | 872,978 | 21.8% | 23.6% |
| gateway tests | 63 | 1,039,802 | 12.4% | 13.1% |
| scripts | 2 | 44,726 | 7.8% | 8.8% |

"Removable" counts the indentation and newline of a full-line comment, so it can exceed the comment text. 260 of 5,061
comments (5.1%) were protected: 194 directives, 28 markers, 38 attention words. Lex failures 0; verification failures 0.
**This repository is unusually comment-heavy** (much of its Python was written by agents with long rationale comments),
so 16% is a high proxy, not a typical figure. A share of characters is not a share of tokens; the module converts at four
characters per token and says so (`est_chars_div_4`).

### 3.3 Proxies B (user-text shape) and D (quote-back)

- **B, fenced code in this repo's docs (113 Markdown files):** 149 fences, 55 unlabelled (37%), 94 labelled; 15 labelled
  `python`, of which 14 are over 80 tokens. Those 14: 34,874 characters, comment share 19.4%, removable 21.6%, 0 lex
  failures, 0 verification failures. So "labelled Python fences only" alone skips over a third of fences and every other
  language.
- **D, the survey's "code the model must quote back":** over this repo's own `.py` history (81 commits, 762 modified-file
  hunks at one line of context, old file read at the parent commit), **185 hunks (24.3%) have a comment on their old
  side**, changed or context line. An exact-match edit built from a comment-stripped view would target text that is not
  on disk in about one case in four, and a rewrite from that view would delete the comments on disk. That is not "near
  zero", so **`tool_result` stays out of v1**, as the survey requires. A snippet pasted into user text is a different
  case (the model rarely edits it by exact match; it reads the file), but that is **inferred**, not measured.

### 3.4 What the library measures live (counters, no text)

Once a seam calls it in `shadow`: candidate characters and estimated tokens by block kind (`system`, `user`, and
`tool_result`, counted only and never edited), blocks stripped and blocks skipped by reason, comments dropped and kept by
reason, and two quote-back counters read from the newest assistant message's `tool_use` inputs: lines equal to a dropped
comment (shadow: the model quoted text only the original has) and line pairs that straddle a dropped comment (on: the model
built an `old_string` the disk will not match). Only hashes of lines are kept, in memory, bounded.

<!-- next -->
