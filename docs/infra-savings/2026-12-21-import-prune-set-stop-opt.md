# `stop_opt` (layer 3 of the import-prune set): feasibility, a no-go as specified

Written 2026-12-20 (Pacific) by the `stop_opt` sub-thread, phase two. Spec: section 3 of
`docs/infra-savings/2026-12-21-import-prune-set-spec.md`. Survey: `...-survey.md`, sections 1, 3, 4 and 6.
Labels: **observed** means I read it or ran it this session and can name the source; **inferred** means reasoning
from something observed; **unverified** means I did not check it.

## 0. Verdict

**No-go as specified. No code is written, nothing is wired, and the per-vendor table is not started.** Four
independent reasons, each sourced below:

1. **The ceiling is bounded, not measured.** Output is 9.82% of spend on the real event store (relayed from the
   step-one report, section 3.2; I did not re-run it). A stop sequence can only save tokens after its match, so the
   layer's ceiling is that 9.82% times the share of output that follows a match, times the share of calls where a
   stop is safe at all. Those two shares are unmeasured (section 2). **This is not a measured near-zero ceiling.** The
   verdict rests on the other three reasons: no instrument, an evidence source that cannot be fed, and a harm the
   gateway cannot undo.
2. **The spec's premise is unproven and cannot be measured with what is stored.** No `stop_reason` or
   `finish_reason` is stored anywhere (event store, gateway ledger) and `app.py` never reads one (section 2.1).
3. **The spec's evidence source for the table does not exist.** "Updated only from logged successful early stops"
   needs the gateway to tell a fired stop from a natural end. Of the four vendors whose finish value I read
   verbatim (Anthropic, OpenAI, DeepSeek, Gemini), three return the same value for both (section 3), and the matched
   text is removed from the output (verbatim on the OpenAI and Gemini pages, a fetch summary for Kimi, not stated
   for the others), so the output cannot show it either.
4. **A wrong stop is not recoverable by the gateway, and the provider pages do not say where a match counts.** None
   of the pages I read says whether a match inside a tool call's arguments or inside thinking text fires (section 4).

The only parts that would survive are a request-side merge function and a per-vendor cap table. Both are worth
nothing until reasons 1 to 3 change, so building them now would be a library with no caller and no data, which
survey rule 7 says to write up as such and leave off. Section 5 lists what would turn this into a go.

## 1. Boundary with the siblings (observed in the docs and on `origin/dev`)

Nothing in `cli/assets/gateway/app/*.py` sets `stop_sequences` or a `stop` key: my grep of those files matched
neither (positive control: `message_delta` matched 7 times in `app.py`). The survey's claim holds.

| Sibling | What it owns | Where `stop_opt` sits |
|---|---|---|
| shipped `budget` (`output_budget.py`) | an output hint per task class, never a lower `max_tokens` | `stop_opt` would add a request field, not a hint, and runs after it |
| layers-c `short_answer` | request-side limits per task class, "stop sequences or prefill, whichever the provider docs allow" (layers-c survey section 5, item 5) | **the same mechanism.** If `short_answer` is ever built, a stop table is one input to it, not a second layer |
| `structured_output` (third wave) | forced output shape; shares the stop-sequence field | disjoint by class, same field: two layers must never both write `stop_sequences` |
| `midstream_cap` (fourth wave) | would cut a stream after a measured tail; found the cut mechanism false | `stop_opt` has the same economics (tokens after a point) and the same missing instrument |
| `stop_extend` (array-trunc set, spec section 3; `local_a4e4fb24` per the board) | the same mechanism written later: a per-task-class list of ending patterns merged into the stop list | **a duplicate of this layer, and the earlier spec owns it.** Its survey (item `stop_extend`, a to d) already expects a doc like this one. It should read sections 3 and 4 here, and claim no dollars: what it avoids are output tokens, and `Metrics.record_layer_event` prices every class except `cache_read` at the fresh-input rate (`metrics.py:787`, observed), which is a fifth of the output rate on the current models (Claude docs, read) |
| shipped `ShadowSentinel` (`layers.py`, `terminate_shadow`) | observes how many tokens follow a stable closing fence | **the instrument that would measure this layer's ceiling**, off by default (section 5) |

Per the survey's rule, the earlier spec owns the mechanism: `short_answer` and the sentinel own the two halves
(what to ask for, what to measure). No slice is left that justifies a module.

**Sibling check repeated on `origin/dev` `66d95c3` (2026-12-20 22:50 PT), observed.** `git grep` over `cli` for
`stop_sequences|stop_extend|short_answer|stop_opt` is empty (positive control: `stop_reason` matched in three gateway
files). Branches `layer-stop-extend-92e33f`, `layers-c-short-answer-a0b9b8` and `wt/layers-c-short-answer` are 0
commits ahead of `origin/dev`; `layer-structured-output-0b0ebf` is 1 commit ahead and only registers the layer name in
`layer_kit.LAYERS` and the tests that pin it; `wt/midstream-cap` is 3 commits ahead (an observer layer and tests). None
of the five adds a line that writes `stop_sequences` or a `"stop"` key. The shared notes folder for this group of
sessions was empty when I listed it. Section 1 stands.

## 2. Step zero (1): the measurement

### 2.1 What the stored data can and cannot answer (observed)

- The event store keeps `out` (output tokens) per call and **no stop field**: the loader's `KEEP` list in
  `scripts/traffic_analysis.py` and the privacy allowlist in `cli/src/peek/emit.js` hold none.
- The gateway ledger (`~/.cheaper/metrics.db` on this Mac) has a `decisions` table of 94 rows with `out_tokens`
  and **no stop column**; it has **no `layer_events` table at all** (observed; that the installed gateway predates
  the table is inferred), so there are 0 layer rows and the budget layer's `observed.stop_reason` has never been written here.
- `app.py` contains 0 matches of `stop_reason` or `finish_reason` (positive control: 7 of `message_delta`). Its
  stream parser reads `message_delta.usage` only (`app.py:1323-1328`), and `more_layers.py:157` calls
  `output_budget.post_usage(ctx_b, norm, sink=sink)` without the `stop_reason` argument that function accepts.
- So the dispatcher's measurement, "output tokens a model emits after a natural completion, using `stop_reason`
  and `output_tokens`", **cannot be computed from this repo's data**. `stop_reason` is not stored; and even with it,
  a model that ended with `end_turn` emitted zero tokens after completion by definition. The quantity that matters
  is the text the model wrote after the point a stop sequence would have matched, and only a stream reader sees it.

### 2.2 The bound I can compute (relayed numbers, inferred reading)

The three figures below are **relayed**: I read them in the step-one report and did not re-run its analyzer. My own
measurement produced no number (see the last paragraph of this section).

| Quantity | Value | Source |
|---|---|---|
| Population | 137,749 Claude Code calls, 264 sessions, provider-reported usage, 2xx, from 2026-08-01 | step-one report, section 2 |
| Output share of total spend | **9.82%** | step-one report, section 3.2 (it is 10.5% with 6 seed rows I do not use) |
| Mean output per call | 876 tokens | same table |
| Output price vs input | 5x on the current models | the cost-and-intelligence page of the Claude docs, which I read |

So the hard ceiling for any output-side layer is **9.82% of spend**, and for `stop_opt` it is that times two
fractions nobody has measured:

- `f`, the share of output tokens that follow the first match of a safe stop string;
- `a`, the share of output sitting in calls where a stop is safe to send.

What the sensitivity looks like, as arithmetic and not as a measurement (saving as a share of total spend is
`0.0982 x f x a`):

| `f` (share of output after a match) | `a` = 1.0 (every call safe, an upper bound) | `a` = 0.1 |
|---|---|---|
| 1% | 0.10% of spend | 0.01% |
| 5% | 0.49% | 0.05% |
| 10% | 0.98% | 0.10% |
| 25% | 2.5% | 0.25% |

Even at an `f` of 10% with every call eligible the saving is about 1% of spend (the six-layer feasibility doc,
section 4.3, reaches the same figure for early termination). `a` is the weak point in the spec's favour only if
most output sits in calls with no tools; **I could not measure `a`**: I wrote a read-only end-of-turn proxy (a call
with no later request in its session within 30 to 300 seconds, a stand-in for "ended its turn", inferred and not a
stop value) and queued it through heavy-run on this Mac. It never got room (swap 15 to 18 GB, load 55 to 66 between
22:26 and 22:41 on 2026-12-20, six sibling lanes running) and I stopped it by task id. It was a scratch script and
is not in the repo. Nothing in this verdict depends on it, and `a` and `f` stay unmeasured.

## 3. Step zero (2): what the provider pages say (read, not recalled)

Anthropic through the Claude Platform docs tools (verbatim, read by me). The other vendors by three fetch
sub-agents whose reports I read and did not re-fetch, so "verbatim" below means verbatim as the sub-agent reported
it; **each row says what the sub-agent read verbatim and what is a fetch summary**. A fetch summary is weaker
evidence than a verbatim read. Seven of the sub-agents' fetches (four xAI and OpenAI pages, two DeepSeek and Kimi
caching guides, one Meta schema page) were blocked by the alignment-board gate, not by a site, and are listed as
unread below where they matter.

| Vendor (gateway family) | Parameter | Limit | Matched text | Finish value on a match | Stated for tool args / thinking | Unsupported models | Cache |
|---|---|---|---|---|---|---|---|
| Anthropic (`/v1/messages`) | `stop_sequences`, array of string | not stated on the reference page | not stated | `stop_reason: "stop_sequence"` plus a `stop_sequence` field naming which one fired. **Distinguishable from `end_turn`** | not stated | not stated | the invalidation table lists tool definitions, web search, citations, speed, tool choice, images, thinking and effort, and not stop sequences. That is the page's silence, not a statement |
| OpenAI | `stop`, string or array | **4** (verbatim) | excluded (verbatim) | `stop`, the same value as a natural end (verbatim: "natural stop point or a provided stop sequence") | not stated | "Omit `stop` for models that do not support stop sequences"; names two models, "including", so non-exhaustive (verbatim) | not stated |
| xAI | **not read**: the chat-completions reference was blocked; the page I did read says Chat Completions is a "legacy endpoint" and its Responses request has no `stop` | unread | unread | unread | unread | unread | unread |
| Mistral | `stop`, string or array | not stated | not stated | not stated | not stated | not stated | not stated |
| DeepSeek | `stop`, string or array | **16 sequences, 512 bytes each** (verbatim) | not stated | `stop`, same as natural (verbatim) | not stated | thinking mode lists other unsupported fields, not `stop` (inferred supported) | not stated |
| Moonshot (Kimi) | `stop`, string or array | 5 strings, 32 bytes each (fetch summary) | excluded (summary) | not stated | not stated | not stated | not stated |
| Qwen (Alibaba Model Studio, OpenAI mode) | `stop`, string or array, may hold token ids | not stated | not stated | `stop` for a fired stop or a natural end (summary) | not stated | one MiniMax model on the page: `stop` unsupported, **output not cut, `finish_reason: stop` still returned** (summary) | not stated |
| Google Gemini | `generationConfig.stopSequences`; the OpenAI-compat page does not mention `stop` | **5** (verbatim) | excluded (verbatim) | `STOP`, the same as a natural end | not stated | not stated | not stated |
| Meta (Muse) | `stop` appears only in the list of **unsupported** parameters; "Not supported on reasoning models"; unsupported parameters return HTTP 400 | n/a | n/a | n/a | n/a | all three Muse models on that endpoint (inferred from the page) | not stated |

What this changes, each one traceable to a cell above:

- **A fired stop and a natural end look identical on OpenAI, DeepSeek and Gemini**, and probably Qwen. Only
  Anthropic says which stop fired. The spec's table, "updated only from logged successful early stops", cannot
  be fed for most of the fleet, because the gateway cannot log a stop it cannot see, and the text that would show
  it is removed from the output.
- **The caps differ (4, 5, 5, 16).** A client that already sends a full list leaves no room: merging must add
  nothing and fall back, or the request fails validation (inferred from the caps; an over-cap request was not tried).
- **Adding `stop` can break a request or do nothing.** Meta rejects it with a 400, some OpenAI models do not take it,
  and a Qwen-hosted MiniMax model accepts it and ignores it while reporting a normal stop.
- **No vendor is "explicitly tested".** A test needs a live call with a key and spend. None was made. The table
  would ship empty, which is the spec's own guardrail working as written.

## 4. Step zero (3): the risks

1. **A false stop truncates code or a tool argument, and the gateway cannot undo it.** A tool-call argument can
   hold any string, including a stop string, and none of the pages I read says whether a match inside a tool call
   fires. A truncated `tool_use` input either breaks JSON or silently shortens a command, and the harness runs it.
   Safe only for requests with no `tools`, which are not what an agent harness sends (the population of
   section 2.2 is Claude Code's).
2. **The client's own list must be merged, never replaced** (survey section 4). A merge must respect the vendor's cap
   (section 3), keep the client's strings first, and add nothing when the result would not fit.
3. **The finish value changes for the client.** `end_turn` becomes `stop_sequence` with a string the client never
   sent. A harness that switches on the value could read it as an error or as its own sequence (inferred; not tested
   against any harness).
4. **The saving is the model's closing words.** A tail after a complete answer is, by definition, text the model
   chose to write: an offer, a summary, a caveat. Cutting it is a quality change a user can see, measured by nothing
   in this repo (no outcome label exists, per the template-select and success-bias rows on the board).
5. **The cached prefix.** The provider's table does not list stop sequences as an invalidator, which is not the same as
   saying they are safe. Unverified; it needs a live call to read `cache_read_input_tokens` with and without.
6. **No instrument.** Without a recorded stop value a shadow run cannot count what a stop would have changed, and a
   live run cannot count what it did.

## 5. What would turn this into a go (none of it done here)

1. **Record the stop value on every call.** One line in the stream and body parsers (`app.py`, decide-path
   owner ground, so a patch and a cover note and not an edit) so `on_complete` carries it. Several layers already
   want this: `output_budget.post_usage` takes it and is never given it, and the structured-output row on the board
   names the same gap ("`on_complete(usage)` carries counts only, no `stop_reason`"). It is not `stop_opt`'s to own;
   I raise it, I do not write it.
2. **Run the instrument that already exists.** `CHEAPER_LAYER_TERMINATE_SHADOW=1` makes the shipped sentinel record,
   per stream, how many characters follow a stable closing fence; `Metrics.layer_shadow_summary()` returns
   `share_of_analysed_output`, the first real measure of `f` for answers with code fences. This Mac has no
   `layer_events` table yet, so it has produced nothing. If that share stays under roughly 2% (a judgment, not a measurement),
   `stop_opt` is dead and `midstream_cap` with it.
3. **One live Anthropic call pair, with the owner's key and spend**, to read three facts the pages do not state:
   whether a stop string inside a tool call's arguments fires, whether it fires in thinking text, and whether
   `cache_read_input_tokens` moves with `stop_sequences` set.
4. Only then: the merge function with per-vendor caps, an empty table, shadow recording of "would have added", and
   a vendor enters the table only after its own live call showed a fired stop and its finish value. It would live
   inside `short_answer` if that layer exists by then.

## 6. Unverified

- Whether any provider bills the tokens generated up to a match differently from a natural end.
- Every cell in section 3 marked "summary", "inferred" or "not stated"; the xAI chat-completions page and the Meta
  request schema were not read.
- That a request with `stop_sequences` keeps the same cached prefix.
- The real share of output after a safe stop point, on any traffic. This Mac's gateway has recorded none.
- The quality effect of shorter answers on a user.

## 7. Files and process

Doc only. No module, no test, no `features.py` row, no `LAYERS` name, no patch: a stop sequence is a request field
and the only place to set it is an `app.py` handler, which is not mine and has no data to justify an edit. Lock-step
phases that apply to a feasibility result are written here; phases for a built layer (`dev-implementer` code,
`qa-runner` tests, mutation check, p95) are **N/A, nothing was built**, which the survey allows ("a boundary or
no-go doc is an accepted result").
