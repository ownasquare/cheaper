# regex_simplify: step zero, measured ceiling, and a proven library that is not wired

Written 2026-12-21 on `origin/dev` `4c1cf87` (measurements) and re-read at `8df7ea3`. Spec:
`2026-12-21-dict-norm-set-spec.md` section 4. Survey: `2026-12-21-dict-norm-set-survey.md` (sections 1, 1b, 3, 4).
**observed** means I read it or ran it in this session; **relayed** means a doc or the board says it and I did not
re-read the code; **inferred** means I did not check it. A search that matched nothing is written "my grep did not
match", and each one had a positive control.

## Result

- **The ceiling is near zero, so the layer stays off and is not wired.** Over this repo's Python the rewrites the
  proof gate accepts remove **9 characters in 2,209,818** (0.0004%), about two tokens in the whole tree. Over every
  Python blob in the repo's history it is 12 characters in 10.6 million (0.0001%); over the CPython 3.11 standard
  library, 26 in 12.5 million (0.0002%). Regex literals are 0.06% of the repo's characters to begin with, and a
  typical rewrite removes 2 to 4 of them.
- **What is built is a pure library and its proof.** `cli/assets/gateway/app/regex_simplify.py` shortens a Python
  `re` literal only when `re`'s own parser returns an identical parse tree for the shorter pattern under the call's
  flags (the gate). Two rules fire: drop a `(?:...)` that groups nothing, and drop a backslash before a character that
  is not special. Nothing imports it. It has no mode, no kill switch, no `LAYERS` name and no `Feature` row, because
  a stage that can never log a saving has no business on the request path (section 6).
- **The dispatcher's inferred reading is confirmed** (section 2): the regex flavor is the whole problem, and the
  spec's own example, `[0-9]` to `\d`, changes what a `str` pattern matches. The rewrite the spec names that is NOT
  safe is not offered, and the gate would refuse it.
- 109 tests pass (spec floor, a differential run per rewrite, 7 unsafe rewrites the harness must see, latency,
  measurement script). A mutation check breaks the guards one at a time: 15 of 15 killable mutants are killed by a
  named test, and 2 survive by design because a second guard covers the same ground (section 8).
- **Owner decision, optional:** nothing is needed to leave it off. If you want the real-traffic number (the share of
  fenced Python regex literals in `system` and user `text` blocks, which no file on this machine can show), the way to
  get it is a shadow stage, described in section 6 and not built.

## 1. What I read

| What | Where | Why it matters |
|---|---|---|
| the closed layer tuple and the mode switch | `layer_kit.py:43` (`LAYERS`), `:90` `layer_mode` (any name not in the tuple is `off`, line 98) | a new layer is invisible until its name is registered; registering breaks three pinned tests |
| the pinned tests | `test_layer_kit.py:30-31` (`lk.LAYERS == (...six names...)` and `len == 6`) (observed); `test_features.py:53`, `test_layers_endpoint.py:61` (relayed from the board) | why the registration commit is not free; not made here (section 6) |
| the latency budget | `layer_kit.py:50` `LATENCY_BUDGET_MS = 200.0`; `timed()` at `:191` | the bound measured in section 7 |
| the token estimate | `layer_kit.py:300` `est_tokens`: `chars / 3.5 + 1`, "deliberately high" | the layer's own estimate rounds DOWN instead (section 2); the `+ 1` would count a 2-character saving as a token |
| the seam shape and its stages | `more_layers.py:103` `apply_more`; hoist, delta, budget, prefetch only | no stage rewrites text; a regex stage would be the first |
| the ledger call | `metrics.py:744` `record_layer_event`: values dollars itself on the served model's rate; `token_class` defaults to `cache_read` | savings would go through `tokens_avoided` and `dollars_avoided`, never routing savings |
| the admin switch rows | `features.py:80` `FEATURES`; a row for an uncalled layer is `wired=False` and refused | none added: nothing is wired |
| tool execution in the gateway | `git grep -F subprocess -- cli/assets/gateway/app` printed nothing (control: `import json` matched 2 files) | the gateway cannot run or answer a tool call, so "the original remains in the local cache" has no wire path |
| importers of the module | `git grep -l -F regex_simplify` over `cli scripts docs` lists only its own module, test, two scripts and the board and survey docs | what it affects: nothing at runtime |
| siblings | the spec and survey; the four "shorter equivalent expression" docs on `origin/dev` (section 5); `gh pr list` (open PRs #25 to #51 when read; none names a regex module) | boundary |

## 2. The spec's premises, checked

| Spec says | Verdict | Evidence |
|---|---|---|
| "a small set of safe rewrite rules (redundant groups, character-class ranges, unnecessary escapes)" | **two of the three are safe** | redundant groups and unnecessary escapes are kept; the character-class range rewrite (`[0-9]` to `\d`) is not (next row) |
| `[0-9]` to `\d` is a safe shortening | **false for a `str` pattern** | `re.fullmatch(r"\d", "\u0663")` matches (ARABIC-INDIC DIGIT THREE) and `r"[0-9]"` does not; `test_unsafe_rewrite_diverges_on_the_corpus...[digit_class_to_backslash_d]`. Under `re.ASCII` they agree on that string, yet the parse trees still differ (`RANGE` against `CATEGORY_DIGIT`), so the gate refuses it in every case (`test_ascii_digit_class_is_not_backslash_d_for_a_str_pattern`) |
| the flavor of "a regular expression" | **unknown, and the whole risk** | `\/` to `/` is right in Python `re` and wrong in a JavaScript regex literal, where an unescaped `/` ends the literal (inferred from the language, not run here). So only a literal that is the pattern argument of an `re.*` call, found with `ast`, is read; a regex in a JavaScript, Go or Rust block, or one bound to a name first, is left alone |
| "the original pattern remains in the local cache" | **no wire path** | the gateway has no tool loop (the `subprocess` grep above) and the model cannot ask a proxy for anything. The library caches and stores nothing; the original is the client's own copy |
| "skipped for patterns under 20 characters" | **kept** | `test_spec_pattern_under_20_chars_is_skipped` (19 characters unchanged, 20 changed) |
| "skipped for patterns marked as needing exact form" | **kept** | a `cheaper:exact` or `regex-exact` comment on the literal's line or the line above (`test_spec_pattern_marked_exact_is_skipped`: three spellings, two placements, and "two lines away" does not count). There is no per-request header: no stage exists to read one, and `x-cheaper-literal` still exists nowhere (`git grep -F` matched nothing; the control `x-cheaper-layers-off` matched 3 files) |
| "all simplifications are logged with tokens saved" | **N/A: no request is changed** | what a stage would log is computed and pinned: `SourceResult.saved_chars` equals the exact character difference and `est_tokens_saved` is that over 3.5 rounded down (`test_spec_tokens_saved_is_...`) |
| "a 40-character regex saves about two to four tokens" (survey) | **optimistic** | the three corpora give 2 to 3 characters per rewritten pattern, so 0 or 1 token each |
| flags | **a hazard the spec does not name** | `re.VERBOSE` changes how the same text is read, and a variable can hold it. A flags argument that is not a plain `re.X` expression joined by `\|` leaves the literal alone; known flags (`re.I` and the long names) go to the gate |

## 3. The rules, and what the gate refused

The lexer proposes; `re` decides. A proposal is kept only if `re._parser.parse(new, flags)` equals
`re._parser.parse(old, flags)` in tree, group count, group names and flags (`regex_simplify._sig`). `re` compiles that
tree and nothing else, so an equal tree is the same matcher; no corpus is needed for the claim, and one is run anyway
(section 8).

| Rule | Does | Proposed / kept (tree, history, stdlib) |
|---|---|---|
| `unescape` | `\/` `\"` `\'` `\:` `\;` `\,` `\=` `\!` `\@` `\%` `\&` `\~` `` \` `` `\<` `\>` `\-` outside a class; the same plus `\.` `\*` `\+` `\?` `\(` `\)` `\{` `\}` `\$` inside one; `\-` only first or last in a class | 1 / 1, 4 / 4, 14 / 14 |
| `group` | `(?:X)` to `X` | 14 / 2, 47 / 2, 73 / 3 |

**Twelve of fourteen, 45 of 47 and 70 of 73 group proposals are refused by the gate** (`(?:ab)+`, a group holding an
alternation, a group before `{2,3}` or `?`): 127 of 134, or 95%. Without it the lexer would have rewritten them wrongly,
and `test_mutant_gate_that_always_says_same...` shows it: with the gate forced to say "same",
`^(?:ab)+(?:cd|ef)(?:gh){2,3}(?:ij)?$` loses all four groups and the matcher changes.

**Cut for lack of evidence.** A quantifier shorthand (`{0,}` to `*`, `{1,}` to `+`, `{0,1}` to `?`, `{n,n}` to `{n}`), a
one-member class (`[a]`, `[.]`, `[\d]`) and a single-character alternation to a class (`(?:a|b)` to `[ab]`) were
written and proven equal by the gate, then removed: none of the 619 literals read across the three corpora (the first
two overlap) offered one. Code with no input is not shipped.

**Never offered, and the gate says why** (each is a test with a hand-written divergent string):

| Rewrite | Why it is wrong | Test id |
|---|---|---|
| `[0-9]` to `\d` | Unicode digits | `digit_class_to_backslash_d` |
| `(?:ab)+` to `ab+` | the quantifier moves to the last character | `group_dropped_before_a_quantifier` |
| `(?:foo\|bar)baz` to `foo\|barbaz` | the alternation swallows the rest | `alternation_group_dropped_inside_a_sequence` |
| `[a\-z]` to `[a-z]` | a middle hyphen becomes a range | `middle_hyphen_unescaped` |
| `a\{2}` to `a{2}` | a literal brace becomes a repeat | `brace_unescaped` |
| `\.` to `.` | a dot becomes any character | `dot_unescaped` |
| `[\b]` to `\b` | backspace becomes a word boundary | `backspace_class_to_word_boundary` |

## 4. Measured ceiling (observed)

Reproduce (counts only, no pattern or file name in the output):

```bash
python3 scripts/regex_simplify_measure.py --root .
python3 scripts/regex_simplify_measure.py --root . --history HEAD
python3 scripts/regex_simplify_measure.py --dir /Library/Frameworks/Python.framework/Versions/3.11/lib/python3.11
```

| | this repo's tree | this repo's history | CPython 3.11 stdlib |
|---|---|---|---|
| files, characters | 121, 2,209,818 | 329 blobs, 10,588,647 | 799, 12,533,918 |
| literal patterns seen / read | 72 / 64 | 332 / 295 | 302 / 260 |
| read and 20 characters or longer | 23 | 109 | 91 |
| characters in the literals read | 1,401 (0.063% of all) | 6,144 (0.058%) | 10,273 (0.082%) |
| patterns the gate shortened | 3 | 6 | 11 |
| **characters saved** | **9** (0.0004% of all, 0.64% of the regex characters) | **12** (0.0001%, 0.20%) | **26** (0.0002%, 0.25%) |
| tokens, chars over 3.5 rounded down | 2 | 3 | 7 |

The measurement ran at `4c1cf87`, before this change's own files were tracked.

- **The bound on the whole layer.** If every input token were Python of the repo's own kind, 0.0004% of the step-one
  mean input of 339,495 tokens per call (relayed: board, `pattern cache` row) is about **1.4 tokens per call**, and it
  would be read from the prompt cache at the cache-read rate. The real scope (fenced Python in `system` and user
  `text`) is a small part of the input, so the true figure is lower by an unmeasured factor.
- **Not counted, so these numbers are lower bounds on the population, not on the saving:** a pattern bound to a name
  first (`not_a_literal`: 9 in the tree, 141 in history, 95 in the stdlib), implicit concatenation and f-strings
  (`unreadable_literal`: 8, 37, 22), a non-raw literal with a backslash (18 in the stdlib), and a file with no `import re`
  in the block (96, 242, 648). The history column counts each distinct blob once, so a file that changed contributes
  every version.
- **What no file can show:** how many regex literals sit in fenced Python in a real `system` or user `text` block. The
  store holds no prompt text (the board, pattern-cache row) and I read no transcript. That needs a counts-only shadow
  measurement (section 6).

## 5. Boundary against the siblings (observed in the docs on `origin/dev`; their code was not read)

| Sibling | What it covers | Verdict for this layer |
|---|---|---|
| `fmt_simplify` (constprop set §6) | `.format`, `%`, f-strings, joined string literals: **zero foldable sites** in three corpora | different literal kind; a regex literal is not a format string |
| `bool_simplify` (multiline §6) | boolean expressions: 3 sites, 21 characters in 21.9 MB | same "shorter equivalent expression" family; no shared code exists |
| `ternary_flat` (list-expand §6) | `IfExp`: 0 sites in this repo | same |
| `const_fold` (import-prune §4) | integer and string arithmetic, about 0.01% of tokens | same |
| `paren_reduce` (array-trunc §6), `slice` (setnorm §6) | PRs and docs not read | same family |
| `dict_norm` (this set, PR #39) | ended as a boundary doc, no code (relayed: its PR title) | no overlap in code |
| `comment_strip`, `docstring_compress`, `alias_control` | comments, docstrings, imports | disjoint: this layer reads only the pattern argument of an `re.*` call |

**The shared helper.** The brief asked for one offset-based span-rewrite helper, the later layer importing the first.
No sibling has landed code, so there is nothing to import, and I did not factor this one out for a user who does not
exist. It is small and self-contained in `regex_simplify.py`: `_line_starts` and `_char_offset` (an `ast` position is a
UTF-8 byte column, which is not a character offset once a non-ASCII character precedes the literal on its line; a test
pins it), the edit list applied in source order, and the final proof that re-parses the result and compares the two trees
with the new constants substituted in. A second layer that edits Python text in place should lift those three, not
`ast.unparse`, which re-serialises the whole block and drops every comment.

## 6. If a request stage were ever built (it is not)

Everything below is design, with the reason it has not been done.

- **Scope.** `system` and user `text` blocks, inside a fenced Python block, never a `tool_result` and never an
  assistant turn. A harness edits a file by exact string match on text the model copied from a file view, and the
  gateway has no tool loop, so a shortened view would break the next edit and the retry would cost more than the
  saving. **No transcript measurement was run, so that default stands unrelaxed.** It does not make user text safe: a
  user who pastes a file's contents into a message and asks for an edit gives the model the same exact-match hazard, and
  nothing at the gateway can tell pasted file text from typed code.
- **Prefix stability.** The client re-sends its history every turn, so the rewrite of a block must be a pure function
  of that block's text. `simplify_source` is: no clock (the bounds are sizes: 100,000 characters, 200 literals, 2,000
  characters a pattern), no counter, no memory of earlier turns. A memo would only be a speed-up.
- **Net accounting.** Turning it on in the middle of a session rewrites bytes the provider has already cached and costs
  one cache rewrite of everything after the first changed block. At about 1 token per call that never pays back, and
  nothing here nets it out; a stage would have to be enabled from a session's first turn.
- **Ledger.** `tokens_avoided` would be `est_tokens_saved`, almost always 0 (2 characters over 3.5 rounds down to 0),
  so `on` would change the request and write no row. That is the case against building it, not a detail to fix.
- **To get the real number:** a shadow stage in `more_layers.apply_more` that calls `simplify_source` on those blocks
  and bumps counters only (blocks seen, literals read, characters it would have saved), with no ledger row because a
  saving that did not happen is not a saving. It needs the `LAYERS` name, a `Feature` row (`wired=False` until called),
  `test_layer_kit.py:30-31` and the two other pinned tests relaxed in the same commit, and an `app.py` seam patch for the
  decide-path owner (board hard rule 1). About 60 lines plus those. **Not done:** the ceiling above does not justify
  the three-file conflict surface with every sibling set that registers a name.

## 7. Latency (observed, `layer_kit.timed`, this Mac under load 20)

| Input | median | p95 | max |
|---|---|---|---|
| worst case the module will read: 99,904 characters, 200 literals, every one with candidates (40 runs) | 42.7 ms | 57.1 ms | 112.8 ms |
| a typical block: 667 characters, one literal (200 runs) | 0.53 ms | 0.64 ms | 0.78 ms |
| 100 KB with no `import re` (40 runs) | 0.03 ms | 0.04 ms | 0.06 ms |

All inside the 200 ms budget (`layer_kit.py:50`). `test_worst_case_block_is_far_inside_the_latency_budget` asserts the
worst case. There is nothing on the critical path today.

## 8. Tests and mutation check

`cli/assets/gateway/tests/test_regex_simplify.py`, 109 tests, 3.0 s, run through heavy-run `--local` (Python 3.11.0):

- **spec floor:** the four section 4.3 tests and the logging value, by name above;
- **differential:** for each of 12 rewrites, the old and new pattern compiled and compared on `search`, `match`,
  `fullmatch`, `findall`, `split`, `sub` and `finditer` over every one-character deletion, substitution and insertion of
  the samples across their alphabet plus U+0663, `é` and newlines, and 300 seeded random strings; each case also
  requires that the old pattern matches one of its own samples, so a corpus that matches nothing fails;
- **instrument check:** the same harness on the 7 unsafe rewrites must find a difference, and does;
- **source level:** text outside the literal byte for byte (CRLF, a non-ASCII character earlier on the line, a comment,
  a triple-quoted multi-line literal), bytes and `pattern=` forms, non-raw literals, implicit concatenation, f-strings,
  a delimiter character never unescaped, flags in every position each function takes them, 11 ways the name `re` can be
  rebound, bounds, never raising, fails closed when the parser module is missing;
- **measurement script:** hand-computed counts, no pattern text in the output, a directory run and a git-history run.

`scripts/regex_simplify_mutations.py` copies the module and tests to a temporary tree (never the working tree), runs the
positive control, then breaks one guard at a time. Through heavy-run: **15 of 15 mutants killed**, each by a named test
(for example `gate_always_says_same` by `test_spec_necessary_group_is_kept` among 16 failures,
`byte_column_used_as_character_column` by `test_text_outside_the_literal_is_byte_for_byte_identical`,
`flag_aliases_lost` by 8 tests). **2 survive, marked in the script:** the implicit-concatenation token check alone (the
value check also refuses it) and the final tree comparison (the offsets already guarantee it).
`middle_hyphen_rule_widened` is killed only by the lexer-level test, because the gate masks it at behavior level.

## 9. The survey's section 4 checks for `regex_simplify`

- **Flavor** confirmed (section 2). **Share of tokens in regex literals** measured (section 4): 0.06% of characters in
  this repo, 0.08% in the stdlib. **Exact-match hazard** stands (section 6). **Prefix stability** satisfied by
  construction (pure function, size bounds only). **Net accounting, shadow, never raise, latency, no text stored:** the
  library never raises (tested on 10 hostile inputs), stores nothing, and holds no state; shadow, kill switches and the
  ledger are not built because nothing is wired.
- **Before the PR** I re-run `git fetch`, `git grep -i regex_simplify origin/dev` (it matched only the board, the spec and
  the survey at the start; control `layer_kit` matched 55 files), read every `docs/infra-savings/*-set-spec.md` heading for
  a layer that edits what this one edits, and list open PRs; the result is in the board row.

## 10. Not verified, not done

- The real share of regex literals in live `system` and user `text` blocks (section 4). A model's behavior on a
  shortened pattern is unmeasured, though the matcher is identical by construction.
- Anything other than Python 3.11.0. The gate uses `re._parser` (`sre_parse` before 3.11, which is untested here); if
  neither imports, nothing is rewritten.
- Real tokens: there is no tokenizer in the tree, and punctuation-dense text costs more tokens per character than prose,
  so `est_tokens_saved` undercounts by an unmeasured factor.
- Patterns bound to a name first, regexes in other languages, `regex` and other third-party engines: not read.
- No `LAYERS` name, `Feature` row, stage, seam patch, counters or ledger rows. No PR merged by me.

## 11. Files

`cli/assets/gateway/app/regex_simplify.py`, `cli/assets/gateway/tests/test_regex_simplify.py`,
`scripts/regex_simplify_measure.py`, `scripts/regex_simplify_mutations.py`, this doc, and my own row on the board.
Touches no `decide`, `router.py`, `fingerprints_*`, effort code, `app.py`, `features.py`, `layer_kit.py`, tagline or
dashboard code.
