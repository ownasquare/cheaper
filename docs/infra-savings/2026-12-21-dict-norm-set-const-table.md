# `const_table` (dict-norm set, layer 2): boundary, premises and measured ceiling

Step zero for spec section 2 (`2026-12-21-dict-norm-set-spec.md`), run against the survey
(`2026-12-21-dict-norm-set-survey.md`, sections 1, 1b, 3, 4 and 5). Measured on `origin/dev`
`62af9e4c295c7bd9f2f7a8146df74093d914e281` (229 code and data files). **observed** = I ran it or read it in git this
session; **inferred** = reasoned, not checked; **unverified** = nothing here can check it. No session transcript or
harness history was read: the population is this repository's own sources.

## 1. Verdict

**No layer. This lane ends at a boundary doc plus a reproducible ceiling script with known-answer tests.**

1. **"Sent once" has no place to be sent** (observed, section 3). `system` and `tools` sit at the front of the cached
   prefix, no provider takes a block by reference, and the model cannot ask a proxy for the "full constant in the local
   cache". The only wire-honest form is a definition written where the model reads it, in the same request, at the first
   use. That is `substring_hoist`'s design, so `const_table` is not a mechanism of its own: it is the same mechanism
   with a different unit.
2. **A constant must be at least 6 tokens (about 23 characters) to net even one token at four copies** (by hand,
   section 5), and the one-time legend needs the sum over all constants to pass 60. A number never pays: 6 tokens is
   about 20 digits.
3. **The slice no earlier spec covers is a literal inside a line that repeats across blocks** (section 4). Its measured
   ceiling is **0.04% to 0.08% of the window's tokens** under the sibling's cost constants, and **0 in every random window of
   5 to 50 files**; 0.09% to 0.15% at the optimistic 3.5 characters per token; **about 0.32% at most** under deliberately
   generous costs (section 6). All of it is in code files, the zone that must not be rewritten.
4. **The zone a rewrite may touch, the user's own text, is not measured** (section 6, reading). Code reaches the gateway
   as `tool_result`.
5. Nothing was registered: no `layer_kit.LAYERS` name, no `features.py` row (a switch for a layer nothing calls is
   refused there), no `apply_more` stage, no `app.py` patch. So there is no cover note or patch to deliver, and no
   `const_table.py`.

## 2. What I read

Spec sections 0, 2, 7, 8 and the survey in full. The net-new, layers-c (sections 3 to 7), dead-branch (sections 3 to 6),
import-prune (section 1) and step-one surveys. The intern spec (sections 1 to 8) and survey, the fragment-set spec
(sections 2 and 5) and survey, the AST-diff spec section 5 and survey. The twin sections: list-expand 2 (type-annotation
caching) and 4 (URL shortening), dict-expand 2 (assertion extraction), dict-update 2 (format specifiers), setnorm 2
(exception handlers), multiline 2 (error templating); array-trunc 2 (`sig_cache`) by **heading only**. Code:
`layer_kit.py` (all), `cache_prefix.py` lines 1 to 45, `hoist.py` lines 1 to 31, `app.py` lines 1069 to 1087,
`metrics.py` line 744 by signature. Siblings, read only, never copied: `claude/layer-substring-hoist-850bc5` (its
step-zero doc and the header and units of its library) and the `string_intern` boundary doc on `wt/intern-string-intern`
(PR #31). **Not read:** provider documentation (every wire claim rests on `cache_prefix.py` and the sibling docs); the
bodies of `sig_cache`, `boilerplate_extract` and `entity_coref` (no code exists for them).

## 3. The spec's premises (spec section 2)

| Spec claim | Result | Evidence |
|---|---|---|
| "A session-level table that is sent once." | **No place.** The table is request text. At the front it moves the cached prefix whenever it changes; at the end it is uncached input every turn. | `cache_prefix.py` lines 6 to 11: no provider accepts a block by reference, caching is a byte-identical prefix, "Nothing here shrinks a request". `hoist.py` only places a breakpoint. |
| "Later occurrences are replaced with short table references." | Only if the reference names something the model reads **in the same request**: the first use defines it inline (`§n=text§`), later uses point (`§n§`), a one-line legend explains it once. Block `i` must depend on blocks `0..i` only, or a resent history changes bytes and the prefix. | `substring_hoist` step-zero doc, 4a, and its module docstring (unmerged branch, read only). |
| "The full constants remain in the local cache." | **No wire path.** The gateway is a proxy; `json.dumps(up_body)` is the last step before the forward and nothing answers a request for an original. A local copy is a measurement aid, never a recovery path. | `app.py:1075`, `:1084`, `:1087`. |
| (survey) "Never rewrite anything that can become a `tool_use` input." | A quoted string, a URL and a path are exactly what a model copies into `old_string`, a file path or a URL argument. A pointer copied into one writes a broken value, and a changed view breaks a later exact-match edit. So only user `text` is rewritable. | dead-branch survey section 5 (`entity_coref`); `substring_hoist` step zero 4b. |
| "Only after a constant has appeared at least four times." | Fine, but in a prefix-stable design it means copies 1 to 3 stay full and only copies after the 4th shrink, which saves **less** than the figures below. My count defines at the first copy, so it is an **upper bound** on the spec's own rule. | inferred: with `n` copies, promotion at the 4th saves `(n-4)(t-4)-5` against `(n-1)(t-4)-5` here. |
| "All extractions are logged with tokens saved." | Possible: `Metrics.record_layer_event` takes tokens, a `token_class` and a `basis` and values dollars itself. Tokens removed from a warm prefix are cache-read tokens (98.2% of input tokens, 76.3% of input spend, step-one doc), so a token figure overstates dollars. | `metrics.py:744`; step-one doc section 3.2. |
| Spec section 8: p95 under 200 ms. | Not applicable: no code runs on the request path. The script is offline (about 14 s for 229 files, most of it `git show` calls). | observed, one run. |

## 4. What a "constant" is, and who already takes what

**Constant** = a verbatim atom: a quoted string literal, a URL or a path token, written the same way in several places.
Several specs ask for the same "repeated text becomes a pointer" mechanism with a different unit:

| Spec (section) | Unit | State at `62af9e4` (observed) |
|---|---|---|
| `substring_hoist` (AST set 5) | a whole **paragraph** (160+ chars), a whole **line** (48+), a **directory prefix** of a path token (32+) | library on an unmerged branch, `claude/layer-substring-hoist-850bc5` tip `7ea4c8e`, unwired; its `LAYERS` name and `Feature` row are registered on that branch. Its doc recommends that the other pointer proposals import its planner. |
| `string_intern` (intern 1) | an identical literal inside **one block**, 16+ chars | boundary doc, PR #31 (`wt/intern-string-intern`): at most 0.084% of block tokens under the same constants, 0 for snippet-sized blocks |
| `boilerplate_extract` (fragment 5), `fragment_cache` (fragment 2) | a multi-line block repeated, 80+ or 40+ tokens | docs only; `wt/fragment-cache` holds a doc, a script and tests and no module (PR #31's doc calls it a no-go; I listed the files and did not read that doc) |
| `url_short` (list-expand 4) | a URL of 40+ chars | worktree `layer-url-short-b4be7f`, 0 commits ahead. This is my `url` kind. |
| `error_template` (multiline 2) | a static message template, variable fields kept | worktree `error-template-9db4c5`, 0 commits ahead |
| `fmt_spec` (dict-update 2) | a format specifier seen more than three times | its spec text is this layer's, word for word, with "specifier" for "constant"; docs only |
| `assert_extract` (dict-expand 2), `except_extract` (setnorm 2) | a whole assertion or handler pattern | docs only |
| `type_cache` (list-expand 2), `sig_cache` (array-trunc 2) | a type annotation, a function signature | docs only (`sig_cache` read by heading only) |

By commit time the AST set (22:15) and the intern set (22:29:01) are earlier than this one (22:29:41), so the
earlier-spec rule gives the mechanism to `substring_hoist` and the same-block literal to `string_intern`. **What is left
for a constant:** a literal that sits **inside a line** (so not a hoist line or paragraph unit), is **not a path** (the
hoist's directory-prefix unit takes those), and repeats **across blocks** (a repeat inside one block is `string_intern`'s,
which leaves one copy per block). Call that the **residual**. The script measures it apart from the total so the owner can
see both.

## 5. Break-even, by hand

For a literal of `t` tokens seen `n` times, with the sibling's fixed charges (pointer 4, definition wrapper 5, legend 60
once per request): `saving = (n-1)(t-4) - 5`, and the request pays the legend once. Tokens are `ceil(chars / 4.5)`, a high
ratio, so fewer tokens are credited as saved. Each row is a known-answer test.

| Literal | Fewest copies that net one token | Characters at 4.5 chars per token |
|---|---|---|
| 4 tokens or fewer | never (the pointer is as long as the text) | up to 18 |
| 5 tokens | 7 | 19 to 22 |
| 6 tokens | 4 | 23 to 27 |
| 7 tokens | 3 | 28 to 31 |
| 10 tokens or more | 2 | 41 or more |

At 3.5 chars per token (`layer_kit.est_tokens`, deliberately high) the 6-token floor falls to 18 characters. The legend
is a second gate: in the test fixture ten 60-character literals at four copies each gross 250 and net 190 after it.

## 6. Measured ceiling (observed)

Instrument: `scripts/const_table_ceiling.py` (stdlib, read-only, counts only unless `--show-top`). Population: the 229
`.py`, `.js`, `.json` and `.html` files at the pinned SHA, each file once. Three views: `total_all` (every kind; the kinds
overlap, so a quoted URL is credited twice, an **upper bound**), `total_str` (quoted literals only; spans cannot nest) and
**`residual`** (section 4). **Control:** the known-answer tests build a fixture by hand (a 60-character literal at four
copies saves `3 x (14-4) - 5 = 25` tokens; ten of them net 190 after the legend) and the script returns exactly that;
the mutation check in section 9 turns named tests red.

Share of window tokens, net of the legend, default charges (pointer 4, definition 5, legend 60, four copies or more):

| Window | tokens at 4.5 | `total_all` | `total_str` | **`residual`** |
|---|---|---|---|---|
| each file alone (229 windows) | 1,105,183 | 0.030% (4 files gain) | 0.030% | **0** by construction |
| 107 files under `cli/assets/gateway/` | 527,235 | 0.334% | 0.312% | **0.076%** |
| all 229 files | 1,105,183 | 0.267% | 0.236% | **0.040%** |
| random 5, 10, 25, 50 files, 150 draws each, seed 0 | n/a | `total_str` median 0 to 0.083%, max 1.23% | | **0 in all 600 draws** |

At 3.5 chars per token (the optimistic ratio): residual 0.150% (gateway) and 0.093% (all files); `total_str` 0.72% and 0.56%.
Under **generous** charges (pointer 3, definition 3, legend 20, 3.5 chars per token), the most favourable run: residual
0.324% (gateway), 0.236% (all files), median 0.029% and max 0.070% at 50 random files; `total_all` 1.651% (gateway), the
highest whole-window figure. The highest single draw anywhere is 4.45% (`total_all`, generous charges, 5 files): a tiny
window where one fixture dominates, which is why the table reports medians and the 107 and 229 file windows beside it.

**Reading.**

* The windows are bigger than a real request: the 107-file window is 527,000 tokens and 50 random files are about 240,000
  (inferred from the mean file). The random draws are the closer proxy, and the residual is **0 there** under the
  sibling's constants.
* The repeats that exist are this repository's own corpora, not typical code. Top groups (counts, observed):
  `"Is this endpoint vulnerable to SQL injection?"` 13 copies, a fixture UUID 35 copies in one golden-events fixture,
  `/v1/chat/completions` 60 copies. At 3.5 chars per token the winners are model and field names such as
  `"claude-opus-5"` (15 characters): they win only because `ceil(15 / 3.5) = 5` tokens exceeds a 4-token pointer by one,
  an artifact of the estimator; at 4.5 they never pay. In the residual the top groups at 4.5 are test prompts that sit
  in four to six files (`"Turn these bullet points into a short paragraph."`). **Inferred:** ordinary code repeats fewer
  of them, so this overstates the ceiling, which is the direction that does not weaken the verdict. The `string_intern`
  lane read its corpus the same way.
* **Zone.** Every window above is code and data files, which reach the gateway as `tool_result` text: the zone the model
  copies into its next `old_string` or path. The figures are the ceiling of the zone that **must not** be rewritten. The
  zone a rewrite may touch, the user's own text, is **not measured here**, and `.md` files are not a proxy for it. By
  the survey's rule 1 that permitted zone is where the layer would have to earn its keep.

## 7. Decisions, and what would change the verdict

* **No `const_table.py`.** The mechanism is `substring_hoist`'s and a literal is a unit of it, not a layer.
* **Owner decision, already open on the board (the intern dispatcher row): which set owns the single pointer
  mechanism.** This lane adds one data point: the residual literal slice is the only unit class not covered by the hoist's
  paragraph, line and path-prefix units or by `string_intern`'s same-block rule, and its measured ceiling is at or under
  0.08% of tokens, in the quoted zone, under the sibling's constants.
* **If a literal unit is ever wanted,** it is a candidate source inside the hoist's planner, not a sixth pointer scheme:
  a quoted literal or URL of at least 23 characters (6 tokens at 4.5), seen in four or more blocks, never a path, never a
  whole line, never credential-shaped, user `text` only.
* **What would change the verdict:** live shadow counters on user text (the hoist's own, with a literal class added)
  showing a net above about 1% of request tokens under the default charges; or an offline tokenizer count that puts a
  15-character literal above its pointer cost. Neither exists.

## 8. Unverified

Real traffic: how often user text carries repeated literals (no request body is stored and no transcript was read). Token
counts: every figure is characters over a ratio, and there is no tokenizer in the tree. The sibling constants (pointer 4,
definition 5, legend 60) are read from an unmerged branch and repeated by value; if they change, `PTR`, `DEFN` and
`LEGEND` in the script follow. Whether a model resolves a pointer correctly. The JavaScript scan does not parse regex
literals, so a regex holding a quote can mislead it. A line that repeats whole is excluded from the residual but counted
in `total_all` and `total_str`, so those two include some of the hoist's own line units. Whether the promoted-at-fourth
rule (section 3) changes the order of magnitude was not computed: it can only lower every figure here.

## 9. Tests and mutation check

**Run of record** (observed): `heavy-run --local` (remote hosts have no pytest), 01:57:47 to 01:59:56, explicit path
`cli/assets/gateway/tests/test_const_table_ceiling.py`, an unmutated copy of the script: **12 passed**. The 12 tests pin the
by-hand numbers of section 5 and 6, the residual's three exclusions (same block, whole line, path), the url/str overlap, the
fallback for a half-read Python file, the `--ref` plumbing on a throwaway git repo, counts-only output, and seed
reproducibility. Nothing imports the script or the test (`grep` over `.py`, `.js`, `.md`, `.json` and `.yml` finds only
these two files and this doc; control: `layer_kit` matches 29 files), so the blast radius is these files; the whole gateway
suite was not run and nothing here can change its result.

**Mutation check** (observed, same run): each break was applied to a copy of the script with its anchor asserted to occur
once, then run against the same test file.

| Mutant | Tests that turned red |
|---|---|
| M1 gain counts `n`, not `n-1` | 9, including `test_a_literal_seen_four_times_nets_25...` and `test_break_even_...` |
| M2 the legend is never charged | 4, including `test_the_legend_is_charged_once_and_only_when_the_sum_covers_it` |
| M3 the residual counts occurrences, not blocks | only `test_repeats_inside_one_block_are_the_interns_slice_not_the_residual` |
| M4 the whole-line exclusion removed | only `test_a_literal_that_fills_its_line_is_the_hoists_slice` |
| M5 the path exclusion removed | only `test_a_path_is_counted_in_the_total_and_left_out_of_the_residual` |
| M6 tokens floored, not rounded up | 9, including `test_break_even_and_the_shortest_literal_that_can_pay` |
| M7 the url/str dedupe removed | only `test_a_quoted_url_is_credited_twice_in_the_upper_bound_and_once_elsewhere` |
| M8 the repeat threshold off by one | 3 (the four-times, legend and one-copy-per-block tests) |
| M9 the tokenizer error not caught | only `test_a_half_read_python_file_falls_back_to_the_regexes` |
| M10 the window sampling unseeded | only `test_a_seed_reproduces_the_random_windows_and_a_new_seed_can_change_them` |
| M11 `report` binds `sys.stdout` at import | 3 (the CLI known-answer test, the counts-only test and the seed test) |

**What went wrong on the way, so the next reader can trust the green.** The first run of the unmutated script was **3 failed,
9 passed**, not green. Three separate causes, each found by reading the failure and each fixed: (1) a defect in the script,
`report(..., out=sys.stdout)` bound stdout at import so no captured output ever reached a test; M11 is that defect kept as
a mutant so it cannot return. (2) a wrong assertion in my test: `--show-top 2` prints the two highest by text, and `k00-`
is not among them. (3) the seed test's own control ("the windows really do vary") failed because its fixture had only two
distinct window shares, so every seed gave the same lines: a weak fixture, which the control caught; the fixture now
differs in size and literals. The measurement block of the three runs is byte-identical (checked by `diff`), so none of
the fixes touched a reported number. **Not run:** the Playwright, Cypress and node suites (no node code was touched), and
CI, which is read back after the PR opens.

## 10. Reproduce

```bash
python3 scripts/const_table_ceiling.py --repo <GIT-CHECKOUT> --ref 62af9e4c295c7bd9f2f7a8146df74093d914e281
python3 scripts/const_table_ceiling.py --repo <GIT-CHECKOUT> --ref 62af9e4c295c7bd9f2f7a8146df74093d914e281 --ptr 3 --defn 3 --legend 20
```

Add `--show-top 6` to print the top literals per window. Tests (Python 3.11 with pytest, through heavy-run `--local`):
`cli/assets/gateway/tests/test_const_table_ceiling.py`.

## 11. Files and process

Added: `scripts/const_table_ceiling.py`, `cli/assets/gateway/tests/test_const_table_ceiling.py`, this doc, and my row on
the alignment board. **Not touched:** `layer_kit.LAYERS`, `features.py`, `more_layers.py`, `app.py`, `router.py`,
`fingerprints_*`, `tagline.js`, `dashboard.html`, `store.py`, `metrics.py`, the main checkout. Nothing needs the
decide-path owner. The lock-step phases that did not run as named phases are in the board's Process-deviation row for
this lane.
