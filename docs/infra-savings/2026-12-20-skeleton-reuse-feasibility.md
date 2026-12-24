# Skeleton reuse (layer 3 of the six unique layers): feasibility, verdict N/A

Date: 2026-12-20 (revised after an independent review, see section 7). Branch `wt/skeleton-reuse`, landed on
`origin/dev` as `2a40e33`. Spec: section 3, "Prompt Skeleton Reuse", of the owner's six-layer brief (the brief is
not a file in this repository; its text is quoted in section 2). The repository's later digest entry for the same
layer is `docs/infra-savings/2026-12-21-owner-layer-specs-digest.md` line 86. Read before this file:
`cache_prefix.py`, `hoist.py`, `delta_context.py`, `more_layers.py`, `layer_kit.py`, the request handler in
`app.py` (`messages()`), the prompt-caching and Files API pages of the Claude docs, and the Gemini and OpenAI
caching pages (section 2). Line numbers below were checked at `origin/dev` `9159e26f`; the files move, so each
citation also names the function or statement.

## 1. Verdict

**No token layer is built from this lane. N/A by reference: premise false, evidence below.** The spec's token
saving rests on sending a stable block "by reference (or by hash)". No Anthropic Messages field does that for a
system, tools or conversation block, and where a reference does exist (the Files API) the doc says the content is
still priced as input tokens. The part that survives on Anthropic is where a `cache_control` breakpoint goes, and
`hoist.py` and `delta_context.py` already place it for a client that sends a session id and no breakpoint of its
own. What is left is client-side re-rendering, which is CPU and saves no token or dollar.

**What is open, and not closed by this verdict:** marking a stable head for clients the two layers cannot see,
that is a session-less client or a session-per-call one-shot job (section 3). That is a content-keyed head store,
owned by `hoist.py` or `prefix_fork.py`, not a new module. Its ceiling on the one population measured here is
small (section 5), and the population it is for is unmeasured.

What ships instead, all read-only or test-only:

1. This doc, with a verdict per premise.
2. `scripts/skeleton_measure.py` and its test: how many calls a breakpoint layer could add anything to.
3. `test_skeleton_reuse_gap.py`: one concrete shape that hoist and delta together leave unmarked, pinned with its
   cause. It is a **finding for the owner of delta**, not a change: delta and hoist are earlier layers and spec
   section 0 leaves their ownership unchanged.

At the landed commit this lane adds nothing to `LAYERS` (`layer_kit.py:43`) or to `features.py`: a toggle for a
layer that does nothing would be a control with no effect. It edits no file under `app/`, and no `decide`,
`router.py`, `fingerprints_*`, `app.py`, tagline or dashboard file.

**Later, by another session, not this lane:** commit `01aa3a03` (2026-12-21) added a separate, **shadow-only**
`app/skeleton_reuse.py` with its own doc `2026-12-21-skeleton-reuse.md` and a catalog row (`layer_catalog.py`
`skeleton_reuse`). It counts system blocks and tool definitions byte-identical to the same session's previous
request and sends nothing differently, so it agrees with this verdict: the wire has no reference form. Read its
token sums as a size of the opportunity, never as a saving. Its docstring points at
`2026-12-21-skeleton-reuse.md` as "the earlier lane's verdict"; the verdict is this file.

## 2. The premises of spec section 3, one verdict each

| # | Premise (spec section 3) | Verdict | Evidence (what I read) |
|---|---|---|---|
| 1 | Large static sections are re-sent on every call | **VERIFIED** | The Messages API is stateless: every request carries tools, system and history. Measured on the one provider-reported population: 99.97% of calls already read or write the provider cache (section 5), so the resend is real and is already mostly billed at cache rates. |
| 2 | They are re-serialized on every call | **VERIFIED, CPU only** | In `messages()`, `body = json.loads(raw)` (`app.py:1233`) and `new_raw = json.dumps(up_body).encode()` (`app.py:1309`; they were lines 1040 and 1087 at `2a40e33`) run on every request. The cost is in-process CPU. How many microseconds is **unverified**: the bench was dropped because the Mac was at load 30-60 and any number taken then is noise. It needs no number to settle the verdict: CPU time is not a token and not a dollar. |
| 3 | "Hash them and store the rendered bytes" | **FALSE as a lever** | The provider computes its own key: "Cache keys are generated using a cryptographic hash of the prompts up to the cache control point" (prompt-caching doc, FAQ "How does prompt caching handle privacy and data separation?"). A client cannot supply or reference that hash; the same page says an entry is written only at a marked block and is read by an exact prefix match. The gateway's own per-segment digests (`cache_prefix._digest`) exist only to find where a breakpoint belongs. |
| 4 | "Send the skeleton by reference (or by hash for providers that support it) and only the changed slots in full" | **FALSE on Anthropic; PARTLY TRUE on Gemini; NOT FOUND on OpenAI** | Anthropic: the Files API takes a `file_id` in a `document`, `image` or `container_upload` block only (Files API doc), never in `system`, `tools` or a text block, and states "File content used in Messages requests is priced as input tokens". Prompt caching has no reference field; it is an exact-prefix match marked by `cache_control`. Gemini: explicit caching stores content in a cache resource created by a separate call and refers to it with `cachedContent: cache.name` (Gemini caching page). Whether tools can live in that resource, whether a cached request may send its own system instruction or tools, the explicit-cache minimum and any storage charge are **not on the page I read**, and the page says explicit caches are unavailable on Gemini 4 (that line came from the fetch tool's summary, not the verbatim text: unverified). OpenAI: caching is automatic on an exact prefix ("Cache reuse requires the entire rendered prefix to match"); the verbatim part of the page has no parameter that refers to earlier content. The last third of each page came back as a summary, so "not found" is bounded by what was read. |
| 5 | "For providers without reference support it still avoids re-rendering the static blocks client-side" | **VERIFIED as CPU; no token or dollar effect** | See row 2. |
| 6 | Never alters semantic content; a full-render fallback exists | **Not applicable** | Nothing was built. Any future layer here must keep both. |

Gemini is the one provider where a by-reference mechanism may be worth a layer. It is **phase two** by the spec's
own rule (section 0: flag a layer that needs new infrastructure): it needs a create-cache call, a TTL and
cache-name store, an invalidation rule when the head changes, a Google-facing route that can carry the field
(none is wired for it: board row `local_54ffc0a2` says the Google route is `chat_completions` with
`OPENAI_COMPAT_FAMILY=google` and that nothing in it sends a cache reference), and a price check (the Gemini
page I read warns that Gemini 4 cache writes will cost 1.25x from 2027-01-12). It cannot be judged from this
repository's traffic, which has no Gemini rows.

## 3. What hoist, delta and cache_prefix already do (so what a skeleton layer would add)

- `cache_prefix.analyze` (`cache_prefix.py:155`) splits a request into segments (each tool, each system block,
  each message block), hashes each with its position, and drops `cache_control` from the digest so marking a block
  never changes what the next call compares against.
- `hoist.py:46` marks the last usable block of the head (tools, then system) from the second call of a session, only
  when the whole head repeats (`hoist.py:59`) and the client set no breakpoint (`hoist.py:61`).
- `delta_context.py:45` marks the end of the longest identical leading run, or the request's own last block when
  it only extends the previous one, unless more than half of the request changed (`delta_context.py:60`) or the
  client set a breakpoint (`delta_context.py:62`).
- Both stand down below the model's minimum cacheable length and after a gap over five minutes. A thinking block
  does not make them stand down (traced in review: both mark); it only forbids converting a `str` block into a
  one-block list (`cache_prefix.py:206`, `:425`). Both self-disable for the session after three marked calls with
  no read: the first marked call is not counted (`cache_prefix.py:360-362`, `applied >= 2` then `zero_streak >= 2`).
- **Both need a session id** (`cache_prefix.py:417`, `elif not session`: reason `no_session`), and `messages()`
  reads it from `x-session-id` only (`app.py:1227`). `app.py:904` states that Claude Code does not send that
  header, and `2026-12-21-layers-c-prefix-fork.md` section 4 says the same for Codex. So for those two clients
  hoist and delta record `no_session` and place nothing, whatever the body holds. (Those two clients also set
  their own breakpoints, which is why this costs little today; section 5.)

A "skeleton" is exactly that: a stable leading structural run, hashed, with the changing slots after it. The
breakpoint is the only thing a proxy can do with it, so for a client these layers can see, a new module would
repeat them. For a client they cannot see (no session id; or a new session id on every call, which reads
`first_call` every time) nothing is placed, and the one real addition would be a **content-keyed head store**:
remember head digests across sessions and mark the head when any recent call sent it. A hit turns a fresh head
(1.0x) into a read (0.1x), a gain of 0.9 x the head tokens; a miss pays the 5-minute write premium for nothing,
0.25 x the head tokens. `prefix_fork.py` already measures this, shadow-only and unwired, and its doc reports a
ceiling of 0.26% of spend across sessions and 0.59% across sibling sub-agents on one developer's Claude Code
traffic, recommending it stay off. Which side of break-even other clients fall on is **unverified**: none of their
traffic is in any store on this Mac.

## 4. The one concrete gap

Shape: the tools block is byte-stable and large, the system block carries a per-call stamp, and the conversation is
most of the request. Run through `cp.run_cache_layers` (repro in `test_skeleton_reuse_gap.py`, 12 tools of
1,500 characters, a 3,000 character system with a stamp, 22 to 26 turns):

| call | hoist | delta | markers added |
|---|---|---|---|
| 1 | `first_call` | `first_call` | 0 |
| 2, 3 | `head_changed` | `delta_over_half` | **0** |

Controls in the same file: a fully stable head is marked by both on call 2; the same stamped system with a 2-turn
conversation is marked by delta (`ok`) at the last tool. With `cp.DELTA_LIMIT` lifted to 1.0 and nothing else
changed, delta marks exactly the last tool and neither the system nor any message. So the only thing between this
shape and a cache read of the tools block is the over-half rule at `delta_context.py:60`.

That rule is the spec's own ("skip when more than half the context changed", from the by-reference design, where
a mostly-new request makes the references not worth it). With a breakpoint there is no such cost: the write
premium is paid on the marked prefix only, whatever share changed. **Decision for the owner of delta (not made
here):** keep the rule, or mark a leading run that is itself over the model minimum whatever share changed. It is
unmeasured how often this shape occurs: see section 5.

## 5. How much traffic could a skeleton layer reach

Method (`scripts/skeleton_measure.py`, read-only, through the step-one analyzer's reader and `store.fold`; a
`--since` not written YYYY-MM-DD, or a missing events directory, exits 2 rather than printing an empty answer):
a call is **uncached_large** when its prompt (`in + cr + c5 + c1 + cu`) is at least the floor and the provider
reported no cache read and no cache write. On those calls a breakpoint layer's whole saving is still open; the
others are below the floor or already cached by someone (a call with a little cache usage can still carry a large
uncached remainder, which this classification calls cached: the step-one report puts fresh input at 0.04% of the
tokens in this store, so that does not move the answer here, but it would on another population). Zero cache usage
stands in for "no client breakpoint"; a client whose only breakpoint is under the model minimum also reads zero,
so the uncached share below is an **upper bound** on the addressable calls of this population.

Result, `~/.cheaper/events` read on 2026-12-20 (645,014 raw lines, folded to 180,903 rows):

| | calls | share of calls | input tokens | share of tokens |
|---|---|---|---|---|
| provider-reported, 2xx (the whole population) | 137,755 | | 46,767,157,346 | |
| below the 1,024-token floor | 0 | 0% | 0 | 0% |
| cached (any read or write) | 137,707 | 99.965% | 46,750,398,269 | 99.964% |
| **uncached_large** | **48** | **0.035%** | **16,759,077** | **0.036%** |

- Only one group exists: provider `transcript`, harness `claude-code`. 43,148 rows were excluded because their
  usage is estimated, not reported (other harnesses). So this Mac holds **no provider-reported row from any
  client other than Claude Code**.
- Sessions in which every large call is uncached: 3 (3 first calls, 3 later large calls).
- Even if every one of those 48 calls had been fully cacheable and read at the cache rate, the saving is bounded
  by 0.9 x 16,759,077 = 15,083,169 fresh-input-token equivalents, 0.032% of the input tokens in the store.
  Dollars: **unverified** (not priced; the model mix of those 48 calls was not extracted).
- Floors (4,096 tokens) and the positive control: **not run** (section 8).
- Population check: step-one counts 137,749 calls from 2026-08-01; this table has 6 more, the January seed rows it
  excluded. A review estimated 42 uncached calls and 10,759,077 tokens without them (inferred, not re-run).

Reading. This is the case the layer was never for: Claude Code sets its own breakpoints, which is why 99.965% of
its calls already read or write the cache (step-one reports cache reads at 98.2% of input tokens). It says
nothing about plain SDK scripts and the other harnesses, which are exactly the clients hoist, delta and any
skeleton layer exist for. **The share of gateway traffic that carries no `cache_control` is still unverified**
(it was listed as unverified in `2026-12-21-six-more-layers-feasibility.md` section 7 and this does not close it).
Section 6 says how to measure it on the gateway itself.

## 6. What would change this verdict

1. A measurement of the gateway's own traffic that this Mac cannot give: the gateway ledger (`~/.cheaper/metrics.db`,
   94 rows, August) has NULL `usage_source` and zero in every cache column, so it is uninformative either way, and
   the event store holds Claude Code transcripts only. Setting `CHEAPER_LAYER_HOIST=shadow` and
   `CHEAPER_LAYER_DELTA=shadow`, sending real traffic and reading `GET /api/v1/layers` gives a **bound**, not the
   share: the counters are `hoist.skip:<reason>`, `delta.skip:<reason>` and `delta.shadow` (`more_layers.py:180`,
   `cache_prefix.py:435`). The reason is the FIRST test that fails, in code order: `no_session`, then
   `session_disabled`, `no_head`, `gap_over_ttl`, `head_changed` (hoist) or `no_stable_prefix`,
   `delta_over_half` (delta), and only then `client_has_breakpoints`. So a body with a client breakpoint and a
   changing head reads `head_changed`, a session-less call reads `no_session`, and a first call reads
   `first_call` whatever the client set (a stamped body carrying a breakpoint was traced in review to return
   `head_changed` and `delta_over_half` and never the breakpoint reason). To measure the share without those
   masks the shadow would have to key on the head digest and count `cache_control` first; today's counters do not.
2. A decision to relax the over-half rule (section 4).
3. A Gemini explicit-cache layer, phase two, if Google traffic is ever routed here.
4. Whether to key the cache layers on something other than `x-session-id` (section 3). The Claude Code gateway
   protocol page lists its own session header (`x-claude-code-session-id`); that is in
   `2026-12-21-layers-c-prefix-fork.md` section 4, and nothing here reads it. Unverified by this lane.

## 7. Lock-step record

Ran: issue-reporter (sections 1-2), dev-implementer, reviewer (findings applied), reviewer-qa (mutation reasoning
only; its new assertions never executed), sprint-reporter. **Not run:** qa-runner (heavy-run refused for memory
pressure). N/A: backlog-groomer, sprint-planner (one dispatcher brief), uat-releaser (nothing deployed). auditor:
not independent. The AI plan sub-agents and team manifestos were not run or read.

## 8. Verified and not verified

Verified: the code claims cited by line (read at `9159e26f`), the measurement table (one read-only run, before
the January and `--since` changes), and that the files compile. **Not verified:** no test of this lane has passed
under pytest at the landed commit `143eb5e0`; the mutation check never ran; the script's current output
(`--since`, the 4,096 floor, the positive control) was never run; Gemini and OpenAI statements rest on partial page
reads; the share of non-Claude-Code traffic with no `cache_control` is unknown. To close: run the two test files
and the measurement passes under heavy-run when this Mac is at memory pressure 1.
