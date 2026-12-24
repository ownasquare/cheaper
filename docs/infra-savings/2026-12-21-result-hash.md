# Result hash (`result_hash`)

Written 2026-12-21, rechecked 2026-12-24 against the concat-set spec (`2026-12-21-concat-set-spec.md`, section 5), the
survey's collision rules (`2026-12-21-concat-set-survey.md`) and the lane's acceptance list. Group "Tools" in
`layer_catalog.py`; module `cli/assets/gateway/app/result_hash.py`; shared readers `tool_layer_core.py`.

## What it does and why

BODY REWRITE, default off, shadow first (`CHEAPER_LAYER_RESULT_HASH`). An agent re-reads the same file or re-runs the
same command, and the client re-sends every copy on every later call. A tool result of 100+ estimated tokens whose text
is byte-identical to an EARLIER result in the same request becomes
`[Cheaper: identical to the result of tool call <id> above (<n> characters); content unchanged.]`. The first stays in full.

## Spec section 5 and section 8, line by line

| Requirement | Status | Proof |
|---|---|---|
| A stable hash of each tool result (5.2) | Met: blake2b digest of the text, and of id plus text for the kept decision | `test_tool_layers.py` two-turn byte-for-byte test |
| Identical result replaced by a reference; a unique one sent in full (5.3) | Met | `test_tool_layers.py` replace and left-intact tests |
| A **hash** reference the local assembler expands before the call (5.2) | N/A: the gateway is the assembler, so expanding it sends the full text and saves no billed token, and the model cannot follow a hash it cannot read. The reference names the earlier tool call, which is on the wire | survey section 2 row 5 and section 4 |
| Session-scoped cache (5.2) | Narrower by design: a reference only ever points inside the same request. Kept across requests in process memory: digests, tool names, ids and counts, never text. The ledger is not split by session id (the survey reports ledger rows carry none); the reproduction guard is what stops a cross-conversation reference | `test_the_store_keeps_no_result_text`, `..._referenced_result_is_gone` |
| Only results longer than 100 tokens (5.3) | Built as 100 or more, one token different from the spec's word "longer"; the lane's acceptance list names the 99 versus 100 edge. 346 characters (99) is left, 347 (100) is replaced | `test_the_floor_is_100_estimated_tokens_99_is_left_and_100_is_replaced` |
| All cache hits logged with tokens saved (5.3) | Met: a `layer_events` estimate under `result_hash`, booked only after a successful call | `test_apply_more_books_...` (two tests) |
| Kill switch (section 8) | `CHEAPER_LAYER_RESULT_HASH`, `CHEAPER_LAYERS_DISABLE=1`, header `x-cheaper-layers-off`; default off | `test_both_request_level_kill_switches_turn_the_layer_off` |
| At most 200 ms added at p95 (section 8) | Met for this layer alone (below) | measurement; `test_past_the_scan_cap_...` |
| Savings never blended into routing savings (sections 7, 8) | Met: the row's layer is `result_hash`; nothing else is recorded | `test_apply_more_books_the_saving_under_result_hash_...` |
| No routing, fingerprint or effort-code edit; local only | Met: no such file changed; no network or disk write | diff of this change is one test file and this doc |

## Guardrails as built

Follows `nonllm_compress.py`. DECIDED ONCE, only in the last user message, reproduced byte for byte on every later
request; reproduced only while the earlier result it names is still in the request with the same digest, else sent in
full and counted `unstable`. A MISS (the model re-issuing the identical call in the next turn) above 10 percent, with 20
references (a placeholder sample), stops new references for that tool. Stands down on a thinking-checked model,
`context_management`, non-Anthropic and over 3,000,000 result characters. Never rewritten: an error result, non-plain
content, `cache_control`, an unknown tool, a user text block. A fault is a counted skip, never an error on the request.

## What else it affects

- `more_layers.apply_more` runs it from its catalog row, after `resize` (so it sees trimmed history) and before the
  cache layers and `nonllm_compress`. It books new blocks at weight 1.0 and re-sent ones at 0.1 (assumed cached).
- Later layers and the referenced result: a two-turn probe through `apply_more` (one filler turn, five result shapes, two
  tool names, every later catalog layer plus `nonllm_compress`, `prune`, `resize` and `budget`, one at a time) changed
  the referenced result under `dup_line` only, which collapses repeated lines and states the count, so nothing is lost.
  **Unverified** for layers that did not fire on those fixtures, for long histories and for several layers together.
- The Features tab and `GET/PUT /api/v1/features` pick the toggle up from the catalog row. `result_fingerprint` points
  at the same bytes and only advises.

## Latency

`pre_forward` with the mode `on`, 60 calls each on the owner's Mac, 2026-12-24 (a one-off script, not a test):

| Request | Result characters | p50 | p95 | max |
|---|---|---|---|---|
| 40 results of about 4k | 128,000 | 0.4 ms | 0.4 ms | 0.5 ms |
| 300 results of about 8k | 1,920,000 | 4.7 ms | 7.3 ms | 7.8 ms |
| 990 results of about 3k | 2,376,000 | 10.7 ms | 23.0 ms | 34.8 ms |

This is one layer alone, not p95 of a whole request with many layers on.

## Limits and honest numbers

Tokens are chars / 3.5 (no tokenizer in the gateway) and the saving is a gross estimate. No saving on real traffic is
measured. Expect it to be small today: on a thinking-checked model the layer stands down unless thinking is disabled,
and a new duplicate that carries `cache_control` is never decided (whether the clients in use put their cache breakpoint
on the newest tool result is **unverified**).

## Tests

`cli/assets/gateway/tests/test_result_hash.py` (floor edge, one substituted character, reference target, kill switches,
provider and size stand-downs, local-only memory, attribution) and `test_tool_layers.py` (replace, left intact,
shadow/off, byte-for-byte reproduction, re-ask disable).

Run 2026-12-24 on FMP (Python 3.9.6, a stdlib runner that calls each test function, at commit `2afcc1e7` (as renumbered by the
2026-12-24 history rewrite) plus a one-line correction to the store test): `test_result_hash` 9 passed, 0 failed; `test_tool_layers` 30 passed, 0 failed. Three
mutations (the floor `>=` to `>`, hashing only the first 100 characters, booking under another layer name) each failed
exactly the matching named test.

**Not obtained: the pytest proof of record.** The local pytest run never started (this Mac stayed at memory pressure 2,
heavy-run exit 75) and the remote machines have no pytest. `test_layer_kit`, `test_layers_endpoint`, `test_features`
and `test_features_api` were not run; this change edits no source or shared module.
