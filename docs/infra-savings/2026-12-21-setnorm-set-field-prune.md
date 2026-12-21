# field_prune (layer 5 of the set-normalization set): feasibility doc and a shadow-only library

Written 2026-12-21 (UTC) on `origin/dev`, branch `wt/field-prune`. Spec: `2026-12-21-setnorm-set-spec.md` section 5 (phase two,
section 7). Survey: `2026-12-21-setnorm-set-survey.md` section 5 item 5. Rules: `2026-12-21-setnorm-set-lane-rules.md`.
**observed** = read or run by this thread in this session. **relayed** = a sibling doc or the board says it and I did not
re-run it. **inferred** = reasoning I did not check. No raw transcript was read; the data below is this repo's own record.

## Verdict

**Not possible as specified. A shadow-only library ships; it wires nothing, `on` is clamped to `shadow`, and the layer stays off.**

1. **"The full result remains in the local cache" has no wire path.** The model talks to the harness, not the gateway, and the
   gateway runs no tool (observed on `origin/dev`: my `git grep -c -E 'subprocess|create_subprocess'` over
   `cli/assets/gateway/app` matched nothing; the control `^import json` matched 13 files). A pruned field cannot be asked for
   back. The only copy is the harness's own history.
2. **The mechanism that can be built is narrow.** The gateway sees the model's output only when the client re-sends it, so
   "referenced" is read from the NEXT request's assistant blocks. A result sits in the re-sent prefix, so the decision is taken
   once, when the result first appears in the LAST user message, and is memoized by (session, `tool_use_id`, content digest).
   That is what `field_prune.py` does, in shadow.
3. **The ceiling is small and its upper bound is loose (inferred, chain in section 5):** outside Bash and Read results, at most
   about 0.2% of input spend. Counting every large Bash result as a possible JSON object (`gh api`, `curl` and `cat file.json`
   all reach the model as Bash results) the bound is about 3%; the JSON-object share of Bash results is unmeasured, so the
   expected value is unknown and almost certainly far lower. Reach and price are the limit, not the unreferenced share (relayed:
   Bash 69% and Read 26% of large-result tokens; a result in history is billed at the cache-read rate). The verdict does not
   rest on this number: items 1, 4 and 5 stand without it.
4. **The reference proxy could not be validated from this repo's data.** A negative control (each result followed by another
   object's citations) produced as many late references as the real pairing (section 4.3). I do not report a false-negative
   rate. I report what is measured, what is constructed, and the shadow protocol that would measure it. The one rate the data
   supports is a floor: the proxy missed at least 4.1% of the pull-request fields the text clearly used (36 short-SHA quotes
   against 851 fields it counted as referenced, section 4.4). The control shows the proxy's FALSE-POSITIVE side, which is why
   the late-reference counts cannot be read as a loss.
5. **`on` is blocked, and I did not build it** (section 8): a decision lost on a restart or an eviction sends the original
   text, which fails the provider's prefix check on a thinking-checked model; there is no session header; no recovery path.

What it is good for: a way to learn, on real traffic and at no risk, whether any tool's results are mostly dead weight.

## What shipped

| File | What it is |
|---|---|
| `cli/assets/gateway/app/field_prune.py` | The pure library. `FieldPruner.observe(body, session=..., mode=...)` returns a `Report`; it never edits `body`, never raises, keeps hashes and counts only. |
| `cli/assets/gateway/tests/test_field_prune.py` | The library's tests, including the spec's own ("an unused field is omitted, a used field is kept"). |
| `scripts/field_prune_measure.py` | Read-only measurement: `capture` (gh api) and `measure` (shares, replay, control). |
| `cli/assets/gateway/tests/test_field_prune_measure.py` | Known-answer tests for the script. |
| `scripts/field_prune_mutants.py` | The mutation check: 26 one-line mutants, each must turn its named test red (section 11). |
| this doc | Premises, measurements, boundary, blockers, how to reproduce. |

Not done, on purpose: no `layer_kit.LAYERS` name, no `features.py` row, no `more_layers` stage, no `app.py` change (board hard
rule 1), no tagline or dashboard category. `mode_for` reads the same three switches itself, so the module works before and after
the registration commit (tested both ways).

## 1. Premises, one verdict each

| # | Premise (source) | Verdict | Evidence |
|---|---|---|---|
| 1 | Results hold fields the model has not accessed (spec 5.1) | **holds as an echo ceiling, for REST-shaped objects only** | 91% of PR-object bytes are neither named nor quoted in the repo's own citations (98% under a strict proxy); 65% of the bytes are URL-valued fields before any reference test (section 4). Not shown for any real tool or any model. |
| 2 | The gateway can track which fields the model referenced (spec 5.2) | **holds, through history only** | `on_complete(usage)` carries counts, not text (`more_layers.py:147-159`, read); the next request re-sends the assistant turn. References live in text, in `tool_use` inputs and in thinking text. A thinking block sent back with no text is a blind spot the provider's own rule creates: its prefix-checks page says to return each assistant turn exactly as received, empty thinking blocks included. |
| 3 | Tracking is per session (spec 5.2) | **holds only with a session id, which is absent** | `session = request.headers.get("x-session-id") or ""` (`app.py:1034`, `:1507`). My `git grep -i x-session-id` over `cli/src`, `cli/bin` and `cli/assets` outside tests matched three lines (a comment at `:496` and the two reads), so nothing here sends it (the board's external-memory row relays that 0 of 94 ledger rows carry one). The library no-ops on an empty session, as `delta_context` does (`no_session`). Whether Claude Code sends its own header is unverified. |
| 4 | Zero-access fields are omitted from the next result (spec 5.2) | **buildable in shadow, not safe** | One decision at first sight, memoized (section 2). Sections 4.3 and 4.4: a field can decide something without being quoted, and a quoted field can be missed. |
| 5 | The full result remains in the local cache (spec 5.2) | **fails** | No wire path (verdict item 1). Survey section 4 says the same for every set. Nothing here keeps a copy of a field name, a value or a text; state is tool names, session and tool-use ids, digests, 6-byte path hashes, sizes and counts. |
| 6 | Never pruned if the user marked the field required (spec 5.3) | **holds** | `CHEAPER_FIELD_PRUNE_REQUIRED="tool:path,path;other:path"` or the `required=` argument; a bare name protects every key of that name, a dotted path protects its subtree, `*` is every tool; a required descendant also protects its ancestors. "The user marks" has no UI: v1 is an operator setting. |
| 7 | A unit test: unused field omitted, used field kept (spec 5.3) | **built** | `test_an_unused_field_is_omitted_and_a_used_field_is_kept`. |
| 8 | All prunings are logged (spec 5.3) | **built as counts** | `COUNTERS` and one `LayerEvent` per decision, `applied=False`, an estimate only with its basis. No `record_event` ledger row: nothing is applied, and `tokens_avoided` would claim a saving that did not happen (the `budget` and `prefetch` precedent). |
| 9 | A result is part of the re-sent prefix, so the decision must be memoized per `tool_use_id` (survey 5) | **holds, and the id alone is not enough** | Prefix check page: the check fails when `system`, `tools` or an earlier message changes after Claude produced a block. Async tools may send several results under one id (handle-tool-calls page), so the key is (session, id, digest). A result first seen in history is never decided. |
| 10 | "Referenced" is a proxy; measure its false-negative rate (survey 5) | **not measurable from this repo's data** | Section 4.3: the negative control. What is measured instead: the proxy's blind spots by class (4.4) and the shadow protocol (6). |
| 11 | A thinking-checked model rejects a rewritten history (inherited) | **holds, relayed and read** | Prefix-checks page (read 2026-12-21): 400 on Fable 5.2, Mythos 5.1 and 5.2; "possible 400" on Fable 5.1, Opus 5.5, Sonnet 5.5, Haiku 5.5. Relayed (the `nonllm_compress` doc, `fe7e108`, on the remote branch `origin/wt/nonllm-compress` and not on `origin/dev`): 24,109 of 24,109 calls in the owner's 14-day sample ran on such a model. |
| 12 | p95 added under 200 ms (spec 8) | **holds on the replay** | 5.5 to 5.9 ms p95 per request with one assistant turn scanned and 8.9 to 9.3 ms with four, on a 31-request session of 19 KB results, with every tracked earlier result re-scanned (`FieldPruner.p95_ms`, `layer_kit.timed`). A unit test pins it below 200 ms on a 20 KB result. |

## 2. How one decision works (what `field_prune.py` does; each step has a test)

1. `observe(body, session=..., mode=...)` returns at once when the mode is `off` (the default), the body is not an Anthropic
   Messages request, or the session is empty. `on` is clamped to `shadow` and counted (`on_clamped`).
2. **Learn.** For each result it already tracks (7 per tool, 32 tools, 200 sessions at most) it reads up to 4 assistant turns that
   followed the result: text, the JSON of a `tool_use` input (an id carried into the next call is the commonest reference) and
   thinking text when there is any. A path counts as referenced when its key NAME is in that text (snake, camel and kebab are
   one phrase; keys under 3 characters never match) or its leaf VALUE is (strings of 4 or more characters, the first 40 for a
   string over 80; numbers; never `true`, `false` or `null`). A referenced path marks every ancestor.
3. **Decide, only for results in the LAST user message.** Eligible: a top-level JSON object in a `str` or one `text` block; no
   `is_error`, `status` or `toolset_name`; at most 256 KiB, 4,000 nodes and depth 8; the tool name known from the `tool_use`.
   A path is DEAD when it is present in at least 3 of the last 5 OBSERVED results of this tool in this session (observed: at
   least one assistant turn followed it) and referenced in none. A node is pruned only if it and every descendant in THIS result
   are dead, so a key never seen before keeps its parent. The required-field override wins over everything.
4. **Memoize** (session, `tool_use_id`, digest of the text) to the decision (path hashes and sizes). A resend, a client retry or
   a later turn is a memo hit and changes nothing. The memo holds 4,000 decisions; an eviction is counted (`memo.evicted`).
5. **Record.** Counters, and one `LayerEvent` with `applied=False`, the three sizes and an estimate only with its basis
   (`reserialized_minus_pruned_chars_over_3.5`, where 3.5 is `layer_kit.est_tokens`, "deliberately high").
6. **Late reference.** When a later turn references a path an earlier decision pruned, `late_ref.paths`, `late_ref.bytes` and
   `late_ref.decisions` count it, once per path per decision. In shadow nothing was removed, so this is the loss the layer would
   have caused, as far as the proxy can see it.

A result first seen in history is never decided, and never learned from: after a gateway restart a live session has no state
until three of its results have been observed. That is the safe direction (nothing is pruned on no evidence).

**Three sizes, always.** `orig` (the text as sent), `reser` (the same object re-serialized compactly, nothing removed) and
`pruned`. Only `reser` minus `pruned` is a saving. `gh api` returns compact JSON, so orig equals reser on every object measured
here; a tool that pretty-prints would show a minification gain that exists with no pruning at all and is not this layer's.

## 3. What was measured, and on what

- **Objects (observed).** `gh api` on `ownasquare/cheaper`, captured 2026-12-21 outside the repo: 31 pull-request objects
  (`repos/<r>/pulls/<n>`), 20 workflow-run objects and 6 check-run lists. A pull request is 48 top-level keys, 19.3 KB and
  about 357 nodes on average. These are the shapes a generic HTTP tool or a REST-wrapping tool server returns as the text of a
  `tool_result`; the provider docs say `content` is a string or text, image, document or search_result blocks, so a JSON object
  arrives as text (handle-tool-calls page). Whether any real tool server trims them is not measured.
- **Later assistant text (observed, and its limit).** For each object, a 200-character window around every citation of it in
  `docs/**` and in every commit message on the ref (`#<n>`, `pull/<n>`, its short SHA, its branch; a run's id). In this repo
  `git log origin/dev --format=%B` holds 404 `Co-Authored-By: Claude` trailer lines over 527 commits, so the text is largely
  assistant-written. It is text written to
  summarize an object for a human. It cannot contain a field a reader used silently, and one board row can name many objects, so a
  window may carry words about a neighbour. That is why section 4.3 has a control.
- **Replay (observed).** The real `FieldPruner` driven over the 31 pull requests in number order as one session of one tool, one
  request per result, each result followed by its citation text, with 1 and with 4 assistant turns scanned.
- **Control (observed).** The same replay with each result followed by the citations of the object 15 places along. Text about a
  different object can only match through a common word or a shared value.
- **Not used:** any transcript, any model call, the event store, a tool server, a provider. Nothing was sent anywhere.

## 4. Results (observed; corpus pinned to `origin/dev` `a1ea203`, 2,084,838 characters; objects captured 2026-12-21)

### 4.1 What the objects are made of, with no reference test at all

Share of each kind's bytes, by what the leaf IS (`scripts/field_prune_measure.py`, `structural`). Over all objects of the kind.

| Kind | Objects (cited) | Mean bytes | Mean nodes | URL-valued | identifier | flag or null | content |
|---|---|---|---|---|---|---|---|
| pull request | 31 (28) | 19,329 | 356.5 | 65.4% | 3.1% | 4.6% | 25.2% |
| workflow run | 20 (6) | 12,516 | 218.4 | 81.2% | 4.9% | 1.2% | 11.2% |
| check-run list | 6 (4) | 6,218 | 81.0 | 39.9% | 8.6% | 1.9% | 46.1% |

### 4.2 Bytes the repo's own text neither names nor quotes (cited objects only; bytes-weighted, then per-object median)

| Kind | name or value (the proxy) | name only | value only | strict |
|---|---|---|---|---|
| pull request (28) | 91.2% / 95.4% | 94.2% / 98.8% | 96.6% / 96.2% | 98.1% / 98.0% |
| workflow run (6) | 98.0% / 98.3% | 98.2% / 98.5% | 99.8% / 99.9% | 99.8% / 100.0% |
| check-run list (4) | 96.0% / 96.1% | 99.1% / 99.2% | 96.5% / 96.5% | 99.2% / 99.5% |

`strict` needs a key of 5 or more characters, a string of 8 or more and a number of 4 or more digits. An object nothing cites
(3 of 31 pull requests, 14 of 20 runs, 2 of 6 lists) is left out: no text means no evidence either way, not "all unreferenced".
**Reading it:** most of a REST object's bytes are never named or quoted in text written about it. That is the ceiling for
summary-style echo. It says nothing about silent use, and the proxy turns a coincidence into a reference (4.3), so the true
unreferenced share is at least what is shown, for echo, and unknown for use.

### 4.3 Replay of the real `FieldPruner`, and the negative control

31 pull requests in number order, one session, one tool. The first 3 results are learning (no evidence yet), then every result is
decided.

| | own citations, 1 turn | own, 4 turns | other object's citations, 1 turn | other, 4 turns |
|---|---|---|---|---|
| decisions that would prune | 28 | 28 | 28 | 28 |
| bytes that would be pruned (of 599,213) | 450,085 (75.1%) | 449,981 | 465,259 (77.6%) | 464,851 |
| decisions with at least one late reference | 15 (54%) | 20 (71%) | 16 (57%) | 21 (75%) |
| late-referenced paths | 49 | 92 | 85 | 155 |
| late-referenced bytes | 1,748 (0.39%) | 3,331 (0.74%) | 11,111 (2.4%) | 21,188 (4.6%) |
| p95 ms per request | 5.9 | 8.9 | 5.5 | 9.3 |

**The control is at least as high as the real pairing on every row.** Text about a different pull request "references" as many
pruned paths, because a path name can be an ordinary word (`labels`, `draft`, `archived`, `disabled` are among the most
frequent) and a value can be shared across objects (inferred for `base.label` and `head.label`, which I expect hold the same
owner and branch text on most pull requests; I did not open them). So these late-reference counts are NOT a loss rate and I do not
quote them as one. What the replay does show: the mechanism runs end to end on real shapes, it would remove 75% of the bytes
across the 31 results (83% of each result it decides on: 16,074 of 19,329 bytes on average, the figure section 5 uses), and a
name-or-value proxy cannot tell a reference from a coincidence on this corpus: the control is its false-positive side. The control is also
imperfect: one board row can name many pull requests, so "other" text may still describe the right object. I did not build a
cleaner one.

### 4.4 Where the proxy is blind (measured, then constructed)

- **Quoted in part.** On the 28 cited pull requests, 36 leaves hold a hex string whose first 7 characters appear in the cited
  text (a short SHA, the usual way a commit is named) and that the proxy still calls unreferenced, since it needs the whole
  value: 1.3 per cited pull request, 6,514 bytes in all. The 6 cited runs hold 12 and the 4 cited check lists 4. **A floor on the
  false-negative rate:** short-SHA quotes missed over the fields the proxy counted as referenced plus those misses, which is
  36 / (851 + 36) = **4.1%** on pull requests (runs 12 / (30 + 12) = 29%, check lists 4 / (17 + 4) = 19%). It is a floor because
  coincidences inflate the 851, and because it counts one class only. It is also selected upward: the citation windows were found
  partly by searching for the object's short SHA, so a short SHA is more likely to sit in them than another quoted field. (The
  same test on the date of an ISO timestamp found 127 on pull requests, but one date is on most lines of the corpus, so that
  count is mostly coincidence and is not used.)
- **Decided, never quoted (constructed, not a rate).** `test_a_field_used_to_branch_is_never_quoted_...`: a consumer decides
  "ready to merge" from `state`, `draft` and `mergeable_state`; the reply "PR 3 is called change-3 and is ready to merge" names
  none of them; the library prunes all three; flipping any one flips the answer; the pruned copy cannot be asked (`KeyError`).
  This proves the class exists on a real shape. It does not say how often a model does it.
- **Not countable here:** a reference only in thinking text (empty when sent back empty; counted as `obs.thinking_empty`
  so a shadow run can say how often the proxy was blind), a paraphrase ("merged two days ago"), and a field used to compute
  something that is then quoted.

## 5. The ceiling, as a chain (tightest link first)

| Link | Value | Source |
|---|---|---|
| **Reach, outside Bash and Read**: large results of any other tool, as a share of billed prompt tokens | **at most 0.29%** (5% of 5.8%) | **relayed**: the `nonllm_compress` doc (`fe7e108`, on the remote branch `origin/wt/nonllm-compress`, not on `origin/dev`): large results (4,000+ characters) re-sent in history are at most 5.8% of billed prompt tokens; by tool Bash 69%, Read 26%, all others under 5% together. Its sampler read raw transcripts; I did not. **Results under 4,000 characters are outside this figure**, and the JSON-object share of "others" is unmeasured (the event store holds no tool name). |
| **Reach, Bash** | **at most 4.0%** (69% of 5.8%) | same source. A Bash result can be one JSON object (`gh api`, `curl`, `npm view --json`, and `cat file.json`, which is a file read under another name). This repo's own fixtures are `gh api` output. The share of Bash results that parse as one object is **unmeasured**. |
| **Unreferenced** share of a REST object | up to 91% (bytes-weighted, section 4.2) | observed; an echo ceiling |
| **Price**: a result in history is billed at the cache-read rate | a history token costs about 0.78 of an average input token | **relayed**: cache reads are 98.2% of input tokens and 76.3% of input spend (board; step-one report) |
| Chain, outside Bash and Read | 0.29% x 0.91 x 0.78 = **about 0.2% of input spend** | **inferred**; it assumes every such result is a REST-shaped object and nothing goes wrong |
| Chain, with Bash | (0.29% + 4.0%) x 0.91 x 0.78 = **about 3% of input spend** | **inferred**; it assumes EVERY large Bash result is one JSON object, which is far from true, so this is a loose bound and its expected value is unknown |

So the bound is about 0.2% outside Bash and Read and about 3% if all of Bash were in play, and the second number is not a
forecast. The verdict does not depend on either: no recovery path, an unvalidated proxy, the harm arithmetic below and the
durability blocker in section 8 each stand alone.

**What harm costs.** Rates are the repo's (`pricing.py:983-986`: cache read 0.1x, 5-minute write 1.25x of the input rate). Let
T be the tokens one decision removes (16,074 bytes on average in the replay, which is 4,592 at `layer_kit.est_tokens`'
3.5 characters per token; the real count is lower), R the later requests that re-send the result, C the context (339,495 tokens
per call, relayed from board row 76) and M the tokens after the result.

- Saving per decision: `S = T x (1.25 + 0.1 R)`.
- One wrong prune that makes the model fetch again: `0.1 C + T_full x (1.25 + 0.1 R)` (re-read the context, then carry the whole
  result, 5,523 tokens here, in history). Output tokens, latency and re-run thinking are left out, so this understates.
- One lost memo (restart or eviction, the original text is sent): `1.15 M`, a full cache rewrite of everything after the result.

| R (later requests) | S | one re-call | re-call rate that cancels S | one lost memo (M = C/2) | lost memos that cancel S |
|---|---|---|---|---|---|
| 20 | 14,924 | 51,900 | **29% of decisions** | 195,210 | 1 per 13 decisions |
| 100 | 51,660 | 96,084 | 54% of decisions | 195,210 | 1 per 3.8 decisions |

The figures are inferred from the formulas, not measured. They say how little error the layer can afford: a model that needs
a cut field in 3 results of 10 makes it a net loss before any quality effect, and a lost memo costs more than a dozen decisions earn.

## 6. False negatives, by class, and how to measure what this doc cannot

| Class | Meaning | Here | A shadow run sees it as |
|---|---|---|---|
| cited later | a pruned path is named or quoted by a later turn | counted in 4.3, **not interpretable** (the control) | `late_ref.paths`, `late_ref.decisions` |
| quoted in part | a short SHA or a date is quoted, the whole value is not | 36 short-SHA quotes on 28 pull requests: a **floor of 4.1%** of the fields the text clearly used (4.4) | **not counted**: a blind spot of the proxy, listed so nobody trusts a zero |
| decided, never quoted | the field is used to branch, compare or aggregate | constructed existence proof (4.4) | `reissue.after_prune`: the same call made again after a would-prune decision |
| prediction error | a field nobody needed in the last 5 results is needed in this one | mixed into "cited later" | `late_ref.*` |
| thinking only | the reference is in thinking, which may be sent back empty | not measurable | `obs.thinking_empty` counts the turns where the proxy was blind |
| paraphrase | "merged two days ago" for a timestamp | not measurable | none |

Shadow protocol, in order, none of it done here: (1) the registration commit and a `more_layers` stage that only calls
`observe` (separate small PRs, board rule); (2) a session id on the wire, since the library no-ops without one; (3) a few weeks on
real sessions with `CHEAPER_LAYER_FIELD_PRUNE=shadow`, reading `summary()` per tool: `decisions.would_prune`, `bytes.would_prune`,
`late_ref.decisions`, `reissue.after_prune`, `obs.thinking_empty`, `memo.evicted`; (4) a coincidence control inside the shadow
(score each would-prune path against another session's text, as 4.3 does offline), not built; (5) only then a randomized
holdout with the re-issue rate and tool-error rate as outcomes, which needs the handler seam and the decide-path owner.

## 7. Boundary against the layers that also touch a tool result

Each row says what decides the cut, what is cut, and what a model could do about it. "Code" is what I read, 2026-12-21 after
the app restart; none of the five siblings below has a module on `origin/dev` (my `git ls-tree` of `cli/assets/gateway/app` at
`a1ea203` shows none of `tool_compress`, `schema_delta`, `elision`, `tool_result_cache`, `field_prune`; control: `layer_kit.py`
is listed). The open pull requests at that time (#25 and #27 to #33, read by title only) include none of the five; #33
`diff_context` rewrites a repeated Read result with a line diff, so it is a sixth rewriter of tool-result text with the same
one-rewriter hazard below, for a JSON file read through Read.

| Layer (spec) | Decides by | Cuts | Recoverable by the model | Code, read-only |
|---|---|---|---|---|
| `tool_compress` (const-prop set, 4) | the result's TYPE and size, no history: long list to first N and last M, large object to its keys plus a size note, log to error lines; under 200 tokens skipped | part of one result | no (the survey says so) | worktree `cp-tool-compress-8eea10`: 0 commits |
| `schema_delta` (dead-branch set, 6) | a REPEATED SHAPE seen earlier in the request | the key list, values untouched, by reference to the earlier copy | yes: the earlier schema is in the same request | worktree `layer-schema-delta-377979`: one untracked `schema_delta.py`, unread |
| `elide` / `elision` (unique set, 4) | a predicted CALL | a whole call (the predicted result is injected) | no; harness-side in the survey | no module |
| `tool-result-reuse` (second wave, board row 68) | a BYTE-IDENTICAL result seen before | a whole result, replaced by a reference | yes: the first copy is in history | worktree `layer-tool-result-reuse-6d8d19`: one local commit `8ce66b1`, `tool_result_cache.py` 563 lines, its message says "not yet run" |
| `result_fingerprint` (import-prune set, 5) | the request's key | a whole upstream call (a response cache) | n/a | boundary doc landed; no code |
| `pre_inject` (ast-diff set, 6) | a predicted NEXT result | adds, does not cut | n/a | worktree `layer-pre-inject-dd5eaf`: a docs commit and untracked code |
| **`field_prune`** | **an observed reference, per tool and per session** | **named fields inside one JSON object result, at any depth** | **no** | this PR |

Why it is not `tool_compress`: that layer never looks at what the model did with an earlier result and cuts by shape, so its
loss is the same on every result of a type; this one cuts by history, so its loss depends on what a model happened to quote.
Why it is not `elide`: nothing is predicted or skipped, the call still runs and the result still arrives. They share one
hazard: **a result has one rewriter.** If `tool_compress` ("a large object to keys and a size note") and `field_prune` both
land and both apply to a JSON object, they must not rewrite in sequence, because a memo keyed on the digest of the original
text would then be keyed on text the second layer never saw. Which one owns JSON objects is for the dispatcher and the owner
to decide; I have not decided it and neither module is wired.

## 8. What `on` would need (blockers; none built)

1. **A durable decision.** Without it, a restart or an eviction sends the original text for a result the model has already
   thought about. The provider's prefix-checks page says a block fails when `system`, `tools` or an earlier message changed after
   Claude produced it, and the result is a 400 on Fable 5.2 and Mythos and possibly a 400 on the 5.5 models. The memo is in process memory,
   bounded, and an eviction is only counted. Persisting path hashes and ids is the owner's question on prompts on disk.
2. **A session id** on every request (absent today, section 1 row 3).
3. **A re-issue is served in full** and the tool is switched off for the session (the `nonllm_compress` doc's rule 6). Without
   it a cut field that is needed is cut again on the second fetch.
4. **An allowlist of read-only tools by name, never by content.** Eligibility here is by content, so a Bash result that parses
   as one object qualifies, and `cat some.json` through Bash is a file read under another name: pruning it breaks a later
   exact-match edit of that file. Bash, Read and every tool that returns file contents stay off the list.
5. **Stand down** when `context_management` is on the body (the provider-native trim owns old results; `more_layers.py` does
   the same), and for a non-Anthropic family.
6. **The `app.py` seam and a `more_layers` stage** (board hard rule 1), as a patch and a cover note.
7. **A quality measure.** The proxy's miss rate needs a holdout (section 6), not text matching.

## 9. Not measured

Any model's references (nothing here called a model); any real tool server's output shape or whether it trims; the share of
traffic that is a JSON-object result (the event store holds no tool name, and I read no transcript); the proxy's true
false-negative rate; the date-prefix class; thinking-only references; paraphrase; dollars (no price was applied to a decision);
a request to a provider (nothing was sent, so the prefix-check behaviour is read from its page, not observed); the code of the
five siblings (state only). Python 3.9.6, the interpreter on the FMP host, ran one scripted session of the library
(five requests, the same pruned set and sizes as Python 3.11.0 here), not the pytest suite, which that host cannot run.

## 10. Reproduce, tests, what it affects

- Capture, outside the repo (the objects carry logins and URLs): `python3 scripts/field_prune_measure.py capture --out <DIR>
  --repo ownasquare/cheaper --limit 60 --runs 20` (needs `gh` signed in). Measure:
  `python3 scripts/field_prune_measure.py measure --in <DIR> --repo-dir . --ref <GIT-SHA> --json <FILE>`. The numbers above
  are for objects captured 2026-12-21 and `--ref a1ea2039ee3818861ba5cad2a545ab91064ff07a`; a later ref changes the corpus.
- Tests: `cli/assets/gateway/tests/test_field_prune.py` and `test_field_prune_measure.py`, through heavy-run `--local`
  (remote hosts have no pytest; the FMP host runs Python 3.9.6). Results and the mutation check are in section 11.
- Affects: nothing. No existing file is edited. `field_prune.py` imports `layer_kit` (`MODES`, `ENV_PREFIX`, `ENV_DISABLE_ALL`,
  `KILL_HEADER`, `header`, `is_anthropic_messages`, `last_user_index`, `timed`, `p95`, `emit`, `LayerEvent`, `est_tokens`) and
  `layers.Counters`; nothing imports it. The registration commit (`layer_kit.LAYERS`, a `features.py` row with `wired=False`)
  is not part of this PR: a bare `LAYERS` append breaks pinned tests (`test_layer_kit.py:30-31`, `test_features.py:53`,
  `test_layers_endpoint.py:61`, reported by sibling rows), so it should be made registry-derived by whoever lands the first
  of the six names.

## 11. Tests and the mutation check (observed; heavy-run `--local`, Python 3.11.0, 2026-12-21)

- `test_field_prune.py`: **69 passed**. `test_field_prune_measure.py`: **12 passed**. Not run: the rest of the gateway suite (no
  existing file was edited and nothing imports the two new modules), the Node suite, Playwright, CI on this branch (section 12).
- **What the first run found.** Two test bugs (a fixture that was a memo hit, so it decided nothing; a 15 KB latency fixture
  that was under 15 KB) and **one defect in the library**: a request that did not carry a tracked result (a sub-agent sharing the
  session id with a shorter history, or history the client had compacted) permanently ended that result's tracking, so a later
  reference to a pruned field was never counted. Now such a result is skipped and counted (`obs.result_absent`), with a test
  and a mutant for it.
- **Mutation check** (`scripts/field_prune_mutants.py`, one heavy-run command): it copies the sources to a temp tree, breaks one
  line, runs the owning test file and requires the NAMED test to go red. Last run at code commit `d88d688` (docs-only commits
  follow it): baseline 69 and 12 passed, **26 of 26 killed by their named test**, 19 on
  `field_prune.py` (the minimum-results count, the required override, the all-descendants rule, the memo lookup, a result first
  seen in history, the late-reference count, a boolean matching by value, a short key matching by name, error and status
  results, `on` not clamped, an empty session, the re-issue count, the session bound, the digest in the memo key, an
  unobserved result counting, thinking text, `tool_use` input, a referenced path being dead, an absent result ending tracking)
  and 7 on the script (a descendant counted twice, the short-SHA needle, window merging, the control offset, URL bytes filed as
  content, the short-SHA miss, the referenced-leaf count behind the floor).
- **One equivalent mutant, not counted.** Removing the early return `if len(obs) < self.min_obs:` survived (the first run had it
  as L01). The per-path test below it, `n >= self.min_obs`, enforces the same bound, so no test can tell them apart. L01 now
  mutates that per-path count instead, and `test_a_path_seen_in_fewer_than_min_obs_results_is_never_pruned` kills it.
- **Python 3.9.6** (the FMP host, which cannot run pytest) ran one scripted session of the library with the same pruned set and
  sizes as 3.11.0. The suite itself has not run on 3.9.

## 12. Status of this change

Code, tests and this doc are on branch `wt/field-prune`; the PR is not merged by this thread. Nothing from this lane is on
`origin/dev` except the board row.

**Lane step 5(d) is not done, on purpose:** no `layer_kit.LAYERS` name and no `features.py` row (`wired=False`). This lane's
brief says the layer is phase two and "wires nothing", and registering a module nothing calls adds a switch that does nothing.
A bare `LAYERS` append also breaks three pinned tests (relayed by sibling rows and the survey, not re-run here), and the
`session-tool-share` branch already edits those same tests (observed in its worktree diff). `mode_for` works with and without
the name, and a test pins both. Whoever lands the first name should make the pinned tests registry-derived.

Decisions that belong to the owner or the decide-path owner (sections 7 and 8): who owns JSON-object results (`tool_compress`
or `field_prune`), whether decision hashes may be persisted, whether a session id should be required on the wire, and whether
to run the shadow protocol in section 6 at all, given the bound in section 5.
