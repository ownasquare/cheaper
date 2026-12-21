# `url_short` (list-expand set, layer 4): boundary, premise and measured ceiling

Step zero for spec section 4 (`2026-12-21-list-expand-set-spec.md`), run against the survey
(`2026-12-21-list-expand-set-survey.md`, sections 2 to 6 and the section 8 addendum). Measured in a worktree at `origin/dev`
`3de13df`; the collision greps were re-run against `origin/dev` as of 2026-12-21 01:58 (board time, -08:00). **observed** =
I ran it or read it in git this session; **relayed** = a sibling doc or the survey says it and I did not re-open the code;
**inferred** = reasoned, not checked; **unverified** = nothing here can check it. No session transcript or harness
history was read: the corpus is this repository's own tracked files and its own `git log -p`.

## 1. Verdict

**No layer. This lane ends at a boundary doc, a reproducible ceiling script, known-answer tests and a mutation check.**
Four findings, each with its evidence below.

1. **The measured ceiling is near zero** (observed, section 3). URLs longer than the spec's 40 characters are 0.043% of
   the characters of this repo's text (60 occurrences, 47 distinct, in 415 text files; median 49 characters, longest 98).
   Not one of 415 single-file requests and not one of 1,200 sampled bundles of 6 or 12 files pays back the legend, at
   either credit ratio. The only fixture that pays is a deliberately biased one, the result of `git grep` for `https?://`
   (10.3% of its characters are long URLs): 6 estimated tokens (0.07% of the result) at the pessimistic credit, 84
   (0.94%) at the optimistic one.
2. **The break-even is high, and real repeats are low** (observed, section 3b). A request pays a 60-token legend and a
   5-token definition before any URL saves a token, so one 60-character URL must appear 8 times and one 100-character URL
   5 times. The most any one URL appears in a fixture is 3 (4 in the `git grep` result). The one case with 6 uses is
   `git log -p`, and all six sit on lines that themselves repeat, which the line unit of `substring_hoist` already covers.
3. **The table is not this lane's.** `substring_hoist` is the one with code (PR #54, open and unmerged; nothing of it is on
   `origin/dev`). Its v1 says "Windows paths and URL prefixes are not units". On this evidence they should stay out. A second
   table would be the sixth copy of one mechanism (section 2).
4. **A key the model copies breaks the call, and URLs are the text a model most often copies** (section 4). A URL is
   passed on verbatim to `WebFetch`, `curl`, `gh api`, `git clone` and into answers. The spec's "session map sent once" and
   "the original remains in the local cache" have no wire form, and nothing on the request tells the gateway which URL
   will be emitted. No zone is safe, so no key is.

Nothing was registered: no `layer_kit.LAYERS` name, no `features.py` row (a switch for a layer nothing calls is refused
there), no `apply_more` stage, no `app.py` patch. So there is no cover note or patch to deliver, and there is no
`url_short.py`: a library that selects URLs and that nothing calls would be code with no consumer.

## 2. Boundary: one reference mechanism, not six (survey section 2)

| Neighbour | What it is today | What `url_short` would add | Decision |
|---|---|---|---|
| `substring_hoist` | **PR #54, open, unmerged** (`claude/layer-substring-hoist-850bc5`, 12 files, shadow-first, `wired=False`). An inline online dictionary: `§n=text§` defines at the first rewritten use, `§n§` is the pointer, one legend line per request. Units: paragraphs (160+), lines (48+), path prefixes (32+). Costs: pointer 4, definition 5, legend 60 tokens, credited at 4.5 chars/token. Rewrites user `text` only by default; `tool_result` is the quoted zone and is off. Its doc, section 10: "Windows paths and URL prefixes are not units (v1)". | A URL selector (a regex and a 40-character floor) and an estimator over that table. | **Fold, do not duplicate.** Give it no URL unit on this evidence. If the owner wants one, it is a candidate source inside that library, with its own floor. |
| `string_intern` | PR #31, open: a boundary doc, a ceiling script and a test, no layer. A literal under about 32 characters never nets a token under the same constants. | Nothing: a URL is a longer literal. | Same answer, same constants. |
| `fragment_cache`, `boilerplate_extract` | `fragment_cache` ended as a boundary doc, a script and a test on `wt/fragment-cache` (`970f9e8`, three files, no module; PR #31's doc calls it NO-GO). My grep for `boilerplate_extract` matched docs only. | Nothing. | Write neither. |
| `entity_coref`, `sig_cache`, `const_table`, `fmt_spec`, `type_cache` | Specs and surveys only (`type_cache` is this set's other lane). Each survey names the same table. | Nothing of its own. | One table. |
| `path_norm` (multiline set, spec 4) | A spec and survey only. It shortens file **paths** (separators, `.` and `..`, a session-relative prefix) and skips under 20 characters. The survey says "a session-relative prefix is a substring hoist". | A URL is not a file path. Nothing to separate. | No overlap beyond the same table. |
| `x-cheaper-literal` | Not on `origin/dev`; PR #54 proposes it. | I propose none. | Reuse theirs if it lands. |

Rule applied: the earlier spec owns the mechanism (import-prune survey, section 1). **Evidence that no module of mine or
of a sibling is on `origin/dev`:** `git ls-tree` over `cli/assets/gateway/app/` matched one name against `hoist`,
`intern`, `fragment`, `boiler`, `type_cache`, `url_short`, `sig_cache`, `path_norm` and `entity_coref`, and it is
`hoist.py`, the shipped head breakpoint, which PR #54's own doc says is not text substitution (`hoist.py` is the control
and the only hit). `git grep -l -F` for `url_short` on `origin/dev` matched the board and three docs, and no code file. The open PRs
whose title or branch names `url`, `substring`, `hoist`, `path_norm`, `string_intern` or `fragment` are #54, #31, #30 and
#61; none names `url_short`. I read PR #54's doc in full and the first 140 lines of its library. **I did not copy or import anything
from it** (rule: never copy from an unmerged branch).

## 3. Measured ceiling (survey section 4: "token share of long URLs, how often one repeats inside a request")

Script: `scripts/url_short_ceiling.py`, stdlib only, prints counts and sizes and never text. Run it from the repo root,
`python3 scripts/url_short_ceiling.py` (`--json` for the whole result). Estimator, so that this lane is comparable with
`substring_hoist`: the tokens of an item are `ceil(chars / cpt)`; one use after the first saves `tokens - 4`; a definition
costs 5; one legend of 60 tokens is paid once per request, and only if something is promoted. Two credit ratios are shown
on purpose, 4.5 chars/token (what `substring_hoist` credits, pessimistic) and 3.0 (URLs have unusual segments and may
tokenise worse than prose; optimistic and not measured). A request is sized at 3.5 chars/token, the gateway's
`layer_kit.est_tokens`. There is no tokenizer in the tree, so every figure is an estimate.

A "request" is a proxy for the history the client resends: one file (a single Read), a bundle of 6 or 12 files (a short
session of reads; 300 draws per cell, seed 20261221), the output of `git grep -n https?://`, and `git log -p -n 40`.

### 3a. Results (observed)

| Fixture | Requests | Long URLs, share of chars | Most uses of one URL | Requests that pay, 4.5 / 3.0 chars per token |
|---|---|---|---|---|
| one file, every tracked text file | 415 | 0.043% | 3 | 0 / 0 |
| one file, `docs/` only | 144 | 0.050% | 2 | 0 / 0 |
| one file, outside `docs/` | 271 | 0.040% | 3 | 0 / 0 |
| bundle of 6, all files | 300 | 0.052% | 3 | 0 / 0 |
| bundle of 12, all files | 300 | 0.046% | 3 | 0 / 0 |
| bundle of 6, `docs/` | 300 | 0.042% | 2 | 0 / 0 |
| bundle of 12, `docs/` | 300 | 0.057% | 2 | 0 / 0 |
| `git grep -n https?://` (biased, URL-only) | 1 | 10.309% | 4 | 1 / 1: 6 tokens (0.067%) / 84 tokens (0.936%) |
| `git log -p -n 40` | 1 | 0.036% | 6 | 0 / 0 |

The same table for the **directory prefix** of every URL (`https://host/a/b` of `https://host/a/b/leaf`, at least 32
characters, which is what a URL table would most plausibly hoist, since whole URLs rarely repeat): the prefixes are 0.020%
to 0.047% of characters in the unbiased fixtures, no request pays at 4.5 chars/token, and only `git grep` pays at 3.0
(50 tokens, 0.56%).

Corpus: 415 text files, 7,549,976 characters; 22 files contain a long URL and 4 repeat one inside the file; 7 distinct
long URLs appear in two or more files.

### 3b. Break-even, by arithmetic (observed; no corpus needed)

Occurrences of ONE URL in one request before the saving is positive, legend and definition paid:

| URL length (chars) | 41 | 50 | 60 | 80 | 100 | 150 |
|---|---|---|---|---|---|---|
| uses needed at 4.5 chars/token | 12 | 10 | 8 | 6 | 5 | 4 |
| uses needed at 3.0 chars/token | 8 | 7 | 6 | 4 | 4 | 3 |

Several URLs share one legend, so two 100-character URLs used 4 times each net 44 tokens together and 0 apiece. That
needs a request with many long, repeated URLs; none of the fixtures has one.

### 3c. Where the repeats are, and whether a line unit already has them (observed)

`line_cover` in the same script. Of the 21 occurrences of a repeated long URL in the `git grep` result, 0 sit on a line
that itself repeats once the `path:line:` prefix is removed. Of the 6 in `git log -p -n 40`, all 6 do (the same
documentation line appears as diff context in several commits). So the only high-count case is a repeated line, which
`substring_hoist`'s line unit (48+ characters) already claims. A URL-specific unit adds nothing there, and where it would
add something (the same URL on different lines) the repeat count is 2 to 4, under every break-even above.

## 4. The premise checks that do not need a corpus

**A URL the model writes into a tool call or an answer must be byte-exact.** (inferred from the survey and from how
`substring_hoist` treats paths; no model was called.) The model reads a URL in a search result, a `gh` listing or a
user message, then writes it into `WebFetch`, `curl`, `gh api` or `git clone`, or quotes it in a reply. A pointer such as
`§3§` copied into that position is a broken call, and a URL is the text most likely to be passed on, more so than a path.
The ways to keep keys out of what the model emits, and why none is available here:

| Way | Why not |
|---|---|
| Rewrite only `tool_result` blocks | That is the quoted zone, and it is where search results, fetched pages and `gh` and `grep` output live. `substring_hoist` leaves it off by default for this reason. |
| Rewrite only the user's own text | A URL the user typed or pasted is the one the user will ask the model to use. No field of the request says which URL that is. |
| Leave the first use literal, key only the later ones | The model may copy either; the later use is the one nearest its answer. |
| Tell the model in a legend to write the full text | An instruction, not a proof. Whether a model obeys it is unverified (PR #54 says so, its section 10), and the legend costs 60 tokens that the break-even above already counts. |
| Expand keys on the way back (a response-side expander) | A handler change on the streaming path (`input_json_delta` arrives in pieces). `app.py` handlers are not this lane's (board hard rule 1), and PR #54 lists it as its own follow-up. |

**The spec's "session map sent once (or when it changes)" is not a wire feature.** (relayed: survey section 4, PR #54
section 2; I did not read a provider page.) The client resends the whole history on every request, so a map sent "once"
would have to be in the same request each time, its tokens count against the saving, and a map that changes moves the
cached prefix. The cache reads about 98.2% of input tokens and bills 76.3% of input spend (survey section 4, relayed from
the step-one measurement), so a prefix move is expensive. `substring_hoist`'s answer is an inline online dictionary whose
rewrite of block `i` depends only on blocks `0..i`; that design is the only one that could carry URLs, and it is not mine.

**"The original URLs remain in the local cache" has no wire form.** (relayed: survey section 4.) The gateway runs no tool
loop, so the model cannot ask for the original. The cache is a memory of what was removed, not a way back.

## 5. What this touches

New files only: `scripts/url_short_ceiling.py`, `scripts/url_short_mutations.py`,
`cli/assets/gateway/tests/test_url_short_ceiling.py` and this doc. Nothing under `cli/assets/gateway/app/` changes, no name
is added to `layer_kit.LAYERS`, no `Feature` row, no patch. Nothing imports the new files. It touches no `decide`,
`router.py`, `fingerprints_*`, effort code, `app.py` handler, tagline or dashboard code. The kill switch, latency and
ledger requirements of the spec (section 8) apply to a layer and there is none: nothing runs on a request, so nothing
adds latency, and no ledger row is written. Tokens and dollars are not blended into routing savings because none are
claimed.

## 6. Tests and mutation check

RESULT-PENDING-TESTS

RESULT-PENDING-MUTATION

## 7. Not verified, stated plainly

* **Real traffic.** The corpus is a repository of Python, JavaScript and LLM-written documents. A browsing-heavy session
  (search results, fetched pages, `gh` listings, lockfiles with `resolved` URLs, stack traces with documentation links) is
  not represented, and no transcript was read. Whole-URL repeats are probably rare even in a lockfile shape (each
  `resolved` URL is unique per package), but that is inferred, not run. A counts-only shadow counter is the only way to
  learn it (section 8).
* **The real token cost of a URL.** 4.5 and 3.0 chars/token bracket a guess; no tokenizer was run. The conclusion does
  not depend on the choice: the optimistic ratio changes the biased `git grep` fixture from 0.07% to 0.94% and every
  unbiased row stays at zero.
* **Whether a model resolves a pointer correctly**, and whether it obeys a legend that says to write the full text. Nothing
  here calls a model.
* **Provider behaviour.** The prefix and cache claims are relayed from the survey and PR #54, not re-read from a provider
  page. Dollars: none is computed, since no unbiased fixture saves a token.
* **Other URL shapes**: the regex takes `https?://` up to whitespace, a quote, an angle bracket, a backtick, a closing
  bracket or a pipe, so URLs with parentheses in the path, `ftp:` and `file:` schemes and non-ASCII URLs are not counted.
* **CI** on the PR is read back separately, in the board row.

## 8. Proposed follow-up (not started)

A counts-only shadow counter for URL units inside `substring_hoist`'s shadow mode, if PR #54 is wired: per zone, the number
of long URLs, the number of repeats, and the net under its constants, never text. It reuses the regex and the 40-character
floor of `scripts/url_short_ceiling.py` (`urls_in`, `prefixes_in`). That replaces this doc's fixture proxy with live
counts; until it shows a request that pays, a URL unit should stay out. It is the table owner's change, not this lane's.
