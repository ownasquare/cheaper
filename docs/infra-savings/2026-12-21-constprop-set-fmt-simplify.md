# fmt_simplify: boundary doc and measured ceiling (no layer built)

Written 2026-12-21 on `origin/dev` `3576570`. Spec: `2026-12-21-constprop-set-spec.md` section 6. Survey:
`2026-12-21-constprop-set-survey.md` sections 2 to 4. **observed** means I read or ran it in this session;
**inferred** means I did not check it; a grep that matched nothing is written "my grep did not match".

## Result

No `fmt_simplify.py` is built, no `LAYERS` name or `Feature` row is added, nothing is wired. The three call shapes the
spec names (`str.format`, `%`, f-strings) have **no foldable site in any of three Python corpora** (0 literal-only
`.format` calls, 0 folds that shrink for `%` and f-strings). String `+` and `*` is `const_fold`'s and `partial_eval`'s
ground and yields at most 0.006% outside one vendored regex. The only slice that measures above zero, adjacent string
literals joined into one (`"a" "b"`), is a layout change that no AST evaluator can see, and it is out of scope for a
format-string layer (section 3). Deliverable: this doc, a read-only measurement script with a test, and a board row.

## 1. Boundary (observed)

| Shape | Who covers it | Evidence |
|---|---|---|
| integer arithmetic | `partial_eval`: maximal pure integer-literal expressions in tagged Python fences; "no floats, strings or comparisons in v1" | its module header, on PR #47 (`wt/layer-partial-eval`, open, not merged, unwired) |
| string `+` and `*`, floats | `const_fold` measured them (34 folds in the stdlib, 20 in pip, at most 0.006%) and recommends folding into `partial_eval` | `2026-12-21-import-prune-set-const-fold.md`, on `origin/dev`, sections 2 and 5 |
| `%` | `const_fold` measured 0 folds in three corpora; this lane agrees (section 2) | same doc, section 1; script output |
| `str.format` | nobody: `const_fold` says it "was not measured" | same doc, section 1; measured here |
| f-strings | `partial_eval` skips them (its module comment: "positions inside an f-string are not trusted"); `const_fold` did not measure them for the same reason | module; same doc, section 6; measured here |
| adjacent literals `"a" "b"` | nobody, and no AST evaluator can: the parser has already merged them into one `Constant` | `ast.parse('("a" "b")')` dumps one `Constant(value='ab')`; section 3 |

The survey said to add the call shapes to the shared evaluator once it has landed. It has not: `partial_eval` is PR #47,
open and not merged (`git ls-tree` of `origin/dev` printed 0 files named `partial_eval`), and `const_fold` has no code. Both worktrees named in the brief (`ip-const-fold-88f52d`,
`layers-c-partial-eval-355d45`) are 0 commits ahead and clean; `cp-const-prop-66889d` is 0 ahead too. With a measured
ceiling of zero there is nothing to add, so no second evaluator and no extension is written. If a shadow counter ever
shows reach, the three shapes are three entries in one node-type table (`eval_joined`, `_simple_fields` and
`_right_values` in the script are a starting point).

## 2. Measurement (observed)

Script `scripts/fmt_simplify_ceiling.py` (stdlib `ast` and `tokenize`, read-only, executes nothing it reads). A site
counts as a saving only when `layer_kit.est_tokens` of the result is smaller than of the original, the gate the layer
would apply. Reproduce: `python3 -I scripts/fmt_simplify_ceiling.py --repo --stdlib --site-packages` (a run after this
commit also reads its two new files, so the repo file count is above 109).
**Controls:** 22 known-answer tests (`test_fmt_simplify_ceiling.py`), a positive and a negative per shape with
hand-computed values (so the zeros below come from a detector that finds a positive); a mutation check of 10 mutants,
each turning its named test red, run through heavy-run `--local` (10 of 10, file restored byte for byte).

Corpora: this repo's tracked Python at `3576570` (109 files, 592,444 est. tokens); the CPython 3.11 stdlib without
`test`, `tests` and `idlelib` (674 files, 3,229,782); the interpreter's `site-packages` (709 files, 2,546,613). No
transcripts. Cells are `sites / literal-only / net-positive (estimated tokens saved)`.

| Shape | This repo | stdlib | site-packages |
|---|---|---|---|
| `"..".format(..)` | 0 / 0 / 0 | 454 / 0 / 0 | 694 / 0 / 0 |
| `"..%s" % ..` | 31 / 0 / 0 | 2,296 / 3 / 0 | 921 / 1 / 0 |
| f-string with placeholders | 399 / 0 / 0 | 756 / 0 / 0 | 892 / 0 / 0 |
| `f"abc"` (no placeholder) | 0 | 8 / 8 / 2 (2) | 6 / 6 / 0 |
| `"a" + "b"` | 22 / 22 / 0 | 28 / 28 / 26 (200) | 19 / 19 / 18 (966) |
| `"ab" * n` | 26 / 26 / 0 | 23 / 23 / 0 | 18 / 18 / 2 (2) |
| partial: a literal argument among variables | 0 | `%` 12 sites, at most 40 tokens | `.format` 21 sites, at most 27 tokens |
| adjacent literals `"a" "b"` | 141 / 141 / 141 (1,095) | 658 / 658 / 658 (84,847) | 453 / 453 / 449 (3,984) |

- **The call shapes are zero.** Code formats with variables, and a literal-only `.format` or `%` has no reason to be
  written (inferred). None of the 26 repo `*` sites shrinks (`"=" * 82` becomes an 84-character literal), so the gate
  refuses them all. The partial column is an upper bound before argument renumbering (spec 6.2, "unresolved placeholders
  remain"): at most 40 tokens in 3.2 million.
- **The 4 literal-only `%` sites** (3 in the stdlib, 1 in site-packages) are padded column headings such as
  `"  %-25s %s" % ("Name", "File")`: the width padding makes the result longer than the call, so none passes the gate.
- **`+` outside one file is about nothing.** 906 of the 966 site-packages tokens are one vendored `pyparsing` regex
  built with `+` and inline comments, present three times (`const_fold` found the same one); without it the figure is
  60 tokens in 15 sites. The stdlib is 200 tokens in 3.2 million (0.006%).
- **Adjacent literals are the only nonzero row**, and are dominated by outliers: 92.5% of the stdlib figure is one data
  file (`pydoc_data/topics.py`). Without it the stdlib is 579 sites, 6,373 tokens (0.211% of 3,014,360). Totals:
  this repo 0.185%, stdlib 2.63% (0.218% without that file), site-packages 0.195%; the median site saves 6 tokens in
  this repo (maximum 39), and 97 of its 141 sites are in `app/`.
- **That figure is an upper bound.** `est_tokens` counts characters at 3.5 per token, and most removed characters are
  indentation and quotes, which a real tokenizer packs. At an assumed 3 tokens per join (no tokenizer exists in the
  gateway, so this is an assumption) it is 687 tokens in this repo (0.12%), about 2,535 in the stdlib without the data
  file (0.084%) and 2,802 in site-packages (0.11%).

## 3. Why the one nonzero slice is not this layer

- **It is not evaluation.** The value is unchanged; only the source layout is. An evaluator on `ast` never sees it, and
  whitespace and layout belong to `tokenizer_norm` (code-text set; PR #34 is open, "whitespace normalizer library,
  shadow only") and `ws_norm` (fragment set), not to a layer that resolves format strings. I did not read their code;
  this is from the survey's boundary tables and a PR title (inferred).
- **The sites are the lines a model edits.** The long joined literals are multi-line SQL, regexes and messages. A harness
  edits by exact match on text it copied from a `tool_result`, and a joined literal is one long line, so the edit target
  changes shape. `partial_eval` answers the same hazard by never touching a `tool_result`; a layer that does the same
  has reach only in user-typed fences, which no measurement here can size (the store keeps no content).
- **It is Python source, not traffic.** The figures are a share of source text, not of input tokens or spend.

## 4. Survey section 4 checks for `fmt_simplify`

- **Exact-match edit hazard and greppability.** Nothing is rewritten, so nothing is at risk. A resolved literal would no
  longer be greppable as its template; moot at zero sites.
- **A fold can grow the text.** Yes: all 26 repo `*` sites and the `f"abc"` case; the `est_tokens` gate refuses them
  (tests `test_a_plus_between_literals_is_folded_and_a_repeat_that_grows_is_not` and
  `test_an_fstring_without_a_placeholder_does_not_pass_the_gate`).
- **Prefix stability.** Not applicable: no block changes. Any future fold must be a pure function of the block.
- **Marker.** None needed; `x-cheaper-literal` is `partial_eval`'s to define and read.
- **`template_select`.** Untouched: it is prompt-template selection, a homonym, not code format strings.
- **Expected near zero.** Confirmed.

## 5. Recommendation (not applied, the dispatcher's and the owner's call)

Fold `fmt_simplify` into `partial_eval` and `const_fold` and close this lane; this evidence answers the survey's owner
decision (3) for `fmt_simplify`: do not build it. A proposed follow-up, not started: if the owner wants adjacent-literal
joining, measure it first as a shadow counter in the layout layer, with the join count per request next to provider input
tokens, so the real-token figure replaces the 3-tokens-per-join assumption.

## 6. What this touches and what is not verified

Touches: `scripts/fmt_simplify_ceiling.py` and `cli/assets/gateway/tests/test_fmt_simplify_ceiling.py` (both new) and
this doc. No `router.py`, `app.py`, `features.py`, `layer_kit.py`, tagline or dashboard file.

- **Real traffic, tokens and dollars:** unmeasured. Tokens are `est_tokens`; the join figure rests on 3 tokens per join.
- **Other code:** three Python corpora, none of them application code with heavy template use; other languages were not
  measured. Attribute and index fields in a `.format` template (`"{0.real}"`) are excluded as unsafe, so a few more
  foldable sites could exist, not measured.
- **Siblings:** read from their worktrees, PR titles and docs on 2026-12-21; `partial_eval` (PR #47) is open and may change.
- **CI did not run these tests.** On `6691722` (Linux run 50768952255, Windows run 50768952112) both lanes are red on
  one test that fails identically at the parent `81ab040` (runs 50768537193 and 50768537198): `no script spawns a LITERAL
  interpreter name`, caused by `thread-watchdog.js` spawning `python3` (compared by test name and error text; Linux 852
  tests, 851 pass, 1 fail in both). The Linux "Gateway pytest suite" step was skipped behind that failure, so
  `test_fmt_simplify_ceiling.py` has no CI result yet. The proof of record is the local run: 22 passed, 10 of 10 mutants
  killed, Python 3.11.0, the version CI uses. This change touches no JavaScript.
- **Not run:** a separate `reviewer` and `reviewer-qa` (one advisor read of the transcript stood in), and UAT.
