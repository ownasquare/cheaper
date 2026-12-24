# Review: Zero quality loss

The one review at maximum effort that the owner's rule asks for. It is done once and not repeated.

## The brief

**Who**: a fresh reviewer who did not write the spec, for the owner, the coordinator and the cheaper models that will build it.

**What**: look for what the spec misses, for proofs that can pass while quality drops, for ways round the lock, for holes where a fault hurts the user, for unsafe
task order, and for conflicts with specs 002, 005, 006 and 008. Fix the documents in this folder. Build nothing.

**When**: 2026-12-24. Started at `75548f41`, code read again at `472ecf2a`. Conflicts read again after the changes to specs 002, 005, 006 and 008 of the same day (`96c299ae`).

**Where**: this folder only. Conflicts with other specs are listed below and were not edited.

**How**: every claim was compared with the code. Small scripts ran the gateway against a stand-in provider on the same computer, with made-up text and an empty home folder.
No paid request, no transcript, no source change.

**Why**: cheaper models will follow the documents to the letter. A gap here becomes a gap in the product.

**Current state, requirements, acceptance criteria, definition of done**: N/A as sections of their own; they are the spec's. This review is done when each finding has a severity,
evidence, and an edit or a reason for none, and the edits are on `origin/dev`.

**Labels**: *observed* = seen in the output of a run. *Read* = seen in the code. *Simulated* = a run with stand-ins for parts that do not exist yet.

**Severity**: *high* = a worse result can reach a user, a proof can pass wrongly, or the plan cannot be built as written. *Medium* = the same in a rare case, or wasted work. *Low* = wording.

## In short

The aim, the classes and the lock are right. Thirty-one findings, 19 of them high. The three that matter most:

1. **Answers were never checked**, only requests. Today a compressed answer without streaming cannot be read by an ordinary client (finding 15), and a fault in Cheaper's own
   routing code stops the request (finding 18). Both may be hitting people now.
2. **The lock would have shut out its own laboratory** (finding 1), and spec 002's conversation plan would have walked past the lock (finding 11).
3. **One text that asks for less was filed as harmless**, and sits in the instruction files of seven other tools (finding 22).

## Findings

### A. A proof can pass while quality drops

| # | Severity | Finding | Evidence | Edit |
|---|---|---|---|---|
| 1 | High | **The comparison could never test an unproven feature.** Its gateway is started with environment switches, and the lock turns those into "watching", so both sides are equal. The pass rule did not ask whether the feature acted | Simulated: with a stand-in for the lock, `comment_strip` went from "apply" to "shadow". Read: the present analyser refuses a side that never fired (`baseline_analyze.positive_control`), but it goes by token estimates, which a model swap does not have | FR-025: the feature must be seen to act. T028: a lab gateway that may act and is never packed. T052 |
| 2 | High | **The pass rule had no method and no minimum.** The usual simple formula gives a range of zero width when no pair differs, so 20 equal pairs "pass". The text said "95% range" and the sample size used a one-sided test | Observed, 4,000 simulated studies: a true loss of 2 points passes 29 times in 100 with 60 easy pairs. With a score interval: 0 in 100 | FR-025, research R5 with known answers, T052 |
| 3 | High | **FR-024 cannot be met by a model swap**: it asked for the same model on both sides | Read | FR-024: equal in everything except the feature under test |
| 4 | Medium | **"No critical task lost" fails by luck.** If 1 task in 10 comes out differently between two equal runs, 50 critical tasks refuse a harmless feature 92 times in 100. People would then mark few tasks as critical | Computed: 1 - 0.95^50 | FR-025: a lost critical task is repeated on both sides before it counts; at least 20 named before the run |
| 5 | High | **The test material does not make most features act.** 154 of 206 features that change content were never seen to act, by the author's probe or by mine. Several depend on earlier requests of the same chat, and the corpus held single texts. FR-003 then lets a paid proof survive a code change "if the output over the corpus is the same", which is always true for a feature that never acts there | Observed: 328 features, 100 bodies in 27 growing chats; both probes together saw 52 act | FR-003, FR-008, T002, T003: growing chats, a "must act" case for each feature from its own tests, at least 50 changed cases before a proof is carried over |
| 6 | Medium | An `observer` changes nothing, so it can never have "50 changed cases" | Read | FR-008: counts cases in which it had something to look at |
| 7 | High | **The task type comes from the newest message.** After a tool result the same question turns from `summarize` into `default`, so the model could change in mid-turn. "Summarize why the lock-free queue deadlocks" is `summarize` at 0.9. That number counts patterns; it is not a measured chance of being right | Observed | FR-018, T040, T041: the last human message decides, fixed for the conversation; a risk word forbids the swap; confidence is the measured share of right guesses |
| 8 | High | **A swap never asks whether the other model can do the request.** A chat of about 500,000 tokens at effort `xhigh`, sent for Opus, goes to Haiku when the last message is "go on" | Observed in `decide()` | FR-018, T040: the target must support the size, output length, effort, tools and beta features in use |
| 9 | High | **The digest missed what decides the behaviour**: the code that calls the feature, the order, data files such as `tool_diet_registry.json` and `output_budgets.json`, and values from the live price and model list | Read | FR-002, FR-003, plan 1, T010, T025: CI proves A to C again for **every** recorded feature when anything in `GW/app` changes |
| 10 | Medium | `delta` also turns a message text into a text block; T020 allowed that for the system text only. That both forms read the same is an assumption | Read in `cache_prefix.mark` | T020 allows both, and names a check with the provider's own token count |

### B. Ways round the lock

| # | Severity | Finding | Evidence | Edit |
|---|---|---|---|---|
| 11 | High | **Spec 002 undoes a lock on the environment.** Its contract makes the conversation plan the last step of `layer_mode`, and a feature in the plan answers `on` | Simulated with stand-ins for both parts: the locked feature acted again | FR-004, plan 2, T010: the lock works on the result, and is asked before a plan or trial takes a feature |
| 12 | High | **18 modules read their switch themselves**, not five. Some fall back to the plain environment, and a call with `env=` skips the guarded place | Read; list in plan 2 | Plan 2, T010 |
| 13 | High | **A second setting changes a proven feature into an unproven one.** Examples: `CHEAPER_ERROR_TEMPLATE_ALLOW_THINKING`, `CHEAPER_SCHEMA_DELTA_SCOPE`, `CHEAPER_VAR_ELISION_KINDS`, `CHEAPER_NONLLM_FULL_TOOLS`, `CHEAPER_TOOL_DIET_MIN_DROP` | Read | FR-002, FR-003: the record names the tested values; any other value means watching |
| 14 | Medium | There are more ways in than six: settings synced from the website (spec 008) and plans or trials (spec 002) | Read in those specs | FR-004, SC-002, T010 |

### C. Faults that reach the user

| # | Severity | Finding | Evidence | Edit |
|---|---|---|---|---|
| 15 | High, **may be live** | **A compressed answer without streaming arrives unreadable**: the gateway unpacks it and still labels it `gzip`. `httpx` and Node's `fetch` both fail. The spec checked only what is sent | Observed on all four paths with a stand-in that compresses. Whether the real provider compresses such answers is `unverified` | FR-032, FR-014, A17, T043. **For the owner of `app.py` and spec 002 T033 now** |
| 16 | High | **`x-router-bypass: 1` is not exact**, though the plan offered it as the safe way out | Observed: the address query is gone, of two `anthropic-beta` headers only the last stays, and a streamed answer is held back until its end (first piece after 1.6 s, not 0.0 s) | Plan "Risks", inventory, FR-032, T043 |
| 17 | High | The routed path loses the address query and repeated headers too. A1 compared bodies only, and after reading them as JSON | Observed; read in `strict_provider.py` | FR-014, T029, T043 |
| 18 | High | **FR-015 covered features only.** A fault in `decide()`, in model discovery, or a body that is a JSON list gives the user an error 500, and nothing is sent | Observed by planting each fault | FR-015, A18, T043 |
| 19 | Medium | For Kimi K2 and Qwen, Cheaper gives its own error 410 or 403, while FR-018 promised the provider's answer | Read in `app.py` 1861 to 1898 | FR-018, inventory `route.refusal` |
| 20 | Medium | FR-016 asks for a rebuild before each sending, but no task put one into the package; the plan placed it beside the tests | Read | Plan 3, T021, new T027 |
| 21 | Medium | The stop-gap `ROUTER_MIN_TIER=opus` also turns Fable 5.2 into Opus 5.5 | Observed in `decide()` | Plan "Risks", spec row 1 |

### D. Missing from the inventory

| # | Severity | Finding | Evidence | Edit |
|---|---|---|---|---|
| 22 | High | **`rules.stop_trippin` was filed as "asks for nothing less".** For Codex, Cursor, Copilot, Gemini, Grok, OpenCode and Pi the same file also says: answer in the fewest words, read line ranges, use a lower effort, compact the chat. It is in the default install set and those tools load it on every request. Question 7 would have kept it | Read: `cli/src/stop_trippin.js` 150 to 171, `install.js` 452 | Spec row 9, inventory `rules.thrift`, FR-019, question 7, new T032 |
| 23 | Medium | Hints tell the user to run `/compact` or `/clear` (from 100,000 tokens), to shorten memory files and to switch servers off, and do not say what is lost | Read in `thrift.js` | Inventory `nudge.*`, FR-023, T030 |
| 24 | Medium | Also missing: the cheapest-provider choice for Hugging Face, model names pinned by the operator, the savings line for other tools (on by default, listed as opt-in), and the efforts `low` and `high` of two of the three subagents | Read | Inventory |

### E. Order of tasks

| # | Severity | Finding | Evidence | Edit |
|---|---|---|---|---|
| 25 | High | T025's test of the default wire cannot pass before T042, which it did not name | Read | Split off as T029 |
| 26 | High | "Smallest useful release" left out T014 (`trim`), T004 (T042 needs it) and the texts for other tools, and still said "nothing unproven acts" | Read | Tasks, last section |
| 27 | Medium | T042 said "both" JSON writers; there are three in `app.py` (1318, 1949, 2219) and one in `meta_gateway.py` (182) | Read | T042, plan 5 |
| 28 | Medium | Two writers for one file: `loss_proof.py` (T010 "only", T024) and `docs/quality/zero-loss.md` (four tasks, one marked [P]) | Read | Plan "Files", T012, T024, T030 |
| 29 | High | **`tool_diet` had no way to be proven as the owner described**: it was `lossy`, so only the paid comparison counted, and that does not fit $5 | Read | New class `on_request` and proof F, FR-021, T019 |
| 30 | High | **Watching leaves no usable record.** How much `tool_diet` would have removed, and how often that would have been wrong, is kept in memory and is gone after a restart | Read in `tool_diet.py` and `attribution_writer.py`; the coordinator reported the same | FR-045, T016 |
| 31 | Medium | **The evidence that Quality and Balanced wait for cannot arrive from Claude Code.** `hoist` and `delta` need a conversation key. Claude Code gets one only with `CHEAPER_CLAUDE_SESSION_KEY`, which is off by default, so both stand down there even when switched on | Read in `attribution.session_key` and `app.py` 1228; not run | Research R11, T016 (the agent in a column of its own); the default is a question for spec 002 |

Low, and fixed in passing: stale lines about `tool_diet` (below); A12 and A13 were in the wrong order. FR-031 stands out of order; left there, because other files name it by number.

## The owner's later decisions, and where they are now

All of 2026-12-24, by voice, paraphrased by the coordinator.

| Decision | Where |
|---|---|
| Quality first; Cheaper must be a net gain. `tool_diet` watches by default. Trimming only with evidence that the request does not need the tools, and with a way back | Question 3 closed; row 5; FR-021; FR-033 to FR-045; T016 to T019 |
| A second try costs tokens too. Watch before saving: Speed the least, Balanced more, Quality the most. Misses count against the saving. Fall back to watching when misses rise | "Act, watch or skip"; FR-036, FR-037, FR-041, FR-042; research R8 |
| Watching is not a fixed rule. Decide at run time from the facts, watch longer only where it changes the decision, not at all where a program has proven no loss. Conditions can be adjusted and added. Every decision has a reason | FR-033 to FR-035, FR-040, FR-043, FR-044; plan 10; T015 |
| All paid comparison runs together: $5, those of spec 002 included | Question 5 closed; FR-028, FR-046, FR-047; research R9; T055; T054 open within the limit |

**One thing the owner should know.** The rule "saving larger than misses times the cost of a second try" only counts misses that somebody notices. A model that was never shown a tool cannot
ask for it, and nobody sees that miss. Such silent misses are a loss of quality, so no profile may trade them for tokens: their limit is the same 2 points under Speed, Balanced and Quality
(FR-038). What differs by profile is how much watching comes first. **This limit is the reviewer's ruling, not the owner's word**; it follows from "quality first".

**One choice of the owner's was not taken.** The owner named two ways to repair a miss: a way for the model to get a tool back, or sending the request again with the full set by itself. The second is left out: once the first words have reached the user
they cannot be taken back, a second sending costs the whole prompt again, and spec 002 (FR-006) forbids it. The way back does the same job in the next request (T019).

## Conflicts with other specs

Not edited. Each needs a yes from the owner of that spec.

| Spec | Where | Conflict | Proposal |
|---|---|---|---|
| 002 | `contracts/request-scope.md`, `mode_for` | Answers `on` whatever the lock says (finding 11) | A plan takes a feature only if `loss_proof` allows it at the first request; a proof withdrawn for harm is checked on every request |
| 002 | FR-006: no request is sent twice | The owner allows an automatic second try with the full set | Keep FR-006. The way back is a normal next request (T019). A hidden second sending is not planned: once words have reached the user it cannot be taken back |
| 002 | FR-072, step 1: watching "can never keep" a feature | Here, watched evidence lets a feature begin to act | It opens step 2 (tried), nothing more. "Keep" still needs 002's later steps |
| 002 | FR-014: edits fixed at the first request | Falling back to watching | Applies to new conversations. In the one with the miss the feature stops, because its text has to be sent anew anyway; 002 must list that as an exception |
| 002 | T019, T041, T095 | Same files as T010, T017, T024 (`layer_kit.py`, `more_layers.py`) | One writer at a time: T010 first, then 002 T019 |
| 002 | T033 (pass everything on) | Same lines as T043 | One patch. Add to T033: the `gzip` label, repeated headers, streaming with `x-router-bypass` |
| 002 | FR-016: two agents are two conversations | The stored chat key has no agent id (`attribution._begin`), the key for features has one (`session_key`) | A salted column for the agent; a conversation is the pair (T016). `chat` stays, because the Logs tab groups by it |
| 002 | Open question 4 and FR-072: $5 for all runs together | **Open.** It says that the limit "is not permission to start" and waits for a word that 007 FR-028 asks for. The coordinator told this review that runs inside the limit are unblocked, and FR-028 says so | The coordinator settles it. Both agree that nothing starts before the owner has made the key. One record of spending serves both specs (T055) |
| 002, 003 | `CHEAPER_CLAUDE_SESSION_KEY` is off by default | Without it no feature can tell Claude Code's conversations apart (finding 31) | Switch it on by default once the lock is in |
| 005 | `tool_diet` in its spec, plan, T011, T012 | Was a conflict; its author corrected it the same day (`9a766993`) | Nothing left |
| 005 | T010, "acting" run | Needs a gateway that may act | Use T028 |
| 006 | FR-018, T033 | Moves values used by `hoist`, `delta` and others into a live list. A change there could alter a proven feature with no code change | **Agreed**: 006's review of the same day took it up. The digest covers only the models that a record names, as it asked (FR-003, plan 1, T010) |
| 006 | `servedAs`, FR-015 | The same model name can be answered by another model, and a replacement can stand in | **Agreed** by 006's review. The record compares the model named in the answer (FR-027); a replacement needs its own record; the first swap record ships only after 006's T030 (T054) |
| 008 | FR-067: a refused wish does not start by itself later | A switch may now say "watching first" | Two different states. *Not proven*: refused, nothing stored. *Watching first*: accepted, starts when the evidence is there. The sync contract (S1) has `not_proven`; it needs a word for the second |
| 008 | FR-098, T035, T061: single switches only on the paid plan | On the free plan a feature that can miss acts only if its profile holds it, and today no profile holds any | None in substance: its states are lowered, never raised, and the lock stays. `features.py` in turn: 007 T010 and T011 first |
| 008 | FR-026: saved tokens net of added ones | Second tries and lost cache are costs too | Add them (FR-042) |
| 008 | T011 and T042, T043 here | Same lines of `app.py` | 007 first, then 008, as its own plan says |
| 008 | `audit.md` line 86, "On by default: 1 (`tool_diet`)" | Out of date since `4d9df89b` | Now 0 act by default; one watches |

## What this review did not verify

- Anything about a real provider: whether it compresses plain answers, needs the lost query, counts tokens for free, or lets a model find left-out tools by itself.
- The lock, the plan step and the decision step, which do not exist yet. Findings 1 and 11 used stand-ins for them.
- The class of each single row in the inventory (T001). 154 content features were never seen to act.
- The outside figures in research R3 (T050).
- The proposed numbers for each profile. They follow from the formula and list prices, not from real use.
- The website and the desktop app.
- No repository test was run: nothing in the source changed.

## What to build first

1. **T043**, or 002's T033 with the same content: answers readable, nothing lost on the way, a fault never stops a request. It helps everyone who is behind the gateway today.
2. **T001, T002, T010, T020**: the lock, with `hoist` and `delta` proven first.
3. **T030, T031, T032**: the texts that ask for less.
4. **T040, T004, T042**: the user's own model unless a record says otherwise.
5. **T016** early: watch history on disk. Every day without it is evidence lost.
