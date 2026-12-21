# Six more token-saving layers: prefetch, budgeting, delta, cascade, hoisting, decomposition

Date: 2026-12-21. Branch: `dev`. Companion to `2026-12-21-six-layer-feasibility.md` (compression, tool
dedup, early termination, batching, trimming, semantic cache), which another thread owns. This file
covers the second set of six.

Labels: **observed** = read in this repo or in the provider docs (platform.claude.com, read 2026-12-21),
with the place named. **inferred** = follows from observed facts, no control run. **unverified** = not
checked.

## 0. Status and evidence (2026-12-21)

All six layers exist as pure libraries on `origin/dev`, default off, with no caller. `app.py`, `router.py`, every
`fingerprints_*` and `store.py` / `metrics.py` are untouched by this work; nothing was deployed.

| Commit | Contents | Per-layer doc |
|---|---|---|
| `28b2628` | `layer_kit.py`, `task_class.py`, this document | this file |
| `428cf17` | `output_budget.py`, `output_budgets.json` | `2026-12-21-more-layers-budget.md` |
| `9458afd` | `prefetch.py` | `2026-12-21-more-layers-prefetch.md` |
| `c1f2361` | `cache_prefix.py`, `delta_context.py` | `2026-12-21-more-layers-delta.md` |
| `0dcdc5a` | `hoist.py` | `2026-12-21-more-layers-hoist.md` |
| `8d37c93` | `cascade.py` (+ two helpers in `layer_kit.py`) | `2026-12-21-more-layers-cascade.md` |
| `892efa7` | `decompose.py` | `2026-12-21-more-layers-decompose.md` |

- **Size:** 2,186 lines of source, 2,277 of tests and fixtures. **Tests:** the 11 new files, 308 tests, pass in
  one process; with `test_app.py`, `test_forward_usage.py` and the sibling's `test_layers.py`,
  `test_layer_events.py` and `test_layer_seam.py`, 446 pass (heavy-run `--local`, Python 3.11, explicit paths).
- **Mutation check:** 23 single-line breaks of guard conditions, each in a scratch copy with the anchor asserted
  to occur once and the new text asserted present. 23 of 23 failed a named test; the control was green. Examples:
  the typo-means-on fail-open, a budget hint on a critical class, a `max_tokens` write, firing without a managed
  key, the 70 % rule tripping on a partial window, ignoring a client's breakpoints, marking a thinking block,
  an exclusive instead of inclusive floor, a cascade with no opt-in, a split of an atomic class, a merge around a
  missing piece. This is a check of the tests, not of the layers' value.
- **Not covered:** the rest of the gateway suite, CI (K1 to K4 still fail on `dev`), any real provider call, and
  any real traffic. Every model call in the tests is a scripted fake.
- **Handoff:** `/Users/fortunevieyra/Documents/Github/beladed.com/beladed-workspace-docs/handoffs/2026-12-21-claude-cheaper-six-more-layers.handoff.mdc`
  (12 sections and an inventory of ten next items). It is not committed: that repository was on `main` with
  other threads' uncommitted files, and `docs/handoffs/` here is gitignored.

## 1. Bottom line

The spec could not be built as written. Five of its premises fail against this repo or the provider
docs. Every layer ships as a **pure library, default off, with no caller**, because wiring any of them
means an edit in `messages()` / `chat_completions()`, which board hard rule 1 gives to the decide-path
owner. What each layer became:

| # | Layer | As specified | What failed (observed) | What ships |
|---|---|---|---|---|
| 1 | Prefetch | Predict the next request type, fire a cheap speculative call, store it in the semantic cache | No managed key exists, no semantic cache exists, and a predicted *type* cannot produce a cache hit on an unseen *prompt* | Bigram predictor, sunk-cost tracker with the 70 % auto-disable, a guard that refuses to fire without a managed key. Never fires. |
| 2 | Output budgeting | Set `max_tokens` from a per-class map; inject "wrap up" at 80 % of it | The provider says a lower `max_tokens` "does not make the model economize" and discarded turns "are still billed". An 80 % soft-stop cannot be injected into a generation in flight | A per-class **length hint** on tool-free requests, `max_tokens` never lowered. Shadow mode is the control group. |
| 3 | Delta context | Send unchanged blocks by hash reference | No provider accepts a hash reference (inferred from the docs; none found) | Per-session block hashing and `cache_control` breakpoint placement. Wire bytes are unchanged. |
| 4 | Cascade | Cheap model first, escalate on low confidence | Needs the whole response before replying, so it cannot stream and adds a full upstream call on escalation, which breaks spec section 8 (200 ms) | Library only, tool-free non-streaming requests, per-request opt-in header. |
| 5 | Hoisting | Cache the invariant system block from the second call | Claude Code already caches (98 % cache reads), so there is nothing to hoist for it | Breakpoint on the session-invariant system+tools head, only when the client set none. |
| 6 | Decomposition "in the CLI" | CLI splits a task and runs subtasks | The CLI has no model-call site (grep of `cli/src`, `cli/bin` found none) | A planner and a runner with an injected `call`, in the gateway app directory. |

## 2. What the repo actually has (observed)

- **No companion-spec code on `dev` or on any remote branch.** `git ls-files` for
  `cache|prefetch|budget|delta|cascade|hoist|decompos|semantic|dedup|compress|batch` returned nothing;
  `git branch -r` and `gh pr list` show eight PRs, all routing, parity or docs. The "semantic cache from
  section 9 of the prior spec" is phase 3 of the sibling plan, default off, not built.
- **No managed key.** `_FWD_EXACT` (`app.py:331`) forwards the caller's own `authorization` /
  `x-api-key`. The only gateway-originated call, `_triage_tier` (`app.py:420`), uses that forwarded key.
- **No task class in the log.** `decisions` (`metrics.py:489`) stores tier, model, reason, source,
  tokens, session, request id. `fingerprints_gemini.TASK_CLASSES` is a different, vendor-only taxonomy.
  The spec's bigram "built from the existing per-request log" has no request type to count.
- **No model-call site in the CLI** (`cli/src`, `cli/bin`: only comments mention `/v1/messages`).
- **Packaging:** `cli/package.json` `files` ships `assets/gateway/app/*.py` and `*.json` one level deep,
  and the Dockerfile copies `app/`. The spec's `config/output_budgets.json` would not ship, so the map is
  `app/output_budgets.json`, beside `model_prices.json`.
- **Real traffic** (from the sibling doc, section 3, harness side, field names only): Claude Code input is
  98 to 99 % cache reads, mean input 343k to 502k tokens per call, mean output 953 to 968. Output is
  roughly 8 to 10 % of spend.

## 3. Provider facts the designs respect (observed, docs 2026-12-21)

- `max_tokens`: "caps a single response, invisibly to the model, so lowering it does not make the model
  economize. The turns that needed the room are discarded and still billed." The docs recommend 64,000 for
  agentic work. Thinking counts toward the cap, and adaptive thinking takes no `budget_tokens`.
- "Ask for shorter answers": about 13 % less cost from 39 % fewer output tokens, quality change "None"
  (the docs' own measured table; the setting is theirs, not this gateway's traffic).
- Prompt caching: up to **4** breakpoints; empty text blocks cannot be cached; thinking blocks cannot
  carry `cache_control`; minimum cacheable prompt is 512 / 1,024 / 2,048 / 4,096 tokens depending on model.
  Below the minimum the request still works, it just does not cache.
- Preserved-thinking prefix check (sibling doc section 4): `cache_control` and `max_tokens` changes do not
  count as a change to the prefix; editing earlier messages does.

## 4. Consequences, and what the numbers can and cannot say

- **Delta and hoisting have almost no headroom on the traffic that matters.** Claude Code's 98 % cache-read
  share means it sets its own breakpoints (inferred, not read from its requests), and both layers stand down
  when the client set any (adding a fifth would be a 400).
  They help only a client that sends no `cache_control`: a plain SDK script. That share is **unverified**.
- **Output budgeting has a small ceiling.** Output is 8 to 10 % of spend, and the layer skips any request
  with `tools`, which is every agent call (inferred). A 39 % cut on all output would be about 3 to 4 % of
  spend; the covered share is a fraction of that. No per-request saving is claimed. The shadow group is the
  control, and the layer records tokens used, not tokens saved.
- **The dominant cost is cache reads of a huge prefix (74 to 79 % of spend, sibling doc).** None of these
  six shrinks the prefix. Trimming and compaction, in the sibling plan, do. These six are therefore
  worth shipping only because they are cheap and inert, not because they move the spend line.

## 5. Shared contract

- **Kill switch** (`layer_kit.py`): `CHEAPER_LAYER_<NAME>` = `off` | `shadow` | `on`, default `off`; any
  other value is `off`. `CHEAPER_LAYERS_DISABLE=1` forces all off. `x-cheaper-layers-off: all|name,name`
  kills per request and wins over the env. `x-cheaper-*` headers are not forwarded upstream
  (`_FWD_EXACT`, `_FWD_PREFIXES`); a test pins that.
- **Shape of each layer:** one `pre_forward(body, ...)` that returns the possibly changed body, and one
  `post_usage(ctx, usage, ...)`. That matches the seam the sibling plan proposes (a single call after
  `decide` returning the body and a response callback), so either thread's seam can call these modules.
- **Events** (`LayerEvent`): `observed` holds only provider-reported usage; `est_tokens_avoided` is an
  estimate and is dropped unless it names its basis. The sink is a protocol. `MemorySink` and `JsonlSink`
  exist; the durable home should be the sibling plan's `layer_events` table when phase 0 lands. No column is
  added to `decisions` (`test_store_parity.py` and the JS store mirror it).
- **Latency** (spec section 8): `LATENCY_BUDGET_MS = 200`. Each layer times its own work and a test bounds it
  on a large body. The one exception is cascade's escalation, which is an extra upstream call by nature;
  it is opt-in per request for that reason.
- **Task class** (`task_class.py`): keyword report over the last user turn, kept out of `router.py` and the
  fingerprints. Precedence puts `code_fix` and `code_gen` first, so a miss costs a saving, not an answer.

## 6. Decisions needed from the owner

1. **Wiring.** The sibling thread's seam has landed on `dev` (PR #10): `layers.apply_request(body, headers,
   cfg=..., family=..., session=..., model=..., record_event=METRICS.record_layer_event)` after `decide` in
   `messages()`, returning `(body, headers, on_complete)`, trim-only and flag-gated. These layers are not wired
   into it; doing so edits `messages()` again, so it is the decide-path owner's call (`local_10d3b300`). What
   wiring needs, so the choice is concrete: (a) a second call beside `apply_request`, or `apply_request`
   generalised to run a list of layers; (b) the ORIGINAL `request.headers`, because `_fwd_headers` strips every
   `x-cheaper-*` header and the per-request kill, opt-in and override headers would never arrive; (c) the
   `run_cache_layers([hoist, delta])` call for the two cache layers; (d) a sink: only the delta and hoist
   `observe` events carry a net estimate and map onto `record_event(layer, tokens_avoided=..., token_class="in_tok",
   basis="net_cache_estimate")`; budget, prefetch, cascade and decompose record decisions and cost estimates, not
   token savings, and belong in the event `detail`, not in `layer_events.tokens_avoided`. `chat_completions()` has
   nothing to do for any of them: every layer here skips non-Anthropic shapes.
2. **Budget cap.** The spec asked to set `max_tokens`. The provider's own guidance says that wastes billed
   turns, so it is not built. Say so if a cap is wanted anyway.
3. **Prefetch.** It cannot fire without a managed key and a response cache. Decide whether to keep the
   predictor as a measurement of "how predictable is traffic" or drop it.
4. **Cascade opt-in.** Approve that cascade requires a per-request header because of the 200 ms rule.

## 7. Not verified

- Whether any provider offers a content-hash reference for context blocks. Docs search found none.
- The share of gateway traffic that carries no `cache_control` and no `tools`.
- Whether a caller's own cached-prefix entries are shared with a different credential (assumed not).
- (Resolved after the first draft of this file.) Minimum cacheable lengths were read in full from the docs
  table: Sonnet 5.5 and Haiku 5.5 are 512 tokens, as are Opus 5.5, Opus 5, Fable 5.x and Mythos 5.x. A model
  not in `cache_prefix._MIN_RULES` still gets 4,096.
- Whether the sibling seam's `record_event` accepts `token_class="in_tok"` rows the way these layers would
  write them: read in `metrics.py`, not run.
- CI state of anything here beyond the local test files named in each module's section.

## 8. Task-support lock-step status

Application code, so the full lock-step applies.

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | sections 1 to 4 of this file |
| backlog-groomer | done | the board row and the decisions in section 6 |
| sprint-planner | done | the per-layer order of work and its seam constraint (sections 5 and 6) |
| dev-implementer | done | the seven commits in section 0 |
| reviewer | **not run** | author only; an advisor consult before the build is not an independent review |
| qa-runner | done, scoped | 308 new tests, 446 beside the app tests, 23 of 23 mutants caught; scope in section 0 |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | nothing is wired, deployed or user-visible; every layer is off by default |
| auditor | partial | each per-layer doc lists what was not verified; no separate audit pass |
| sprint-reporter | this table | the only record that the lock-step ran, including what did not |

Not run: the account and community teams and the two AI plan sub-agents (requirements, teams). That is a
skipped phase, not a completed one.
