# Layer 5, identical-request collapsing (`request_collapse`): step zero

Date: 2026-12-20. Branch: `wt/request-collapse`, from `origin/dev` `671fc74`. Spec: the owner's
"Six More Token-Saving Layers", section 5 (phase two, spec section 7).

Labels: **VERIFIED** = read in this repo or in the provider's docs, with the address named.
**FALSE** = the same reading contradicts the spec. **UNVERIFIED** = not established. **observed**,
**inferred** and **unmeasured** keep their usual meaning.

@@BOTTOM_LINE@@

## 2. Premise verdicts

| # | Spec premise (section 5) | Verdict | Evidence (what was read) |
|---|---|---|---|
| P1 | 5.1: parallel agents "frequently" issue the exact same request concurrently | @@P1@@ | section 4 |
| P2 | 5.1: each request is billed separately | **VERIFIED** | One upstream call yields one `usage` object; `app.py` `_forward` (about line 1382) books one `_record(u)` per call, keyed on the provider's `request-id` (`app.py:1147`). |
| P3 | 5.2: a module can detect in-flight requests with identical normalized fingerprints | **VERIFIED, with a narrower key than "body"** | The gateway is ONE uvicorn process (`cli/src/gateway.js:491-494`: no `--workers`), so an in-process registry sees every request. The key must be the credential digest (`app.py:520` `_credential_fingerprint`: authorization, x-api-key, api-key, openai-organization, openai-project) plus URL plus `anthropic-version` and `anthropic-beta` plus the FINAL upstream body bytes (`new_raw`, `app.py:1087`, after `decide` rewrote `model`) plus the `stream` flag. A key on the client body would collapse two requests the router sends to different models, or two callers who differ only in credential. |
| P4 | 5.2: a duplicate "is parked and served the result of the first once it completes" | **FALSE for a stream; VERIFIED for a buffered call** | Parking a streaming duplicate until the first finishes adds the whole generation time before it sees a byte: it breaks the 200 ms budget (`layer_kit.py:50`). The design that survives is a tee: the duplicate replays the leader's bytes from byte 0 and then follows live. That design exists, unmerged, in `coalesce.py` on the local branch `wt/gw-safeguards` (single-flight, replay from byte 0, last-listener cancel). A buffered duplicate is served no later than its own call would have been, since the leader started first. |
| P5 | 5.2: the 500 ms window exists "to avoid adding latency" | **FALSE as a reason; the window stays as a policy knob** | With a replaying tee a late joiner adds no latency, however late. The window only bounds how much buffered output a joiner replays and how stale a shared answer can be. |
| P6 | 5.3: collapsing is disabled for non-idempotent requests | **UNVERIFIED as stated; the usual test is unusable** | The Messages API has no idempotency marker. The natural proxy, `temperature` explicitly 0, cannot be sent to a current model (section 3). |
| P7 | 5.3: the feature never delays the first request | **UNVERIFIED** | Nothing is built. The leader's bytes would pass through a shared buffer; its cost needs `lk.timed` on a real build. |
| P8 | 5.3: every collapse is logged | **VERIFIED, with a valuation limit** | `layer_events` has `calls_avoided` (`metrics.py:578-585`), but `record_layer_event` (`metrics.py:744`) values `tokens_avoided` at ONE rate (`token_class`), so a whole avoided call (fresh input, cache reads, cache writes and output, each at its own rate) cannot be expressed in one row. The unique index on `(request_id, layer)` (`metrics.py:589`) also allows one row per request per layer. |
| P9 | Lead: "a duplicate must be served by live fan-out of the same SSE stream" | **VERIFIED** | Same finding as P4. Shared bytes mean shared message ids and one `usage`; the follower must NOT reach `METRICS.record` (`app.py:1109`), which would book spend that was never billed. |

## 3. What the provider's docs say about sampling (the premise behind "idempotent")

Read on 2026-12-20 from the Claude platform docs: the "Thinking configuration" page (section
"Sampling parameters"), "API versions", "Migrating to API version 2026-10-21", and the model
overview pages for Sonnet 5.5, Haiku 5.5 and Fable 5.2 plus the Opus 5.5 migration guide.

- **At API version 2026-10-21** `temperature`, `top_p` and `top_k` are removed on every model; a
  request that sends any of them gets a 400.
- **At 2023-06-01, on Claude 4.7 and later and on Mythos Preview,** `temperature` accepts 1 only
  (`top_p` 0.99 only, `top_k` none). The Sonnet 5, Sonnet 5.5, Haiku 5.5, Fable 5.2 and Opus 5.5
  pages tell the caller to omit all three, and say that setting one returns a 400.
- **Only Opus 4.6, Sonnet 4.6, Opus 4.5 and Haiku 4.5** accept `temperature` from 0 to 1, and only
  without thinking; with thinking they accept 1 only.

So an explicit `temperature: 0` can reach four older models, without thinking, on the older API
version, and nothing else. Every other call is sampled at a setting the caller cannot change: two
identical bodies are two independent draws, and sending the same body twice is how a caller asks
for best-of-n. The earlier design assumption that "the API default temperature is nonzero, so only
`temperature: 0` is idempotent" holds for the four old models and is moot for the rest.

Checked, not assumed: the saved Messages API reference page for the current version has no match for
`temperature` (0), against 8 for `max_tokens` and 52 for `thinking` on the same page (positive
controls). **Not read:** the default `temperature` on the four old models (the pages I read state
the accepted range, not the default), and which `anthropic-version` and which sampling fields Claude
Code actually sends (the event store keeps neither). The unmerged response cache on
`wt/gw-safeguards` (`cache.py`, `sampling_is_deterministic`) rests on the same `temperature: 0`
test; whoever ports it should read this section first.
