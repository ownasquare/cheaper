# Adaptive structured-output forcing (layer 1 of the third-wave six)

Date: 2026-12-21. Branch `claude/layer-structured-output-0b0ebf`, started by `local_aab056c2`. Module
`cli/assets/gateway/app/structured_output.py`, tests `cli/assets/gateway/tests/test_structured_output.py`,
kill switch `structured_output` (`CHEAPER_LAYER_STRUCTURED_OUTPUT`).

Labels: **observed** = read in this repo or in the provider docs (platform.claude.com, read 2026-12-21),
with the place named. **inferred** = follows from observed facts, no control run. **unverified** = not
checked. Nothing here made a model call.

## 0. Status

**Landed on `origin/dev`:** the library `e33a3a40` and its registration `e1a89e3e`. Off by default.
**Update 2026-12-24: it has a caller.** After it landed, the all-layers thread adopted it into the generic
stage of `more_layers.apply_more` (`layer_catalog.ADOPTED_DIRECT`), so with `CHEAPER_LAYER_STRUCTURED_OUTPUT=on`
and the header the stage changes a request. Observed by running `apply_more` on an extracted copy of
`origin/dev` `fd874ac5` (an id from before the 2026-12-24 history rewrite): header plus `on` gave `stop_sequences == ['<END_JSON>']` and the counters `apply` and
`observe`; no header gave `skip:no_opt_in` and an unchanged body; header plus `shadow` changed nothing. This
layer's own commits edit no `app.py`, `router.py`, `fingerprints_*`, `store.py`, `metrics.py`, `tagline.js` or
`dashboard.html`. What the generic stage does NOT do is feed the response probe, so the 15 % fallback has no
outcomes; that part is still a patch for the decide-path owner (section 6).

| Piece | State |
|---|---|
| `structured_output.py` (plan, apply, ledger, validator, probe, measurement) | built |
| `test_structured_output.py` | 70 tests, all pass (section 5) |
| Mutation check | 36 of 36 caught (section 5) |
| `LAYERS` registration (`layer_kit.py`) | its own commit: the name plus an unwired `Feature` row, the shape `model_switch` and `loop_unroll` landed (section 2, item 11) |
| Seam patch and cover note | `docs/infra-savings/2026-12-21-structured-output-seam-for-the-decide-path-owner.md` and `.patch`: **stale**, it no longer applies since the adoption (`git apply --check` fails at `39ea5e5e` (an id from before the 2026-12-24 history rewrite) in five files); only the response-probe plumbing is still needed (section 6) |
| Learned selection from outcomes | **phase two**: the rule is built and tested on synthetic outcomes, and nothing feeds it until the `_forward` hunk lands |

## 1. Bottom line

The spec could not be built as written. Eleven premises fail (section 2). What ships:

| Spec | What failed (observed) | What ships |
|---|---|---|
| "Known to be consumed programmatically" | A proxy never sees the consumer | An explicit opt-in header, `x-cheaper-structured` (`json`, `xml`, `code`, `force-*`, `off`). A request that only asks for JSON in its text is counted, never changed |
| Task classes (extraction, classification, code, tool args) | `task_class.py` has none of them | A small own `kind` vocabulary for the ledger; `task_class` is used only for the open-ended and critical refusals |
| Learned per-class preference from historical success | No outcome signal reaches a layer | A fixed rule (opt-in plus refusals) and a failure window with the 15 % fallback, fed by synthetic outcomes in tests and by nothing in production until the `_forward` hunk lands |
| Stop sequence "right after the closing delimiter" | `}` fires on the first nested brace | A unique marker the model is asked to write after the closing delimiter; the marker is the stop sequence |
| Tool-argument generation | A forced `tool_choice` already omits the preamble | Nothing: `tools` stands the layer down |
| Before and after output tokens | The free-text answer is never produced | A control group (every Nth eligible request in `on`, all of `shadow`) and a population comparison |

## 2. Premises that fail (all observed)

1. **`task_class.py` has no programmatic class.** Its classes are `summarize`, `explain`, `review`,
   `code_fix`, `code_gen` and `default` (`task_class.py:28-36`); nothing there says who consumes the answer.
2. **The consumer is not knowable at the gateway.** `messages()` reads a body and headers (`app.py:1024-1135`);
   `_fwd_headers` forwards a fixed set and drops every `x-cheaper-*` (`app.py:503-510`). The only direct evidence
   is a consumer that says so, so the trigger is a header, read from `request.headers` the way `apply_more`
   already reads its kill header (`more_layers.py:21-24`, `app.py:1084-1086`).
3. **A schema or a forced `tool_choice` is a stand-down, not a trigger.** The provider already did the job:
   "A forced response starts with the `tool_use` block. Claude writes no explanation first, even if you ask for
   one" (define-tools page), and with `output_config.format` "the text block holds only the JSON" (thinking
   configuration page). Forced tool use is a 400 on Opus 5.5, Sonnet 5.5, Fable 5.1 and 5.2, Mythos 5.1 and 5.2
   (define-tools page), so this layer must never add a `tool_choice`.
4. **No outcome signal reaches a layer.** The `usage` handed to `on_complete` carries `status`, `request_id`,
   `usage_source`, `message_id`, `applied_edits` and the token counts (`app.py:1418-1481`). The SSE sniffer reads
   `message_delta.usage` and never `delta.stop_reason` (`app.py:1323-1330`). `apply_more` forwards five usage keys
   (`more_layers.py:60`, `:154`) and calls `output_budget.post_usage` with no `stop_reason` although it takes one
   (`output_budget.py:236`). `learning_store.py` records routing re-asks, not format validity. So "learned from
   historical success" has nothing to learn from today.
5. **A closing delimiter cannot be a stop sequence.** `}` or `]` fires on the first nested close. The model is
   asked to write `<END_JSON>` (or `<END_XML>`, `<END_CODE>`) after the closing delimiter and that marker is the
   stop sequence. The reference says only that on a match `stop_reason` is `"stop_sequence"` and `stop_sequence`
   holds the matched string (api/messages/create). Whether the returned text still ends with the marker is
   **unverified**, so the validator accepts both. Whether the marker's tokens are billed output is **unverified**.
6. **Dollars cannot be written the way the surveys suggest.** The layers-c survey says "No dollar column was
   seen"; `layer_events` has `dollars_avoided` (`metrics.py:583`), filled by `record_layer_event` from
   `cost_of_model(model, **kw)` with `kw = {"cache_read": ...}` or `{"in_tok": ...}` only (`metrics.py:787`). Avoided
   OUTPUT tokens would be valued at an input rate. There is also no per-request counterfactual. So events carry no
   `tokens_avoided`, and the estimate is computed at read time from a population difference with the caller's own
   output price (`est_savings`). That class has since landed on `dev` (`f5cb1460`: `token_class="out_tok"` valued at the output rate); this layer still writes no row, because there is no per-request counterfactual.
7. **Thinking.** A request with no `thinking` field is adaptive on every 5.x model in the docs' table, so
   `layer_kit.has_thinking` (`layer_kit.py:227`) is False for a request that will think. The docs also say
   `stop_sequences` are "matched only outside thinking". So thinking is a measurement problem (`output_tokens`
   includes it), not a correctness one. The layer still stands down on an explicit `thinking` field, as asked, and
   records the field it saw in every event.
8. **Prefill is not an option.** Claude 4.6 and later models reject a final assistant message (thinking
   configuration page, "Other request fields"), so `{` cannot be prefilled. A trailing assistant turn stands the
   layer down.
9. **Only Anthropic's field name was verified.** `chat_completions()` has no layer seam, and `apply_more` returns
   early for any other family (`more_layers.py:108`). The table `STOP_FIELDS` lists the others (`stop`,
   `stopSequences`) as recalled and `verified=False`; the layer refuses them.
10. **Top-level `cache_control` exists** ("Opt in with `cache_control`, at the top level or on blocks", prompt
    caching page): automatic caching puts its breakpoint on the last block, which would sit after the appended
    text and miss on the next turn. It stands the layer down.
11. **`LAYERS` is pinned by tests, and a patched run found a third.** Appending a name used to turn
    `test_layer_kit.py` (exact six-name tuple) and `test_features.py` (a `Feature` row for every layer) red. Other
    lanes had already generalised both by the time this one landed, and their pattern is the one used here: the name
    and an unwired `Feature` row land together (`wired=False`). The seam patch flips the row to `wired=True`, and the
    scratch run of the first patch failed once, in `test_features_api.py`, which pins the exact set of editable
    features; the patch now adds the name to that set and to `LIVE` in `test_features.py`.

## 3. What it does

On a tool-free Anthropic Messages request carrying `x-cheaper-structured: json | xml | code` it changes two
things and nothing else: it appends one instruction paragraph to the LAST user turn
(`layer_kit.append_to_last_user`, so `system`, `tools` and every earlier message stay the same objects and the
cached prefix is untouched), and it sets `stop_sequences` to one marker. `max_tokens` is never touched.

```
x-cheaper-structured: json | xml | code           the consumer parses this form (declare)
x-cheaper-structured: force-json | force-xml | force-code
                                                  also overrides the refusals, the fallback and the holdout
x-cheaper-structured: off                         skip this request
```

The header is a contract. The caller asked for a form; the reply's `stop_reason` becomes `stop_sequence`, and
the text may still end with the marker (unverified, premise 5). A client SDK that insists on `end_turn` should
not send it.

**Eligibility, in the order the plan checks it** (each is the `skip:<reason>` on the event):
`provider` / `family_unverified`, `shape`, `override_off`, `has_tools`, `tool_result_turn`, `no_user_turn`,
`assistant_prefill`, `thinking`, `client_stop_sequences`, `already_structured` (`output_config.format` or
`output_format`), `automatic_cache_control`; then the text is read once: `no_opt_in` (no header and the words do
not ask for a form), `critical_class` (`code_fix`, `code_gen`), `open_ended` (`explain`, `review`, `summarize`,
or brainstorm-style words), `no_opt_in_text_declared` (the words ask for a form and there is no header: counted,
never acted on, which is the measure of this layer's ceiling), `already_applied`, `fallback_free_text`,
`holdout`, `no_usable_content`. A `force-*` header skips `critical_class`, `open_ended`, `fallback_free_text`
and `holdout`, and nothing skips a hard stand-down.

**Instruction text** (one paragraph per form, `instruction_text`): reply with only the value, no text before
or after, no restatement, no code fence for JSON; write the marker directly after the closing delimiter, then
stop.

**Kinds** (`classify_kind`, a keyword report over a bounded slice): `extract`, `classify`, `code_extract`,
`structured_other`. They key the ledger and the measurement; they never decide eligibility.

**The 15 % fallback** (`Ledger`): the last 50 outcomes per (family, kind); a cell is refused when it has at
least 20 outcomes and its failure rate is MORE than 15 % (exactly 15 % stays on); a refused cell lets every 20th
request through as a probe so it can recover as old failures leave the window. Counts only, in memory,
`save`/`load` to a 0600 JSON file if a caller wants persistence. "Failure" is **format conformance**
(`check_output`): the form parses, nothing but the marker follows it, nothing precedes it, no code fence for
JSON, every required field is present. A response cut by `max_tokens`, a refusal or a window overflow is
neutral. Conformance is not task success: the consumer is not observable.

**Measurement** (`post_usage`, `compare_groups`, `est_savings`): every call in a measured group writes one
`observe` event holding only the provider-reported `output_tokens` (unknown stays `None`) and its group:
`forced` (the body changed) or `control` (eligible but unchanged: every Nth in `on`, all of `shadow`).
`compare_groups` reports the mean per kind for each group and withholds a difference until both groups have 30
calls; `est_savings` turns the difference into an ESTIMATE with its basis and returns dollars only when given the
served model's output price. No per-request saving is claimed anywhere.

**Latency** (spec section 8): the plan reads the last user turn once and runs a handful of anchored patterns
over at most 6,000 characters. `test_p95_overhead_on_a_very_large_request...` runs 25 requests with 2,001
messages and a 1.5 MB last turn and requires p95 under `lk.LATENCY_BUDGET_MS` (200 ms) by wall clock and by the
event's own `overhead_ms`; measured numbers are in section 5.

## 4. Overlaps and boundaries

| Layer | Boundary |
|---|---|
| `budget` (shipped) | Disjoint by class: budget hints `summarize`, `explain`, `review`; this layer refuses them unless forced. Both append to the last user turn, so the order matters (section 6) |
| `short_answer` (batch C layer 5) | A brevity layer for human readers; this one only removes the frame around a form the consumer parses and requires the header. If `short_answer` ever covers a machine-readable form, say so on the board rather than build a copy |
| `constrain` (batch B layer 2, `constrained_decode.py`) | Both want `stop_sequences`. This layer stands down on a client `stop_sequences`; the later one to land must do the same for this layer's marker |
| `template_select`, `partial_eval`, `branch_prune` | Different bytes (system or earlier turns); this layer touches only the last user turn |
| `hoist`, `delta`, `cache_prefix` | They digest the client's original turns first; the seam puts this stage after them, so the appended text sits after any breakpoint |
| `learning_store` (shipped seam) | It reads `body`, not `up_body` (`app.py:1090-1094`), so the appended instruction is never counted as the human turn |
| trim (`context_management`) | Independent; the seam passes `up_body` through both |
| `cascade`, `decompose` | Not body stages; no interaction |
| `ShadowSentinel` (`layers.py`) | Observer on the stream; a `stop_sequence` ending is a clean end for it, not a premature one (inferred, not tested) |

## 5. What was measured

Selected by blast radius, run through `heavy-run --local` (Python 3.11, an empty `HOME` so the machine's real
`~/.cheaper/features.json` cannot reach the tests, explicit paths, no pipe). The tree that lands, run on
2026-12-21 at `origin/dev` plus this layer's registration:

- **Pure tree: 322 passed, 0 failed**, 1.52 s (one Starlette deprecation warning). The files: `test_structured_output.py`
  (70 tests), the four that enumerate `LAYERS` or the feature registry (`test_layer_kit`, `test_features`,
  `test_features_api`, `test_layers_endpoint`), the three that drive `apply_more` (`test_more_layers`,
  `test_more_layers_order`, `test_more_layers_seam`), `test_tool_subset_wiring`, and the two modules whose classes
  this layer avoids (`test_output_budget`, `test_task_class`).
- **Mutation check: 36 of 36 caught**, control 70 passed, restored 70 passed. Each mutant breaks one guard in a
  scratch copy (the anchor asserted to occur once, the new text asserted present) and `pytest -x` on the file must
  go red: the header requirement; each hard stand-down (tools, tool_result turn, thinking, client `stop_sequences`,
  `output_format`, automatic `cache_control`, assistant prefill, non-Anthropic provider); the critical and
  open-ended refusals and `force-*` overriding them; the fallback, its `>` threshold, the sample minimum, the probe
  slot and the window; the stop sequence and the appended instruction; shadow applying; the holdout and its
  off-by-one; the validator (trailing prose, required fields, the marker, neutral stops, unsafe XML); a control call
  feeding the ledger; a bool counted as tokens; the savings sign; small groups compared; `max_tokens` written;
  unusable content reported as ok; the ledger file mode; the already-applied marker. This is a check of the tests,
  not of the layer's value. The driver is kept in the shared notes folder (`structured-output/`), not in the repo.
- **Latency, measured directly** (200 calls each, this Mac, load 10 to 20, outside pytest): a one-message request
  p50 0.016 ms, p95 0.019 ms; the 2,001-message request with a 1.5 MB last turn p50 2.6 ms, p95 2.8 ms, max 3.2 ms;
  with the kill switch off, 0.0007 ms. All far below the 200 ms budget; the cost is the copy of the last turn.
- **Adoption check on the current tip** (a one-off run of `apply_more` on an extracted copy of `origin/dev` `fd874ac5`,
  empty `HOME`, not pytest): header plus `on` changed the request, no header left it alone, header plus `shadow` changed
  nothing, and no `layer_events` row was written. Three generic-stage pytests were added afterwards (`f746d114`).
- **Post-landing pytest** at `origin/dev` `4add8472` (heavy-run local, empty `HOME`, 19 test files that reach the
  layer): 2014 passed, 0 failed, 1 warning. A first run stopped at collection because the proof checkout lacked
  `scripts/`; it was added and the run repeated.
- **The original seam patch** (against the base of 2026-12-21, now stale), applied to a scratch copy and run over 18 test
  files by blast radius: first run 297 passed, 1 failed (the editable-feature set pinned in `test_features_api.py`); the
  fixed patch, 299 passed, 0 failed, 5.1 s; seven mutants of its hunks, 7 of 7 caught (the probe never fed an SSE event
  or a buffered body, never attached, never handed to `_forward`; the stage result dropped; the outcome never read; the
  group counters dropped).
- **Not run:** the 30 other test files that import `layer_kit`, `features` or `more_layers` (they name only their
  own layer; read for `test_loop_unroll`, `test_array_trunc`, `test_model_switch` and `test_template_select_apply`,
  inferred by grep for the rest), the rest of the gateway suite, CI, Windows, the JS suite.

The "field present, prose absent" test (`test_a_required_field_is_present_and_extraneous_prose_is_absent`)
runs on SCRIPTED response text. It proves the validator and the ledger's input, not what a model does when
asked; no model was called by this work.

## 6. The seam (a patch, not applied)

**Superseded in part (2026-12-24).** Item 1 below (the `more_layers` stage and the counter branch) is now done by the
generic stage, which already calls `pre_forward` and `post_usage`, and counters can ride on the sink's generic
`detail["sums"]`. What remains is items 2 and 3 (the probe on `_forward` and the sniffer), a module change (the
probe lives on the ctx and `post_usage` reads it), a one-line exposure of that probe in `_apply_more`, and the
`Feature` row flag (item 4: the row still says `wired=False` although the generic stage runs the layer). The `.patch`
file is the original, kept for reference; it does not apply at `39ea5e5e`. Regenerating the reduced patch against the
current tip is the one open item of this lane.

Board hard rule 1 gives `messages()` and `_forward` to `local_10d3b300`, so the wiring is a patch plus a cover
note: `docs/infra-savings/2026-12-21-structured-output-seam-for-the-decide-path-owner.md` and
`2026-12-21-structured-output-seam.patch`. Four places (six files, none in `decide`):

1. `more_layers.apply_more`: one stage, placed after `budget` and before `prefetch`; a counter branch in
   `_Sink.record` (per-group count and sum of provider-reported output tokens, as `budget` has); the
   completion callback reads the probe's outcome and feeds the ledger.
2. `app.py` `messages()`: `probe=getattr(_more_done, "probe", None)` on the `_forward` call.
3. `app.py` `_forward` and `_SseUsageSniffer`: an optional `probe` that is fed every SSE event or the
   buffered body, and nothing else (`None` by default, so a request without the layer pays one `is not None`).
4. `features.py`: the existing row flips to `wired=True`, and the two test constants that name wired and editable
   features (`LIVE` in `test_features.py`, the editable set in `test_features_api.py`) gain the name.

Stage order, fixed for every batch by the layers-c survey: `hoist`, `delta`, `budget`, **`structured_output`**,
then observers. It is after the cache layers so a breakpoint never lands on the appended text.

### Why the fallback still never triggers (2026-12-24)

The 15 % fallback needs the reply's text and `stop_reason`. The generic stage's completion callback receives only
status, request id and token counts, so no file of this layer can see an outcome. Only `_forward` and
`_SseUsageSniffer` in `app.py` see the reply, and board hard rule 1 gives that path to its owner
(`local_10d3b300`, recorded on the board as not relaunched). This lane did not edit `app.py`, and did not read the
text through another layer's stream watcher. Effect: with the switch on and the header, a cell that keeps failing
keeps being forced; the layer is off by default and the header is per request, so a caller can stop sending it.
The `Feature` row now says this (`wired=True` with its own proof line), tested by
`test_the_feature_row_says_it_runs_and_that_the_fallback_is_not_fed`. This supersedes item 4 above; items 2 and 3
remain.

## 7. Not verified

- Any real model response: whether a model writes the marker, where, and whether it obeys "only the JSON".
- Whether the returned text keeps the marker, and whether the marker's tokens are billed (premise 5).
- The share of real traffic that sends the header, or asks for a form in its text (the layer counts the second as
  `skip:no_opt_in_text_declared`; the number does not exist until shadow has run).
- The size of the saving: it needs both groups at 30 calls per kind, and output tokens include thinking.
- That a consumer which parses the form is unharmed by `stop_reason: "stop_sequence"` (inferred, not tested).
- The OpenAI-compatible `stop` field and Google's `stopSequences`, for any vendor (premise 9).
- CI, Windows, and the Features tab with the new row in a browser.

## 8. Phase two

- **Learned selection.** Promoting a kind from shadow to on by its measured conformance needs the outcome feed
  (the `_forward` hunk) and real traffic. The fallback rule is built; the promotion rule is not.
- **Persistence.** `Ledger.save` and `load` exist and are tested; nothing calls them. Choosing the file
  (`~/.cheaper/`, 0600) and loading it at start is a gateway decision.
- **Other vendors.** `chat_completions()` needs a layer seam first; then each vendor's stop field must be read
  from its own docs.
- **Dollars.** `record_layer_event` now values `token_class="out_tok"` at the output rate (`f5cb1460`, another lane). This layer writes no row: there is no per-request counterfactual, so a row would be an estimate from `est_savings`; the owner decides whether to book one.
- **Auto trigger.** Acting on `skip:no_opt_in_text_declared` (a request that asks for JSON in its words) is the
  obvious next step and is deliberately not taken: it needs the measured share and the owner's word.
- **Tagline and dashboard categories** for tokens and dollars avoided, shown separately from routing savings.

## 9. Decisions for the owner

1. **Header opt-in only.** Is it acceptable that nothing is forced unless the caller says so? The alternative
   (act on the text signal) is phase two and starts with a shadow measurement.
2. **What `force-*` overrides.** It overrides the open-ended and critical refusals, the learned fallback and the
   holdout, never a hard stand-down. The spec said "a flag overrides" and "never force open-ended tasks"; this is
   the reading that satisfies both. Say if `force-*` should not override the critical classes.
3. **The contract change.** A forced request returns `stop_reason: "stop_sequence"`, and the text may end with
   the marker. Confirm that is acceptable for a caller that sends the header.
4. **The control group.** In `on`, one eligible request in ten is left unchanged so the saving can be measured.
   That gives up about a tenth of the saving; set `holdout_every=0` to drop the control and the measurement.
5. ~~An output-rate class in `metrics.record_layer_event`~~ landed as `f5cb1460`; whether this layer books an estimate row with it is open (section 8).
6. **Apply the reduced seam** (the probe on `_forward`; `local_10d3b300`, board rule 1) once it is regenerated against the current tip.

## 10. Task-support lock-step

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | sections 1 and 2 |
| backlog-groomer | done | sections 8 and 9 |
| sprint-planner | done | section 3, section 6 (stage order) |
| dev-implementer | done | the module, its tests, the registration commit |
| reviewer | partial | one advisor read of the transcript before the build; **not an independent review** |
| qa-runner | done, scoped | section 5 |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | nothing is deployed or user-visible; the layer is off by default and needs the header besides the switch |
| auditor | partial | section 7 lists what was not verified; no separate audit pass |
| sprint-reporter | this table | |

Not run: the account and community teams and the two AI plan sub-agents (requirements, teams). That is a
skipped phase, not a completed one.
