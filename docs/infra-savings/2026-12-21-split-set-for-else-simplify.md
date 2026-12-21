# for_else_simplify: boundary doc and measured ceiling (no code)

Written 2026-12-21 on `origin/dev` `b74e81c`. Spec: `2026-12-21-split-set-spec.md` section 6. Survey:
`2026-12-21-split-set-survey.md` sections 3 and 5 (item 6). Lane rules: `2026-12-21-setnorm-set-lane-rules.md`.
**observed** means I read or ran it in this session; **inferred** means I did not check it. A grep that matched nothing
is written "my grep did not match".

## Result

No `for_else_simplify.py` is built. Section 6.1's premise fails: a `for ... else` is not a two-way branch, so there is
usually no untaken branch to remove (section 1). Where the spec's mechanism does apply, it finds **0 sites** in this
repo's Python and its history. Across 1,734 stdlib files and 709 site-packages files it applies to 6 of 11,943 loops
(4 distinct), and two of those are one language-conformance test copied twice. The ceiling is **0.0004% of Python
tokens**, or 0.0001% after the spec's own 70-token floor. Nothing is wired, no `Feature` row or `LAYERS` name is added,
and no code or test file is written. The deliverable is this doc, a board row and `LANE DONE`.

## 1. What a for-else does (observed)

Source: the Python Language Reference, "The for statement"
(`https://docs.python.org/3/reference/compound_stmts.html#the-for-statement`). I read the 3.11.0 text shipped with the
interpreter (`python3 -m pydoc for`, same section), not the web page. In my words: the `else` suite runs when the
iterator is **exhausted**, so it also runs when the iterable is empty. A `break` in the loop suite ends the loop **without**
running it. A `continue` moves on to the next item, or to the `else` when none is left.

| Shape | What the reference gives | Spec mechanism | Loops found (stdlib + site-packages) |
|---|---|---|---|
| **A** empty literal iterable | body never runs, `else` always runs | keep the `else` body, drop the rest | 2 (one test, copied twice) |
| **B** non-empty literal, no `break` | body, then `else`, always | **nothing is untaken**: only the `else:` keyword goes | 4 (3 distinct; one is vendored twice) |
| **C** `break` guarded by a constant | a false guard leaves B, a true guard makes the `else` dead | belongs to the `if` analyzer | 0 |
| **E** non-empty literal, unguarded `break`, no `continue` | the `else` is dead | the one true "untaken branch" | 0 |
| **D** everything else (data-dependent `break`, a name as iterable) | `else` is a real fallback | skipped by the spec's own guardrail | 221 of 227 |

I executed the shapes on Python 3.11.0 (`semantics_check.py`): an empty literal ran only the `else`; three items ran the
body three times and then the `else`; a `break` skipped it. Dropping the `else:` and dedenting its suite gave **identical
results** in all four modes (none, `continue`, `return`, `raise`). The same rewrite on a loop **with** a `break` differed,
and the script requires that mismatch (the control that shows the harness can fail). So B is sound, but it saves one
keyword, and the spec's phrase "the model must re-evaluate a decision that is already known" does not describe it.

## 2. Boundary against the siblings (observed)

| Spec 6 item | Earlier spec | Verdict |
|---|---|---|
| 6.1 a constant loop keeps the `for-else` syntax and an untaken branch | `loop_unroll`, fragment-set spec 1.2: loops "whose iteration count is a small compile-time constant (default threshold: 8)" are expanded in place | a literal iterable is its ground; the `else` is the tail after the unrolled body |
| 6.2 keep the taken branch, drop the syntax and the other branch | `dead_branch` section 1 (branches "never entered under the visible control flow"), `cf_flatten` 5.2 (`if`), `partial_eval` 1.2 (dead branches "replaced with their results") | same mechanism; shape A is a never-entered body |
| 6.3 skip non-constant loops and blocks under 70 tokens | floors: `ternary_flat` 40, `try_simplify` 60, `bool_simplify` 80, `cf_flatten` 100, `dead_branch` 150, `partial_eval` 500 | same test, one more floor |
| "the original remains in the local cache" | survey section 5: the gateway runs no tool loop, so the model cannot ask a proxy for it | an in-memory measurement aid, never on disk; no wire form |

- **No analyzer has landed (observed).** `git grep -n -i -E` for `partial_eval|dead_branch|for_else|const_fold|cf_flatten|loop_unroll|ternary_flat|try_simplify|bool_simplify`
  over `cli/assets/gateway` and `cli/src` at `db770c1` did not match; a positive control on `layer_kit.py` matched.
  Repeated on the tip when the PR opened, `b74e81c`: it did not match again, a `more_layers` control matched `app.py` and
  `max_tokens_adapt.py`, and `git ls-tree` of `cli/assets/gateway/app/` lists none of `partial_eval`, `dead_branch`,
  `const_fold`, `cf_flatten`, `loop_unroll`, `ternary_flat`, `try_simplify`, `bool_simplify`, `for_else_simplify` or `dead_code`.
- **No sibling code touches a `For` node (observed).** Over 224 local and `origin` ref tips, `git grep -n -E 'ast\.(For|AsyncFor)|visit_For|\.orelse'`
  in `cli/assets/gateway/app/*.py` printed one line, `dead_code.py:108`, which tests `.orelse` on an `ast.If`. Control: the
  same loop with `ast\.parse` lists `partial_eval.py`, `dead_code.py` and `ast_diff.py`. `loop_unroll` exists as a spec only.
  My first version of this sweep printed nothing for the control either, because zsh does not word-split `$refs`; I
  discarded it and re-ran it with a `while read` loop. Untracked files in sibling worktrees are not seen by it.

## 3. Ceiling (observed)

**Method.** Stdlib `ast` over source text only; nothing executed. A for-else is classed A to E by the reference rules
above. A `break` inside `try`, `except` or `try/else` counts as guarded, and so does one in a loop that also has a
`continue`. Saving for A is the whole loop minus its dedented `else` body; for B it is the `else:` line plus a 4-column
dedent. Tokens are chars / 3.5 (`layer_kit.est_tokens`, "deliberately high"). The 70-token floor is
`int(chars / 3.5) + 1 >= 70`, so **242 characters**, not the survey's "about 245".

| Corpus | Files; est. tokens | `For` | for-else (distinct) | Literal iterable | A / B / C / E / D | No `break`, any iterable (at the floor) |
|---|---|---|---|---|---|---|
| This repo at `b74e81c` | 106; 574,572 | 549 | 3 (3) | 0 | 0 / 0 / 0 / 0 / 3 | 0 (0) |
| This repo, 528 distinct `.py` blobs on all refs | n/a | 3,925 | 46 (5) | 0 | 0 / 0 / 0 / 0 / 46 | 0 (0) |
| CPython 3.11.0 stdlib with tests, site-packages excluded | 1,734; 8,765,621 | 9,668 | 165 (157) | 24 | 2 / 2 / 0 / 0 / 161 | 28 (13) |
| site-packages on this machine (pip, setuptools, others) | 709; 2,546,187 | 2,275 | 62 (42) | 2 | 0 / 2 / 0 / 0 / 60 | 14 (12) |

- **The repo has three for-else loops** (`router.py:875`, `:1005`, `:1314`). I read each loop up to its `break` (and, for
  `:1005` and `:1314`, its `else:` line, not the `else` body): all walk `TIERS[...][::-1]` and `break` at the first
  affordable tier. Inferred: the `else` is the "none affordable" fallback. Class D.
- **A is a conformance test.** `test/test_grammar.py:1327` and `lib2to3/tests/data/py3_test_grammar.py:580` are the same
  `for i, j, k in (): pass` / `else: pass` pair. It tests exactly that the `else` runs on an empty iterable, and its 51
  characters are 15 est. tokens, under the floor. Rewriting it would remove what it tests.
- **B is a search with a fallback.** `distutils/command/build_ext.py:627` (found twice: setuptools vendors the loop at
  `_distutils/command/build_ext.py:652`), `test/test_subprocess.py:1751` and `pip/_vendor/pygments/formatters/img.py:152`.
  Each body calls `os.path`, `getgrnam` or the registry and leaves by `return`, so none is "constant" in the spec's sense.
  Only the last two reach the floor (98 and 151 est. tokens; the distutils loop is 68). They save 14 and 30 characters.
- **Savings, spec mechanism (A + B + C + E).** 160 characters over the three corpora, about 46 est. tokens, **0.0004%** of
  11,886,380. At the 70-token floor: 44 characters, 13 tokens, **0.0001%**.
- **Broadest reading** (drop `else:` from every no-break for-else, any iterable, which the spec's "skip non-constant
  loops" guardrail would not allow): 860 characters, 246 tokens, **0.0021%**; at the floor 538 characters, 154 tokens,
  0.0013%. Even 10x on every figure stays under 0.03%.
- **Why it is this small (inferred).** A for-else usually means "none of them matched", and its `break` or `return`
  depends on data. Observed: 221 of 227 for-else loops in the two outside corpora (97%) and 3 of 3 here have that shape
  and are skipped by the spec's own guardrail.

**Controls.** `for_else_ceiling.py --selftest` runs 13 fixtures (each of A to E, a `range(0)` iterable, a nested loop's
`break`, a retry loop with `break` inside `try`, a `continue` before the `break`, no `else`) and passes. Six mutants each
turn named fixtures red: empty never recognized (A), constant guard never recognized (C), nested `break` counted as the
outer loop's, unguarded break never recognized (E), `try` treated as unguarded, `continue` ignored. **A correction I made:**
my first classifier called six stdlib loops "non-empty literal with an unguarded break" (E). I read all six
(`idlelib/pyshell.py:450`, `idlelib/run.py:188`, `multiprocessing/synchronize.py:55`, `platform.py:282`,
`test/test_asyncio/test_base_events.py:2005`, `test/test_re.py:1678`). Each is a retry or search loop whose `break` sits in
a `try` or follows a `continue`, so its `else` is live. The last two mutants and fixtures exist because of that.

## 4. Survey section 5, item 6 (verdict per check)

| Check | Verdict |
|---|---|
| A for-else is not a two-way branch; `else` runs on exhaustion and on an empty iterable | **holds**, by the reference and by execution (section 1) |
| The mechanism applies only to an empty literal iterable or a constant-guarded `break` | **holds**, plus the unguarded-break case E; loops found: 2, 0, 0 |
| Count `For` nodes with an `orelse` and those with a literal iterable; expect near zero | **holds**: 3 in this repo (0 literal); history 46 (5 distinct, 0 literal). The literal-iterable cases are in the stdlib (24 of 165) and site-packages (2 of 62), where 6 are shapes A and B and the other 20 have a `break` that is not constant |
| Import the analyzer from `partial_eval` or `dead_branch`; never write a second | **no analyzer exists**, so none is imported and none is written; this lane measures and rewrites nothing |
| 70-token floor is about 245 characters | **242**; it leaves 2 of the 6 touchable loops (savings 14 and 30 characters) |
| Code the model must quote back (survey section 5, across 1, 2, 4, 6) | **inferred hazard**, not measured: dropping `else:` and dedenting makes the text differ from the file, and a later exact-match `old_string` that includes `else:` would miss. The saving is 4 to 9 est. tokens per loop. Not measured: how often a later `tool_use` quotes such a line |
| "The original remains in the local cache" | no wire form; see section 2 |

## 5. Recommendation (not applied; the dispatcher's and the owner's call)

Close the lane. Survey section 7, decision 2 (fold the constant-evaluation layers into one analyzer thread) is
supported: for-else adds exactly one `For` case, "empty literal iterable: replace the loop with its `else` body", and it has
no real site outside a conformance test. I would not add B (a dedent for 4 to 9 tokens, with the edit hazard). A constant-guarded
`break` needs no new code: once the `if` analyzer folds `if False: break` the loop is a B. The layer stays unregistered.

## 6. Not verified

- **Real traffic.** Nothing is wired, no shadow numbers exist, and no transcript was read. How much Python reaches the
  gateway outside a `tool_result` is unmeasured. The corpora are source repositories, not prompts.
- **Real tokens and dollars.** Tokens are `est_tokens` (chars / 3.5); cache-read pricing on later turns was not measured.
- **`while ... else`** is outside the spec and not classified (26 stdlib, 7 site-packages). **Other languages** were not
  measured: `for ... else` is a Python form, but I did not survey JS, Go or Rust.
- **Seven stdlib files did not parse** and are not in the counts: five `lib2to3/tests/data` files, `test/bad_coding2.py`
  and `test/badsyntax_3131.py`. Their contents were not read. The all-refs blob count moved 519, 521, 525, 526, 528 across
  my runs as sibling branches committed; the table shows the last run, and the for-else counts were identical in every run.
- **Sibling branches.** Branch-tip search only; uncommitted files in sibling worktrees were not read.
- **The online reference page** was not fetched; I cite its URL and read the 3.11.0 text of the same section.
- **Scripts and outputs** are in the shared notes folder `side-session-notes/local_76047597-43a6-463f-9fb8-881050865d91/for-else-ceiling/`,
  outside the repo, and are not committed: `for_else_ceiling.py` (`--selftest`, `--mutant NAME`, `--repo R --ref REF --stdlib --site`),
  `list_touchable.py`, `semantics_check.py` and their outputs. Run the main one as
  `python3 -I for_else_ceiling.py --repo <CHEAPER-CHECKOUT> --ref <SHA> --stdlib --site`.
