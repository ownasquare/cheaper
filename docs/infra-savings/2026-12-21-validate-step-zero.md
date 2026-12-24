# Layer 3, cheap-model validation and early stop (`validate`): step zero

Date: 2026-12-21. Base: `origin/dev` `55f3355`. Spec: `docs/infra-savings/2026-12-21-unique-layers-spec.md`
section 3. Survey: `2026-12-21-unique-layers-survey.md`. Module: `cli/assets/gateway/app/cheap_validate.py`,
layer name `validate`, phase one. **observed** means read in code, docs or the real ledger on that commit;
**inferred** means reasoned, not checked; **assumed** is an input I chose and name so it can be argued with.

## 1. Bottom line

- **Build the library and the shadow measurement. Do not wire a cancel.** The cancel is a handler seam and
  stays a patch plus cover note (board rule 1).
- **No-go for a cancel on today's evidence.** Four independent reasons, each sufficient alone:
  1. **Whether disconnecting stops output billing is unverified.** I searched the Claude docs (streaming
     page read in full, stop reasons, billing and thinking-pricing pages found by search) and found no
     statement. The `midstream_cap` row on the board reached the same result. If a disconnect does not stop
     generation or billing, the layer saves nothing and still pays for the judge.
  2. **The eligible set is nearly empty by construction** (section 5): a cancel is unsafe whenever the
     request offers tools, the sentinel can fire only on an answer with a closed code fence, and the
     fence-heavy task classes are exactly the ones this layer must skip.
  3. **The ceiling is small even if everything else holds.** Output is 8 to 10 % of spend (feasibility doc
     section 3), so even a generous 100 % eligible and 30 % after the fire point is 2.4 to 3.0 % of spend, and
     0.002 to 0.15 % on plausible values (section 4.4).
  4. **Break-even is thin.** The judge costs about $0.0003 per call on `claude-haiku-5-5`, but the main model
     keeps generating while it runs, so the answer must have roughly 50 to 120 tokens left at the fire point
     just to break even, and a single premature cancel out of 35 costs more than all the savings (section 4).
- **What is worth shipping:** a pure decision core that requires two agreeing signals, a stream observer, a
  judge adapter that returns "no verdict" by default, and a shadow outcome that measures, on full answers,
  the premature-cancel rate, the tokens a cancel would have saved and the judge's own cost.
- **Gates to revisit** (all measured by the shadow, section 9): eligible share of calls, remaining tokens at
  the fire point above the break-even, a premature-cancel rate with an upper bound under 2 %, plus a billing
  probe that shows a disconnect stops billing.

## 2. What I read

Board (whole, once, at `eff7b99`; the new rows at `55f3355` read after), the spec, the survey, the net-new
survey (sections 1 to 3 and 5), the shadow sentinel doc and code (`layers.py` lines 282 to 545), the stream
observer in `app.py` (`_SseUsageSniffer`, lines 1248 to 1368, and `_forward`, 1382 to 1492),
`layer_kit.py`, `task_class.py`, `features.py` (the registry), `metrics.record_layer_event` and
`layer_summary`, `pricing.cost_of_model`, the catalog (`model_prices.json`), feasibility doc sections 3 and
4.3, `scripts/traffic_analysis.py`, the Claude streaming docs, and the real ledger at `~/.cheaper/metrics.db`
(read-only).

## 3. What the shipped sentinel can and cannot tell you

The spec says the second signal comes "from the existing mid-stream capper". That is the shadow sentinel,
`layers.ShadowSentinel` (PR #11). Observed from its code:

**What it can tell you**

- Two things, both lexical: the number of triple-backtick fences is even and at least two (a closing
  fence), **and** the 200 characters after it add at most 25 % new word trigrams against the earlier text
  (up to the last 20,000 characters). When both hold, `fire_char` is set. It is set **mid-stream**, as soon as
  the window is long enough, so it is a live signal; `result()` is only read at `message_stop`.
- It is deterministic in the text, independent of how the stream was chunked, and bounded: over 65,536
  characters it records `too_long` and stops.

**What it cannot tell you**

- **It cannot cancel anything** and has no method to. It only exists while `CHEAPER_LAYER_TERMINATE_SHADOW`
  is on at gateway start (`new_sentinel()` returns `None` otherwise, and the flag is read once at import, which
  is why `features.py` lists it `live=False`). A `None` sentinel therefore has to mean "never cancel".
- **It cannot fire without a code fence.** An answer with no code block never fires, so a plain explanation or
  summary, which are the classes this layer is allowed to touch, will usually produce no signal at all.
- **It does not know the answer is complete.** It knows the tail restates earlier words. A stable-looking
  200 characters can be followed by a new section. `fire_char` stays set once set; it never un-fires, so the
  decision core must judge staleness itself.
- **It cannot protect a later `tool_use`.** It marks a stream `skipped` when a non-text block *starts*, but a
  `tool_use` block that starts after the fire point arrives after the decision to cut would already have
  been made. For a cancel this is not a guard; it is a hazard. A text block can be followed by a `tool_use`
  that has not started yet.
- **It does not treat thinking as unsafe** and does not track which block is open, so the open-block state
  must be tracked separately (the new observer does).
- It never sees the user's question, and it judges words, not meaning.

## 4. Cost model

Everything below is reproduced by `scripts/validate_cost_model.py` (reads the catalog through `pricing`) and
pinned by `cli/assets/gateway/tests/test_cheap_validate_cost.py`.

### 4.1 Inputs, and where each came from

| Input | Value | Source |
|---|---|---|
| Judge model | `claude-haiku-5-5`: $0.10 in, $0.50 out per million; `longContext` over 100,000 input tokens bills the whole request at $0.50 / $2.50 | catalog, observed (`pricing.resolve_model`) |
| Main models, output per million | `claude-sonnet-5-5` $10, `claude-opus-5-5` $20, `claude-fable-5-2` $40 | catalog, observed |
| Main models, cache read per million | $0.10, $0.20, $0.20 | catalog, observed |
| Mean input tokens per Claude Code call | 342,843 (2026-09) | feasibility doc section 3, observed |
| Mean output tokens per Claude Code call | 953 to 968 | same |
| Output share of spend | 8 to 10 % | same (weighted with opus-4-8 ratios; model mix unverified) |
| Judge input | 200 scaffolding + 500 question (truncated) + answer so far (cap 6,000), judge output 12 tokens | assumed |
| `c`, share of fires the judge confirms | 0.7 | **assumed, unmeasured** |
| Main model speed, judge latency | 50 tokens/s, 0.6 s, so 30 tokens are generated before a cancel can land | **assumed, unmeasured** |

### 4.2 The judge's own cost

One call, answer so far `A` tokens, `C_J = (200 + 500 + A) x $0.10/M + 12 x $0.50/M`:

| A | judge input | `C_J` |
|---|---|---|
| 300 | 1,000 | $0.000106 |
| 1,000 | 1,700 | $0.000176 |
| 2,000 | 2,700 | $0.000276 |
| 4,000 | 4,700 | $0.000476 |
| 6,000 | 6,700 | $0.000676 |

**Checking repeatedly is the expensive design.** A judge that re-reads the growing answer every 250 tokens
costs 1.8x one check on a 500-token answer, 3.1x at 1,000, 5.5x at 2,000 and 9.7x at 4,000 (each against
a single check on an answer of the same length; the first version of this paragraph compared them with a
fixed 2,000-token check and printed 0.8x to 16.7x, which was wrong, and `scripts/validate_cost_model.py`
and its test now pin the corrected multiples). So the judge runs only after the sentinel (free) has fired,
once per stream, plus one retry only when the first call returned no verdict.

### 4.3 Break-even and the premature-cancel penalty

Per stream where the sentinel fires, with `R` tokens left at that moment and `g` tokens generated while the
judge runs (`g = speed x latency`):

```
saving  = c x max(0, R - g) x p_out(main)          (only if a disconnect really stops billing)
cost    = C_J                                       (paid on every fire, confirmed or not)
penalty = c x pi x C_retry                          (a premature cancel makes the user ask again)
net     = saving - cost - penalty
R*      = g + (C_J / c + pi x C_retry) / p_out(main)     the break-even R
C_retry = mean input tokens x cache-read rate       (the re-asked turn reads the context again)
```

`R*`, the tokens that must still be coming at the fire point (`C_J` at A = 2,000, `c` = 0.7, `g` = 30):

| Main model | `p_out` | `C_retry` | pi = 0 | pi = 1 % | pi = 2 % | pi = 5 % |
|---|---|---|---|---|---|---|
| sonnet-5-5 | $10/M | $0.0343 | 69 | 104 | 138 | 241 |
| opus-5-5 | $20/M | $0.0686 | 50 | 84 | 118 | 221 |
| fable-5-2 | $40/M | $0.0686 | 40 | 57 | 74 | 126 |

Sensitivity of `R*` (opus-5-5, pi = 0) to judge latency and main-model speed, tokens:

| latency \ speed | 30 t/s | 50 t/s | 80 t/s | 120 t/s |
|---|---|---|---|---|
| 0.3 s | 29 | 35 | 44 | 56 |
| 0.6 s | 38 | 50 | 68 | 92 |
| 1.0 s | 50 | 70 | 100 | 140 |
| 2.0 s | 80 | 120 | 180 | 260 |

Reading it: on opus-5-5 a fire with 100 tokens left, a perfect judge and no premature cancel saves $0.0014
against a $0.00028 judge, a ratio of 5. **One premature cancel in 35 confirmed ones removes the whole
margin**, because re-asking a 343,000-token context costs $0.0686 in cache reads alone. The dollar model
ignores answer quality, which is the larger risk.

**Not in this model:** a subscription user's judge call consumes plan quota, not dollars; the gateway holds
no key of its own (the prefetch row in `features.py` says so), so a judge call rides on the caller's
credentials; the judge reads the user's question and the partial answer, which leave for the same provider
the main call already went to, and are not stored.

### 4.4 The ceiling

`ceiling = output share of spend x e x f`, where `e` is the share of output tokens in eligible streams and
`f` the share of those after the fire point. With output at 8 to 10 % of spend:

| `e` \ `f` | 5 % | 15 % | 30 % |
|---|---|---|---|
| 0.5 % | 0.002 to 0.003 % | 0.006 to 0.007 % | 0.012 to 0.015 % |
| 5 % | 0.020 to 0.025 % | 0.060 to 0.075 % | 0.120 to 0.150 % |
| 25 % | 0.100 to 0.125 % | 0.300 to 0.375 % | 0.600 to 0.750 % |
| 100 % | 0.400 to 0.500 % | 1.200 to 1.500 % | 2.400 to 3.000 % |

These are gross: before the judge, before premature cancels and before the billing question.

## 5. The funnel (why `e` is probably tiny)

1. **Tools offered.** A cancel after a closed text block can discard a `tool_use` that was about to start;
   "never cancel an open `tool_use`" is not enough, because it has not opened yet. The request declaring
   `tools` (and `tool_choice` not `none`) must block a cancel. Claude Code, the traffic in the event store,
   sends tools (inferred; the store has no tools field, so the shadow counts it as `tools_offered`).
2. **Task class.** `task_class.py` calls `code_fix` and `code_gen` critical and `default` "leave it alone".
   High-stakes here is exactly `{code_fix, code_gen, default}` plus any name the module does not know (fail
   closed). That leaves `summarize`, `explain`, `review`. The classifier is a keyword heuristic over the last
   user turn and fails toward critical, so a misclassification costs a missed saving. It does not know about
   security, money, legal or medical content; this layer adds no such detector in v1 and says so.
3. **A closed code fence.** The sentinel fires only with one. The classes left after (2) rarely produce code
   blocks.
4. **A judge that agrees, with enough left to say.** Section 4.3.

`e` is the product of the first three. It is unmeasured and the shadow counts each stage (section 7).

## 6. What breaks around a cancel (for the handler seam, not built here)

All of these are observed in `app.py` or the docs, and go into the cover note:

- The client receives no `content_block_stop`, `message_delta` or `message_stop`. The stream flow in the
  docs is block events, then `message_delta`, then `message_stop`. A harness that sees a stream end without
  them may read an error and retry, which costs more than it saves. The patch has to synthesize the ending
  (`content_block_stop`, a `message_delta` with `stop_reason: end_turn`, `message_stop`).
- The provider's cumulative `output_tokens` arrives on `message_delta` (the docs example sends it once, at
  the end, with `output_tokens: 1` on `message_start`). A cancelled stream never reports it, so
  `_SseUsageSniffer` would keep the `message_start` value and set `usage_source = "body"`, booking a
  near-zero output cost as a measurement. A cancelled row must be `estimate` and excluded from dollar figures.
- `Metrics.record_layer_event` values avoided tokens only as `cache_read` or as fresh input
  (`metrics.py` lines 786 to 788). Avoided **output** would be priced at the input rate, five times too low
  on opus-5-5. The library records through a `token_class="output"` branch that this change adds to
  `record_layer_event` (a small additive edit, tested), so `dollars_avoided` uses the output rate.
- A mid-stream token count is an estimate (characters over four) unless the provider sent a delta.

## 7. Design that follows

- `decide(partial_text, task_class, tokens_so_far, judge_verdicts, sentinel_signal) -> Decision(cancel,
  reason, basis)`: pure, never raises, **two agreeing signals** (the sentinel and a judge verdict, each fresh
  against the text), and every guard returns a named reason. `sentinel_signal` carries the block state the
  sentinel lacks (open block, tools offered, thinking seen); anything missing or unknown means no cancel.
- `StreamObserver`: fed the SSE events `_SseUsageSniffer` already parses, tracks the open block, builds the
  bounded partial text, feeds a `layers.ShadowSentinel`, and produces the `sentinel_signal`. Never raises.
- Judge: an injectable adapter. The default returns "no verdict", so an unwired layer can never cancel. An
  API adapter takes an injected `post` callable (no network in tests). It runs as a task off the forwarding
  path, so forwarding bytes is never delayed. Real use needs the owner to decide that a judge call may ride
  on the caller's credentials.
- Shadow outcome: when the full answer has arrived, the exact premature-cancel rate (a `tool_use` after the
  cut, a new code block after it, or more than half of the post-cut words new), the tokens the cancel would
  have saved, and the judge's own cost, with `tokens_avoided = 0` on the shadow row and the hypotheticals in
  `detail`.

## 8. Overlaps

| Other work | Overlap | Handling |
|---|---|---|
| Shipped `ShadowSentinel` (PR #11) | the second signal | reused, unchanged |
| `midstream_cap` (`wt/midstream-cap`, nothing on `origin/dev` yet) | reads the same sentinel result for a "cap-eligible population" (no tools, no thinking, allowed class) | **not reused** (unmerged). My eligibility is computed from the request and stream itself; if theirs lands, a follow-up can share it |
| `early_exit` (batch C) | decides between requests, not within a stream | disjoint |
| `race` (net-new set) | `git log origin/dev..` shows no commits on its branch | disjoint |
| `LAYERS` / `features.py` pins | **superseded, see section 10:** `LAYERS` and `FEATURES` are now built from `layer_catalog.py`, so no hand edit and no pinned test is touched | the layer is a held catalog row today and moves to `SEAM_ROWS` in the seam patch |

## 9. Not verified, and the gates

- **Not verified:** that disconnecting stops billing; any real stream; the judge's latency and agreement
  rate (`c`); the real remaining tokens `R` at the fire point; the share of Claude Code calls offering tools;
  how often a closed fence appears in the allowed classes. No `layer_events` table exists in the local ledger
  (`~/.cheaper/metrics.db` has only `decisions`, 94 rows), so the sentinel has produced no real data yet.
- **Go gates, all measured by the shadow before any wiring is considered:** (1) eligible share of calls (no
  tools, allowed class, sentinel fired) of at least 10 %; (2) mean remaining tokens at the fire point above
  the `R*` for the main model at the measured premature rate; (3) premature-cancel rate with an upper 95 %
  bound under 2 %; (4) a billing probe, run by someone with a key and a budget, that shows a disconnect
  stops generation and billing.
- **Synthetic-stream results are not real-traffic results.** Every test of the decision core and the
  shadow outcome uses constructed streams and says so.

## 10. Update, 2026-12-23: how it landed, and what the real event store says

**How the code reached `dev`.** My worktree was removed when this session restarted, and its pushed
commits (this doc `81ec914`, the module `0dad94e`) are in `origin/dev` through the harvest merges of
2026-12-21 (`466ec6e3`, `f6e8df1e`). Since then the all-layers catalog (`layer_catalog.py`) builds
`layer_kit.LAYERS` and `features.FEATURES`, and it lists this layer as a **held** row, id `cheap_validate`
("it watches the response stream, which the request stage cannot see"), unwired and switchable by no one.
So section 8's last row is superseded: nothing here edits `LAYERS`, `features.py` or a pinned test. With the
seam patch the row moves from `HELD_ROWS` to `SEAM_ROWS` as id `validate`, module `cheap_validate`, the way
`constrain` / `constrained_decode` already does. The `token_class="output"` valuation I planned to add to
`Metrics.record_layer_event` is already on `dev` (`out_tok`, with `output` as an alias), so section 6's
third bullet is done by someone else and `test_cheap_validate_metrics.py` pins that this layer's rows use it.

**Real traffic, measured read-only on 2026-12-23** with `scripts/traffic_analysis.py`'s own readers
through `heavy-run --local` (counts and ratios only; absolute dollar amounts are left out because this repository is public, and the script prints them; the store holds no text): 651,743
raw lines folded to 186,332 rows, of which **143,184 Claude Code calls with provider-reported usage**, all
priced from the catalog.

| What | Value |
|---|---|
| Output dollars / total dollars | **10.57 % of spend** (the 8 to 10 % in section 4 was an estimate; this is a count; the dollar amounts are left out) |
| Output tokens per call | p10 88, p25 234, **median 506**, p75 1,014, p90 1,901, p99 6,873, mean 935 |
| Calls with under 100 output tokens | 10.4 % of calls, 0.15 % of output tokens: they can never reach the break-even |
| 100 to 300 / 300 to 1,000 | 21.5 % of calls (4.7 % of output tokens) / 42.7 % (26.6 %) |
| 1,000 to 3,000 / 3,000 and over | 20.6 % of calls (35.4 % of output tokens) / 4.8 % (33.2 %) |
| Served on opus | 120,953 calls, 116.5 M output tokens = 95.4 % of the output dollars, at a mean rate above the $20 per million list price (fast mode and long-context repricing, not decomposed here; the mean is left out) |
| Served on sonnet / haiku / other | 21,002 calls / 437 calls / 792 calls (dollar amounts left out) |

What this does **not** show. The store has no tools field, no stop reason and no text, so it cannot say
what share of calls offered tools (inferred: nearly all, from Claude Code), how many answers ended in a
closed code fence, or how many tokens followed one. Only the shadow sentinel's rows can, and the local
ledger had none when read on 2026-12-20: `~/.cheaper/metrics.db` held only `decisions` (94 rows) and no
`layer_events` table at all. So `e` and `f` in section 4.4 are still unmeasured, and the 10.57 % is the
only number here that is a measurement of the ceiling's first factor.

**What changes in the verdict: nothing.** The ceiling's first factor is a little higher than estimated and
the other factors are unmeasured, so a cancel stays no-go and the library plus shadow measurement stays
the deliverable. One premise was corrected while testing: a judge verdict and the sentinel's window go
stale at the same offset (`stale_chars` after the fire point), so a real verdict is never re-asked; only a
call that returned no verdict is retried (`ValidateConfig.max_checks`, default 2).
