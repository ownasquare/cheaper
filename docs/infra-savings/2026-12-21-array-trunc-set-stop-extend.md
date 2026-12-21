# `stop_extend` (layer 3 of the array-truncation set): boundary doc, no module

Written 2026-12-21 (Pacific) by the `stop_extend` sub-thread, phase one-b. Spec: section 3 of
`docs/infra-savings/2026-12-21-array-trunc-set-spec.md` (the `stop_opt` doc cites it as section 4; it is 3). Survey:
`2026-12-21-array-trunc-set-survey.md`, sections 1, 2, 4 and 6. Labels: **observed** means I read it or ran it this
session and can name the source; **relayed** means a sibling doc says it and I did not re-read it; **inferred** means
reasoning from something observed; **unverified** means not checked. A grep that matched nothing is written "my grep did
not match".

## 0. Verdict

**No-go as specified, and no code: the earlier specs own every part that could be built.** A boundary doc is the
deliverable, which the survey (section 1) allows. Five reasons, each sourced below:

1. **The mechanism is `stop_opt`'s.** Its feasibility doc (`2026-12-21-import-prune-set-stop-opt.md`, `b30a23e`) reached
   the same no-go and names this layer as a duplicate. The per-task-class key is `task_class.classify`, which
   `max_tokens_adapt.py` (code on `origin/dev`) already uses with its gate. What would be left is a merge function and a
   table (section 5), and the table ships empty.
2. **The spec's admission rule defeats itself** (section 2): a pattern that ends 70 % of answers saves nothing in those
   70 %, and "without cutting off useful content" cannot be judged by anything the gateway stores.
3. **The eligible population is probably near zero on harness traffic** (section 3), and cannot be counted today.
4. **The provider pages leave the two risky facts open** (section 4): whether a match inside a tool call's arguments
   fires, and whether a stop moves the cached prefix. One open question is answered: a match counts only outside
   thinking. A second, new stand-down case turned up: a request that carries `compaction` rejects `stop_sequences`.
5. **No dollars can be claimed**: `Metrics.record_layer_event` has no output-token class (section 6).

## 1. Boundary with the neighbours (observed in the docs and on `origin/dev`)

| Neighbour | What it owns | Where `stop_extend` sits |
|---|---|---|
| `stop_opt` (import-prune spec 3; doc `b30a23e`) | extra stops merged into the request's stop list, keyed by vendor; verdict no-go; its section 5 lists what would make it a go | the same mechanism keyed by task class instead. The earlier spec owns it |
| `max_tokens_adapt` (constprop spec 2; `max_tokens_adapt.py` and its doc) | a per-task-class output-length estimate, shadow only, never writes `max_tokens`; its `plan()` gate | the key and the gate this layer would need already exist there; a second copy would drift |
| `length_prior` (dict-norm spec 3), `short_answer` (layers-c) | specs only: my grep of `cli` did not match either name (control: `max_tokens_adapt` matched) | `stop_opt` says a stop table would live inside `short_answer` if it is built |
| shipped `budget` (`output_budget.py`) | a length hint per class, never a cap | a stop is a request field, not a hint; the two must not both change one call |
| `structured_output`, `midstream_cap` (board rows) | the same field; the same economics | `stop_sequences` must have exactly one writer |
| `ShadowSentinel` (`layers.py`) | measures how many tokens follow a stable closing fence, off by default | the only instrument that exists for the ceiling |

## 2. The 70 % rule (spec 3.3) cannot select a pattern worth adding

Take one task class and one candidate string `s`. Among the responses that contain `s`, let `p` be the share where `s`
is the last text (the model ends its own turn there) and `1 - p` the share where more text follows.

- A stop at `s` saves tokens only in the `1 - p` share. Where the model ends its turn at `s` it emits nothing after
  it, so the stop saves zero (inferred, from the definition; the survey makes the same point, item (a)).
- The rule admits `s` only if it "ended at least 70 %" of prior responses, that is `p >= 0.7`. At most 30 % of the
  responses that contain `s` can then save anything, and in exactly those the stop cuts text the model chose to write.
- The rule's second clause, "without cutting off useful content", has no instrument. The event store keeps counts and no
  text (relayed, step one), and `on_complete(usage)` carries `input_tokens`, `output_tokens`, `cache_read`,
  `cache_create_5m` and `cache_create_1h` and no `stop_reason` (relayed, `max_tokens_adapt` doc section 4). My grep for
  `stop_reason` in `app.py` matched nothing (control: `message_delta` matched 7 lines), and my grep for `stop_sequence`
  across `cli/assets/gateway/app` matched nothing, so the request path in `app.py` neither reads a stop value nor sends
  `stop_sequences`. (`cascade.py` and `decompose.py` read `stop_reason` on their own calls, relayed from the
  `max_tokens_adapt` doc section 2; they are not a client request.)
- So how each answer ended, which the rule needs, cannot be computed from anything logged. Where it could be, it would
  select the patterns with the least to save. The spec's own test (a known class gets an extra stop, an unknown class
  does not) is met by an empty table, which is also the only honest table (section 5).

## 3. Reach: who could receive a stop at all (observed in code, share not measured)

`max_tokens_adapt.plan` (read, `max_tokens_adapt.py` from line 174) judges a request only when the provider is
Anthropic, the body is a Messages body, there are **no `tools`**, **no `thinking`**, the last user turn is **not a tool
result**, a user turn exists, and `task_class.classify` returns `summarize`, `explain` or `review`. `code_fix` and
`code_gen` are `CRITICAL` and `default` is left alone. A stop needs the same gate, for the same reasons, plus the reason
particular to a stop: a stop string might fire inside a tool call's arguments (section 4).

- `classify` reads the text blocks of the last user turn only, and a tool-result-only turn classifies as `default`
  (relayed, `max_tokens_adapt` doc section 4: `test_tool_result_turn_is_class_default`). Every step after the first
  in an agent loop is such a turn, and an agent request carries `tools` anyway.
- **Inferred:** on harness traffic the eligible share is close to zero. **Not measured:** the gateway ledger on this Mac
  has 94 rows and none with provider usage (relayed, step one), and the store holds no class. The shadow counters in
  `max_tokens_adapt` (`plan.has_tools`, `plan.class_default`, `reach`) count exactly this once a gateway has seen traffic;
  read them before anyone builds a stop table.
- `stop_opt`'s ceiling is `0.0982 x f x a` of spend (its section 2.2). `a` can be no larger than this reach. At `a` = 0.1
  and `f` = 5 % that is 0.05 % of spend; the output share 9.82 % is relayed from step one.

## 4. What the provider pages say (read through the platform docs tool, not recalled)

Read in full: Thinking configuration and Compaction on demand. Read at the stop-sequence passages, found by a word
search of the saved page: Create a Message (the `stop_sequences` field and the `stop_reason` values) and Stop reasons.
Searched by word only: Prompt caching. The seam acts for `family == "anthropic"` only
(`more_layers.py` lines 104 and 108, observed), so the other vendors' limits in the `stop_opt` doc do not apply here.

| Question | Answer | Status |
|---|---|---|
| Parameter | `stop_sequences`, an optional array of strings | observed |
| Which stop fired | `stop_reason` is `"stop_sequence"` and a `stop_sequence` field names the string; `end_turn` is a natural end, so the two are distinguishable on Anthropic if the gateway reads the field. It does not (section 2) | observed |
| List limit | the field description says none; I read it whole (three sentences). `stop_opt`'s vendor caps (4, 5, 16) do not transfer | not stated; unverified |
| Inside thinking | the Thinking configuration table says a stop is "matched only outside thinking", and a sequence written while thinking does not end the response | observed. This answers a cell `stop_opt` section 3 left as "not stated" for Anthropic; its doc is not edited here |
| Inside a `tool_use` input | not stated on any page I opened. My search for the phrase "stop sequence" with "tool call arguments" returned no page; a looser query returned tool-use pages whose snippets do not mention it, and I did not open them | **my search did not match; unverified**, needs a live call. The gate (no `tools`) keeps the risk out of reach |
| Prompt cache | the invalidation table lists tool definitions, speed, thinking parameters, effort and others, and not stop sequences. Of 1,293 lines, three contain the word "stop", none about this | silence, not a statement; unverified |
| Stand-down | Compaction on demand says to leave out `stop_sequences` on a request that carries `compaction`, because the API rejects it. A stop added there turns a working call into an error | observed. New relative to `stop_opt` |
| Free field elsewhere | message threads and fallback-credit retries name `stop_sequences` among fields that may change between turns | search snippets only; pages not opened. Says nothing about the prompt cache |

## 5. The slice that would remain, and why it is not built

The brief allows a pure key, a merge function and a hand-written table that ships empty, shadow only and wired to
nothing. Each piece against the code:

- **Key.** `task_class.classify(body).name` in `summarize`, `explain`, `review`; never `code_fix`, `code_gen` or `default`.
  `max_tokens_adapt.plan` already computes it behind the full gate of section 3. Nothing new to write.
- **Table.** A mapping from class to a tuple of strings. It ships empty, so every call is a no-op and a shadow
  `would_add` count is zero by construction: the library would produce no information. No entry has evidence (section 2),
  and the first one needs a measured `f` (section 6).
- **Merge contract (prose, so the first real consumer can write it with its own caps in hand).** Input: the request's
  own `stop_sequences` and the extras for its class. Output: the client's strings first, in their order, then each extra
  not already present by exact match; never remove, reorder or replace. Stand down and change nothing when the field is
  present but is not a list of strings, when the request carries `tools`, `thinking`, `compaction` or a
  `context_management` edit (the last is `layers.py` ground, inferred), when the class is critical or `default`, and
  when the family is not Anthropic. Add nothing if the result would exceed a limit; the limit is not stated (section 4),
  so none can be chosen without a live call. In `shadow` return the caller's own body object, as `max_tokens_adapt` does.
  One writer: `structured_output`, `short_answer` and this field must never both write `stop_sequences` on one call.
- **Why not build it anyway.** (1) Nothing calls it: a stage in `more_layers.apply_more` after `budget` plus one line in
  `on_complete` is the wiring PR's job, and the field edit is the seam owner's ground. (2) Registering a name appends to
  `layer_kit.LAYERS` and breaks three pinned tests plus a `features.py` row (survey section 2; the `max_tokens_adapt`
  doc section 5 hit the same), a conflict with every sibling PR for a module with no data. (3) Thirty lines of merge
  logic are cheaper to write once, in the layer that owns the field, than to keep in step with it.

## 6. What would turn this into a go (none of it done here)

1. **Record the stop value.** `on_complete(usage)` must carry `stop_reason` and `stop_sequence`: a patch for the decide-path
   owner, as `stop_opt` section 5 item 1 says. Without it the 70 % statistic and the harm rate cannot exist.
2. **Run the instrument that exists.** `CHEAPER_LAYER_TERMINATE_SHADOW=1` and `Metrics.layer_shadow_summary()` give a first
   measure of `f` for answers with code fences (relayed, `stop_opt` section 5 item 2).
3. **Count the reach.** Read `max_tokens_adapt`'s `reach` and `plan.*` counters on a gateway that has served traffic. If
   the share passing the gate is under a few percent, stop here.
4. **One live Anthropic call pair, with the owner's key and spend**, for the three facts the pages do not state: the list
   limit, whether a match inside `tool_use` input fires, and `cache_read_input_tokens` with and without a stop. The
   thinking question is already answered (section 4).
5. **An output-token class in `Metrics.record_layer_event`** before any dollar figure (section 7).
6. Then the table entry and the merge go into the layer that owns the field (`short_answer`, or `stop_opt` if revived),
   with this layer's key as one more table dimension. Not a seventh module.

## 7. Dollars: none claimed

The tokens a stop avoids are output tokens. `Metrics.record_layer_event` values an avoided token itself, and at
`metrics.py:787` (observed) the line is `kw = {"cache_read": avoided} if token_class == "cache_read" else {"in_tok": avoided}`:
any class other than `cache_read` is priced at the fresh-input rate. There is no output class, so an avoided output
token would be priced as input, which `stop_opt` section 1 reads as about a fifth of the output rate on the current
models (relayed; I did not re-read the pricing page). The layer therefore writes no `layer_events` row and states no
dollar figure. `metrics.py` is not this lane's file: the owner or the metrics owner adds the class first.

## 8. Unverified

- Whether any real answer in any class has a tail after a stable closing string that a stop would cut, and how long it is.
- Whether a stop inside a tool call's arguments fires; the list limit; whether a stop moves the cached prefix.
- The share of requests passing the gate of section 3, on any traffic.
- Whether the client sees a changed finish value (`stop_sequence` for `end_turn`) as an error (inferred risk, not tried).
- The quality effect of cutting a closing offer or summary on a user.
- Every cell marked "relayed" or "search snippets only".

## 9. Files and process

Doc only: this file and the author's board row. No module, no test, no `features.py` row, no `LAYERS` name, no patch.
Lock-step phases that belong to a built layer (`dev-implementer` code, `qa-runner` tests, the mutation check, p95
measured with `layer_kit.timed`, the prefix-stability test of survey section 4) are **N/A, nothing was built**. The
issue, backlog and sprint phases are this document. Reviewer, UAT and auditor phases did not run as named phases; one
advisor read of the transcript stood in for the reviewer. A Process-deviation row records this on the board.
Tokens avoided and dollars avoided stay separate categories (spec section 7): there are none to report.
