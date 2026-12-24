# Layer 5, identical-request collapsing (`request_collapse`): step zero

Date: 2026-12-20, finished 2026-12-24 (the first session ended before the measurement ran).
Branch: `wt/request-collapse`, first cut from `origin/dev` `671fc74`. Spec: the owner's
"Six More Token-Saving Layers", section 5 (phase two, spec section 7).

Labels: **VERIFIED** = read in this repo or in the provider's docs, with the address named.
**FALSE** = the same reading contradicts the spec. **UNVERIFIED** = not established. **observed**,
**inferred** and **unmeasured** keep their usual meaning.

## 1. Bottom line

| Question | Answer |
|---|---|
| Does this lane build a module? | **No.** `request_collapse` already exists on `origin/dev` as a library plus shadow recorder, landed by the ten tool-traffic layers (`01aa3a03`): `cli/assets/gateway/app/request_collapse.py`, its doc `2026-12-21-request-collapse.md`, a catalog row (`layer_catalog.py:157`). A second module under the same name would be a twin. I read it to avoid that and did not review or test it. |
| Would `on` save anything today? | **Zero, however often requests overlap.** Sharing one response between two callers is safe only when both accept the same sample. On current models sampling is fixed (section 3), so the usual marker, `temperature: 0`, cannot be sent. The one marker left is an explicit opt-in header, and none exists: the library on `dev` defines only opt-OUT headers (`x-cheaper-latency-sensitive`, `x-cheaper-no-collapse`), so as written it would join by default. The earlier rule to hold ("collapse only when `temperature` is 0 or the caller opts in") stands; do not relax it to recover a saving. |
| How often do identical requests overlap? | Section 4. At the time this section was written the real-store run had not executed, so no overlap figure is claimed here. |
| What does a wiring owner need to know? | Section 5: the key, the tee, the registry bound, and the ledger limits. |

**Where the work sits.** Step zero (this doc), the overlap analyzer `scripts/request_overlap.py`
with its 13 known-answer tests, and the mutation record are this lane's deliverables. The
`_forward` seam, if it is ever wanted, is decide-path-owner ground (board rule 1) and is not built.

## 2. Premise verdicts

| # | Spec premise (section 5) | Verdict | Evidence (what was read) |
|---|---|---|---|
| P1 | 5.1: parallel agents "frequently" issue the exact same request concurrently | **UNVERIFIED until section 4; bounded from above by step one** | Step one measured exact-duplicate candidates at 0.45% of calls within a session (a ceiling, not chance-corrected) and about 0.08% across sessions after a chance control (`2026-12-21-step-one-traffic-measurement.md`, section 3.3). Calls that overlap in time are a subset of those. |
| P2 | 5.1: each request is billed separately | **VERIFIED** | One upstream call yields one `usage` object; `app.py` `_forward` (about line 1382) books one `_record(u)` per call, keyed on the provider's `request-id` (`app.py:1147`). |
| P3 | 5.2: a module can detect in-flight requests with identical normalized fingerprints | **VERIFIED, with a narrower key than "body"** | The gateway is ONE uvicorn process (`cli/src/gateway.js:491-494` and the Dockerfile `CMD`, `cli/assets/gateway/Dockerfile`: neither passes `--workers`), so an in-process registry sees every request. The key must be the credential digest (`app.py:520` `_credential_fingerprint`: authorization, x-api-key, api-key, openai-organization, openai-project) plus URL plus `anthropic-version` and `anthropic-beta` plus the FINAL upstream body bytes (`new_raw`, `app.py:1087`, after `decide` rewrote `model`) plus the `stream` flag. A key on the client body would collapse two requests the router sends to different models, or two callers who differ only in credential. |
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

## 4. Measurement: do identical requests overlap in time?

**Method (observed: the script).** `scripts/request_overlap.py` folds the real event store through
`store.fold` and the step-one loader. For each call it looks for an earlier call with the same
(session, served model, prompt size of at least 1,000 tokens) and counts it when the two `ts`
values are within W seconds, for W = 0.5, 2, 10, 60 and 300. The "global" scope counts only
pairs from different sessions. The control shifts the earlier size by 7, 13, 29 or 61 tokens.

**What `ts` is.** For a streamed turn the adapter keeps the transcript line with the most output
tokens (`cli/src/peek/adapters.js`, the `byId` note and keep-max rule, lines 207-212 and 296-306),
normally the last line written. So `ts` is about when the response finished, not when it started.
Two requests sent together end seconds apart when their outputs differ in length, so the 0.5 s
row is not a ceiling and can undercount real concurrent starts. The 60 s and 300 s rows bound
"alive at the same moment"; they also count calls that merely ran one after the other, so they
only overstate. An earlier draft of the analyzer called `ts` the first block's time and cited
`store.py` `min(ts)`. That was wrong: the `min` is an ignored hint to `elect_owner`, and the `ts`
field merges by source rank (`store.py:762`).

**What the store cannot say:** request bodies, durations, headers, any `temperature`, any opt-in.
Equal size is necessary for equal content and never sufficient, so every count is from above.

**Result: pending.** When this section landed the real-store pass had not run (the first attempt
was stopped when its session ended). It runs, with the 13 tests and the mutation checks, as one
heavy-run job at the landed commit, and its figures replace this paragraph in a docs-only
follow-up. Until then the overlap rate is **unverified**.

**Decision rule, written before the result.** If the 300 s row's raw candidate rate in session
scope is under 0.1% of calls and under 0.1% of spend, the verdict is N/A for any build, and
section 5 stays as the contract for whoever wires the library that is already on `dev`.

## 5. Constraints for wiring the library that is already on `dev`

1. **Key.** Credential digest (the inputs `app.py:520` already hashes), URL, `anthropic-version`,
   `anthropic-beta`, the FINAL upstream bytes (`new_raw`, `app.py:1087`, after `decide` rewrote
   `model` and the layers edited the body) and the `stream` flag. The library on `dev`
   fingerprints the body alone (`request_collapse.py`, `fingerprint`): with no credential in the
   key, a wiring would hand one caller another caller's answer.
2. **Eligibility.** Opt-in by an explicit header only. The library's opt-out default is the unsafe
   direction on current models (section 3).
3. **Tee, not parking.** A follower replays the leader's bytes from byte 0, then follows live (P4).
   Prior art: `coalesce.py` on the local, unmerged `wt/gw-safeguards` (read 2026-12-20; not re-checked).
4. **Leader failure.** A follower must not inherit a transient 429 or 529 or a cancelled leader: it
   falls back to its own call. A leader client disconnecting must not close the upstream stream the
   followers read, which `body_iter`'s `finally: await upstream.aclose()` does today.
5. **Registry.** Bounded in size AND in time, released on completion, error, cancel and client
   disconnect. `on_complete` never fires when the Meta fallback replaces the call (`_forward`,
   the `fallback` branches) or when `_client.send` raises, so release callbacks alone leak entries.
6. **Ledger.** A follower must not reach `METRICS.record` (`app.py:1109`): that books spend that
   was never billed. `record_layer_event` values tokens at one rate and keeps one row per
   `(request_id, layer)`, so one whole avoided call is `calls_avoided=1` plus an estimate that
   names its `est_basis` (the leader's observed usage), never an exact dollar figure (P8).
7. **Message ids (inferred, not tested).** Both callers receive the leader's `msg_` id, and the
   event store keys a call on it, so two transcripts would fold into one call.

## 6. What was and was not verified

- **Read and confirmed:** every file and line named above; the provider's sampling rules
  (section 3); the process model (no `--workers` in `gateway.js` or the Dockerfile); the sibling
  library's key and eligibility rules (`request_collapse.py`).
- **Not verified:** the overlap rate (section 4, pending); what Claude Code sends for sampling or
  `anthropic-version`; the leader-path cost of a tee (nothing is built, so no `lk.timed` figure);
  that the unmerged `wt/gw-safeguards` branch still exists as read; the message-id fold in item 7.
- **Not reviewed:** the sibling's module and its tests. This lane read them only to avoid a twin.
