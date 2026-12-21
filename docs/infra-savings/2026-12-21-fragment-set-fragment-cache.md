# Layer `fragment_cache`: step zero, and the boundary it ends at (fragment set, layer 2)

Written 2026-12-21 (UTC) on a branch cut from `origin/dev` `4294217`. **observed** = read or run in this thread, with the
command or file named; **inferred** = reasoned, not checked; **unverified** = nothing here can check it. Spec:
`2026-12-21-fragment-set-spec.md` section 2. Survey: `2026-12-21-fragment-set-survey.md` (sections 2 to 5 binding). A grep
that matched nothing is written "my grep did not match".

## 1. Verdict: NO-GO, no module. The deliverable is this boundary doc, a measurement script and its tests.

| Question (survey section 4, item 2) | Result |
|---|---|
| (a) Where are billed tokens avoided that shipped `hoist`, `delta_context` and `cache_prefix` do not cover? | **Nowhere a gateway-only layer can reach.** A reference a local assembler expands before the provider call puts the same bytes on the wire (section 3.1). The wire-legal levers are breakpoint placement (shipped) and a label the model reads (`substring_hoist`, `tool_result_reuse`, `session_tool_share`, `boilerplate_extract`). The one provider feature that removes tool-description tokens is `defer_loading`, which belongs to the tool-subsetting owner (section 3.4). |
| (b) How much of the spec's stable fragments do the shipped layers already keep in the cached prefix? | On a client with no breakpoint: all of the head from the second call and the stable run from the third, by construction and pinned by tests. On the measured traffic the **client's own breakpoints** keep it: 99.40% of later calls read 1,000 tokens or more, the shared head is 30,123 to 40,721 tokens (about 12% of a 339,466-token mean prompt), and the shipped layers stand down (section 4). |
| (c) Model-visible form | Not mine. `boilerplate_extract` owns any label scheme (survey section 2). Its PR #64 ended at a boundary doc too, with no table and no module (section 6). |
| (d) The memo (content hash to fragment, per session, bounded, memory only) | **Not built.** Alone it avoids nothing, the shipped `PrefixTracker` already is that structure for what the cache layers need, and three siblings found a memo cannot promise the prefix stability a rewrite needs (section 5). |

Touched: `scripts/fragment_head_size.py`, `cli/assets/gateway/tests/test_fragment_cache.py`, this file, and my board row.
**Not touched:** `layer_kit.LAYERS` (no name added), `features.py` (no `Feature` row, no switch for a layer that does not
exist), `more_layers.py`, `app.py`, `router.py`, `fingerprints_*`, `tagline.js`, `dashboard.html`, `store.py`, `metrics.py`.

## 2. What I read

Observed: the spec (all), the fragment-set survey (all), the layers-c survey sections 4, 6, 7, the net-new survey
sections 3 and 5, the import-prune survey section 1 (the earlier-spec-owns-the-mechanism rule), the step-one traffic
measurement (all), `cache_prefix.py`, `hoist.py`, `delta_context.py` and `more_layers.py` (all, on `4294217`),
`layer_kit.py` lines 76 to 152 and `est_tokens`, the substring-hoist step-zero doc (branch
`claude/layer-substring-hoist-850bc5`, `d0d76d5`), the header and structures of `session_tool_share.py` (branch
`wt/session-tool-share`, `8d89324`) and of `tool_result_cache.py` (branch `claude/layer-tool-result-reuse-6d8d19`,
`8ce66b1`). Provider docs, read 2026-12-21 through the Claude docs tool: "Tool use with prompt caching" and "Cache
diagnostics". **Not read:** the other four docs in the survey's read-first list beyond the sections named, the
bodies of `substring_hoist` and `skeleton-reuse` (neither has landed), and any provider's documentation outside Anthropic's.
Nothing from an unmerged branch was copied; sibling worktrees were read, never edited.

## 3. Where a billed token could be avoided (check (a))

### 3.1 The spec's design, as written: no token avoided (observed in the shipped code, inferred for providers beyond it)

The spec: replace a repeated fragment by a short reference that "the local assembler expands before the provider call".
Expanded before the call, the provider receives the original bytes, so it bills the original tokens. `cache_prefix.py`
says the same in its own words: no provider accepts a block by reference, prompt caching is a byte-identical PREFIX
cache, and "Nothing here shrinks a request". The Anthropic docs read here agree on the mechanism: the cache follows the
order tools, then system, then messages, and a change at one level invalidates it and everything after it.
There is no gateway-side place where a reference survives to the provider, so the design saves nothing on the wire.

### 3.2 Breakpoint placement: shipped, and pinned by existing tests (observed)

`hoist` marks the end of the head (tools, then system) once it has repeated; `delta_context` marks the end of the stable
run, or the request's own last block when it only extends the previous one. Both stand down when the client set a
breakpoint of its own (`client_has_breakpoints`), never add a fifth, skip a prefix under the model's minimum cacheable
length, and disable themselves for a session after two marked calls that read nothing. Pinned by
`test_hoist.py::test_a_repeated_head_is_marked_at_its_last_block_and_nothing_else_moves`,
`test_delta_context.py::test_head_blocks_are_part_of_the_stable_prefix` and
`test_hoist.py::test_a_client_that_caches_gets_no_marker_from_either_layer`. A "fragment cache" whose only wire-legal
effect is where a breakpoint goes is these two layers.

### 3.3 A label the model reads: not this layer (observed in sibling docs)

Replacing a later copy of a block by a pointer the model resolves is wire-legal and does shrink the request. It is
`substring_hoist` (a causal online dictionary: the rewrite of block `i` depends only on blocks `0..i`, so no table or memo
is kept), `tool_result_reuse` (a pointer for a duplicate `tool_result`) and `session_tool_share` (observe only), and the
survey gives the model-visible scheme to `boilerplate_extract`. I add nothing to that family.

### 3.4 Tool descriptions: `defer_loading`, the one provider feature that removes them (observed in the docs; not built)

The tool-use caching page says deferred tools are not part of the system-prompt prefix, and a tool the model discovers
through tool search is appended inline as a `tool_reference` block, so the prefix and its cache are untouched. It is the
only lever found that takes the spec's "tool descriptions" out of the billed prompt. It rewrites the `tools` array, adds
the tool search tool, and needs a harness that handles `tool_reference` blocks, so it belongs with dynamic tool
subsetting (`toolsubset`, worktree `layer-toolsubset-b06cee`; its doc is unread here, so that ownership is **inferred**).
I read only the caching page and a search snippet of the tool-search page. Size on the measured traffic: **unmeasured**;
the ledger cannot split tools from system inside the head.

## 4. Measurement (check (b))

Source (observed): `scripts/fragment_head_size.py --since 2026-08-01` over the local ledger, folded through `store.fold`:
the step-one population exactly, 137,749 calls in 264 sessions, 177 of 264 first calls and 136,663 of 137,485 later calls
reading 1,000 tokens or more, as that report has them. It prints counts, token totals and shares, never an id.

| What | Value | Reading |
|---|---|---|
| Shared head read by a first call | median **40,721**, p10 **30,123**, p90 85,009 tokens (177 of 264 first calls) | A first call has no earlier call of its own, so this was written by another session. It includes anything two sessions shared, so p10 is the nearest to tools plus system alone. A **proxy**, not a measurement of the head. |
| Head against the mean prompt | 12.0% of 339,466 tokens | median over mean |
| Later calls that read at least 1,000 tokens | 136,663 of 137,485 = **99.40%** | the head is already in the cached prefix on almost every call |
| Full misses (a later call that read under 1,000) | **822** = 0.60% of later calls; 767 within 5 minutes of the previous call, 728 sub-agent calls | 767 are not lifetime expiry: the prefix changed, cause unmeasured |
| Write tokens on those 822 | 120,121,700 of 829,302,633 = 14.5% of all write tokens | a full miss rewrites the whole prompt |
| Ceiling A: the head's cache-read cost | **8.06%** of total spend | a size, not a saving: recoverable only by not sending the head (3.1) |
| Ceiling B: the head's rewrite premium on the 767 in-lifetime misses | **0.753%** of total spend | an upper bound, below |
| Write to read price per token, population mean | 17.07 | mean of mixed 5-minute and 1-hour writes over the model mix |

- **Ceiling B is the most a fragment-level lever could recover here**, and it is an overstatement. It assumes the head
  bytes were unchanged on every one of the 767 calls and that a breakpoint at their end was readable. 728 of the 822
  misses are sub-agent calls, and a sub-agent plausibly carries its own system prompt and tool set (inferred), in which
  case no breakpoint could read the main thread's head. The lever itself is breakpoint placement, `hoist`'s mechanism,
  which stands down for a client that sets its own `cache_control`.
- **What the shipped layers keep, answered two ways.** On a client with no breakpoint: `hoist` marks the head's last
  block on the second call and `delta_context` the end of the stable run, so every stable fragment at the start of the
  request is inside the cached prefix and first read on the third call (pinned by the tests in 3.2). On the measured
  traffic: the ledger records usage, not who placed a breakpoint, but reads at 99.40% need one, so the clients set their
  own (inferred) and the shipped layers, which stand down for such a client, keep none of it by their own action. The
  gateway's own ledger holds 94 rows with no provider usage (step one), so how much gateway traffic carries no
  breakpoint is **unmeasured**.
- **In-request repeats are unmeasured.** How often a block of 40 or more estimated tokens repeats inside one request
  needs the request text, which the ledger does not hold and no sanitized pass has been authorized to read
  (step one, section 7). I did not read any harness transcript.

## 5. The memo (check (d)): not built, four reasons in order of weight

1. **It avoids no token by itself.** A hash-to-fragment map is useful only to expand a reference, and nothing expands
   one on the provider side (3.1). Detecting that a block repeated needs only the request: the client resends its whole
   history every turn (net-new survey, rule 1), so the first copy is always in the request being rewritten.
2. **The structure exists where it earns something.** `cache_prefix.PrefixTracker` is a bounded (`MAX_SESSIONS = 500`),
   per-session, memory-only, least-recently-used store of 64-bit segment digests behind a lock, and `tool_result_cache.py`
   keeps its own bounded `OrderedDict` for the pointers it rewrote. Nothing needs a third store, least of all one that
   holds text.
3. **A memo cannot promise the prefix stability a rewrite needs.** `session_tool_share.py` keeps no map because eviction,
   a restart or a mid-session mode flip cannot promise the identical rewrite on every later request; `substring_hoist` makes
   its rewrite a pure function of the earlier blocks for the same reason; `tool_result_cache` documents a restart as one
   cache miss. A bounded, memory-only memo has exactly the eviction and restart those layers avoid. Each such break
   re-prices the affected prefix from the read rate to the write rate, about 17 times on the population mean (section 4).
4. **A memo of fragment text buys nothing a digest does not.** v1 allows an in-memory memo and keeps prompts off disk
   (layers-c survey, rule 6), so this is not a prohibition; it is that holding prompt contents in process memory for a
   bounded number of sessions adds exposure with no capability, since a digest answers "have I seen this block".

## 6. Boundary with the siblings (survey section 2), as seen 2026-12-21

| Sibling | State seen | Boundary |
|---|---|---|
| shipped `hoist`, `delta_context`, `cache_prefix` | on `origin/dev` | breakpoint placement: this layer's only wire-legal effect |
| `substring_hoist` | step-zero doc read at `d0d76d5`; PR #54 now open with the library (tip `2a6bfcf`), not on `origin/dev`. I read its docs, not its code | text substitution inside one request, causal, no memo |
| `tool_result_reuse` | local WIP library (`8ce66b1`) | duplicate `tool_result` blocks |
| `session_tool_share` | shadow observer checkpoint (`8d89324`) | counts duplicates, rewrites nothing |
| `skeleton-reuse`, `prefix_fork` | 0 commits ahead of `origin/dev` | not read; nothing landed to reuse |
| `boilerplate_extract` | first seen with no branch or doc; **re-checked 2026-12-21 02:05 PST: PR #64** (`wt/boilerplate-extract`, `57d2035`) ended NO-GO with no module on the same wire fact, keeps no table, and cites this doc's section 5 | owns any model-visible label scheme; none is proposed. The two docs agree and neither builds a layer |

Re-checked 2026-12-21 02:05 PST at `origin/dev` `5c89371`: my `ls-tree` of `cli/assets/gateway/app` matched none of the
module names `fragment_cache`, `boilerplate_extract`, `substring_hoist`, `session_tool_share`, `tool_result_cache`,
`skeleton*`, `prefix_fork`, `loop_unroll`, `ws_norm`, `temp_adapt`, `model_switch` among 42 entries (positive control, same
command: it lists `cache_prefix.py`, `delta_context.py` and `hoist.py`). Open PRs seen: #54 (`substring_hoist`), #61 (`ws_norm`, a boundary doc), #64
(`boilerplate_extract`, a boundary doc), #30 (`temp_adapt`).

## 7. Shared lines, accounting, latency, privacy

- **Shared lines:** none touched (list in section 1). `fragment_cache` is not in `layer_kit.LAYERS`, so
  `layer_mode("fragment_cache")` stays `off`; there is no layer to switch, so no `Feature` row (a switch for an uncalled
  layer is refused) and no kill-switch test beyond the shipped layers' own.
- **Accounting:** no `layer_events` row is written and no `tokens_avoided` is claimed; the layer's contribution is zero.
  The figures in section 4 are sizes and ceilings, never savings.
- **Latency:** no critical-path code. The script is offline and read-only.
- **Privacy:** the script prints counts and shares and no id, path or text; the end-to-end test asserts that no session id,
  provider id or temp path appears in its output.

## 8. Unverified, stated now

- The shared head is a proxy (section 4); how much of it is tools and how much is system is unmeasured.
- Why 767 calls inside the cache lifetime read nothing. The provider's cache diagnostics (a `diagnostics` object on the
  request, then `cache_miss_reason` of `system_changed`, `tools_changed` or `messages_changed` on the response) is the
  documented instrument; no gateway code uses it and I did not run it.
- In-request repeat rate of 40-token blocks, and the size of `defer_loading` on real tool sets.
- Whether any gateway traffic arrives with no `cache_control` (the gateway ledger holds 94 rows without provider usage).
- Providers other than Anthropic: not examined. Only the `anthropic` family reaches `apply_more` (relayed by the surveys).
- The population is one machine's Claude Code ledger, 2026-08 to 2026-11; Codex and other harnesses have estimated usage
  and no cache split (step one).

## 9. Checks run (observed)

One heavy-run job, `--local`, 2026-12-21 02:03 PST, at the committed tree `970f9e8` (the worktree was clean before and
after). The outer command was a scratch driver that copies `app`, `tests` and `scripts` into a temp tree and runs pytest
there, once unmutated, once per mutant and once restored, so the worktree was never edited. Pytest summary lines, read
from the job's output file with no pipe, and heavy-run's own exit code (0):

| Run | Result |
|---|---|
| control, unmutated | `6 passed in 0.20s` |
| M1 `>=` to `>` on the first-call floor | red: `test_the_boundaries_are_inclusive_where_the_analyzer_says_so` |
| M2 `<=` to `<` on the 5-minute lifetime | red: the same boundary test |
| M3 median to mean for the head | red: the same boundary test (1,000, 2,000, 2,000 has median 2,000, mean 1,667) |
| M4 `<` to `<=` on the full-miss floor | red: the same boundary test |
| M5 premium counted on all misses, not those within 5 minutes | red: `test_the_dollar_ceilings_follow_from_the_fixtures_own_prices` |
| M6 head read not capped at the head size | red: the same dollar test |
| M7 first calls counted as later calls | 4 red: head, full-miss, boundary and end-to-end tests |
| M8 `store.fold` bypassed | red: `test_the_command_folds_a_ledger_and_prints_counts_only` (six log lines, one restated, must fold to five calls) |
| restored | `6 passed in 0.15s` |

Four mutants share the boundary test, so a reader who wants one named test per boundary would split it. Not run: the whole
gateway suite, and `test_hoist.py` and `test_delta_context.py`, which this change does not touch and which this doc cites as
they stand. Two earlier attempts produced no result and **no figure here comes from them**: one exited NOT RUN after 30
minutes (swap stayed over 8 GB), the other was killed when the session shut down.

**Re-run at the landed commit.** The owner's rule of 2026-12-21 is to land on `origin/dev` before testing, so the work
landed as `d498654` (a merge of `origin/dev` `1bfc157` into `wt/fragment-cache`, which also marked PR #69 merged). A second
heavy-run job at that exact tree, 02:43 PST, gave: control `6 passed in 0.77s`, the same eight mutants caught by the same
named tests, restored `6 passed in 0.05s`, heavy-run exit 0. The table above shows the names from this run as well.

**CI read back** (PR #69 head `297327e`: Linux runs 50776715012 push and 50776754935 pull_request, Windows runs 50776715059
and 50776754820). All four are red at one step each: the CLI node suite (`# tests 853, pass 852, fail 1`) and the Windows
launcher-contract tests (`# tests 11, pass 7, fail 1`), with the single failing test `no script spawns a LITERAL interpreter
name`, whose error names `thread-watchdog.js`. Control: `origin/dev` at `f9ba606`, which has none of my files (runs
50778149895 and 50778149863): the same step, the same counts, the same test name and a byte-identical error text on both
runners. So those failures are not from this change (compared by name and text against one control commit per runner).
The gateway pytest step is skipped behind the failed CLI step, so CI holds no result for `test_fragment_cache.py`; the
heavy-run result above is the proof of record.

## 10. Follow-ups, named and not started

1. **Attribute the 767 in-lifetime full misses** with the provider's cache diagnostics (section 8). It needs a seam in
   the request and response handlers (not this lane's, board rule 1) and the owner's decision on provider-side
   fingerprint retention. It is observability and avoids no token itself, but it decides whether any fragment-level
   lever has headroom.
2. **Size `defer_loading` on a real tool set**, with the tool-subsetting owner (section 3.4).
3. **Measure in-request repeats** of blocks of 40 or more tokens: needs the owner to authorize a sanitized pass over
   request text (step one, section 7). Without it `boilerplate_extract` has no measured ceiling.

## 11. Reproduce

```bash
python3 scripts/fragment_head_size.py --since 2026-08-01
```

```bash
HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run /Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --wait 3600 --reason fragment-cache-tests -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 -m pytest cli/assets/gateway/tests/test_fragment_cache.py -q -p no:cacheprovider -rs
```

The first prints aggregates from the local ledger `~/.cheaper/events`; run it from the repository root.

## 12. Task-support lock-step

Run: the selector, the reads in section 2, step zero (this doc), the implementer (script and tests), the QA run (section 9).
Not run: an independent reviewer and reviewer-qa, UAT, an audit beyond this doc, the account and community teams, and the
two AI plan sub-agents. The reason is scope: no product code or layer changed, only a read-only script, its tests and docs.
The advisor tool was rate-limited when called, so no second read of the transcript stood in for the reviewer. Recorded as a
Process-deviation row on the board.
