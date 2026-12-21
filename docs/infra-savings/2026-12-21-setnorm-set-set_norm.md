# set_norm (set-normalization set, layer 1): step zero, ceiling and verdict

Written 2026-12-21 by the `set-norm` lane (side session of the set-normalization dispatcher; worktree `set-norm`, branch
`wt/set-norm`). Spec: `2026-12-21-setnorm-set-spec.md` section 1. Survey: `2026-12-21-setnorm-set-survey.md` sections 3
to 5. Labels: **observed** = a command or a file read in this lane; **inferred** = reasoned, not run; **unverified** =
not checked. Code read at `origin/dev` `c3cf03a` (worktree base); the census re-run at `8df7ea355c33`.

## 1. Verdict

1. **Sorting is dropped.** It cannot remove a token (section 2, P1) and it is a behaviour risk (P3).
2. **Deduplication holds in principle and its ceiling is about zero.** Over every committed version of this repo's
   Python, 0 of 62 distinct set literals with 5 or more elements hold two identical elements; in the Python standard
   library proper, 0 of 70 hold one the library may remove. The one removable duplicate found anywhere is in setuptools,
   in this machine's `site-packages` (1 of 11 literals there): 9 bytes, about 2 tokens, in 9.0 MB. Set literals of 5 or
   more elements are only 0.04% to 0.1% of Python bytes, so even a literal one-fifth duplicate could save at most about
   0.02% of Python bytes (section 3).
3. **The layer stays off, unregistered and unwired.** What ships is the pure library `set_norm.py` (exact-span
   deduplication, shadow first, never raises), its tests, a census script and a mutation script, so the number can be
   re-measured on any corpus. No `apply_more` stage, no `app.py` change, and no `layer_kit.LAYERS` name or `features.py`
   row (section 5). Recommendation: leave `set_norm` off unless a measurement of real traffic, which this lane could not
   make (section 6), shows a share above the bound in section 3.

## 2. Premise checks

Each spec premise (spec section 1) and each survey item (section 5, item 1), with the evidence.

| # | Premise | Verdict | Evidence |
|---|---|---|---|
| P1 | "Unsorted elements add tokens" (1.1) | **fails** | A permutation of the same elements has the same characters and separators. The only token estimate in the gateway, `layer_kit.est_tokens` (`layer_kit.py:300`), is a function of the character count, so every permutation gets the same figure by construction (observed, read; a test pins it for all 120 orderings of five elements). A real tokenizer can differ by a token at a boundary; none exists in the gateway (`requirements.txt` lists fastapi, uvicorn, httpx, tzdata, pytest; `import tiktoken` raised `ModuleNotFoundError`), so that residue is **unverified** and not a saving anyone could claim. |
| P2 | "Duplicate elements add tokens" (1.1) | **holds, tiny** | A removed duplicate costs its text plus one separator: the one removable duplicate found is `"anyOf"` twice in a seven-element set, 9 bytes, about 2 tokens at chars/3.5 (an estimate, no tokenizer). |
| P3 | Sort "the remaining elements" (1.2) | **dropped; unsafe for sets of names** | Observed on CPython 3.11.0: `{a, b, c, d}` with names bound to 1, 9, 17, 25 iterated as `[1, 25, 9, 17]`, and `{d, c, b, a}` as `[25, 1, 17, 9]`: in this example a permutation changed iteration order. An all-constant literal did not (`[1, 17, 25, 9]` both ways; why is not established, inferred: CPython compiles it to a constant). Elements are evaluated in source order (`{f(3), f(1), f(2)}` ran `[3, 1, 2]`). Sorting is a behaviour change at least for sets of names and calls, bought for no saving. |
| P4 | What is sorting for? | **nothing found** | The only use is a canonical form for hashing. The memo is keyed by the hash of the block's own text, which needs none. Not built. |
| P5 | "The original set remains in the local cache" (1.2) | **fails as a recovery path** | The model cannot ask a proxy for anything, so a cached original cannot be fetched. The only copy kept is a bounded in-memory memo of the result: a measurement aid and what keeps the output identical every turn. Nothing derived from a prompt goes to disk (the owner's question on prompts on disk is open). |
| P6 | "Skip sets under 5 elements" (1.3) | **holds** | Kept at 5. At 2 the repo census is still 0 (173 history literals), and the only extra hits in the corpora are `{1, 1}` and `{'o','o'}` in CPython's own tests (`test_peepholer.py` bug 11510, `test_genericpath.py`): duplicates written on purpose, which deduplication would defeat (observed, read). |
| P7 | "Content marked as order-sensitive" (1.3) | **moot** | Nothing is sorted. The survey's full-fidelity marker `x-cheaper-literal` is in no gateway code on `origin/dev` (observed: `git grep` over `cli` and `scripts` found none; it appears in docs only). `pre_forward` honours it when present, so a later marker needs no change here. |
| P8 | "Dedupe by value" | **rejected; by syntax tree** | `1`, `1.0` and `True` are one element at runtime and three pieces of text. Elements are equal only when `ast.dump` of the two nodes is equal. **0** sets in any corpus held two elements equal by value and different as text, so the safeguard costs nothing measurable; a test pins it. |
| P9 | Mixed element types | **no sort, no question** | Survivors keep source order (a test pins it). |
| P10 | "A dict `{}` is not a set" | **holds** | `ast.Dict` is a different node. A test feeds duplicate dict keys, an empty `{}`, `set([...])` and a set comprehension and checks nothing changes. |
| P11 | Step zero: set-handling path and insertion point (spec section 0) | **none exists** | No gateway module touches an `ast.Set`: `git grep -c -E "ast\.(parse\|Set)"` over `cli/assets/gateway/app` matched 0 files on `origin/dev` `8cf4058`; the same-shaped control `lk\.(timed\|header)` matched 6. `more_layers.apply_more` has no stage that rewrites existing text (read: hoist and delta place `cache_control`, budget appends a sentence, prefetch observes), so the first rewriting stage is new ground. The natural slot is a body stage after `slice_simplify` and before `env_collapse` (survey order). Not wired here. |
| P12 | Minimum Python | **3.9** | `Dockerfile` is `python:3.11-slim`; `zoneinfo` (`periods.py`) needs 3.9; `end_lineno`, which the edits use, needs 3.8. Tests ran on 3.11.0 only. |
| P13 | "Logged with tokens saved" (1.3) | **holds, as an estimate** | The `LayerEvent` carries `est_tokens_avoided` with `est_basis="chars_over_3.5_no_tokenizer"`, counts only, no text. In shadow it is "would have saved", never a measurement. |
| P14 | Spec section 7: "local and immediately measurable" | **holds** | It was measured (section 3); the answer is near zero. |
| P15 | p95 added under 200 ms (spec 8) | **holds, with a stated bound** | Section 5. |
| P16 | Which text is code | **python-tagged fences only** | Text with no fence is not guessed at: `t = {1, 2, 2, 3, 4, 5}` is also a Lua array, where the repeat is data. A pasted, unfenced Python set is missed; at this ceiling that costs nothing. |

## 3. The ceiling, measured

`scripts/set_norm_census.py` (added here) parses every Python source in a corpus with `ast` and runs the library's own
scanner over each set literal. It prints counts, sizes and hashes only; a literal that repeats across file versions is
counted once (hash of its AST). Run in this worktree on 2026-12-21 against `origin/dev` `8df7ea355c33`:

```bash
python3 scripts/set_norm_census.py --ref origin/dev --stdlib --site-packages --roundtrip --json
python3 scripts/set_norm_census.py --ref origin/dev --stdlib --site-packages --json --min-elements 2
```

| observed | repo tree at `origin/dev` | repo history (every committed `.py` blob in every ref of the clone) | standard library proper | this machine's `site-packages` (varies per machine) |
|---|---|---|---|---|
| Python files, bytes | 121; 2,210,229 | 690 distinct blobs; 17,411,080 | 1,741 (1 unparsed); 30,715,178 | 709; 8,975,848 |
| set literals (occurrences / distinct) | 96 / 81 | 710 / 227 | 785 / 505 | 93 / 66 |
| distinct with 5 or more elements | 22 | 62 | 70 | 11 |
| bytes those occupy, share of all Python bytes | 2,214 (0.100%) | 6,422 (0.037%) | 15,378 (0.050%) | 5,790 (0.065%) |
| of those, holding two identical elements | **0** | **0** | 1, of a class never removed | 1, removable |
| removable duplicates: count, bytes, estimated tokens | 0, 0, 0 | 0, 0, 0 | 0, 0, 0 | 1, 9, 2 |
| equal by value, different as text (`1` and `1.0`) | 0 | 0 | 0 | 0 |

With the threshold at 2 (`--min-elements 2`) the repo is still 0 (66 distinct literals in the tree, 173 in the history);
the standard library proper gains 2 removable (7 bytes, about 2 tokens), the deliberate test inputs of P6. The one
removable literal with 5 or more elements is `_NEED_DETAILS = {"anyOf", "oneOf", "anyOf", ...}` in setuptools'
`_validate_pyproject/error_reporting.py:27`, a copy-paste slip. The identical pair in the standard library's 5-element
set (`test_statistics.py:3000`) is an element class the library never removes. **The instrument was checked both ways:**
a planted duplicate is found (a three-file control reported 1 removable, 2 bytes) and a real one was found in the wild.
`--roundtrip` plants a second copy of the first element in every real set literal of 5 or more elements in the tree and
requires the original text back byte for byte: 17 literals, 15 planted and restored, 2 not plantable (first element not
a literal, or a parenthesised last element), **0 failed**; 8 files over the per-block size bound were skipped.

**Bound.** 0 of 62 history literals gives a 95% upper bound of 3/62 = 4.8% of literals of 5 or more elements (rule of
three, an approximation); pooled with the standard library proper, 0 of 132 gives 2.3%; the tree alone, 0 of 22, 13.6%.
Independent of prevalence: literals of 5 or more elements are 0.037% to 0.100% of Python bytes, so a layer that removed
one fifth of every one of them, which no measured corpus comes near, would save at most about 0.02% of Python bytes.
**Not in the bound:** how much of real input is Python in user text or `system` (unmeasured: the `decisions` table holds
token counts, tier, model, status, cache split, session and request id, no content, `metrics.py:495-530`), and any change
in a model's behaviour. Both corpora are cleaner than user code may be: the repo history is a Python gateway written in a
few weeks, the standard library is mature.

## 4. The quote-back hazard (survey section 5)

- **What fails.** The model copies `old_string` from what it was shown. If a set literal in its view lacks a duplicate
  that the file on disk has, an exact-match edit whose `old_string` spans that literal fails, and the retry costs more
  than the 2 tokens saved. Separately, a user who pastes a set and asks why it holds a duplicate is asking about the
  thing the layer removes (inferred; nobody was asked).
- **Where v1 acts.** User `text` and `system` text in a python-tagged fence only, never a `tool_result`. A file read
  arrives in a `tool_result`, so the main source of code is out of scope by construction and the layer is inert on it.
  That narrows the hazard, it does not remove it: code a user pastes into a message usually mirrors a file on disk too,
  so an edit that spans a deduplicated literal can still fail (unmeasured).
- **Line-number prefixes.** File reads here carry `N<TAB>code` (observed: this lane's own Read results). Such text does
  not parse as Python (a leading number and tab is a `SyntaxError`), so even inside a python fence the library returns it
  unchanged, counted `skipped.parse`; a test pins it. Handling it would need strip, edit and restore, with the original
  line numbers kept on the surviving lines or every later line reference shifts. Not built: section 3 does not pay for it.
- **Not measured, deliberately.** The survey asks for a shadow count of later `tool_use` inputs that contain text that
  exists only in the original. It needs real traffic (no raw transcripts were used), and with a ceiling this low the
  hazard has nothing to protect. If a measurement of real traffic ever finds a share worth chasing, that instrument is
  the first thing to build; the library already keeps the removed spans' sizes, never their text.

## 5. What ships, why nothing is registered, and the latency

Shipped: `cli/assets/gateway/app/set_norm.py`, `cli/assets/gateway/tests/test_set_norm.py`,
`scripts/set_norm_census.py`, `scripts/set_norm_mutants.py`, this doc. Design points, each pinned by a named test:
`ast` supplies positions only and the text is edited as exact byte spans (never `ast.unparse`); a duplicate is cut with
the separator in front of it; a set with a comment, a parenthesised duplicate, a continuation or an element class other
than literal, name or dotted attribute is skipped; every edited set is re-parsed and compared by `ast.dump` with the
original minus the removed elements, and the whole block is re-parsed; any fault returns the caller's text; the result is
a pure function of the block (memoized by content hash, bounded by entries and characters) so the provider's cached prefix
does not move between turns; shadow records counts and an estimate with its basis and never changes the body; only
python-tagged fences in `system` and user `text` blocks are read.

**Not done on purpose (lane step 5(d)): no `layer_kit.LAYERS` name, no `features.py` row, no `apply_more` stage.** The
name breaks pinned tests (`test_layer_kit.py:30-31`, `test_features.py:53` and `:58`, `test_layers_endpoint.py:61`;
observed with `git grep` on `origin/dev` `62af9e4`); `max_tokens_adapt.py:46` made the same call; a `Feature` row would put
an admin switch in front of a layer measured at about zero. **Consequence:** `set_norm` is not in `layer_kit.LAYERS`, so
on this branch `pre_forward` returns `(body, None)` under every setting. The mode, kill-switch and event tests pass only
because their fixture adds the name to `lk.LAYERS` for the length of each test. Whoever wires it adds the name, a `Feature`
row (`wired=False`) and the registry-derived versions of those pinned tests in one small commit.

**Latency (spec 8: p95 added under 200 ms), observed.** `layer_kit.timed` around `process_body`, real gateway source files
wrapped as ```python fences in user messages, 15 runs per row, CPython 3.11.0 on arm64, machine load average about 15.

| request body | cold (memo emptied), p50 / p95 | warm (memo hit), p50 / p95 |
|---|---|---|
| 3 fenced blocks, 48,191 characters | 6.6 / 7.1 ms | 0.07 / 0.09 ms |
| 10 blocks, 124,433 characters | 18.0 / 23.3 ms | 0.14 / 0.18 ms |
| 40 blocks, 608,095 characters | 89.1 / 92.2 ms | 0.64 / 0.81 ms |
| one block of 53,581 characters (the bound is 60,000) | 5.6 / 6.9 ms | not measured |
| 40 prose messages of about 18,000 characters with braces and commas, no code | 6.9 ms p95 | 1.2 ms p95 |

The cost is linear, about 0.15 ms per 1,000 characters of new fenced Python, and there is **no per-request cap**: by
extrapolation (inferred, not run) a single request carrying about 1.3 million new characters of fenced Python reaches
200 ms cold, and every later turn is a memo hit. The only bound is per block (60,000 characters, skipped above it). A
request-wide budget would make a block's output depend on its position and move the cached prefix, which costs more than
it saves. The bodies are synthetic (real source, not real conversations), the machine was loaded, and nothing was run
through the gateway.

## 6. Not measured, not verified

Real traffic: the share of input that is Python in user text or `system`, the rate of sets with duplicates in users' own
code, any effect on a model's answers or edits. Any real tokenizer count (`chars/3.5` is the gateway's own estimate,
`layer_kit.est_tokens`). Python other than 3.11.0. Any language other than Python (no JS or TS parser is in the tree; a
JavaScript `new Set([...])` is out of scope). Latency beyond the sizes in section 5. The cache effect of toggling the mode
mid-session: a block that was sent once unedited and is then edited moves the prefix once (inferred). CI on this branch
(on the PR and the board row, not in this doc).

## 7. Boundaries with sibling layers (reuse only what has landed)

| Sibling | Boundary |
|---|---|
| `dict_norm` (PR #39, boundary doc) | Dict literals. Its row reports 0 duplicate keys in 6,571 literals and 0 gain from sorting; the sort arithmetic carries over here. A dict is `ast.Dict`, never touched. |
| `set_add_collapse` (dict-update set) | Statements `s.add(x); s.add(y)`, a different node; its survey says layer 1 owns the finder and it imports it. This library is a literal edit with no run-finder and exports nothing it needs. |
| `array_trunc` | JSON arrays in `tool_result`, not Python sets. |
| `tokenizer_norm` (PR #34), whitespace and `dup_line` | They normalise whitespace or collapse duplicate lines blindly. A duplicated element on its own line is also a duplicate line; this is the AST-aware version of the same cut. |
| `partial_eval`, `const_fold` (PR #47) | They fold constant expressions; this removes a repeated element. No shared code. |
| `slice_simplify`, `env_collapse`, `except_extract` (this set) | Same rule for Python edits (positions from `ast`, exact-span edits). Each lane copied about 30 lines; nothing here is imported by them. |

## 8. Results

Observed, 2026-12-21, through heavy-run `--local` on this Mac, CPython 3.11.0, gateway tests selected by explicit path.

| check | result |
|---|---|
| `tests/test_set_norm.py`, the unmutated control that `set_norm_mutants.py` runs first | **38 passed in 0.80 s** (suites 1, tests 38, the file named in the output) |
| mutation check, `scripts/set_norm_mutants.py` | **21 of 21** one-line mutants killed, each by the test named for it. The first run killed 17 of 19: `verify_off` survived (my stub made the wrong edit fail to parse, so the tree comparison was never read) and `threshold_removed` was aimed at a guard another line made redundant. A test now feeds a wrong edit that still parses, and the mutant targets the guard whose result is observable. |
| seeded random-layout test (600 layouts, in the suite) | passes. The same generator run 6,000 times in a scratch loop: 5,580 sets cut (16,575 duplicates), every result equal to the expected tree, the 420 sets with no duplicate unchanged; with the offset function deliberately off by one the same check fails on all 5,580. |
| `set_norm_census.py --roundtrip` on the tree at `origin/dev` | 15 of 15 planted duplicates cut back out byte for byte (section 3) |
| files changed outside this PR's five new files | none (`git diff --name-status` against the merge base: five `A`, no `M`). Nothing imports `set_norm` but its test and the census script (`git grep`, control `import layer_kit` matched 10 files). So no other gateway suite is in this change's blast radius, and none was run; CI runs the whole gateway suite on the PR and its result is on the PR and the board row. |

Not run: any test with the layer wired (it is not), any Python other than 3.11.0, any real provider.
