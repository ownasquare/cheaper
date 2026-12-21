# `ws_norm` (fragment set, layer 4): boundary doc, no code

Spec: `2026-12-21-fragment-set-spec.md` section 4. Survey: `2026-12-21-fragment-set-survey.md` sections 2 to 5. Written
2026-12-21 against `origin/dev` `9d1e5f2` and the head of PR #34 (`tokenizer_norm`, `2ebf965`). **observed** means I read it
or ran it in this session; **relayed** means a sibling doc says it and I did not re-check it; **inferred** and **unverified**
are said where they apply. A grep that matched nothing is written "my grep did not match".

## Verdict

**`ws_norm` is a strict subset of `tokenizer_norm`, in its spec and in the code PR #34 carries. Nothing is left to build,
so this lane delivers this boundary doc, a board row and no code.** The survey's one open question was "punctuation spacing
is the only part none of them names". That does not hold: the code-text spec's section 4 names it (see 1), and PR #34
implements it as `space_before_punct`, observe-only.

## 1. The mechanism, side by side (observed)

| `ws_norm` spec 4.2 / 4.3 | `tokenizer_norm` (code-text spec section 4; PR #34 code) |
|---|---|
| collapse consecutive blank lines to one | spec: "whitespace collapsing, ... line-break preferences". Code: rule `blank_lines` (2 or more blank lines become one), plus `edge_blank` |
| strip trailing whitespace on each line | code: rule `trailing_ws` |
| "normalize common punctuation spacing" | spec: "punctuation spacing", verbatim. Code: `space_before_punct`, **observe-only**: counted in `shadow`, never applied, because it deletes a character and the whitespace-collapse test cannot vouch for it |
| skipped for content marked literal | code: protected spans (fences, indented code, tables, quotes, diffs, inline code, quoted strings, errors, numbered listings, `system`, `tools`, assistant turns, `tool_result`). No marker: `x-cheaper-literal` does not exist there either (my probe found no name containing "literal" in the module) |
| skipped for blocks under 50 tokens | code: no floor (`a  b` becomes `a b`). Only `CODE_MIN_LINES` and `CODE_MIN_FRACTION`, which decide whether a block is code |
| "applied after other local transformations" | code-text survey: a body stage after `rewrite`, `partial_eval`, `dead_code`, `ast_diff`, `type_strip`, `docstring_compress`, before `var_elision`, `toolsubset`, `prune`, `branch_prune`. The fragment survey says `ws_norm` goes "just before `hoist`". The two orders disagree; see section 5 |

**Two corrections to the fragment survey (observed).** (1) It lists `dup_line` as owning "a run of identical lines, blank lines
included". The constant-propagation spec 3.3 says collapse is "skipped for lines shorter than 10 characters", so a blank line
is never a `dup_line` run. Blank lines belong to `tokenizer_norm`. (2) The punctuation claim above.

**Other siblings, read and not overlapping the whitespace rules.**
* `rewrite` (net-new spec section 1, `query_rewrite.py`): removes filler from the user's prose, skipped under 200 tokens.
  A phrase-level rewrite, not whitespace (observed in the spec; PR #34's doc reads the branch the same way, relayed).
* `packing` (second-wave layer 3): cache-breakpoint layout per family; it changes no text (relayed from PR #34's doc; the branch has nothing written).
* `nonllm-compress`: my reading of the constant-propagation survey (relayed) is that the branch holds one untracked
  measurement script, `scripts/tool_result_share.py`, and no normalizer. I did not open that worktree.
* `multiline_collapse` (multiline set): the multiline survey calls the whitespace half of it a duplicate of this mechanism
  and keeps one slice, whitespace INSIDE a string literal. That slice matters in section 3.

## 2. Survey section 4, item 4(b): what must survive, run against PR #34's `normalize` (observed)

Method: `git archive` of PR #34's head `2ebf965` into the session scratchpad (nothing copied into this repo), then
`tokenizer_norm.normalize(text)` with its default `APPLICABLE` rules on one string per case. Both directions ran: a
messy-prose control changed and the protected cases did not.

| Case | Result |
|---|---|
| `tool_result` block | **kept**: `user_text_slots` returned only the user `text` block, not the `tool_result` |
| fenced code with trailing spaces and a run of blank lines | **kept** byte for byte |
| unified diff, blank context line (one space), full header and hunk-only | **kept** |
| `cat -n` listing | numbered lines kept; `edge_blank` drops the final newline of the block (one character) |
| Makefile recipe lines, unfenced, leading tab | **kept** (leading tab is protected as indentation) |
| plain messy prose (`Hello  there ,  ...` plus 4 blank lines) | collapsed; `Hello , world` keeps its space before the comma |
| punctuation, all seven rules incl. observe-only | `Hello, world! Is it ok?`, counted as `space_before_punct` 3 |
| **Markdown hard break (two trailing spaces) on prose lines** | **removed** (`trailing_ws` 2). Bullet lines keep theirs (bullets are protected) |
| **whitespace inside an unfenced triple-quoted string** | **changed**: `s = """a\n\n\n   b  \n   c"""` became `s = """a\n\n   b\n   c"""` (`blank_lines` 1, `trailing_ws` 1). The block has too few code-looking lines to be called code |
| literal marker | none |
| 50-token floor | none (`a  b` becomes `a b`) |

**What the two bold rows mean (inferred).** The model reads raw text and the newline stays, so a lost hard break changes
little for the model. It matters if the text is rendered as Markdown or the model is asked to reproduce a line exactly.
A changed triple-quoted string matters when the model is asked to keep or edit that literal: the harness edits by exact
string match on text the model copied, and the multiline set treats a newline inside a literal as data. These are review
findings on an unmerged branch another session owns. I did not edit it and did not comment on the PR; section 5 lists them
as decisions.

## 3. Survey section 4, item 4(c) and (d): tokens, and which families

* **No real token count is available here (observed).** `import tiktoken` and `import transformers` both fail with
  `ModuleNotFoundError` on this Mac. The gateway's only estimator is `layer_kit.est_tokens(chars) = int(chars / 3.5) + 1`,
  documented as deliberately high. A chars-based figure over-counts whitespace, so **this doc reports no token figure**.
* PR #34's doc quotes tiktoken's pre-tokenizer patterns (relayed; I did not re-fetch them): a whitespace run that contains a
  newline is one piece whatever its length, so blank-line and trailing-space rules have no known mechanism there, and only a run
  of two or more inline spaces adds a piece. That is OpenAI's tokenizer, not Anthropic's, and it is evidence about a mechanism,
  not about a count. Anthropic's docs say the count is an estimate and that Claude 4.7 and later use a newer tokenizer (relayed).
* The only measured ceiling is PR #34's: 0 changes outside protected regions over 99 repo docs, which are not prompts (relayed).
  I measured none of my own. Real prompts may carry NBSPs, trailing spaces and double spaces; that is inferred, not measured.
* **Families.** `ON_FAMILIES = ("anthropic",)` in PR #34's code (observed): other families get a rules table in `shadow` only,
  as the survey asks. The offline measurement for a real count is PR #34's `scripts/tokenizer_norm_measure.py`, run by the owner.

## 4. What this change touches

One new file, this doc, plus my own row on the board. **No module, no test, no `LAYERS` name, no `features.py` row.** A `ws_norm`
layer name would register a second switch for one mechanism, and PR #34 already carries the `tokenizer_norm` registration.
Kill switch, latency and net accounting are N/A here: nothing runs. PR #34 reports cold p95 7.2 ms and warm 2.1 ms against the
200 ms budget (relayed). `router.py`, `fingerprints_*`, `app.py`, `tagline.js` and `dashboard.html` are untouched.

## 5. Decisions for the owner and follow-ups

1. **Close `ws_norm` in favour of `tokenizer_norm`.** The spec text and the code agree; build no second normalizer.
2. **PR #34's owner:** decide whether Markdown hard breaks and the interior of an unfenced triple-quoted string are protected
   before any rule is ever approved for `on`; the multiline set's one remaining slice is whitespace inside a string literal.
3. **Stage order:** the fragment survey puts `ws_norm` just before `hoist`; the code-text survey puts `tokenizer_norm` before
   `toolsubset`, `prune` and `branch_prune`. Pick one when the `apply_more` stage is written. Running whitespace first also
   changes what `substring_hoist` and the fragment layers see (inferred; not measured).
4. **Spec guardrails PR #34 does not have:** a literal marker and a 50-token floor. Owner's call whether either is wanted.
5. If PR #34 is closed unmerged, the rule table in section 1 is this lane's starting point, and the mechanism is still
   owned by the code-text spec: reopen it as that layer, not as a second one.

## 6. Verification record (2026-12-21) and what is unverified

Observed: fetched `origin/dev` and PR #34's head by number (`git fetch origin pull/34/head`); read the fragment spec and
survey, code-text spec section 4, constant-propagation spec 3, multiline spec 1, net-new spec 1, and PR #34's full doc;
extracted the module and ran two probe scripts (the cases in section 2) from the scratchpad. A first probe printed `None` for the
output because I read the wrong field (`text`, not `out`); I fixed it before drawing any conclusion.
Not done: no tests (no code), no CI, no `reviewer`, `reviewer-qa` or UAT phase (nothing built), no real tokenizer count, no
look at the `rewrite`, `packing` or `nonllm-compress` worktrees (I read their specs and PR #34's account of them), and no
measurement on real traffic: the event store holds no prompt text.

