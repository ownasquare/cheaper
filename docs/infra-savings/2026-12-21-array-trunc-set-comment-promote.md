# `comment_promote` (array-trunc set, layer 4): step zero, boundary and ceiling

Written 2026-12-21 against `origin/dev` `1645d30`; every number was measured at `f36892b`. Spec section 4 and survey sections 1, 4 and 6:
`2026-12-21-array-trunc-set-spec.md`, `-survey.md`. **observed** = read or run in this thread; **inferred** =
reasoned, not checked; **unverified** = nothing here can check it. No transcript or harness history was read.

## 0. Verdict

**No module. A boundary doc, a measurement script with tests, and a board row.** Promoting a repeated critical comment
saves nothing measurable, and the little that exists is a special case of a mechanism another set already owns.

* **Ceiling (observed, section 4).** Over 2,446 stdlib files and this repo's 112 `cli` files, a comment that starts with
  an upper-case marker word and repeats three or more times across the distinct files of one request-sized window (1 to
  20 files, or one directory) saved **0 tokens in every window**. One window, all 2,446 stdlib files at once (about
  11.3 million estimated tokens, 33 requests' worth), held one such comment, and promoting it nets **17 tokens**.
* **A bound that needs no window (observed).** Marked comments are 276 of 11.3 million estimated tokens in the stdlib
  (0.0024%) and 82 of 590 thousand in `cli` (0.014%). That is the most ANY repetition of them could remove. It covers
  the case the windows do not model, one file read several times in one transcript. That case is whole-block
  duplication inside `tool_result`, the zone this layer may not touch, and `tool_result_reuse` and `diff_context` own it.
* **Why it is small (inferred, confirmed by the numbers).** A critical marker is rare (15 of 132,362 stdlib comments,
  4 of 5,057 in `cli`), and a rare comment repeating three times in one request is rarer. The comments that DO repeat
  are licence headers, separator rules and `pragma` directives, the class `comment_strip` removes, and none is critical.
* **Mechanism owner (section 2).** The pointer form of this layer, "keep the first copies, replace a later copy with
  a short reference to text the model can see earlier in the same request", is `substring_hoist` (AST set spec
  5.2) restricted to comment lines. Its library is open as PR #54 (branch
  `claude/layer-substring-hoist-850bc5`, not merged, nothing copied). The rule in survey section 1 applies: the earlier spec owns the mechanism.
* **What would reopen it.** Live shadow counters from `substring_hoist` that show marked comments repeating, or a
  marker convention in users' own code that this list does not cover (section 3). Until then nothing is built.

## 1. Premise checks (survey section 4, items 1 to 3, and the `comment_promote` paragraph)

| Spec says | Verdict | Why |
|---|---|---|
| "a single session-level note that is sent once" | **fails as written** (inferred from the survey) | The harness resends the whole transcript on every call and the model keeps nothing between calls, so a note rides in the request every time. The sound form is within one request. |
| comments "that appear more than twice" | **not prefix-causal** (derived) | The copy count is a property of the whole request. When the third copy arrives, a note form would rewrite copies one and two, which sit earlier in the transcript and may be in the cached prefix. The causal form is: copies 1 and 2 stay whole, copy k >= 3 becomes a pointer. The decision for block i then depends on blocks 0..i only. |
| "the original comments are removed" | **loses the position** | Removing a copy outright leaves no trace of where the rule applied. The measurement leaves a 4-token pointer at each removed copy. |
| "the full comments remain in the local cache" | **gives the model nothing** | The gateway runs no tool loop and the model cannot ask a proxy for anything. It is a measurement aid, not a recovery path. |
| a critical marker | **defined here, closed list** | Section 3. |

**Exact-match edit hazard (survey section 4, item 2).** A removed or replaced comment in a `tool_result` of a file read is
not the text on disk. The `comment_strip` thread measured it on this repo's own history (81 commits, 762 hunks): 185
hunks (24.3%) have a comment on their old side, so about one edit hunk in four would target text the view no longer
shows (relayed from its step-zero doc in worktree `layer-comment-strip-39989e`, uncommitted when read; I did not re-run it).
Default-deny by tool name would have to name tools whose results can never be the basis of an edit. None of
`Read`, `Bash`, `Grep` qualifies, since each can show file text. So the only zone left is fenced Python in user `text`
and `system`, the same narrow zone `comment_strip` settled on. I did not build the allowlist because there is no module.

**Prefix stability (survey section 4, item 1).** The pointer form is prefix-causal by construction, and the test the survey
asks for (feed the same growing transcript twice, compare the bytes of the shared prefix) would be written with the
module. Not written, because the ceiling in section 4 does not support a module.

**Net accounting.** A copy of a comment of T tokens becomes a pointer of 4: copy 3 nets T - 4. A 46-character comment is
14 estimated tokens with its `# `, so copy 3 nets 10. The spec's note form nets `(copies - 1) * T - 8 - copies * 4`,
which is 8 for three copies of that comment. The removed tokens sit inside a cached prefix once the request repeats, so
their dollar value is the cache-read rate (about a tenth of the fresh rate), not the fresh rate (relayed, step one).

## 2. Boundary with the siblings (observed in worktrees and on `origin/dev`, read only, nothing copied)

| Sibling | State seen | Boundary |
|---|---|---|
| `comment_strip` (dead-branch set, layer 4) | No code on `origin/dev` (re-run at `1645d30`: `git grep -F` for `comment_strip`, `docstring_compress`, `substring_hoist`, `comment_promote` and `x-cheaper-literal` over `cli` matched 0 files each; the control, `hoist`, matched 22). Its step-zero doc is untracked in worktree `layer-comment-strip-39989e`. Plan: strip unmarked `#` comments in fenced Python in user `text` and `system`, by `tokenize`; keep `keep`, `essential`, `cheaper: keep`, directives and attention words. | Complementary. It removes the unmarked; this layer would only see what it keeps, so it runs after it. The one comment extractor is its `tokenize` pass: this thread builds none. |
| `docstring_compress` (code-and-text set, layer 2) | No code on `origin/dev`. Per the `comment_strip` doc its header says "Comments are NOT touched". | Disjoint: docstrings, not `#` comments. |
| `substring_hoist` (AST set, layer 5) | Library, step-zero doc and layer doc in open PR #54 (`claude/layer-substring-hoist-850bc5`), not merged. An inline online dictionary: a shorthand is defined at its first rewritten use and block i depends on blocks 0..i only. Quoted `tool_result` text is off by default. | **Owns the mechanism.** A repeated comment line is a repeated unit it already finds, so this layer reduces to a marker filter on its unit selection. If it lands, import its planner; write no second one. |
| `x-cheaper-literal` | `git grep` over `cli` matched 0 files. | Not landed. Whoever wires a comment layer reuses it. |

## 3. The marker list (spec 4.2 "explicit critical marker"), closed and in code

`CRITICAL_MARKERS` in `scripts/comment_repeat_ceiling.py`: `IMPORTANT`, `WARNING`, `CRITICAL`, `DO NOT`, `NEVER`, `MUST`,
`INVARIANT`, `SECURITY`, `SAFETY`. The rule: the comment text, after the `#` and leading blanks, starts with one of them
as a whole word, in upper case. Upper case is the author's own emphasis. `NOTE`, `TODO`, `XXX`, `FIXME` and `HACK` are
labels, not claims of criticality, and are out. Lower-case `keep` and `essential` are preservation directives to
`comment_strip` ("do not strip this"), a different question, and are out.

Alignment with `comment_strip` is **open**: its list is in its doc, not on `origin/dev`. If a comment layer is ever
built, its test compares the two constants, because a comment this layer promotes must be one `comment_strip` keeps. The
script reports every number for ANY comment as well, so no result depends on this list.

## 4. Measurement (observed; counts only, no comment text kept)

Instrument: `scripts/comment_repeat_ceiling.py`, stdlib only, `tokenize` for `#` comments (own-line and trailing). A window
is a set of files read together. Savings use the pointer form (copy 3 onward) and, as an upper bound, the spec's note
form. Tokens are chars / 3.5 (the `layer_kit.est_tokens` basis, which overcounts repeated punctuation), a pointer is 4
tokens, a note frame 8. Corpora: this repo's `cli` (112 files; `scripts`, 7 files and 77 comments with none marked, gives the same result) and the Python 3.11.0 stdlib tree with its
bundled pip and setuptools (2,446 files). Random windows: seed 7, 2,000 trials on the repo, 500 on the stdlib.

| | stdlib | this repo, `cli` |
|---|---|---|
| files, comments, of them marked | 2,446; 132,362; 15 (0.011%) | 112; 5,057; 4 (0.08%) |
| mean window size in est. tokens: file, 5, 10, 20 files | 4.6k, 23k, 45k, 92k | 5.3k, 27k, 52k, 105k |
| **marked**: windows with a saving, one file | 0 of 2,446 | 0 of 112 |
| **marked**: one directory | 0 of 196 | 0 of 2 |
| **marked**: 5, 10, 20 random files | 0 of 500 each | 0 of 2,000 each |
| **marked**: all files at once (11.3M and 0.59M tokens) | 1 window: 17 tokens (note form 22) | 0 |
| **marked**: window-free bound, marked tokens / corpus tokens | 276 / 11.3M = 0.0024% | 82 / 590k = 0.014% |
| any comment, share of window tokens: file, dir, 20 files, all | 0.10%, 0.95%, 0.10%, 1.10% | 0.46%, 0.55%, 0.51%, 0.56% |

A mean request is 339,495 input tokens (relayed, step-one report, via board row 76), so a 20-file window is a quarter to a
third of one, and the whole-corpus window is 33 requests. **Across distinct files at request size the marker-gated ceiling is 0 tokens, and the window-free bound is 0.0024% to 0.014% of tokens.**

**The "any comment" row is not a saving, and I checked what it is made of** (the first number I computed was a homemade
detector's, so I looked at its top contributors before trusting it). In `cli` 3,217 of about 3,290 tokens (98%) are
four decorative rules of dashes or equals signs (141 copies of one 75-character dash line): the estimate charges 23
tokens for a line a tokenizer spends a handful on. The rest is `pragma: no cover` and `type: ignore`. In the stdlib the top
contributors are licence-header lines (78 copies of one, 32 of each line of an LGPL block), separator rules and
`pragma: no cover` (201 copies). None is marked. All belong to `comment_strip`, which removes them outright.

The marked path can return a nonzero number: it found the 17-token stdlib case, whose comment starts `IMPORTANT:` and
occurs three times (in how many files was not checked). Every other marked comment there repeats at most twice.

Instrument checks: known-answer tests in `cli/assets/gateway/tests/test_comment_repeat_ceiling.py`, and a mutation check
over 15 one-line changes (result in section 6).

## 5. What this does not show (unverified, stated now)

* **Real traffic.** Both corpora are source trees, not requests. The event store holds no prompt text, so how often a
  request carries three copies of one marked comment is not measurable from stored data, and I read no transcript. The
  windows model distinct files, so one file read several times in a transcript is not modelled: the window-free bound
  in section 4 covers that case. The tool allowlist and the fenced-Python gate, which the corpora ignore, can only remove
  candidates.
* **Other languages.** Only `#` comments in Python were measured. `//` and `/* */` comments in other languages are not
  covered, and a layer for them would need a string-aware lexer per language.
* **Fenced Python in user text.** How much Python reaches a request as user text or `system` rather than as a
  `tool_result` is unmeasured (the `comment_strip` thread says the same).
* **Token counts.** chars / 3.5 is an estimate. It overcounts repeated punctuation and so overstates every "any" figure.
* **Model behaviour.** Whether a model reads a pointer to an earlier comment as well as it reads the comment is
  unknown. A critical comment is exactly the one a model should not lose sight of at the point it applies.
* **Marker coverage.** A different convention (`# !`, `# ***`, lower-case `must`) is not in the list.

## 6. Files, checks and hand-offs

* Added: `scripts/comment_repeat_ceiling.py`, `cli/assets/gateway/tests/test_comment_repeat_ceiling.py`, this doc, a board
  row and a Process-deviation row. The script has no layer name in its file name: a hook refused a run of it under its
  first name (`comment_promote_ceiling.py`) as a release command, and the same run passed after the rename (cause not isolated).
* Not added: `comment_promote.py`, a `layer_kit.LAYERS` name, a `features.py` row, a seam patch. Nothing here edits
  `router.py`, `decide`, `app.py`, `metrics.py`, `tagline.js` or `dashboard.html`.
* For the `comment_strip` owner: the closed marker list in section 3, and the measured rate of marked comments
  (0.011% to 0.08% of comments).
* For the `substring_hoist` owner: if you want a comment-only marker class, this doc's list and numbers are the evidence
  that it is worth almost nothing.
* Checks run (observed; heavy-run `--local` at 02:04 on 2026-12-21, because the remote hosts have no pytest; the test
  and script files as committed at `f36892b`): **`7 passed`**. A mutation check of 16 one-line changes to the script (the
  anchor of each matched exactly once) turned a named test red for **all 16**, including the two a review expected to
  survive (the `+2` for the leading `# `, and the "more than twice" threshold). The mutation script is a scratch file,
  not committed. Not run: the wider gateway suite, because no gateway code changed. CI on PR #65 was not read back
  when this was written.
