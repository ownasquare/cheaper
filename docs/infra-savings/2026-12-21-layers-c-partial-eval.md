# Layer 1 of batch C: `partial_eval` (local constant folding of code)

Step zero written 2026-12-21 on `origin/dev` `2829f1d`, before any code. Spec: `2026-12-21-layers-c-spec.md`
section 1. Survey: `2026-12-21-layers-c-survey.md`. **observed** = read or run in this session;
**inferred** = not checked. Sections 1 to 7 are the step-zero result. Section 8 (the measured ceiling) and
section 9 (what the layer does and what it does not) are filled in after the code, in later commits of the same
PR; each says so.

## 0. Result up front (provisional, section 8 decides)

- `on` is limited to **fenced Python in a user `text` block, inside a user message whose own words classify as
  explain, summarize or review**. It never touches a `tool_result`, an assistant turn, an untagged fence or a
  fence in another language.
- `tool_result` file reads are **counted in shadow, never folded**: the harness copies `old_string` from what the
  model was shown, so a folded file read can break an exact-match edit (section 4).
- The yield per token of real Python source is measured in section 8; the reach of user-typed Python fences in real
  traffic **cannot be measured from the store** (section 2), so the layer ships a shadow counter for it.
- Nothing here defaults to `on`, nothing is wired into `apply_more`, and the `Feature` row is `wired=False`.

## 1. Premise checks (survey section 5, item 1, and the brief)

| Premise | Result |
|---|---|
| "Code mostly arrives in `tool_result` file reads; measure it with `scripts/traffic_analysis.py` or the local store" | **Cannot be measured there.** `traffic_analysis.py` projects `id, rev, w, prov, usrc, sess, sessions, ts, pday, harness, sub, served, in, out, cr, c5, c1, cu, speed, svc, status` (`scripts/traffic_analysis.py:73`): tokens and prices, no block types, no tool names, no content. The writer refuses a prompt fragment or a path (`cli/src/peek/emit.js:150`, `assertPrivacySafe`). So "user text fence versus `tool_result`" is **unmeasured on real traffic**, and I do not read session transcripts (secret-safe rule, and batch D survey section 5). The layer instead counts the split itself, in shadow (section 2). |
| "No dollar column exists in `layer_events`" (survey sections 1 and 4, and the brief) | **False.** `layer_events` has `dollars_avoided REAL` (`metrics.py:583`) and `record_layer_event` values it on write: the served model's own rate, at the row's day, using `token_class` (`cache_read` or fresh `in_tok`), NULL when the model is not in the catalog (`metrics.py:744-800`). The batch D survey (section 1) read it correctly. I add no column and write no dollar figure; I pass `tokens_avoided`, `token_class` and the model, and the writer derives dollars. Reported to the dispatcher. |
| Full-fidelity marker exists | **No.** `grep -rn x-cheaper-literal cli scripts` over `*.py` and `*.js` returns 0; the same command on `x-cheaper-layers-off` returns 7 (positive control). The marker is only named in three survey docs. I implement `x-cheaper-literal` (request header, any value but `0`, `false`, `off`, `no`) and the same string inside a block (a comment) as the per-block form, and say so. Sibling `dead_code` proposes the same name (its step-zero doc, unmerged); if it lands first its reader is reused. |
| A proxy can offer "the original on request" | **No.** No gateway route is callable by the model. So "the original remains available" has no wire form; the guarantee is redefined in section 4. |
| Positions from `ast` are usable for a source-span edit | **Observed** on this machine's Python 3.11.0: the span of a parenthesized `BinOp` excludes its parentheses (`a * (60 * 60)` gives the inner span `col 9..16`), offsets are UTF-8 byte offsets, `-5` parses as `UnaryOp(USub, Constant(5))` and `-2 ** 2` as `-(2 ** 2)`. Inside an f-string the positions were right in the probe but are known to be unreliable in older versions, so f-strings are skipped. |
| The gateway Python | **Inferred**: only `ast`, `hashlib` and `re` are used; the interpreter range the launcher accepts was not read. A mismatch is caught by the verification gate (section 6), not assumed away. |

## 2. Where code reaches the gateway (what is known, what is not)

- **Known (observed):** `apply_more` sees the whole Anthropic request body: `system`, `tools`, `messages` (a str or a
  block list per turn). Code can be in four places: a user `text` block (typed or pasted), a `tool_result` (a file
  read, a command's output), an assistant `text` block (the model's own earlier code) and a `tool_use` input.
- **Not known:** how many tokens sit in each place on real traffic, because the store has no content. The brief
  asked to measure it; the measurement does not exist and I will not invent it. What the layer can do is count it
  from the request itself, in shadow, as counters only (no text, no hash of text): per request, the candidate
  tokens by source (`text_fence`, `tool_result`) and by fence language tag from a fixed vocabulary, the tokens that
  would fold, and the provider-reported input tokens of that request, so a reader can divide.
- **Reasoned, not measured:** in Claude Code every file read is a `tool_result`, and a user rarely types a
  fence of 500 or more tokens. If that holds, the reach of `on` is small and the layer's value sits in
  `tool_result`, which section 4 rules out. That is a prediction to be falsified by the shadow counters, not a
  finding.

## 3. Languages covered, and why

Python only, by `ast`. A language-independent folder is not realistic (survey section 5): it would need a parser
per language and each language's own arithmetic (`7 / 2` is `3` in C and Java, `3.5` in Python; `2 ^ 3` is `1` in
Python and a power in others). That is also why **an untagged fence is never folded**, even when it happens to
parse as Python: the same text means something else in the language the user meant. Only fences tagged `python`,
`py`, `python3` or `py3` count. Everything else is tallied by tag (fixed vocabulary, the rest as `other`) so the
shadow numbers show whether another language is worth a folder. tree-sitter would be a new dependency (an owner
decision, batch D survey); not used.

## 4. The harness exact-match edit hazard, and what v1 does about it

A harness edit tool takes `old_string` and fails closed when it is not found in the file. The model copies
`old_string` from what it was shown. If the model was shown `86400` and the file says `60 * 60 * 24`, the edit
fails and the model re-reads. For a `tool_result` file read that is the whole point of the read, so
**`tool_result` is never folded by this layer, in any mode**. It is counted in shadow only.

A user `text` fence has the same hazard in a weaker form: the user pasted a snippet, and the model may later copy a
line of it into an edit. v1 limits it three ways: (a) the user message that holds the fence must itself classify as
`explain`, `summarize` or `review` (`task_class.classify_text` on that message alone; `code_fix`, `code_gen` and
`default` are left alone, as every layer here does); (b) a block carrying the full-fidelity marker is skipped;
(c) a fold that is not at least 2 characters shorter than its source is skipped, so trivial rewrites never happen.

What stays true and is **not** engineered away: a model that is shown `86400` has lost the derivation
`60 * 60 * 24`. The behaviour of the program is identical; the legibility is slightly lower. That cost is
unmeasured.

The class gate is applied **per message, on that message's own text**, never on the last turn of the request. A
gate on the last turn would fold a block on turn 5 (the user said "explain") and leave it alone on turn 6 (the
user said "fix"), and the changed history moves the cached prefix (section 6).

## 5. Boundaries with sibling layers (observed 2026-12-21)

`git -C <worktree> log origin/dev..HEAD --stat` for every `.claude/worktrees/layer-*` and `layers-c-*` worktree, and
for the `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app/*` ones. Nothing but one doc has been committed
beyond `origin/dev`: `layer-dead-code-c6128b` has one commit, `5acfb32`, a step-zero doc. The untracked files seen
(`scripts/prune_ceiling.py`, `scripts/tool_subset_ceiling.py`, `scripts/tool_result_share.py`,
`scripts/request_overlap.py`, `scripts/skeleton_*.py`) are other threads' work and were not read or copied. No code
from any unmerged branch is used here.

| Sibling | Their ground | Mine | Collision |
|---|---|---|---|
| `dead_code` (batch D) | In `on`, only the `tool_result` of a whole-file `Read` of a `*.py`: statements after a terminator, `if False` / `if 0` with no else, unused imports. Everything else counted. | Only user `text` fences. I fold constant expressions and nothing else: **no branch removal, no import removal, no assignment elimination.** | Disjoint by location: they touch `tool_result`, I never do. Disjoint by operation: if a block ever reaches both, their output is the input of mine (their stage is first, survey section 3) and nothing I fold is something they remove. |
| `ast_diff` (batch D) | A later copy of a block already sent earlier in the request, in `tool_result` | None: I do not diff and I never read a `tool_result` in `on`. | None. |
| `rewrite` (batch A) | Prose in the user's own text, never code fences (batch A survey section 4) | Code in fences, never prose | Disjoint. If it lands first its fence detector is reused. |
| `incremental-tools`, `tool-result-reuse` | Tool results | none | None. |
| `type_strip`, `docstring_compress`, `var_elision` (code-and-text set, unwritten) | Strip annotations, docstrings, unchanged variables from code | Same fences. They run after mine (their survey fixes the order `rewrite`, `dead_code`, `partial_eval`, `ast_diff`, then theirs). | They see my output. My fold is span-precise and leaves comments, docstrings and annotations alone, so they are not starved. |

## 6. Memoization, purity and prefix stability

The client re-sends its original history every turn, so a fold must be a **pure function of the block and of the
message that holds it**: no clock, no counter, no position from the end, no look at later turns. `fold(text)` takes
only the text and constants. The per-message class gate takes only that message's text. Given that, the same input
gives the same output on every later turn and the cached prefix does not move. An in-memory LRU keyed by the
SHA-256 of the block (bounded by entry count and by total characters held) saves the re-parse of history that is
re-sent every turn; it is a CPU cache, not the guarantee, so an eviction cannot change an output. Nothing derived
from a prompt is written to disk (survey rule 6; the owner's question on prompts on disk is still open).

Two things do move the prefix, once, and are not engineered away: turning the layer on or off, or sending
`x-cheaper-literal` on some turns only, changes blocks the provider already cached. Each pays one cache miss.

**Verification gate on every fold.** The edit is made on source spans, not by `ast.unparse` (which would reformat
the whole block and drop comments). After the edits, the new text is parsed again and its `ast.dump` must equal the
`ast.dump` of the original tree with exactly the folded nodes replaced by their constants (a negative as
`UnaryOp(USub, Constant)`). Any difference, any parse error or any non-shrinking result returns the original text
and is counted as `verify_fail`. This is what protects against a precedence or offset mistake: it fails closed.

## 7. Accounting

- `tokens_avoided` is an **estimate** with a stated basis: saved characters divided by 4 (a coarse figure with no
  tokenizer in the gateway, deliberately low so it understates). It is net of nothing the layer causes: with the
  layer on for the whole session the folded history is identical every turn, so no cache write or miss is added
  (section 6); the toggle cost above is the exception and is not credited back.
- `token_class` is `cache_read`: a folded block that sits in history is re-read from the prompt cache each turn, so
  the cache-read rate is the conservative value. Blocks in the last user turn are fresh input and worth more; the
  row's `detail` carries `tail_tokens` and `history_tokens` so a reader can re-value them at the fresh rate. The
  writer derives dollars from the model and the class (section 1); the layer stores no dollar figure.
- A row is written only in `on`, only after the provider reports usage (`usage_source == "body"`, status 200),
  with the request id so a replay is a no-op. **`shadow` writes no ledger row**: a would-have figure in a savings
  table would be counted as a saving. Shadow results are counters.
- An unknown stays unknown: a request with no provider-reported usage records nothing.

## 8. The measured ceiling

*Written after the code, below.*

## 9. What the layer does, what it does not, what is unverified

*Written after the code, below.*
