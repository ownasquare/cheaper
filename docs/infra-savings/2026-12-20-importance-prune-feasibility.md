# Importance-weighted history pruning: feasibility (step zero)

Written 2026-12-21 by the thread that builds layer 3 of 6 (spec section 3 of `2026-12-20-net-new-layers-spec.md`;
premise checks in section 4 of `2026-12-20-net-new-layers-survey.md`). The layer itself is described in
`2026-12-21-importance-prune.md`. Labels: **observed** means read in this tree or on a provider page during
this thread; **measured** means a number a command produced (the command is named); **inferred** means neither;
**unverified** means not checked at all.

## 0. Verdict

**The ceiling is not near zero, and it is conditional on two things the ledger cannot see.** On the real ledger
(137,755 priced calls, [amount omitted]), a pruner that acts only on a cold cache and replays its decision would have
saved, net of the wrong-clock calls, **0.97%, 1.99%, 3.97% and 5.88% of total spend if 5%, 10%, 20% or 30% of
a history were removable** (section 5); 0.61% to 3.91% at the same shares if the provider's own tool-result
clearing is on and the pruner may touch only what clearing leaves, which is a loose upper bound. That is above
layer 2's ideal case (about 1.7%) and far above layer 1's (about 0.0013%). It is not a measured saving:

1. **`f`, the removable share, is unmeasured.** The ledger holds token counts, not content, and this thread did
   not read any harness transcript. The shadow counters measure it, counts only.
2. **Eligibility is unmeasured.** Any thinking in the request or its history is a hard stand-down, because the
   provider fails a thinking block whenever an earlier message changes (section 3). If most of this traffic
   asks for thinking, every row above shrinks toward zero.

**What was built, and what was decided.**

- `importance_prune.py` is a library with no caller. It acts only on a cold cache (a gap past the longest cache
  lifetime the conversation has used, plus 30 s), because on a warm one the prune is a loan that takes dozens of
  calls to repay (section 4). It replays the same prune, hash-verified, on every later request so the prefix stays
  stable, and it stands down for thinking, `context_management`, compaction blocks, a literal request, no session
  and an unseen conversation. Every output passes a validator for alternation and tool pairing; a failure returns
  the caller's own body. `docs/infra-savings/2026-12-21-importance-prune.md` is the layer's doc.
- **It does not stack with the trim layer.** Trim removes old tool results by the provider's own `clear_tool_uses`
  and never edits the history; the pruner stands down on any request that carries `context_management`. What a
  relevance pruner could remove beyond trim is therefore at most the table's "beyond clearing" column, a bound
  that includes thinking tokens that are never in the history; the figure that settles it is the shadow run.
- **Wiring: shadow only, `off` and `shadow` in the Features tab, no `on`.** The spec's keep-set and thresholds are
  starting values, and nothing here measures whether an answer is as good with the dropped turns replaced by a
  digest. The only way to learn `f`, the eligible share and the real overhead is the shadow run (it never changes a
  request); the `on` mode exists and is tested, and stays reachable only by setting `CHEAPER_LAYER_PRUNE=on` in the
  environment, a deliberate decision for the owner once shadow shows a figure worth taking.
- **A deviation from the spec the owner should know about:** its keep-set lists "file paths". Read literally it
  protects every exchange whose tool calls name a file, which is nearly all of a coding session (a test shows four
  of four exchanges kept). Here only a path in the **human** turn protects an exchange; a dropped exchange's digest
  keeps the paths it named; `CHEAPER_PRUNE_KEEP_PATHS=any` restores the literal reading.

## 1. How history arrives (observed)

- `messages()` (`cli/assets/gateway/app/app.py`, the `@app.post("/v1/messages")` handler) parses the body,
  calls `decide`, sets `body["model"]`, then calls `layers.apply_request` (the trim layer) and
  `more_layers.apply_more`, each returning `(body, headers, on_complete)`, and forwards `json.dumps(up_body)`.
  The handler never reads `messages` beyond `decide` and the learning-store observer. The harness (Claude
  Code, Codex, ...) assembles the context and **resends the whole transcript every call**; the gateway holds no
  history of its own (`layers.py` header, and the six-layer feasibility doc section 2).
- A history is a list of messages: a human `user` turn, then `assistant` messages carrying `text` and
  `tool_use` blocks, each answered by a `user` message of `tool_result` blocks, and so on. The provider requires
  every `tool_use` to be answered in the next message and the roles to alternate, which is what
  `validate_messages` enforces on the pruned list. An **exchange** (a human turn and everything up to the next)
  is the largest unit that can be removed without cutting a call from its result.
- `session` is `request.headers.get("x-session-id") or ""`; empty when the client sends none, and the layer
  stands down without one. A sub-agent shares the session id with the main thread, so the layer keys its memo by
  the session plus a hash of the conversation's **first message**.

## 2. What the trim layer already removes, and what is left (observed from `layers.py`)

`layers.apply_request` (flag `CHEAPER_LAYER_TRIM`, **default off**, read once at gateway start) adds a
provider-native `context_management` edit, `clear_tool_uses_20250919`, to an Anthropic request that carries
tools and no `context_management` of its own: `trigger` 100,000 input tokens, `keep` the last 3 tool uses
(conservative) or 1 (aggressive), `clear_at_least` 20,000 tokens, with an `exclude_tools` keep-set. The gateway
never edits the history; the provider clears **old tool results** itself, before the model reads the prompt, and
reports `cleared_input_tokens`.

So when trim is on, what a pruner could still remove is everything trim leaves: human turns, assistant text,
the `tool_use` inputs, the last 1 to 3 tool results, and the whole history below the 100,000-token trigger. Tool
results are what a long agent history is made of, so that remainder is the small part. The ledger cannot size it
(no content), but it bounds it from above: the assistant's own output tokens so far are an upper bound on the
assistant text and tool inputs in the history (the counter also holds thinking, which never goes back into the
history), and human turns are small. `scripts/prune_ceiling.py` uses that bound as its "beyond provider
clearing" base (section 5).

**The two never stack in v1.** The pruner stands down on any request that carries `context_management`
(`more_layers` does the same for its cache layers: "clearing tool results invalidates the cached prefix, so the
two are not stacked until someone measures it"). With trim off, the pruner works on the full history and is
the only reducer; with trim on, the pruner does nothing. The question the thread was asked, "what could a
relevance pruner remove beyond trim", therefore has two answers: beyond a trim that is on, an upper bound
from the assistant's own output; and, with trim off, the whole history.

## 3. Provider facts the design rests on (observed, platform.claude.com, read 2026-12-21)

- **Prefix check on thinking blocks** (preserved-thinking/prefix-checks): "A prefix check fails if `system`,
  `tools`, or an earlier message changed after Claude produced a block." "Changing, inserting, moving, or deleting
  an earlier message counts, whatever its role." Result on a failure: a 400 on Fable 5.2, Mythos 5.2 and 5.1;
  "possible 400, or the failing blocks reach the model and you are billed" on Fable 5.1, Opus 5.5, Sonnet 5.5,
  Haiku 5.5. "Trims, collapses, or summarizes older turns" is on the page's own list of changes that cause it;
  server-side compaction and context editing "never count". So a gateway that drops an earlier message must not
  do so once any thinking block exists, and must not do so on a request that will produce one and might later
  lose its memo. **This is a hard stand-down in the library, not a tunable.**
- **Cache lifetime** (prompt caching): the default is 5 minutes, "refreshed for no additional cost each time the
  cached content is used", and a 1-hour lifetime exists at 2x the write rate. "You can use both 1-hour and
  5-minute cache controls in the same request, but ... a 1-hour cache entry must appear before any 5-minute
  cache entries": so a request can have a 1-hour head and a 5-minute tail, and the ledger cannot say which part of a
  history sits behind which lifetime. The layer therefore takes the **longest** lifetime any request of the
  conversation has asked for.
- **What invalidates a cache** (tool use with prompt caching): a change at one level invalidates that level
  and everything after it. A dropped middle message therefore rewrites the tail.
- **Lookback window**: the system checks at most 20 block positions back from a breakpoint for a prior entry.
  A pruned history that grows by fewer than 20 blocks per turn still finds its previous entry; the replayed prune
  keeps the prefix identical, which is what makes that work.

## 4. The cache arithmetic: why the layer acts only on a cold call (inferred from the table ratios)

Let `P` be the tokens a prune removes and `T` the tokens that sit after the first changed message (they are
rewritten when the prefix moves). Cached reads cost 0.1x a fresh input token, a 5-minute write 1.25x, a 1-hour
write 2x (`w`). On a request whose cache is **alive**, pruning costs once `(w - 0.1) x T` and saves `0.1 x P` on
each later call, so it repays after `(w - 0.1) x T / (0.1 x P)` calls: `11.5 T/P` at the 5-minute rate, `19 T/P`
at the 1-hour rate. At the median cold-call history of about 340,000 tokens (section 5), `P` = 20% of it and
`T` the whole history, that is about 57 calls (5-minute) or 95 calls (1-hour) before the first token is saved,
and it only holds if every later request replays the same prune. On a request whose cache is **cold** the whole
prompt is written anyway, so the removed tokens are simply not written (a saving of `w x P` on that call) and
each later warm call reads `P` fewer (`0.1 x P`), with no repayment period. That asymmetry is the design: a
decision on a warm cache is a loan, a decision on a cold cache is a gift.

The risk it leaves is a **wrong "cold" call**: the clock says the cache expired and the provider still held it.
Then the prune is a warm one and the tail is rewritten for nothing. `scripts/prune_ceiling.py` prices exactly
that on the real ledger (the false-cold charge, section 5), and the layer's margin (30 s past the lifetime) and its
choice of the longest lifetime seen are what the ledger's calibration table was read to set.

## 5. What the ledger measures, and what it cannot

**Measured on 2026-12-21 on this Mac's event ledger** (`~/.cheaper/events`, claude-code rows with provider-reported
usage, 2xx and a catalog price: 137,755 calls over 264 sessions that have a second main-thread call, total spend
[amount omitted], 68,529 later main-thread calls; the same population `scripts/tool_subset_ceiling.py` and the traffic
analyzer use) by `scripts/prune_ceiling.py`, run through heavy-run `--local` as the first step of the proof
request (exit 0, at `850833c`). To reproduce:

```bash
python3 scripts/prune_ceiling.py --summary
```

The ledger holds provider token counts, not requests, so it measures **the pool** and **the clock**, and the saving
only as a sensitivity over a share `f` that it cannot measure.

**The clock was calibrated, and the first reading was wrong.** The first run of this script called a call "cold"
when the previous call had written a 1-hour entry (a 3,600 s lifetime) and otherwise at 300 s, and found 30% of
its cold calls had in fact still read their history from the cache. That was the rule, not noise: a session whose
requests mix 1-hour and 5-minute entries keeps its history alive for an hour. The rule now follows the
provider's own page (a 1-hour entry is read and refreshed within the hour): the lifetime is the longest one the
session has used. 95.7% of the ledger's calls follow a call that wrote a 1-hour entry. Calibration, from the
provider-reported cache reads (the history counts as alive when the call read more than the session's first
prompt plus a tenth of its history):

| gap since the previous main-thread call | calls | history cache still alive |
|---|---|---|
| 300 s to 1,800 s | 909 | 91.2% |
| 1,800 s to 3,600 s | 139 | 84.2% |
| 3,600 s to 7,200 s | 100 | 5.0% |
| over 7,200 s | 250 | 1.6% |

So at the layer's rule (3,600 s plus the 30 s margin once any 1-hour entry was seen) **11 of the 393 calls it
would call cold had a live cache (2.8%)**; stretching the threshold to 1.5x, 2x or 4x gives 2.1%, 2.1% and 2.7%,
so the margin is not the lever. The reverse error (a call the clock calls warm that was cold) only loses a
saving.

**The pool.** 393 calls are cold under that rule: 0.57% of later calls, 0.46% of input tokens, **6.28% of total
spend**, because they are the resumed sessions: the median history on a cold call is **340,749 tokens**. After a
cold call 31,552 warm calls follow in the same sessions before the next cold one (about 80 per cold call), and a
replayed prune is read back on each at the cache-read rate. By month the cold share of later calls is 0.3% to 0.7%
and its share of spend 3.6% to 7.5%.

**The saving as a sensitivity over `f`**, the share of the history a pruner would remove, applied at each cold call
and carried to the warm calls after it (the cold call at the write rate, the warm ones at the read rate), net of
the 11 wrong-clock calls charged at the miss they would have caused ([amount omitted] at `f` 0.2). Dollars are the
catalog's, over the whole ledger. "Beyond clearing" takes `f` of only what the provider's own tool-result clearing
leaves, bounded above by the assistant's output tokens so far (which also count thinking that never returns
to the history, so it is a loose bound, not a measurement).

| `f` | full history, net saving | share of all spend | beyond provider clearing, net | share of all spend |
|---|---|---|---|---|
| 0.05 | [amount omitted] | 0.97% | [amount omitted] | 0.61% |
| 0.10 | [amount omitted] | 1.99% | [amount omitted] | 1.29% |
| 0.20 | [amount omitted] | 3.97% | [amount omitted] | 2.62% |
| 0.30 | [amount omitted] | 5.88% | [amount omitted] | 3.91% |
| 0.50 | [amount omitted] | 9.57% | [amount omitted] | 6.41% |
| 1.00 | [amount omitted] | 18.32% | [amount omitted] | 12.40% |

About 79% of the gross saving is the read side, on the warm calls after a cold one, which is why the layer must
replay its decision and why a lost memo (section 6) matters. These are **upper bounds for their `f`**: the recent
turns the layer must keep are not subtracted, digest tokens are not charged, and every row assumes the request
carried no thinking.

**What the ledger cannot say, and the two factors it leaves open.** (1) `f` itself: how much of a real history is
irrelevant to its next turn needs content, which the ledger does not hold and this thread did not read. (2) The
share of requests that are eligible at all: any thinking in the request or its history is a hard stand-down
(section 3), and the ledger has no thinking flag. Every row above is conditional on both. The shadow counters
measure both on live traffic, counts only: `counts.pruned` against `counts.exchanges` and the `skip:thinking_*`
reasons.

## 6. What is lost when the memo is lost (inferred)

The memo is in memory, bounded to 500 conversations. A gateway restart, or an eviction, loses it. The next
request of that conversation is then `first_sight` (no prune) while the provider still holds the cache of the
**pruned** prefix, so the whole tail is rewritten once at the write rate: about `(w - 0.1) x T` for that
conversation, once per restart. Thinking is never at risk, because any thinking in the request or history is a
hard stand-down (section 3). Persisting the decisions (message positions, a hash and the digest text, no
prompt text, a 0600 file) would remove the rewrite and is a phase-two item; it is not built. A restart also
loses the clock, so the first request after one cannot be called cold: the layer waits for the next real gap.

## 7. Overhead, measured on a synthetic history

`prune_messages` and the layer were run on a generated history (40 and 80 exchanges, 1 to 4 tool round trips each,
about 9,000-character tool results: 1.03 MB and 2.0 MB of text, estimated at 256,000 and 501,000 tokens at 4
characters each), 12 repetitions, timed with `time.perf_counter` around `PruneLayer.pre_forward` on this Mac
(not under load control; the machine was running other sessions). **Before** the fix that clips each tool result
to its first 2,400 and last 800 characters before scanning, the cold decision took 214 ms p95 at 256,000 tokens
(over the spec's 200 ms), 454 ms at 501,000. **After:**

| path | 256,000 tokens | 501,000 tokens | when it runs |
|---|---|---|---|
| cold decision (score, plan, apply, validate) | 96 ms p50, 97 ms p95 | 193 ms p50, 196 ms p95 | once per cold gap, about 0.6% of requests (section 5) |
| replay (verify the hash, apply, validate) | 3.4 ms | 6.9 ms | every later warm request while a prune is remembered |
| warm skip (nothing to do) | 0.3 ms | 0.6 ms | every other request |

So the layer is inside the 200 ms budget at both sizes, on a **synthetic** history whose results are
9,000 characters; a real history with larger results is scanned at the same bounded cost per result, and one with
many more exchanges is not measured. The cold decision is on a request that is about to rewrite a 256,000-token
prompt, which takes seconds. These figures are not a measured p95 over real traffic, and the layer's own events
record `overhead_ms` per request, so the shadow run measures the real one.

## 8. Not verified

- **`f`**, the share of a real history that is irrelevant to its next turn, and so every dollar row in section 5.
  No harness transcript was read; the ledger has no content.
- **How much traffic is eligible** (no thinking in the request or its history). The ledger has no thinking flag.
  Whether the clients in use send thinking by default is unverified.
- **Answer quality** with the dropped turns replaced by a digest. Nothing here measures it; `restored` is a
  lexical guard (an idf-weighted word overlap of 0.5 with what was dropped), not a quality check.
- **Any live provider call.** No key is used in this thread; every provider statement is from the pages read on
  2026-12-21, not a test. In particular the provider's real behaviour on a pruned prefix after a cold gap (that
  the whole prompt is billed as a write and the replayed prefix is then read) is the arithmetic of the pricing
  table, not an observed bill.
- **The overhead on real traffic.** Section 7 is a synthetic history on a loaded Mac; the layer's own events record
  `overhead_ms` per request.
- **That the ledger's population is the population the gateway will see.** It is claude-code rows with
  provider-reported usage on this Mac; Codex rows are excluded (their usage is estimated), and a harness not
  routed through the gateway never reaches the layer. Harness-side events were read, not gateway traffic: the gateway's
  own table on this Mac holds 94 rows.
- **A restart or an on-to-off-to-on toggle inside one conversation.** A restart loses the memo and the clock (section
  6). Toggling the layer off and on mid-conversation leaves the clock where it was when the layer last ran, so the
  first request after can be judged cold when the unpruned requests in between kept the cache alive: one wrong
  call, which section 5 prices at about [amount omitted] each at `f` 0.2 ([amount omitted] over 11 calls).
- **Windows and the Electron app** for the new files (stdlib only, no path handling beyond `os.path`).

## 9. Decisions for the owner

1. Wire the layer in **shadow only** (`off`, `shadow` in the Features tab) so the real `f` and the eligible share can
   be measured? That is the recommendation of section 0, and the wiring is a small separate change.
2. Keep-set: only a path in the **human** turn protects an exchange (a deviation from the spec's "file paths";
   `CHEAPER_PRUNE_KEEP_PATHS=any` restores the literal reading).
3. A bar for turning `on`: what measured `f` and eligible share would justify it, given that answer quality is not
   measured here.
4. Whether a persisted memo (decisions only, no prompt text) is worth building, to survive a restart (section 6).

## 10. Proof printed (one heavy-run request, `--local`, about 25 minutes in a line of about 16)

Run at the landed commit `850833c43c47` (the merge of `origin/dev` into the branch; the only uncommitted path was
this doc), as one request: the ledger step of section 5, then pytest, then the mutation check. Read off the
request's own output, unpiped, exit 0 for the request:

- **pytest:** `test_importance_prune.py` and `test_prune_ceiling.py`: `93 passed in 3.34s` (87 and 6), exit 0.
  `CHEAPER_FEATURES_FILE` pointed at a path that does not exist, so no real override file was read.
- **mutation check** (`scripts/importance_prune_mutation_check.py`, a scratch copy per mutant): control `rc=0
  passed=87 failed=[]`; **49 of 49 mutants killed, each by the test it names**; the 2 equivalent mutants survived as
  expected (a segment end-check the validator makes unreachable, and a cap no fixture reaches); `problems: none`.
  The mutants break the scorer (threshold edge, overlap direction, idf, error and open-task weights, the error flag,
  reading tool results into the request), the keep-set (first, recent, its floor of one, directive, decision, both
  path rules), the cold gate (inclusive edge, margin, always cold, a forgotten 1-hour lifetime), every stand-down
  (thinking in the request and the history, compaction, `context_management`, literal, first sight), the memo
  (replay, hash check, restore, the `cache_control` canonicalization, a shadow decision replayed live) and the
  accounting (both weights, a boolean read as a count, a saving claimed in shadow).
- **No control run of my own for other files:** this change adds files and edits none, so there is no
  before-and-after to take; the 17 `test_max_tokens_adapt` ids other lanes record failing on a clean `dev` are
  not in this blast radius and were not run here.
- **CI:** not read. The gateway step is skipped behind the dev-wide CLI test failure other lanes record.

Two things the proof did not catch and reading did: a prune decided in shadow would have been replayed live if the
layer were switched on (fixed in `3bf994a`, `memo_not_applied`), and the memo holds digest text, not only counts.
A stand-alone loop over the test functions, run before the proof request started and not a pytest result, had
already found the one defect a test caught (`a5b89af`: with `keep_recent` 0 the digest rode on the current
request and the validator returned the caller's body).
