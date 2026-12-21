# format_collapse: boundary doc and measured ceiling (no layer built)

Written 2026-12-21 on `origin/dev` `850833c` plus later merges. Spec: `2026-12-21-format-set-spec.md` section 1. Survey:
`2026-12-21-format-set-survey.md` sections 3 (row 1) and 5. **observed** means I read it or ran it here; **inferred**
means I did not check it; a grep that matched nothing is written "my grep did not match".

## Result

No `format_collapse.py` is built, no `LAYERS` name or `Feature` row is added, nothing is wired. The slice the landed
`fmt_simplify` doc left open, the CHAIN shape (three or more nested `.format()` calls, repeated `%`, one name reassigned
from itself), measures **zero**: no chain of even two links, and no run of three self-reassignments, in this repo, its
history, the 3.11 stdlib or `site-packages` (section 5). The build threshold below was written before the count and is
not met. Deliverable: this doc, a read-only ceiling script, a 21-test known-answer suite and a mutation check.

Sections 1 to 4 were committed (`e216564`) before any chain was counted, so the threshold cannot be fitted to the answer.

## 1. What `fmt_simplify` did not count (observed, read from `scripts/fmt_simplify_ceiling.py`)

Its `.format` branch needs `node.func.value` to be a `Constant` str (lines 264 to 266) and its `%` branch needs
`node.left` to be a `Constant` str (lines 286 to 287). In `"a{}".format(x).format(y)` the outer call's receiver is a
`Call`, not a `Constant`, so the outer link is never matched and only the innermost link is counted, as a one-link
site. So its zero says nothing about chains of three or more; that is the slice this lane measures.

## 2. Definitions (fixed before the count)

- **Call chain.** Nested `X.format(...)` calls where each receiver is the previous call: `s.format(a).format(b).format(c)`
  is length 3. Counted as one maximal chain, never as three sites.
- **Percent chain.** `BinOp(Mod)` whose left operand is a `BinOp(Mod)`: `s % a % b % c` is length 3, whatever `s` is.
- **Reassignment run.** Three or more statements in one statement list, directly consecutive, each of the form
  `n = n.format(...)`, `n = n % ...` or `n %= ...` on the same name. A run with gaps is reported apart as an upper bound.
- **Foldable (tier L).** The base is a str literal and every argument of every link is a literal scalar. The result is
  computed link by link with Python's own `str.format` or `%`, so `{{` and `%%` unescape between stages, and a result
  over 10,000 characters is not a candidate.
- **Name arguments (tier N).** `"{}".format(a).format(b)` depends on any brace inside the VALUE of `a`, because link
  one's output is link two's template. A name that is not rebound is therefore not pure for a chain, which fails the
  survey's definition of "pure". Tier N is counted, credited zero tokens, and cannot be rewritten without the value.
- **Saving.** Old text is the exact source span of the whole chain; new text is `repr(result)`. The site counts only
  when `layer_kit.est_tokens(old) - est_tokens(new) > 0`. A longer fold is reported as a loss in `tokens_spent`.
  Chains of length 2 and 1 are counted as context and never credited (spec 1.3: shorter than three is skipped).

## 3. Build threshold (written before the count)

Build `cli/assets/gateway/app/format_collapse.py` only if the net-positive tier-L chains of length three or more reach
**10 sites in this repo's tracked Python at the pinned commit**, or **0.01% of est. tokens in any one of the stdlib,
site-packages or the repo-history corpus**. Below both, the lane ends as this doc, a ceiling script and its
known-answer tests. A count above the threshold still leaves the exact-match edit hazard and the wire-form question
open (survey section 5), so it licenses a design check, not a build by itself.

## 4. Corpora (fixed before the count)

The three of `scripts/fmt_simplify_ceiling.py`: this repo's tracked `.py` files, the running interpreter's stdlib
(minus `test`, `tests`, `idlelib`) and its `site-packages`; plus a repo-history corpus. `git log -p` prints diff hunks,
which are not parseable Python, so the history corpus is every distinct `.py` blob ever committed (listed by
`git rev-list --objects --all`, deduplicated by blob id, read with `git cat-file`), and chains are deduplicated by
source text, because successive versions of a file repeat their chains. No transcripts.

## 5. Measurement (observed)

`python3 -I scripts/format_collapse_ceiling.py --repo --history origin/dev --stdlib --site-packages --examples`, run on
2026-12-21 at repo HEAD `18e02e3` (worktree, merged with `origin/dev`) and history ref `origin/dev` `ab08f1d`. Python
3.11.0 (the version CI uses). Cells are chains of length 1 / 2 / 3 or more; every figure is a count of maximal chains.

| Corpus | Files | Est. tokens | `.format` chains | `%` chains | mixed | self-reassign runs, strict / gapped |
|---|---|---|---|---|---|---|
| This repo's tracked `.py` (HEAD `18e02e3`) | 212 | 993,955 | 14 / 0 / 0 | 261 / 0 / 0 | 0 | 0 / 0 |
| Repo history, distinct blobs, sites deduplicated | 545 | 3,999,324 | 13 / 0 / 0 | 217 / 0 / 0 | 0 | 0 / 0 |
| CPython 3.11 stdlib without `test`, `tests`, `idlelib` | 674 | 3,229,782 | 523 / 0 / 0 | 2,563 / 0 / 0 | 0 | 0 / 0 |
| `site-packages` | 709 | 2,546,613 | 765 / 0 / 0 | 1,019 / 0 / 0 | 0 | 0 / 0 |

**There is no chain of two or more links in any corpus, and no run of three self-reassignments, strict or gapped.** So
literal-only chains: 0, net-positive: 0, tokens saved: 0, tokens spent on longer folds: 0, and the build threshold of
section 3 is not met by any corpus (it needs 10 repo sites or 0.01% of est. tokens). The 0 for name arguments (tier N) is
the same zero: there are no chains for them to be argued about. Not transcripts: none were read (the brief excludes them).
The `%` column counts every `BinOp(Mod)` link, arithmetic modulo included, which only inflates the length-1 cells.

**Controls (observed).**
- The detector finds positives: `test_format_collapse_ceiling.py` has 21 known-answer tests with hand-computed values
  (a three-link `.format` chain folds stage by stage to `'c-b-a'`, est. 16 to 3 tokens, gain 13; the `%` chain, the mixed
  chain, a strict run of three `.format` or `%=` statements, a fold that grows and is reported as spent, and the safety
  rejections), each shape with a site it must find and one it must not.
- An independent text check, not the AST: the regexes `\.format\([^()]*\)\s*\.format\(` and a name assigned from itself on
  two adjacent lines matched 0 times in all 3,155 `.py` files of the stdlib (test directories included) and
  `site-packages`, and 1 and 1 on one-line positive controls, so the zeros are not an artifact of the parser.
- Mutation check: `scripts/format_collapse_mutation_check.py`, 25 mutants that must each turn a named test red and 2
  equivalent ones that must survive (the width guard, whose job the 10,000-character cap also does, and the starred-argument
  test, which the all-literal test below it repeats). Result: see section 9.

## 6. Premise verdicts (spec section 1 and survey section 5)

| Premise | Verdict | Evidence |
|---|---|---|
| "A sequence of format calls on the same string is sent in full" | **fails in the code measured** | 0 chains of length 2 or more in 4 corpora (section 5). Whether user-typed text in prompts differs is unmeasured. |
| "Pure arguments", read as literals and names not rebound in the chain | **fails** for names | stage one's output is stage two's template, so a name's VALUE decides the result: `"{}".format("{}").format("x")` is `'x'` and `"{}".format("y").format("x")` is `'y'` (run). Only literal-argument chains can be evaluated; the layer could never fold a name argument. |
| "Rewritten as a single formatted literal" | **holds only for literals, and can grow** | the fold is evaluated link by link so `{{` and `%%` unescape between stages; a padded fold is longer than its chain (test: est. 19 to 27 tokens, spent 8), so the `est_tokens` gate is required and a loss is `spent`. |
| "Skipped for chains shorter than three" | adopted | length 1 and 2 are counted as context and never credited. |
| "The original chain remains in the local cache" | **no wire form (relayed, not re-checked)** | the survey says the gateway runs no tool loop, so the model cannot ask for it. Moot at zero sites. |
| Exact-match edit hazard | moot at zero | a folded literal is not the text a harness copied from a `tool_result`; any future fold must stay off blocks the model edits. |
| Prefix stability | moot at zero | a fold must be a pure function of its block. |
| `ast` spans only, never `ast.unparse` | holds | the script takes source spans with `_segment`; a test reads the script's own AST and finds no `unparse` call (and finds one in a control). |
| Minimum Python | `end_lineno` needs 3.8; measured on 3.11.0 | |

## 7. Boundary (inferred from sibling docs; their code is unread)

A chain over literals IS evaluation, and `partial_eval` (PR #47) and `const_fold` own evaluation of pure literal
expressions; the landed `fmt_simplify` doc measured the single-call shapes at zero, and this lane measured the remaining
shape, the chain, at zero as well. `dict_update_collapse`'s run-finder has not landed, so there was none to import; the
small run finder here (`runs_in`) exists only to count, writes no rewrite and is not a second parser for a layer.
Nothing is left to build: no `format_collapse.py`, no `LAYERS` name, no `Feature` row, nothing wired.

## 8. Recommendation (not applied, the dispatcher's and the owner's call)

Close this lane as a boundary doc. If `partial_eval` or `const_fold` later grows a format-call evaluator, a chain is the
same node type applied twice, so it needs no layer of its own. Re-run the script when real traffic exists: the open question
is code the user types into a fence, which no corpus here samples.

## 9. Proof of record, what this touches, what is not verified

- **Proof of record: PENDING.** Pytest and the mutation check run only after all of this is on `origin/dev` (the owner's
  rule), through heavy-run `--local`. This line is replaced by the run's summary line when it finishes.
- **Touches:** `scripts/format_collapse_ceiling.py`, `scripts/format_collapse_mutation_check.py`,
  `cli/assets/gateway/tests/test_format_collapse_ceiling.py` (all new) and this doc, plus this lane's board rows. No
  `router.py`, `app.py`, `layer_kit.py`, `features.py`, `more_layers.py`, tagline or dashboard file.
- **Not measured:** real traffic, tokens and dollars (tokens are `est_tokens`, 3.5 characters each, no tokenizer exists
  in the tree); code the user types into a prompt fence; languages other than Python (a JavaScript chain would need a JS
  parser, none is in the tree); chains whose templates are built at run time.
- **Not read:** the code of `partial_eval`, `const_fold`, `dict_update_collapse` and `msg_reorder` (their docs and PR
  titles only); the repo history corpus holds only blobs reachable from `origin/dev`, not other branches.
- **Not run:** a separate `reviewer` and `reviewer-qa`, UAT and the auditor lanes. One advisor read of the transcript,
  before the count, stood in for the reviewer. Each skipped phase is N/A, not done.
