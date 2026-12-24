# Array-truncation set: survey, collision map and premise checks

Written by the dispatching thread on 2026-12-20 (Pacific) before the six sub-threads started. Code read at `c4c6e45`;
`origin/dev` was `96dd963` when I last checked (it moves every few minutes). Spec:
`docs/infra-savings/2026-12-21-array-trunc-set-spec.md`. **observed** means I read it on `origin/dev` this session;
**relayed** means a sibling survey or the board says it and I did not re-read it; **inferred** means not checked, so
verify it in your step zero.

Read first, they apply to you unchanged: `2026-12-20-net-new-layers-survey.md` (sections 1 to 3 and 5: the seam shape,
shared lines, prefix stability, net accounting, shadow first, never raise, latency, no prompt text stored, honest
results, definition of done), `2026-12-21-layers-c-survey.md` (sections 3 to 7), `2026-12-21-import-prune-set-survey.md`
(its section 4 premise on the exact-match edit hazard, which applies to four of your six) and
`2026-12-21-step-one-traffic-measurement.md`. The six-layer feasibility doc, section 4 ("Provider facts"), is the source
for the history-rewrite hazard below.

## 1. Overlap (observed in the docs)

The spec says none of these was specified before. Thirteen other sets are on `origin/dev`, and between them they cover most
of your names. Spec landing order (commit time from `git log --diff-filter=A`, 2026-12-20 Pacific): net-new 22:08,
unique-layers 22:12, AST 22:15, layers-c 22:17, code-text 22:18, import-prune 22:21, dead-branch 22:24, constprop
22:25, fragment 22:25, intern 22:29, **this set 22:29**, then dict-norm, multiline and setnorm (22:29 to 22:30). I read
the spec sections cited below, not those sets' surveys or any code; where a row says "heading only" I read just the
heading. Spec order is not build order: the sibling whose CODE lands first owns the mechanism.

| Your layer | Sibling (spec section) | What the sibling says | Verdict |
|---|---|---|---|
| `array_trunc` | constprop `tool_compress` (4.2) | "Long lists are truncated to the first N and last M elements with a count of omitted items"; skipped under 200 tokens and for tools "marked as needing full fidelity". Also constprop duplicate-line collapse (3, heading only), intern `num_compress` (3) | **duplicate on paper, resolved the other way (section 8)** |
| `sig_cache` | AST `substring_hoist` (5.2), intern `string_intern` (1.2), fragment `fragment_cache` (2.2) and `boilerplate_extract` (5.2) | repeated text replaced by a short pointer or reference, first occurrence kept | **four siblings, one mechanism**; yours is signature-aware keying only |
| `stop_extend` | import-prune `stop_opt` (3.2), constprop `max_tokens_adapt` (2.2), layers-c `short_answer`, shipped `budget` | a per-vendor table of extra stops merged into the request's stop list; a per-TASK-CLASS `max_tokens` from a rolling percentile | **duplicate of the mechanism and of the key**: constprop already keys by task class |
| `comment_promote` | dead-branch `comment_strip` (4), code-text `docstring_compress` (2) | strip unmarked comments and keep marked ones; compress non-critical docstrings | complementary: they remove the non-critical, yours dedups repeated critical ones; one comment extractor |
| `sum_trigger` | constprop `eviction_predict` (5.2), AST `relevance_decay` (2.2), import-prune `context_pack` (6.2), `prune`, `branch_prune`, shipped trim | turns since each block was last referenced, "advisory to the existing pruning layers" | **near duplicate** of `eviction_predict`; yours scores cost per reference, theirs reference frequency |
| `paren_reduce` | constprop `format-string simplification` (6) and `constant propagation` (1) (headings only), intern `cf_flatten` (5), dead-branch `dead_branch` (1, heading only), layers-c `partial_eval`, import-prune `const_fold`, code-text `type_strip` | each rewrites a parsed code block | same parser, different edit |

Landed after this set (headings only, so the match is by name): dict-norm `Session-Level Constant Table Extraction`,
`Adaptive Output-Length Prior Based on Task Class`, `Local Regex Simplification`; multiline `Session-Level Error-Message
Templating`, `Local Boolean Expression Simplification`; setnorm `Session-Level Common Exception-Handler Extraction`,
`Local Slice Notation Simplification`. They sit in the same three families: repeated-text pointers (`sig_cache`), a
task-class output prior (`stop_extend`), and parsed-expression simplifiers (`paren_reduce`). Read them before your PR.

Intern 1.2 and fragment 2.2 both say a "local assembler" expands the reference before the provider call. My grep for
`assembler` in `cli/assets/gateway/app/*.py` did not match (when I looked again my worktree's sparse list no longer held
`cli/assets/gateway`, cause not checked, so I could not re-run it with a positive control); nothing observed on `origin/dev` expands a reference, and
the model cannot. Treat that as a premise to check, as section 4 does for `sig_cache`.

Worktrees at `96dd963`: none is named for these six, and none holds an unmerged infra-savings doc for them (the three
that hold one are `midstream-cap`, `request-collapse` and `session-tool-share`). Only `session-tool-share`,
`midstream-cap` and `layer-dead-code-c6128b` are ahead of `origin/dev` (1 commit each), counted with
`git rev-list --count origin/dev..<branch>`. `dead-branch-dispatch` has 0 commits and a clean tree.

**Rule: the earlier spec owns the mechanism.** You build only the slice no earlier layer covers. If nothing is left,
your deliverable is a one-page boundary doc with the evidence, your board row, and `LANE DONE`; no code. That is a
valid result, not a failure. Before step one and again before your PR run `git fetch`, `git grep` your module name and
the sibling's on `origin/dev`, and `git -C <worktree> log origin/dev..HEAD --stat`. Read sibling worktrees only: never
edit, commit in or remove one. If a sibling's PR lands first, reuse its function, or close yours with a comment that
keeps your evidence. Never copy from an unmerged branch.

## 2. What the code shows (observed unless marked)

- None of `array_trunc`, `sig_cache`, `stop_extend`, `comment_promote`, `sum_trigger`, `paren_reduce` exists on
  `origin/dev`: `git grep -il <name>` matched 0 files each and no remote branch has the name (positive control: `hoist`
  matched 21 files).
- The seam is `more_layers.apply_more(body, headers, *, req_headers, session, model, record_event, family, env) ->
  (body, headers, on_complete)`. It acts for `family == "anthropic"` only, never raises, isolates each stage, and runs
  hoist, delta (skipped when the body already has a `context_management` edit), then budget, then prefetch. Stage order
  across batches is the one the layers-c and code-text surveys fix (relayed): body-strip stages first, caches next,
  request parameters last. So `array_trunc`, `sig_cache`, `comment_promote`, `paren_reduce` are body stages;
  `stop_extend` sets a request field and runs after `budget`; `sum_trigger` has no stage in v1.
- `layer_kit.LAYERS` is one tuple. `test_layer_kit.py:30-31` pins it exactly (the tuple and `len(set(...)) == 6`);
  `test_features.py:50` and `:53` require every `Feature` with `states == MODES` to be in `LAYERS` and the two sets to be
  equal. Registering a name therefore means: the tuple, one `Feature(...)` row, and relaxing those pins. Every sibling set
  must do the same, so expect conflicts: relax the pins to "expected names are a subset, no duplicates" in whichever
  registration lands first, and on a conflict keep both sides. Until then take the mode as an argument and test it
  directly.
- `Metrics.record_layer_event(layer, *, tokens_avoided, tokens_spent, calls_avoided, model, token_class="cache_read",
  request_id, session, basis, detail, ts)` values dollars itself from `model`, the row's day and `token_class`
  (`metrics.py` near line 787: `cache_read` is priced at the cache-read rate, ANY other value at the fresh-input rate;
  `tokens_spent` is not valued). So spec section 7's separate tokens and dollars cost nothing extra, and
  `layer_summary` already keeps layer savings out of the routing savings. **There is no output-token class**: tokens
  `stop_extend` avoids would be priced at the input rate, an understatement labelled as a fact. `stop_extend` claims no
  dollars until the store learns an output class; `metrics.py` is not yours, so say so to the owner in your doc.
- Prompt savings must be priced at the rate the removed tokens would have billed. Cache reads are 98.2 % of input
  tokens but 76.3 % of input spend (relayed, step one), and a full-price count overstates a cached saving about 9.7x
  (relayed, board row 72). Use `token_class="cache_read"` for blocks that sit inside a cached prefix, name the choice in
  `basis`, and report net tokens.
- `x-cheaper-literal` does not exist: `git grep` matches only docs (the net-new survey proposes it, the AST and
  import-prune surveys defer to it). Three of your guards ("content marked as needing full fidelity", "expressions
  marked as needing explicit parentheses", "a block the user has marked as required") need a marker. Read `origin/dev`
  first; if no sibling landed one, `array_trunc` proposes `x-cheaper-literal` (the likeliest first user) and the others
  import it. `_fwd_headers` strips `x-cheaper-*`, so read it from `req_headers`.
- `cli/assets/gateway/app/*.py` has no `stop_sequences` or `"stop"` key (positive control: `stop_reason` in 3 files), no
  `import ast` or `ast.parse`, and no signature handling (`signature` matches one metaphor in a `router.py` comment).
  My pattern `paren` also matches `parent`, so it proves nothing; I did not search for parenthesis handling another way.
- There is **no summarization logic in the gateway**. `summar` matches the analytics docstrings, `Metrics.summary`, and
  the `SUMMARIZE` task class in `cascade.py` and `decompose.py`. The only context-shrinking code is the provider-native
  trim: `layers.plan_trim` (defaults: trigger 100,000 tokens, `clear_at_least` 20,000, keep 3 tool uses; it CLEARS tool
  results, it does not summarize) and the `context_management` seam in `app.py` (near lines 1072 and 1276). Spec
  section 5.2's "existing summarization logic" is the client's own compaction, outside this repo.

## 3. Collision rules (the same as the other batches, restated for your names)

Layer names equal module names: `array_trunc`, `sig_cache`, `stop_extend`, `comment_promote`, `sum_trigger`,
`paren_reduce`. The spec names the repo `ownasquare/cheaper`, which is its GitHub name (the local checkout directory is `cheaper-app`);
`cli/assets/gateway/app/` exists on `origin/dev`. `cli/src/peek/` is not needed in v1 (the tagline is shared ground).

| Place | Rule |
|---|---|
| `layer_kit.LAYERS` | Add your own name in a tiny last commit rebased on `origin/dev`, with the `Feature` row and the relaxed pins (section 2). On a conflict keep both. |
| `apply_more` stages | Body stages go with the other strip stages; `stop_extend` after `budget`; `sum_trigger` none. Two threads must not both parse the same blocks: the later one imports the first one's analyzer. Wiring is its own small PR. |
| `features.py` | One `Feature(...)` row in the layer's PR, `wired=False` until something calls it, `proof=` says what is not measured. |
| `app.py`, `_forward` | Not yours (board rule 1). A `git apply` patch plus a cover note under `docs/infra-savings/`. |
| `tagline.js`, `dashboard.html`, `metrics.py` | Not edited. Tokens and dollars are rendered once, after two layers log cleanly. |
| `router.py`, `fingerprints_*`, effort code | Never edit. |
| the full-fidelity marker | `x-cheaper-literal`, section 2. Propose it only if no sibling landed one. |
| the board | Your own row only; commit that file alone with an explicit path. |

## 4. Premise checks (all inferred until you check them)

**Everywhere. Four of your six layers REWRITE content: `array_trunc`, `sig_cache`, `comment_promote`, `paren_reduce`.**

1. **History rewrite and the preserved-thinking check** (relayed from the six-layer feasibility doc, section 4, which
   cites the provider's prefix-check page; I did not re-read the provider page, so read it): a request fails if `system`,
   `tools` or an earlier message changed after the model produced a thinking block. The harness resends the WHOLE
   transcript every call with the ORIGINAL bytes, so a rewrite is safe only if it is **deterministic and
   prefix-causal**: the output for block i is a pure function of block i's bytes (memoize by content hash) and of the
   blocks before it in the same request; never of state that differs between call N and N+1, never of a later block.
   Prove this with a test that feeds the same growing transcript twice and compares the bytes of the shared prefix.
2. **The exact-match edit hazard** (import-prune survey, section 4). A harness edits by exact string match on text the
   model copied from a `tool_result`. A truncated array, a removed comment or a dropped parenthesis means the copy no
   longer matches the file. The gateway runs no tool loop, so "the original remains in the local cache" (spec 1.2, 2.2,
   4.2, 6.2) gives the model nothing: it cannot ask for it. Default-deny by tool: a `tool_result` carries a
   `tool_use_id`, and the `tool_use` in the preceding assistant turn names the tool (inferred; verify). Rewrite only
   results of tools that cannot be the basis of an edit, by an allowlist in code, never a denylist.
3. **Net, not gross** (section 2, pricing). In shadow, record counts and sizes only, with `est_basis` named; never text.

**`array_trunc`.** "Array literal" is undefined. Start with a JSON array in a non-file-read `tool_result` (it parses, the
count is exact); a literal inside source code needs a language parser and is a file-read edit hazard. The marker text
costs several tokens (inferred; measure with the layer's own estimator), and the default threshold of 12 drops only 6
elements, so a 12-element array of small numbers saves about nothing: set the threshold from measured element size, not
from the spec's default. Truncation also drops what the model may need (the 7th element). The store holds no tool
content (`emit.js` allowlist, relayed), so the ceiling comes from fixtures and this repo's own JSON, and live traffic
only from shadow counts.

**`sig_cache`.** "Session-level" fails: the gateway cannot tell a repeat in this call from a block it already sent in an
earlier call, because the harness resends everything. Marking the first occurrence as "already sent" would shorten it
on the very next call, move the prefix, and leave the model a pointer to text it no longer has. The sound form is
**within one request**: the first occurrence in the body stays full, later ones become a short reference to text that is
visible earlier in the same body. No provider accepts a block by reference (`cache_prefix.py` docstring, relayed), so the
reference must be plain text the model reads. v1 is Python by stdlib `ast`; other languages are a no-op. Measure how
often a signature occurs twice in one request from fixtures. Agree one repeated-text tracker with `substring_hoist`.

**`stop_extend`.** (a) A stop sequence saves only the tokens the model would have emitted after it, and a model that
ends its own turn emits none, so "models continue past the pattern" is unproven. (b) The 70 % rule needs how each answer
ended; `on_complete(usage)` carries counts only, no `stop_reason` and no text (relayed, board row 69), and no text is
stored by design, so the statistic cannot be computed from anything logged. v1 can only read a hand-written table, as
`stop_opt` does. (c) A false stop truncates code or a tool-call argument and the gateway cannot undo it. Read the
provider docs, do not recall them: the parameter name (Messages API versus the OpenAI-compatible `stop`), the limit on
the list, whether a match inside a `tool_use` input counts, whether it moves the cached prefix. Merge with the client's
list, never replace it. The code classes (`code_fix`, `code_gen`) are correctness-critical and left alone (relayed).
(d) Output tokens have no price class (section 2). Phase two in practice: a feasibility doc, the key and the merge
function, shadow only, nothing wired.

**`comment_promote`.** "Explicit critical marker" is undefined: define a closed list in code and say why. The "session-level
note sent once" must ride in the request on EVERY call, because the model keeps nothing between calls; where it goes
matters (`system` moves the prefix and `hoist` owns that breakpoint). Net saving is `(copies - 1) x comment tokens - note
framing tokens`; three copies of a 20-token comment barely clear the framing. Same "session" flaw as `sig_cache`: use
within-request. `docstring_compress` acts on the other class of comment; share one extractor (`tokenize` for `#`).

**`sum_trigger`.** The "existing summarization logic" does not exist in the gateway (section 2); the nearest consumers are
`plan_trim`'s token trigger and the provider's compaction (relayed: the same model summarises, trigger default 150,000,
minimum 50,000), and neither takes advice. "Referenced in the last N turns" has no definition: use a lexical,
request-local proxy (a later turn repeats a distinctive path or symbol from the block), and say it measures mention, not
need. No "required" marker exists. A request-local score needs no new infrastructure (the whole transcript arrives each
call; identify blocks by content hash); cross-call tracking needs per-session state, which is the phase-two work the
spec names. `relevance_decay` is the earlier scorer: import its tracker if it landed. v1 is a pure scorer plus shadow
counts that no one consumes yet.

**`paren_reduce`.** Python only, by stdlib `ast`. A pair is redundant iff removing it leaves the same AST
(`ast.dump(..., include_attributes=False)` equal): a proof, not a precedence table. It needs the block to parse, and most
tool-result snippets do not (line-number prefixes, fragments), so most blocks are a no-op. Never use `ast.unparse`: it
drops comments and rewrites quotes and layout, which rewrites the whole block; do a token-level edit at `tokenize`
positions instead. Parentheses that are syntax (a one-element tuple, a lone generator argument) must be kept. A
parenthesis usually shares a token with its neighbour, so a pair saves 0 or 1 token (inferred; measure). Expect a
ceiling near zero, like `const_fold`; a boundary doc that says so is a valid result.

## 5. Content, privacy and phases

- **No raw transcripts.** Never read session transcripts or harness history to measure a ceiling. Use fixtures and this
  repo's own `git log -p`. Live traffic is measured in `shadow` as counts and sizes only. A cache or memo is in memory,
  bounded and per process; the spec's "local cache" is not a disk cache in v1, and anything on disk needs the owner's
  privacy sign-off (the same open question as the response cache).
- **Phases** (spec section 7 governs; the premise checks above can only move a layer later, never earlier). Phase one:
  `array_trunc`, `sig_cache`, `paren_reduce`; each starts with the boundary and premise check and may end as "fold into
  the sibling" or a boundary doc. Phase one-b: `comment_promote`, `stop_extend`; the survey expects `stop_extend` to end
  at a feasibility doc plus the key and merge function, because no outcome data exists. Phase two: `sum_trigger`, which
  ends at a feasibility doc and a shadow-only library and wires nothing. All six ship off by default and must not change
  a request in `shadow`.
- **Latency.** Spec section 8 allows 200 ms at p95. A parse or a JSON load of every block on every call is the cost to
  watch: memoize by content hash, bound the block size, and measure with `layer_kit.timed` and `p95`.

## 6. Definition of done

- Step-zero doc first, then code. Tests that fail without the change; a mutation check (break the line the assertion
  reads and see the named test go red); kill switches tested (env, header); p95 measured with `layer_kit.timed`; for the
  four rewriting layers, the prefix-stability test from section 4, item 1.
- Files: `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py` and
  `docs/infra-savings/2026-12-21-array-trunc-set-<layer>.md`, which records what it does, why, what it touches, the
  section 1 boundary, the result of each section 4 check, and what is unverified.
- Pytest through heavy-run with `--local --reason "<why>"` (the remote hosts lack pytest), explicit paths chosen by
  blast radius, `HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run`, and read the summary line unpiped.
- Your board row, and a Process-deviation row for any lock-step phase you skip. Work only in your own sparse worktree
  off `origin/dev`; load the `lean-worktrees` skill; never edit the main checkout.
- Open a PR to `dev`. Do not merge your own PR; the owner decides. Remove your worktree once it is contained in
  `origin/dev`. End the last message with `LANE DONE` only when the PR is open (or the boundary doc is on `origin/dev`),
  CI is read back, the board row is updated and nothing is left unreported; otherwise `LANE OPEN: <what is left>`.

## 7. Working rules for the six sub-threads

- **The board gate.** Every tool call is blocked until you Read `docs/alignment/2026-12-20-thread-alignment-board.md` (the
  main checkout's copy is enough) at the board's current `origin/dev` commit, and that commit changes every few minutes.
  Put a narrow Read (`limit` 3) in the SAME message as each other call, and keep a call's payload short: a long one is
  generated after the Read has run, and can still lose the race. A blocked call runs nothing; resend the same content.
- **Pushing.** Merge `origin/dev` into your branch, then `git push origin HEAD:dev` for docs. Judge it by the exit code
  and by `git merge-base --is-ancestor HEAD origin/dev` after a `git fetch`: a rejected push prints the same
  `HEAD -> dev` text as a success. Code goes to a PR against `dev`; never merge your own PR.
- **Worktree.** Your session worktree may be a full checkout cut from an older base: `git fetch`, then fast-forward it
  to `origin/dev`, and narrow it with `git sparse-checkout set --cone <dirs>` (the lean-worktrees skill). Never edit the
  main checkout. Remove your worktree once its commits are contained in `origin/dev`.
- **Hands off.** `router.py`, `decide`, `fingerprints_*`, `app.py` handlers, `metrics.py`, `tagline.js`, `dashboard.html`.
  An `app.py` seam is a `git apply` patch plus a cover note. Do not message other sessions; record what you found in your
  doc and your board row.
- **Your files.** `cli/assets/gateway/app/<layer>.py`, `cli/assets/gateway/tests/test_<layer>.py`,
  `docs/infra-savings/2026-12-21-array-trunc-set-<layer>.md`, and your own board row (that file alone, explicit path).
  Commit each finished file at once with explicit paths. Pytest through heavy-run with `--local --reason`, explicit
  paths, summary line read unpiped. A boundary doc with evidence is a valid result when nothing is left to build.

## 8. Outcomes (read back by the dispatcher, 2026-12-21, about 11:30 UTC)

Observed by me: every commit cited below is an ancestor of `origin/dev` (`git merge-base --is-ancestor`), PR states come
from `gh pr view`, and CI from `gh run view`. The numbers are the lanes' own (relayed) unless marked.

| Layer | Result | Where | Notes |
|---|---|---|---|
| `paren_reduce` | boundary doc, no code | doc `92ac1d5`, row `304f308` | grouping pairs are 0.014 % to 0.020 % of characters; 22.8 % of 60-line windows parse |
| `stop_extend` | boundary doc, no code | doc `c52bced`, rows `1645d30` | the mechanism is `stop_opt`'s; the key and gate are `max_tokens_adapt.plan` |
| `comment_promote` | boundary doc, ceiling script, 7 tests | PR #65, merged 2026-12-21 12:34Z by `ownasquare` (`5e11c07`) | 0 tokens saved in every measured window |
| `sig_cache` | boundary doc, ceiling script, 11 tests | PR #62, merged 10:48Z by `ownasquare` | at most 0.94 % of a request's tokens on the friendliest fixture, 0 with file reads, grep, bash and edit results denied; 9 of 9 mutants killed |
| `sum_trigger` | feasibility doc, shadow scorer, 169 tests | doc `542d4c0`; PR #76 merged `b9b6a0b` at 10:49Z; last doc line `79d023c` | 43 mutants killed over two runs of a 45-mutant driver, the 2 equivalent ones survive; p95 48.1 ms cold and 2.7 ms warm on 601 messages; nothing calls it |
| `array_trunc` | JSON-array reducer, off by default, `wired=False`, nothing calls it | PR #77 merged `f23a659` at 11:03Z; proof doc `6c3ae87` | 54 tests, 22 of 22 mutants, control run identical to a clean `dev` by test name; the gate is 4,000 saved characters, not the spec's 12 elements; it denies every tool until `CHEAPER_ARRAY_TRUNC_TOOLS` names one; it proposes `x-cheaper-literal` as the shared marker |

All six lanes are on `origin/dev`; #65, the last open PR, merged at 12:34Z on 2026-12-21 (`5e11c07`).

Cross-cutting findings:

- **CI, as of the newest completed `dev` runs (11:01 to 11:03Z).** The launcher test that failed earlier in the day
  (`no script spawns a LITERAL interpreter name`) no longer fails: Windows is `success` (runs 50786263812 and
  50786117378), and Linux now reaches the gateway pytest step. Observed: Linux run 50785963064 at `2c957e5`, before #77
  merged, ended `17 failed, 4341 passed, 2 xfailed`, and all 17 are in `test_max_tokens_adapt.py` (16 of
  `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination`, 1 of
  `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`). That is the same 17 the
  lanes report as failing on a clean `dev`. I did not find who fixed the launcher test or why the 17 fail. **Later read (2026-12-24, 08:51Z):** the newest
  completed Linux `dev` run (51549461978 at `ef6425b`) ended `1 failed, 14154 passed` at the gateway pytest step, so the 17
  no longer fail; I did not read which test fails now. Windows is `success`.
- **A per-request kill switch conflicts with a layer that rewrites history.** The `sig_cache` doc, section 2.2, says
  flipping the mode or sending `x-cheaper-layers-off` on one request changes bytes the provider already saw, which
  invalidates the thinking after them. It is inferred and was not tested with a model. The `array_trunc` lane adds that
  wiring must pin the mode and config per session. Spec section 8 requires the per-request switch, so this is an owner
  decision for any layer that rewrites.
- **Registration conflicts are real.** `array_trunc` collided with `model_switch` and `tool_subset` on the `LAYERS`
  tuple and kept every name; the next layer to register will conflict the same way (relayed).
