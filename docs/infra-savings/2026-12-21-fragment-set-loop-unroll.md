# Layer 1 of the fragment set: `loop_unroll` (local unrolling of small constant loops)

Written 2026-12-21 against `origin/dev`, branch `wt/loop-unroll`. Spec (owner text): `2026-12-21-fragment-set-spec.md`
section 1. Survey: `2026-12-21-fragment-set-survey.md` section 4, item 1. **observed** = I ran or read it in this
session; **relayed** = a sibling doc says it and I did not re-read the code; **inferred** = not checked. A grep that
matched nothing is written "my grep did not match".

## 0. Result up front

- **The ceiling is zero in practice.** Over 7,651 `for` loops (this repo at `origin/dev`, the CPython 3.11 stdlib,
  and the gateway interpreter's site-packages), **0 were unrolled and 1 would shrink at all**, by 6 characters, and
  that one has a call in its body. Unrolling this repo's literal-bound loops would **grow** its Python by +1.17%.
  Section 4 has the table; `scripts/loop_unroll_ceiling.py` reproduces it.
- **Why:** the loop construct costs about 19 characters and the copy costs N times the body. Section 2 derives the
  break-even: N=4 needs a body of 5 characters a line, N=8 needs 2. Real bodies are longer than that.
- **What ships:** a pure, tested library (`loop_unroll.unroll`), a request seam in the shape of `output_budget`
  (`pre_forward` / `post_usage`) whose `shadow` mode counts reach and would-have savings and changes nothing, and a
  `Feature` row with `wired=False`. Off by default, unwired. **I recommend never turning `on` and not wiring it
  beyond the shadow counter.** The counter is cheap and answers the one thing the store cannot: how much Python
  reaches the gateway and in which block type (section 5).
- Nothing in the layer touches `tool_result` in any mode, so the harness's exact-match edit hazard (section 6) does
  not arise.

## 1. Boundary: nobody expands loops, so this is not a duplicate (all observed 2026-12-21)

| Sibling | What I read | Loops? |
|---|---|---|
| `partial_eval` (PR #47, open) | `app/partial_eval.py` at `wt/layer-partial-eval`, 611 lines; its doc section 8 | My grep for `ast.For\|ast.While\|unroll` did not match (positive control: `range`, `loop` matched elsewhere in the file). It folds integer-literal expressions only. Its measured yield is 0.0046% of this repo's Python. |
| `const_fold` (import-prune set) | `2026-12-21-import-prune-set-const-fold.md` | Doc only, "No `const_fold.py` is built". Mentions no loop expansion. |
| `const_prop` (constant-propagation set) | `2026-12-21-constprop-set-spec.md` and `-survey.md` | Spec only. The survey names a loop as a scope hazard for propagation, not as a transform. |
| `dead_code`, `list_expand` | `2026-12-21-list-expand-set-survey.md` row 1 | `list_expand` names this layer and takes its slot; no code anywhere. |

`git ls-tree -r origin/dev` shows no `loop_unroll`, `partial_eval`, `const_fold` or `dead_code` module (positive
control: `layer_kit.py` is listed). Open PRs matching `unroll|const|partial|dead|loop`: #47 (above), #50 and #51
(unrelated). So no analyzer exists to reuse and none expands loops. The survey says to take `partial_eval`'s analyzer
and slot. Its analyzer is unmerged and I may not copy from an unmerged branch, so this module uses stdlib `ast` on its
own and keeps its fence splitter private. **Planned swap:** when PR #47 lands, `loop_unroll` imports its fence
splitter and the two share one parser. The slot is the one the surveys fixed: right after `partial_eval`, before
`ast_diff`.

## 2. Does unrolling ever shorten text? Derivation, then the grid

For `for v in range(N):` over a body of L lines indented 4 more than the loop:

    before = len(header) + 1 + B             header is 18 characters for `for i in range(4):`
    after  = N * (B - 4L)                     the body, dedented, once per item; a variable use that becomes
                                              a literal changes this by (len(literal) - len(var)) per use

It shrinks, in characters, only when `(N-1)*B < 4*N*L + 19`. With one body line of c characters (B = c + 5 with its
newline) that allows c up to 21 at N=2, 6 at N=4 and 2 at N=8. Only `N=1` always shrinks (`range(1)`), and no loop in
any corpus has one. The estimator adds a floor (`int(chars/3.5) + 1`), so a saving under about 3.5 characters can
fail to cross a token boundary, and the layer judges the whole text, not the span: the grid below, which is what
the shipped function does, is therefore a character or two stricter than the inequality. Grid from the shipped function (observed,
`grid.py`, the longest body line, in characters, for which the rewrite fires on a module-level loop):

| N | 1 body line | 2 lines | 3 lines | 5 lines |
|---|---|---|---|---|
| 1 | 79 (cap of the grid) | 79 | 79 | 79 |
| 2 | 19 | 12 | 8 | 6 |
| 3 | 9 | 5 | 4 | 2 |
| 4 | 5 | 3 | 2 | 1 |
| 5 | 4 | 2 | 1 | 0 |
| 6 | 3 | 1 | 0 | 0 |
| 7 | 2 | 0 | 0 | 0 |
| 8 | 2 | 0 | 0 | 0 |

`x+=i` is 4 characters, so the spec's own example (a 4-iteration loop) is rewritten only for a body that short. The
spec's test asserts expansion; this layer's tests assert **expansion and a saving**, and that a loop that would grow is
left alone (section 7).

## 3. Soundness rules (each is a reason code in `Loop.skip`, and each has a test that fails without it)

Python only, stdlib `ast`. Edits are made on the source lines, never through `ast.unparse` (which drops comments). A
loop is rewritten only when it is a `for` over `range(<int literals>)` or a literal tuple or list of 1 to 8 items
(`MAX_ITER`, the spec's default), with a plain-name target and no `else`, and none of these hold:

| Reason | Why it is refused |
|---|---|
| `body_break` `body_continue` `body_return` `body_yield` `body_await` | control flow that leaves or skips an iteration cannot be copied inline |
| `body_call` | the brief's rule: a call may have side effects the caller did not mean to duplicate. (Copying a call N times keeps the order, so this is conservative; section 4 shows it costs nothing, since a call-free loop that shrinks does not exist in the corpora either.) |
| `body_functiondef` `body_lambda` `body_classdef` `body_listcomp` `body_namedexpr` ... | a closure or comprehension scope may capture the loop variable |
| `body_for` `body_while` | nested loops are left to the outer pass; applied edits never overlap |
| `rebinds_var` | the body assigns, deletes, imports or `except ... as` the loop variable |
| `var_used_outside` `var_declared_outer` | unrolling leaves the variable unbound or at another value after the loop |
| `range_shadowed` | `range` is rebound or star-imported somewhere in the text |
| `inline_body` `multiline_header` `not_line_start` `ragged_indent` | the loop is not in the plain block shape this edit assumes |
| `multiline_expr` `continuation` | a body statement spans lines: a dedent would change a string or a continuation |
| `non_constant_items` `multiline_item` `item_too_long` `not_literal` `empty` `too_many` | no literal bound of 1 to 8 constant items |
| `grows` `no_net_gain` | the layer's own estimator says the text does not get shorter (per loop, then for the whole text) |
| `verify_fail` | the new text, parsed, does not equal the original tree with exactly those loops expanded (`ast.dump` equality) |

Also refused as a whole: a text of more than 100,000 characters, a syntax error, and any text containing a line
separator Python's tokenizer does not use (`\r`, form feed, `\u2028`, ...), because lines are counted by `ast` and cut
on `\n`. The loop variable is replaced by the item's own source text on `ast.Name` nodes in `Load` context only, so
`obj.i` and the string `"i"` are untouched. The header's trailing comment is dropped with the header.

## 4. The measured ceiling (observed 2026-12-21, `origin/dev` after `b180b97`, Python 3.11.0)

**Method.** `scripts/loop_unroll_ceiling.py` runs the shipped `unroll()` over every `*.py` of a corpus (this repo read
from git blobs, so the sparse worktree hides nothing; the stdlib without `test`, `tests`, `idlelib`, `lib2to3`; the
interpreter's `site-packages`) and prints counts and sizes only. **Controls, run first and failing the script if they
break:** a 4-iteration `x+=i` loop that must be rewritten with a saving, and a 4-iteration loop with a 46-character
body that must be left alone as `grows`. (The first run of the positive control failed because I had written a body
too long to shrink; the layer was right and the fixture wrong, so no count was quoted from that run.) `bound` is the
saving if every loop that would shrink were rewritten, ignoring every soundness rule above.

| Corpus | Files | Source chars | `for` loops | Literal bound (1 to 8) | Would shrink | Unrolled | Bound |
|---|---|---|---|---|---|---|---|
| this repo, `origin/dev` | 121 | 2,209,818 | 632 | 145 | **1** (`body_call`) | **0** | 6 chars, 0.00027% |
| CPython 3.11 stdlib | 1,310 (14 unsafe text) | 19,925,952 | 4,744 | 148 | **0** | **0** | 0 |
| `site-packages` | 709 | 8,911,653 | 2,275 | 54 | **0** | **0** | 0 |

- If every literal-bound loop were unrolled the corpus would **grow**: +25,850 chars (+1.17%) in this repo, +31,231
  (+0.157%) in the stdlib, +12,028 (+0.135%) in site-packages.
- Most loops are over a variable (`not_literal`: 382 of 632 here, 4,507 of 4,744 in the stdlib). Of the literal
  ones, a tuple of names or calls (`non_constant_items`) and a body with a call (`body_call`) dominate.
- Loops by iteration count here: n=2:39, n=3:36, n=4:32, n=5:15, n=6:16, n=7:4, n=8:3. The one that shrinks has n=2.
- **Tokens.** With the estimator's 3.5 characters a token, the upper bound is under 3 tokens per million source
  tokens, and the unrolled yield is 0.
- **Latency.** Cold (unmemoized), per file, in this order repo / stdlib / site-packages: p95 23.2 / 10.1 / 6.7 ms for
  files of up to 100,000 characters (the layer's gate), max 83.8 / 125.8 / 45.2 ms, against the 200 ms budget. A memo
  hit costs a hash. The one slower file (754 ms) is over the gate and unreachable.

## 5. How many tokens of real traffic could it touch?

- **Unmeasurable from the store, and I read no transcript.** `scripts/traffic_analysis.py` keeps only
  `id, rev, w, prov, usrc, sess, sessions, ts, pday, harness, sub, served, in, out, cr, c5, c1, cu, speed, svc,
  status` (its `KEEP`, lines 73 to 74) and its docstring says the store holds no prompt. So the share of input that is
  Python, and whether it is in a user fence or a `tool_result`, has no source. The layer's shadow counters are the
  instrument: `py_fences`, `py_fence_chars`, `tool_result_py_blocks`, `tool_result_py_chars`, with provider-reported
  `input_tokens` as the denominator (`post_usage` observe event).
- **An upper bound that needs no reach:** if every input token were this repo's Python, the layer could remove 0.00027%
  of them; with the stdlib's or site-packages' code, none. Input tokens are 98.2% cache reads
  (`2026-12-21-step-one-traffic-measurement.md`, line 19, relayed), billed below fresh input, so on $1,000 of input
  spend the bound is under 0.3 cent.
- **How often is that code in a `tool_result` the model must quote back?** Not measurable here, and it does not change
  the verdict. In Claude Code a file read is a `tool_result` (inferred), and the harness edits by exact string match
  on what the model was shown (relayed, `partial_eval` doc section 4). So this layer never rewrites a `tool_result`,
  in any mode: `on` is limited to python-tagged fences in a user `text` block of a message whose own words classify as
  explain, summarize or review, and a `tool_result` is only counted.

## 6. Premise checks (survey section 4, item 1, and the rules every layer of the set shares)

| Check | Result |
|---|---|
| (a) Does it save anything? | **No, in practice** (sections 2 and 4). A loop is rewritten only when `layer_kit.est_tokens` of the whole text drops; across 7,651 loops none qualified. |
| (b) The spec's test asserts expansion, not saving | Added: the 4-iteration test asserts expansion **and** a saving; a loop that would grow is asserted left alone; the grid in section 2 is asserted against hand-built text. |
| (c) Soundness | Section 3. Every rewrite is gated by an `ast.dump` equality check, and the tests also run the original and the unrolled code and compare the variables they leave. |
| (d) Boundary with `partial_eval`, `const_fold`, `const_prop`, `dead_code` | Section 1: no module on `origin/dev` and none expands loops, so nothing to stop for. Planned swap of the fence splitter when PR #47 lands. |
| Exact-match edit hazard | `tool_result` is never changed in any mode. In `on`, only python-tagged fences in a user `text` block of an explain, summarize or review message (`task_class.classify_text` on that message alone, never on the last turn, so a later "fix it" cannot change the history). The spec says "the original remains in the local cache"; the gateway runs no tool loop (relayed), so the model cannot ask for it. The guarantee is the restriction, and the cost in legibility is unmeasured. |
| Prefix stability | `unroll(text)` is a pure function of the text. The memo (256 entries, 4,000,000 characters, keyed by SHA-256) saves CPU and cannot change an output. Turning the layer on or off, or sending `x-cheaper-literal` on some turns only, changes blocks the provider already cached: one cache miss each time, not credited back. |
| Net accounting and basis | `tokens_avoided` is `est_tokens(old) - est_tokens(new)` of the changed block, basis `est_tokens_chars_over_3_5`, an estimate. It is never negative or zero (the gate needs at least 1). `token_class` is `cache_read`: a fence in re-sent history is read from the cache each turn. A row is written only in `on`, only when the provider reported usage; `shadow` writes no row (a would-have figure in a savings ledger reads as a saving) and keeps counters. |
| No prompt text on disk | The event `detail` holds counts only (fences, loops, skip reasons, characters). The memo is in memory and bounded. Nothing derived from a prompt is written to disk. |
| Dollars | The layer passes `tokens_avoided`, `token_class`, `model` and `basis` to `record_event` and never a price; `Metrics.record_layer_event` values them. No column, no schema change. |
| Kill switch and latency | `CHEAPER_LAYER_LOOP_UNROLL`, `CHEAPER_LAYERS_DISABLE`, header `x-cheaper-layers-off: loop_unroll`, and `x-cheaper-literal` (header or a comment in the fence) each tested. Section 4 has the cold latency; the seam reports `overhead_ms` from `layer_kit.timed`. A fault returns the caller's own body and is counted. |
| `temperature`, `ws_norm`, other layers | Not touched. |

## 7. What the layer does, what it does not, what is unverified

### 7.1 What it does (each line is a test in `test_loop_unroll.py`)

- `unroll(text)`: rewrites a `for` over `range(<int literals>)` or a literal tuple or list of at most 8 items into
  its body repeated, when the whole text gets shorter by `est_tokens`; every refusal in section 3 has a test paired
  with a control that is rewritten. A rewrite is checked by `ast.dump` equality against the original tree with
  exactly those loops expanded; a loop that fails the check is dropped and a good loop beside it is kept.
- The tests assert **expansion and a saving** (the spec asserts only expansion), that a 9-item loop is left alone
  and that the threshold is the only reason, that a 4-iteration loop with a long body is left alone because it
  grows, and the break-even grid against text built by hand (64 cases). Nine programs are run before and after and
  must leave the same variables.
- `run` / `pre_forward` / `post_usage`: `off` reads nothing; `shadow` counts and returns the caller's own body;
  `on` rewrites python fences in user text only (section 5), changing only the objects on the path to them. Counters
  only in the event `detail`. A ledger row only in `on`, with provider-reported usage, tokens and a basis, never a
  price. Kill switches, the literal marker, a fault, a foreign provider and a malformed body are each tested.
- **Differential fuzz** (`scripts/loop_unroll_fuzz.py`, 4,000 random programs, seeded): with the estimator inverted
  so growing loops are rewritten too, 1,353 were unrolled and 271 refused by the AST gate, and the variables and the
  exception type matched in every unrolled case. **Negative control:** with the gate switched off the same fuzz finds
  224 mismatches (`-1 ** 2`, `3.real`, `-''`), so it can fail. Python 3.11 reports wrong offsets for names inside
  f-strings, so a loop whose body uses its variable in an f-string is refused by the gate, never rewritten wrongly.

### 7.2 Results (observed 2026-12-21)

All pytest runs went through `heavy-run --local`; the CI figures are GitHub Actions on PR #85.

| Check | Command or run | Result |
|---|---|---|
| This layer's tests | `pytest cli/assets/gateway/tests/test_loop_unroll.py` at `e2befb7`, clean tree | **178 passed** in 0.26 s |
| Importers of `layer_kit` and `features` (30 files, found by grep) | one pytest call, same tree | 1,321 passed, 20 failed: 17 in `test_max_tokens_adapt.py` and 3 that depend on this Mac's home file (below) |
| Whole gateway suite in CI | run `50781210465` at `e2befb7` | 3,171 passed, 17 failed, 2 xfailed; **no failure in this layer's files or any importer** |
| Control for those 17 | CI run `50781282481` at `994464e` (the `origin/dev` commit this branch merged; no `loop_unroll` file in it) | 2,989 passed, 17 failed: **the same 17 test names, compared by name** |
| Mutation check | `scripts/loop_unroll_mutants.py` | **54 mutants, 54 killed, 0 survived** (control: the unmutated copy, 178 passed). The first run reported 20 survivors: 19 were my script cutting a test id at its first space, so a rule whose id has a space could never match, and 1 was real (the user-role check, hidden by the class gate because the fixture text did not classify as explain). Both are fixed; this is the second run |
| Differential fuzz | `scripts/loop_unroll_fuzz.py` | 4,000 programs, 0 mismatches; gate off: 224 |
| Ceiling | `scripts/loop_unroll_ceiling.py` | section 4; rerun on the merged tree: 132 files, 681 loops, 150 literal-bound, 1 would shrink, 0 unrolled |

- **The 17 are not this change.** They are `test_max_tokens_adapt.py::test_layer_mode_agrees_with_layer_kit_for_every_switch_combination[budget-...]`
  (16 ids) and `::test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`, and they fail
  identically in a CI run of a commit that does not contain this branch's files. Whether registering this layer in
  `LAYERS` changes them was checked by the same comparison: the names match one for one.
- **The 3 local-only failures** (`test_layers_endpoint.py::test_the_body_shape_and_defaults` and two in
  `test_more_layers_seam.py`) pass in CI at the same commit. Their assertion text shows `hoist` switched on, and
  `~/.cheaper/features.json` on this Mac holds `{"overrides": {"hoist": "on"}}`. Intervention, same tree: with that file the three ids fail (3 failed); with `CHEAPER_FEATURES_FILE` pointed at nothing they pass (3 passed). The file is the cause, not this change.
- **Not run:** the Playwright and CLI suites (CI ran them; they are not in this change's blast radius), and any
  Cypress.

### 7.3 What it does not do, and what is unverified

- **Nothing calls it.** No `apply_more` stage, no `app.py` edit; the `Feature` row has `wired=False`, so a switch for
  it is refused (`not_wired`). The wiring would be one stage right after `partial_eval`; it is not built because the
  measured ceiling is zero. Its only use is the shadow reach counter, and that needs the stage too.
- Unmeasured: how much Python reaches the gateway and in which block type; whether a model reading unrolled code
  edits it worse (the legibility cost); the real tokenizer's count (the estimator is chars / 3.5, deliberately high).
- Conservative on purpose, so the ceiling above is a lower bound for these rules only: any call in the body, any
  read of the loop variable elsewhere in its scope, nested loops. The `bound` column ignores all of them and is still
  6 characters.
- Boundary: no module on `origin/dev` expands loops or shares a parser. When `partial_eval` (PR #47) lands, this
  module should import its fence splitter instead of its own; until then the splitter here is private and small.
- The estimator rounds, so a saving of a few characters can fall either side of a token boundary depending on the
  text around the loop (`test_a_loop_whose_saving_vanishes...`). The answer is a pure function of the text, so it is
  stable; it is not a measurement.
