# `arg_elide`, layer 5 of the dict-norm set (phase two): step zero, boundary and a shadow library

Written 2026-12-21 on `origin/dev` `62af9e4`. Spec: `2026-12-21-dict-norm-set-spec.md` section 5. Survey:
`2026-12-21-dict-norm-set-survey.md` (premise check `arg_elide`). **observed** = read or run in this session, with
the file and line; **relayed** = a sibling doc or the board says it and I did not re-measure; **inferred** = reasoned,
not checked; **unverified** = said plainly rather than guessed.

## 1. Result

1. **Not possible as specified, and the dispatcher's inferred reading holds on all four points.** The gateway sees no
   tool call being formed, so there is no call to "omit" an argument from. What it can edit is the tool definition,
   `tools[].input_schema.properties`, which is the first block of the cached prefix. Editing it invalidates the whole
   cache (provider page, section 3), and "the full argument list remains available for retry" has no wire path.
2. **One correction to the survey.** It says `arg_elide` overlaps `elide` on `tools`. It does not: `elide` is
   tool-CALL elision, reads `tool_use` blocks from history and never reads `tools` (section 4). The only sibling that
   edits `tools` is `toolsubset`, and it drops whole tools.
3. **The cheap usage tracker the survey hoped for exists and needs no store.** The client re-sends its `tool_use`
   blocks every turn, so which optional arguments were used is readable from the request's own history, and the set
   the PREVIOUS request would have proposed is recomputed from the same history. The library has no cross-turn state.
4. **The economics are negative for any change of the set during a session.** A saving of `D` tokens per call is a
   cache read at 0.1x; one change of the proposed set rewrites the cached prefix `C` at (w - 0.1)x. Repaying one
   change takes `11.5 x C / D` calls at the 5-minute write rate (`19 x C / D` at 1 hour). To repay inside the median
   session (204 calls, relayed from the template-select board row) `D` must be 5.6% of `C`, and the four real tool
   definitions I could read hold 582 optional-parameter tokens (section 5).
5. **What is built:** `cli/assets/gateway/app/arg_elide.py`, a shadow-only library with no caller. It proposes which
   optional parameters it WOULD drop, prices that net of the break, and records a hypothetical row. It never changes
   a request. `LAYERS`, `features.py` and any `app.py` or `apply_more` hunk are not part of this PR except the
   registration commit described in section 8. Default off.
6. **Verdict: the layer stays off.** The two forms that could ever win are named in section 7 with what each needs.

## 2. What I read

| Read | Where | What it shows (observed unless marked) |
|---|---|---|
| The seam | `app.py:1075-1087` | `layers.apply_request`, then `more_layers.apply_more`, each `(body, headers, on_complete)`; `new_raw = json.dumps(up_body)` at `:1087`. |
| `tools` in `app.py` | `grep -w tools app.py` | **No line.** The handlers never read or write `tools` (positive control: `session` matched at `:1034`). |
| Stage shape | `more_layers.py:103` | `apply_more(body, headers, *, req_headers, session, model, record_event, family, env)`; four stages today (hoist, delta, budget, prefetch). |
| Kit | `layer_kit.py:43,98,223,227,238` | `LAYERS` (6 names before this PR), `layer_mode` (`off` for an unregistered name), `has_tools`, `has_thinking`, `content_text`. The numbers include this PR's registration commit, which adds 8 lines; on `origin/dev` they are 43, 90, 215, 219, 230. |
| Cache model | `cache_prefix.py:155-170` | `analyze` reads `tools` as the leading "head" segments of the prefix. |
| Ledger | `metrics.py:744,822,853` | `record_layer_event`; `layer_summary` sums `tokens_avoided` AND `tokens_spent` for every layer name; `layer_shadow_summary`: "A shadow row stores `tokens_avoided = 0`". |
| Provider | platform.claude.com, 2026-12-21 | "Tool use with prompt caching" (what invalidates your cache) and "Mid-conversation system messages and tool changes" (section 3). |
| Siblings | worktrees, read only | `elide` (`optimistic-dijkstra-62c7af`, `5c7fb01`), `toolsubset` (`layer-toolsubset-b06cee`, `2522c1a`, `ef277ac`), `pre_inject` (`layer-pre-inject-dd5eaf`, `b051fb4`), `tool-result-reuse` (`8ce66b1`). When I first read them none was on `origin/dev` and none had a PR (positive control `layer_kit`: 25 files). **`toolsubset` landed as `tool_subset.py` while this PR was open** and is wired as a shadow stage in `apply_more` (`more_layers.py:116-173`); I read its header and the merge, not its tests. The others had still not landed. |
| Real definitions | this session's own tool list | Bash, Read, Edit, Write at schema level: the only real `input_schema` data I may use. No transcript was read. |

Not read: the code of PR #35 (`field_prune`, title only) and of any sibling beyond the files named above.

## 3. Premise checks

| Spec or survey text | What the code and the provider pages show | What I do |
|---|---|---|
| "Arguments whose recent usage rate is zero are omitted from the next call." | No call is visible: the model writes it, the harness runs it, and the response stream is passed through raw (`app.py:1430`, `aiter_raw`). The one editable object is the definition in `tools`, which `app.py` never touches. | Propose a changed DEFINITION in shadow only; nothing is edited. |
| "Tracks, per tool and per session, which optional arguments have been referenced in the model's subsequent output." | The gateway never reads the model's output text (`on_complete(usage)` carries counts). But the next request carries the model's calls: each earlier `tool_use` with its full `input`, re-sent by the client. Usage per tool is therefore a pure function of one body. | Read usage from the request's own history. No session store, no disk. The ledger holds no session id (0 of 94 rows, relayed), so a store keyed by session could not work anyway. |
| "The full argument list remains available for retry." | Nothing is retried: a parameter the model was never shown is simply never emitted, and the harness validates against its own schema, so there is no failure to retry. The real hazard is silent capability loss. | Count it: `regret` is the number of proposed parameters the same history later used. Reported, never hidden. |
| Dispatcher: "the harness validates tool inputs against its own schema." | **Refuted as a hazard.** A dropped optional property is never emitted, so nothing is rejected. (Whether a harness rejects an input that names a property its model was never offered is unverified; this layer never causes one.) | The risks are the cache and the 400, not validation. |
| A change of `tools` is cache-neutral. | Provider, "Tool use with prompt caching": "Modifying tool definitions | Entire cache (tools, system, messages)". "Mid-conversation system messages": "Editing the `tools` array invalidates the prompt cache for the entire conversation, because `tools` comes first in the cached prefix." | A change of the proposed set is priced as `(w - 0.1) x cache_read`; a steady turn claims `0.1 x D`. |
| A tools edit mid-conversation is safe on every model. | Same page: on models with preserved thinking, modifying a tool definition "can get a 400 error" when thinking blocks are sent back. | A request with thinking requested or present in history, or `context_management`, is counted `blocked` and never recorded. |
| The provider's cache-safe route would shrink a definition. | `inline-tools-2026-09-15` (beta): a `tool_addition` by value replaces a definition "from that position onward", but "The `tools` array and every earlier message stay exactly as sent". The full original stays in the prefix and the replacement is appended, so tokens go UP. | Not a saving route. Recorded in section 7. |
| `LAYERS` takes one more name. | It breaks `test_layer_kit.py:30-31`, `test_features.py:50,53,58` and `test_layers_endpoint.py:61` (board, template-select row). | Registration is its own last commit, where the pinned tests are relaxed. Until then the tests register the name for themselves. |

## 4. Boundary, by the part of the request each layer edits

| Part of the request | Edited by | `arg_elide` |
|---|---|---|
| `tools[]` whole entries | `toolsubset` (`tool_subset.py`, on `origin/dev`, a shadow stage of `apply_more`: top-k tools, sticky registry keyed by session and tools digest) | Does not drop a tool. Decides per PROPERTY of the tools that stay. If both are ever wired, `toolsubset` runs first and the two must price ONE break between them (they rewrite the same block). |
| `tools[].input_schema.properties` | **Nobody else.** | This layer. |
| Assistant `tool_use` calls | `elide` (`elision.py`, unmerged: predicts a repeated (tool, input-hash) call) | Reads the same blocks, edits none. It reads `input` KEYS only and never keeps a value. |
| `tool_result` content | `tool-result-reuse`, `incremental-tools`, `field_prune` (setnorm section 5, PR #35), `tool_compress` (constprop section 4), `schema_delta` (dead-branch section 6) | Never read, never edited. |
| Last user turn | `pre_inject` (its mirror image: a note after the result), `budget` | Never edited. |

No two of these edit the same bytes except `toolsubset` and this layer, which both rewrite the one `tools` array.
That is the only coordination point.

## 5. The cost model and the measured ceiling

**Model (arithmetic, not a measurement).** Let `D` be the tokens of the definitions the layer drops, `C` the cached
prefix behind the `tools` block that one change rewrites, `w` the write rate (1.25 for 5 minutes, 2.0 for 1 hour) and
0.1 the read rate (`cache_prefix.py`: "read 0.1x, 5-minute write 1.25x, 1-hour write 2x"). A call saves `0.1 x D`; a
change of the dropped set costs `(w - 0.1) x C`. So one change is repaid after

`calls_to_repay = ceil((w - 0.1) x C / (0.1 x D))`, which is `11.5 x C / D` at 1.25 and `19 x C / D` at 2.0.

`arg_elide.calls_to_repay` is that function; the table below is its output (rows `D`, columns `C`, observed by running
it). Every later change of the set (a parameter used for the first time, a second tool crossing the evidence floor)
costs the same again.

| `D` tokens | `C` 30,000 | `C` 100,000 | `C` 339,466 (mean prompt) |
|---|---|---|---|
| 200 | 1,725 / 2,850 | 5,750 / 9,500 | 19,520 / 32,250 |
| 500 | 690 / 1,140 | 2,300 / 3,800 | 7,808 / 12,900 |
| 1,000 | 345 / 570 | 1,150 / 1,900 | 3,904 / 6,450 |
| 2,000 | 173 / 285 | 575 / 950 | 1,952 / 3,225 |
| 4,000 | 87 / 143 | 288 / 475 | 976 / 1,613 |

Cells are calls at `w` 1.25 / 2.0. The median session is 204 calls (relayed, board row of `template_select`). A change
repays inside it only when `D >= 0.0564 x C`: 1,691 tokens at `C` 30,000, 5,637 at 100,000, 19,141 at 339,466.

**What I measured (schema level, one client, four tools).** The tool list of this session is the only real
`input_schema` data I may use (no transcript was read). Bash, Read, Edit and Write, copied into
`tests/test_arg_elide.py` as `SESSION_TOOLS`, give `n_candidates` 9 optional parameters worth **582 estimated tokens**
(4 characters each) out of 806 for those four `input_schema` objects (observed: `analyze(session_body(9))`). Per
parameter: Bash `description` 251, `dangerouslyDisableSandbox` 38, `timeout` 28, `run_in_background` 27; Read
`allow_large` 82, `offset` 44, `limit` 43, `pages` 40; Edit `replace_all` 29. Two limits on that figure: the real
`tools` block also carries each tool's own description (several times the schema) and many more tools, none of which
I could copy; and the 72% optional share is one tool's long `description` parameter, not a rate.

**The ceiling, as a share of input spend (derived).** Step-one section 3.2 (relayed): cache reads are 98.19% of input
tokens and 76.33% of input spend, mean prompt 339,466 tokens per call. That puts one mean call at about 43,669
fresh-token equivalents of input spend, so 1% of input spend is 437 equivalents, or 4,367 read tokens removed per call.
Dropping `D` read tokens saves `0.1 x D / 43,669` of a mean call's input spend, gross of any break:

| `D` | 200 | 500 | 1,000 | 2,000 | 4,000 |
|---|---|---|---|---|---|
| Gross share of input spend | 0.05% | 0.11% | 0.23% | 0.46% | 0.92% |

Even if EVERY optional parameter of a 4,000-token optional budget were never used and the set never moved after call
one, the gross ceiling at the mean prompt is under 1%. **Inferred, unmeasured:** that a real harness holds
1,000 to 4,000 optional-parameter tokens (the fixture's 582 is for four of its tools, schema only). The shadow
counters (`input_tokens_sum`, `cand_tokens_est_sum`, `elidable_tokens_est_sum`) measure it on real traffic.

## 6. What the library does

`analyze(body)` is the whole decision, a pure function of one body (no store, no clock). `propose(body, plan)` returns
the `tools` array the layer would send (untouched tools are the caller's own objects; `body` is never modified).
`estimate(est_tokens, changed, usage)` prices one call from provider-reported usage. `shadow(...)` has the shape of
`more_layers.apply_more`, returns the caller's own `body` and `headers` in every case, and records one row per
analysed call whose plan is non-empty and not blocked. `make_detail`, `record_kwargs`, `summarise_details` and
`calls_to_repay` are the pure helpers.

**The spec's guards, made operational.**
- Never a required parameter: only top-level properties absent from `required`.
- "Arguments the user has explicitly requested" (**inferred reading**): the parameter's name appears as a word, case
  insensitively, in a user `text` block, or its tool is the `tool_choice` tool. A `tool_result` is never read.
- Evidence: the tool was called at least `min_calls` times (default 8, `CHEAPER_ARG_ELIDE_MIN_CALLS`, clamped 2 to 200)
  with dict inputs and no call used the parameter. A call whose input is not an object removes the tool's evidence.
- Left alone, counted by reason: strict tools, server tools (`type` other than `custom`), tools with a schema
  combinator or a `$ref` into `properties`, duplicate tool names, any request that defers tools (`defer_loading`, a
  `tool_search` tool), an oversized history (bounded work, never a guess), and a non-Anthropic family.
- A live elision would stand down on thinking (requested, or a thinking block in history) and on `context_management`.
  Shadow still counts those requests (`blocked.*`) so the share of traffic a live layer could even touch is measured.

**Recording.** A shadow row stores `tokens_avoided = 0` and `tokens_spent = 0`, with the hypothetical gross, break and
net in `detail` (the `terminate_shadow` precedent). The brief says a net loss goes in `tokens_spent`; that is the rule
for a row that claims a real effect, and `Metrics.layer_summary` (`metrics.py:837-850`) sums `tokens_spent` for every
layer name, so a hypothetical loss written there would read as real spend. `record_kwargs(live=True)` is the live
shape (loss in `tokens_spent`, basis `net_cache_estimate`) and is pinned by a test; nothing calls it. The real ledger
is exercised in a test: one row, both columns 0, `detail` intact below the 2,000-character cut.

**Privacy and bounds.** No prompt text, tool name or parameter name is stored: `detail` holds counts, sizes and 32-bit
hashes, at most six `[tokens, tool hash, parameter hash]` entries (a test asserts no name leaks and the size stays
under 1,800 characters with 30 tools of 40 parameters). Nothing goes to disk and there is no memo: the analysis is
recomputed per request. Work is bounded (512 tools, 256 properties a tool, 20,000 blocks, 4,000 messages, 2 MB of
user text); past a bound the request is skipped. Measured with `layer_kit.timed` on a 194 KB body (601 messages,
60 tools, 900 properties, 25 runs): **p95 5.0 ms**; a test asserts under `LATENCY_BUDGET_MS` (200).

**Kill switches** (all tested): `CHEAPER_LAYER_ARG_ELIDE` (default off), `CHEAPER_LAYERS_DISABLE=1`, header
`x-cheaper-layers-off` (`all` or the name). `on` is read as `shadow` and counted (`mode.on`).

**Counters** (`arg_elide.COUNTERS`): `requests`, `skip.*`, `blocked.*`, `tool_skip.*`, `plan.proposed|empty`,
`params_proposed`, `changed`, `regret_requests`, and, from calls with provider usage, `usage_calls`, `input_tokens_sum`,
`tools_tokens_est_sum`, `cand_tokens_est_sum`, `elidable_tokens_est_sum`, `gross_sum`, `break_sum`, `net_sum`,
`class.read|write5m|write1h|fresh`. Both sides of every ratio come from the same calls, so `elidable / input` is a
real share and `class.write*` is the share of calls whose cache was cold (a change on those costs nothing).

## 7. The only forms that could win, and what each needs (none built)

1. **A static rewrite, stable from the first call of a conversation.** If the dropped set is a function of the
   `tools` array and a shipped table only, it never changes inside a session: zero breaks, a saving of `0.1 x D` per
   call, and no thinking 400 (the prefix is the same from call one). It needs a usage rate per (tool, parameter)
   across sessions, which does not exist: the event store keeps no tool name (`emit.js:43` lists `FORBIDDEN_KEYS`; my
   grep of `emit.js` for a tool-name field did not match, the `elide` doc says the same). A bounded in-memory count of the NEW calls in each request's last assistant turn would build it
   without double counting history; I did not build it, because turning it into a table is a decision about
   capability the owner has not made. It also gives up the spec's "retry": a parameter dropped for everyone is
   unavailable to the one session that needs it.
2. **Changes only on a cold cache.** A change is free on a call that writes the prefix anyway. Recomputing from history
   would move the set again on the next warm call, so the chosen set must be remembered per conversation (an
   in-memory memo; the ledger has no session id, so the key is a conversation anchor). The `class.*` counters measure
   how often a free window exists. Not built.
3. **The provider's own routes do not reach a property.** `defer_loading` and tool search work on whole tools (the
   `toolsubset` question); `tool_addition` by value appends a replacement and adds tokens (section 3).

## 8. What ships, and how it was checked

| File | What |
|---|---|
| `cli/assets/gateway/app/arg_elide.py` | The shadow library (section 6). No caller; imports only `layer_kit` and `layers`. |
| `cli/assets/gateway/tests/test_arg_elide.py` | Known-answer tests, red without the change (count in the results below). |
| this doc | Step zero, boundary, model, results. |
| board row | This lane's row and a Process-deviation row. |
| last commit | The `LAYERS` name and one `Feature(...)` row (`wired=False`), with the pinned tests relaxed (section 3). |

**Results (observed).**
- `test_arg_elide.py`: 77 passed (the mutation driver's baseline and restored runs, heavy-run `argelide-mut3`).
- Mutation check: **24 of 24 mutants red**, each by the test named for it (appendix). The first corrected run was 23
  of 24: the survivor was an equivalent mutant (a guard on a product that is already zero), which I removed and
  replaced with a mutant that prices a cold call as a read.
- Registration radius (18 gateway test files that import `layer_kit`, `features` or `more_layers`, with
  `CHEAPER_FEATURES_FILE` pointed at a missing path): 18 failed, 857 passed. One failure was this PR's
  (`test_layer_kit.py:89` listed the layers left on exactly), fixed in `54250a9`; the other 17 are in
  `test_max_tokens_adapt.py`.
- Control (six of those files; the dev commit `1645d30` this branch last merged, against `907fa7f`; same flags, from
  `git archive` copies): 18 failed, 555 passed against 18 failed, 559 passed. The set comparison of the failing ids
  printed no difference: 0 introduced, 0 fixed (the log keeps the counts, not the names). The 4 extra passes are the
  new layer name's parametrized cases.
- Latency: p95 5.0 ms (25 runs, a 194 KB body).
- CI on PR #56 at `58dc9c9`, after dev fixed its watchdog test: Windows passes. On Linux the CLI step passes and
  the gateway pytest step runs the whole gateway suite, including this PR's 77 tests and the relaxed pins: 17 failed,
  4,211 passed, 2 xfailed. The 17 failing ids, all in `test_max_tokens_adapt.py`, are identical by name to the gateway
  failures of completed dev runs `50784695878` (`a2058e4`) and `50784598459` (`d291df3`): 0 only on this branch,
  0 only on dev. That is the baseline for the local radius result above. (At `907fa7f`, before dev's fix, both
  Linux and Windows failed only the JS test `no script spawns a LITERAL interpreter name`, as completed dev runs
  did, and the gateway step did not run.)

Nothing under `router.py`, `decide`, `fingerprints_*`, effort code, `app.py`, `_forward`, `tagline.js` or
`dashboard.html` is touched. The seam shape means wiring is one call after `apply_more` and one `_arg_done(u)` in
`_record` (`app.py:1084-1107`). That is the decide-path owner's ground (board hard rule 1), phase two wires nothing,
so no patch is attached.

## 9. Not verified

- Any real-traffic figure: the share of input tokens that is optional-parameter text, how often a proposed parameter
  is used later (`regret`), how often a change coincides with a cold cache. The shadow counters exist to measure
  them; no transcript was read and the event store keeps no tool name.
- The tool definitions of any client other than this session's, and anything about them beyond their `input_schema`
  (the fixture leaves out each tool's own description).
- That a model degrades when a parameter it would have used is missing, and whether a harness rejects an input that
  names a property its model was never offered. This layer never causes either.
- The preserved-thinking 400 on this traffic; the stand-down relies on the provider page only.
- "Explicitly requested" as a parameter name appearing in user text: a heuristic. A user who asks for the behaviour
  in other words ("run it in the background") is not seen.
- The 4-characters-per-token estimate, deliberately low, against real tokenization.
- The code of the sibling worktrees beyond the commits named in section 2 (they may have moved).

## 10. Decisions and follow-ups

1. **Owner: keep `arg_elide` off, and treat this PR as the instrument.** Nothing in section 5 supports a live path
   as specified. If real counters later show `elidable / input` above the 5.6% line, or a large share of
   `class.write*` calls, revisit section 7.
2. **Owner: is a static rewrite (section 7, form 1) worth a cross-session usage table?** It gives up the "retry"
   the spec promised and needs per-(tool, parameter) counts the store does not hold. In-memory counts of the new
   calls per request are the only way that respects the open question on prompts on disk. Not started.
3. **Dispatcher: correct the survey line** that says `arg_elide` overlaps `elide` on `tools`. It overlaps `toolsubset`
   only, and the two must price one break between them if both are ever wired (section 4).
4. **`toolsubset` owner:** this library's `analyze` needs only the request body, so the combined accounting can be
   one function over the final `tools` array when the time comes. `tool_subset.py` has landed and I did not import
   it: its accounting rests on a session registry, mine is recomputed from one body. Both charge
   `(w - 0.1) x cache_read` for a change. Its shadow stage keeps counters only (`more_layers.py:78-80`: "never a
   saving row") and mine writes a row with 0 in both token columns, so nothing double counts today. The question
   appears only if either gets a live mode.

**Lock-step phases.** Issue, backlog, plan, implement, QA (the test run and the mutation check) ran. The reviewer
phase was one advisor read of the transcript before the build, not a fresh reviewer context; `reviewer-qa`, UAT and
the auditor lanes did not run. Each is N/A, not done, and is recorded in the board's Process-deviation table.

## Appendix: the 24 mutants

Each row replaces one line of `arg_elide.py` on a copy of the gateway directory, runs `tests/test_arg_elide.py`, and
needs the named test to fail (all did; the unmutated copy passed 77 before and after).

| # | One-line break | Test that went red |
|---|---|---|
| 1 | drop the required-parameter guard | `test_a_required_parameter_is_never_proposed...` |
| 2 | drop the user-named guard | `test_a_parameter_the_user_named_is_kept` |
| 3 | drop the used-parameter guard | `test_an_unused_optional_is_proposed_and_a_used_one_is_kept` |
| 4 | evidence floor off by one | `test_the_evidence_floor_is_a_minimum_number_of_calls` |
| 5 | charge the break every turn | `test_a_steady_turn_records_a_small_gain_and_no_break` |
| 6 | price a read as fresh input | `test_estimate_known_answers_for_every_class_of_call` |
| 7 | a shadow row writes the live columns | `test_the_live_shape_puts_a_net_loss_in_spent...` |
| 8 | `off` mode still runs | `test_off_by_default_does_no_work...` |
| 9 | history thinking not seen | `test_a_request_a_live_edit_must_stand_down_on...` |
| 10 | `changed` always false | `test_changed_is_true_only_on_the_turn_the_proposed_set_moves` |
| 11 | a non-object input keeps the tool's evidence | `test_a_call_with_a_non_object_input...` |
| 12 | a dangling `#/properties/` ref allowed | `test_a_tool_the_layer_cannot_prove_safe...` |
| 13 | the `tool_choice` tool not skipped | `test_the_tool_choice_tool_is_left_alone` |
| 14 | the `top` list unbounded | `test_detail_stays_under_the_ledger_cut...` |
| 15 | names stored in the clear | `test_detail_stays_under_the_ledger_cut_and_holds_no_names` |
| 16 | a non-Anthropic family analysed | `test_a_family_other_than_anthropic_is_left_alone` |
| 17 | a failed status recorded | `test_unreported_usage_records_nothing_and_is_counted` |
| 18 | regret not counted | `test_a_late_use_restores_the_parameter...` |
| 19 | restores not counted | `test_a_late_use_restores_the_parameter...` |
| 20 | an unreported `cache_read` read as zero | `test_an_unreported_cache_read_is_unknown_never_zero` |
| 21 | a blocked request recorded | `test_a_request_a_live_edit_must_stand_down_on...` |
| 22 | duplicate tool names kept | `test_two_tools_with_one_name_are_both_left_alone` |
| 23 | `defer_loading` ignored | `test_a_request_the_layer_must_not_touch_is_skipped_whole` |
| 24 | a cold call priced as a read | `test_a_change_on_a_cold_cache_costs_nothing...` |

The driver is a throwaway script (copy, replace one line, run, restore); it is not committed.
