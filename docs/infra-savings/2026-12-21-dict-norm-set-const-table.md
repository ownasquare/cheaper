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
   section 5), and the one-time legend needs the sum over all constants to pass 60. A bare number rarely pays: 6 tokens
   is about 20 digits at this estimate. That is a characters-over-a-ratio estimate, not a finding: digit runs and ids
   tokenize denser than prose, so section 6 repeats the run at 2.5 characters per token.
3. **The slice no earlier spec covers is a literal inside a line that repeats across blocks** (section 4). Its measured
   ceiling is **0.04% to 0.08% of the window's tokens** under the sibling's cost constants, and **0 in every random window of
   5 to 50 files**; 0.09% to 0.15% at 3.5 characters per token; 0.21% to 0.29% at the token-dense 2.5; and **0.41% to
   0.52% in the worst combination** (2.5 characters per token with pointer 3, definition 3, legend 20; section 6). All of
   it is in code files, the zone that must not be rewritten. A commit-window view that showed 5% to 8% is **re-reads**:
   the same windows fall to at most 0.15% (0.10% at 4.5 characters per token) when only the newest version of each file
   is kept, and that collapse is the proof (section 6).
4. **The zone a rewrite may touch, the user's own text, is not measured** (section 6, reading). Code reaches the gateway
   as `tool_result`.
5. Nothing was registered: no `layer_kit.LAYERS` name, no `features.py` row (a switch for a layer nothing calls is
   refused there), no `apply_more` stage, no `app.py` patch. So there is no cover note or patch to deliver, and no
   `const_table.py`.

## 2. What I read

Spec sections 0, 2, 7, 8 and the survey in full. The net-new survey in full; the layers-c survey (sections 3 to 7), the
dead-branch survey (sections 3 to 6) and the import-prune survey (section 1, first 60 lines); the step-one doc to the end
of its section 3.3 (first 140 lines). The intern spec (sections 1 to 8) and survey, the fragment-set spec (sections 2 and
5) and survey, the AST-diff spec section 5 and survey. The twin sections: list-expand 2 (type-annotation caching) and 4
(URL shortening), dict-expand 2 (assertion extraction), dict-update 2 (format specifiers), setnorm 2 (exception
handlers), multiline 2 (error templating). **Headings only:** array-trunc 2 (`sig_cache`), split-set 2, setnorm 4,
intern 4. Code, **by grep hits and not read in context:** `cache_prefix.py` lines 2, 6, 9 to 11 and 44 to 45, `app.py`
lines 1075, 1084 and 1087, `metrics.py` line 744 (signature). **Read:** `layer_kit.py` (all) and `hoist.py` lines 1 to
31. Siblings, read only, never copied: `claude/layer-substring-hoist-850bc5` (its step-zero doc and the header and units
of its library), the `string_intern` boundary doc on `wt/intern-string-intern` (PR #31) and the first 75 lines of the
`entity_coref` feasibility doc on `claude/layer-entity-coref-abe8fa` (PR #50), the first 45 lines of the `url_short` doc
(PR #83), the module docstring of `error_template` (PR #72), and the notes folder's `dict_norm-result.md`. A grep for
`const_table` or `constant table` in the list-expand and multiline surveys did not match (control: `substring_hoist`
matched 4 and 5 times). **Not read:** provider documentation
(every wire claim rests on `cache_prefix.py` and the sibling docs); the bodies of `sig_cache` and `boilerplate_extract`.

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
| `substring_hoist` (AST set 5) | a whole **paragraph** (160+ chars), a whole **line** (48+), a **directory prefix** of a path token (32+) | PR #54, **open and unmerged**: a shadow-first library with code and tests, unwired (`claude/layer-substring-hoist-850bc5`; I read it at tip `7ea4c8e`, the `boilerplate_extract` doc read tip `2a6bfcf`); its `LAYERS` name and `Feature` row are registered on that branch. Its doc recommends that the other pointer proposals import its planner. |
| `string_intern` (intern 1) | an identical literal inside **one block**, 16+ chars | boundary doc, PR #31 (`wt/intern-string-intern`): at most 0.084% of block tokens under the same constants, 0 for snippet-sized blocks |
| `boilerplate_extract` (fragment 5), `fragment_cache` (fragment 2) | a multi-line block repeated, 80+ or 40+ tokens | both ended at a **no-go with no module**, boundary docs now on `origin/dev` (`fragment-set-boilerplate-extract.md`: `substring_hoist` is the mechanism, 0 hits in 943 requests of 1 to 8 items; `fragment-set-fragment-cache.md`: nowhere a gateway-only layer avoids a billed token). I read the first 34 and 24 lines of them. |
| `url_short` (list-expand 4) | a URL of 40+ chars | PR #83: boundary doc, ceiling script, tests and a 14-mutant check, no layer. I read its first 45 lines. URLs over 40 characters are 0.043% of this repo's characters, and none of 415 single-file requests or 1,200 sampled bundles pays back the legend; the only shape that pays is a listing of URLs that share a directory prefix, so the prefix is the unit, not the URL. This is my `url` kind, and its figure agrees with mine. |
| `error_template` (multiline 2) | a static message template, variable fields kept | PR #72: a shadow-first library, off by default, unwired. I read its module docstring (first 60 lines). A repeated error shape becomes **one sentence naming the first result plus the exact string substitutions**, with no `§` pointer and no legend, and it acts on the third occurrence at the earliest. Its unit is an error-shaped block, not a verbatim literal, so it does not overlap the residual; but it is a second reference form in an open PR. |
| `fmt_spec` (dict-update 2) | a format specifier seen more than three times | its spec text is this layer's, word for word, with "specifier" for "constant"; docs only |
| `assert_extract` (dict-expand 2), `except_extract` (setnorm 2) | a whole assertion or handler pattern | docs only |
| `type_cache` (list-expand 2), `sig_cache` (array-trunc 2) | a type annotation, a function signature | docs only (`sig_cache` read by heading only) |
| `entity_coref` (dead-branch 3) | an alias for a whole **path or identifier** | feasibility doc, PR #50 (`claude/layer-entity-coref-abe8fa`): folds into `substring_hoist`; on session-sized editable text its reachable policies net -0.31% to 0.00% of tokens, and a legend in the uncached tail wins tokens and loses dollars |
| `template_specialize` (intern 4) | a whole filled instruction template | worktree `intern-template-specialize`, 0 commits ahead when listed |
| `method_extract` (split-set 2), env-var collapsing (setnorm 4), `pattern_cache` (net-new 5) | a class method, an env-var reference, a cross-session template | `method_extract`: boundary doc, PR #43 (title only); setnorm 4: docs only (heading only); `pattern_cache`: docs only, PR #25 (not read) |

By commit time the AST set (22:15) and the intern set (22:29:01) are earlier than this one (22:29:41), so the
earlier-spec rule gives the mechanism to `substring_hoist` and the same-block literal to `string_intern`. **What is left
for a constant:** a literal that sits **inside a line** (so not a hoist line or paragraph unit), is **not a path**, and
repeats **across blocks** (a repeat inside one block is `string_intern`'s, which leaves one copy per block). Call that
the **residual**. Paths stay out of it for two reasons: a path is what a model copies into a tool argument, and
`entity_coref`'s unit is the whole path. The hoist's own unit is only a directory prefix of 32 or more characters, so
**the residual is slightly low** for short paths and for the file-name part of long ones; the total keeps them. The
script measures the residual apart from the total so the owner can see both. The dict-update exclusion list also names
"constant-expression extraction"; no spec file for it was on `origin/dev` when I listed the specs (`5c89371`).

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

Instrument: `scripts/const_table_ceiling.py` (stdlib, read-only, counts only unless `--show-top`), run under Python 3.11.0
(CI pins 3.11 in `.github/workflows/ci.yml:50`). Population: the 229 `.py`, `.js`, `.json` and `.html` files at the pinned
SHA, each file once. Three views: `total_all` (every kind; the kinds overlap, so a quoted URL is credited twice, an
**upper bound**), `total_str` (quoted literals only; spans cannot nest) and **`residual`** (section 4). **Control:** the
known-answer tests build a fixture by hand (a 60-character literal at four copies saves `3 x (14-4) - 5 = 25` tokens;
ten of them net 190 after the legend) and the script returns exactly that; the mutation check in section 9 turns named
tests red.

Share of window tokens, net of the legend, default charges (pointer 4, definition 5, legend 60, four copies or more),
4.5 characters per token:

| Window | tokens | `total_all` | `total_str` | **`residual`** |
|---|---|---|---|---|
| each file alone (229 windows) | 1,105,183 | 0.030% (4 files gain) | 0.030% | **0** by construction |
| 107 files under `cli/assets/gateway/` | 527,235 | 0.334% | 0.312% | **0.076%** |
| all 229 files | 1,105,183 | 0.267% | 0.236% | **0.040%** |
| random 5, 10, 25, 50 files, 150 draws each, seed 0 | n/a | `total_str` median 0 to 0.083%, max 1.23% | | **0 in all 600 draws** |

**Sensitivity.** The same windows under every cost and ratio the estimate could plausibly take. "Generous" is pointer 3,
definition 3, legend 20. 2.5 characters per token is token-dense text (ids, hyphenated names), the bound `string_intern`'s
lane also ran. The last two columns are the 50-file random draws.

| Charges and ratio | residual, gateway | residual, all files | residual, 50 files: median, max | `total_str`, gateway | `total_str`, all files |
|---|---|---|---|---|---|
| default, 4.5 | 0.076% | 0.040% | 0, 0 | 0.312% | 0.236% |
| default, 3.5 | 0.150% | 0.093% | 0, 0.003% | 0.723% | 0.556% |
| default, 2.5 | 0.293% | 0.210% | 0.011%, 0.044% | 1.433% | 1.127% |
| generous, 4.5 | 0.193% | 0.124% | 0, 0.023% | 0.885% | 0.688% |
| generous, 3.5 | 0.324% | 0.236% | 0.029%, 0.070% | 1.555% | 1.221% |
| generous, 2.5 (the worst case) | **0.523%** | **0.409%** | 0.074%, 0.139% | 2.521% | 2.014% |

The largest single figures I read are tiny random draws (6.97% for `total_str`, generous charges, 2.5 characters per token,
5 files) and the `versions` commit windows below (up to 8.6% for `total_str`, generous charges). Both are windows where a
few fixtures or re-read versions dominate, which is why the tables use medians and the large windows beside them. The
generous `total_all` commit-window rows were not printed, so this is not a maximum over every row.

**Commit windows.** The script can also read windows of K consecutive commits (`--commit-windows`), in two forms:
`versions` counts every distinct blob, so a file edited five times is five blocks (a re-read), and `latest` keeps the
newest blob per path. An earlier scratch run of the `versions` form showed 5% to 8% in its largest windows and the first
committed version of the script left that view out; it is back in, so those figures can be reproduced and explained.
Residual, 4.5 characters per token:

| K commits | windows | `latest` max, default | `versions` max, default (windows at zero) | `latest` max, generous | `versions` max, generous |
|---|---|---|---|---|---|
| 5 | 58 | 0.000% | 4.391% (54 of 58) | 0.027% | 5.479% |
| 15 | 22 | 0.041% | 5.923% (13 of 22) | 0.100% | 7.234% |
| 40 | 9 | 0.028% | 5.374% (1 of 9) | 0.082% | 6.530% |

The gain is **re-reads**, not distinct files, and the proof is the collapse: keeping one blob per path takes the same
windows to at most 0.10% (0.15% at 3.5 characters per token with the generous charges). Two counts agree with it but do not
prove it. In the largest K = 15 window the 30 blocks are 14 paths: `cli/test/html.test.js` appears in 7 versions and
`dashboard.html` in 6, and the top literals (131 to 188 characters) sit in 6 or 7 blocks. In the largest K = 40 window the
70 blocks are 40 paths, `html.test.js` in 9 versions and `dashboard.html` in 6. A changed re-read of one file is
`diff_context`'s ground (a line diff against the earlier copy in the same request), not a repeat across files.

**Reading.**

* The windows are bigger than a real request: the 107-file window is 527,000 tokens at 4.5 and 50 random files are about
  240,000 (inferred from the mean file). The random draws are the closer proxy.
* The **0 in 600 draws** is the legend gate, not an empty population: under the default charges no random draw gathers 60
  tokens of residual gain. The sensitivity table shows the same windows are not empty (median 0.011% to 0.074% at 50
  files once the ratio or the charges move), so the candidates exist and are small.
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
  mechanism.** This lane adds two data points. The residual literal slice is the only unit class not covered by the
  hoist's paragraph, line and path-prefix units or by `string_intern`'s same-block rule, and its measured ceiling is at or
  under 0.08% of tokens, in the quoted zone, under the sibling's constants (0.52% in the worst combination of section 6).
  And because the earlier boundary docs (PR #31, PR #50) build nothing, the figure an owner of the pointer mechanism
  needs is the **`total_str`** row, which includes same-block repeats and whole-line literals: 0.24% to 0.31% under the
  default charges and 1.1% to 1.4% at 2.5 characters per token, all in code files. Also note that **two reference forms
  are already in open PRs**: the hoist's `§n=text§` pointer with a one-line legend (#54) and `error_template`'s sentence
  that names the first result and lists the substitutions, with no legend (#72). So "one mechanism" is still a decision
  to take, not a given.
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
rule (section 3) changes the order of magnitude was not computed: it can only lower every figure here. Python: the script
ran under 3.11.0, which CI pins; from 3.12 an f-string tokenizes as several tokens, so a `.py` literal inside one would
not be counted as a `str` (inferred, not run). The commit windows are 400 commits of non-merge history, cut in
non-overlapping groups of K; a different cut gives different maxima, which is why the ref and `--commits` are pinned.

## 9. Tests and mutation check

**Run of record** (observed): `heavy-run --local` (remote hosts have no pytest), 02:38:43 to 02:41:24, Python 3.11.0,
explicit path `cli/assets/gateway/tests/test_const_table_ceiling.py`, **in place in the worktree with the gateway
`conftest.py`: 15 passed**. An unmutated temp copy of the script and test: 15 passed. The 15 tests pin the by-hand numbers
of sections 5 and 6, the residual's three exclusions (same block, whole line, path), the url/str overlap, the fallback for a
half-read Python file, the `--ref` and `--cpt` plumbing on a throwaway git repo, counts-only output, seed reproducibility,
and the commit windows (the newest blob per path, the restored version counted once, and the gain that vanishes when
only distinct files are kept). Nothing imports the script or the test (`grep` over `.py`, `.js`, `.md`, `.json` and `.yml`
finds only these two files and this doc; control: `layer_kit` matches 29 files), so the blast radius is these files; the
whole gateway suite was not run and nothing here can change its result.

**Mutation check** (observed, same run): each break was applied to a copy of the script with its anchor asserted to occur
once, then run against the same test file. All 14 turn at least one named test red; eight turn exactly the one predicted.

| Mutant | Tests red |
|---|---|
| M1 gain counts `n`, not `n-1` | 11, including `test_a_literal_seen_four_times_nets_25...` and `test_break_even_...` |
| M2 the legend is never charged | 5, including `test_the_legend_is_charged_once_and_only_when_the_sum_covers_it` |
| M3 the residual counts occurrences, not blocks | only `test_repeats_inside_one_block_are_the_interns_slice_not_the_residual` |
| M4 the whole-line exclusion removed | only `test_a_literal_that_fills_its_line_is_the_hoists_slice` |
| M5 the path exclusion removed | only `test_a_path_is_counted_in_the_total_and_left_out_of_the_residual` |
| M6 tokens floored, not rounded up | 10, including `test_break_even_and_the_shortest_literal_that_can_pay` |
| M7 the url/str dedupe removed | only `test_a_quoted_url_is_credited_twice_in_the_upper_bound_and_once_elsewhere` |
| M8 the repeat threshold off by one | 3 (the four-times, legend and one-copy-per-block tests) |
| M9 the tokenizer error not caught | only `test_a_half_read_python_file_falls_back_to_the_regexes` |
| M10 the window sampling unseeded | only `test_a_seed_reproduces_the_random_windows_and_a_new_seed_can_change_them` |
| M11 `report` binds `sys.stdout` at import | 5 (every test that reads the CLI's output) |
| M12 the commit window keeps the oldest blob | only `test_a_commit_window_keeps_every_distinct_version_or_only_the_newest_blob_per_path` |
| M13 the `versions` view collapses to `latest` | 2 (the two commit-window tests) |
| M14 `--cpt` is ignored | only `test_cpt_chooses_the_ratios_and_a_dense_ratio_credits_more_tokens` |

**History, so the next reader can trust the green.** The first run of the unmutated script was **3 failed, 9 passed**,
not green. Three separate causes, each found by reading the failure and each fixed: (1) a defect in the script,
`report(..., out=sys.stdout)` bound stdout at import so no captured output ever reached a test; M11 is that defect kept
as a mutant so it cannot return. (2) a wrong assertion in my test: `--show-top 2` prints the two highest by text, and
`k00-` is not among them. (3) the seed test's own control ("the windows really do vary") failed because its fixture had
only two distinct window shares, so every seed gave the same lines: a weak fixture, which the control caught; the
fixture now differs in size and literals. After that, a first 12-test run on a temp copy (01:57 to 01:59, no gateway
`conftest.py`) passed 12 and caught M1 to M11. A review then found the commit-window view missing; its 3 tests and M12
to M14 were hand-run first (15 of 15 through a fixture shim, an early signal and not a pytest result) and then run as
above. The measurement block is byte-identical across the runs that reported it (`diff` of the default rows of runs 1 and 4,
and of the 2.5 rows of run 4 against a direct run), so none of the fixes touched a reported number.

**CI, read back** (observed; PR #86 head `c145e78`, runs 50782949148 push and 50782952719 pull_request). The Linux gateway
step reports `17 failed, 3004 passed, 2 xfailed` on the push run. `dev`'s own push run 50781096060 at `853db32c6`, the
dev commit I had merged, reports `17 failed, 2989 passed, 2 xfailed`. The 17 failing ids are identical by name across
both (all in `test_max_tokens_adapt.py`) and the difference of 15 passed is this PR's 15 tests, so the failures are
pre-existing and this PR adds none. A single-file control agrees: at the dev commit, with none of my files present, that
file fails 17 and passes 418, and on this branch in place it fails the same 17 and passes 418. The Windows job passed.
CI on the commit that adds this paragraph is not read here.

**Not run:** the Playwright, Cypress and node suites (no node code was touched), and the gateway suite as a whole outside CI.

## 10. Reproduce

```bash
python3 scripts/const_table_ceiling.py --repo <GIT-CHECKOUT> --ref 62af9e4c295c7bd9f2f7a8146df74093d914e281
python3 scripts/const_table_ceiling.py --repo <GIT-CHECKOUT> --ref 62af9e4c295c7bd9f2f7a8146df74093d914e281 --ptr 3 --defn 3 --legend 20
python3 scripts/const_table_ceiling.py --repo <GIT-CHECKOUT> --ref 62af9e4c295c7bd9f2f7a8146df74093d914e281 --cpt 4.5,3.5,2.5
python3 scripts/const_table_ceiling.py --repo <GIT-CHECKOUT> --ref 62af9e4c295c7bd9f2f7a8146df74093d914e281 --commit-windows 5,15,40 --commits 400
```

Add `--show-top 6` to print the top literals per window. Tests (Python 3.11 with pytest, through heavy-run `--local`):
`cli/assets/gateway/tests/test_const_table_ceiling.py`.

## 11. Files and process

Added: `scripts/const_table_ceiling.py`, `cli/assets/gateway/tests/test_const_table_ceiling.py`, this doc, and my row on
the alignment board. **Not touched:** `layer_kit.LAYERS`, `features.py`, `more_layers.py`, `app.py`, `router.py`,
`fingerprints_*`, `tagline.js`, `dashboard.html`, `store.py`, `metrics.py`, the main checkout. Nothing needs the
decide-path owner. The lock-step phases that did not run as named phases are in the board's Process-deviation row for
this lane.
