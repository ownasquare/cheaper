# num_compress: boundary doc and measured ceiling (no layer)

Written 2026-12-21 against `origin/dev` `d7d9979`; the repo was measured at `a1ea203`. Spec: `2026-12-21-intern-set-spec.md`
section 3. Survey: `2026-12-21-intern-set-survey.md` sections 1 to 3 and 5.3. **observed** means I ran or read it in this
session; **inferred** means I did not check it. A grep that matched nothing is written "my grep did not match".

## Result

No `num_compress.py` is added to the gateway: no `LAYERS` name, no `Feature` row, no wiring patch (nothing exists to wire
it into). The measured ceiling is **0.055% of this repo's Python characters** (0.036% if a swap must save 3 characters),
0.004% of the CPython stdlib and 0.0015% of pip and setuptools (section 2). The spec's own forms are not what saves it:
of 1,104 characters in this repo, 492 come from deleting `_` separators (`1_000_000` to `1000000`), which the spec does
not name, and 612 from the named shorter forms (`10**6`, `2**20`, `1e3`), which under an illustrative digit-grouping
model are worth about 36 of 528 tokens. The deliverable is this doc, a read-only ceiling script
(`scripts/num_compress_ceiling.py`) with a known-answer test, a board row and a PR.

## 1. Boundary (observed)

Nothing in `origin/dev` implements this: `git grep -F -e num_compress -e numeric_compress -e NumCompress` over `*.py` on
all 215 local and remote refs matched nothing, and the control `git grep -F -e layer_kit` over the same refs and
pathspec matched in 173. Eight PRs were open when I listed them early in this session (`gh pr list`), and none is about
numeric literals (titles only; I did not re-list them at the end). The neighbours:

| Layer (spec) | What it covers | Verdict for `num_compress` |
|---|---|---|
| `tokenizer_norm` (code-text spec 4) | per-vendor whitespace, punctuation spacing and line breaks in non-semantic text; "skipped for code blocks" | **Disjoint.** It never touches code; this touches only numeric literals in code. No module, no board row and no rule table exists on `origin/dev`, so there is nothing to extend. A separator rule would belong in its table (section 4). |
| `ws_norm` (fragment spec 4) | whitespace and punctuation spacing; the fragment survey calls it a strict subset of `tokenizer_norm`'s whitespace half | **Disjoint.** `_` inside a number is not whitespace. |
| `fmt_simplify` (constprop spec) | format strings | **Disjoint.** Strings and f-strings are never edited here; the scan skips them. |
| `const_fold`, `partial_eval` (import-prune spec 4, layers-c spec 1) | evaluate constant expressions to a literal, only when the result is shorter | **The inverse operation.** The `const_fold` boundary doc already says "`num_compress` goes the other way". They cannot ping-pong: a form here must be strictly shorter than the separator-free literal, so folding it back gives a longer text, which their shorter-only gate refuses. `test_named_forms_are_shorter_than_the_literal_and_const_fold_would_refuse_them` checks that for every form over 100 sampled values. |
| `string_intern`, `dict_norm`, `array_trunc` | repeated strings, dict keys, long arrays | **Disjoint.** The `dict_norm` survey names this layer as a sibling for one literal parser; this scan is stdlib `ast`, so there is no second parser to share. |

If this ever became a stage it would run after `partial_eval` (strip and fold first, then shorten), as a body transform
on `text` and `system` only. The survey's exact-match hazard (code the model copies into `old_string`) rules out
`tool_result`, and the share of Python in `text` and `system` blocks is not measurable here: the store keeps no block types.

## 2. Ceiling (observed)

**Method.** Stdlib `ast`. A literal counts when it is an `int` or `float` constant on one line outside any f-string and its
source text re-parses to the same value and type. A swap is one of: `separator` (`1_000_000` to `1000000`), `pow10`
(`10**6`), `prod10` (`5*10**7`), `pow2` (`2**20`), `pow2m1` (`2**64-1`), `float_sci` (`1000000.0` to `1e6`, same exact
decimal value, so the same double). Ints below 10,000 get no named form (the spec's size threshold). A named form must be
shorter than the separator-free literal. The left side of `**`, the base of an attribute, subscript or call, and (for
`5*10**7` and `2**64-1`) any operand of a binary or unary operator are counted as `unsafe_context` and not as swaps.
Tokens are **characters** (`basis=chars_estimate`, `layer_kit.est_tokens` is chars/3.5): there is no tokenizer in the
tree. The `digit3` column is an illustrative model, not a measurement: digit and letter runs cost one token per 3
characters and a symbol run costs one, so `1_000_000` is 5, `1000000` is 3 and `10**6` is 3.

| Corpus | Files; chars | Literals | Swaps (unsafe) | Chars saved = separators + named | Share of chars | `digit3` net (of it, separators) |
|---|---|---|---|---|---|---|
| This repo, tracked `.py` at `a1ea203`, tests included | 106; 2,011,000 | 7,565 | 464 (1) | 1,104 = 492 + 612 | 0.055% | 528 (492) |
| same, a swap must save 3 or more characters | | | 174 (1) | 717 = 295 + 422 | 0.036% | 355 (295) |
| this repo's history, added `.py` lines of `git log -p origin/dev` (**upper bound**) | 45,092 lines; 2,134,279 | 10,077 | 580 (n/a) | 1,329 = 549 + 780 | 0.062% | 571 (549) |
| CPython 3.11 stdlib, no `test` dirs | 799; 12,533,918 | 37,254 | 157 (24) | 501 = 146 + 355 | 0.004% | 279 (197) |
| pip, setuptools, pkg_resources, vendored copies included | 707; 8,905,481 | 123,768 | 50 (4) | 137 = 0 + 137 | 0.0015% | 23 (0) |

With the 3-character threshold: history 204 swaps and 834 characters (0.039%), stdlib 94 and 410 (0.003%), third-party 21
and 96 (0.001%). By form in this repo: `separator` 157, `pow10` 185, `pow2` 11, `float_sci` 111. The decomposition is
the finding: **in this repo the separator class carries 492 of the 528 `digit3` tokens**, and `10**6` is the same 3
tokens as `1000000`. The stdlib holds 10 separator literals in 799 files and pip and setuptools hold none, so the class
is this repo's house style (fingerprint tables and test fixtures; an earlier run of the instrument put 302 of 465 swaps in
tests and 161 in the gateway app; `1_000_000` alone is 120), not a property of Python.

**Why it is this small.** 464 of 7,565 literals (6.1%) have any shorter form, and the average swap saves 2.4 characters (290 of the 464 save fewer than 3). Code
writes sizes and limits as named constants or round decimals (inferred, not read literal by literal). **Sensitivity.** A
real tokenizer may count digits quite differently; even 10 times every saving stays near 0.55% of this repo's Python
characters, so the conclusion does not rest on the model. **What this is not.** Yield per character of Python source,
not a share of traffic.

**Hex.** The spec names hex. A hex literal is shorter than the decimal one only from 13 decimal digits and by 1 to 2
characters up to 20 digits (computed over the ends of each decade, not sampled). The repo holds 34 int literals of 13 or
more digits (25 of 13, 8 of 14, 1 of 15), including epoch-millisecond values such as `1700000000000`; at most about 70
characters, and a hex timestamp is what the survey says never to touch. Not built. A **named constant** needs a
definition the model cannot see (survey 5.3). Not built. **JSON:** `json.loads("1e6")` returned `1000000.0` (float) and
`json.loads("1000000")` returned `1000000` (int), so `1e6` changes the type for a consumer that checks it. Excluded.

## 3. Survey 5.3 premise checks

- **Type and meaning.** Every form keeps the Python type: an int stays an int, a float stays a float. The test evaluates
  each form and compares value and type with the literal it replaces. `1e6` for an int and `1M` are never produced.
- **Never in strings, identifiers, versions, ids, hashes, timestamps or tool arguments.** The AST scan cannot reach
  strings, comments, f-strings, names or bools, and tool arguments are not scanned. **Not enforceable by syntax:** an
  int literal cannot be told from an epoch time or an id. The repo has epoch-millisecond ints such as
  `1_700_000_000_000`; only the `separator` form touches them (value and type identical), and I built no name-context rule.
- **`est_tokens` cannot certify a saving.** It counts characters. The script prints `basis: chars_estimate`. A measured
  table needs the provider tokenizer run offline: **owner decision requested** (board), not a remote token-count call.
- **Exact-match edit hazard.** Not addressed, because nothing is wired. Default scope would be `text` and `system`.

## 4. Recommendation (the dispatcher's and the owner's call)

Stop at this doc. The one positive class is separator removal in Python numeric literals, worth at most 0.055% of Python
characters in this repo's style and close to nothing in the stdlib's. If the owner supplies the offline token table and
it shows a saving on the real tokenizer, it belongs as one rule in `tokenizer_norm`'s table, not as a layer of its own.
The named forms the spec asks for are worth 36 of 528 modelled tokens here. Decisions for the owner: (a) run the provider
tokenizer offline for a measured table, yes or no; (b) fold this lane into `tokenizer_norm` and close it.

## 5. Checks run, and what is not verified

- **Controls.** `test_num_compress_ceiling.py` holds 12 known forms, 6 known non-forms, 9 context cases, a string, comment,
  f-string and bool case, the threshold, an unparsable file, a 4,000-digit literal and a real `git log -p` over a temporary
  repo. **Result:** heavy-run `--local` on that file, 36 passed in 0.33s, exit 0 (it queued about 7 minutes behind other
  runs). A hand loop over 33 of its assertions before that also passed; it is not a pytest result.
- **Mutation.** Nine one-line mutants of `scripts/num_compress_ceiling.py`, each run through heavy-run with the same test
  file; **all nine were killed by a named test, none survived, none had an anchor problem**. The unmutated baseline and the
  restored file both gave 36 passed, and the script is byte-identical to its commit afterwards. Mutant, then the test that
  went red: the `**` left-operand check removed, the `1000000 ** 2` context case; `10**{k}` made `10**{k+1}`, two known-form
  cases and the const_fold property; an equal-length form allowed, five tests (`10_000`, `5000000`, `10000`, `1e6` and the
  property); the f-string skip removed, the strings and f-strings test; separator characters not counted, the split test and
  the JSON test; the operator-operand rule for `5*10**7` and `2**64-1` removed, the `50000000 * w` and `-50000000` cases;
  the size threshold ignored, the threshold test; a bool counted as a literal, the strings and bools test; a diff header
  counted as an added line, the `git log -p` test.
- **Instrument bugs found on the way.** A first corpus run for pip returned empty output because zsh did not word-split a
  path list (a fact about my query, not the world); the rerun under bash gave 707 files. The retired scratch instrument and
  the committed script pick a different float form for 14 repo literals (`1.8e9` against `18e8`, one character apart);
  the committed script is the one quoted here.
- **Not verified.** The ceiling covers only the forms listed in section 2: the script never tries to turn an existing
  hex, octal or binary literal into decimal (`0x1000` to `4096`), so it bounds those forms and not every shorter form.
  Real traffic and the share of Python in `text` and `system` blocks. Real tokens and dollars: per the
  step-one traffic table new content bills at the cache-write rate (23.5% of input spend on 1.77% of tokens) and later
  turns at the cache-read rate (76.3% on 98.2%), so a saved token is worth about 13 average tokens on its first turn and
  about 0.8 afterwards (my arithmetic from that table). Other languages (no JS lexer; JSON is out by the check above).
  f-string internals and multi-line literals (16 skipped in this repo, 63 in the stdlib). Whether each `unsafe_context`
  case is really unsafe: the rule is conservative. The history figure is an upper bound: 5,892 of 45,092 added lines (13%)
  did not tokenize alone, a number inside a multi-line string can count, and a re-added line counts again. Python 3.12 or
  later tokenization (measured on 3.11, the CI version).

## 6. Re-run

```
git ls-files '*.py' | xargs python3 -I scripts/num_compress_ceiling.py
python3 -I scripts/num_compress_ceiling.py --git-log origin/dev --min-save 3
python3 -m pytest cli/assets/gateway/tests/test_num_compress_ceiling.py -q
```

The first two are read-only. The first reproduces the repo row at `a1ea203`; the script and its test are tracked now, so
their own few literals shift it slightly. The raw outputs and the retired scratch instrument are in the shared notes folder
`side-session-notes/local_2f2ba86e-4053-43d4-8715-98a1e0c42eb2/intern-num-compress/`, outside the repo.
