# Layer 2 of batch C: `depth_limit`, an adaptive ceiling on tool-call depth

Spec: `docs/infra-savings/2026-12-21-layers-c-spec.md` section 2. Survey: `2026-12-21-layers-c-survey.md`
(sections 1 to 5). Module: `cli/assets/gateway/app/depth_limit.py`. Tests:
`cli/assets/gateway/tests/test_depth_limit.py`. Measurement script: `scripts/depth_analysis.py` with
`tests/test_depth_analysis.py`. Written 2026-12-21 against `origin/dev`.

Labels: **observed** means read in the code or the provider docs, or measured on the local store;
**inferred** means reasoned, not checked; **unverified** means not checked at all.

## 1. What this is, in one paragraph

A pure decision library. From the trailing `tool_use` / `tool_result` rounds of a Messages body it
reads the loop's depth, estimates progress, and returns an `Advice` (a depth ceiling, a reason) plus a
verdict on a given additional call. In every mode the request body comes back as the very same object.
Nothing in the repository reads the advice yet, so the one thing `shadow` does is **score** it: it
recomputes what it would have advised before the round that just ran and compares that with what the
round returned. It is off by default, ships `wired=False`, and claims no saving.

## 2. Premise checks (survey section 5, item 2, and what else turned up)

| Premise | Result |
|---|---|
| The loop lives in the client; the gateway sees one request at a time | **Confirmed, observed.** At request N the last round has already run. The gateway can neither stop that call nor undo its result. |
| "Advisory to the tool-execution path" has a wire form | **It has no reader, and the wire forms are not free.** Section 3. |
| `task_class.classify(body)` gives the task class | **False mid-loop, observed.** It reads the last user message, which deep in a loop is a `tool_result` message; `content_text` skips tool results, so it returns `default` every time (pinned by `test_mid_loop_classify_is_default_but_the_turn_opener_decides_the_class`). The module uses `classify_text` on the human message that opened the turn. |
| "No dollar column exists in `layer_events`" (survey sections 1 and 4) | **False, observed.** `metrics.py:583` has `dollars_avoided`, and `Metrics.record_layer_event` (`metrics.py:744-812`) values it on write from `model`, `tokens_avoided` and `token_class` (`cache_read`, anything else priced as `in_tok`), storing NULL for a model outside the catalog. Nothing needs deriving in a reader. The dispatcher confirmed this. |
| A shadow figure is safe to write as a ledger row | **No.** `layer_summary` sums `dollars_avoided` without looking at the mode, so a shadow row with `tokens_avoided > 0` would read as a real dollar saving. Shadow therefore writes **no ledger row**. The would-be figure travels in `LayerEvent.detail` with `token_class` and `model`. |
| An explicit override flag exists | **Two already do, observed.** `x-router-bypass: 1` makes the gateway forward the raw body before any layer runs (`app.py:1036`, `:1509`), and `x-cheaper-layers-off: depth_limit` is the per-request kill switch every layer gets once its name is in `layer_kit.LAYERS`. The one new header, `x-cheaper-depth-limit: N`, only **raises** the floor. |
| Sibling predictors have landed | **None** (section 5). |

## 3. What "advisory" can mean on the wire, and who reads it

Observed, from the provider documentation fetched 2026-12-21 (`tool-use-with-prompt-caching`,
`mid-conversation-system-messages`):

| Lever | Effect on the cache | Verdict |
|---|---|---|
| Remove or edit `tools` | "Modifying tool definitions" invalidates the **entire** cache. | Never: a full re-write of the prefix, when cache reads are 76% of input spend (batch A survey). |
| Set `tool_choice` | "Changing `tool_choice`" invalidates the **messages** cache. | Never: same cost, and it changes the model's behaviour for the whole request. |
| Append a `role: "system"` text message after the last `tool_result` | Prefix-safe. Needs a beta header (`mid-conversation-system-clear-at-2026-08-21` for a turn-scoped one) and a supported model. | **The only prefix-safe wire form, and its reader is the model, not the tool path.** The client never echoes a message the gateway injected, and the docs say a cleared message must be "resent verbatim", so the gateway would have to keep a per-session memo and replay it at the same position on every later request, or the cache misses. Phase two. |
| `tool_removal` in a system message (beta `inline-tools-2026-09-15`) | Prefix-safe: `tools` stays unchanged. | Model-facing too, same replay memo, and a removed tool the model needs is a quality risk. Phase two. |
| A header or an endpoint a harness polls | None: the request is untouched. | **The only reader on the tool-execution path is a harness-side hook** (a `PreToolUse` hook can deny a call). It needs a JavaScript port of this logic or an endpoint that returns the advice; neither exists. Phase two. |

So v1 computes the advice, scores it retrospectively in shadow, and lets the numbers decide whether a
reader is worth building. Nothing here lowers a request's cost, and the doc claims no saving.

## 4. How a verdict is scored, since a rejection can only be retrospective

At request N the history ends with call k and its result. The module recomputes the advice from rounds
1..k-1 plus the words sent with call k (what a hook would have known before running it), then reads
what call k returned: **stale** (under 20% unseen lines), **novel**, or **unknown** (an image-only
result). `would_reject` with outcome `stale` is a hit; `would_reject` with outcome `novel` is a false
rejection, the cost of the policy. A test pins that the advice before call k does not change when call
k's result changes.

What a rejection would have avoided is **not** known. If call k had been denied, the model still makes
its next request (it must see the denial), so no call is avoided by that alone. What is avoided is the
result's tokens in the context, and later rounds only if the model would have stopped. Shadow cannot
see that counterfactual. The one figure it writes is `would_avoid_tokens_est`: the result's characters
divided by 4, a deliberately **low** estimate (code and JSON run more tokens per character), under
`token_class` **`in_tok`** because call k's result first enters the context in request N (a later
request would read it at the cache rate, which this figure ignores, so it undercounts).

## 5. Overlap with the siblings (checked 2026-12-21 against `origin/dev` and every worktree)

`git ls-tree` of `origin/dev` `cli/assets/gateway/app/` matches none of `elide|elision|pre_inject|quota|
incremental|early_exit|tool_result_cache` (positive control, the same command on `layer_kit`: 1 match).
Unmerged work exists, read only to draw the line, never copied: `elision.py` (batch B `elide`, branch
`optimistic-dijkstra-62c7af`), `pre_inject.py` (`layer-pre-inject-dd5eaf`, 9 commits ahead),
`tool_result_cache.py` (`layer-tool-result-reuse-6d8d19`, 1 ahead), `incremental_tools.py` (0 ahead).

| Sibling | What it reads | Boundary |
|---|---|---|
| `elide` (batch B) | A repeated identical call: key (tool name, input hash), allowlist Read/Glob/Grep, reset by any non-allowlisted call | Mine never looks at call arguments. It reads **progress** (completion words, open items, result novelty). Theirs asks "was this exact call made and answered already"; mine asks "is the task so near done that one more read is not worth a round". |
| `pre_inject` (batch D) | A **call predictor** for the next tool step | **Defer.** Mine predicts nothing. `Advice.assess(names)` takes a call from whoever predicts one. When a predictor lands, the hook that joins them is phase two. |
| `tool_result_reuse` | In-history duplicate results | The novelty reader here (`_novelty`) is a private, hash-only line counter. If that module lands first, swap it in; never both. |
| `incremental-tools`, `quota` | Slicing one result; rate-limit headroom | No shared ground. |
| `early_exit` (batch C, phase two) | The decision to stop, by comparing a step's value with its token cost | Mine never says "stop": it sets a ceiling on rounds and judges a given call. `early_exit` owns the cost comparison and the two-consecutive-steps rule. It may import `read_turn` once both have landed. |
| shipped `ShadowSentinel` (`layers.py`) | One stream's tail, not the loop | Different level: one response vs the loop across requests. |

The read-only allowlist is three different lists today (`elide`: 3 names; `tool_result_reuse`: 5; mine:
`Read`, `Grep`, `Glob`, `LS`, `NotebookRead`). Mine is a module constant, so converging later is one line.

## 6. What was built

`depth_limit.py` (pure; imports `layer_kit`, `layers.Counters` and `task_class`, nothing from `router`,
`fingerprints_*`, `store`, `metrics` or `app`). The module docstring carries the full definitions; in
short:

| Piece | Definition |
|---|---|
| turn, round, depth | The messages from the last human user message (no `tool_result`); a round is one assistant message with `tool_use` plus the user message carrying its results; parallel calls are one round; `role: "system"` messages are transparent. Client compaction restarts the turn, so depth is a **lower bound**. |
| novelty | Share of a round's distinct lines of 12+ characters not seen in an earlier round. Blake2b 8-byte hashes, in memory, per call. Empty result 0. Image-only result unknown (`None`), which neither raises nor lowers the stall signal. |
| progress | `60 * signals / 2 + 40 * stall / 100`, whole percents, `signals` = completion phrases in the latest two assistant messages plus one if the latest `TodoWrite` list is all completed, capped at 2. Capped at 25 while a tool errored in the last round, an open-item phrase appears, or a todo item is not completed. |
| ceiling | `max(FLOOR[class], depth + SLACK[class] * (100 - progress) // 100)`. Floors 8 for `code_fix`, `code_gen` and `default`; 4 review; 3 summarize and explain. No signal means no ceiling. |
| low value | Every tool read-only (`Read`, `Grep`, `Glob`, `LS`, `NotebookRead`), nothing open, and `depth + 1` over the ceiling. A mutating or unknown tool is never judged. |

Entry points: `advise(body, headers)`, `read_turn`, `evaluate_last_round`, and the seam-shaped
`apply_depth(body, headers, *, req_headers, session, model, family, env, sink, mode)` returning
`(body, headers, on_complete)` with the caller's own objects. It emits `LayerEvent`s (`advise`,
`limit_change`, `would_reject`, `allowed`, `skip:no_loop`; `applied` always `False`,
`est_tokens_avoided` always `None`) and bumps `depth_limit.*` counters. "Every limit change logged" is
met statelessly: the limit before the last round is recomputed from the history, so the gateway keeps no
per-session table and the result is the same on every request.

**Fail closed.** Any fault returns no advice and counts `depth_limit.error`. Work is bounded (last 200
rounds, 60,000 characters and 2,000 lines per result). `on` behaves as `shadow` and counts
`depth_limit.on_is_shadow`, because acting is not built.

## 7. Measurement on the real local store (2026-12-21, heavy-run `--local`, read-only)

`scripts/depth_analysis.py` over `~/.cheaper/events`. **Instrument check:** 645,014 raw log lines (the
same count step one reported) fold to 180,903 rows and 137,755 Claude Code calls with provider-reported
usage (43,148 other-harness rows excluded, 0 unplaced), against step one's 137,749: 6 more calls, cause
not determined. Main thread 68,796 calls, sub-agent 68,959. Peak memory 437 MB.

**What the store can say.** It has no tool name, result or stop reason, so `depth_limit`'s own definition
of a low-value call cannot be evaluated on it at all. Two proxies are used and both are labelled in the
output: a **run** is consecutive calls of one session and thread at most GAP seconds apart (a longer gap is
read as a person), and a call's **new input** is `tin - (previous tin + previous output)`, which in a loop
is the tool result. Both are wrong in known directions (a quick human reply merges runs; a tool slower
than GAP splits one; a small result is as likely a successful `Edit` as a useless `Read`).

| Main thread, gap | Runs | Length p50 / p90 / p99 / max | One-call runs | Calls beyond depth 10 | Spend beyond depth 10 | Beyond 10 with a result under 200 tokens: calls / spend |
|---|---|---|---|---|---|---|
| 30 s | 12,093 | 3 / 14 / 41 / 148 | 30% | 27.6% | 21.1% | 12.0% / 9.3% |
| 60 s | 5,335 | 6 / 31 / 97 / 282 | 15% | 52.7% | 42.8% | 23.2% / 18.8% |
| 120 s | 3,001 | 11 / 57 / 161 / 312 | 7% | 67.2% | 55.9% | 29.0% / 24.0% |

Shares are of the main-thread population's calls and spend. Read it three ways:

1. **Loops are deep, so a depth ceiling is not moot.** At any gap the median loop is several rounds and
   the 90th percentile 14 to 57. Spend beyond depth 10 is 21% to 56% of main-thread spend, an answer that
   moves 2.6x with the one number the store cannot fix (the gap).
2. **A near-zero ceiling is not what was measured, and that proves little.** About 43% to 44% of calls
   beyond depth 10 added under 200 tokens (8,239 of 18,964 at 30 s; 15,940 of 36,221 at 60 s), 9% to 24%
   of spend. That is a size proxy only. It cannot tell a useless `Read` from a successful `Edit`, and it
   says nothing about whether the task was near complete.
3. **The realisable share is unmeasured and smaller by construction.** The layer would act only on a
   read-only call, with a completion signal, a stalled novelty and nothing open. None of those three
   factors is in the store. The honest bound is "at most 9% to 24% of main-thread spend sits where the
   layer could ever speak", and the only way to learn the real fraction and the false-rejection rate is
   the shadow counters on real requests (the seam patch).

**Sub-agents.** 50.1% of calls. Their loops read as enormous (p50 9, p99 886, max 2,832 at 60 s) because
concurrent sub-agents of one session share one `(session, thread)` key here, so the figures are unusable
beyond saying the population is half the traffic. Calls beyond depth 10 with a result under 200 tokens
are only 5% to 7% of all sub-agent calls (12% to 29% for the main thread): a sub-agent's result is
usually a large one. Whether the gateway can tell sub-agent requests
apart (a distinct `x-session-id`) is unread.

**Not measured:** tool names, the share of read-only calls, completion and open-item phrases, result
novelty, the task class of any real loop, and the false-rejection rate of the policy. No transcript was
opened.


## 8. Kill switch, override, ledger and latency

| Item | State |
|---|---|
| Kill switch | `CHEAPER_LAYER_DEPTH_LIMIT` (`off` default, `shadow`, `on`), `CHEAPER_LAYERS_DISABLE`, `x-cheaper-layers-off: depth_limit`, all through `layer_kit.layer_mode` once the name is in `layer_kit.LAYERS` (the last commit). Until then the library takes `mode` as an argument and the tests monkeypatch the registration. |
| Override | `x-router-bypass: 1` (the whole gateway skips layers), `x-cheaper-layers-off`, and `x-cheaper-depth-limit: N` which only raises the floor (1 to 200). A malformed value is ignored and counted (`depth_limit.override_ignored`). |
| Ledger | **No row in any mode** (section 2). `token_class` is `in_tok` and the model is in `LayerEvent.detail` so a reader can value the would-be figure with the catalog; `Metrics.record_layer_event` would value dollars itself on a real row. |
| p95 added latency | Measured by `layer_kit.timed` into a 512-entry window (`latency_p95()`); a test asserts p95 under the 200 ms budget on 120 rounds of 80 lines. Plain-script timing on a loaded Mac, 25 runs each: 30 rounds x 40 lines (62 kB of results) p95 0.9 ms; 120 rounds x 80 lines (499 kB) 6.2 ms; the 200-round cap with 400 lines per round (about 7 MB) 50.2 ms. It would run synchronously on the event loop. |
| Dashboard, tagline | Not edited (survey section 3). Counters live in `depth_limit.COUNTERS`; `GET /api/v1/layers` does not expose them yet (it reads `layers` and `more_layers` only), which a follow-up owns. |

## 9. Not verified, and decisions for the owner

- **Every signal is a heuristic, none validated on real tool results.** The completion and open-item
  phrases are English regexes; the todo reader knows one harness's `TodoWrite` shape; novelty is a line
  hash, so a result that merely reorders lines reads as old and a reformatted one as new. No real tool
  result was read: the event store holds none and no raw transcript was opened (the sanitizer rule).
- **The policy's precision is unknown.** Shadow is the only way to learn it, and it needs the seam in
  the cover note (`2026-12-21-layers-c-depth-limit-seam.md`). Until a precision exists, no reader
  should act on the advice.
- **Sub-agents.** Whether a sub-agent's requests carry their own `x-session-id` is still unread; the
  module does not depend on it (it reads one body), but a hook reader would.
- **A read-only allowlist is a judgement.** `LS` and `NotebookRead` are on it, `WebFetch`, `WebSearch`
  and every MCP tool are not.
- **Owner decisions:** (1) whether to build a reader at all, and which one (a harness `PreToolUse` hook
  is the only one on the tool-execution path); (2) whether the gateway may keep a per-session replay
  memo of injected system messages, which the prefix-safe wire forms need; (3) the open question on
  prompts on disk is untouched: nothing here stores any.

## 10. Process deviations and how to reproduce

Lock-step phases that ran in substance: issue, plan, implement, test, mutation check, a second reading
of the transcript by the advisor before code, audit of the diff. **Not run as named phases:** the
independent `reviewer` and `reviewer-qa`, UAT, the audit lanes beyond this doc, both plan sub-agents and
the team MANIFESTO reads. Each is N/A, not done (the board's Process deviations table has the row).

**Results (heavy-run `--local`, 2026-12-21, explicit paths, `CHEAPER_FEATURES_FILE` pointed at a missing file):**

| Check | Result |
|---|---|
| `test_depth_limit.py` | 53 passed (33 functions, parametrised). The first run of 5 files gave 166 passed and 1 failed: one more test that pinned the layer set, in `test_layer_kit.py` (a grep for `LAYERS` had missed it; fixed). In all, four tests that pinned the set were relaxed to follow the tuple. |
| Mutation check (`scripts/depth_limit_mutations.py`) | Control green (53 passed); **17 of 17 mutants killed**, each by its named test. |
| Importer blast radius (23 files: every test importing `layer_kit`, `features` or `more_layers`, plus the new tests) | 964 passed, 17 failed (after the third merge of `origin/dev`; the first run had 948 passed, 17 failed, the second 952 and 17). |
| Control for those 17 | The same five files at the base commit `e37deb7` (the `origin/dev` this branch last merged), by `git archive`: **17 failed, 560 passed, and the failure names are identical** to the branch's (17 failed, 565 passed), line for line, and the same held at the two earlier bases (`bc2ea73`, `e34f27d`): 16 of `test_layer_mode_agrees_with_layer_kit_for_every_switch_combination` and 1 of `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`, all in `test_max_tokens_adapt.py`. **Pre-existing, not caused by this branch.** The full 23-file run adds no failure name that is not in the control. |
| Seam patch, applied to a scratch copy | `git apply` clean; 212 passed, 1 failed. The one failure is `test_every_doc_path_in_the_registry_exists`, which fails on the first row's doc (`hoist`) because the scratch copy carries no `docs/` tree; not caused by the patch. Control with the call removed: **all 4 route tests fail**, on their counter assertions. |

Not run: CI on the PR (4 checks pending when this was written), the JavaScript suites, any real provider.
An earlier scratch run found two defects in the patch itself, both fixed before this result: the route
test rebuilt the loop for each post (tool ids come from a counter, so two posts differed), and
`test_features_api.py` pinned the editable set.

```
# the measurement (needs the local store, so --local; reads only)
python3 scripts/depth_analysis.py --summary --gaps 30,60,120
# the tests (explicit paths; add the three that pin the layer tuple after registration)
python3 -m pytest -q cli/assets/gateway/tests/test_depth_limit.py cli/assets/gateway/tests/test_depth_analysis.py cli/assets/gateway/tests/test_traffic_analysis.py
```
