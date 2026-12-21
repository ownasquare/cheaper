# Local query rewriting: step zero, feasibility and ceiling

Layer 1 of the six net-new layers (spec section 1, `2026-12-20-net-new-layers-spec.md`). Written
before the layer's behaviour was settled, from the code and the ledger. Labels: **observed** is
something I read or ran and can point at; **inferred** is reasoning from it; **unverified** is
neither. Section 6 holds the measured ceiling and the verdict.

## 1. Where the layer plugs in (observed)

- `messages()` in `app.py` runs `decide`, then `layers.apply_request` (trim), then
  `more_layers.apply_more`, then `json.dumps(up_body)` and `_forward`. The edited body is
  `up_body`; `body` is never rebound, so the Meta quota fallback and the learning store keep reading
  the client's own request. That already gives the spec's "the original is kept" for every consumer
  but the provider call.
- `apply_more(body, headers, *, req_headers, session, model, record_event, family, env)` returns
  `(body, headers, on_complete)` and returns the caller's own objects for any family but `anthropic`
  and for a non-dict body. `req_headers` is the ORIGINAL `request.headers`, which is where
  `x-cheaper-literal` and `x-cheaper-layers-off` live (`_fwd_headers` strips every `x-cheaper-*`).
- `layer_kit.layer_mode` is `off` for any name not in `layer_kit.LAYERS`, so the layer is invisible
  until the wiring change adds `rewrite` there. `features.py` is the admin switchboard; a row needs
  `wired=True` before a switch for it does anything.
- No local model runtime, no embedding store and no tokenizer are in the gateway (the six-layer
  feasibility doc lists the same gaps). Version 1 is therefore the spec's fallback, a deterministic
  rule-based compressor. The model-backed rewrite is **phase two**: it needs a runtime, an eval of
  rewrite quality, and the owner's decision on shipping model weights. This change adds no dependency.

## 2. Where the user's own text sits in the request (observed)

- `messages[].content` is a string or a list of blocks. The user's words are the `text` blocks (or the
  bare string) of `role: "user"` messages.
- In the same user message sit blocks that are not the user's words: `tool_result` (file reads,
  command output), images, and harness-written `text` blocks (`<system-reminder>`, command
  wrappers, hook output, a compaction summary). On the 6 newest transcripts (first 4,000 lines each,
  structure counts only) 432 user records held 424 `tool_result` blocks and 2 `text` blocks, plus 6
  bare strings: about 2% of user records carry any text a person wrote.
- So the layer reads only user-role `text` blocks and skips any block carrying a harness marker. It
  never parses a `tool_result`. The system prompt and `tools` are not touched.
- Sub-agent requests are user-role text too: the first message of a sub-agent call is a prompt a
  parent model wrote. The gateway cannot tell it from a person's, and 50.06% of calls in the ledger
  are sub-agent calls, so the census reports the two apart.

## 3. What the ledger can and cannot say (observed)

`scripts/traffic_analysis.py` on the real ledger (`~/.cheaper/events`, run 2026-12-21): 137,755
Claude Code calls, 645,014 log lines folded to 180,903 rows.

| | |
|---|---|
| cache reads, share of input tokens | 98.18% |
| cache reads, share of input spend | 76.2% (writes 23.5%, fresh 0.3%) |
| mean prompt per call | 339,495 tokens (p50 256,128; p90 686,644) |
| calls per session | median 203 (p90 1,201) |
| later calls that read at least 1,000 cached tokens | 99.4% |
| later calls that follow a gap over 5 minutes | 0.85% of 137,488 |

The ledger holds tokens, never content (`store.py`; `emit.js` `assertPrivacySafe`), so it **cannot say
how many user turns pass the 200-token floor or how much a compressor could remove**. The only
local record of the text is the Claude Code transcript. Section 6 reports a census taken from it
with a counts-only reader (`scripts/rewrite_ceiling.py`) that cannot emit what it read; its own tests
plant a sentinel and fail if it escapes.

## 4. Rules from the survey that decide the design

- **Prefix stability (survey rule 1).** The client re-sends its original history every call, and the
  provider caches by prefix. A turn rewritten once and sent as the original later moves every token
  after it from a 0.1x read to a 1.25x write. Also, `layers.py` records that a changed earlier
  message after a thinking block can fail the preserved-thinking prefix check. Design: a turn is
  **decided only while it is the tail of the request**; later calls **replay only decisions recorded
  as applied**; the compressor is a pure function, so a replay is byte-identical; the record is a
  0600 file of 16-byte digests so a gateway restart does not forget. An undecided older turn is
  never touched.
- **Session identity.** `session` is the `x-session-id` header. Claude Code and Codex do not send it
  (`docs/savings-tagline/2026-08-06-cheaper-savings-tagline.md`, "Known follow-ups"), and `hoist` and
  `delta` stand down on `no_session`. This layer keys on a digest of the first user message of the
  original body when the header is absent. **Unverified:** how many real gateway requests carry the
  header today.
- **Net accounting (survey rule 2).** Removed text is valued at the rate of the cache region it falls in
  (read 0.1x, write 1.25x, fresh 1x); a suspected prefix break on an applied call is charged 1.15x the
  tokens that should have been read, so a net loss lands in `tokens_spent`.

## 5. Break-even: one prefix miss against one rewritten turn (observed inputs, inferred arithmetic)

A miss moves the tokens after the changed turn from a 0.1x read to a 1.25x write: 1.15x the prefix.
A rewritten turn that removes D tokens saves D x (1.25 + 0.1 x n) over the n later calls of its thread.

- From the ledger alone: at the median prompt (256,128 tokens) one miss costs about 294,500 fresh-input
  equivalents. At the median 203 calls per session, a turn that loses 50 tokens saves about 1,080. One miss
  cancels about 270 such turns.
- From the transcripts (section 6): mean prefix at the applied blocks 492,635 tokens, so one miss costs
  about 566,500; the mean lifetime value of an applied block is 20,798; **one miss cancels about 27 applied
  blocks.** The layer pays only if it essentially never moves a cached prefix, which is why the design has
  one rule (decide at the tail, replay only what was applied, keep the record in a file).

## 6. Measured ceiling (observed: first run of `scripts/rewrite_ceiling.py`, rules `r1`, 2026-12-21)

2,996 transcript files, 374,372 unique calls (468,323 duplicate records from resumed sessions skipped, 1
parse error). Token counts are chars/4 estimates; the spend side is the transcripts' own provider usage.

| | main thread | sub-agent prompts |
|---|---|---|
| user text blocks | 5,596 | 1,368 |
| at or over the 200-token floor | 986 | 1,065 |
| text in those blocks, est. tokens | 1,145,820 | 1,741,896 |

Over the floor, block size is p50 964 tokens, p90 2,168, p99 7,562, max 68,530. What `compress` did with
the 2,051 blocks: **14 changed**, 1,504 negligible (under 8 tokens or 2% to gain), **532 refused by the
survival check** (26%), 1 too long. All 14 changed blocks were main-thread (23,219 to 14,494 est. tokens;
per block p50 5.5%, p90 66.8%). **Over all qualifying text the saving is 0.3%.** The rules that fired:
`I want you to` 7, `obviously` 4, `basically` 2, `has the ability to` 2, `quite`, `simply`, `very` once each.

Lifetime value of the 14 (written once at 1.25x, read at 0.1x for every later call of the thread, median
219 later calls): **291,175 fresh-input equivalents, 0.0013% of the 22.55 billion the same threads spent
on input.**

## 7. Verdict

**The ceiling of a rule-based rewrite on this traffic is near zero, and the layer stays off.** Real
prompts rarely contain the filler the rules remove; sub-agent prompts, half the qualifying text, are
model-written and tighter still (none changed). The saving cannot repay a single prefix miss.

- **Explained after the first run (observed, then inferred):** the survival check was refusing my own rule. A
  "tidy spacing before punctuation" rule turned `r.status !== 200` into `r.status!== 200` in prose lines that
  mention code, and the check refused the whole block (fact `tokens`). Observed: a 300-file sample census (rules as
  first landed) over 150 qualifying blocks gave 142 negligible, 8 refused (all `tokens`) and 0 changed; the
  same 8 refusals and the `!==` merges appear on this repo's own docs (1,419 blocks: 8 refused, 9 changed), and
  after the spacing and `!!`/`??` rules were removed the docs corpus gave 0 refused, 9 changed. **Inferred, not
  re-measured:** that the same rule caused the 532 refusals (26%) in the full census. How much the fixed rules
  would now change in those blocks is unmeasured: the full re-run was stopped by the heavy-run pressure guard
  (exit 70) and is queued again. Until then 14 changed blocks is the figure for the first rules, and the
  verdict below rests on it plus the break-even, not on a measured upper bound.
- **Unverified:** rewrite quality (no answer-quality measure exists); how many real requests carry
  `x-session-id`; behaviour on a live gateway; one user's transcripts only, Claude Code only.
- **Phase two, not built:** a model-backed rewrite would compress prose harder but changes meaning more,
  needs a runtime and an eval, and faces the same break-even.
- **Decision for the owner:** whether to wire the layer at all. The wiring is not written: one
  `layer_kit.LAYERS` name, one `features.py` row and one stage at the front of `apply_more`.
