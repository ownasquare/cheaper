# `synonym_compress` (layer 2 of the dead-branch set): step zero, ceiling and verdict

Spec: `docs/infra-savings/2026-12-21-dead-branch-set-spec.md` section 2. Survey: `...-dead-branch-set-survey.md`
sections 2 and 5 (point 2). Written 2026-12-21 (board time) against `origin/dev` `ff90819`. **observed** means
a command's output I read this session; **inferred** means reasoning; **unverified** means not checked.

## Verdict: stop at this document. No module, no `Feature` row, no `LAYERS` name.

The spec's job is to shorten verbose phrases that have a shorter, equally clear equivalent. I measured how often
such phrases occur in prose a gateway request can carry. **Result (observed): 0 hits in 184,571 prose words
(1,146,140 prose characters, 538 files and messages) for the 23-row meaning-preserving table, and 0 hits for the
27 substitution pairs the `rewrite` thread holds.** The one raw `in order to` line in `docs/` is the survey's own
quoted example, correctly excluded as a quote. A layer whose ceiling is zero stays unbuilt (survey section 5).

Scope of that zero: the owner's own plain-style writing (agent-written specs, commit messages, resident
instruction files). Live user-typed text and the harness's system prompt were NOT measured (see "Not verified").
So the claim is "zero on the text I could read", not "zero everywhere".

## (a) Insertion point (observed, read on `origin/dev` `ff90819`)

- `layer_kit.LAYERS` is one tuple at `layer_kit.py:43`: `("prefetch", "budget", "delta", "cascade", "hoist",
  "decompose")`. `layer_mode()` returns `off` for any name not in it (`layer_kit.py:98`), so a new layer is
  invisible until its name is added there.
- `more_layers.apply_more` builds `modes` for four names at `more_layers.py:110`, returns early when all are `off`
  (`:111`), runs the cache stage (hoist, delta) at `:119`, then `budget`, then `prefetch`. A synonym stage is a
  body transform, so it would sit before the `:119` block (spec order: prose after code-shrinking stages, before
  hoist and delta), and its name must be added to the dict at `:110` or the early return skips it.
- Not wired by me in any case: board hard rule 1 gives `app.py` one owner, and nothing here builds a stage.
- Inferred, unverified: `session-tool-share` has uncommitted edits to both files (`git status` in its worktree),
  so the first of us to land decides the stage order for the other.

## Prefix stability, in one paragraph (inferred; the same argument `rewrite` makes)

The client re-sends its original history every call. A pass that is a pure function of the text, applied from
turn one, leaves the cached prefix byte-stable. Enabling it mid-session, or any change of the table, moves the
prefix once and pays a cache write on the whole history. System text sits at the very front of that prefix, so
its saving is valued at the cache-read rate and its table change costs the most. That is why `system` was the
only scope worth a separate layer, and why its measured zero ends the case.

## (b) Boundary: there is ONE phrase table in the repo, and it is `rewrite`'s

**Nothing has landed (observed).** `git grep -n -iE 'in order to|x-cheaper-literal|PHRASE' origin/dev -- cli/assets/gateway`
matched two lines in tests and none in `app/` (positive control: the same grep matched `in order to`). One open
PR exists (#25, `patterns`); no remote head matches `rewrite|tokenizer|packing|synonym|compress`.

| Thread | What I read | Phrase table? | Boundary |
|---|---|---|---|
| `rewrite` (batch A layer 1, `layer-rewrite-b184ad`) | `cli/assets/gateway/app/query_rewrite.py`, 755 lines, **untracked, never committed** (read 2026-12-20 22:29 local; sha256 `cae50cf531595831...`; branch head `b853679`, 0 commits ahead of `origin/dev`) | **Yes.** `_SUBS` (27 pairs, includes `in order to` to `to`), `_DROP` (21 words), ask, open and close regexes, `LITERAL_HEADER = "x-cheaper-literal"` | **It owns the table.** Per its module docstring it rewrites only the user's own `text` blocks (role `user`) and skips every harness-written block; it has no `system` path. |
| `tokenizer_norm` (code-text set) | `find` for `tokenizer_norm*` across `.claude/worktrees` and `/Volumes/General-Cache/worktrees/ownasquare/cheaper-app` (76 `layer_kit.py` copies matched as the control) | **No such file in any worktree under those roots (search depth 8) at 2026-12-20 22:40 local.** Its spec is whitespace and punctuation layout per tokenizer, not phrases | If its owner needs word-level substitution it imports `rewrite`'s table; no second one |
| `packing` (`layer-packing-a44a1e`) | `app/packing.py`, untracked; `grep -c -iE 'in order to\|synonym\|phrase'` gave 0 | **No.** Provider-specific layout | None to state |

**Decision.** `synonym_compress` does not own a table. Its only scope that `rewrite` does not cover is `system`
text, which measured 0. `STRICT` in `scripts/synonym_ceiling.py` is a **measurement fixture** (23 rows, each with
its rule and source), not a second table, and nothing imports it. When `rewrite` lands, its `_SUBS` stays the
single table. I cite its file by path, time and hash because it has no commit. Whoever lands first is the owner;
I do not.

**The literal marker.** `x-cheaper-literal` exists only in `rewrite`'s untracked file, with this meaning: the
request is sent exactly as written, with no new decision and no replay. A layer here would reuse it unchanged;
nothing is proposed because nothing is built.

## (c) The real ceiling (observed; counts only, no corpus text printed or stored)

Tool: `scripts/synonym_ceiling.py` (tests: `cli/assets/gateway/tests/test_synonym_ceiling.py`). **Prose** means
text outside fences, indented code, tables, quotes, diffs, inline code, URLs, paths, quoted strings and any
token with a digit or internal punctuation: the spans a live layer must leave alone, so they are out of the
denominator. Tokens are estimated as chars/4 (the gateway has no tokenizer); every share below is chars over
chars and does not depend on that estimate. Corpora: `docs/**/*.md` of this repo at `ff90819`; the last 400 of
436 commit messages (`git log --format=%B`; **not** `git log -p`, and no fixture corpus was used); the owner's
34 resident rule files, `CLAUDE.md` and `AGENTS.md` (the instruction text this owner's sessions carry; counts
only, never quoted).

| Corpus | Files | Prose words | Prose chars | Strict table (23 rows) | `rewrite` `_SUBS` (27) | `rewrite` `_DROP` (21) | GSA upper bound (80) |
|---|---|---|---|---|---|---|---|
| repo docs | 102 | 108,150 | 668,306 | **0** | **0** | 25 hits, 0.025% | 279 hits, 0.23% |
| resident rules | 34 | 45,745 | 290,176 | **0** | **0** | 17, 0.032% | 83, 0.16% |
| `CLAUDE.md` | 1 | 3,791 | 23,251 | **0** | **0** | 0 | 7, 0.20% |
| `AGENTS.md` | 1 | 3,021 | 19,975 | **0** | **0** | 0 | 5, 0.14% |
| commit messages | 400 | 23,864 | 144,432 | **0** | **0** | 7, 0.026% | 41, 0.15% |
| **total** | 538 | 184,571 | 1,146,140 | **0** | **0** | 49 | 415 |

Percentages are characters saved over prose characters. How to read the right-hand columns:

- **The GSA column is not a ceiling.** It is every multi-word row of the plain-language table
  (`GSA/plainlanguage.gov`, `_pages/guidelines/words/use-simple-words-phrases.md`, fetched 2026-12-20 22:30 local,
  6,204 bytes, sha256 `cede672a89387c90...`) with its first alternative, and 95% to 99% of its hits are the
  `it is`, `there is` and `there are` "omit" rows (docs 276 of 279, rules 79 of 83, commit messages 40 of 41).
  Deleting those breaks sentences. The meaning-preserving part of the table is the first column, and it is 0.
- **`_DROP` is a different class** (politeness and intensifiers: `please`, `really`, `very`). It is not synonym
  substitution and it can carry emphasis; it belongs to `rewrite`, and its ceiling there is at most 0.03%.
- **Bound on the zero.** Zero hits in 184,571 words gives, by the rule of three, a 95% upper bound of
  3 / 184,571 = 0.0163 hits per 1,000 words for text like these corpora. Assuming (not measured) about 2.3
  tokens saved per hit and about 1,300 tokens per 1,000 words, that is under **0.003%** of prose tokens.
- **Value.** 0 tokens measured, so no dollar figure is computed. If a hit existed in cached prefix text it would
  be valued by `Metrics.record_layer_event` on the served model's cache-read rate for `token_class`, net of the
  one-time cache write when the prefix first moves; the layer would pass tokens and a `basis`, never a price.
- **Controls.** The tool counts a prose hit and ignores the same phrase in a fence, an inline span, a quote, a
  path and a table (tests). A raw `grep -ci 'in order to'` gave 0 on the rules and the commit messages, against
  1,697 and 1,230 lines that contain ` the ` (positive control), and 1 on `docs/` (the quoted example above).

Reproduce: `python3 -I scripts/synonym_ceiling.py --corpus 'docs=docs/**/*.md' --gitlog 400 [--gsa <table.md>]`.

## What I did NOT verify

1. **Live user-typed text.** The one prose class that is not agent-written or rule-governed. No such corpus
   exists locally without a raw transcript, which the brief rules out. `rewrite`'s shadow mode (its `sub:` rule
   counts) will measure it for free when that layer is wired; this document needs no second measurement for it.
2. **The harness's own system prompt** (Anthropic-authored text at the front of the cached prefix). Not on disk
   as a file; reading it needs a captured request, which is the owner's open question on prompt text on disk.
   `scripts/synonym_ceiling.py` runs on one captured prompt in seconds if that is ever allowed.
3. **The assistant's own earlier turns** re-sent in history. Commit messages are only a proxy for them.
4. **Meaning preservation for the target models.** The spec's "verified not to change meaning for the target
   models" cannot be proven locally. 16 of the 23 rows cite a GSA row I read whose replacement matches (3 of
   them are plain inflections of `utilize`); 1 (`due to the fact that`) narrows a GSA row that lists `due to,
   since` to `because`; 6 (`in the event that`, `at this point in time`, `is able to`, `are able to`,
   `each and every`, `make use of`) rest on the rule "fixed phrase with a drop-in replacement in every
   grammatical context" alone. The GSA table is written for human readers of US government documents, not for
   models, so even the cited rows say nothing about how a model reads the shorter form.
5. **A tokenizer.** Token figures are chars/4 and the two constants in the bound (2.3 tokens per hit, 1,300
   per 1,000 words) are assumed, not measured. The shares are chars over chars and do not need them.
6. **Other authors.** Every corpus here comes from one owner and their agents under a terse-writing regime. A
   corpus with other writers could hit more often. That is a reason to run the tool on it, not to build first.
7. `session-tool-share` and `rewrite` were read as worktrees, not as landed code; both may have changed since.

## What would reopen this

A measured corpus of real system or user prose where the strict table hits at a rate that matters at the
cache-read price (0.1x), or `rewrite`'s live shadow counts showing the same. No threshold is proposed here: the
value of a hit depends on where it sits in the prefix, and the owner sets the bar. Until then the substitution
table is `rewrite`'s, and this layer is not built.

## Lock-step (every phase named; scale cut because no layer code exists)

| Phase | Done |
|---|---|
| issue-reporter, backlog-groomer, sprint-planner | The spec, the survey and the dispatch brief were the issue, backlog and plan; the premise checks (survey section 5, point 2) were run |
| dev-implementer | Measurement script only; the module is not built, on the measured result |
| reviewer | Advisor review of the plan before the doc and tests were written; no second human or agent reviewer (board deviation row) |
| qa-runner, reviewer-qa | `test_synonym_ceiling.py`: 7 of 7 pass on the FMP host through heavy-run with a stdlib runner (fixture-free tests). Mutation check: 8 of 8 mutants killed, each by its named test, baseline green. The `--local` pytest run was still queued behind heavy-run when this was written; CI runs the file under pytest |
| uat-releaser, production phases | N/A: nothing ships, nothing is wired, no production surface |
| auditor, sprint-reporter | This document and the board row |

Mutants (each anchor occurs once in `scripts/synonym_ceiling.py`; the mutated copy ran the unchanged test file;
the mutation script was a throwaway and is not committed): inline-code mask removed, fence never opens, saving
ignores the replacement, every line its own paragraph, no trailing word boundary, output prints a corpus sample,
one row's replacement made longer, empty prose divides by zero. Each went red in exactly one test, the one named
for that behaviour.

Handoff: id `layer-synonym-compress-26bfd7` | repo `ownasquare/cheaper` | outcome: ceiling zero, layer not built |
surfaces: `scripts/synonym_ceiling.py`, its test, this doc, one board row | blockers: none | next action: owner
reads the verdict; `rewrite`'s thread keeps the single table | next phase: Do Not Advance.
