# `url_short` (list-expand set, layer 4): boundary, premise and measured ceiling

Step zero for spec section 4 (`2026-12-21-list-expand-set-spec.md`), run against the survey
(`2026-12-21-list-expand-set-survey.md`, sections 2 to 6 and the section 8 addendum). Every number below was measured on
the committed tree of `origin/dev` `3de13df`, and reproduces with `python3 scripts/url_short_ceiling.py --rev 3de13df`
(the script reads the tree through `git archive`, so a later commit does not move it). The collision greps were re-run
against `origin/dev` as of 2026-12-21 01:58 (board time, -08:00). **observed** = I ran it or read it in git this session;
**relayed** = a sibling doc or the survey says it and I did not re-open the code; **inferred** = reasoned, not checked;
**unverified** = nothing here can check it. No session transcript or harness history was read: the corpus is this
repository's own committed files and its own `git log -p`.

## 1. Verdict

**No layer. This lane ends at a boundary doc, a reproducible ceiling script, known-answer tests and a mutation check.**
Five findings, each with its evidence below.

1. **On this repo's text the ceiling is near zero** (observed, section 3). URLs longer than the spec's 40 characters are
   0.043% of the characters (60 occurrences, 47 distinct, in 415 text files; median 49 characters, longest 98). Not one of
   415 single-file requests and not one of 1,200 sampled bundles of 6 or 12 files pays back the legend, at either credit
   ratio. The only fixture that pays is a deliberately biased one, the result of `git grep` for `https?://` (10.3% of its
   characters are long URLs): 6 estimated tokens (0.07% of the result) at the pessimistic credit, 84 (0.94%) at the
   optimistic one. This repo is Python, JavaScript and LLM-written documents; it is not a browsing session.
2. **The break-even is high for a whole URL** (observed, section 3b). A request pays a 60-token legend and a 5-token
   definition before any URL saves a token, so one 60-character URL must appear 8 times and one 100-character URL 5 times.
   The most any one URL appears in the unbiased fixtures is 3. The one case with 6 uses is `git log -p`, and all six sit on
   lines that themselves repeat, which the line unit of `substring_hoist` already covers (section 3c).
3. **The one shape that pays is a listing of URLs that share a directory prefix, and it is the prefix, not the URL**
   (observed on a synthetic, labelled fixture, section 3d). Thirty `gh pr list`-style lines with one 42-character prefix net
   109 tokens (16.8% of the listing) at the pessimistic credit and 225 (34.6%) at the optimistic one; every URL in it is
   unique, so a whole-URL table nets 0. That is the spec's mechanism with the wrong unit. Whether real traffic carries such
   listings is **unmeasured** (search results, `gh` and `git remote` output, lockfiles, sitemaps are the candidates).
4. **The table is not this lane's, and it does not cover that shape.** `substring_hoist` is the one with code (PR #54,
   open and unmerged; nothing of it is on `origin/dev`). Its v1 says "Windows paths and URL prefixes are not units", and its
   path regex matches 0 of the 30 lines of the listing (control: 30 of 30 on an absolute-path listing; section 2). A second
   table would be the sixth copy of one mechanism.
5. **A key the model copies breaks the call, and URLs are the text a model most often copies** (section 4). A URL is
   passed on verbatim to `WebFetch`, `curl`, `gh api`, `git clone` and into answers. The spec's "session map sent once" and
   "the original remains in the local cache" have no wire form, and nothing on the request tells the gateway which URL
   will be emitted. The listing of finding 3 arrives in a `tool_result`, the quoted zone that PR #54 leaves off.

So: **no `url_short.py`.** What the evidence supports is one hand-over to the table's owner, a URL directory prefix as a
candidate unit, shadow-counted first and left out of the quoted zone until their A/B exists (section 8). Nothing was
registered: no `layer_kit.LAYERS` name, no `features.py` row (a switch for a layer nothing calls is refused there), no
`apply_more` stage, no `app.py` patch, so there is no cover note or patch to deliver.

## 2. Boundary: one reference mechanism, not six (survey section 2)

| Neighbour | What it is today | What `url_short` would add | Decision |
|---|---|---|---|
| `substring_hoist` | **PR #54, open, unmerged** (`claude/layer-substring-hoist-850bc5` at `2a6bfcf`, 12 files, shadow-first, `wired=False`). An inline online dictionary: `§n=text§` defines at the first rewritten use, `§n§` is the pointer, one legend line per request. Units: paragraphs (160+), lines (48+), path prefixes (32+). Costs: pointer 4, definition 5, legend 60 tokens, credited at 4.5 chars/token. Rewrites user `text` only by default; `tool_result` is the quoted zone and is off. Its doc, section 10: "Windows paths and URL prefixes are not units (v1)". Its path regex (`substring_hoist.py:230`) cannot start inside a URL: its look-behind refuses a path that follows `/`, `.` or a word character. **Run:** 0 matches on the 30-line URL listing of section 3d, 30 on a 30-line absolute-path listing, the same regex. | A URL selector (a regex and a floor) and an estimator over that table. | **Fold, do not duplicate.** The gap is real and it is theirs: a directory-prefix unit for URLs, with its own floor, is the candidate (section 8). |
| `string_intern` | PR #31, open: a boundary doc, a ceiling script and a test, no layer. A literal under about 32 characters never nets a token under the same constants. | Nothing: a URL is a longer literal. | Same answer, same constants. |
| `fragment_cache`, `boilerplate_extract` | `fragment_cache` ended as a boundary doc, a script and a test on `wt/fragment-cache` (`970f9e8`, three files, no module; PR #31's doc calls it NO-GO). My grep for `boilerplate_extract` matched docs only. | Nothing. | Write neither. |
| `entity_coref`, `sig_cache`, `const_table`, `fmt_spec`, `type_cache` | Specs and surveys only (`type_cache` is this set's other lane). Each survey names the same table. | Nothing of its own. | One table. |
| `path_norm` (multiline set, spec 4) | A spec and survey only. It shortens file **paths** (separators, `.` and `..`, a session-relative prefix) and skips under 20 characters. The survey says "a session-relative prefix is a substring hoist". | A URL is not a file path. Nothing to separate. | No overlap beyond the same table. |
| `x-cheaper-literal` | Not on `origin/dev`; PR #54 proposes it. | I propose none. | Reuse theirs if it lands. |

Rule applied: the earlier spec owns the mechanism (import-prune survey, section 1). **Evidence that no module of mine or
of a sibling is on `origin/dev`:** `git ls-tree` over `cli/assets/gateway/app/` matched one name against `hoist`,
`intern`, `fragment`, `boiler`, `type_cache`, `url_short`, `sig_cache`, `path_norm` and `entity_coref`, and it is
`hoist.py`, the shipped head breakpoint, which PR #54's own doc says is not text substitution (`hoist.py` is the control
and the only hit). `git grep -l -F` for `url_short` on `origin/dev` matched the board and three docs, and no code file.
The open PRs whose title or branch names `url`, `substring`, `hoist`, `path_norm`, `string_intern` or `fragment` are #54,
#31, #30 and #61; none names `url_short`. I read PR #54's doc in full and the first 140 lines of its library, and ran its
path regex on two fixtures. **I did not copy or import anything from it** (rule: never copy from an unmerged branch).

## 3. Measured ceiling (survey section 4: "token share of long URLs, how often one repeats inside a request")

Script: `scripts/url_short_ceiling.py`, stdlib only, prints counts and sizes and never text (`--json` for the whole
result). Estimator, so that this lane is comparable with `substring_hoist`: the tokens of an item are `ceil(chars / cpt)`;
one use after the first saves `tokens - 4`; a definition costs 5; one legend of 60 tokens is paid once per request, and only
if something is promoted. Two credit ratios are shown on purpose, 4.5 chars/token (what `substring_hoist` credits,
pessimistic) and 3.0 (URLs have unusual segments and may tokenise worse than prose; optimistic and not measured). A request
is sized at 3.5 chars/token, the gateway's `layer_kit.est_tokens`. There is no tokenizer in the tree, so every figure is an
estimate.

A "request" is a proxy for the history the client resends: one file (a single Read), a bundle of 6 or 12 files (a short
session of reads; 300 draws per cell, seed 20261221), the lines of the tree that contain `https?://` (what
`git grep -n https?://` prints), and `git log -p -n 40`.

### 3a. Results on this repo's text (observed)

| Fixture | Requests | Long URLs, share of chars | Most uses of one URL | Requests that pay, 4.5 / 3.0 chars per token |
|---|---|---|---|---|
| one file, every text file | 415 | 0.043% | 3 | 0 / 0 |
| one file, `docs/` only | 144 | 0.050% | 2 | 0 / 0 |
| one file, outside `docs/` | 271 | 0.040% | 3 | 0 / 0 |
| bundle of 6, all files | 300 | 0.052% | 3 | 0 / 0 |
| bundle of 12, all files | 300 | 0.046% | 3 | 0 / 0 |
| bundle of 6, `docs/` | 300 | 0.042% | 2 | 0 / 0 |
| bundle of 12, `docs/` | 300 | 0.057% | 2 | 0 / 0 |
| `https?://` lines (biased, URL-only) | 1 | 10.31% | 4 | 1 / 1: 6 tokens (0.067%) / 84 tokens (0.936%) |
| `git log -p -n 40` | 1 | 0.036% | 6 | 0 / 0 |

The same table for the **directory prefix** of every URL (`https://host/a/b` of `https://host/a/b/leaf`, at least 32
characters): the prefixes are 0.020% to 0.047% of characters in the unbiased fixtures, no request pays at 4.5 chars/token,
and only the biased `https?://` lines pay at 3.0 (50 tokens, 0.56%).

Corpus: 415 text files, 7,549,976 characters; 22 files contain a long URL and 4 repeat one inside the file; 7 distinct long
URLs appear in two or more files.

### 3b. Break-even for one whole URL, by arithmetic (observed; no corpus needed)

Occurrences of ONE URL in one request before the saving is positive, legend and definition paid:

| URL length (chars) | 41 | 50 | 60 | 80 | 100 | 150 |
|---|---|---|---|---|---|---|
| uses needed at 4.5 chars/token | 12 | 10 | 8 | 6 | 5 | 4 |
| uses needed at 3.0 chars/token | 8 | 7 | 6 | 4 | 4 | 3 |

Several URLs share one legend, so two 100-character URLs used 4 times each net 44 tokens together and 0 apiece.

### 3c. Where the repeats are, and whether a line unit already has them (observed)

`line_cover` in the same script. Of the 21 occurrences of a repeated long URL in the `https?://` lines, 0 sit on a line that
itself repeats once the `path:line:` prefix is removed. Of the 6 in `git log -p -n 40`, all 6 do (the same documentation line
appears as diff context in several commits). So the only high-count case in the repo is a repeated line, which
`substring_hoist`'s line unit (48+ characters) already claims.

### 3d. The one shape that pays: a URL listing with a shared prefix (SYNTHETIC, labelled, not traffic)

Raised by the review of this lane: a falsifier for findings 1 and 2. `listing_fixture(n)` writes `n` lines of the shape
`#N fix the thing number N https://github.com/ownasquare/cheaper/pull/N` (2,270 characters for `n` = 30). It is built, not
observed: nothing says how often a request carries such a listing.

| Items | Whole-URL table, net | Directory-prefix unit, net at 4.5 | share of the listing | net at 3.0 | share |
|---|---|---|---|---|---|
| 10 | 0 | 0 | 0% | 25 | 11.6% |
| 30 | 0 | 109 | 16.8% | 225 | 34.6% |
| 100 | 0 | 529 | 24.4% | 925 | 42.6% |

The 42-character prefix needs a listing of 12 items at 4.5 chars/token and 8 at 3.0 (`breakeven_uses(42, ...)`). Every URL
is unique, so the spec's whole-URL replacement finds nothing; the saving is entirely the shared prefix, which is a
directory-prefix unit and not "a URL that repeats". **It is the only synthetic shape I built; I did not search for others**
(a lockfile's `resolved` URLs share only the registry host, under 32 characters, and each per-package directory prefix
appears about once; inferred, not run).

## 4. The premise checks that do not need a corpus

**A URL the model writes into a tool call or an answer must be byte-exact.** (inferred from the survey and from how
`substring_hoist` treats paths; no model was called.) The model reads a URL in a search result, a `gh` listing or a
user message, then writes it into `WebFetch`, `curl`, `gh api` or `git clone`, or quotes it in a reply. A pointer such as
`§3§` copied into that position is a broken call, and a URL is the text most likely to be passed on, more so than a path.
The ways to keep keys out of what the model emits, and why none is available here:

| Way | Why not |
|---|---|
| Rewrite only `tool_result` blocks | That is the quoted zone, and it is where search results, fetched pages and `gh` and `grep` output live, including the listing of section 3d. `substring_hoist` leaves it off by default for this reason. |
| Rewrite only the user's own text | A URL the user typed or pasted is the one the user will ask the model to use. No field of the request says which URL that is. |
| Leave the first use literal, key only the later ones | The model may copy either; the later use is the one nearest its answer. |
| Tell the model in a legend to write the full text | An instruction, not a proof. Whether a model obeys it is unverified (PR #54 says so, its section 10), and the legend costs 60 tokens that the break-even above already counts. |
| Expand keys on the way back (a response-side expander) | A handler change on the streaming path (`input_json_delta` arrives in pieces). `app.py` handlers are not this lane's (board hard rule 1), and PR #54 lists it as its own follow-up. |

A directory-prefix key is less dangerous than a whole-URL key, since the leaf stays literal (`§1§/55`), but it is the same
class of risk, and nothing here measures it.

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

**Blast radius (derived by grep, not recalled).** `git grep -l -F` for `url_short_ceiling` and `url_short_mutations` matches
only this doc, the test, the script and the driver (control: `layer_kit` matches 28 files under `cli/assets/gateway`).
Nothing under `cli/assets/gateway/app/` is touched and nothing imports the new files, so no existing gateway test is in
this change's reach. I ran none of them and claim nothing about them. The selected set is
`cli/assets/gateway/tests/test_url_short_ceiling.py`, 21 tests.

**What the tests pin.** Every expected number is worked out by hand in the test's docstring and comments: the constants
that match `substring_hoist`; the 40-character floor (40 is not long, 41 is); trailing punctuation and a Markdown closing
parenthesis; the 32-character prefix floor; token estimates as a ceiling; the net of one URL used 6, 5 and 4 times at both
credits (30, 11 and 0 at 4.5; 85 at 3.0); two URLs sharing one legend (44 together, 0 apiece); the 60-character URL that
needs 8 uses; an item whose pointer costs as much as it saves; the break-even table against the direct computation;
`summarize` (17.143% of characters, 2.997% of the request); `line_cover` in its three modes; the synthetic listing (2,270
characters, 30 unique URLs, 109 and 225 tokens on the prefix, 0 on the whole URL, 12 and 8 items to break even); and, only
inside a git checkout, that the script runs on this repository, reports a revision, inspects at least 50 files and is
byte-for-byte reproducible at a named revision.

**Results, by what actually ran.**

| Run | Where | Result |
|---|---|---|
| `pytest`, the 18 tests that existed then, through `heavy-run --local` | this Mac, 02:03:47 board time | `18 passed in 0.32s` (this is before the listing fixture, `--rev` and the reproducibility test were added) |
| the final 21 test functions called one by one in the checkout (not pytest) | this checkout, before the commit | 21 ok, 0 failed |
| the final test file through the stdlib runner of the mutation driver, in an isolated copy, `heavy-run --remote-only` | `fmp-2022-1`, tree `61aa342`, 0 local changes | control: 19 passed, 0 failed, 2 skipped (the two that need a git checkout) |
| `pytest` on the final 21-test file, through `heavy-run --local` | this Mac, 02:38:38 board time | `21 passed in 0.89s` |
| **`pytest` at the landed state**: the same file on the clean worktree at `0c53e2d`, which is contained in `origin/dev`, through `heavy-run --local` | this Mac, 03:22:10 board time | `21 passed in 1.12s` (every run above this row ran before the branch landed) |
| CI, step "Gateway pytest suite" (`python3 -m pytest cli/assets/gateway/tests`), push run 50781708167 on `ebfaa18` | GitHub Actions, Linux | `17 failed, 3010 passed, 2 xfailed`. All 17 failures are in `test_max_tokens_adapt.py`, and the sorted list of ids is identical to the 17 failures of `dev` run 50758810495 (head `db770c1`); none is in this change |

The first `pytest` job waited about 30 minutes in the local line before it ran (a remote host has no pytest, relayed from a
note of an earlier session in this repo; I did not check), and the line was stuck behind the same five waiters for about
15 minutes in between. That is why the mutation driver carries its own stdlib runner: it calls the same test functions
with the same assertions, so it could run on a remote host in 3 seconds, but it is not pytest.

**Mutation check** (`scripts/url_short_mutations.py`, run through `heavy-run --remote-only` on `fmp-2022-1`, 3 seconds):
the unmutated copy is green (19 passed, 2 skipped), each mutation is applied to a scratch copy after asserting that its
anchor matches exactly once and that the file changes, and **14 of 14 mutants are killed by the test named for them**:
no legend; URL floor 39; prefix floor 20; the first use counted as saved; no definition cost; the legend charged per item;
token estimate floored instead of ceiled; trailing punctuation kept; request ratio 4.0; the grep prefix kept; the diff
marker kept; every URL counted as repeated; the break-even off by ten; and the listing's URLs not unique. Two guard lines
in the script are not mutated on purpose: `if per_use <= 0` and `if n < 2` are redundant with the `net0 > 0` test (an item
that saves nothing cannot net a positive amount), so a mutant of either is equivalent and cannot be killed.

## 7. Not verified, stated plainly

* **Real traffic.** The corpus is a repository of Python, JavaScript and LLM-written documents. A browsing-heavy session
  (search results, fetched pages, `gh` listings, lockfiles with `resolved` URLs, stack traces with documentation links) is
  not represented, and no transcript was read. How often a listing with a shared prefix reaches a request is the open
  question, and only a counts-only shadow counter can answer it (section 8).
* **The real token cost of a URL.** 4.5 and 3.0 chars/token bracket a guess; no tokenizer was run. On the repo's own text
  the conclusion does not depend on the choice (every unbiased row stays at zero); on the listing it does (16.8% against
  34.6%).
* **Whether a model resolves a pointer correctly**, and whether it obeys a legend that says to write the full text. Nothing
  here calls a model.
* **Provider behaviour.** The prefix and cache claims are relayed from the survey and PR #54, not re-read from a provider
  page. Dollars: none is computed; the ledger values tokens at `cache_read`, the lowest rate, and no layer is built.
* **PR #54 as it will land.** I read it at `2a6bfcf` and ran its path regex; the PR is open and may change.
* **Other URL shapes**: the regex takes `https?://` up to whitespace, a quote, an angle bracket, a backtick, a closing
  bracket or a pipe, so URLs with parentheses in the path, `ftp:` and `file:` schemes and non-ASCII URLs are not counted.
* **CI** beyond the push run quoted in section 6 (the `pull_request` runs, and any commit after `ebfaa18`) is read back in
  the board row, not here.

## 8. Proposed follow-up (not started, and not this lane's)

For the owner of `substring_hoist` (PR #54), if it is wired: add a **URL directory-prefix** unit as a shadow-only candidate,
counts only (per zone: the number of URLs, the number of distinct prefixes of 32 or more characters, and the net under its
own constants), never text. It can reuse `urls_in` and `prefixes_in` from `scripts/url_short_ceiling.py` (the regex and the
cut at the last slash). It stays out of the quoted zone until that library's A/B shows that a model does not copy a pointer
into a call. Until the counter shows a request that pays, no unit should be added. A whole-URL unit is not proposed: it
needs 5 uses of a 100-character URL and found none in 415 files.
