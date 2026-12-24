# `multiline_collapse`: step zero, boundary and measured ceiling (layer 1 of the multi-line set)

> **Update 2026-12-23.** The verdict below, "no `multiline_collapse.py`", was true when this doc was written (2026-12-21, against `origin/dev` `07d14d4`). It no longer holds: `cli/assets/gateway/app/multiline_collapse.py` reached `dev` afterwards from another batch (commit `7e22b0d9`, merged by `71670aa6`). The measurements below are of this repository's own literals and were not re-run. I did not read that module or its doc, so whether it makes the boundary reading obsolete is unverified.

Spec: `2026-12-21-multiline-set-spec.md` section 1. Survey: `2026-12-21-multiline-set-survey.md` sections 1 to 6. Written
2026-12-21 against `origin/dev` `07d14d4`. **observed** means I read it or ran it this session; **relayed** means a
sibling doc says it and I did not re-read the code; **inferred** means not checked; **unverified** means it cannot be
known from here. A grep that matched nothing is written "my grep did not match", never "there is no X".

## Verdict

**Boundary doc, no layer code.** No `multiline_collapse.py`, no `layer_kit.LAYERS` entry, no `features.py` row and no
patch ship with this lane; the one script is a read-only measurement, with its own test. Three findings carry it:

1. **The spec's literal wording selects nothing.** Its guardrail skips a string "that contains non-whitespace content on
   internal lines", so only a literal whose internal lines are whitespace-only qualifies. Over this repo's 739 multi-line
   literals, 0 hold only whitespace, 0 have all-blank interior lines, 0 are changed by a blank-run or trailing-whitespace
   rule, and 0 characters would be removed. The blank-line and trailing-whitespace half is `ws_norm` and `tokenizer_norm` ground in any case.
2. **Every reading with something to remove either changes the literal's value or is code layout.** Turning a line-wrap
   newline plus indent into one space (reading B) saves 6,155 pre-tokens of 1,093,619 (0.56%) on this repo's own Python
   and JS, by a proxy whose size and direction for a Claude tokenizer are unknown. 82.6% of that is docstrings, which
   `docstring_compress` owns. Without docstrings it is 0.098%; without docstrings and test fixtures 0.065%; prose-like
   literals alone 0.0076%. Reading C, where the language itself ignores the break, is 375 adjacent string literals
   joined across lines (0.034% by the same proxy) and 0 backslash-continued strings: the value is untouched, but it is
   code layout in files the model reads, so point 3 closes it as well.
3. **None of it is reachable on the wire in v1.** Source literals reach the gateway in `tool_result` (a file read the model
   copies into an exact-match edit) and `tool_use` (executed). The survey forbids rewriting both. In user prose the
   sibling `tokenizer_norm` already leaves fenced code, indented code and quoted strings byte for byte, for the same
   reason. What is left is a rewrite of text the model may quote back, for a saving the cache bills at the cache-read rate.

A near-zero ceiling is the result the survey asked me to expect. I report it as measured, not as a saving.

## 1. Which reading of "insignificant newline" I take, and what I measured

A newline inside a literal is data in Python, JS template literals, SQL strings and shell heredocs. It is insignificant
only for prose read by a person or a model, or in a language that ignores it. Three readings, all measured:

| Reading | Rewrite | Whose ground |
|---|---|---|
| **A, the spec's own wording** | a literal whose internal lines are whitespace-only: blank-line runs and trailing whitespace inside it | `ws_norm` (fragment spec 4), `tokenizer_norm` rules `blank_lines`, `trailing_ws`, `edge_blank`; `dup_line` for identical runs |
| **B, wrap points** | a newline between two content characters, with its indent, becomes one space; paragraph breaks and escaped newlines are kept | docstrings: `docstring_compress`. Other prose: nobody. Not prose: the literal's value changes |
| **C, the language ignores the break** | adjacent string literals joined across lines (implicit concatenation) and backslash-continued strings: the break is code layout, not data | nobody states it; it is `tokenizer_norm`'s whitespace in code, which that layer protects |

I take **B restricted to prose** as the only candidate for a layer of mine, and A as a sibling's. A is not a candidate:
it selects zero literals here.

## 1b. Boundary with the earlier siblings (survey section 1)

| Sibling | What it covers | State, re-checked at `origin/dev` `1645d30` |
|---|---|---|
| fragment `ws_norm` (spec 4) | consecutive blank lines to one, trailing whitespace, punctuation spacing; skips "content marked as literal" | no `ws_norm.py` on `origin/dev`, and none on any of 275 local and remote refs (control: `layer_kit.py` on 233) |
| code-text `tokenizer_norm` | whitespace rules on the user's own prose: `crlf`, `nbsp`, `inline_ws`, `trailing_ws`, `blank_lines`, `edge_blank`; leaves fenced code, indented code, quoted strings and inline code alone; skips a block that looks like code; `on` applies only rules the owner approved per tokenizer, list ships empty | library on branch `claude/nostalgic-allen-d94ba9`, tip `2ebf965`, 8 commits ahead and 70 behind `origin/dev`, **unmerged**. Its own doc (section 6, relayed) measures every whitespace rule at 0 changes on this repo's 99 Markdown docs, which agrees with reading A below. I read its step-zero doc and grepped its module for the protection and scope lines; I did not read the module end to end |
| code-text `docstring_compress` | docstrings and comments to a one-line summary or dropped, extractive | its board row names a lane (branch `claude/modest-wescoff-7c5cde`, at `07c98a8`, 0 commits ahead of `origin/dev`; relayed); no `docstring_compress.py` on any ref I scanned |
| constprop `dup_line` | runs of 3 or more identical lines of 10 or more characters, to one line plus a count | no `dup_line.py` on any ref I scanned |

The one slice no sibling states is whitespace inside a string literal in code. Sections 2 and 3 show why that slice is empty.
`tokenizer_norm` is unmerged, so its protections are a design I read, not a shipped fact; if it changes, re-run
the measurement in section 2 before reopening this lane.

## 2. The ceiling, measured on this repo's own sources

**Corpus.** Every tracked `.py` and `.js` file at `origin/dev` `07d14d4`: 223 files, 221 measured, 1,093,619 pre-tokens.
Skipped, because my JS scanner ended inside a template literal (it does not understand regex literals):
`cli/test/thread_watchdog.test.js` and `scripts/render-changelog.js`. Python: stdlib `tokenize` and `ast`, triple-quoted
strings that span lines; a docstring is the first statement of a module, class or function. JS: backtick literals whose
static text spans lines (`${ }` expressions excluded). HTML, shell heredocs and Markdown were not measured.
The kind is a heuristic: `docstring`, `test_fixture` (a path under a tests folder), then `prose_like` or `code_like` by
symbol density. No traffic and no transcript was read.

**Proxy, named as one.** There is no tokenizer in the gateway (the layers-c and code-text surveys, relayed) and `tiktoken`
is not installed (my import failed), and I downloaded none. The count is **pre-tokens from the public `cl100k_base`
split pattern**, written with stdlib `re` (checked equal to the `regex`-module form on all 223 files; the two differ only
for exotic digits such as superscripts). Each pre-token is at least one BPE token, so the count is a lower bound on
`cl100k` tokens; a difference of two lower bounds bounds nothing, so every saving here is a proxy estimate of unknown
size and direction for a Claude tokenizer. It is not a Claude tokenizer; the Anthropic docs, as the sibling doc quotes them, say 4.7 and later
tokenize differently (relayed). `layer_kit.est_tokens` (3.5 chars per token) is a size gate and is not used.

**Instrument checks (red-green).** The script's own self-test asserts known positives and negatives: two interior wraps
found in a three-line literal and the opening and closing newline not counted; a paragraph break `a\n\nb` and an escaped
newline not counted; a docstring detected and an ordinary literal not; a single-line literal not a candidate; a nested
template literal found and an unterminated one reported as desync. It also pins the proxy's direction:
`pre("a\n    b")` is 4, `pre("a\nb")` is 3 and `pre("a b")` is 2. **The self-test failed twice before it passed, and both
were my errors.** First, the quote delimiters counted as content, so the newline after `"""` looked like a wrap point.
Second, the proxy cannot see blank-line collapse at all: a whitespace run holding a newline is one pre-token whatever its
length (the sibling doc quotes the same property), so a pre-token figure for reading A is 0 by construction. Reading A is
therefore counted in literals changed and characters removed, which do not depend on the proxy.

### Results

| Kind | Literals | Pre-tokens | Wrap points | B saves | B share of corpus |
|---|---|---|---|---|---|
| docstring (all Python) | 636 | 84,564 | 3,455 | 5,085 | 0.465% |
| test_fixture | 42 | 5,839 | 407 | 359 | 0.033% |
| code_like (35 JS, 2 Python) | 37 | 9,893 | 748 | 628 | 0.057% |
| prose_like (21 JS, 3 Python) | 24 | 1,278 | 105 | 83 | 0.0076% |
| **total** | **739** | **101,574** | **4,715** | **6,155** | **0.563%** |

Excluding docstrings: 1,070 (0.098%). Excluding docstrings and test fixtures: 711 (0.065%). The largest single
`code_like` hit is the usage text at `cli/bin/cheaper.js:7`, 140 of the 628: there each newline is the printed layout,
so collapsing it would change program output. A wrap point saves 1 pre-token with no indent and 2 with a 4-space
indent under this proxy; the corpus average is 1.31. That verifies the survey's "one or two tokens" for this proxy only.

**Reading A, the spec's wording.** 739 literals: 0 changed by a blank-run or trailing-whitespace rule, 0 characters
removable, 0 with every interior line blank, and 0 that hold only whitespace (the spec's own test case; the script finds
it in a fixture, so the zero is a measurement). 394 have at least one interior blank line, a paragraph break that every
sibling rule keeps. The repo's literals carry no redundant whitespace to collapse.

**Reading C, the language ignores the break (Python only).** 375 sites where two string literals sit on different lines
with only whitespace between them (implicit concatenation). Replacing that gap with one space would save 375 pre-tokens,
0.034% of the corpus, and leave every value unchanged. 0 single-quoted strings are continued with a backslash. This is
code layout in files read through `tool_result`, so the exact-match hazard in section 3 applies to it unchanged. JS `+`
concatenation across lines, SQL, shell and HTML were not counted.

**Reproduce.** `python3 scripts/multiline_collapse_measure.py <rev> <repo>`; it is stdlib only, reads git blobs,
writes nothing and runs its self-test first. The numbers above are its output at `07d14d4`; a second run of the
committed script reproduced the corpus size, the per-kind table and the totals exactly. **Mutation check:** I broke
nine lines the self-test reads (the wrap lookbehind, the escaped-newline guard, `blank_collapse`, docstring detection, the
desync report, the whitespace-only test, the cross-line join test, the comment-gap test and the continued-string test)
and the self-test failed for all nine, with the unmutated script passing.
`cli/assets/gateway/tests/test_multiline_collapse_measure.py` runs the self-test and a known-answer corpus run on a
temporary git repository.

## 3. Premise checks (survey section 4 and the survey's "inferred" items)

| Premise | Result |
|---|---|
| A newline inside a literal is data, so "insignificant" holds only for prose | **Holds.** Observed in the corpus: 42 test fixtures that tests assert on, and a CLI usage text whose newlines are its layout. Reading B is sound only for prose, and the only prose with a measurable amount is the docstrings `docstring_compress` owns |
| The ceiling is near zero | **Holds**, section 2: 0.065% of pre-tokens outside docstrings and fixtures, 0.0076% for prose-like literals, by a proxy estimate. The proxy is not a Claude tokenizer, so the direction there is unknown |
| The exact-match edit hazard | **Holds, and it closes the wire.** `more_layers.apply_more` handles `hoist`, `delta`, `budget`, `prefetch` and edits no `tool_result` or `tool_use` (read in full). Every `tool_result` match in `cli/assets/gateway/app/*.py` at `07d14d4` is a reader or a stand-down test (`cascade.py`, `decompose.py`, `layer_kit.py`, `learning_store.py`, `max_tokens_adapt.py`, `output_budget.py`, `router.py`). A literal read from a file would be rewritten only inside a `tool_result`; I do not do that. The gateway running no tool loop is the survey's statement and I did not re-verify it |
| Prefix stability | **Moot.** A library would be a pure function memoized by content hash, but with no stage there is nothing to memoize. Turning any text layer on mid-session moves the cached prefix once. Cache reads are 98.2% of input tokens (relayed, step-one measurement), so a saved token on a re-sent block is a cache-read token |
| `x-cheaper-literal` | My `git grep -F` over `cli` at `07d14d4` matched 0 files; the control `tokens_avoided` matched 25 files. I do not propose it: no layer of mine needs it |
| `_fwd_headers` strips `x-cheaper-*` | **Holds as an allow-list**: `app.py:503-509` forwards only `_FWD_EXACT` or a prefix in `("anthropic-", "openai-", "x-stainless-")`. A marker is read from `req_headers`. I read the prefix tuple and the function, not every name in `_FWD_EXACT` |
| `layer_kit.LAYERS` | Line 43 at `07d14d4` is still `("prefetch", "budget", "delta", "cascade", "hoist", "decompose")`. `tokenizer_norm` registers itself on its own branch only. I register nothing |
| Dollars | `metrics.py:583` has `dollars_avoided REAL` and `record_layer_event` is at `:744`; its docstring (`:756`) says an unknown price is stored NULL. I did not read the full signature, and I log nothing, so I make no claim about it |

## 4. What this leaves, and what I did not verify

* **Left for a sibling.** Reading A belongs to `ws_norm` or `tokenizer_norm`, whichever lands first, and the mechanism is
  theirs. Docstring wraps belong to `docstring_compress`. If either would collapse wrap points inside a docstring or a
  quoted string, this doc is the measured proxy estimate for that choice (section 2), and it should be weighed against the
  exact-match hazard in section 3.
* **Reopen this lane only if** the owner wants line-wrapped prose in a literal collapsed for a named, bounded surface (for
  example help text the model never edits), or an offline tokenizer measurement on the owner's own prompts shows a
  saving well above this proxy. Neither is shown here.
* **Unverified.** Any figure in Claude tokens: the proxy is `cl100k`-style, so its savings are estimates of unknown direction. Reading C
  outside Python. The share of real traffic
  that carries a multi-line literal in a user text block: no transcript was read, and the ledger stores no request bodies.
  HTML, heredoc and Markdown literals, and two JS files. The `tokenizer_norm` module beyond its protection lines. That the
  gateway has no tool loop. The interaction of a cache-prefix move with a literal rewrite: not measured, because nothing
  was built.

## 5. Decisions for the owner

1. Accept the boundary: the layer ends here, with `ws_norm` or `tokenizer_norm` owning the whitespace half.
2. Say whether a wrap-point collapse inside docstrings is wanted at all; if so, it is `docstring_compress`'s call.

## 6. What this change touches

New: this doc, `scripts/multiline_collapse_measure.py` (read-only, stdlib only, self-testing), its test
`cli/assets/gateway/tests/test_multiline_collapse_measure.py`, plus my two board rows. Nothing imports the script.
No edit to `app.py`, `router.py`, `fingerprints_*`, `layer_kit.py`, `more_layers.py`, `features.py`, `store.py`,
`metrics.py`, the tagline or the dashboard. Lock-step phases skipped, each recorded in one
Process-deviation row on the board: `dev-implementer` (no layer to build; only the measurement script and its test were
written), `reviewer` (advisor reads of the transcript stood in), `qa-runner` (one test file, for the script only),
`reviewer-qa`, `uat-releaser` and `auditor` (nothing to review, release or audit beyond this doc), the team MANIFESTO
reads, both plan sub-agents, and the post-chat handoff `.mdc` (this doc, the board rows and a hand-over note in the
dispatcher's shared notes folder are the record). Each skipped phase is N/A, not done.
