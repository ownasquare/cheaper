# Skeleton reuse (layer 3 of the six unique layers): feasibility, verdict N/A

Date: 2026-12-20. Branch `wt/skeleton-reuse`. Spec: `docs/infra-savings/2026-12-21-unique-layers-spec.md`
(owner's section 3, "Prompt Skeleton Reuse"). Read before this file: `cache_prefix.py`, `hoist.py`,
`delta_context.py`, `more_layers.py`, `layer_kit.py`, `app.py` lines 1025-1125, the prompt-caching and
Files API pages of the Claude docs, and the Gemini and OpenAI caching pages (section 2).

## 1. Verdict

**No `skeleton_reuse` layer is built. N/A: premise false, evidence below.** The spec's token saving rests on
sending a stable block "by reference (or by hash)". No Anthropic Messages field does that for a system, tools or
conversation block, and where a reference does exist (the Files API) the doc says the content is still priced as
input tokens. The part that survives on Anthropic is where a `cache_control` breakpoint goes, and `hoist.py` and
`delta_context.py` already place it. What is left is client-side re-rendering, which is CPU and saves no token or
dollar.

What ships instead, all read-only or test-only:

1. This doc, with a verdict per premise.
2. `scripts/skeleton_measure.py` and its test: how many calls a breakpoint layer could add anything to.
3. `test_skeleton_reuse_gap.py`: one concrete shape that hoist and delta together leave unmarked, pinned with its
   cause. It is a **finding for the owner of delta**, not a change: delta and hoist are earlier layers and spec
   section 0 leaves their ownership unchanged.

Nothing is added to `LAYERS` (`layer_kit.py:43`) or to `features.py`: a toggle for a layer that does nothing would
be a control with no effect. No file under `app/` is edited. No `decide`, `router.py`, `fingerprints_*`,
`app.py`, tagline or dashboard file is touched.

## 2. The premises of spec section 3, one verdict each

| # | Premise (spec section 3) | Verdict | Evidence (what I read) |
|---|---|---|---|
| 1 | Large static sections are re-sent on every call | **VERIFIED** | The Messages API is stateless: every request carries tools, system and history. Measured on the one provider-reported population: 99.97% of calls already read or write the provider cache (section 5), so the resend is real and is already mostly billed at cache rates. |
| 2 | They are re-serialized on every call | **VERIFIED, CPU only** | `app.py:1040` `json.loads(raw)` and `app.py:1087` `new_raw = json.dumps(up_body).encode()` run on every request. The cost is in-process CPU. How many microseconds is **unverified**: the bench was dropped because the Mac was at load 30-60 and any number taken then is noise. It needs no number to settle the verdict: CPU time is not a token and not a dollar. |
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
- Both stand down below the model's minimum cacheable length, after a gap over five minutes, with thinking blocks,
  and self-disable after two marked calls with no read. Both need a session id (`cache_prefix.py:397`).

A "skeleton" is exactly that: a stable leading structural run, hashed, with the changing slots after it. The
breakpoint is the only thing a proxy can do with it. So a new module would repeat these two.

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

Method (`scripts/skeleton_measure.py`, read-only, through the step-one analyzer's reader and `store.fold`):
a call is **uncached_large** when its prompt (`in + cr + c5 + c1 + cu`) is at least the floor and the provider
reported no cache read and no cache write. Those are the only calls a breakpoint layer can improve: the rest are
below the minimum or already cached by someone. Zero cache usage stands in for "no client breakpoint"; a client
whose only breakpoint is under the model minimum also reads zero, so every share below is an **upper bound** on
the addressable calls.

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
- Floors: @@FLOORS@@
- Population check: @@RECON@@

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
   `CHEAPER_LAYER_DELTA=shadow`, sending real traffic and reading `GET /api/v1/layers` gives the missing share
   directly: the counters are `hoist.skip:client_has_breakpoints`, `hoist.skip:no_session`,
   `delta.skip:delta_over_half` and `delta.shadow` (`more_layers.py:76`, `cache_prefix.py:415`). Their limit: a
   first call reads `first_call` whatever the client set.
2. A decision to relax the over-half rule (section 4).
3. A Gemini explicit-cache layer, phase two, if Google traffic is ever routed here.
4. Not checked: whether the usual clients send `x-session-id` (`app.py:1034`). Without it both cache layers stand
   down with `no_session` whatever the body holds.

## 7. Lock-step record

@@LOCKSTEP@@

## 8. Verified and not verified

@@VERIFIED@@
