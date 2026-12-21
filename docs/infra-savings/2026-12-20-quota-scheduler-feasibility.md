# Quota- and waste-aware scheduling (layer 6 of 6): step-zero feasibility

Written 2026-12-20, before any code. Spec: `docs/infra-savings/2026-12-20-net-new-layers-spec.md` section 6.
Survey: `docs/infra-savings/2026-12-20-net-new-layers-survey.md` sections 2 to 4. Labels in this file:
**observed** means a command or file read in this thread (with the source named); **inferred** means reasoned,
not checked; **not measured** means this thread could not measure it and says why.

Branch base when written: `origin/dev` `8d1c151`. Probes were run read-only through heavy-run `--local`
and print counts, ratios and rounded dollars only (no session id, path, prompt or response).

## 0. The answer in six lines

1. **Headroom is visible only in upstream response headers**, and no code path keeps them: `_forward` reads
   `request-id` and `retry-after` (the latter only for the Meta fallback) and then relays every non-hop-by-hop
   header to the caller; nothing is stored. A tracker needs a three-line feed in both `_forward` branches.
   That is decide-path ground (board rule 1), so it ships as a patch plus a cover note, not as an edit.
2. **The real ledger cannot measure the problem this layer addresses.** It holds tokens, timestamps and a
   status that is hard-coded to 200 (`cli/src/peek/emit.js:135`). It has no rate-limit event, no header and no
   text. Frequency of low headroom, of repetition and of continue-after-completion is **not measured**.
3. **Live traffic on this machine has not been transiting the gateway.** `~/.cheaper/gateway.log` (last write
   Aug 9, 25,358 lines) has zero `POST` lines to any model route. Shadow mode will collect nothing here
   until a client is pointed at the gateway. v1 therefore proves its logic with tests and fixtures and says so.
4. **Abort-and-retry loses money for almost every answer.** Re-reading the prompt on a retry costs a median
   of about 4.9k output-token equivalents against a median answer of 503 tokens (section 4). It can only pay
   on the thinnest tail, so v1 does not recommend it as a default action.
5. **`delay` cannot be reconciled with the 200 ms rule for an interactive request.** Consecutive in-session
   calls are a median 5.6 s apart and 27% are under 2 s apart (chained agent loop). So `delay` is allowed
   only for a request that is positively marked non-interactive. Nothing in this repo sends any such marker,
   or `x-cheaper-urgent`, today (observed by grep), so `delay` is unreachable in practice until a client does.
6. **v1 is observation plus pure decision functions**: a headroom tracker, `decide`, a two-signal waste
   detector, and shadow events under the layer name `quota`. It is not called by anything until the patch lands.

## 1. What the gateway can see upstream (observed)

Anthropic's rate-limit page (platform.claude.com/docs/en/api/rate-limits, "Response headers", read 2026-12-20)
lists exactly these, and the tracker reads exactly these:

| Header | Meaning |
|---|---|
| `retry-after` | seconds to wait; "not every 429 carries it; the spend-cap 429 never does" |
| `anthropic-ratelimit-requests-{limit,remaining,reset}` | request budget; reset is RFC 3339 |
| `anthropic-ratelimit-tokens-{limit,remaining,reset}` | the most restrictive token limit in effect |
| `anthropic-ratelimit-input-tokens-*`, `anthropic-ratelimit-output-tokens-*` | per direction; remaining is rounded to the nearest thousand |
| `anthropic-priority-*`, `anthropic-fast-*` | Priority Tier and fast mode; **not read in v1** |

Facts from the same page that shape the design (observed): limits are **per model row**, so Opus 5.5 and
Sonnet 5.5 draw from different pools and a cheaper model relieves the limiting pool only when it sits in a
different row; cache-read tokens do not count toward ITPM; OTPM counts only generated tokens; rate-limit errors
come in three flavours that need different handling (a per-minute limit, the monthly spend cap which has no
`retry-after`, and a ramp limit with `error.details.error_code` `ramp_limit_exceeded`). The Meta fallback's
`is_quota_signal` (`meta_gateway.py:225`) already treats a 429 with a short `retry-after` as a blip and one
with none or a long one as exhaustion; the scheduler uses the same reading and does not duplicate it.

**Not observed: which header family real traffic carries.** A Claude Code subscription session may report a
different family (some third-party writeups mention `anthropic-ratelimit-unified-*`; I have not seen it and the
tracker does not read it). The tracker therefore also counts the **names** (never the values) of every header
containing `ratelimit` or equal to `retry-after`, so a shadow run on real traffic answers the question.
Absent or unparseable headers give **unknown** headroom, and unknown headroom makes `decide` return `none`:
never "low", never "full".

### Where the headers are read today, and what is kept (observed, `app.py` on `8d1c151`)

| Place | What it does with upstream headers |
|---|---|
| `_forward` streaming branch, `app.py:1409-1455` | `usage["status"]`, `usage["request_id"]` via `_request_id(upstream)`; `resp_headers` copies every non-hop-by-hop header to the caller; `META_GW.is_quota_signal(status, headers)` reads `retry-after` only when a fallback is set |
| `_forward` buffered branch, `app.py:1457-1492` | the same three things |
| `usage` dict handed to `on_complete` | status, request id, message id, token counts, `shadow_terminate`; **no headers** |
| `_SseUsageSniffer._line`, `app.py:1301-1354` | the only place streamed text deltas are visible; `layers.new_sentinel()` hangs off it |
| event store (`store.py`, `emit.js`) | tokens, timestamps, session, provenance; no header, no text, no failure |

The feed therefore needs: after `usage["status"] = ...` in both branches, copy the allow-listed rate headers
into `usage["rate_headers"]` (a plain dict), and in `_SseUsageSniffer._line` pass each `text_delta` to a
second watcher beside the sentinel. Both are handler code. The patch is in the cover note.

## 2. What the ledger can and cannot say (observed, probe over `~/.cheaper/events`)

645,014 raw log lines fold to 180,903 rows: 137,755 Claude Code calls with provider-reported usage (the
population) and 43,148 Codex rows with estimated usage (excluded, as `scripts/traffic_analysis.py` does).

* **Status.** All 180,903 rows are `status` 200. This is the writer, not the network: `emit.js:135` writes
  `status: 200` for every row with the comment that a transcript only records calls that returned. So **the
  ledger can never show a 429 or 529**, and "zero non-2xx" says nothing about how often the limit is hit.
* **Headers, text and stop reasons.** None are stored. Repetition, continue-after-completion and rate-limit
  headroom are **not measured**, and I did not read raw session transcripts to fill the gap (the home
  secret-safe rule forbids generic readers on session history). The shadow events defined in the layer doc are
  how they get measured, once traffic reaches the gateway.
* **The gateway's own log** is not evidence either way: 25,358 lines, last write Aug 9, 2,174 `GET /peek`, 42
  `GET /healthz`, 11 `GET /dashboard`, no `POST /v1/messages`, no 4xx or 5xx on a model route. `~/.cheaper/
  metrics.db` is a 32 KB stub last written Aug 10 with no `layer_events` table, so the sentinel's shadow rows
  do not exist on this machine either.

## 3. Definitions for a streamed answer (design; the frequencies are not measured)

The two signals must be independent of each other and of the shipped sentinel
(`layers.ShadowSentinel`: a closing code fence plus a stable tail of low trigram novelty).

* **Repetition (signal R), a loop shape.** The tail of the answer is one block repeated back to back: a unit of
  at least 80 characters (whitespace-normalised) occurring at least three times in a row, covering at least
  400 characters, at the end of the text so far. Found with a prefix-function period test on the reversed
  tail, O(window). It is **not** trigram novelty, so it does not share a failure mode with the sentinel, and
  it does not fire on a table, a log listing or a list of similar rows, because rows differ.
* **Continuing after a completion signal (signal C), a position fact.** A sign-off phrase has been written
  ("let me know if", "hope this helps", "feel free to", "happy to help", "is there anything else") and at least
  600 further characters followed it. English only; a non-English sign-off is simply not seen (a false
  negative, which is the safe direction). It is not a code-fence test.
* **A loop that never signs off reports R only; a long answer with a mid-way "let me know" reports C only.**
  Neither alone reports `abort`. A stream that carried any block other than text or thinking (a `tool_use`
  block above all) is **skipped**: cutting one corrupts an agent step. Thinking deltas are not fed.

## 4. Premise check 1: an abort plus a retry pays for the first answer twice (observed numbers, one unverified fact)

Re-reading the prompt on a retry costs, expressed in output tokens at that call's own priced rates
(`tin x cache_read_rate / output_rate`, 136,840 priced calls): **median 4,933, p90 13,558, p99 18,625**.
Output answers in the same population (outlier rows removed, section 7): **median 503, p90 1,871, p99 6,638,
p99.9 14,587** tokens.
So an abort-and-retry recovers money only when the avoided tail is larger than about 5k tokens plus whatever
the retry regenerates, and fewer than 3% of calls produce even 4,000 output tokens. The half-answer already
generated is billed in any case. **Unverified:** whether the provider stops generating and billing at the
moment the client disconnects (the docs page I read does not say; `app.py` books what the provider had
reported at disconnect, `body_iter`'s `finally`). Adjacent identical-prompt pairs inside 300 s, the ledger's
only proxy for a re-issued request: **6 pairs in 137,755 calls**, [amount omitted] of first-call output. Not a retry rate
(the ledger records only calls that returned), a count of how many we can see.

A clean early close (end the stream with a synthesised `message_delta` and `message_stop`, no retry) avoids the
double payment but changes what the client sees. It is named in the cover note as the decide-path owner's call
and is not built.

## 5. Premise check 2: "switch to a cheaper model" is a routing decision

`decide` returns the action `downgrade` and a reason. It does not pick a model, imports nothing from
`router.py`, and the cover note tells the handler to resolve the target through the router's existing public
names (`router.TIERS`, `router.canonical_tier`, `router.rung_for`) and to apply it before `decide` is called, so
the router's own decision stays the only one. Effect on the limiting pool is real only across model rows
(section 1) and is not measured.

## 6. Premise check 3: delaying inside an interactive session costs latency the user sees

Gap between consecutive Claude Code calls in one session (137,488 gaps, observed): **p10 0.48 s, median 5.6 s,
p90 27.7 s; 27.2% under 2 s, 66.4% under 10 s**. These are chained agent calls, each waiting for the last, so a
delay is added to wall-clock time one for one. The spec's own non-negotiable is "no layer may raise p95
latency by more than 200 ms on the critical path", and a rate-limit reset is seconds to a minute. The two cannot
both hold for an interactive request. Resolution in `decide`: **`delay` is returned only for a request that is
positively marked `x-cheaper-background`, and never for one marked `x-cheaper-urgent`.** The default class is
interactive. `x-cheaper-urgent` is not sent by anything in `cli/src`, `cli/assets`, `cli/test`, `cli/scripts`
or `docs` (grep, with a positive control that found `x-cheaper-layers-off`), so the urgent guard protects no
real request yet.

## 7. Ceiling for the waste half (observed, with the outlier removed)

**The outlier first.** Six rows report exactly 1,000,000 output tokens, which no single answer is. All six are
dated 2025-12 (before any real segment), carry no cache read, and use haiku-4-5 and opus-4. They are inferred to be
placeholder or fixture rows (I did not look further), and are excluded by a cut at 128,000 output tokens; the
largest row under it is 52,215. The first probe's "[amount omitted], 1.7% of spend" included them and is withdrawn.

**The tail, observed, over the remaining 137,749 calls.** Output is 9.8% of the [amount omitted] priced spend ([amount omitted]).
Answers of at least 4,000 output tokens are 3,798 calls (2.76%), 21.7% of output tokens, [amount omitted]. At least 8,000:
881 calls (0.64%), 8.6% of output tokens, [amount omitted], which is **0.92% of total spend**. At least 16,000: 101 calls,
1.9% of output tokens, [amount omitted] (0.22% of spend). At least 32,000: 10 calls, [amount omitted]. None reaches 64,000. So even if every
token of every answer over 8,000 tokens were waste, which is impossible, a waste layer could touch under 1% of
spend. What is recoverable is only the share of those answers that loop; that share is **not measured**, and
the ceiling says it cannot be large.

## 8. Overlaps recorded (inferred, from the other dispatch surveys)

* shipped `budget` (`output_budget.py`): same slot (the last user turn). It skips any request with `tools` or a
  `tool_result` turn. The soft-stop stage uses the same skips and never stacks a second hint (section 5 of the
  layer doc).
* shipped `ShadowSentinel` (`layers.py`): watches one stream for a closing fence plus a stable tail. The waste
  detector uses different signals and is not a copy; both can run.
* `race` (sibling, 0 commits when read), later batches `short_answer` and `depth_limit`: all can reduce output
  tokens. Savings are logged under their own layer names and never blended.

## 9. What would change this conclusion

* Real traffic through the gateway with the header-name counter on: shows which rate-limit family exists. If it
  is `unified-*` only, the tracker needs a second parser.
* A measurement that the provider stops billing at disconnect, plus a share of answers over 8k tokens that
  carry both signals above 1%: only then is abort-without-retry worth a handler change.
* Any client sending `x-cheaper-background`: only then does `delay` have a reachable case.
