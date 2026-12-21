# split_collapse: boundary doc and measured ceiling (no code)

Written 2026-12-21 on `origin/dev` `d7d9979`. Spec: `2026-12-21-split-set-spec.md` section 1. Survey:
`2026-12-21-split-set-survey.md` sections 3 and 5 (item 1). **observed** means I read it or ran it in this session;
**inferred** means I did not check it.

## Result

No `split_collapse.py` is built. Under the spec's own gate (a chain of three or more splits whose arguments are pure)
**0 chains were found in four corpora, about 8.7 million estimated tokens of Python** (section 2; the blob row re-counts versions of the same files and the tracked row is part of it, so the distinct Python is nearer 6.4 million: the tracked, stdlib and pip rows). The one shape a
rewriter could turn into a literal, a chain rooted in a string literal, was found 15 times, every time a single
`.split()` and never a chain. The layer has no input, so nothing is wired, no `Feature` row or `LAYERS` name is added and
no PR carries code. The deliverable is this doc, a board row and `LANE DONE`.

## 1. The shape (observed definitions)

**One sentence.** A split chain is a Python expression with three or more `str.split` or `str.rsplit` calls nested
through each call's receiver, with subscripts allowed between them, as in `R.split(a)[i].split(b)[j].split(c)[k]`.
**Pure** means the root `R` is a string literal and every separator and index is a literal. Only a pure chain has a value
the rewriter could emit as "a single split literal"; with a name at the root (`s.split(",")`) the value is unknown when
the text is rewritten, so there is nothing to emit.

The spec's other possible reading, several `s.split(...)` calls on one name in one scope (a **fan-out**), also has no
emittable result: three different separators give three different values. A fan-out repeating the same separator is
`method_collapse`'s ground (section 4). I counted fan-outs and chains separately.

**Outside the definition, not measured.** A string method between two splits (`s.split(a)[0].strip().split(b)`) breaks a
chain here, and a literal behind `.strip()` or in parentheses is rooted in `other`. The loose regex found no extra
single-line case, but multi-line ones were not checked, and the `root=other` bucket (6 repo, 60 stdlib, 57 pip chains)
was not opened, so the 15 literal-rooted splits below are a floor. The headline survives: the only chain of depth 3
anywhere is rooted in a name, and the regex count of lines with three splits agrees (1, 0, 0).

## 2. How often it occurs (observed)

**Method.** Stdlib `ast` on CPython 3.11.0. Maximal chains only (an inner split is not counted twice). A chain is scored
as the whole expression including the subscripts that wrap it, with the value computed by a restricted evaluator that
accepts only string literals, literal arguments and literal indexes. Size is `layer_kit.est_tokens`
(3.5 characters per token, "deliberately high"). A chain inside an f-string is excluded (3.11 reports wrong positions there).
Corpora: this repo's tracked Python at `d7d9979`; every distinct `.py` blob reachable from `origin/dev` (sibling lanes'
unmerged branches excluded; my first run used `--all` and I reran it pinned); the CPython stdlib without `test`
directories; pip, setuptools and pkg_resources in site-packages (vendored copies included). No transcript was read.

| Corpus | Files; est. tokens | Maximal chains (depth 1 / 2 / 3+) | Pure chains | **Pure and depth 3+ (eligible)** | Fan-out groups, 3+ calls (3+ distinct separators) |
|---|---|---|---|---|---|
| This repo, tracked | 106; 574,683 | 26 (23 / 2 / 1) | 0 | **0** | 1 (0) |
| This repo, all blobs on `origin/dev` | 306; 2,929,742 | 148 (140 / 7 / 1) | 0 | **0** | 2 (0) |
| CPython 3.11 stdlib | 674; 3,229,801 | 494 (494 / 0 / 0) | 6, all depth 1 | **0** | 4 (2) |
| pip, setuptools, pkg_resources | 707; 2,562,765 | 517 (516 / 1 / 0) | 9 (7 unique spans), all depth 1 | **0** | 1 (0) |

**Controls.**

- A self-test of 5 shape cases plus the evaluation check (`--selftest`). **It caught a real bug in my instrument**: the first
  version scored the outer `split` call and left off the trailing subscript, so `'a'.split(',')[3]` looked pure. It was
  fixed and the case now reads not pure. No other mutant of the instrument was written.
- An independent regex scan (a different instrument) agrees on depth: chains of two or more directly nested splits are
  3 lines in this repo, 0 in the stdlib and 1 in pip (`pip/_internal/models/link.py:411`), the same counts as the AST
  (3, 0, 1), and `git log -p origin/dev` over 45,092 added `.py` lines finds 3 such lines (I did not compare their text).
- Reconciled by line: the regex's 15 literal-receiver lines that fall inside an AST chain all match, and **no AST chain
  was missed by the regex**. Its 18 other lines are doctests, docstrings and `pydoc_data` text, not code.
- No `root=str, pure=False` chain exists in any corpus, so no literal chain was hidden by a failed evaluation or an f-string.
- No file holds three literal-rooted splits (at most 2, two different literals in `email/contentmanager.py`), and this
  repo holds none, so a fan-out on a literal receiver cannot reach three either.

**Caveats that make the table an upper bound.** `.split` is matched on any receiver, so `re.split`, `os.path.split` and
`shlex.split` count as chains unless the root is in a short module list I used (35 stdlib and 55 pip chains were moved to
a separate `module` bucket; others may remain in `name`). Vendored copies repeat: the pip row's 9 pure chains include one
`pyparsing` line three times.

**The deeper chains that do exist (this repo, all at the root `name`).** `fingerprints_meta.py:201`,
`s = s.split(":", 1)[0].rsplit("/", 1)[-1]`, strips a model id at run time. `test_periods_tzdb.py:174`,
`l.split("=")[0].split(">")[0].split("<")[0].strip()`, parses a requirement line from a file. `test_reporting.py:1199`,
`html.split('type="application/json">')[1].split("</script>")[0]`, cuts a payload out of a response. Each parses a value
that exists only at run time. That is the shape the spec's problem statement describes, and it is the shape that cannot
be collapsed.

## 3. The sign (observed fixtures; real-code sign is unmeasured)

- A subscripted chain on a literal **shrinks sharply**: `"a:b,c:d|e:f".split("|")[0].split(",")[1].split(":")[0]` is 55
  characters (16 est. tokens) and its value `'c'` is 3 characters (1 token). So the eligible shape would save tokens if
  it occurred. **Frequency, not sign, ends this layer.**
- An unsubscripted split on a literal **does not shrink**: `'a,b,c,d'.split(',')` is 20 characters and its value
  `['a', 'b', 'c', 'd']` is 20; eight 5-to-7-letter words are 58 characters and 70. The survey's expectation that a
  result literal is usually longer holds for this shape.
- In real code (the 15 literal-rooted splits, all depth 1) 4 shrink, 1 is level and 10 grow. The only meaningful gain,
  8 est. tokens, is one `pyparsing` line (`""" ...whitespace... """.split()`), and it comes from indentation inside a
  triple-quoted literal, not from split semantics; it exists three times because three packages vendor it. Unique
  savings: **9 est. tokens of the about 5.8 million in the stdlib and pip rows (0.00016%)**; the two repo rows hold no pure chain.
- This is yield per token of Python source, not a share of traffic. How much Python reaches the gateway outside
  `tool_result` is not measurable here.

## 4. Boundary against the sibling layers (none has landed on `origin/dev`)

`git grep -n -i -E 'split_collapse|partial_eval|const_fold|method_collapse|dict_update_collapse' origin/dev -- cli scripts`
printed nothing at `d7d9979`; the same command shape with `more_layers` printed `app.py:4` and others (positive control).

| Sub-shape | Owner | Basis |
|---|---|---|
| Chain rooted in a string literal (pure) | `partial_eval` | its spec 1.2: "expressions that evaluate to constants ... are replaced with their results". Its v1 module (`49cd6f1`, branch `wt/layer-partial-eval`, unmerged) walks `Constant`, `BinOp` and `UnaryOp` only, and its header says "no names, no calls, no attribute access, no floats, strings or comparisons in v1". The slice is owned and not covered, and a ceiling of 0 gives no reason to extend it. |
| Constant folding in general | `const_fold` closed into `partial_eval` | `2026-12-21-import-prune-set-const-fold.md` says the same and "never folds" a call. |
| Same-argument fan-out, 3+ calls | `method_collapse` (dict-expand spec 4) | "repeated method calls on the same receiver ... later calls are replaced with a short local binding". I did not count same-separator groups separately: the 3+ distinct-separator column bounds the rest. |
| Different-separator fan-out, or a chain on a name | nobody | the result is unknown at rewrite time. |
| A run of mutating calls on one container | `dict_update_collapse` | no overlap: `split` does not mutate. |

## 5. Survey section 5 item 1: each premise

- **Define the shape, show it occurs:** done (sections 1 and 2); the eligible shape does not occur.
- **"Pure":** a literal receiver, literal separators, literal indexes; nothing else has a value to emit.
- **The sign:** section 3. Subscripted shrinks, unsubscripted does not; neither occurs in eligible form.
- **"The original remains in the local cache":** the gateway runs no tool loop, so the model cannot ask a proxy for it.
  Honestly it would be an in-memory measurement aid, bounded, never on disk. A rewritten view of code also risks an
  exact-match edit (the harness copies `old_string` from what the model was shown), so `tool_result` stays out of scope,
  as `partial_eval` already decides. Moot here.
- **Guardrails** (skip under three, honour the full-fidelity marker): the marker is `x-cheaper-literal`, and its only
  reader is `partial_eval`'s (relayed from the `const_fold` doc; I did not grep for others). I add no second reader. p95, kill switches and mutation check: not applicable, no code.

## 6. Recommendation (not applied, the dispatcher's and `partial_eval`'s call)

Close this lane. If `partial_eval` ever grows past integers, a literal-rooted `split` or `rsplit` with literal arguments
belongs in its allow-list, not in a second parser; this section's numbers say it is not worth doing for savings.

## 7. Not verified

- **Real traffic.** No transcripts and no shadow numbers; the store keeps no block types, so reach is unmeasured.
- **Other languages.** Python only (survey section 5). `"a,b".split(",")` in JavaScript was not measured.
- **Real tokens and dollars.** `est_tokens` only, and no cache-read price.
- **`.partition`, `.splitlines`, `re.split`.** The spec says split; I did not measure these.
- **`partial_eval`'s own ceiling script.** Not run.
- **The 8 fan-out groups.** Counted, not opened.
- **Scripts.** `chains.py`, `run.py`, `control.py` and `reconcile.py` with their outputs are in the shared notes folder
  `side-session-notes/local_76047597-43a6-463f-9fb8-881050865d91/split-collapse-ceiling/`, outside the repo and
  uncommitted. Run `python3 -I run.py --selftest`, then `--repo <CHEAPER-CHECKOUT> --stdlib --history --ref origin/dev`.
