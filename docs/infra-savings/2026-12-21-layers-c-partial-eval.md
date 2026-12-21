# Layer 1 of batch C: `partial_eval` (local constant folding of code)

Step zero written 2026-12-21 on `origin/dev` `2829f1d`, before any code. Spec: `2026-12-21-layers-c-spec.md`
section 1. Survey: `2026-12-21-layers-c-survey.md`. **observed** = read or run in this session;
**inferred** = not checked. Sections 1 to 7 are the step-zero result (committed before any code). Sections 8
(the measured ceiling) and 9 (what the layer does, what it does not, what is unverified) were added after the code,
the tests, the mutation check and the measurement.

## 0. Result up front

- `on` is limited to **fenced Python in a user `text` block, inside a user message whose own words classify as
  explain, summarize or review**. It never touches a `tool_result`, an assistant turn, an untagged fence or a
  fence in another language.
- `tool_result` file reads are **counted in shadow, never folded**: the harness copies `old_string` from what the
  model was shown, so a folded file read can break an exact-match edit (section 4).
- **The measured yield on real Python source is 0.002% to 0.005% of its tokens** (section 8). That caps the saving at
  about 0.005% of input whatever the reach, so the layer is **near zero and stays off**. The reach of user-typed
  Python fences in real traffic **cannot be measured from the store** (section 2); the layer ships shadow counters
  for it, but nothing calls them yet.
- Nothing here defaults to `on`, nothing is wired into `apply_more`, and the `Feature` row is `wired=False`.
- Two premises of the brief failed: the store cannot show where code arrives, and `layer_events` does have a dollar
  column (section 1).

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

**Re-read before the PR (2026-12-21 01:01, `origin/dev` `a3254d2`).** None of `dead_code`, `ast_diff`, `rewrite` or
`const_fold` has a module on `origin/dev` (`git ls-tree` over `cli/assets/gateway/app`, positive control:
`more_layers.py` listed). `dead_code` is four commits ahead in its worktree (module, tests, a `Feature` row, a ceiling
script and its doc). `ast_diff` is open as PR #44 (nine commits, a module and the same registration lines as mine).
`rewrite` is still at 0 commits. `const_fold` landed as a doc only (`2c87c84`, read in full: the same mechanism,
a measured ceiling of 0.006% to 0.013% of Python tokens, and a recommendation to fold that lane into this one);
`bool_simplify` landed as a doc (`c30bfba`, "3 exact sites over 1,412 Python files", read from its subject line only).
Nothing was copied from any of them. The registration lines (`LAYERS`, `FEATURES`, the pin tests) will conflict with
#44 and with `dead_code` when they land: keep every name and relax the pins the same way.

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

## 8. The measured ceiling (observed, 2026-12-21, module at `84db043`)

**Method.** `scripts/partial_eval_ceiling.py` (committed, read-only, prints counts and sizes only) runs `fold()` over
every Python file in a corpus and over every python-tagged fence in a Markdown corpus. A unit is **eligible** when it
clears the gate (2,000 characters, at most 100,000) and parses. `yield = characters saved / characters of the
eligible units`; tokens and characters share the 4-to-1 estimate, so it is also the share of tokens. Run through
heavy-run on Python 3.11.0. **Controls:** the unit tests fold the same expressions and compare the folded program's
value with the original's for 40 expressions; the mutation check (section 9) breaks each gate.

| Corpus | Units | Eligible units | Eligible chars | Chars saved | **Yield** | Units with a fold | Fold p95 per unit |
|---|---|---|---|---|---|---|---|
| This repo's Python (42 files in the sparse worktree) | 42 | 40 | 847,406 | 39 | **0.0046%** | 5 (12.5%) | 8.6 ms |
| CPython 3.11 stdlib, no `test` dirs | 726 | 558 | 9,933,796 | 370 | **0.0037%** | 40 (7.2%) | 8.7 ms |
| `site-packages` of the gateway's interpreter | 709 | 496 | 6,722,739 | 130 | **0.0019%** | 17 (3.4%) | 5.4 ms |
| python-tagged fences in this repo's `docs/` (a proxy for typed fences) | 17 | 10 | 44,764 | 0 | **0%** | 0 | 1.6 ms |

- **Tokens.** 19 to 46 tokens saved per million eligible Python tokens. In the repo corpus 6 folds over 40 files; the
  median eligible file (15 KB) saves about nothing.
- **An upper bound that does not depend on reach.** Even if **every** input token of every request were eligible
  Python, the layer could save at most about 0.005% of input tokens. As a share of spend it is lower still, because
  a saved token in re-sent history is priced at the cache-read rate, below the average input token (98.2% of input
  tokens are cache reads, batch A survey); on $1,000 of input spend the bound is under 5 cents (0.0046% of
  $1,000 is $0.046). Reach (how much of the input is user-typed, python-tagged fences in an explain, summarize or review
  message) can only lower this, and it is **unmeasured**: the store holds no content (section 1). The layer's shadow
  counters are the instrument (`reach.text_fence.*`, `reach.tool_result.*`, `would_save_chars.shadow` and the
  denominator `reach.input_tokens`), once something calls the layer.
- **Why it is this small.** Code states durations and sizes symbolically on purpose (`SECONDS_PER_DAY`, `1024 * 1024`
  in a constant that is named), a fold saves about two tokens and loses the derivation, and the common case has a name
  in it (`n * 60`), which the layer leaves alone.
- **Fences are small.** 10 of the 17 python fences in this repo's docs clear 500 tokens; the median is 2,645
  characters and none folds.
- **Latency.** A cold fold of a whole file (up to 100,000 characters) took 5 to 9 ms at p95 on this Mac, against the
  200 ms budget; a memo hit costs a hash. Measured with `time.perf_counter` around `fold`, not the seam timer, since
  nothing is wired.

**Corroboration, not mine.** Sibling lane `const_fold` (import-prune set, no code) measured the same ground on
`origin/dev` with a looser rule (floats, strings and comparisons included; a fold accepted when it shrinks the
span by `est_tokens`): 0.013% of this repo's Python tokens and 0.006% on the stdlib and pip
(`docs/infra-savings/2026-12-21-import-prune-set-const-fold.md`, section 2). I did not re-run it. Two different gates on
different corpora, so the numbers are not compared run for run; they agree that the yield is about a hundredth of a
percent or less, and its section 5 recommends folding that lane into this one and leaving the layer off.

**Verdict: the ceiling is near zero, and no value of reach can change that.** The layer ships as a tested library,
off by default and unwired, with a `Feature` row that says so. I do not recommend wiring it as a transformer. The
one use that survives is as a **shadow reach counter** (section 9, follow-up 1).

## 9. What the layer does, what it does not, what is unverified

### 9.1 What it does (each line is a test in `test_partial_eval.py`)

- `fold(text)`: replaces maximal pure integer-literal expressions with their value on the source span, only when the
  block is 2,000 to 100,000 characters, parses, carries no `x-cheaper-literal`, and the fold shortens its span by 2 or
  more characters. 40 expressions are run before and after and must give the same value; precedence, negative
  results, line ends (`\r\n`, `\r`, `\u2028`, form feed) and non-ASCII offsets are tested. A re-parse compared with
  the original tree gates every fold.
- `run(body, mode=...)`: `off` returns the caller's body and does nothing; `shadow` records what `on` would do and
  returns the same object; `on` returns a body whose only changed objects are the path to the folded messages
  (`system`, `tools` and every untouched message are the same objects, the caller's dicts are never mutated). Any
  fault, a non-Anthropic body, the literal header or a gate returns the caller's own body.
- `pre_forward(...)` has the shape of `output_budget.pre_forward` and reads the mode from the kill switches
  (`CHEAPER_LAYER_PARTIAL_EVAL`, `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off`).
- `post_usage(ctx, usage, record_event=..., model=...)`: in `on` only, one `layer_events` row per request, an
  estimate with basis `chars_div_4_est`, `token_class` `cache_read`, no dollar field. No row for shadow, unreported
  usage, a missing request id or a missing writer.
- No prompt text reaches an event, a counter or a row (a test dumps all three and searches for the code).

### 9.2 What it does not do

A `tool_result`, an assistant turn, an untagged fence, any language but Python, a float, string, comparison, name,
call or attribute, a branch, an assignment, an f-string, an annotation, a match pattern, or a span across lines.
It is not wired: nothing in `apply_more` or `app.py` calls it, so every row and counter in this doc is a library
result. Its `Feature` row is `wired=False` (section 9.4), so the admin switch is refused until something calls it.

### 9.3 Verified, with what was run

- **Tests.** `heavy-run --local`, Python 3.11.0, explicit paths: `test_partial_eval.py`, `test_layer_kit.py`,
  `test_features.py`, `test_features_api.py`, `test_layers_endpoint.py`, `test_hoist.py`, `test_more_layers.py`,
  `test_more_layers_order.py` (the file, then every file that reads `LAYERS` or `FEATURES`, then the importers of
  `layer_kit`): **300 passed** at `27d3a31` with the Features store redirected (see the next bullet). The first run, at
  `69cafe5`, was 296 passed and 4 failed; one was my wrong expectation (the whole `(2 - 5) ** 2` folds to `9`), one a
  `LAYERS` pin I had missed in `test_layer_kit.py`, one my sparse checkout lacking `docs/model-catalog` and
  `docs/meta-routing`, and one the environment (next bullet). The three mine were fixed in `27d3a31`.
- **CI on this PR, and the full importer set.** My first blast-radius list came from grepping `LAYERS` and `FEATURES`; the
  importers of `layer_kit`, `features` and `more_layers` are 17 test files, and I had run 8. CI on `62472a6` failed
  the gateway suite with 17 failures, all in `test_max_tokens_adapt.py` (a sibling's file already on `dev`). I ran the 17
  files with the same flags and environment in three trees: my merge-base `541bb6c`, the `origin/dev` tip `a3254d2`
  and my head. **The failure names are identical in all three** (17 at `541bb6c`, 17 at `a3254d2`, the same 17 at
  `62472a6`, and the same 17 as CI's own FAILED lines), so they are pre-existing and not caused by this change. My head
  adds 141 passing tests (755 to 896) and no failure. The sibling test compares its own `layer_mode` with
  `layer_kit.layer_mode("budget", ...)` and also pins an estimator sample count; I did not diagnose it further.
- **A failure that is not mine, with its control.** `test_layers_endpoint.py::test_the_body_shape_and_defaults` fails
  on this Mac whenever `~/.cheaper/features.json` holds an override: it holds `{"overrides": {"hoist": "on"}}`
  (86 bytes, written 2026-12-20 23:00, source not identified), and the test does not redirect the store.
  **Control:** the same test in a detached sparse worktree of `origin/dev` at `31ac082`, which has no `partial_eval`,
  fails at the same assertion (`test_layers_endpoint.py:61`). **Counter-control:** in my tree it fails the same way
  with the store as it is and passes with `CHEAPER_FEATURES_FILE` pointed at a path that does not exist. I did not
  edit or remove that file.
- **Mutation check.** `scripts/partial_eval_mutants.py`, 27 mutants, each an exact one-line change with its anchor
  asserted to occur once: **27 of 27 caught by the test named for it**, and the file was byte-identical and
  `git diff` clean afterwards. One was caught by the hard timeout and not by an assertion: removing the exponent guard
  (`3 ** 10 ** 9`) makes the fold compute a number with a billion bits, which is the hang the guard exists to prevent;
  the test's own 0.5-second assertion is what would fail on a fast machine. The mutants cover: the size gate, both
  markers, bool as int, both gain rules, the bound guard, annotations, f-strings, multi-line spans, the
  verification gate, the line-end split, the encoding, the class gate (and its reading of prose with fences removed),
  untagged fences, assistant turns, shadow applying, fault propagation, returning a copy, the memo bound, the
  row's token class, a row in shadow, the estimate, both header forms, non-integer constants and a counter named after
  code.
- **Latency.** Cold fold p95 5 to 9 ms per file (section 8); the test asserts p95 of a 12-turn request under the
  200 ms budget.

### 9.4 Registration (the last commit)

`partial_eval` is appended to `layer_kit.LAYERS` (one name per line) and one `Feature` row is added with
`wired=False`. Because `test_features.py` and `test_layer_kit.py` pin the exact set, the registration commit also
relaxes four assertions to "the original six lead, names are unique, the unwired set contains these":
`test_layer_kit.py` (two), `test_layers_endpoint.py` (one count) and `test_features.py` (one set). A sibling that
lands first changes the same lines; on a conflict keep both names.

### 9.5 Unverified

- **Real traffic.** Reach is unmeasured (section 1); the layer has never seen a real request.
- **Model behaviour.** Whether a model shown `86400` answers as well as one shown `60 * 60 * 24`, and whether a model
  copies a folded line into an edit. The class gate and the 2-character gain rule limit the exposure; they do not
  measure it.
- **Python versions.** Only 3.11.0 ran. The code avoids syntax newer than 3.9, and the one test that needs a newer
  one (`match`) is skipped below 3.10; 3.9, 3.10 and 3.12 were not run, and node positions inside f-strings differ by
  version (the fold never enters one).
- **Thread safety.** `warnings.catch_warnings` around the parse is not thread-safe in principle; the gateway calls
  `apply_more` on one event loop, so no thread race is expected. Not tested under threads.
- **Preserved thinking.** The cache doc says rewriting an earlier message invalidates preserved thinking. This layer
  only rewrites with the same bytes each turn, so it should not; no thinking-enabled request was sent.
- **The class gate** is a keyword heuristic (`task_class` calls its output "a report, never a verdict").
- **Cache cost of a toggle.** Turning the layer on mid-session changes already-cached blocks once; not measured.

### 9.6 Wiring, if anyone ever wants it (not done; its own small PR)

In `more_layers.apply_more`, add `partial_eval` to the `modes` dict, run
`cur, ctx_p = partial_eval.pre_forward(cur, provider=family, headers=req_headers, session=session, sink=sink, env=env)`
after any `rewrite` and `dead_code` stage and before `hoist` and `delta` (the batch C survey fixes that order), and call
`partial_eval.post_usage(ctx_p, u, record_event=record_event, model=model)` inside `on_complete`. No `app.py` hunk is
needed. Then set `wired=True` on the `Feature` row.

### 9.7 Proposed follow-ups (not started)

1. **Wire it as a shadow-only reach counter, or do not wire it at all.** The yield caps the saving at about 0.005% of
   input whatever the reach, so the transformer is not worth running. But the shadow counters answer a question the
   event store cannot: how many characters of code reach the gateway as user-typed fences versus `tool_result` file
   reads, by language and file extension, against provider-reported input tokens. Every sibling in the code family
   (`dead_code`, `ast_diff`, the type and docstring strippers) needs that number to size itself, and none can measure
   it. One small `apply_more` hunk in `shadow` would produce it. Owner decision: whether that is worth a hunk.
2. **Redirect the Features store in `tests/conftest.py`** (`os.environ.setdefault("CHEAPER_FEATURES_FILE", ...)` into the
   temp directory it already makes), so the gateway suite never reads the developer's real `~/.cheaper/features.json`.
   Found failing at `origin/dev` `31ac082` (section 9.3). Whoever wrote the file at 23:00 is unknown; if a test wrote it,
   a test is changing a developer's real Feature settings. Owner of `features.py` (the feature-toggles thread) or the
   owner of `conftest.py`.
3. **Close this layer as measured** if the owner wants no unwired code: the sibling `const_fold` doc already recommends
   folding that lane into this one, and the two measurements agree.

### 9.8 Dollars

`layer_events` already has `dollars_avoided` and the writer values it from the model and `token_class` (section 1), so
no reader-side derivation is needed for this layer. The batch C survey says otherwise; it is stale on that point.

