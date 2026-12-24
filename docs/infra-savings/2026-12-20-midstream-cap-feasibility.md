# Layer 1, adaptive mid-stream output capping: step zero (feasibility)

Date: 2026-12-20. Branch `wt/midstream-cap`, from `origin/dev` `0b1894e`. Spec: section 1 of the fourth-wave six
(`midstream_cap`). This is the spec's own step zero: every premise of section 1 marked **VERIFIED**, **FALSE** or
**UNVERIFIED**, with the file and line re-read today (line numbers are at `origin/dev` `0b1894e`).

**Verdict.** The mechanism the spec describes cannot work. What survives is an observe-only layer. It does not cut a
stream, it claims no saving, and the three things a cut would need are listed in section 3 as owner decisions.

## 1. The premises

| # | Premise (spec 1.1 to 1.3) | Verdict | What I read |
|---|---|---|---|
| P1 | "dynamically lowers the remaining max-tokens (or injects a stop sequence) so generation ends within a short grace window" | **FALSE** | `_forward` builds the upstream request once and sends it (`app.py` 1410-1411: `build_request(... content=raw)`, `send(req, stream=True)`). `max_tokens` and `stop_sequences` are request fields, so they are fixed when it leaves. The streaming page (platform.claude.com, `/build-with-claude/streaming`, fetched today) lists server-to-client events only; it has no client-to-server control. |
| P2 | "The original static budget remains the hard ceiling" | **VERIFIED, moot** | The layer never touches `max_tokens`. Any variant that lowers it at request time is the one the provider warns about: `max_tokens` "caps a single response, invisibly to the model ... The turns that needed the room are discarded and still billed" (cost page, line 512 of the fetched copy). |
| P3 | A module can watch the stream for completion signals | **VERIFIED** | `_SseUsageSniffer._line` (`app.py` 1339-1344) already sees every `text_delta`; `ShadowSentinel` (`layers.py` 362-445) judges two of the four named signals. |
| P4 | Signals: closing code fence, final JSON delimiter, repeated phrasing, explicit "answer complete" marker | **PARTLY** | The sentinel has the fence and a stable-tail test (trigram novelty, `layers.py` 344-359). It has no JSON-delimiter signal. The marker has no source: `grep` over `cli`, `docs` and `scripts` finds it only in a spec file, and nothing in this repo asks a model to write one (my grep did not match; harness behaviour is unverified). |
| P5 | "Two independent signals are required" | **VERIFIED, with a caveat** | The sentinel needs both (`layers.py` 392-398). They are not independent in the statistical sense: the tail is judged only after a fence closes. A long valid answer with a recap after its first code block, then new sections, would satisfy both and be cut. The existing code comment says the same of "a summary that follows a code block" (`layers.py` 296-297). |
| P6 | "Capping is skipped for task classes marked as long-form" | **FALSE as stated** | No class is marked long-form. `task_class.py` 35: `CLASSES = (summarize, explain, review, code_fix, code_gen)`, plus `default`. I define the marking myself (section 4) and it is a judgement, not a measurement. |
| P7 | A cut inside a response is safe | **FALSE for any request with `tools`** | The sniffer flags a `tool_use` block only when it arrives (`app.py` 1331-1338). A cut at the fire point would drop a `tool_use` that comes after it. So a cut is only possible for a request that carries no `tools`. Every agent call carries `tools` (inferred from the harness; not measured here). |
| P8 | Thinking is not in the way | **FALSE as built** | The sentinel accepts `thinking` blocks (`app.py` 1337) and its share uses `output_tokens`, which includes thinking (`metrics.py` `layer_shadow_summary` docstring). `layer_kit.has_thinking` (`layer_kit.py` 219) exists and is the request-side gate. |
| P9 | "All capping events are logged with tokens saved" | **UNVERIFIABLE as a saving** | After a cut the tail never exists, so "saved" is a population estimate at best. The sentinel's estimate is characters after the fire point over four (`layers.py` 443-444), with the ratio unverified for code. |
| P10 | Closing the upstream connection stops output billing | **UNVERIFIED** | See section 2. |
| P11 | A stream cut leaves the ledger intact | **FALSE** | Observed today: a sniffer fed `message_start` (`output_tokens: 1`), one text block and one delta, and then nothing, holds `{'input_tokens': 25, 'output_tokens': 1, 'cache_read': 4000}` with `saw_body: True`. `_forward` then sets `usage_source = "body"` (`app.py` 1441-1443) and `_record` stores `out_tokens=1` as a measurement (`app.py` 1118-1126). The same happens today on any client abort. Test: `test_midstream_cap_route.py::test_known_limit_a_stream_that_stops_before_message_delta_keeps_the_message_start_output_count`. |
| P12 | Adds under 200 ms at p95 | **VERIFIED for `plan_cap`** (p95 under 1 ms); ledger write not timed | Latency bench on the FMP host at `6f58d84e`, see the layer doc, "Speed". |

## 2. The one claim a saving depends on (P10)

Whether the provider stops billing output at a client disconnect is the whole saving. I did not find it stated.

- Searched (platform.claude.com docs search, 2026-12-20): "cancel streaming request billed tokens disconnect", "stop_sequences
  streaming interrupted partial response billing", "close the connection stream" (no results), "billed for tokens generated
  before stream cancelled OR aborted OR interrupted", "client disconnects before response complete output tokens charged",
  "usage interrupted stream billed message_delta never received".
- Read in full and grepped: the streaming page (its only recovery text is how to resume an interrupted stream); the pricing
  page ("Billing is based on actual monthly usage"; nothing on cancelled streams); the cost page, 996 lines, with a positive
  control (a line known to be there matched) and no match for cancel, disconnect, abort, interrupt or "stops billing".
- The earlier feasibility doc reached the same place: `2026-12-21-six-layer-feasibility.md` lines 137-138, "unverified (my
  doc search did not surface a statement)".

My searches did not match; that is a fact about those queries and pages, not proof that no statement exists. Settling it
needs an owner-run probe that spends money and a key, so it is an owner decision (section 3). `body_iter` already closes
the upstream on every client disconnect (`app.py` 1433-1440), so the same question is live today for every user abort.

## 3. What a real cut would need (not built; owner decisions)

1. **The billing probe.** Ten streaming calls cut at about 20 percent of a long answer and ten left to finish, same prompt,
   then compare the organisation's billed output for the two groups in the Console's usage view. No result, no saving claim.
2. **The ledger.** A cut stream must be stored with `usage_source = "estimate"` and no output count (P11), or it is priced as
   about one output token. That is an `app.py` edit on the decide-path owner's ground.
3. **The synthesized ending.** The client needs `content_block_stop`, a `message_delta` and `message_stop`. `end_turn` would be
   false, and a `max_tokens` stop may make a harness continue and pay for more. Which is acceptable is a product call.

I have not written a patch for any of the three. A cut the owner cannot yet price should not be one flag away from on.

## 4. What I build

`midstream_cap.py`, an **observe-only** layer behind the seam that already exists (`more_layers.apply_more`). It gates a
request on the facts a cut would need (stream, Anthropic, no `tools`, no `thinking`, no tool-result turn, a class that is
not long-form) and, when the existing `terminate_shadow` sentinel produced a result, records that result for the gated
population only. It writes `tokens_avoided = 0`, so no dollar figure includes it. `on` behaves exactly as `shadow`.

- **Long-form marking (P6).** Eligible classes are `summarize`, `code_fix` and `code_gen`. `explain`, `review` and `default`
  are treated as long-form or unknown and skipped, so an unknown class fails toward skip. This is my choice, recorded on each
  row with the class. Only eligible requests get a row.
- **Relation to `terminate_shadow`.** It reuses the sentinel's result and has no detector of its own. The difference is the
  population: `terminate_shadow` counts any text-only answer, including answers to requests that carry `tools`, which a cut
  could never touch, so its share overstates what is cappable. This layer's rows are the cappable subset.
- **No `app.py` hunk, so no decide-path patch.** The hook is in `more_layers.py`, which already receives the same `usage`
  dict that carries `shadow_terminate` (`app.py` 1103-1107 passes `u` to `_more_done`; `_forward` fills `shadow_terminate` at
  1448-1450 before `_fire()`).
- **It needs the sentinel on.** `CHEAPER_LAYER_TERMINATE_SHADOW` is read once at start, so the gateway must be restarted with
  it. Without it this layer records nothing and counts `skip:no_sentinel`.

**Measured: nothing yet.** `~/.cheaper/metrics.db` has no `layer_events` table (last written 2026-08-10, 94 `decisions` rows),
so there are no `terminate_shadow` rows and no share to quote. To produce them: start the gateway with
`CHEAPER_LAYER_TERMINATE_SHADOW=1` and `CHEAPER_LAYER_MIDSTREAM_CAP=shadow`, send real traffic, then read
`GET /api/v1/layers` (`counters.more`, keys `midstream_cap.*`) and `Metrics.layer_shadow_summary("midstream_cap")`.
