# Format set, layer 4: `incr_collapse` is a boundary doc (measured ceiling: 0 tokens)

Written 2026-12-21 against `origin/dev` `32ce004`+ by the lane that owns layer 4 of `2026-12-21-format-set-spec.md`
(survey: `2026-12-21-format-set-survey.md`, section 3 row 4, section 5). **observed** = I ran it or read it in git in this
lane; **relayed** = a sibling doc says it; **unverified** = not checked. A grep that matched nothing is written "my grep
did not match". No layer code, no `LAYERS` name, no `features.py` row and no `apply_more` stage were written.

## 1. Result

`n += 1; n += 1; n += 1` becomes `n += 3`. **Observed: that run does not occur.** Over six corpora, 0 runs of three or
more, 0 runs of two, and 0 estimated tokens saved (`layer_kit.est_tokens`, the only estimator in the tree):

| Corpus (`scripts/incr_collapse_ceiling.py` flag) | Files | Est. tokens | Runs of 3+ | Runs of 2 | Gapped upper bound |
|---|---|---|---|---|---|
| this repo's tracked `.py` (`--repo`) | 209 | 983,413 | 0 | 0 | 0 |
| every distinct `.py` blob in any ref (`--history`) | 1,151 | 6,826,397 | 0 | 0 | 0 |
| the interpreter's stdlib, tests skipped (`--stdlib`) | 674 | 3,229,782 | 0 | 0 | 2 |
| the stdlib with `Lib/test` (`--stdlib-tests`) | 1,730 | 8,763,039 | 0 | 0 | 10 |
| installed third-party packages (`--site-packages`) | 709 | 2,546,613 | 0 | 0 | 2 |
| this repo's `.js`, `.mjs`, `.html`, a line regex, no parser (`--js`) | 106 | 812,646 | 0 | n/a | n/a |

"Gapped upper bound" counts statement lists in which one name is stepped by an int literal three or more times with
ANYTHING between the statements (reads, calls and branches ignored). It is what a layer could reach if the adjacency rule
were dropped, which it cannot be: a call between two increments may read the counter. Even that bound is 2 in 674 stdlib
files. 3 history blobs and 11 `Lib/test` files did not parse and are counted as unparsed, not as clean.

## 2. Why the zero can be believed (the detector can see a positive)

- **Known-answer tests** (`cli/assets/gateway/tests/test_incr_collapse_ceiling.py`, 20 test functions): each rule has a
  run it must find (`n += 1` three times, semicolon-joined, the `x = x + 1` form, a negative total) and a near miss it
  must not (a second counter, a read between, a non-literal, another operator, a bool, `n = 1 - n`, a pair, a float, an
  attribute or subscript target, a mixed form, a comment inside the run). A groupby counter written independently
  agrees with the run finder on 40 random statement lists.
- **Population control** (observed, stdlib without tests): the classifier sees 323 name `+=`/`-=` int increments, 86
  `x = x + n` forms and 132 attribute increments. A `grep -E` for lines that are only `name += digits` finds 315, and 447
  with dotted names, so the detector sees the increments that exist (447 - 315 = 132 attributes, exact). Of those, 16
  are adjacent to another increment and **0 on the same target**.
- **Independent cross-check** (observed): a line-regex counter over the stdlib with tests found 11 adjacent same-name
  pairs and 0 triples. None is two consecutive statements of one list: in every pair the two lines differ in
  indentation (16 then 12, 20 then 12, and 4 then 2), so the second line is the first statement after a nested block
  ended, which the finder rightly does not join. None sits inside a multi-line string either (checked against the
  `ast` string spans; an earlier draft of this bullet said they did, and that was wrong). They are in
  `test_coroutines.py` (8), `test_asyncgen.py` (2) and `test_tokenize.py` (1). Both instruments say 0 triples.
- **Why it is rare** (inferred): a repeated increment is a loop's job, and a loop writes it once. Three copies need
  copy-paste, and a human who sees three copies writes `n += 3`. Generated code is the likely source; none is in these
  corpora, and the lane brief excluded transcripts, so the model's real `tool_result` traffic is **unmeasured**.

## 3. Economics, if a run existed

One run of `k` statements `n += 1` at indent 4 is `6 + 11 (k - 1)` characters and becomes 6: by `est_tokens` that is
7 tokens at k = 3, then 3 more per extra statement (10, 13, 16 for k = 4, 5, 6; asserted in the tests). Reaching 0.01% of
this repo's 983,413 estimated tokens (98.3) takes 15 triples at 7 tokens each; there are none. The layer would also parse every Python block
to find nothing, a cost I did not measure (unverified) because there is nothing for it to buy.

## 4. The survey's section 5 checks, one verdict each

| Check | Verdict | Evidence |
|---|---|---|
| The spec's premise: a run of increments is sent in full | **fails** | section 1: 0 runs in six corpora |
| `dict_update_collapse`'s run-finder landed, so import it | **does not hold** | `git grep -n -F -e dict_update_collapse -e set_add_collapse -e pop_collapse -e find_runs -e incr_collapse origin/dev -- . ':!docs'` printed nothing; the control `git grep -l -F layer_kit origin/dev -- cli/assets/gateway/app` matched `app.py`, `array_trunc.py`, `cache_prefix.py` and more. So no second finder was written, as the survey asks |
| Another finder on an unmerged branch | **relayed, not imported** | `dup_line.find_runs` on `claude/cp-dup-line-dd0f74` (`e64a4f1`, header read only) collapses byte-identical lines of 10+ trimmed characters: a text finder, not an `AugAssign` one, and unmerged code is not copied. Same shape for byte-identical lines only, and by its own header a line under 10 trimmed characters is never collapsed: `n += 1` three times (6 characters) is left alone there, `count += 1` (10) is not |
| Minimum Python for `end_lineno` | **holds** | CI pins 3.11 (`.github/workflows/ci.yml:50`); `end_lineno` exists from 3.8 |
| Exact spans on the original text, never `ast.unparse` | **holds** | the script slices the original bytes by `end_lineno` and `end_col_offset`; a test puts `é€` before a run to prove byte columns; `grep -n ast.unparse` matches only the docstring line |
| JavaScript `i++` | **shadow only** | no JS parser in the tree; a line regex over 106 tracked files found 0 runs |
| Exact-match edit hazard and wire form | **would block a build even at a non-zero ceiling** (reasoned; the survey relays the premise) | a harness edits by exact match on text the model copied; a file read that shows `n += 3` for three real lines breaks the next edit. The gateway runs no tool loop, so "the original remains in the local cache" has no wire form |
| The collapse is exact only for ints | **a second blocker** (inferred) | a float counter near 2**53, a numpy scalar or an object with a side-effecting `__iadd__` gives another result; the gateway sees text and cannot know the type |

## 5. Decision and how to reopen it

**Boundary doc, no layer.** `incr_collapse` is not registered in `layer_kit.LAYERS`, has no `features.py` row, no
module in `cli/assets/gateway/app/` and no `apply_more` stage; nothing here changes a request. The deliverables are
this doc, `scripts/incr_collapse_ceiling.py` and `cli/assets/gateway/tests/test_incr_collapse_ceiling.py`.

Reopen it only on a corpus that shows runs, for example the model's real `tool_result` Python blocks (this lane was told
to use no transcripts). Re-measure with:

    python3 scripts/incr_collapse_ceiling.py --repo --history --stdlib --stdlib-tests --site-packages --js

and point `file_sources` at the new corpus. If `dict_update_collapse`'s `find_runs` lands first, the increment mapping is
one function over its output, so reopening is cheap and the proof is a number, not a build.
