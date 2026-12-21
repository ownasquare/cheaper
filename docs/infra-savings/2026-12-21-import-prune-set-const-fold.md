# const_fold: boundary doc and measured ceiling (no code)

Written 2026-12-21 on `origin/dev` `a1ea203`. Spec: `2026-12-21-import-prune-set-spec.md` section 4. Survey:
`2026-12-21-import-prune-set-survey.md` sections 1, 3 and 4. **observed** means I read or ran it in this session;
**inferred** means I did not check it.

## Result

No `const_fold.py` is built. For code, spec section 4 is the first clause of the layers-c `partial_eval` (its spec
1.2, "expressions that evaluate to constants ... are replaced with their results"), and that layer now exists on a
branch. The one slice it does not cover, arithmetic in prose, is not sound to fold and is not this lane's to build
(section 3). The measured ceiling for the code fold is about **0.01% of Python tokens** (section 2). The deliverable
is this doc, a board row and `LANE DONE`. Nothing is wired, no `Feature` row or `LAYERS` name is added, no script is
committed and no PR is opened.

## 1. Boundary (observed)

| Spec 4 item | `partial_eval` (layers-c spec 1; step zero `ac2f737` and module `49cd6f1` on `wt/layer-partial-eval`) | Verdict |
|---|---|---|
| 4.2 walk code blocks; replace pure constant sub-expressions by their value | 1.2, same words. The module folds maximal pure **integer-literal** expressions in fenced Python in a user message; "no floats, strings or comparisons in v1" | same mechanism; theirs is narrower |
| Original kept "in the local cache" | The gateway cannot serve it. Their step zero section 4 redefines the guarantee and writes nothing derived from a prompt to disk | their redefinition stands |
| 4.3 skip code "marked as needing to remain symbolic" | `x-cheaper-literal`, as a header and as a mark inside a block; they add the only reader | same marker; I add no second reader |
| Test: a constant expression folds, a non-constant one is left | 1.3, same test, plus a gate that re-parses the result and compares it with the original tree | same test |
| Log tokens saved | `layer_events`; dollars are derived by the writer (`metrics.py:583`) | same |
| "simple arithmetic or string expressions in the **prompt**" | Not covered: "code only, never prose" (batch C survey section 2) | the one remainder, section 3 |

Checks that no slice is left (all read-only):

- **No module on `origin/dev`.** `git grep -nE 'partial_eval|const_fold' origin/dev -- cli scripts` printed nothing; the
  same command shape with `more_layers` printed `app.py:4` and `max_tokens_adapt.py:1` (positive control).
- **`partial_eval` is past step zero.** `wt/layer-partial-eval` is two commits ahead of `origin/dev`: `ac2f737` (doc)
  and `49cd6f1` (611-line module, 585 lines of tests, a ceiling script and a mutant script). Its working tree also has
  uncommitted edits to `features.py`, `layer_kit.py` and three tests that pin `LAYERS`, which is the registration step.
  The other worktree, `layers-c-partial-eval-355d45`, is 0 commits ahead. No open PR names it (`gh pr list` showed seven open
  PRs, none about it). The survey's "no `partial_eval` worktree existed yet" is stale.
- **What it excludes binds me equally.** `tool_result` is never folded (the harness copies `old_string` from what the
  model was shown), untagged fences and other languages are left alone (`7 / 2` is `3` in C and `3.5` in Python), and a
  user message that classifies as fix, generation or default is skipped. Each is a safety reason, not a gap to pick up.
  Only floats and strings are excluded for scope, and section 2 measures them.

Neighbours the dispatcher rows name, not decided here: `const_prop` needs names (the brief says leave unresolved names);
`fmt_simplify` for a pure-constant `%` has **0 accepted folds in all three corpora below**, and `.format()` calls and
f-strings were not measured; `dead_branch` and `cf_flatten` are constant conditions, not measured; `num_compress` goes
the other way (shorter forms of large literals). The constant-propagation dispatcher row asks the owner whether to fold
`const_prop` and `fmt_simplify` into `partial_eval` and `const_fold`. This doc is the input for the literal-only part.

## 2. Ceiling (observed)

**Method.** Stdlib `ast`. A candidate is a maximal tree made only of constants and operators on them (unary, binary,
boolean, comparison, conditional expression; tuples only as operands). Never folded: a name, call, attribute,
subscript, f-string, a negative literal as written (`-1`) or a literal tuple (these are not folds). Division by zero is
left alone, and an int wider than 4,096 bits or a repeat over 2,000 characters is refused. The edit is on the source
span, and a fold is **accepted only if the span gets shorter** by `layer_kit.est_tokens` (3.5 characters per token,
"deliberately high"; `partial_eval` counts 4). A fold that grows (`2 ** 40`, `10 ** 100`, `"ab" * 50`, `0.1 + 0.2`) is
left alone and counted. Corpora: this repo's tracked Python, the CPython 3.11 stdlib (no `test` directories) and
pip, setuptools and pkg_resources in site-packages (vendored copies included, which raises the count). No transcripts.

**Controls.** A self-test of 16 known cases: folds `60 * 60 * 24`, `'ab' + 'cd'`, `foo(1 + 2)`, `3 in (1, 2, 3)`;
leaves a name, an attribute, `-1`, `(1, 2)`, `1 / 0` and the four growers; a span with comments. Three mutants each turn
named cases red (accept growth: 4 failures; `*` evaluates as `+`: `60 * 60 * 24` gives `144`, 2 failures; a name
evaluates as 7: `n * 60` folds to `420`, 1 failure). A fourth mutant (a negative literal counted as a fold) was never
written: the script that generates the mutants stopped on its anchor check, so it did not run. Every accepted fold was re-evaluated by CPython with no
builtins: **0 mismatches over 1,549 files**, and every folded file re-parses. An independent count of operations with two
literal operands agrees: in this repo 93 evaluate, 41 are refused for size and 1 is `1 / 0`; the 93 are 64 single-node
trees plus 29 nested inside 27 larger trees, which is the 91 trees below.

| Corpus | Files; est. tokens | Constant-only trees: shrink / same / grow | Saved | Share |
|---|---|---|---|---|
| This repo at `a1ea203` | 106; 574,634 | 91: 34 / 5 / 52 (and 41 oversize repeats refused) | **254 of 2,011,000 chars = 73 est. tokens** | 0.013% |
| CPython 3.11 stdlib | 734; 3,446,996 | 242: 124 / 49 / 69 | 690 chars = 197 tokens (raw 1,720 chars = 493) | 0.006% (raw 0.014%) |
| pip and setuptools | 709; 2,546,613 | 106: 59 / 13 / 34 | 552 chars = 158 tokens (raw 3,518 chars = 1,008) | 0.006% (raw 0.040%) |

- **Raw versus fold-only.** In this repo no accepted span holds a comment, so the raw figure is exact. In the other two
  the raw figure includes comments and line breaks inside multi-line string joins (4 and 3 accepted spans contain a
  comment; the largest, 302 tokens, is one vendored regex built with `+` and inline comments, present three times).
  That saving belongs to a comment or layout layer. The fold-only figure re-tokenizes the span first, so it is
  approximate (a tightly written `24*3600` is re-spaced, which can overstate by a character per operator).
- **By family** (folds; fold-only chars): this repo integer 20, 143 chars (the ground `partial_eval` v1 covers) and
  float 14, 121 chars; stdlib integer 90, 409 and string 34, 281; pip integer 38, 161, string 20, 389, float 1, 2;
  percent-format and comparison folds: 0 in all three. So floats and strings, the part `partial_eval` v1 leaves out,
  are at most 0.006% in this repo and 0.002% to 0.004% elsewhere.
- **Per file.** 18 of 106 repo files hold a fold; median 3.5 estimated tokens, maximum 13. The six folds in the 43
  non-test repo files (`2 * 1024 * 1024` three times, `26 * 3600`, `6 * 3600`, `24 * 3600 * 1000`) save 12 tokens in
  271,820. 104 of 106 files are over `partial_eval`'s 500-token floor, so the floor removes almost nothing.
- **Why it is this small.** Code writes durations and sizes symbolically on purpose, and a fold saves about two tokens
  and loses the derivation. About 70% of constant-only trees here grow when evaluated (52 of 91, plus the 41 oversize repeats, which
  grow by construction). Names are the common case
  (`SECONDS * 7`), and the brief says to leave them.
- **Sensitivity.** `est_tokens` counts characters, and real tokenizers may spend more tokens on dense arithmetic, say
  2x to 3x. Even 10x on every fold stays under 0.13% of Python tokens in this repo and under 0.4% in the worst raw row.
- **What this is not.** It is yield per token of Python source, not a share of traffic. How much Python reaches the
  gateway outside `tool_result` reads cannot be measured here (the store keeps no block types or content).

## 3. The prose slice

Not built, for reasons that hold before any number:

- **The operators are ambiguous.** `1920 x 1080` is a size, `12,741/12,741` a pass count, `3 - 5` a range, `1 / 2` a
  fraction. A fold destroys that meaning, and a size read as a product grows.
- **The expression is often the question.** Folding "is 17 * 23 + 4 = 395?" hands the model the answer. The spec's
  "marked as needing to remain symbolic" has no marker for chat text.
- **Ownership.** User text is `rewrite`'s ground (batch A survey section 4), and `partial_eval` says never prose.

**Measurement, an upper bound.** A deliberately loose pattern (operators need no spaces, except `-` and `x`) over this
repo's own prose, not user traffic. Controls: `17 * 23 + 4` matches and folds to `395`; a date and a version do not match;
`1920 x 1080` does, which shows the ambiguity.

| Corpus | Est. tokens | Matches | Would shrink (est. tokens saved) | Of those, `n/n` pass counts | Look like arithmetic |
|---|---|---|---|---|---|
| 20 owner-spec files (the owner's own text) | 67,620 | 5 | 3 (5) | 3 | 0 |
| 128 `docs/**/*.md` | 202,395 | 54 | 33 (52, 0.026%) | 27 | about 6 |
| commit messages, all history | 83,663 | 63 | 41 (54, 0.065%) | 34 | about 7 |

Most shrinking matches are pass counts such as `39/39`, which a fold turns into `1.0`. The arithmetic-looking remainder (6 and 7
matches, at most 3 tokens each) is under 0.03% of prose tokens, and the bound including pass counts is under 0.07%. **Real user chat is unmeasured**: no sanitized reader exists and the store
keeps no text. I did not look for one.

## 4. Survey section 4 checks for `const_fold`

- **Exact-match edit hazard.** Nothing here rewrites a block, so nothing is at risk. `partial_eval` has the same hazard
  and answers it by never folding a `tool_result`. I did not prove it harmless for a file read.
- **A fold can grow the text.** True for 52 of 91 trees here. The acceptance rule in section 2 applies it.
- **Leave calls, attributes and unresolved names.** Done, so no shadow analysis is needed.
- **Measure foldable nodes first and expect near zero.** Done; it is near zero.
- **Prefix stability.** Not applicable, since no block changes. `partial_eval`'s memoized pure fold is theirs to show.

## 5. Recommendation (not applied, the dispatcher's and `partial_eval`'s call)

Fold into `partial_eval` and close this lane. For its ceiling section: integer-literal folds are 20 in 106 repo files, about
143 characters, and the whole fold including floats is 0.013% of repo Python tokens, 0.006% elsewhere. Extending it to
floats and strings would add at most 0.006%, in exchange for float `repr` and string escaping checks, so I would not.
The layer already ships off, and this ceiling supports leaving it off. The prose slice belongs to `rewrite` if anyone
wants it, behind a marker, and section 3 says the bound is too small to justify one.

## 6. Not verified

- **Real traffic.** No shadow numbers (nothing is wired) and no transcripts were read. Reach is unmeasured.
- **Real tokens and dollars.** Tokens are `est_tokens`; dollars and the cache-read rate on later turns were not measured.
- **Other code.** Three Python corpora, none of them unit-heavy application code. Other languages were not measured, and a
  language-independent folder is not realistic (survey section 4).
- **f-strings.** Python 3.11 reports wrong node positions inside f-strings, so they were not measured: 370 nodes in this
  repo, 834 in the stdlib, 898 in pip. A separate check found 0 constant-operand operations inside f-strings in this
  repo only.
- **`partial_eval`'s own numbers.** I did not run its `scripts/partial_eval_ceiling.py`, so the two measurements are not
  compared. Its gates (2-character gain, 4 characters per token, integers only) differ from mine.
- **Scripts.** The measurement, prose, reconcile and mutant scripts with their outputs are in the shared notes folder
  `side-session-notes/local_9fab4ee9-fec7-4375-8c78-a4ea0f64b63a/const-fold-ceiling/`, outside the repo. Run the main one as
  `python3 -I const_fold_ceiling.py --repo <CHEAPER-CHECKOUT> --stdlib --site <SITE-PACKAGES>`, and `--selftest` for the controls.
  They are not committed; say so if you want them under `scripts/` with a test.
