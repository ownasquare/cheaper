# finally_simplify (format-collapse set, layer 6): boundary doc, no layer built

Lane 6 of the batch in `2026-12-21-format-set-spec.md` section 6, read against `2026-12-21-format-set-survey.md`
(sections 3, 5, 7) and the lane rules. Written 2026-12-21. **observed** = a command's output I read in this lane;
**inferred** = reasoned, not run; **unverified** = not checked. A grep that matched nothing is written "my grep did not
match". Estimator: `layer_kit.est_tokens` (`int(chars / 3.5) + 1`), the only one in the tree, and deliberately high.

## 0. Result

**NO-GO for a layer. The measured ceiling is zero in this repository, in its whole history and in the third-party
packages on this machine, and 25 estimated tokens in 3.2 million in the standard library.** A `try` statement whose
`finally` does nothing (only `pass` and bare constants) is something people almost never write outside tests of
`finally` itself. Nothing was added to `cli/assets/gateway/app/`, `layer_kit.LAYERS`, `features.py` or `more_layers.py`.
The deliverable is this doc, a measurement helper (`scripts/finally_simplify_core.py`), a ceiling script
(`scripts/finally_simplify_ceiling.py`) and known-answer tests, as `fmt_simplify` and `method_extract` did.

Observed with `python3 -I scripts/finally_simplify_ceiling.py --repo --history --stdlib --stdlib-tests --site-packages
--ref 850833c43c4744df5c201f7239d00e86d6be27c5` (Python 3.11.0, 17 seconds in all):

| corpus | files | est tokens | try | with finally | no-op | rewritable | est tokens saved | share |
|---|---|---|---|---|---|---|---|---|
| this repo, tracked `.py` at the ref | 209 | 983,939 | 375 | 44 | **0** | 0 | 0 | 0 |
| its history: each distinct `.py` blob any non-merge commit added or changed | 466 | 3,088,520 | 1,647 (per blob) | 50 distinct | **0** | 0 | 0 | 0 |
| standard library, tests and idlelib skipped | 674 | 3,229,782 | 2,778 | 361 | **1** | 1 | 25 | 0.00077% |
| standard library with its test suite | 1,734 | 8,763,043 | 6,685 | 1,600 | 16 | 11 | 162 | 0.00185% |
| third-party packages (`site-packages`) | 709 | 2,546,613 | 1,554 | 125 | **0** | 0 | 0 | 0 |

History is 172 non-merge commits touching `.py`, 466 distinct blobs, 217 paths ever (independent cross-check with
`git rev-list`, `cut | sort -u` and `--name-only`: 172, 466, 217). Every `finally` in the repo and its history is of
kind `other` (calls such as `close()`): no constant assignment and no `return` either. "Rewritable" means an exact
rewrite exists; "saved" is `est_tokens(old statement) - est_tokens(new statement)` over the real rewritten text,
outermost site only (a site inside another is counted once).

## 1. What I read, and what I did not run

Read: the spec (sections 6 and 7), the survey, the lane rules, the `except_extract` doc, `except_extract.py` lines 1 to
150, `scripts/fmt_simplify_ceiling.py` (header, corpora, `main`) and `scripts/method_extract_ceiling.py` lines 1 to 100.
No session transcript or harness history was read (the brief forbids it), so **request-level prevalence is
unverified**: the corpora are source code, not traffic. Nothing here shows what share of gateway requests carries
Python at all.

## 2. Premise checks (spec 6 and survey section 5)

**"`except_extract` must already walk `ast.Try`; reuse its traversal": fails.** Observed: `grep -c -E
'ast\.Try|TryStar|finalbody'` on `except_extract.py` printed 0; the control, `grep -c ExceptHandler` on the same file
with the same quoting, printed 3. `find_handlers` walks `ast.ExceptHandler` nodes (line 107), so there is no `Try`
traversal to import. What I reused: its parse guards (`MAX_SOURCE_CHARS`, the lone-CR rule) and `layer_kit.est_tokens`.

**"`try_simplify` or `dead_branch` landed; import one": fails.** Observed: `git grep -l -E
'try_simplify|dead_branch|finally_simplify' origin/dev -- '*.py' '*.js'` at `a335078` printed nothing (the names are
in docs only); the control `git grep -l layer_kit origin/dev -- '*.py'` printed 79 files. So the `Try`-with-`finalbody`
walk in `finally_simplify_core.py` is the only one in the tree. It is one `ast.walk` over `ast.parse`, not a second
parser. If `try_simplify` lands, its `finally` rule is the `noop` tier and the two rewrites below; fold them in there.

**"A `try` with no handler becomes its de-indented body; a `finally` with `return`, `break` or `continue` is never
constant": holds, built in the helper and tested.** The tiers of a `finally` body (`classify_final`): `noop` (only
`pass` and bare constants: the one eligible tier), `flow` (`return`, `break`, `continue`, `raise`: 59 of 1,600 in the
stdlib-with-tests run), `const_assign` (`self._fp = None`: 135 sites, NOT eligible because it runs on the exception
path too) and `other`. Two rewrites: `drop_clause` (a handler exists: delete the `finally:` lines) and `unwrap` (no
handler: the body, one level out). `unwrap` is skipped, with a named reason and never rewritten, when dedenting could
change meaning: a string literal spanning lines (its value would change), a line indented less than the body, or a body
on the `try:` line.

**"The 50-token floor excludes most blocks": holds, more strongly than expected.** The `finally` clause alone is 8 to 15
tokens; it reaches 50 only at 172 characters (`est_tokens(171)` is 49, `est_tokens(172)` is 50). Read literally
("blocks under 50 tokens"), no constant `finally` ever qualifies: 0 of the 16 stdlib-with-tests sites. Read generously,
as the whole `try` statement, 7 of those 16 do.

**"A constant `finally` almost never appears: measure prevalence first": holds**, table in section 0.

**"JavaScript is the harness's language too": unverified.** No JS parser is in the tree; this is Python only, and no
JS `finally {}` count was made.

## 3. What the hits are, and why they do not generalise

- **The one production hit:** `multiprocessing/resource_tracker.py:233` (standard library): a `try` around an inner
  `try/except`, with `finally: pass`. The statement is 77 tokens, the clause 15; unwrapping saves 25 (observed).
- **The other 15 are tests of `finally` itself:** `test/test_sys_settrace.py` (9; I infer the `finally: pass`
  is there to produce line events for the tracer under test), `test_grammar.py` (2), `test_exceptions.py`, `test_raise.py`, `test_opcodes.py` and one
  `lib2to3` data file. Dropping them changes what those tests measure. Four are inline-body and are skipped.
- **A no-op `finally` is not free of effect.** Results are identical on the normal and the exception path (tested by
  running the original and the rewritten program on both). Line-trace events and coverage line counts plausibly
  are not (inferred; nine of the sites sit in the tracer's own test file). A bare `finally: pass` is also sometimes a stub where the cleanup is
  yet to be written, and the model reading it would lose that cue (inferred).

## 4. Decision, and what each build step becomes

No layer: the best case in any corpus here is 0.00185% of the tokens read, on code where the `finally` is the subject
under test, and the gateway cannot tell those requests apart. Kill switches, the `layer_kit.timed` p95, the `features.py`
row, the `LAYERS` name and the `more_layers` stage are **N/A, nothing is wired**; no request path changes in any mode.
Survey section 5 also leaves two things open for any rewrite of code the model quotes back: the exact-match edit hazard
(a harness edits by exact string on text the model copied from a `tool_result`, so a rewritten block can no longer
match) and the "original remains in the local cache" claim, which has no wire form because the model cannot ask for it.
Neither was tested here. **Decisions for the owner: none.**

## 5. Files and how to rerun

- `scripts/finally_simplify_core.py`: `classify_final`, `find_sites`, `chosen`, `rewrite_text`. Stdlib `ast` for
  positions only, exact line-span edits, never `ast.unparse`; never raises; CI is Python 3.11 (`end_lineno` needs 3.8,
  `ast.TryStar` 3.11).
- `scripts/finally_simplify_ceiling.py`: the corpora (`--repo`, `--history`, `--stdlib`, `--stdlib-tests`,
  `--site-packages`), `--ref`, `--json`, `--examples`. Reads source, writes nothing, runs none of it.
- `cli/assets/gateway/tests/test_finally_simplify_ceiling.py` (tiers, every skip reason, per-site token numbers worked
  by hand) and `test_finally_simplify_corpus.py` (original and rewritten programs behave the same on both paths,
  nesting converges in two passes, aggregation by hand, history dedupe on a throwaway git repository).

```
python3 -I scripts/finally_simplify_ceiling.py --repo --history --stdlib --stdlib-tests --site-packages --examples
```

## 6. Not measured, unverified

- Request-level prevalence (no transcripts read); JavaScript or TypeScript `finally {}`; any model-side effect of
  reading `finally: pass` or of its removal; the exact-match edit hazard (section 4).
- The stdlib, stdlib-with-tests and `site-packages` rows are machine-specific (Python 3.11.0 here); the repo and
  history rows are pinned to `850833c43c47` and reproduce anywhere.
- Parse cost per request and p95 were not measured because no layer exists.

## 7. Tests and mutation check

Not yet run when this section was written; the result is appended below.
