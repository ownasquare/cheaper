# `string_intern` (intern set, layer 1): boundary, premise and measured ceiling

Step zero for spec section 1 (`2026-12-21-intern-set-spec.md`), run against the survey
(`2026-12-21-intern-set-survey.md`, sections 2, 3 and 5.1). Measured on `origin/dev` `81b737f`. **observed** = I
ran it or read it in git; **inferred** = reasoned, not checked; **unverified** = nothing here can check it. No
session transcript or harness history was read: the corpus is this repository's own sources and its own `git log -p`.

## 1. Verdict

**No layer. This lane ends at a boundary doc plus a reproducible ceiling script.** Four findings, each with its
evidence below:

1. **"Expanded before the provider call" saves nothing** (observed, section 3a). The only wire-honest form is a pointer
   the model reads in the same request, which costs a tag on the first copy and a one-line legend.
2. **Under the cost constants the sibling `substring_hoist` already uses, a 16-character literal never pays**
   (observed, section 3b), and nothing under about 32 characters nets a token. The spec's 16-character floor sits
   below break-even (by a characters-over-ratio estimate; unverified for token-dense literals, section 5).
3. **The measured ceiling is near zero** (observed, section 3c): 0.01% to 0.08% of block tokens under the sibling's
   constants, and exactly 0 for snippet-sized blocks. An optimistic estimate (3.5 chars/token, the cheapest wire
   form) gives 0.01% to 0.68%. A scratch run at a very token-dense 2.5 chars/token (ids, hyphenated names) gives at
   most 1.1% for whole files and patches and 0.2% for 80-line chunks.
4. **The one slice no earlier spec covers is a literal inside a line.** It is not a second layer's job: it is a candidate
   class for `substring_hoist` if its live shadow counters ever show it matters (section 2).

Nothing was registered: no `layer_kit.LAYERS` name, no `features.py` row (a switch for a layer nothing calls is
refused there), no `apply_more` stage, no `app.py` patch. So there is no cover note or patch to deliver.

## 2. Boundary: one reference mechanism, not five (survey section 2)

| Neighbour | What it is today (observed) | What `string_intern` would add | Decision |
|---|---|---|---|
| `substring_hoist` | A **library on a branch**, not on `origin/dev`: `claude/layer-substring-hoist-850bc5` `0873d76`, 661 lines, shadow-first, unwired. An inline online dictionary: `§n=text§` defines, `§n§` uses, a one-line legend once per request. Its units are whole **paragraphs** (160+ chars), whole **lines** (48+) and **path prefixes** (32+). Constants: pointer 4, definition 5, legend 60 tokens, 4.5 chars/token, so `MIN_LEN` = 32. | A literal that sits **inside** a line. No unit of that library covers it, unless the whole line repeats or the literal is a path (its path-prefix unit works inside lines). | **Fold, do not duplicate.** If a sub-line literal class is wanted, it is a candidate source in that library, with its 32-character floor. |
| `fragment_cache`, `boilerplate_extract` | Docs only on `origin/dev`. The fragment-set survey (section 2) gives the in-process memo to `fragment_cache` and any model-visible label scheme to `boilerplate_extract`. `fragment_cache` has reached its own boundary: branch `wt/fragment-cache` `970f9e8` (one commit, a checkpoint) is a NO-GO doc, a measurement script and tests, **no module**. My branch search for `boilerplate_extract` matched nothing (control: the same search matched `fragment`). | Nothing: a memo or a label scheme would be a third and fourth copy, and the memo's owner found it avoids nothing alone. | Write neither. Import theirs once landed. |
| `entity_coref` | Docs only. Aliases for entities (paths, functions, variables). Its survey: an alias the model copies into a `tool_use` input writes a broken path. | Same hazard, narrower unit. | Same rule: one pointer scheme. |
| `sig_cache` (array-trunc set), `const_table` (dict-norm set), `fmt_spec` (dict-update set) | Specs and surveys only. Each survey names this mechanism: `sig_cache` is "four siblings, one mechanism" with `string_intern` (first copy kept, later copies a short reference to text earlier in the same body); `const_table` is a "near-strict duplicate of `boilerplate_extract`"; `fmt_spec` is "the seventh user of the one reference-table mechanism". | Nothing of their own: all want the same pointer. | One tracker, `substring_hoist`'s. My ceiling is a data point for all of them: a repeated literal rarely clears the pointer and legend cost. |
| `multiline_collapse` (multiline set, spec 1) | Spec and survey only. It rewrites whitespace **inside** one string literal, not a repeat across literals. | No overlap in the mechanism; same unit (a string literal). | If both ever ran, collapse first (it changes the value interning would compare). |
| `nonllm_compress` | Step-zero doc on `wt/nonllm-compress`, nothing landed. Its premise 7 and 8: rewriting an earlier block moves the cached prefix, and on a thinking-checked model can fail the request. | The same constraint applies to any history rewrite. | Inherited, see section 4. |

Rule applied: the earlier landed spec owns the mechanism (import-prune survey, section 1). **None has landed code**
(observed on `origin/dev` `88cf775`: `git ls-tree` over `cli/assets/gateway/app` and `scripts` matched none of
`substring_hoist`, `fragment_cache`, `boilerplate_extract`, `entity_coref`, `nonllm`, `string_intern`, `sig_cache`,
`const_table`, `fmt_spec`; control: `layer_kit` matched. `gh pr list --base dev` showed five open PRs, none for these
names). So there is nothing to import; the decision is "do not build another pointer scheme". **Owner decision
requested (already open on the board):** which set owns the single "repeated text becomes a pointer" mechanism.

What I read: the intern spec and survey in full; the fragment-set survey in full; the AST-diff spec section 5 and its
survey rows; the dead-branch spec section 3 and its survey rows; the multiline spec section 1 and its survey rows; the
overlap rows of the array-trunc, dict-norm and dict-update surveys; `layer_kit.py` (all), `features.py` (head and the
rows), the `substring_hoist` step-zero doc (all) and the header and text rewriter of its library, the `nonllm_compress`
verdict table, and the `fragment_cache` verdict table. **Not read:** the net-new, layers-c, code-text and
dead-branch surveys' sections beyond what the intern survey restates; the bodies of `substring_hoist`'s pointer logic
beyond its units and constants; any provider documentation (the by-reference claim rests on `cache_prefix.py`, not on
a provider page).

## 3. The premise (survey section 5.1)

### 3a. Where a billed token could be avoided

The spec expands the reference "before the provider call". The provider bills what it receives, so an expansion in
the sending process puts the original bytes on the wire and avoids nothing. `cache_prefix.py` says the same
(observed, its lines 6 to 11 on `origin/dev`: no provider accepts a block by reference; "Nothing here shrinks a
request"). The only wire-honest form is a pointer the **model** reads in the same request: the first copy carries a tag
(`"text"§1`), later copies become `§1`, and a one-line legend explains it once. The model cannot ask a proxy for the
original, so the local copy is a measurement aid, never a recovery path.

### 3b. Break-even, by hand

Saving for one literal copied n times: `(n-1) * (tokens(span) - pointer) - tag`, and the request pays the legend once.
`span` is the literal plus its two quotes; `tokens(c) = ceil(c / chars_per_token)`; there is no tokenizer in the tree,
so every figure is a `chars_estimate`. Two cost sets (the script's `OPTIMISTIC` and `HOIST`):

* **optimistic**: 3.5 chars/token (the over-counting `layer_kit.est_tokens` ratio), pointer 2, tag 2, legend 20. An
  optimistic estimate, not a proven upper bound: hyphenated ids and UUIDs can tokenize below 3.5 chars/token, which
  would credit more saving per copy (a scratch run at 2.5 chars/token is in section 1).
* **hoist_constants**: 4.5 chars/token, pointer 4, tag 5, legend 60: the constants `substring_hoist` uses for the same
  kind of pointer (read from its branch, repeated here by value; nothing is imported from an unmerged branch).

| Literal | Cost set | Fewest copies for one literal to net a token | With the whole legend on that one literal |
|---|---|---|---|
| 16 chars | hoist_constants | **never, by this estimate** (span 18 = 4 tokens = the pointer) | never |
| 32 chars | hoist_constants | 3 | 18 |
| 100 chars | hoist_constants | 2 | 5 |
| 16 chars | optimistic | 2 | 7 |

The survey's "n of about 9 for a 16-character literal" is the legend charged to one literal; a legend shared by many
repeated literals in one block is cheaper per literal, which is why the counts below matter more than the table.
Each row is a known-answer test (`test_break_even_known_answers`).

### 3c. Counted repeats (observed; `scripts/string_intern_ceiling.py`, corpus pinned at `81b737f`)

Corpus: the 100 `.py` and 84 `.js`/`.mjs` files under `cli`, `scripts` and `gateway`, whole and in 80-line chunks,
plus the new-side text of the 371 non-merge commit patches from `git log -p` (a patch is read as the file looks
afterwards, because a changed line shows both copies and would count one literal twice). A "block" is one file, one
chunk or one patch. Share = net tokens over the block tokens at 3.5 chars/token.

| Block | Blocks | With a repeated literal | optimistic net (share) | hoist_constants net (share) | Blocks net>0 (hoist) | Added by 16 to 31 chars (hoist) |
|---|---|---|---|---|---|---|
| `.py` whole file | 100 | 82 | 3,346 (0.598%) | 71 (0.013%) | 3 | 22 |
| `.js` whole file | 84 | 34 | 2,188 (0.347%) | 132 (0.021%) | 1 | 17 |
| commit patch, new side | 371 | 123 | 17,764 (0.675%) | 2,213 (0.084%) | 11 | 489 |
| `.py` 80-line chunk | 560 | 176 | 445 (0.080%) | 0 | 0 | 0 |
| `.js` 80-line chunk | 554 | 127 | 86 (0.014%) | 0 | 0 | 0 |

Reading it:

* Repeats are **common** (82% of Python files hold a literal of 16+ characters twice or more) and **rarely worth a
  pointer**: model names, endpoint paths, error strings and field names, mostly two or three copies each.
* Under the sibling's constants only 3 of 100 Python files and 11 of 371 patches net a token; no snippet-sized
  block does.
* The **16 to 31 character slice**, the only part of the spec's range that `substring_hoist`'s 32-character floor
  excludes, adds 22, 17 and 489 tokens over 559,330, 630,143 and 2,632,574: at most 0.019%.
* The corpus is this gateway's own code and fixtures, which repeat model names far more than a typical user's code
  would. In a scratch run (an earlier version of the counter on `2b8d508`, not reproduced by the committed script) the
  top groups by copies times length in patches were `claude-haiku-4-5` (73 copies), `gemini-3.8-flash` (49) and
  `dollars_suppressed` (45), and 77% of the repeated groups in Python files had two or three copies. I take the model
  names as an overstatement of the ceiling for ordinary code, not an understatement. **Inferred.**

Instrument checks (observed): the counts are non-empty in every row (blocks, groups and occurrences all above zero), so
the zero rows are results and not a scan of nothing. One flagged group was checked by hand: `"dollars_suppressed"` in
`cli/assets/gateway/tests/test_reporting.py` is 34 double-quoted matches by `grep -o`; the script counts 32, and the two
it leaves out are inside other text: a comment (line 1648) and a docstring (line 1667, in the string token spanning
lines 1663 to 1669), which a literal scan correctly skips. The known-answer tests
(`cli/assets/gateway/tests/test_string_intern_ceiling.py`) hold the extractors and the arithmetic to by-hand numbers;
the corpus figures themselves come from running the script.

### 3d. Which of these blocks the v1 scope covers

The survey sets v1 to user `text` and `system`, never `tool_result` (the exact-match edit hazard: a harness edits by
exact string match on text the model copied from a result, so a view that differs from the file breaks a later edit and
the retry costs more than the saving). Whole files and patches are the shape of a `tool_result`: they are the **out of
scope** zone, and they are where the larger figures are. The nearest proxy for code pasted into user text is the
80-line chunk, and there the net is **0** under the sibling's constants and at most 0.08% under the optimistic set.
The survey also says to skip fenced code; if that holds, the in-scope zone is quoted strings in prose, which this
corpus cannot represent and which are short. Either way the in-scope ceiling is at or near zero. (Inferred from the
proxy; real traffic is unmeasured, section 5.)

## 4. Hazards that remain even where the net is positive

* **Exact-match edits** (above): never rewrite a block the model will quote back into a `tool_use` input.
* **A pointer copied into a tool call** writes a broken value (the `entity_coref` and `substring_hoist` finding).
* **Credential-shaped literals.** A repeated key, token or `.env` value is exactly what interning would pick first;
  it must never get a pointer or a log line. `substring_hoist` excludes these by shape; any shared rule must too.
* **Prefix stability.** Rewriting any block already sent moves the provider's cached prefix (a cache write at 1.25x
  instead of a read at 0.1x), and on a thinking-checked model can fail the request (the `nonllm_compress` finding,
  premises 7 and 8). Only an online dictionary, where block `i` depends on blocks `0..i`, avoids it; that is
  `substring_hoist`'s design, not a new one.
* **Dollars are not computed here.** Tokens saved inside a warm prefix are cache-read tokens (about 98.2% of input
  tokens and 76.3% of input spend, relayed from the board), so a token figure overstates dollars; any future row names
  its `token_class` and lets `Metrics.record_layer_event` value it.

## 5. What is unverified

* **Real traffic.** Nothing here measured how often user text carries code with repeated literals; the ledger stores
  no request bodies and no transcript was read. Only live shadow counters on `substring_hoist` can say.
* **Token counts.** Every figure is a character count over a ratio; no tokenizer is in the tree. A token-dense
  16-character literal (an id, a hyphenated model name) may cost more than the 4 tokens 4.5 chars/token gives it, so
  "a 16-character literal never pays" is an estimate, not a finding; the scratch 2.5 chars/token run bounds how far
  it could move the totals. How the provider tokenizes `§` or a tagged literal, and whether a model resolves a pointer
  correctly, is unverified.
* **The sibling constants** (pointer 4, definition 5, legend 60) were read from an unmerged branch and are repeated by
  value; if they change, the `HOIST` row in the script must follow.
* **The JavaScript scan** does not parse regex literals, so one that holds a quote can mislead it; the diff and prose
  scan is a quote regex and also catches prose in quotes. Neither is a parser.
* **Overlap with whole-line repeats** is not netted out: a line that repeats whole belongs to `substring_hoist`'s line
  unit, so the sub-line figures are an upper bound for this slice.

## 6. What would change the verdict

A live shadow measurement on user text, from `substring_hoist`'s own counters with a sub-line literal class added,
showing a net saving above about 1% of request tokens under the `hoist_constants` set; or an offline tokenizer count
that puts a 16-character literal above its pointer cost. Neither exists. Until then this layer stays unbuilt and the
spec's "all internments are logged with tokens saved" has nothing to log.

## 7. Reproduce

```bash
git archive 81b737f -- cli scripts gateway | tar -x -C <EMPTY-DIR>
python3 scripts/string_intern_ceiling.py --root <EMPTY-DIR> --repo <GIT-CHECKOUT> --ref 81b737f --json <OUT-FILE>
```

Tests (Python 3.11 with pytest): `python3 -m pytest cli/assets/gateway/tests/test_string_intern_ceiling.py -q`.
The mutation check (nine one-line breaks of the script, each expected to turn a named test red) is in section 9.

## 8. Files and process

* Added: `scripts/string_intern_ceiling.py`, `cli/assets/gateway/tests/test_string_intern_ceiling.py`, this doc, and my
  row on the alignment board.
* **Not touched:** `layer_kit.LAYERS`, `features.py`, `more_layers.py`, `app.py`, `router.py`, `fingerprints_*`,
  `tagline.js`, `dashboard.html`, `store.py`, `metrics.py`. Nothing needs the decide-path owner.
* Storage note: the session prompt names `/Volumes/Harness-Cache/worktrees`; the rule file and every sibling use
  `/Volumes/General-Cache/worktrees`. This lane followed General-Cache (worktree `intern-string-intern`).

## 9. Test and mutation check

**Not yet run when this was committed.** The focused test run and the nine-mutant check are queued in one
`heavy-run --local` call (remote hosts have no pytest) behind this Mac's memory pressure (pressure 2, swap above
8 GB). This section is replaced with the run's own output when it returns. The PR's CI runs the gateway pytest suite
and is the other read of the same test file.
