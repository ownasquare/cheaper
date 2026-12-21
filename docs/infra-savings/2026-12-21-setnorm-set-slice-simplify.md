# `slice_simplify` (set-normalization set, layer 6): step zero, ceiling and verdict

Lane `slice-simplify`, branch `wt/slice-simplify`; merged as PR #80 (`4ed0f06`, 2026-12-21 11:10Z), with section 7 completed by a
docs-only follow-up. Written 2026-12-21 against `origin/dev` `b993fff` (survey and spec of
this set on `origin/dev`). **observed** = measured or read by this lane; **inferred** = reasoned, not checked.
Raw output: `side-session-notes/.../slice-simplify-ceiling-output.txt` and `.json` (the dispatcher's notes folder).

## Verdict

**The ceiling is near zero, so the layer stays off and nothing is wired.** The measurement, observed:

| Corpus | Python files | Slices | Qualifying slices | Tokens saved (cl100k) | Share of the corpus |
|---|---|---|---|---|---|
| this repo at `b993fff` | 121 | 167 | **2** | 3 | 0.0005% |
| this repo, every `.py` version in `origin/dev` history | 329 versions | 1,098 | 2 distinct (each in 1 version) | 3 | not a rate: versions repeat |
| Python 3.11 standard library (outside the repo) | 674 | 2,150 | **45** | 83 (o200k: 82) | 0.003% |

All 47 are the same form, a leading `0` (`x[0:n]`). The other three forms the brief names (an explicit `None` bound or
step, a step of `1`) and the empty trailing colon occur **0 times in 2,317 slices**; an independent `grep` over the standard
library agrees (section 3.4). Even if every input token were code that looked like the standard library, the layer would
remove at most three thousandths of one percent of it. In v1 scope (user text and `system`) it would see almost none of that.

What this lane delivers instead of a layer: this doc; `scripts/slice_simplify_ceiling.py` (the measurement, and
`shadow_measure(body)`, a counts-only function over one request body); `cli/assets/gateway/tests/test_slice_simplify_ceiling.py`;
`scripts/slice_simplify_mutants.py` (the mutation check). **Not built:** `app/slice_simplify.py`, a `layer_kit.LAYERS` name,
a `features.py` row, a `more_layers` stage. Per the lane rules a library is built "only for what survives", and nothing does.

## 1. Design that the measurement uses (and a future build would reuse)

- **Exact-span deletions on the original text.** `ast` gives where each `ast.Slice` is; `tokenize` finds its top-level
  colons; the dropped default and (for a step) its colon are deleted. Every kept character is the caller's own byte.
  `ast.unparse` is never used. Positions are UTF-8 byte columns, converted to character offsets, and lines are split the way
  the parser splits them (`\n`, `\r`, `\r\n` only; `str.splitlines` also splits on `\x0c` and would drift the offsets).
- **What is dropped:** a leading `0` when the step is absent, `None` or a positive literal; an explicit `None` bound or step;
  a step of `1`; an empty trailing colon (`x[a:b:]`). **What is never touched:** a negative or unknown step (the whole slice
  is left alone, counted as `blocked`), `x[:len(x)]`, a parenthesised or computed bound (`(0)`, `0+0`), `True`, `0.0`.
- **Excluded though they would qualify, and counted:** a slice inside a tuple subscript (a list takes no tuple; numpy and
  pandas do), `.loc`, `.iloc`, `.at`, `.iat`, `.ix` and `np.r_`, `c_`, `s_`, `mgrid`, `ogrid`, `index_exp` bases, f-string
  interiors, multi-line slices, a bare lambda, and any file that mentions numpy, pandas, torch, tensorflow, jax, xarray,
  scipy, cupy, polars or dask.
- **strict and loose.** A site is *strict* when the subscripted value is provably a builtin sequence (a list, tuple, str or
  bytes display, a list comprehension, or a call to `list`, `tuple`, `str`, `bytes`, `bytearray`, `sorted`, `range`,
  `repr`); otherwise *loose*: a bare name could be a list or a class that reads the slice object (a test shows
  `r[0:3] != r[:3]` for a recording `__getitem__`). **Every qualifying slice found is loose; strict is 0 of 47.**
- **Check on every rewrite.** The rewritten file is re-parsed and its tree compared with the old tree after setting only the
  dropped defaults to `None`: 27 files (2 repo, 25 stdlib), 0 mismatches. A 210-slice grammar is also evaluated old versus
  new on a list, str, tuple, bytes and range (section 7).
- **Python version.** `ast.Slice` has no position before 3.9, so the analyzer returns "unparsed" below it. The same 16 probe
  slices give the same positions on `/usr/bin/python3` 3.9.6 and on 3.11.0, and the repo scan finds the same 2 sites on both
  (observed). CI runs 3.11.

## 2. Each premise, with a verdict

| # | Premise (spec section 6, survey section 5 item 6) | Verdict | Evidence |
|---|---|---|---|
| 1 | "Slice expressions use default start, stop or step values that can be omitted." | **holds, and is rare** | 47 of 2,317 slices (2.0%), all a leading `0`; section 3. |
| 2 | "The original slice remains in the local cache." | **fails** (survey section 4) | The model cannot ask a proxy for anything; the rewritten text is all it ever sees. In memory it is a measurement aid, not a recovery path. Nothing is kept on disk. |
| 3 | "Skipped for expressions under 30 tokens." | **decided: the enclosing block** | Section 4. Read literally it skips every slice (a slice is 1 to 2 est tokens). |
| 4 | "The saving is one or two tokens a slice." | **holds** (0 to 3) | Section 3.1: 1 to 3 real tokens by form, the layer's own gate often 0. |
| 5 | "Defaults differ for a negative step." | **holds** | `d[0:n:-1]` and `d[:n:-1]` select different items at `n` of 0 and 3 (test). So a negative or unknown step blocks the whole slice. |
| 6 | "`x[:len(x)]` is not `x[:]` for every type." | **holds** | Left alone (tests). It is `partial_eval`'s ground if anyone's. |
| 7 | "The model must be able to quote the text back" (survey section 5, top). | **unverified, and the arithmetic is against the layer** | Section 5. |
| 8 | "File-read results are line-number-prefixed" (survey section 5). | **holds in this session** | Section 5: the layer is inert where code mostly arrives unless it strips and restores the prefix. |
| 9 | "Never touch numpy or pandas indexing you cannot tell from a list." | **kept, and it costs 0 sites here** | Tuple subscripts, `.loc`-style bases and array-library files are excluded and counted: 0 qualifying sites fell to them in the repo or the standard library. |
| 10 | "Count real slices" in this repo's history. | **done** | Section 3. |
| 11 | Overlaps with `paren_reduce`, `type_strip`, `partial_eval`, `array_trunc`. | **no shared code, no conflict** | Section 6. |

## 3. Measurements

Tokenizers: OpenAI's `cl100k_base` and `o200k_base`, read from the vocabulary files VS Code's Copilot extension ships
(`.../extensions/copilot/dist/*.tiktoken`, a packed layout) and counted by this lane's own pure-Python byte-pair merge.
They are **proxies: Claude's tokenizer is not public and its figures are unverified.** Instrument checks, observed: both
tables give `hello world` 2 tokens and `tiktoken is great!` 6; `hello` and ` world` have ranks 15339 and 1917 in
`cl100k` (24912 and 2375 in `o200k`), the values I know from the published tables. The files hold 100,239 and 199,991
tokens and the parse consumes each file exactly (one token in each is 128 bytes of spaces); the published tables have, to
my recollection (unverified), 100,256 and 199,998, and why the counts differ was not established. The `cl100k` ranks I
could check equal their index in the file (` the` 279, ` and` 323, ` of` 315, `,` 11, `.` 13, `def` 755). `\p{L}` and `\p{N}` in the split patterns are approximated with
`\w` classes (ASCII-exact for code). The layer's own size gate, `layer_kit.est_tokens` (3.5 chars per token), is reported
beside them.

### 3.1 One slice, by form (token difference, old minus new)

| old | new | est gate | cl100k bare | cl100k in `    out = ...` | o200k (both) |
|---|---|---|---|---|---|
| `x[0:n]` | `x[:n]` | 0 | 1 | 1 | 1 |
| `x[0:]` | `x[:]` | 0 | 2 | 2 | 2 |
| `x[a:None]` | `x[a:]` | 1 | 2 | 2 | 2 |
| `x[None:n]` | `x[:n]` | 1 | 1 | 1 | 1 |
| `x[a:b:1]` | `x[a:b]` | 1 | 2 | 2 | 2 |
| `x[::1]` | `x[:]` | 0 | 3 | 3 | 3 |
| `x[a:b:None]` | `x[a:b]` | 2 | 2 | 2 | 2 |
| `x[0:n:2]` | `x[:n:2]` | 0 | 1 | 1 | 1 |
| `x[a:b:]` | `x[a:b]` | 1 | 0 | 0 | 0 |
| `x[::]` | `x[:]` | 0 | 2 | 2 | 2 |
| `x[0:n:1]` | `x[:n]` | 1 | 3 | 3 | 3 |

The form that occurs, a leading `0`, saves 1 token (`x[0:n]`) or 2 (`x[0:]`). The layer's own gate, `est_tokens(old) -
est_tokens(new)`, is a lottery on string length (it gives 0 for `x[0:n]`, where one character is removed). Over the 45 standard-library lines the real
saving is 1 token on 7 lines and 2 tokens on 38 (mean 1.84); on the 2 repo lines it is 1 and 2.

### 3.2 The corpora (no transcript was read; code only)

| | repo tip `b993fff` | `origin/dev` history | all refs of the main clone | Python 3.11.0 stdlib |
|---|---|---|---|---|
| `.py` files (versions for history) | 121 | 329 | 887 | 674 (tests, `idlelib` skipped) |
| characters | 2,209,818 | 10,588,647 | 20,085,433 | 11,302,879 |
| cl100k / o200k tokens | 575,764 / 578,006 | 2,670,636 / 2,680,880 | 5,166,263 / 5,187,291 | 2,804,805 / 2,834,465 |
| slices (multi-line) | 167 (0) | 1,098 (0) | 2,810 (1) | 2,150 (3) |
| qualifying, strict / loose | 0 / 2 | 0 / 2 (distinct) | 0 / 3 | 0 / 45 |
| forms | `lower_zero` 2 | `lower_zero` 2 | `lower_zero` 3 | `lower_zero` 45 |
| excluded though qualifying | 0 | 0 | 0 | 0 |
| blocked by a negative or unknown step | 0 | 0 | 0 | 0 |
| characters removed; est gate sum | 2; 1 | 2; 1 | 3; 2 | 45; 19 |
| tokens saved, cl100k (o200k) | 3 (3) | 3 (3) | 4 (4) | 83 (82) |
| share of the corpus | 0.00052% | n/a | n/a | 0.00296% |

The history row counts each persistent site once (identity: path, line text, forms): both repo sites sit in exactly one
file version. The all-refs column walks every ref of the main clone (unmerged lane branches included; not pinned to a sha) with this
lane's own files left out (`--exclude slice_simplify`). A first run included them: this lane's test file has `r[0:3]` lines
(the recording `__getitem__` test) and mentions numpy in a fixture string, so the array-library guard counted 4 of its own
sites as "excluded". The third site there, `cli/assets/gateway/tests/test_early_exit.py:389` (`sink.events[0::2]`), is on a
sibling lane's branch. The largest file holds no site and does not dominate: `test_reporting.py` is 6.6% of the repo
characters (removing it moves the share to 0.00056%), `pydoc_data/topics.py` is 6.7% of the standard library (removing it
moves it to 0.00314%, with the same 45 sites). The step guard is conservative (it also blocks a lone `None` bound); the
"blocked" row says that costs 0 sites here.

### 3.3 The two repo sites, read by file and line

- `scripts/learning_report.py:280`: `halves = [sample[0::2], sample[1::2]]`. Written as a pair so the two halves read
  alike; dropping the `0` removes the symmetry the author chose. Loose (`sample`).
- `cli/assets/gateway/tests/test_template_select_ledger.py:39`: `kw["detail"]["served"][0][0:3] == [...]`. Loose.

### 3.4 An independent instrument agrees (and has a working positive control)

`grep -rEn` over the same standard-library files: `\[ *0 *:` finds 51 lines; the analyzer finds 45 sites, **0 sites that grep
missed**, and the 6 grep-only lines are docstrings and comments (`difflib.py` 103, 514, 515, `random.py` 460,
`re/_compiler.py` 410, 412). The patterns for the other forms find nothing real: `[None:` 0 lines; step `1` (`:x:1]`) 0;
an empty step colon (`:x:]`) 0; `:None]` 4 lines, all docstring text `[default: None]` in `ftplib.py`. Two instruments failed on the way and were caught by controls: a first run returned 0 for every pattern, the control
`[0:` included, because zsh does not split an unquoted `$G`; and the step-`1` and empty-colon patterns then errored in
`ugrep` (`[^][:]` reads as a character-class opener) with stderr discarded, so their 0 was an error, not a count. Those
two were rerun as `grep -P` patterns with the exit status and stderr kept: a fixture line matches each (2 and 2), and the
standard library gives exit 1 (no match), 0 stderr bytes, 0 lines.

### 3.5 The 30-token floor under both readings

Literal (a slice expression under 30 est tokens is skipped): keeps **0 of 47** sites, so the layer could never fire.
As a block floor (the enclosing parsed block, a file here): keeps **47 of 47**. So the floor is not what makes the ceiling
small: with it at 0 the counts are the same 2 and 45.

### 3.6 What these numbers do not say

They are this repo's code (mostly written with Claude) and the standard library (human-written, mature). Third-party
packages (`site-packages`) were not scanned. They say nothing about the share of Python in real requests, because the
event store keeps no content and no transcript was read; nothing about Claude's tokenizer; nothing about dollars (a removed
token is priced as a cache read, a cache write or fresh input depending on where it sits, and none of that was measured).

## 4. The 30-token guardrail: the decision

**The floor applies to the enclosing parsed block** (a fenced code block, or a whole text block that parses), measured
with `layer_kit.est_tokens`, at the spec's 30. Reasons: (a) read literally it skips every slice and the layer can never
fire (3.5); (b) the sibling specs state their floors on blocks (`paren_reduce` "blocks under 60 tokens", `type_strip` 200,
`partial_eval` 500) and only this one says "expressions", most likely a slip for the same thing; (c) a block floor does
something useful here: a fragment under 30 tokens is a quoted snippet, where a model is most likely to copy the exact text
back. It does not change the ceiling. `shadow_measure` applies it and counts what falls under it as `below_floor`. The owner
may overrule.

## 5. Quote-back, and where code actually arrives

The hazard (survey section 5): the model copies `old_string` for an edit from the text it was shown. If the proxy showed
`x[:n]` for a file that holds `x[0:n]`, the exact-match edit fails and the retry costs more than the saving.

- **Observed in this session:** the file-read tool returns `     1<TAB>code` (its output earlier in this transcript), while
  `git show` in a shell returns raw text. `ast.parse` of the numbered form raises `SyntaxError`, so `analyze_source` returns
  `None`: the layer is **inert on a read result unless it strips and restores the prefix**, and the survey already keeps
  `tool_result` out of v1. That leaves code a user pastes and code in `system`. `shadow_measure` counts what the numbered
  view would add (`numbered_blocks`, `numbered_sites`) so the owner can see what widening the scope would reach. The formats
  of other harnesses are unverified.
- **The quote-back rate is unverified**: no transcript was read and the event store keeps no tool input. `shadow_measure`
  counts `exposed_lines`: lines the rewrite would change that a later assistant `tool_use` input repeats verbatim. Run in
  shadow, that is the number to read before anyone builds the layer.
- **Arithmetic** (the 1 to 3 tokens is observed, the rest is inferred): a rewritten line saves 1 to 3 tokens (section 3.1).
  A failed exact-match edit costs a round trip and usually a re-read of the file; call it 1,000 tokens (an assumption,
  not a measurement). The rewrite then pays only if fewer than about 2 rewritten lines in 1,000 are ever quoted back. For
  code a user pastes in order to have it edited, that is probably the wrong side of the line.

## 6. Boundaries with the sibling layers (read-only; nothing of theirs was edited)

- **`paren_reduce`** (array-truncation set, section 6, "blocks under 60 tokens"): no code on `origin/dev`. `git grep -n -F`
  of `paren_reduce`, `partial_eval` and `type_strip` over `cli/assets`, `scripts` and `cli/src` at `origin/dev` `c106774` (re-run after the merge; `c68a39f` before it) printed
  nothing, while the control `hoist` matched 6 files in `cli/assets/gateway/app`. The `paren_reduce` doc that has landed since
  (`docs/infra-savings/2026-12-21-array-trunc-set-paren-reduce.md`) never mentions slices (control: 10 lines mention
  parentheses). The worktree branch `claude/layer-paren-reduce-a90a55` had no diff against `origin/dev` when first read. Parentheses are theirs: `x[(0):n]` is
  left alone here (a test). If both ever run, each re-parses its own input, so order only decides whether `x[(0):n]` becomes
  `x[:n]` in one pass or two.
- **`partial_eval`** (layers-c, section 1): its pushed branch `origin/wt/layer-partial-eval` is not on `dev`. `git grep -i
  -E 'slice|subscript'` over its module and doc printed nothing; the control `ast\.` matched 36 lines of the module. A
  folded or computed bound (`0+0`, `len(x)-len(x)`) is its ground; left alone here (a test).
- **`type_strip`** (code-text set, section 1): `origin/wt/type-strip`, same grep, nothing (control: 30 lines). It shares
  only the span method, which each lane copies in about 30 lines and none imports.
- **`array_trunc`**: truncates literal arrays with an ellipsis; no shared syntax. A slice of a literal (`[1, 2, 3][0:2]`)
  is `strict` here.
- If anyone builds this later, the survey's stage order stands: `slice_simplify` first among the body stages.

## 7. Verification

What each run is, and is not. Both heavy-run runs have finished; nothing is pending.

| Check | Result | What it is |
|---|---|---|
| Every test function called once in-process (real `pytest` imported for its marks and `MonkeyPatch`, no pytest session) | 74 cases ok, 0 failed, 0 skipped (the local-vocabulary test ran) | by hand, on this Mac, Python 3.11.0. **Not a pytest result.** |
| Mutation check, `--by-hand` runner | control 74 ran; **21 mutants, 21 killed by their own named test**, 0 survived | `scripts/slice_simplify_mutants.py --by-hand`. **Not a pytest result.** |
| pytest on the test file | **74 passed in 1.03s**, exit 0, no skips | heavy-run `--local` at 02:36 on this Mac, Python 3.11.0, at `8c2f611` with a clean tree: the proof of record |
| Mutation check under pytest | control 74 passed; **21 mutants, 21 killed by their own named test**, 0 survived, exit 0 | heavy-run `--local` at 02:42, `scripts/slice_simplify_mutants.py` at `7c44ac8` (the three files unchanged since 02:25): the proof of record |
| Repo scan on Python 3.9.6 and 3.11.0 | the same 2 sites both times | `--tip` under `/usr/bin/python3` and `python3` |
| PR CI at `93d62a4` and `7c44ac8` | red, **identical to `dev`** (the same CLI test; at `7c44ac8` also 17 gateway ids, A/B below) | read from the run logs, not polled |
| A/B of those 17 ids | **identical by name** on a clean `origin/dev`, on this branch, and on this branch with this lane's file | heavy-run `--local`, 02:57, see below |
| PR CI at `929038d` (the merged head) | Windows green; Linux `17 failed, 4414 passed`: the same 17 ids, none in `test_features_api.py` or this lane's file | read from the run logs by id name, see "After the merge" |

**PR CI** (read from the run logs). At `93d62a4`, and on the push runs at `7c44ac8`, both jobs fail on one test, `no script
spawns a LITERAL interpreter name`: Linux `# tests 853 # pass 852` (`not ok 462`), Windows launcher-contract tests `# tests 11
# pass 7 # fail 1` (`not ok 2`); `dev` at `8bed6268` shows the same name and counts. That test reads `cli/scripts/*.js` and
this PR touches none. In those runs the `Gateway pytest suite` step is `skipped` behind it. The pull_request run at
`7c44ac8` (a merge with a newer `dev`) got past it and its Windows job passed; its Linux job ran `python3 -m pytest
cli/assets/gateway/tests -q` and ended `17 failed, 3062 passed, 1 skipped, 2 xfailed`. All 17 are in
`test_max_tokens_adapt.py` (16 of `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination[...]` and
`test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`), none in this lane's file. That
directory run includes this lane's test file, but `-q` prints no per-file names, so its collection there is inferred, not
read.

**A/B of the 17** (heavy-run `--local`, 02:57, `CHEAPER_FEATURES_FILE` pointed at an absent path in every arm):
`test_max_tokens_adapt.py` on a clean detached `origin/dev` `858a91a` (no lane file): 17 failed, 418 passed; on this branch:
17 failed, 418 passed; on this branch together with this lane's test file in one session: 17 failed, 492 passed (74 more, all
this lane's, all passing). The 17 ids are identical by name in all three arms, none outside `test_max_tokens_adapt.py`, so
they pre-date this PR and it does not change them (another lane's note records the same 17 for `dev`; this A/B is my own
control). The local-vocabulary test skips wherever VS Code is absent, so CI would not check a BPE count even where the
file is collected.

**After the merge.** The owner merged PR #80 as `4ed0f06` (2026-12-21 11:10:59Z, head `929038d`); it added four new files and
changed none. Before that I merged `origin/dev` `2c957e5` into the branch (clean; 119 files from `dev`, none of mine touched),
which brought in `3e99040` (the CLI launcher-test fix) and `e1ab48e` (the editable-features pin). CI at `929038d`, read from
the run logs by failing id name (Linux runs `50786035985`, pull_request, and `50786033300`, push): both end `17 failed, 4414
passed, 1 skipped, 2 xfailed`; all 17 are in `test_max_tokens_adapt.py`, none in `test_features_api.py` or in this lane's file;
the id set is identical between the two runs and identical by name to the 17 read at `7c44ac8`. The CLI step now passes (the
pytest step ran), and both Windows runs passed. At `33f239c`, before `e1ab48e` was merged in, the Linux pull_request run
(`50783190187`) had 18: the same 17 plus `test_features_api.py::test_the_listing_shape_and_defaults`, whose assertion names
`tool_subset`; it is absent at `929038d`.

**The merged-head control that was not run.** I queued a second local A/B at the merged head (the two files that carried red
ids, on a clean `origin/dev` `c106774`, on the lane head, with this lane's file, and this lane's file alone). The local line was
at memory pressure 2 with 17 runs ahead, so I cancelled it before it started (my two processes only). It would have repeated the
pre-merge A/B: this PR changes no existing file, and that A/B (`858a91a`) already showed the same 17 ids on a clean
`origin/dev`. **A clean-`dev` control at the merged content was therefore not obtained**; `dev`'s own push CI before `4ed0f06`
was still queued on GitHub when I wrote this. To get it, read the 17 ids of a completed `dev` push run at `af7a969` or earlier
and compare them by name with the 17 above.

**Found while building** (each fixed before the run that would have counted it): a test of mine asserted a negative step
differs at `n = 10`, where both selections are empty; the first merge-order fixture counted 2 tokens under either order, so
the "highest rank first" mutant would have survived (the advisor caught it; the new ranks give 2 against 3); a grep
cross-check printed 0 for every pattern because of an unsplit zsh variable, and two of its patterns then errored in `ugrep`
with stderr discarded (section 3.4); and a first all-refs scan counted this lane's own test file (section 3.2).

**Mutants (21), one line broken each:** the step guard; the tuple, `.loc`-indexer, f-string and array-library guards; the
UTF-8 byte-column read; line splitting as text instead of as the parser does; `1` taken for a default; the lambda guard; the
verification flag fixed to true; the multi-line guard; the empty step colon, `None` lower bound and `None` upper bound
no longer dropped; `ListComp` no longer strict; the est-gate sum; the merge taking the highest rank; any text taken for
line-numbered; the 30-token floor; the exposure count; the history dedupe by version.

## 8. Not verified

- Claude's tokenizer (the counts are `cl100k` and `o200k` proxies from a local vocabulary file, my own merge code; the
  Anthropic token-count endpoint needs a key, and none was looked for or used).
- The share of Python in real requests, the quote-back rate, and dollars. No transcript was read; the event store has no
  content.
- Code outside this repo and the standard library (`site-packages` and other human-written code were not scanned), and any
  language but Python (a JavaScript `slice(0, n)` is a call, not a slice expression).
- The all-refs history column is not pinned to a sha (the clone's refs move).
- The vocabulary files lack a few rare tokens (section 3), and the other harnesses' read formats (section 5).

## 9. Recommendation and open decisions

- **Leave the layer off.** Do not add `slice_simplify` to `layer_kit.LAYERS` or a `features.py` row: the switch would control
  nothing, and a bare `LAYERS` append turns pinned tests red (`test_layer_kit.py:30-31`, `test_features.py:53`,
  `test_layers_endpoint.py:61`, as the sibling rows report; not run by this lane, which appends nothing).
- If the owner wants more evidence before closing it: run `shadow_measure` offline over request bodies they already hold.
  It is a pure function of one body that returns integers only (`blocks`, `sites`, `chars_removed`, `below_floor`,
  `exposed_lines`, `numbered_blocks`, `numbered_sites`), so nothing in the gateway changes. Reconsider only if in-scope
  `sites` come out far above the 2 per 121 files seen here **and** `exposed_lines` is near zero.
- No decision is requested from the owner by this lane.

## 10. Lock-step phases

Step zero (this doc) stands for the issue, backlog and plan phases; the script and tests are the implementation; the advisor
read the transcript before the build and its points were adopted (positive controls for every zero, a strict and a loose
count, the history dedupe, the floor decision, labelled tokenizers, the boundary greps, an evaluation-based equivalence
test, a mutant for the step guard); `qa-runner` is the heavy-run results in section 7. `reviewer`, `reviewer-qa`,
`uat-releaser`, `auditor` and `sprint-reporter` as separate phases, the two AI plan sub-agents and the account and
community teams: **N/A, not done**: a read-only measurement and its doc, no product code or surface. The board's
Process-deviation table carries the same row.
