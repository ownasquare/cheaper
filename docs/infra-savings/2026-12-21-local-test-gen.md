# `local_test_gen`: answering a simple test request without a provider call

Layer 5 of the code-and-text set (spec `2026-12-21-code-text-set-spec.md` section 5, survey
`2026-12-21-code-text-set-survey.md` section 4 item 7). Phase two. Written 2026-12-21 against
`origin/dev` `541459a`. **observed** = read in the tree or in a primary source today; **inferred** =
not checked; **unverified** = nobody has measured it.

## 1. Verdict

1. **A safe response shape exists** (section 3), so the layer is buildable as a pure library: a
   whitelist matcher, a template generator and a refusal path that returns nothing on any doubt.
2. **An honest `tokens_avoided` baseline does not exist.** The model's answer never existed, so the
   layer records two things only: `calls_avoided = 1` (a count the gateway knows exactly) and a
   deliberately low token lower bound, with its basis named. Dollars are stored as unknown
   (section 4).
3. **It needs a handler hook that does not exist** and is decide-path-owner ground (board hard rule 1).
   The hook is delivered as a `git apply` patch plus a cover note, **not applied** (section 5).
4. **Expected return on the traffic this product measured is close to zero, and I could not measure
   it.** Claude Code, which is where the measured calls come from, always streams, always sends
   `tools`, a long `system` prompt and a growing history, so the eligibility gates exclude it by
   construction. The share of plain API traffic that matches is **unmeasured**: the event store holds
   no prompt text and no raw-transcript pass is authorised (survey section 4 rule 6). `shadow` is the
   instrument that measures it. Default off, `wired=False`.

## 2. What the spec assumes, and what the code says

| Spec statement | Check | Result |
|---|---|---|
| "detect requests for basic test generation" | Keyword intent detection is the failure `task_class.py` documents: it classes "write ... tests" as `code_gen`, correctness-critical, and every other layer leaves it alone. | Only an **anchored whole-turn grammar** is precise enough. Section 6. |
| "generate the tests locally and **inject** them" | Nothing in `messages()` accepts text from a layer except as a body edit. Injecting tests into the prompt still costs the call. | The only way to avoid the call is to **answer**: a reply, not a body stage (`more_layers.py` says the same of `cascade` and `decompose`). |
| "A fallback to the model exists" | The planner returns no answer on any doubt and the caller runs the unchanged path. | True, by construction and by test. |
| "all local generations are logged with tokens saved" | There is no counterfactual output. | Logged as `calls_avoided` plus a lower bound; dollars unknown. Section 4. |
| "Complex or open-ended requests still go to the model" | Whole-turn anchoring: an extra clause, a second call, a float or an unknown word does not match. | Test `test_unsupported_and_ambiguous_requests_fall_through`. |
| survey: "ONE pre-upstream hook shared with `short_answer`" | Read-only look at both `short_answer` worktrees (`layers-c-short-answer-a0b9b8`, `short-answer`): 0 commits ahead of `origin/dev`, no file named `*short*` under `app/` or `docs/infra-savings/` (2026-12-21). Its spec (`layers-c-spec.md` section 5) says "constrained locally or via provider stop sequences"; the layers-c survey makes it a **body stage** after `budget`. | **Not shared today.** `short_answer` as specified still calls the provider and needs no answer hook. If its owner later answers locally, the one hook below serves it too. |

## 3. Valid provider response shapes (observed)

Source: the Anthropic "Streaming messages" page, fetched through the Claude docs tool on 2026-12-21
(`/docs/en/build-with-claude/streaming`; its examples send API version `2026-10-21`). The field lists
below are what that page's examples carry; a field it does not show is not emitted.

**Not streamed** (`stream` absent or false): `200`, `application/json`,

```json
{"id": "msg_<24 hex>", "type": "message", "role": "assistant", "model": "<requested model>",
 "content": [{"type": "text", "text": "<answer>"}], "stop_reason": "end_turn", "stop_sequence": null,
 "usage": {"input_tokens": N, "output_tokens": M, "cache_creation_input_tokens": 0,
           "cache_read_input_tokens": 0}}
```

**Streamed** (`stream: true`): `200`, `text/event-stream`, the documented event order, each as
`event: <type>` and `data: <json>` with a blank line after it:

1. `message_start` (a `message` with `content: []`, `stop_reason: null`, `usage` with the input side);
2. `content_block_start` (index 0, a `text` block with `text: ""`), then one `ping`;
3. `content_block_delta` events with `{"type": "text_delta", "text": ...}`, the answer in a few chunks;
4. `content_block_stop`;
5. `message_delta` with `delta: {stop_reason: "end_turn", stop_sequence: null}` and a **cumulative**
   `usage.output_tokens` (the page warns that the counts are cumulative);
6. `message_stop`.

**A `tool_use` turn is never produced and never replaced.** The layer emits one `text` block and
`end_turn`; it cannot hand a tool call to a harness, so it never answers a request that could have
produced one. Any request with `tools` (even empty), `tool_choice`, or a `tool_result` in the last user
turn is refused. That is the whole of "does not break a `tool_use` turn", and the reason Claude Code
is out of scope.

**Anything else that changes what a valid answer is also refuses** (section 6 has the gate list):
`thinking`, `stop_sequences`, any top-level key the allow-list does not name, a `max_tokens` smaller
than the (deliberately high) size of the answer, a `system` prompt that is not a bare persona line, a
history longer than the one user turn. A model told to stop at a sequence, to think, or to answer in
JSON would not have produced this text.

**Not checked:** whether Claude Code or any SDK objects to a reply whose `model` is the requested id
but whose body no model produced (the page is silent), and what a client does with the estimated
`usage`. The reply echoes the requested model, carries `x-cheaper-answered-by: local_test_gen`, and
its usage is an estimate. Both are owner decisions (section 8).

## 4. Accounting for a call that never reached a provider

Read in `app.py`, `metrics.py`, `layer_kit.py` and `more_layers.py` (observed):

- `decisions` is the ledger of **routed provider calls**. `METRICS.record` takes a `usage_source` of
  `body`, `estimate` or unknown; `row_is_priceable` refuses `estimate` and any non-2xx. A `200` row with
  NULL tokens would be priced as an unknown-usage provider call, which it is not. The Kimi 410 branch
  (`app.py` near line 1537) is the precedent for a request that never reached a provider: counted,
  never priced, tokens NULL. A local answer is a success, so it should not wear that row at all.
  **The layer writes no `decisions` row.**
- `layer_events` is the layer ledger: `tokens_avoided`, `tokens_spent`, `calls_avoided`, `basis`,
  `detail`, and `dollars_avoided` derived at write time **only when a model is given**. No model means
  NULL, which `layer_summary` counts as `events_unpriced` ("unknown is stored as unknown").

What an `on` answer records:

| Field | Value | Why |
|---|---|---|
| `calls_avoided` | `1` | Exact: the call did not reach a provider. |
| `tokens_avoided` | `floor(request_chars / 4) + floor(answer_chars / 4)` | A **lower bound** of the counterfactual. The request side counts only the user text (under the gates no system prompt beyond a persona line, no tools and no history exist). The output side counts only the generated text and ignores the prose, fence or thinking a model would add. chars/4 undercounts code (about 3 chars per token), the safe direction for a claim. |
| `basis` | `lower_bound_chars_div_4` | The estimate names itself. |
| `token_class` | `in_tok` | The valuation class `record_layer_event` offers for a non-cache saving. Valuing output tokens at the input rate also undervalues them. |
| `model` | `None` | The hook runs before routing (section 5) so no model was chosen, and valuing at the requested model would invent a baseline. Dollars are **NULL (unknown)**. |
| `detail` | pattern id, estimated sizes, streamed yes or no | Counts and sizes only: **no prompt text, no answer text, no argument value.** |

**Net accounting.** The rule is "net of any cache write or miss the change causes". The gates admit
only a single user message with no tools and at most a one-line persona `system`, so no cacheable
prefix exists (the provider's minimum cacheable length is far above that) and the answer cannot cost a
later cache read. What the figure does **not** net is the cost of a wrong or unwanted answer (the user
asks again, or would have wanted what the model adds): that is unmeasured, so the lower bound is a
gross figure.

**The estimated `usage` on the wire.** A client needs integers there. They are `est_tokens` (3.5 chars
per token, the module's deliberately high estimator) for both sides, are sent only to the caller, and
are never stored as measurements: the ledger carries the lower bound instead, and no `decisions` row
is written, so nothing claims `usage_source=body`.

## 5. The one hook

`messages()` in `app.py` does this before it routes (observed): parse the body, the Meta check,
`_account_model_map` (a `GET /v1/models`, 2 s timeout, on a cold cache), the triage call when
`ROUTER_MODE=triage` (a provider call), then `decide`. The hook goes **before `_account_model_map`**,
right after the Meta block: the point of the layer is that no upstream call is made, and both of those
are upstream calls on some paths. The price is that no model is routed yet, hence `model=None` above.

The patch (`2026-12-21-local-test-gen-seam.patch`, cover note
`2026-12-21-local-test-gen-seam-for-the-decide-path-owner.md`) adds, in `messages()` only: one import
line; one call, `local_test_gen.answer(body, req_headers=request.headers, session=session,
record_event=METRICS.record_layer_event, counters=more_layers.COUNTERS)`, with an early
`return Response(...)` when it answers; and a new test file. `more_layers.COUNTERS` is the object
`/api/v1/layers` already serves as `counters.more`, so no route and no response shape changes. It does
not rebind `body`, touches no `decide`, `_forward`, `_record` or other handler, and leaves
`chat_completions` alone. With the layer `off` the call costs one environment read.

## 6. What matches, and what refuses

**Two patterns, each anchored to the whole last user turn** (one fixed grammar, nothing after it, at
most 400 characters, checked before any pattern runs so a large input cannot drive a pattern):

1. **`equality_assert`.** An intro such as "Write an assert that" or "Write a pytest test checking",
   exactly one call whose arguments are **Python literals** (ints, strings, `True`, `False`, `None`,
   and lists, tuples and dicts of them), then "equals", "returns" or "==", then one literal. Both sides
   are parsed with `ast` and rebuilt with `ast.unparse`, so prompt text reaches the output only through
   a whitelisted literal, and the generated text is compiled before it is returned. Output: a fenced
   Python block with one `assert`, a `def test_...` for "pytest", or a `unittest.TestCase` for
   "unittest". The expected value is the user's own; the layer reasons about nothing.
2. **`boundary_values`.** "Give me the boundary values for `f(n: int)` where `1 <= n <= 100`": a
   signature whose parameters are all `int` and one explicit inclusive range per parameter. Output is
   `lo-1, lo, lo+1, hi-1, hi, hi+1` (deduplicated) per parameter, out-of-range ones marked. It asks for
   values, not expected results, so it invents no outputs; "boundary test cases" does not match.

**Refusals (`None`, the model answers), each a counted reason:** `shape`, `too_long`, `no_match`,
`history`, `unknown_field`, `system`, `content_block`, `tool_result`, `max_tokens`, `generate`,
`error`. Refused inside the grammar: floats anywhere, names or expressions as arguments, more than one
call, `!=` or "not" or "raises", any language word outside the whitelist (JavaScript, Jest), a literal
over a size cap, and generated text that does not compile or does not re-parse to the same values.

## 7. Modes, switches, privacy, latency

- `layer_mode('local_test_gen')`: `off` (default; no analysis, no counters), `shadow` (runs the matcher
  and the gates and **only counts**: `examined`, `matched.<pattern>`, `would_answer`,
  `refused.<reason>`; the request is never changed), `on` (answers). `CHEAPER_LAYERS_DISABLE` and
  `x-cheaper-layers-off` apply as for every layer. Until the name is in `layer_kit.LAYERS` the mode is
  `off`; that registration is the last commit of this PR.
- Counts and sizes only. The tests put a sentinel string in a prompt and search every output for it.
- Never raises: a fault is caught, counted as `error`, and the answer is `None`.
- Latency: pure CPU on at most 400 characters; the test reports the p95 and asserts it under
  `layer_kit.LATENCY_BUDGET_MS` (200 ms).

## 8. Unverified, and decisions for the owner

- **Unverified.** The share of real requests that match and pass the gates (needs `shadow`); the saving
  per answer beyond the lower bound; whether a client accepts a locally built reply with the requested
  model id and an estimated `usage`; what a wrong or unwanted answer costs the user; the Windows run
  of the new tests; the seam patch against a gateway that moved after `541459a`.
- **Owner decisions, not made here:** (1) may a local reply carry the requested model id, or should
  its text say it was generated locally (a note costs tokens and changes the answer); (2) value the
  avoided call at the requested model (an overstatement if the router would have chosen a cheaper one)
  or keep dollars unknown; (3) the hook before or after `decide` (after gives a model to value at, and
  pays the pre-route upstream calls above); (4) whether `chat_completions` gets a reply shape.

## 9. Boundary with sibling layers

| Layer | Boundary |
|---|---|
| `short_answer` | Constrains the model's output and still calls the provider; this one answers. Section 2. |
| `structured_output`, `template_select`, `constrain` | Change what the model is asked or how its answer is shaped; none answers without a call. |
| `cascade`, `decompose` | Library precedent for replacing the upstream call; not wired, opt-in header, and they use a model. This layer uses none. |
| `request_collapse`, response-cache reuse | Reuse a model answer that already existed. This answer never existed. |
| `budget` | Adds a hint to a request that is still sent; its classes are `summarize`, `explain`, `review`. "Write tests" is `code_gen`, which `budget` leaves alone, so the two never act on one request. |

## 10. Results (2026-12-21, FMP host, Python 3.11.0, pytest 9.0.2, through heavy-run `--remote-only`)

| What | Result |
|---|---|
| Library `app/local_test_gen.py` | Pure; imports `layer_kit` and `layers` only. No `app.py`, `router.py`, tagline or dashboard edit. |
| `tests/test_local_test_gen.py` | **99 passed, 0 failed.** The generated assert, pytest and unittest text is executed, and shown to fail against a wrong function. The stream is fed to the gateway's own `_SseUsageSniffer`. 39 unsupported or ambiguous strings fall through. |
| Mutation check `scripts/local_test_gen_mutations.py` | **27 of 27 mutants killed** (control 99 passed). The first run killed 25: the `tool_result` gate and the persona format-word check survived because no test named their reason code; both are pinned now. |
| Latency | p95 **0.078 ms** over 200 calls on typical requests; every adversarial input (400 spaces, nested brackets, 370 quotes, a 3 MB prompt) refused in under 200 ms (`LATENCY_BUDGET_MS`). Measured on the FMP host, not this Mac. |
| Registration | `local_test_gen` on its own line in `layer_kit.LAYERS` and one `Feature` row (`wired=False`). The pinned tests already derive from `LAYERS`, so none needed an edit. Blast radius (31 files: those that mention `LAYERS`, `FEATURES` or `layer_mode`, and `test_max_tokens_adapt.py`, which a `LAYERS` grep misses): 2,611 passed, 17 failed. **The 17 are `test_max_tokens_adapt.py` ids, identical by name at a control** (a `git archive` of `origin/dev`, whose `layer_kit.py` has no `local_test_gen`): 17 failed, 418 passed in that file. |
| Seam patch (not applied) | `+162 -0`; 13 seam tests; 384 passed over the handler-area files with it applied; 7 of the 13 fail without the hook; 7 of 7 hook mutants killed. See the cover note. |

**Real traffic: not measured.** To measure it, set `CHEAPER_LAYER_LOCAL_TEST_GEN=shadow` once the hook is
applied and read `GET /api/v1/layers`, `counters.more`: `local_test_gen.examined`, `matched.<pattern>`,
`would_answer` and `refused.<reason>`. `matched` minus `would_answer` is the share a stricter gate cost
(for example `unknown_field` for every request that carries `tools`), and tells the owner whether
loosening one gate is worth a decision. Until then the saving is unknown and the layer stays off.

**Process deviations (also on the board):** the independent `reviewer`, `reviewer-qa` and UAT phases
were not run, and neither were the two plan sub-agents or the account team; each is N/A, not done.


