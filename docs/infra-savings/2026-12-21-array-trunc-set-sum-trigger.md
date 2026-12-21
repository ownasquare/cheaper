# sum_trigger: predictive context summarization trigger (array-truncation set, layer 5, phase two)

Spec: `2026-12-21-array-trunc-set-spec.md` section 5. Survey: `2026-12-21-array-trunc-set-survey.md` (section 1 row,
section 2 last bullet, section 4 paragraph, section 6). **observed** = read or run in this session on `origin/dev`
(worktree base `07d14d4`); **relayed** = a sibling doc says it and I did not re-run it; **inferred** = not checked.

**Status: step zero, design, and the shadow library.** The module, its tests and the mutation driver named in section
5 are in the lane's PR (the feasibility part of this doc reached `origin/dev` first, as `542d4c0`). Section 9 says
exactly what ran, where, and what did not; read it before relying on section 5.

## 1. Verdict

Phase two, as the spec says: **a feasibility doc and a shadow-only pure scorer, nothing wired, nothing consuming it.**
The scorer ranks context blocks by cost per reference, `tokens / (1 + references)`, from the request body alone. It
edits nothing, is not an `apply_more` stage, and writes no ledger row, because nothing is applied.

Honest size of the idea: it is a **near duplicate in mechanism** of `eviction_predict` (constprop set 5.2) and
`relevance_decay` (AST set 2.2), which both track "when was this block last mentioned". What is different is the
FEATURE: they score recency, this scores size per use, so a 20,000-token block mentioned twice outranks a 200-token
block mentioned never. If the owner would rather not carry a second tracker, the scorer is about 40 lines of arithmetic
over any tracker's reference counts and can fold into `relevance_decay` as a second feature (section 3, last paragraph).

## 2. Step zero: what exists today (observed)

- **No summarization logic in the gateway.** `git grep -n -i -E "summariz|compact"` over `cli/assets/gateway/app/*.py`
  on `origin/dev` matches 7 files, none of which summarizes a conversation: task-class lists (`cascade`, `decompose`,
  `output_budget`, `prefetch`, `task_class`, `template_select`) and the `cheaper compact` store sealing in `store.py`.
  Positive control: `plan_trim` matched 4 lines in `layers.py`. Spec 5.2's "existing summarization logic" is not in
  this repo.
- **The only context-shrinking code is provider-native trim.** `layers.plan_trim` clears old `tool_result` blocks by a
  token trigger (defaults in `layers.py`: trigger 100,000 tokens, clear at least 20,000, keep the last 3 tool uses). It
  clears, it does not summarize, and it takes no advice.
- **The provider's own compaction takes no per-block advice** (read 2026-12-21, platform docs, "Compaction at a token
  threshold", beta `compact-2026-01-12`). The edit is `compact_20260112`; the only trigger type is `input_tokens`
  (default 150,000, minimum 50,000); `instructions` is free text that REPLACES the default summarization prompt; the
  same model does the summarizing; and "the API automatically drops all content blocks prior to the `compaction`
  block", so it works on the whole prefix, never on one block. The gateway does not send this edit (no match above).
- **The client's own compaction** (the harness) is outside this repo and unobservable from here.
- **Nothing named `sum_trigger` exists as code.** `git grep -il sum_trigger origin/dev` matches 5 files: the board and
  four spec or survey docs. No remote branch carries the name.

## 3. Boundary: one reference tracker, and who owns it

State of each neighbour on 2026-12-21 (observed: `git grep` on `origin/dev`, `git branch -r`, `gh pr list`, and the
sibling worktrees read-only):

| Neighbour | State | What it scores |
|---|---|---|
| `eviction_predict` (constprop 5.2) | **no code**: no module on `origin/dev`, no remote branch, its worktree `cp-eviction-3bb00c` is 0 commits ahead and clean | turns since last reference |
| `relevance_decay` (AST 2.2) | **open PR #28**, branch `claude/layer-relevance-decay-5808ef`, a 703-line module; not on `origin/dev` | exponential decay on rounds since last mention; keep, compress or digest; owns cache-checkpoint gating |
| `context_pack` (import-prune 6.2) | a branch with code; its head commit calls it "a boundary result: the scorer is covered by relevance_decay and prune"; not on `origin/dev`; I read only that subject line | tool-exchange scoring |
| `prune` | a worktree with an UNCOMMITTED `importance_prune.py`; I did not read it | importance |
| `branch_prune` | its worktree is 0 commits ahead and clean | dead branches, a different mechanism |
| shipped `plan_trim` | on `origin/dev` | position only; takes no advice |

**Decision.** The brief says to agree one tracker and import the earlier one if it landed. Nothing has landed, so:

1. The reference DEFINITION is the one PR #28 uses, so a later swap changes no number's meaning: a later assistant
   text, `tool_use` input or user text that repeats a distinctive path or code-like name from the block is a
   reference; a later `tool_result` is not (a tool returns what was asked for, which says nothing about need); the
   unit of time is the round (assistant messages up to and including the message).
2. I did **not** import or copy its code (unmerged: the survey says never copy from an unmerged branch). `sum_trigger`
   carries a small tracker of its own, behind ONE seam: `plan_triggers(body, cfg, refs_fn=...)`, where `refs_fn`
   returns `{block key: references in the window}` for any tracker. A test feeds a stub through it.
3. When PR #28 lands, the follow-up is to delete this tracker and build `refs_fn` from its index. Until then two
   lexical trackers exist, one of them a shadow library nobody calls; the cost of that is stated, not hidden.

What this scorer adds that the neighbours do not: **size**. `relevance_decay`'s score is a function of age only, so two
eligible blocks of 300 and 30,000 tokens last mentioned 20 rounds ago score the same; cost per reference ranks the
file far above the note, which is the order a summarizer wants.

## 4. Definitions (step zero)

- **Block.** One `text` or `tool_result` content block of a Messages body (a bare-string `content` is one block).
  Identified by position (`"<message>.<block>"`) and by content hash (blake2b, 8 bytes) for memoization. Candidates
  are `tool_result` and assistant `text`; the rest is read for references only, or exempt (section 5).
- **Round.** `step(i)` = assistant messages in `messages[0..i]`; `now` = the step of the last message; a block's
  `age` = `now - step(block)`.
- **"Referenced in the last N turns."** `references(B)` = the number of distinct LATER messages `j` with
  `now - step(j) < N` whose user text, assistant text or `tool_use` input shares anchor weight of at least 1.0 with `B`.
  Anchors are a closed list: paths, file names with a known extension, and code-like identifiers (snake_case,
  camelCase, letters with digits); a plain word is never an anchor. An anchor found in more than half of the scored
  blocks (once there are 6) is dropped, or a repo-wide path prefix would make everything "referenced". **This
  measures mention, not need**: a model can use a block without naming anything in it, and can name a path it never
  needed. Nothing in the request says which, and no "required" marker exists on the wire (section 5).
- **Cost per reference** = `tokens / (1 + references)`, `tokens` = `layer_kit.est_tokens(len(text))` (3.5 characters
  per token, deliberately high), an ESTIMATE with its basis named. Read it as "tokens carried per use".
- **Eligible**: a candidate kind, not required, `tokens >= min_tokens` (default 1,000), `age >= N` (a block needs a
  full window to be referenced in; a fresh block always has 0 references), and `cost_per_ref >= threshold` (default
  2,000). N defaults to 8. **Every default is a guess**, labelled unverified; the shadow counters exist to set them.
- **Ranked list**: eligible keys by cost per reference, highest first, ties by tokens then earlier message. This is
  the advisory output. Nothing reads it in v1.

## 5. What is built: guards, "required", and switches

Module `cli/assets/gateway/app/sum_trigger.py`; tests `cli/assets/gateway/tests/test_sum_trigger.py`; a mutation driver
`scripts/sum_trigger_mutation_check.py`. Pure Python, stdlib only, no model, no network, nothing on disk, never raises.

**"Required" (spec 5.3).** No per-block marker exists on the wire, and `x-cheaper-literal` is not on `origin/dev`
(`git grep -il x-cheaper-literal` over `cli/assets/gateway` matched 0 files; PR #28 proposes it). So the guard is, in
order, a closed list of reasons, each counted: `literal` (that header, truthy, makes the whole request required, the
only marker readable today), `first_user`, `user_text` (never a candidate), `tool_use`, `thinking`, `binary`,
`client_breakpoint` (the block carries `cache_control`, so the client chose that boundary), `error_result`,
`too_small`, `young`, and `unanchored` (the lexical tracker can see no name in the block, so zero references would be
blindness, not evidence; it is counted so the shadow shows how many tokens sit where the proxy cannot see).

**Bounds.** `too_many_messages` (1,500), `too_large` (2,000,000 characters), and a 150 ms budget (`timeout`) turn the
plan into an empty one with the reason named. Anchors are read from the first 20,000 characters of a block. Per-block
analysis is memoized by content hash in a bounded in-memory table that holds integers (token counts and anchor
digests), never text.

**Switches (spec section 8).** `CHEAPER_LAYER_SUM_TRIGGER` = `off` | `shadow` | `on` (default `off`; a typo is `off`;
`on` behaves as `shadow` because there is nothing to apply), `CHEAPER_LAYERS_DISABLE=1`, and the per-request header
`x-cheaper-layers-off: all | sum_trigger`. The name is not in `layer_kit.LAYERS` (adding it breaks pinned tests in three
files and is the wiring PR's tiny last commit, survey section 3), so the module reads the same three switches itself,
the way the landed `max_tokens_adapt` does, and a test pins it equal to `layer_kit.layer_mode`.

## 6. Premise checks (spec section 5)

| Spec says | Verdict |
|---|---|
| 5.1 a block "continues to be sent in full" long after its cost per reference is high | True of the wire: the harness resends the whole transcript every call (relayed, six-layer feasibility doc). But 98.2% of input tokens are cache reads, 76.3% of input spend (relayed, step one), so a stale block bills at about a tenth of face value per call. The saving is real only when the block is large AND the prefix can move once (section 8). |
| 5.2 track "the number of times it has been referenced in the last N turns" | Request-local: possible, the transcript arrives whole each call, no state needed (section 4). Cross-call: needs state (section 7). |
| 5.2 "advisory to the existing summarization logic" | **False premise**: none exists in the gateway (section 2). The nearest consumers take no advice. v1 produces a ranked list that no code reads. |
| 5.3 "never triggered for a block the user has marked as required" | No such marker (section 5). Met at whole-request granularity by `x-cheaper-literal`, plus structural keeps. A per-block marker is an owner decision. |
| 5.3 unit test: high-cost low-reference block marked, low-cost block not | Built as `test_a_big_barely_referenced_block_is_marked_and_a_small_one_is_not`. |
| 5.3 "all triggers are logged" | One `LayerEvent` per request in `shadow`, with counts, sizes and hashes only (no text), and process counters. No `layer_events` ledger row: nothing is applied, so nothing is avoided. |

## 7. What cross-call tracking would need (not built)

v1 needs none: the harness resends the whole transcript each call, so the score is a pure function of one body. A
tracker that lives across calls would add three things, each a decision for the owner and none built here:

1. **Decision memory.** Once a block is summarized, every later call must send the identical summary or the cached
   prefix moves again. That needs a per-session record of `block hash -> decision, checkpoint round` (the shape of
   `DecayMemo` in PR #28: one checkpoint step and a clock per session, no text).
2. **The cache clock.** Whether the prefix is warm decides whether moving it is cheap (a cold call rewrites it
   anyway); that needs the time of the last call and the cache lifetime the session's usage shows.
3. **Outcome learning**: did the model re-request what was summarized. The event store keeps no tool name, path or
   result (`emit.js` allowlist, relayed) and `on_complete(usage)` carries counts only, so there is no signal to learn
   from yet.

It also needs a session key: 0 of 94 ledger rows carry `x-session-id` and no file under `cli/` sends it (relayed,
board row 74), so the key would be the conversation anchor. State would live in process memory, bounded, hashes and
integers only. Whether any of it may touch disk is the same open owner question as the response cache. This module
stores nothing across requests: its memo holds token counts and anchor digests, a pure function of content.

## 8. Net accounting, and why no dollars are claimed

Summarizing a block removes `D` tokens from the middle of a cached prefix. Everything after the edit is rewritten once
at the cache-write price and read at the cache-read price afterwards, so the saving per later call is about a tenth of
`D`, and the one-time cost scales with `T`, the tokens AFTER the block. In fresh-input-token equivalents (read 0.1,
5-minute write 1.25) a warm edit pays back after `(1.15 T - 1.25 D) / (0.1 D)` calls (relayed from the PR #28 doc, which
works it out; I did not re-derive it). A ranking that never sees `T` or the number of calls left cannot say a block is
worth summarizing, so this scorer reports `tokens`, `cost_per_ref`, and the pool (`eligible_tokens` against
`total_tokens`) and **claims no saving**: no `tokens_avoided`, no dollars, no ledger row.

Two consequences for any consumer. (a) The score moves as the conversation grows (references and ages change), so
acting on it directly would move the prefix on every call: a consumer must take a checkpoint and replay it, as PR #28
does. (b) A request with `thinking`, or whose edit would sit before a thinking block, fails the provider's prefix check
if an earlier message changes (relayed, six-layer feasibility doc section 4): a consumer stands down there.

## 9. Verification

| Check | Result | Layer of proof |
|---|---|---|
| The 39 test functions (169 cases) called in-process by a shim that expands `parametrize` by hand | 169 cases, 0 failed | in-process, **not pytest** |
| The same file under pytest through heavy-run `--local` (run `sum_trigger_tests`, 2026-12-21 02:36 PST) | **169 passed in 1.61 s, exit 0**; the same 169 as the shim | pytest, the proof of record |
| `scripts/sum_trigger_mutation_check.py` through heavy-run (run `sum_trigger_mutation`, 02:38 to 02:41 PST): control 169 passed, then 43 one-line mutants that must each be killed by a test named for them, and 2 equivalent ones that must survive | **42 of 43 killed by the test named for them; both equivalent mutants survived.** The 43rd, `literal_ignored`, WAS killed (two tests went red, `test_the_literal_header_marks_the_whole_request_required` and `test_the_literal_header_makes_every_block_required_through_observe`), but the driver expected a misspelled test name, so it flagged a problem of its own making. Fixed in `01bcc5a`; the re-run of that one mutant through heavy-run (`sum_trigger_mutation_rerun`, 02:54 PST) passed: control 169 passed, `literal_ignored` killed by `test_the_literal_header_marks_the_whole_request_required`, no problems. Across the two runs, 43 of 43 mutants were killed by a named test | pytest per mutant |
| Latency of `plan_triggers`, 601 messages and about 0.94 M characters, 40 runs, `layer_kit.timed`, machine at load 15 to 18 | cold memo p95 48.1 ms, warm memo p95 2.7 ms (budget 200 ms) | measured |
| Added latency when the layer is off | one environment read; `observe` returns before any analysis (a test makes the analysis fail if reached) and asserts p95 under 5 ms | tested |
| The bounds | 1,441 messages and 2.25 M characters came back `too_large` in 0.7 ms | measured |

**A body over 2,000,000 characters or 1,500 messages is not scored** (reason `too_large` or `too_many_messages`).
The mean real prompt is about 339k tokens, roughly 1.2 M characters (relayed, step one), so most sessions fit; the
shadow counter `plan.too_large` will say how many do not.

What writing and checking it turned up (items 1 to 3 are mine; item 4 is a trap I knew from reading PR #28 and tested
for, not one I hit):

1. My first extractor test asserted that `short_n` is not an anchor. It is: snake_case at 7 characters weighs 0.5. The
   test was wrong, not the code; it now uses names that really are too short.
2. `j > mi` in the tracker is provably redundant: a block old enough to be eligible (age at least the window) has no
   message of its own inside the window, so a self-reference cannot occur. It stays as a cheap guard and is listed as an
   equivalent mutant; the test "a mention before the block does not count" passes without it (the mention is also
   outside the window), so it proves the window, not that line.
3. The mutation driver's first run reported a problem that was the driver's own: it expected a test name with one word
   misspelled, so a mutant that two tests did kill looked unkilled. A check that reports a failure can be wrong for its
   own reasons; the red line named the two tests that actually failed, which is how it was caught.
4. `memo or MEMO` would silently discard an empty `Memo`, because it defines `__len__` and an empty one is falsy (the
   same trap PR #28 recorded). A test passes an empty `Memo` and requires it to be the one filled.

## 10. Affects, unverified, owner decisions

- **Affects:** nothing at runtime. New files only: the module, its test, a mutation driver, this doc and the board
  row. `layer_kit.LAYERS`, `features.py`, `more_layers.py`, `app.py`, `router.py` and every `fingerprints_*` are
  untouched. A test pins that none of `app.py`, `more_layers.py`, `layers.py`, `features.py`, `layer_kit.py`,
  `metrics.py` or `router.py` mentions `sum_trigger` (it fails, on purpose, in the wiring PR), and that the module
  never names the ledger writer.
- **Unverified:** the share of tokens that sit in blocks that are old, large and unreferenced on real traffic (the
  store holds no tool content, so only fixtures and shadow counts can answer); how many blocks the lexical proxy cannot
  see (`unanchored`); the defaults (N = 8, threshold 2,000, minimum 1,000 tokens); whether a model needs what it does
  not name; any consumer's net effect.
- **Owner decisions:** (1) keep a separate scorer, or fold the feature into `relevance_decay` once PR #28 lands (the
  survey's "earlier spec owns the mechanism" points to folding); (2) a per-block "required" marker, or the
  whole-request header only; (3) whether cross-call state may live in process memory per session (nothing on disk
  without a separate sign-off); (4) a later consumer of the provider's compaction: the gateway sends no `compact` edit
  today, and a ranked list could one day lower its `trigger` toward the 50,000 minimum when the eligible share is high.
  None is started.

