# docstring_compress: step zero, the library, and where it ends

Layer 2 of the code-and-text set. Spec: `2026-12-21-code-text-set-spec.md` section 2. Survey:
`2026-12-21-code-text-set-survey.md` section 4, items 1, 2 and 4. Branch `claude/modest-wescoff-7c5cde`.
**observed** means read in the code or measured here; **inferred** means not checked; **unverified**
means a claim I could not test from this session.

## 1. Verdict

- **Built, off, unwired.** `cli/assets/gateway/app/docstring_compress.py` is a pure library with the
  `pre_forward` entry point shaped like `output_budget.pre_forward`. Nothing in `app.py` or
  `more_layers.py` calls it. 72 tests pass and 22 of 22 mutants are caught (section 9).
- **The ceiling is near zero.** On this repo's own Python, with the protect list as shipped, the layer
  removes **1.8% of the characters** of the gateway app (2.2% if the size cap is lifted), 0.9% to 2.6% of
  the gateway tests and 1.4% of `scripts/`, in the best case: whole files, nothing mentioned in the
  conversation, nothing partial (section 6). This repo documents far more than most code does, so the
  share is not typical; it says nothing about how much of real traffic is Python read from disk.
- **The quote-back rate is not measured, so `on` stays off.** The survey's premise 4.1 asks how often a
  later `tool_use` quotes text that only the original has. That needs `shadow` to run on real sessions.
  The counter exists and is tested (section 7); no real traffic has run through it. Until it does, the
  rate is **unverified** and the layer ends at "library plus shadow", as the brief allows.
- **Comments are not here.** `comment_strip` (dead-branch set, layer 4) owns `#` comments, agreed with its
  thread. Spec section 2 gives comments to this layer, so the owner may overrule; nothing was built twice.

## 2. Boundary with the layers around it

Checked on `origin/dev` after `git fetch`: none of `type_strip`, `partial_eval`, `dead_code`, `ast_diff`,
`rewrite`, `comment_strip`, `var_elision`, `tokenizer_norm` exists as `cli/assets/gateway/app/<name>.py`
yet; open PRs include `type_strip` (#67), `partial_eval` (#47), `ast_diff` (#44), `var_elision` (#93),
`tokenizer_norm` (#34). **Nothing is reused from them and nothing is copied**; this module imports only
`layer_kit`. The stage goes after theirs (the survey's order: `rewrite`, `partial_eval`, `dead_code`,
`ast_diff`, then `type_strip`, then this, then `tokenizer_norm`, `var_elision`):

| Layer | What it changes | Boundary |
|---|---|---|
| `type_strip` | annotations, in code lines | disjoint text; run first, this layer then sees the stripped code |
| `partial_eval`, `dead_code` | code statements and definitions | a removed definition takes its docstring with it; this layer sees what is left |
| `ast_diff` | a re-read file becomes a diff | a diff does not parse, so this layer skips it (`unparseable`) |
| `rewrite` | the user's prose | this layer reads only fenced `python` blocks of user text and never touches prose |
| `comment_strip` | `#` comments | this layer touches no comment; the AST guard would not notice one, so the split is by rule |
| `var_elision`, `tokenizer_norm` | repeated blocks, whitespace | run after; both would see the shorter text |

## 3. Where docstrings reach the gateway

- **The seam (observed, `more_layers.py`):** `apply_more(body, ...)` runs after `layers.apply_request`, only
  for the `anthropic` family, and a body stage returns a new body that shares every message it did not
  change. `output_budget.pre_forward` is the shape this follows.
- **File reads (observed for the shape, inferred for the wire):** the Read tool's results in this very
  session arrive as `N<TAB>line`, so a file read is a `tool_result` whose text carries those prefixes. I
  have not seen the raw request body, so that the wire text equals what the harness shows is **inferred**.
  The library also accepts `N->line` and plain text (a `cat` through Bash, a fenced paste).
- **Partial reads (inferred):** a read with an offset or limit starts mid-file and usually does not parse,
  so it is left whole. How common that is in real traffic is **unmeasured**.
- **Not read for editing:** assistant text and `tool_use` inputs (the model's own words), thinking, `system`,
  and any `tool_result` whose `tool_use` names no `.py` or `.pyi` file or that is marked `is_error`.
- **How much of real traffic this is: not measured.** The event store holds counts, not tool names or
  contents (`cli/src/peek/emit.js` allowlist, cited in the step-one report), and I did not read raw
  transcripts. The proxy corpus below is this repo's own source and nothing else.

## 4. What "essential" and "recently referenced" mean without a model

**Essential** is a protect list, `PROTECT_RULES`, read over the text that would be **dropped** (a directive
in the kept first sentence stays on the page, so only what would disappear can be essential). A docstring
is kept whole when the dropped text matches any of:

| Rule | Matches |
|---|---|
| `section`, `numpy_section`, `field` | `Args:`, `Returns:`, `Raises:` and similar; numpy underlined sections; `:param`, `:returns:`, `@param` |
| `directive` | must, never, always, shall, required, requires, forbidden, deprecated, do not, don't, should not, warning, caution, danger, unsafe, invariant, idempotent, thread-safe, side effect |
| `contract` | contract, precondition, postcondition, guarantee, schema, endpoint, status code, `HTTP 4xx` |
| `error` | raises, exception, error, fail, failure, fail-closed, timeout, retry, fallback |
| `doctest`, `url` | `>>>`; `http://` and `https://` |
| `keep` | `cheaper: keep`, `[keep]`, `keep-docstring`, `@keep`, `nocompress`, in the docstring, on the def line, or on the line above the def or the docstring |

**Recently referenced** is judged against the prompt-side text of the 6 messages at or before the block:
user text, assistant text and `tool_use` inputs; never a `tool_result` body (it holds the code), never an
injected `<system-reminder>`, and never the fenced code that is the block itself. A docstring is
referenced when its def or class name appears, or every word of a snake or camel name does; a name under 3
characters cannot be judged and is kept; the module docstring follows the file's stem. If the user's text
in the window asks about documentation (doc, comment, explain, review, describe, typo, ...) the whole block
is left alone.

## 5. What it does to a docstring

It keeps the lines from the opening quotes through the line that holds the first sentence (at most 3
lines; a longer first sentence is not cut), drops the rest, and puts one marker line inside the docstring:
`[docstring trimmed: N lines]`. Every other output line is an input line, so the result is extractive and
a gap in the Read numbers shows the cut. When the real closing quotes shared a line with text, a bare
closing quote is synthesized. An edit must remove at least 120 characters net of the marker.

Three guards, each with a test and a mutant: the output must parse and its AST with docstrings removed must
equal the input's (`ast_changed` otherwise); a block that does not parse is left whole; and only a plain
unambiguous shape is cut (`odd_shape`, `bad_numbering`, `odd_newlines` are skipped, not guessed).

## 6. The ceiling on the proxy corpus (measured)

`python3 scripts/docstring_ceiling.py` (read-only, stdlib, this repo's own Python, no transcripts), best
case: whole files, empty window, so nothing is "recently referenced". Percentages are of source characters.

| Group | Files | Docstring share of source | Removed, protect list as shipped | Without `error` and `directive` | Structural rules only |
|---|---|---|---|---|---|
| gateway app (cap in force) | 36 | 21.8% | **1.8%** | 13.3% | 15.1% |
| gateway app (`--no-size-cap`) | 36 | 25.1% | **2.2%** | 15.5% | 17.7% |
| gateway tests (cap in force) | 71 | 8.1% | **0.9%** | 4.2% | 4.5% |
| gateway tests (`--no-size-cap`) | 71 | 13.9% | **2.6%** | 7.4% | 8.3% |
| `scripts/` | 4 | 15.7% | **1.4%** | 12.8% | 12.8% |

- **Why so low:** of the gateway app's 198,000 docstring characters (cap in force), 150,000 sit in
  docstrings the protect list keeps and 24,000 are compressed; the rest are single-line, too small to save
  120 characters, or one paragraph with no second part. By rule, `directive` words (must, never, always,
  ...) are in 134,000 of those characters and `error` words in 87,000; 50,600 are kept by `directive`
  alone and 8,700 by `error` alone. The wide list is the whole story; narrowing it is the owner's
  decision, not a tuning I made, because a wrong keep costs tokens and a wrong cut costs a failed edit.
- **The size cap** (`MAX_BLOCK_CHARS = 80,000`, about 30 ms to parse) leaves 2 of 36 gateway app files whole
  (205,303 characters, 22.6% of that corpus), including the biggest, `app.py`. It is a pure function of the
  block, which is what keeps the prefix stable; a time-based bail-out would not be.
- **Not in the number:** the window (a name the conversation mentions keeps its docstring), partial reads
  that do not parse, and every non-Python file. Each only lowers it. The share of real input that is Python
  read from disk is the other factor and is **unmeasured**.

## 7. Quote-back: what is measured, and what is not

**The risk.** The model cannot fetch the original. If it builds an Edit's `old_string` from a line the layer
dropped, the edit fails on disk and the retry costs more than the cut saved. The marker line tells the model
the text is not verbatim, but whether it reads before it edits is **unverified**.

**The measure** (`quote_scan`, run on every request in `shadow` and `on`, inside the one request because
the client re-sends its history): for each `tool_use` that appears after a compressed block and is new to
the session, it counts `tool_use`, `quote_any` (quotes any line of a compressed block), `quote_dropped`
(quotes a line that exists only in the dropped text) and `quote_anchor` (the same, inside a match key:
`old_string`, `old_str`, `old_text`, `search`, `find`, `match`, `pattern`, `target`). Lines under 16
characters are ignored (`"""`, `return x`). Only 8-byte digests of lines are kept, in memory, never text,
and a `tool_use` id is counted once per session however often the history is re-sent. In `shadow` the model
saw the original, so a `quote_dropped` hit is an edit that `on` would have broken. It is emitted as a
`quote_scan` layer event whose detail holds four integers.

**What it cannot tell:** whether an edit would have been retried and succeeded, what the retry cost, and
anything about `on` (the model there saw the compressed text, so a hit means it recalled the dropped text).
**My proposal, for the owner to change:** do not turn `on` unless `shadow` has scanned at least 500 new
`tool_use` after compressed blocks and `quote_anchor` is 0 and `quote_dropped` is under 1% of them. No real
session has been scanned, so the rate is unknown, not zero.

## 8. Cache basis, prefix stability and latency

**What a saved token is worth.** The client re-sends its history every turn, and cache reads are 98.2% of
input tokens but 76.3% of input spend (board, step-one report). A token cut from a cached prefix is paid
once at the cache-write rate and then at the cache-read rate. `more_layers.py`'s `net_cache_estimate` basis
credits a read with a 0.9 saving, so a read costs about 0.1 of fresh input and a cut is worth about a
tenth of what `chars / 3.5` suggests after its first turn (the exact rates are the provider's, not
re-derived here). The event records `est_tokens_avoided` with basis
`chars_over_3.5_not_cache_adjusted` and no dollars; pricing it is the reader's job.

**Prefix stability.** A block's output is a pure function of its own text and `messages[0..i]` (the window
ends at the block; nothing later is read). There is no age rule and no time-based skip, the memo is a
speed-up only, and a gateway restart cannot change a result. Tests: a later mention never changes an earlier
block; appending 1, 3, 12 or 40 turns changes nothing before them; cold, warm and evicted memos agree.
The cost is that a block compressed at first sight stays compressed even if a later turn makes its docstring
matter; the model can read the file again.

**Latency (this Mac, Python 3.11, a synthetic history of 8 files and 155,000 characters, 15 cold runs):** cold memo median 54 ms and p95 61 ms (the first request after a restart in a long session),
warm 0.24 ms median, layer off 0.00 ms. Budget is 200 ms at p95 (spec section 8). The worst cold case is
about 0.4 ms per KB of candidate text, so a history of 400 KB of Python read from disk would reach the
budget once per restart. `test_docstring_compress_latency.py` pins the cold case under the budget.

## 9. Tests and mutants

72 tests in seven files (`test_docstring_compress*.py`, `docstring_fixtures.py`), run on the FMP host with
its Python 3.11 and pytest 9.0.2 through `heavy-run --remote-only`: 72 passed. The three the brief names:
a non-critical docstring is compressed (`test_non_critical_docstring_is_cut_to_its_first_sentence`), an
essential one is kept (`test_essential_docstrings_are_kept_whole`, which also proves the protect list and
not a size gate kept it, by cutting the same text with the list emptied), and a directive is protected
(its `DIRECTIVE` case and `test_the_protect_list_reads_what_would_be_dropped_not_the_kept_sentence`).
`scripts/docstring_mutation_check.py` copies the gateway tree, breaks one line at a time and requires the
named test to fail: **22 of 22 caught** at `f5b3704`. Its first run caught 18 and found four tests that
proved nothing: a size-gate test whose fixture saved less than zero characters; two checks hidden because a
window mention kept the block anyway; and one pair of reads that never shared a memo key. The first test
run had already shown that the protect-list fixtures were too short to be cut with the list emptied, so
they would have passed without it; each was fixed and the run repeated. A real bug was found by a failing
test: a fenced block's own function names were counted as a mention of itself, so a pasted file was never cut.

## 10. Wiring and registration (not done here)

- **Registration is not tiny.** Adding the name to `layer_kit.LAYERS` and a `features.py` row
  (`wired=False`) breaks `test_layer_kit.py:30-31` and `:89`, `test_layers_endpoint.py:61` and the
  `{"cascade", "decompose"}` not-wired assertion in `test_features.py`. Several sibling layers hit the same
  wall; the last commit of this PR makes those registry-derived if no sibling has by then.
- **The `apply_more` stage is its own small PR, after `type_strip`:** in `more_layers.py`, after the rewrite
  and code stages, `cur, ctx = docstring_compress.pre_forward(cur, provider=family, headers=req_headers,
  session=session, sink=sink, env=env)`, with `_Sink.record` summing the four `quote_scan` integers the way
  it sums `budget.out_n`. No `layer_events` row until the owner chooses a dollar basis (section 8).

## 11. Unverified, and owner decisions

- Real traffic has not run through it: the Python share, the partial-read share, the window hit rate and
  the quote-back rate are all **unverified**.
- The wire format of a file read is **inferred** from this session's own tool output.
- **Owner:** (1) how wide the protect list should be (section 6 shows the cost of each rule); (2) whether
  fenced Python in user text should be touched at all (it is the user's own paste); (3) whether the marker
  line stays (it costs about 10 tokens a cut and tells the model the text is not verbatim); (4) the `on`
  threshold in section 7; (5) whether comments stay with `comment_strip`; (6) any on-disk memo needs the
  owner's word; this layer keeps everything in memory.
