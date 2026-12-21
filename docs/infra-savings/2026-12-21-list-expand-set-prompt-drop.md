# Layer 5 of the list-expand set: predictive system-prompt segment dropping (`prompt_drop`), phase two

Spec: section 5 of `2026-12-21-list-expand-set-spec.md` (owner text). Survey: `2026-12-21-list-expand-set-survey.md`, sections 3, 4 and 6.
Written 2026-12-21 against `origin/dev` `cb16da4` (re-fetched before the PR). Asked for: a feasibility doc and a shadow-only library;
nothing wired, no handler edited.

Labels: **observed** = read or run this session (file, line, command or page named). **relayed** = a sibling doc or the board says it
and I did not re-derive it. **inferred** = reasoning, no control run. **unverified** = not checked. No session transcript was read.
Live traffic enters only as counts from `2026-12-21-step-one-traffic-measurement.md` and `2026-12-21-template-select.md` (relayed) and
one re-run of the read-only sign script (section 8). Every fixture in the tests is synthetic and says nothing about a real prompt.

## 1. Verdict (the page to read)

**Do not wire it and do not register it.** The spec's design, dropping segments with zero relevance in the last N turns for the
current request, can be made neither safe nor profitable on this wire. A small shadow library is delivered and wired to nothing: with no
segment declared droppable (the only state any client can produce today) every plan it returns is `none`.

1. **There is nothing on the wire to drop.** A `system` value is a string or a list of blocks. No delimiter exists inside a block and no
   "required" marker exists anywhere (section 3.2). The honest default is the fail-closed one, everything is required unless a caller
   names a segment droppable, and then the set the spec would drop is empty by construction.
2. **The only legal form is not the spec's form.** `system` is the head of the cached prefix and, once a thinking block is in the
   history, a changed `system` fails the provider's prefix check (read this session, section 3.3). A drop can be legal and positive only if
   it is a pure function of the ORIGINAL `system`, decided on the first call and replayed unchanged for the whole session. That
   decision cannot use "the last N turns": it has none yet. It needs evidence from earlier sessions, and for a 2% bound on how often the
   segment mattered that is at least 133 sessions with no use of it (section 3.5).
3. **Relevance has no usage signal.** The gateway sees counts, never the reply. A vocabulary overlap says a segment was mentioned, not
   that it was needed, and a prohibition or a protocol is silent until the moment it matters. In the tests the safety section of the
   fixture scores zero for a whole window and is exactly what a zero-relevance rule would drop first.
4. **The money is small and flips sign.** 0.216% of spend per 1,000 head tokens removed, pinned from call 1 (`template_select`'s
   figure, reproduced by re-running its sign script, section 8); a mid-session drop of 1,000 tokens needs 2,934 more calls to repay its rewrite against a median
   session of 203; a pin of 1,000 tokens survives a restore at call 100 only if it happens in 7.0% of sessions or fewer.
5. **"The full prompt remains available for retry" is true and inert.** The client re-sends the whole `system` on every request, so the
   original is always there; but nothing the gateway observes says that a dropped segment was needed, so no retry is ever triggered
   (section 3.6).

What I recommend: accept the verdict and keep the library only as a measuring device; fold the head-side scorers of the sibling
layers into it (decision 3); and, if the owner wants the one number nobody has, wire it as an observer for a week (decision 4). The
real saving, if there is one, is a pinned, human-approved variant of a block, which is `template_select`'s head slot and needs no
relevance tracking at all.

## 2. A verdict per premise

| # | Premise (spec or survey) | Verdict | Where |
|---|---|---|---|
| 1 | A system prompt has segments | **Fails as a wire fact.** Holds as a heuristic inside one block (headings, top-level tags), and a heuristic is all a segment can be | 3.1 |
| 2 | The user can mark a segment required | **Fails.** No marker exists in code on `origin/dev`; `x-cheaper-literal` exists only on the unmerged `relevance_decay` branch. Inverted: everything is required until declared droppable | 3.2 |
| 3 | A drop is a per-request decision | **Fails.** It rewrites the cached prefix, and after a thinking block it fails the provider's prefix check. Only a session-pinned drop, decided on call 1, is legal | 3.3 |
| 4 | It is worth the tokens | **Small, and negative mid-session.** 0.216% of spend per 1,000 tokens at best; about 200 tokens of the head are Cheaper's own, and they are not in `system` | 3.4 |
| 5 | Relevance can be tracked across turns | **Holds mechanically, means little.** Built and tested; it measures a mention, not a need, and is blind to the prohibitions and protocols that matter most | 3.5 |
| 6 | "The last N turns of the current task class" | **Needs a repair.** A tool-result request has no user text and classifies as `default`, so most requests of an agent loop carry no class; the library carries the last human turn's class forward | 3.5 |
| 7 | The full prompt remains available for retry | **True and inert.** The client re-sends it every request; no signal triggers a retry. The gateway's one retry (`cascade`) is opt-in, non-streaming and tool-free | 3.6 |
| 8 | A drop can be a `template_select` variant | **Partly.** A sub-block drop is a non-empty shorter text and the real registry accepts it once approved; a whole-block drop is an empty text and the real registry refuses it | 3.7 |
| 9 | Per-request or per-session kill switch, p95 under 200 ms | **Built and tested.** Env, global switch, `x-cheaper-layers-off`, `x-cheaper-literal`; p95 in section 7 | 4, 7 |

## 3. Evidence

### 3.1 Segmentation

Observed: `cache_prefix.analyze` yields one segment per `system` block, or one for a string (`cache_prefix.py:172-180`), and those are
the units the shipped layers already use. Nothing in `app/` writes inside a block. My grep for `"system"` over
`cli/assets/gateway/app/*.py` on `origin/dev` printed four modules: `cache_prefix.py` (adds `cache_control`, text unchanged),
`decompose.py:200,257,288` (copies the caller's value into sub-requests), `router.py:543` (reads it) and `template_select.py` (a
registry-approved swap of one block, section 3.7). Its control, `x-cheaper-layers-off` over the same tree, matched `cascade.py`,
`decompose.py`, `delta_context.py` and others.

Inside a block the library splits at markdown headings (levels 1 to 3) and top-level XML tags, never inside a fenced code block or an
open tag. A piece closes at the first section start at least 800 characters after it began, so a short section runs on into the next,
and the pieces concatenate back to the block exactly (a property test over five texts and four sizes). That is a guess about an author's
habits, and the tracker keys on it: a harness that writes its prompt as one paragraph yields one segment and the layer is inert.
**Not measured:** how many segments a real prompt has, or how big they are. The store holds no content and no transcript was read; the
first logged call of any session is at least 67,254 tokens, which bounds the whole head from above and says nothing else (relayed).
That is the first of the two numbers the library would measure in shadow.

### 3.2 "Required"

My `git grep` for `x-cheaper-droppable` and `x-cheaper-compressible` over `cli` and `docs` on `origin/dev` `fca9741` printed nothing.
`x-cheaper-literal` printed nothing on `origin/dev` and matches `relevance_decay.py:38` (`LITERAL_HEADER`) on the unmerged branch of
PR #28. So "segments the user has marked as required" has no implementation anywhere.

The library inverts it. A segment is droppable only if its 12-hex digest is named, by argument or by the proposed header
`x-cheaper-droppable` (read from the request headers, because `_fwd_headers` strips `x-cheaper-*`; relayed, survey section 3). A block
that carries the client's own `cache_control` is never droppable, even when named. A request carrying `x-cheaper-literal` is skipped
whole. PR #45 (`prompt_compress`) proposes `x-cheaper-compressible` for the same job; one marker for both is decision 2.

### 3.3 What the provider documents say (read 2026-12-21 through the docs tool)

- **Preserved-thinking prefix checks (read in full).** A request that sends thinking blocks back to a model with preserved thinking
  fails the check if `system`, `tools` or an earlier message changed after the block was produced. By model: a 400 on Fable 5.2, Mythos
  5.2 and Mythos 5.1; a possible 400, or the stale thinking reaching the model and being billed, on Fable 5.1, Opus 5.5, Sonnet 5.5 and
  Haiku 5.5. The check compares parsed content: `cache_control`, key order, `model`, `effort` and `max_tokens` do not count, one word of
  a tool description does. The page's own rule is to build `system` once per conversation and send that copy every time.
- **Prompt caching (search snippets only, not the full page).** A cache read is 0.1 of the base input price, with per-model exceptions
  in a footnote I did not read; a 5-minute write is 1.25 and a 1-hour write 2. PR #45 reports 0.05 on Opus 5.5 and Sonnet 5.5 and 0.025
  on Fable and Mythos (relayed); the tables below show all three.

A pure function of the original `system`, applied from call 1, is consistent with all of it: the client sends the same `system` every
request, the gateway maps it the same way, and the thinking was produced under the mapped head. Anything that depends on state the
gateway can lose changes the head under existing thinking: the in-memory tracker, a restart, the kill switch flipped mid-session, a task
class that changes turn to turn. That is the spec's form.

### 3.4 What it is worth

Relayed from `2026-12-21-template-select.md` section 3 (the real store, 137,749 calls in 264 sessions): cache reads are 98.2% of input
tokens and 76.3% of input spend; a head 1,000 tokens shorter from the first call of every session saves **0.216% of spend**, 9.7 times
less than a count at the fresh price; a switch part-way rewrites the cached prefix at 8.57 calls' spend on average; the median session is
203 calls and the median prompt 256,116 tokens. The text Cheaper itself writes is about 200 tokens (the budget hint, the cascade
strings, the triage prompt; template_select section 2, row 1, relayed) and goes in the last user turn, never in `system`: at most
200 x 0.216 / 1,000 = **0.043% of spend**.

The library's estimator, in base input tokens (`d` removed, `P` the cached prefix before the drop, read `r`, 5-minute write `w` = 1.25):

- pinned from call 1 over `n` calls: gain = d (w + (n - 1) r), 21,450 for d = 1,000 and n = 203; a floor, since each cache expiry adds d (w - r);
- dropped mid-session: the shorter prefix is written, penalty (P - d)(w - r), repaid after ceil(penalty / (d r)) calls;
- pinned, then restored at call k because the segment was needed: net = d (w + (k - 2) r) - P (w - r). The largest chance of that restore
  a pin can carry is p = gain / (gain - net).

Calls a mid-session drop needs to repay its rewrite / largest chance of a restore at call 100 that a pin survives (n = 203):

| Prefix `P` | Read `r` | d = 250 | d = 1,000 | d = 5,000 | d = 20,000 |
|---|---|---|---|---|---|
| 256,116 (median) | 0.1 | 11,770 / 1.8% | 2,934 / 7.0% | 578 / 30.9% | 136 / 85.4% |
| 256,116 | 0.05 | 24,564 / 0.9% | 6,123 / 3.6% | 1,206 / 17.0% | 284 / 55.2% |
| 256,116 | 0.025 | 50,150 / 0.5% | 12,501 / 2.0% | 2,461 / 9.6% | 579 / 34.5% |
| 339,466 (mean) | 0.1 | 15,604 / 1.4% | 3,893 / 5.4% | 770 / 24.2% | 184 / 71.7% |

Reading: a mid-session drop does not repay itself inside a median session unless it removes tens of thousands of tokens (136 calls for
20,000 at the median prefix). A pin is robust only for a large segment that is almost never needed, and how often a segment is needed
is the number nothing here can measure. Sizes use `est_tokens` (3.5 characters a token) for the prefix and 4 for a saving, so a saving
is never over-counted. A call or two of difference from PR #45's table is expected: its rewrite is priced on the whole prefix, this one
on the prefix without the dropped tokens.

### 3.5 Relevance, the class, and how much evidence a pin needs

**What is built.** A segment's distinctive words are those it shares with at most two other segments of the same prompt (a word that
recurs everywhere is not evidence), 24 at most. A request's words are the last user message's text plus the last assistant message's text
and tool calls (name and arguments); tool results, thinking and images are never read. A segment is relevant to a request when it shares at
least one word, and the score is the count of shared words, nothing more.

**What it cannot do**, shown by running it (`test_nothing_is_droppable_unless_declared_so_a_silent_prohibition_is_still_kept`): in the
fixture the safety section is silent for a full window of explain-class requests, `zero_relevance` is true, and that section is the first
the spec's rule would drop. Nothing the gateway can see says the section was needed in a turn where the model quietly obeyed it. A rule's
relevance is what would have happened without it, which is not observable. The fail-closed default is therefore the only safe one, and
relevance can at best be evidence offered to a person who proposes a drop.

**The class.** `task_class.classify_text` reads the last user message's text. A tool-result request has none and classifies as
`default`, which every layer leaves alone, so in an agent loop most requests carry no class and a per-class window sees few human turns
(`test_a_tool_result_turn_classifies_as_default_and_a_human_turn_does_not`). The tracker carries the class of the last human turn onto the
tool-result requests of the same session; a human turn that matches nothing stays `default`; `code_fix` and `code_gen` are never
shortened; a session that starts in another class and later hits one of them is counted as a flip.

**Evidence for a pin, the only legal form: across sessions, not turns.** A session counts once it has lived 6 requests and was first
seen at its start. The tracker keeps, per (first class, segment), how many such sessions held the segment and how many found it relevant
at least once, and per first class how many later hit a critical class. A pin is a candidate only when the Wilson upper bound (one-sided
95%) of the relevance rate is at most 2%. With zero uses that takes **133 sessions** (132 give 2.009%, 133 give 1.994%); one use in
200 sessions already fails (2.21%); 268 sessions with none give 1.00%. That is the estimator's arithmetic (tested, with a pin refused
at 132 and accepted at 133 sessions, and refused at 200 sessions with one use). It says nothing about how often a real segment is used.
That rate and the flip rate (`Tracker.flip_stats`) are the two numbers the store cannot give, because it holds no content, and they are
the reason to keep the library.

### 3.6 The full prompt for retry

**Available.** The Messages API is stateless and the client re-sends `system` on every request (the prefix-check page says to build it
once and send that copy every time), so the original is in every request body, and inside one request the gateway holds the body it was
given. **Inert.** A retry needs a trigger and a path. The trigger would be a verdict that the answer was wrong or that a dropped segment
was needed; the gateway keeps counts and no reply text after an answer (`on_complete(usage)`, relayed), and `learning_store`'s re-ask
similarity is off by default with a threshold its own design calls unvalidated (relayed, template_select section 2.3). The path would be a
second upstream call; the one retry in the gateway, `cascade`, needs the whole first response, so it cannot stream, and its docstring
(`cascade.py:5-12`) says Claude Code always streams and sends tools, which makes it ineligible (the claim about Claude Code is that
file's, not mine). A later request could restore the full prompt, but that is a switch and costs what section 3.4 says. The guardrail
"keep the full prompt for retry" guards nothing.

### 3.7 The one way to apply a drop

`template_select`'s head slot already does what a legal drop needs: a human-approved variant of one `system` block, keyed by the sha256 of
the block text, chosen at a session's first call and frozen for the session, with every unknown hash or unapproved variant resolving
to the full text. This library's digest is that same sha256 (a test compares the two functions). It adds only what the slot lacks: a way
to see sections inside a block, the evidence that a section goes unused, the estimator, and `proposal_text` with `registry_entry`, which
turn a named section drop into a DRAFT entry with `approved_by` empty. Two tests run the real registry: a draft is never served, and an
approved copy loads. **Observed limit** (`template_select.py:291`, `text.strip()`): the registry refuses an empty variant, so a whole-block
drop cannot be expressed, and a test shows the real registry refusing it. Whether a harness's own prompt may be rewritten at all is
that doc's decision 5 and stays the owner's.

## 4. What is built

`cli/assets/gateway/app/prompt_drop.py` (pure; imports `cache_prefix`, `layer_kit`, `layers`, `task_class`; no module in `app/`
imports it; `git grep` on the committed tree finds only its own test and the latency script) and `cli/assets/gateway/tests/test_prompt_drop.py`. Off by default; `on` behaves exactly as `shadow`; the
caller's body object is never changed in any mode and `shadow()` returns nothing to apply.

| Part | What it does |
|---|---|
| `segment_system(system, split=, min_chars=)` | The text blocks of `system` (a string or a block list) as `Segment`s: sha256 digest, block index, offsets, a `cached` flag, distinctive words. Splits at headings and top-level tags; lossless; memoised on the blocks' digests (32 entries) |
| `turn_text`, `turn_terms`, `relevance`, `classify` | What a request says and how many of a segment's words it uses |
| `Tracker` | In memory, bounded (500 sessions, 64 windows each, 4,096 cross-session entries): a window of scores per (class, segment); cross-session counts per (first class, segment); flips; the class carried onto tool-result requests |
| `wilson_upper`, `min_sessions_for`, `session_gain`, `switch_penalty`, `switch_breakeven_calls`, `flip_net`, `flip_breakeven_call`, `max_flip_probability` | The net-cost maths of section 3.4, pure, in base input tokens, with the multipliers as parameters |
| `shadow(body, headers, env, session=, tracker=, droppable=, ...)` | One request in, one `Plan` out. Verdicts: `off`, `skip:<why>` (`not_messages`, `literal`, `no_session`, `no_system`, `class`, `cached`), `none`, `held`, `pin_candidate`, `blocked_prefix_check`, `switch_pays_within_horizon`, `switch_over_horizon`, `error`. It judges first, from history that has not seen this request, then records it |
| `proposal_text`, `registry_entry` | A named section drop as a shorter block text and a DRAFT `template_select` entry (`approved_by` empty) |
| `mode`, `COUNTERS`, `report()` | The kill switch and counts only |

**Kill switches:** `CHEAPER_LAYER_PROMPT_DROP=off|shadow|on` (default off), `CHEAPER_LAYERS_DISABLE=1`, `x-cheaper-layers-off:
prompt_drop|all`, and `x-cheaper-literal`. The mode equals `layer_kit.layer_mode` for 12 combinations of environment and header before and
after the name is added to `LAYERS` (a test patches `LAYERS` and compares).

**Memory and privacy.** Nothing is written to disk (a test denies `open`). The tracker holds 12-hex digests, class names and small
integers; counters and plans hold counts and digests; a sentinel word planted in the prompt is absent from all of them (tests). The segment
memo holds each segment's distinctive words in memory, bounded and per process, and no body.

**Not done, on purpose.** No `LAYERS` entry and no `features.py` row: the survey asks for a `wired=False` row and the admin control with each
net-new layer, but a switch for something that should not be switched on is a trap, and the registration breaks five pinned assertions
(`template_select`'s doc section 2, row 6, relayed); when the owner decides to wire an observer, registration is one small commit. No
`apply_more` stage, no `app.py` patch, no cover note: nothing is wired, so there is no seam to describe. No event is written to
`layer_events`: a shadow plan is not a saving.

## 5. Boundary with the neighbours

The earlier spec owns the mechanism (import-prune survey, section 1). Read-only look at siblings; nothing of theirs was copied or edited.

| Layer | State (observed this session unless marked) | Boundary |
|---|---|---|
| `template_select` | On `origin/dev`. Head slot: a registry of approved variants of one `system` block, pinned per session | Owns how a head change is applied and approved. This library imports nothing from it; its tests use it as the real consumer (same digest, real registry) |
| `prompt_compress` (PR #45, open) | Read its doc in full and its diffstat, not its code. Same verdict for the same reasons; builds a per-turn low-relevance tracker "because none exists". Its section 6 says `prompt_drop` **owns the mechanism** and that its scorer should be replaced by this one if it lands | Here: the cross-session evidence a pin needs, the net-cost estimator, the draft for approval. There: a would-compress report and a harm count. The two trackers answer one question; decision 3 |
| `relevance_decay` (PR #28, open) | Read the diffstat and grepped the branch for the marker header; code unread | Messages, not `system`; a different relevance (turns since referenced). No shared code |
| `msg_reorder` (dict-expand 5) | Not on `origin/dev` (my `ls-tree` of `app/` for `msg_reorder`, `prompt_` and `relevance` printed nothing) | Moves position, not tokens; the same prefix cost applies |
| `hoist`, `delta_context`, `cache_prefix` | On `origin/dev` | Place a breakpoint, never edit text. `cache_prefix.has_thinking_blocks` is reused |
| `prune`, `branch_prune`, `context_pack`, `toolsubset` | Relayed | Messages and tools, not `system` |
| `cascade` | On `origin/dev` | The only retry in the gateway; section 3.6 |

## 6. Decisions for the owner

1. **Accept the verdict?** Keep the library as a measuring device, register nothing, close the head-side layers as "never worth it as
   specified". PR #45 asks the same of `prompt_compress`, `prompt_drop` and `msg_reorder` together.
2. **One marker design.** `x-cheaper-literal` (whole request) exists only on PR #28's branch; a per-segment marker exists nowhere.
   `x-cheaper-droppable` here and `x-cheaper-compressible` there are one idea. Define one pair or leave every such guard inert.
3. **One scorer for the head layers.** By the survey's rule this spec owns the mechanism, and PR #45 says so. Fold the two so a single
   tracker lands, and say which of the two PRs is closed.
4. **Wire an observer for a week?** Only if the owner wants the two missing numbers: how many blocks and sections a real `system` has and
   how big they are, and how often a section is used or a session turns critical. It is one call from `messages()` that returns counts,
   a seam for the decide-path owner (board hard rule 1), not started here.
5. **May a harness's prompt be rewritten at all?** `template_select`'s decision 5. If not, there is nothing for this layer to feed.

## 7. Tests, mutation check, latency

- **Tests.** 68 in `test_prompt_drop.py`, no mock between an assertion and the code it names; the registry tests use the real
  `template_select.Registry` and the digest test the real `template_select.sha256_text`. (a) Under a small pytest-free stub runner on the FMP host (Python 3.9.6, heavy-run `--remote-only`): **68 of 68 passed**; the stub is a scratch script and is not the proof of record. (b) pytest 9.0.2 on Python 3.11.0 through heavy-run `--local`, one job, explicit paths, `CHEAPER_FEATURES_FILE` pointed at an absent file: **236 passed in 0.71 s**, exit 0, over `test_prompt_drop.py` (68) and its four neighbours (168: `test_layer_kit`, `test_cache_prefix`, `test_task_class`, `test_template_select_registry`); peak memory 415.7 MB.
- **At the landed commit.** The branch was landed on `origin/dev` at `eb97867` on the owner's rule (land, test, then raise a PR). The same five files, pytest 9.0.2 on Python 3.11.0, heavy-run `--local`, a clean tree whose head is contained in `origin/dev`: **244 passed in 0.98 s**, exit 0. The 236 above ran on the tree at `7e6e072`, before landing. The eight extra cases follow from `layer_kit.LAYERS` gaining two names (`model_switch`, `tool_subset`) between the two trees: of the five files and the modules they import, only `layer_kit.py` and `test_layer_kit.py` differ, and the test function counts are equal. That attribution is inferred; I did not list the collected ids.
- **CI at `eb97867` (read back).** Windows, run 50784081725: success. Linux, run 50784081664: fails at the Gateway pytest suite step with `17 failed, 4130 passed, 2 xfailed`, and the Playwright step is skipped behind it. All 17 tracebacks are in `test_max_tokens_adapt.py` (16 at line 398, one at line 287). The parent commit `759d8f6`, before this lane landed (run 50784021871), failed the same step with `17 failed, 4062 passed, 2 xfailed` and the same 17 anchors, so the 68 extra passes are this lane's tests and the 17 failures are not its. Compared by file and line; the log has no per-test summary, so ids are not compared by name.
- **What the tests found.** One failed on the first run: I had written, in a docstring and a test, that a short section is merged into the
  one before it, and the code runs it on into the one after it. The code is the better rule (a heading stays with the text under it); I
  corrected the docstring and the test, not the code, and added the exact-minimum boundary the survivor below needed.
- **Mutation check** (`scripts/prompt_drop_mutation_check.py`): 43 single-guard mutants in a scratch copy of `app` and `tests`, the anchor
  asserted to occur once, the control green first, each required to turn its **named** test red. Under the stub runner on Python 3.9.6: control green, **43 of 43** turned their named test red. Under pytest 9.0.2 on Python 3.11.0 (the same job as the tests): control green, **43 of 43** again. The first full run caught 42:
  the survivor was `>=` turned into `>` on the section length, which no test pinned; the boundary test now does. This checks the tests, not
  the layer's value.
- **Latency** (`scripts/prompt_drop_latency.py`, `layer_kit.timed`, a 60-section system of 100,910 characters, up to 301 messages, four
  sessions): on the FMP host, Python 3.9.6, p95 **0.12 ms** with nothing declared (today's traffic), **0.63 ms** with five segments declared, judged and recorded, and **3.5 ms** on a cold memo (a first sight of the system). On this Mac (Python 3.11.0, load about 12, the same job): **0.09 ms**, **0.47 ms** and **2.46 ms** for the same three cases. The budget is 200 ms at p95 (`layer_kit.LATENCY_BUDGET_MS`); a test asserts it on a smaller body.
- **Blast radius.** Nothing existing is edited, so no existing test can change. `git grep` for importers of `prompt_drop` finds only its own
  test and the latency script. The run also carries the neighbours the module imports (`test_layer_kit`, `test_cache_prefix`, `test_task_class`,
  `test_template_select_registry`) as a control that the environment is sound, with `CHEAPER_FEATURES_FILE` pointed at an absent file
  because one existing test reads the real override file.

## 8. What is unverified

- The block count, size and structure of `system` on real traffic; whether a harness sends `x-session-id` (the gateway reads it,
  `app.py:1034`, and uses an empty id otherwise: a session-less request is skipped); the share of calls on a preserved-thinking model; the
  1-hour write share; how often a section is used; how often a session turns critical. The store holds no content and no transcript was read.
- That vocabulary overlap tracks anything a person would call relevant. No outcome label exists on the gateway (relayed).
- The provider's full prompt-caching page and its per-model read multipliers (snippets only; 0.05 and 0.025 are relayed from PR #45), and
  the "mid-conversation system messages" page (a snippet). The prefix-check page was read in full.
- The 98.2% and 76.3% shares and the 203-call median: relayed from step one, not re-derived. **Reproduced this session** by re-running the read-only sign script (`--since 2026-08-01`, aggregates only, 137,749 calls, 264 sessions): 0.216% of spend per 1,000 head tokens, 2.09% at the full-price view (9.69x), 8.57 calls of spend per switch, a 3,969-call break-even at 1,000 tokens. Its session median is 204 calls; this module carries step one's 203.
- Sibling code: PR #45 and PR #28 were read as docs, diffstats and a grep, not as code.
- CI is read back for the landed commit in section 7. The Playwright E2E step did not run on the Linux job (skipped behind the red gateway step), so no end-to-end result exists for this commit; nothing here is user-visible or wired.
- That the 12 mode combinations and 68 tests hold on a Python other than 3.11 (they ran under a stub on 3.9.6, which is not a pytest result).

## 9. Reproduce

The tables in section 3.4 and the 133-session figure, from the repository root:

```bash
cd cli/assets/gateway/app && python3 -c "import prompt_drop as pd; print(pd.switch_breakeven_calls(256116, 1000), pd.flip_breakeven_call(1000, 256116), round(pd.max_flip_probability(1000, 256116, 203, 100), 4), pd.min_sessions_for())"
```

The tests, then the mutation check and the latency script, each as one heavy-run job:

```bash
HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run /Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason prompt_drop-tests -- python3 -m pytest cli/assets/gateway/tests/test_prompt_drop.py -q -p no:cacheprovider
```

```bash
HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run /Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason prompt_drop-mutation -- python3 scripts/prompt_drop_mutation_check.py
```

```bash
HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run /Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason prompt_drop-latency -- python3 scripts/prompt_drop_latency.py
```

## 10. Lock-step status and process deviations

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | sections 1 and 2, on top of the dispatcher's survey |
| backlog-groomer | done | section 6 and the board row |
| sprint-planner | done | scope fixed to a doc and a shadow library; no `LAYERS` name, `Feature` row, stage or handler edit |
| dev-implementer | done | module, 68 tests, a 43-mutant driver, a latency script |
| reviewer | **not run** | no independent session. The advisor tool was called once, before writing, and was rate-limited, so no second read stood in for it |
| qa-runner | done, scoped | section 7 |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | nothing is wired, deployed or user-visible; off by default |
| auditor | documentation lane only | this doc; the alignment board row |
| sprint-reporter | this table and the board row | the only record that the lock-step ran |

**Deviations.** The account, ads, community and notification team manifests and the two AI plan sub-agents were not run: one lane producing a
doc and an inert library. A `.mdc` handoff in the Beladed docs repository was not written, because this is a Cheaper lane and the task
limits writes to this worktree; the record is this doc, the board row and a hand-over note in the shared notes folder. This lane used the full
worktree the desktop app created, not a sparse one under General-Cache. No file named in the hard rules (`router.py`, `decide`,
`fingerprints_*`, effort code, `tagline.js`, `dashboard.html`, any `app.py` handler) was touched.
