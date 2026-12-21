# Dict-norm set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific) against `origin/dev` `a22fd08`, before the six sub-threads
started. Spec: `docs/infra-savings/2026-12-21-dict-norm-set-spec.md` (owner text, verbatim). **observed** means I read
it in git on that commit this session; **relayed** means a sibling survey or the board says it and I did not re-read
the code; **inferred** means not checked, so verify it in your step zero.

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5),
`2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-code-text-set-survey.md` (section 4, point 1: code the
model must quote back), `2026-12-21-dead-branch-set-survey.md` (sections 3 to 6, the fullest current rule set) and
`2026-12-21-import-prune-set-survey.md` (section 1: the earlier spec owns the mechanism). Also
`2026-12-21-step-one-traffic-measurement.md` for what the real traffic looks like.

## 1. Overlap: five of six layers have a named sibling (observed in the docs, contents of branches unread)

None of the six module names (`dict_norm`, `const_table`, `length_prior`, `regex_simplify`, `arg_elide`,
`alias_control`) appears anywhere on `origin/dev` at `541459a`: `git grep -l -i` over the whole tree matched nothing,
and the same command form matched `dollars_avoided` in nine files (the positive control). The spec says none of its
techniques was specified before. Its own exclusion list names layers other threads have specified since.

| Your layer | Sibling (spec) | What the sibling says | Verdict |
|---|---|---|---|
| `dict_norm` | fragment set "Whitespace and Punctuation Normalization" (section 4), code-text `tokenizer_norm`, `var_elision` | text-level normalization of the same blocks | **Different edit** (dedupe and reorder dict keys), same parse domain. Agree with the owner of the first stage that parses a block. |
| `const_table` | fragment set `fragment_cache` (section 2) and `boilerplate_extract` (section 5), AST set `substring_hoist`, shipped `hoist.py` | a session-level reference table, with pointers replacing later copies, "sent once" | **Near-strict duplicate of `boilerplate_extract`.** Yours is "a repeated constant value"; theirs is "a block that appears more than twice". Say what a constant is that a boilerplate block is not, or fold in. `hoist.py` only places cache breakpoints. |
| `length_prior` | **shipped `budget`** (`output_budget.py`, `output_budgets.json`), constprop set `adaptive max-tokens` (section 2), layers-c `short_answer`, import-prune `stop_opt` | a per-task-class output hint appended to the last user turn, default off | **Partial duplicate of the shipped layer.** The slice `budget` lacks is a LEARNED per-class table. Read `docs/infra-savings/2026-12-21-more-layers-budget.md` first. |
| `regex_simplify` | constprop set "Local Format-String Simplification" (section 6; its module name is not in the headings I read) | rewrites string-pattern literals in code | different literal kind; coordinate on the shared "string literal in code" scanner |
| `arg_elide` | batch A `elide` (predictive tool elision), AST set `pre_inject` (its mirror image), `toolsubset`, `tool-result-reuse` | tool definitions and tool results the model will not use | **Overlaps `elide` and `toolsubset`** on `tools`. Say which part of the request each of you edits. |
| `alias_control` | import-prune `import_prune`, AST set `dead_code`, dead-branch `entity_coref` | import lines; aliasing of names | **Partial duplicate** of the import half. Python imports only; see section 4. |

Worktrees seen on the board's last read, all unread: `rewrite`, `toolsubset`, `prune`, `race`, `patterns`, `quota`,
`structured-output`, `external-memory`, `incremental-tools`, `template-select`, `packing`, `tool-result-reuse`,
`ast-diff`, `dead-code`, `relevance-decay`, `substring-hoist`, and the layers3 set. **Rule: the earlier spec owns the
mechanism.** You build only the slice no earlier layer covers. If nothing is left, your deliverable is a one-page
boundary doc with the evidence, your board row and `LANE DONE`, with no code. That is a valid result, not a failure.
Before step one and again before your PR run `git fetch`, `git grep` your module name and each sibling's on
`origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat` on any sibling worktree you overlap. Read sibling
worktrees only: never edit, commit in or remove one. Reuse only what has landed; never copy from an unmerged branch.

## 1b. Four newer sibling sets landed on `origin/dev` while this was written (inferred: I read their spec headings only)

`setnorm-set`, `intern-set`, `multiline-set` and `array-trunc-set` (spec files under `docs/infra-savings/`; the intern,
multiline and array-trunc surveys are also there and unread by me). Read the sections named below before step one.

| Your layer | Newer sibling (spec section) | Verdict (inferred from the headings) |
|---|---|---|
| `dict_norm` | setnorm §1 "Local Set Literal Sorting and Deduplication"; array-trunc §1 array literal truncation; intern §3 numeric literal compression | **Twin mechanism, different container** (sets vs dicts): one sort-and-dedupe helper, not two. Agree with that thread who writes the literal parser; the later one imports the first. |
| `const_table` | intern §1 `string_intern.py` ("Local String Internment for Repeated Literals"); multiline §2 error-message templating; setnorm §2 exception-handler extraction; intern §4 template specialization | **Likely strict duplicate of `string_intern`** (a repeated literal becomes a short reference). If it covers the mechanism your deliverable is a boundary doc. |
| `length_prior` | constprop §2 adaptive max-tokens; array-trunc §3 stop-sequence extension; multiline §3 adaptive top-p; setnorm §3 presence-penalty | The request-side output-shaping family. Shipped `budget` plus constprop §2 own the mechanism. |
| `regex_simplify` | multiline §6 boolean-expression simplification; array-trunc §6 parenthesization reduction; setnorm §6 slice simplification; constprop §6 format-string simplification | The "shorter equivalent expression" family. `ast.unparse` re-serializes a whole block and drops comments, so prefer an offset-based text-span rewrite; agree on one shared helper. |
| `arg_elide` | setnorm §5 tool-result field pruning; intern §6 prefetch elision; multiline §5 context-block merging | Different targets (results, not definitions), both edits of `tool_result` or `tools`. |
| `alias_control` | setnorm §4 env-var reference collapsing; multiline §4 path normalization | The "name and reference rewrite" family. |

## 2. What the code shows (observed at `a22fd08` unless marked)

- `layer_kit.py:43`: `LAYERS = ("prefetch", "budget", "delta", "cascade", "hoist", "decompose")`, one line.
  `layer_mode()` (line 90) returns `off` for any name not in it. `LATENCY_BUDGET_MS = 200.0` (line 50). `timed()` is at
  line 191 and `est_tokens(chars)` at line 300 (`chars / 3.5 + 1`, deliberately high, relayed from the dead-branch
  survey). There is no tokenizer.
- `more_layers.py:103`: `apply_more(...)` returns `(body, headers, on_complete)` and acts for `family == "anthropic"`
  only (relayed). It never raises (relayed).
- **Dollars.** `metrics.py:583` has the `dollars_avoided REAL` column and `record_layer_event` is at line 744, with
  `tokens_avoided`, `tokens_spent`, `calls_avoided`, `model`, `token_class`, `basis`, `detail`. The call values dollars
  itself on the served model's rate, and stores NULL when the model is not in the catalog. A layer passes tokens, a
  `token_class` and a `basis`, never a price. So the spec's tokens-avoided and dollars-avoided categories already exist
  apart from routing savings; rendering them in the peek tagline and the dashboard is a separate follow-up, not v1.
- `task_class.classify(body)` marks `code_fix` and `code_gen` correctness-critical (relayed): layers leave those alone.
- No tree-sitter in the tree (relayed): Python's stdlib `ast`, `tokenize` and `re` are the only parsers.
- `app/hoist.py` and `app/delta_context.py` only place `cache_control` breakpoints; neither rewrites text (relayed).

## 3. Collision rules (the earlier surveys' rules, restated for your names)

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, one name per line; on a conflict keep both. Appending is NOT a one-line edit: it breaks `test_layer_kit.py:30-31`, `test_features.py:53` and `test_layers_endpoint.py:61` (board, template-select row), and `features.py` needs a row. Until then your code takes the mode as an argument and tests it directly. |
| `apply_more` stages | Body transforms only. `dict_norm`, `regex_simplify` and `alias_control` are code-block stages: after whatever the earlier batches landed (`rewrite`, `partial_eval`, `dead_code`, `import_prune`, `ast_diff`, `type_strip`, `docstring_compress`), before `toolsubset`, hoist, delta and budget. `const_table` runs after them (it sees final text). `length_prior` is a request hint and runs after `budget`, by the same rule. `arg_elide` edits `tools` and is never a body stage in v1. Follow whichever order landed first and record it. Library, tests and doc first; the wiring is its own small PR, rebased right before. |
| `features.py` | One `Feature(...)` row each, `wired=False` until something calls it; `proof=` says what is not measured. Owner rule 2026-12-20: every net-new token-saving feature gets an admin on/off control. |
| `app.py`, `_forward` | Not yours (board hard rule 1). A `git apply` patch plus a cover note under `docs/infra-savings/`. |
| `tagline.js`, `dashboard.html` | Not edited in v1. The dispatcher renders tokens and dollars once two layers log cleanly. Never add layer savings to routing savings. |
| `router.py`, `fingerprints_*`, effort code | Never edit. The owner's non-negotiable. |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Rules every layer follows, and the premise checks (all inferred until you check them)

1. **Exact-match edit hazard (all six).** A harness edits a file by exact string match on text the model copied from
   a `tool_result`. The gateway runs no tool loop, so the spec's "the original remains in the local cache" has no wire
   path: the model cannot ask a proxy for it. A changed view that diverges from the file breaks a later edit, and the
   retry costs more than the saving. Default scope is user `text` and `system` blocks, never a `tool_result`, unless a
   `shadow` measurement shows a later `tool_use` input never contains text that exists only in the original.
2. **Prefix stability.** The client re-sends its original history each turn. A changed block must be a pure function
   of its own content (memoize by content hash, in memory, bounded) or the cached prefix moves. Cache reads are 98.2%
   of input tokens and 76.3% of input spend (step-one doc, relayed). Report net tokens, not gross.
3. **Net accounting, shadow first, never raise, latency, no prompt text stored.** `tokens_avoided` is net of any cache
   write or miss the change causes (a net loss goes in `tokens_spent`); `shadow` records what the layer would have done
   and never changes a request; nothing defaults to `on`; a fault, a bound exceeded or a timeout leaves the body
   unchanged; p95 added under 200 ms, measured with `layer_kit.timed`; counts, hashes and sizes only, and a "cache" is
   an in-memory bounded memo (prompts on disk need the owner's word, still open). Kill switches: `CHEAPER_LAYER_<NAME>`,
   `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`.
4. **Honest results.** A near-zero ceiling is a result and the layer stays off. "Not possible as specified" is
   acceptable. No raw transcripts: build fixtures and measure on this repo's own sources and `git log -p`.

Per layer:

- **`dict_norm`.** **Sorting saves no tokens**: it permutes the same keys, so the whole saving is the duplicates, and a
  duplicate key in a literal is a linter error and rare. Sorting can change meaning: iteration order is insertion order
  in Python 3.7+, and JSON consumers sometimes rely on it. Python `ast` literal dicts and JSON via `json` with
  `object_pairs_hook` (duplicate detection) are the two parsers. First measure over this repo's Python and JSON: how
  many dict literals have 6 or more keys, how many have a duplicate key, and the tokens a dedupe would save. Expect a
  ceiling near zero. A dedupe-only layer (no sort) may be the honest v1, or a boundary doc.
- **`const_table`.** "Sent once" needs a place to send it. The system prompt and `tools` sit at the front of the
  cached prefix, so a table that grows mid-session moves the prefix. Define "constant" (a string, number or path
  literal repeated verbatim), compute the break-even count from the reference cost (marker plus id, about 3 to 5
  tokens) and the table-entry cost, then count real repeats inside ONE request (the client re-sends history, so a
  cross-turn table is a repeat of the same request's content). A reference the model copies into a `tool_use` input
  writes a broken path (the dead-branch `entity_coref` finding): never rewrite anything that can become a tool
  argument. Decide against `boilerplate_extract`, `fragment_cache` and `substring_hoist` explicitly.
- **`length_prior`.** The shipped `budget` appends its hint to the last user turn on purpose: a `system` edit moves the
  cached prefix, so the spec's "short system note" must not be built. The gateway holds output counts only:
  `budget.out_n` and `budget.out_sum` give a mean per class and group, not a median, and `on_complete` carries no
  `stop_reason`. Check whether any task class has a historical median under 120 tokens (the classes in
  `output_budgets.json` are 400 to 2000, so the population may be near empty) before writing code. Never a critical
  class. The earlier layer owns the mechanism: your slice is the learned table, as a pure function that proposes
  `output_budgets.json` values, or "fold into `budget`".
- **`regex_simplify`.** The flavor is unknown (Python `re`, PCRE, JavaScript, RE2, POSIX): a rewrite valid in one is
  wrong in another, so claim only what you can parse, which is Python `re` literals reached via `ast`. Unsafe by
  construction: `[0-9]` to `\d` (a `str` pattern's `\d` matches Unicode digits unless `re.ASCII`), dropping `(?:...)`
  before a quantifier, unescaping a character that is special in another flavor. Verify equivalence by test: compile
  both, run a corpus and `re.fullmatch` agreement over generated strings. A 40-character pattern saves about two to
  four tokens: measure the share of tokens that sit in regex literals in this repo's sources first.
- **`arg_elide`.** The gateway sees no tool CALL being formed; the model writes calls. What it can edit is the tool
  DEFINITION (`tools[].input_schema.properties`), which sits at the very front of the cached prefix, so each elision
  rewrites the whole cache (the dominant cost, point 2) and the harness validates tool inputs against its own schema.
  "The full argument list remains available for retry" has no wire path. Observation that may make usage tracking
  cheap: the client re-sends earlier `tool_use` blocks, so which optional arguments were used is readable from the
  request's own history with no cross-turn store. Phase two, as the spec says: a feasibility doc, a shadow library that
  counts optional-parameter tokens never used in the request's own history and the net after a cache break, and no
  wiring. Decide against `elide` and `toolsubset` first.
- **`alias_control`.** As specified it cannot save tokens: keeping a unique alias is a no-op and expanding a colliding
  one ADDS tokens. The only saving is the reverse, shortening a long dotted name through a new alias, which is a
  rewrite of every use site in the block (a rename pass, with shadowing and exact-match hazards) plus an import line.
  Python only, by `ast`; JS and TS imports have no parser here. Measure first: how many `import a.b.c` or
  `from x import y as z` lines and qualified-name uses in this repo's Python, and what shortening them would save.
  Likely result: ceiling near zero, boundary doc, folded into `import_prune` and `entity_coref`.

## 5. Phases, merge policy and definition of done

Phase one (spec section 7): `dict_norm`, `regex_simplify`, `alias_control` (local, measurable; each starts with the
boundary and ceiling check and may end as a boundary doc). Phase one-b: `const_table`, `length_prior`. Phase two:
`arg_elide`, which ends at a feasibility doc and a shadow-only library and wires nothing. All six start together, each
writes its step-zero doc first, and all ship off by default. Several may honestly end at a doc.

Merge policy: open a PR to `dev`; do not merge your own; the dispatcher reports it ready and the owner decides, in phase
order. After it merges, remove your worktree and branch yourself.

Done: step-zero doc, then code; tests that fail without the change (the spec's section tests are the floor, not the
ceiling); a mutation check (break the line the assertion reads, see the named test go red); kill switches tested (env,
header); p95 measured with `layer_kit.timed`. Names: `cli/assets/gateway/app/<layer>.py`,
`cli/assets/gateway/tests/test_<layer>.py`, `docs/infra-savings/2026-12-21-dict-norm-set-<layer>.md` (what it does,
why, what it affects, what is unverified, the section 1 boundary and the result of each section 4 check). Gateway pytest
through heavy-run `--local --reason <one-token-reason>` with the Python 3.11 path from the memory note, explicit paths
chosen by blast radius, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, never the whole suite, never
piped, read the pytest summary line. A sparse tree needs `cli/src`, `cli/test` and `cli/scripts` for the store parity
tests. Your own board row, and a Process-deviation row for any lock-step phase you skip. Never edit the main checkout.
End your last message with `LANE DONE` only when the PR (or the boundary doc) is on `origin/dev` or open, CI is read
back, your row is updated and nothing is unreported; otherwise `LANE OPEN: <what is left>`.
