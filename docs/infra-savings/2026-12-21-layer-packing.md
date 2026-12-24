# Provider-specific prompt packing (layer 3 of the second-wave six), phase two

Date: 2026-12-21. Thread: layer 3, started by `local_aab056c2`. Module `cli/assets/gateway/app/packing.py`,
kill switch `packing`. Spec: the brief for this layer (provider packing: order, breakpoints, whitespace;
a per-vendor template chosen from a rolling window of logged cache metrics; a fallback; every decision logged
with its cache status). The repo's `2026-12-20-net-new-layers-spec.md` lists a different six and does not
define this layer, so the brief is the spec.

Labels: **observed** = read or run in this session, with the place named. **inferred** = follows from observed
facts, no control run. **unverified** = not checked. A figure the gateway did not measure is never written as a
measurement.

## 0. Status and evidence

Status as of 2026-12-24. The two open items of 2026-12-23 are closed: sections 5, 8 and 9 and the table below were re-measured at `origin/dev` `d0fe8b74` (tests commit `394f5cfc`); section 7's replay is still the 2026-12-23 run at `bddcae4e`. **Provenance:** the authoring session was archived mid-draft and its work reached `origin/dev` as a harvest snapshot of "wip" commits (`a46c2b02`), with this document still holding six placeholders. The orchestrator session `local_aab056c2` filled them from its own run on 2026-12-23 (this section, sections 5, 7, 8 and 9, and the lock-step table). The author's own measurements were not recovered, so every figure marked *measured* is from that run. Dollar amounts are left out because the repository is public; the replay prints them when run.

| Piece | State |
|---|---|
| `packing.py` (templates, selector, simulator, ledger) | built, on `origin/dev`, no caller |
| `scripts/packing_replay.py` | built; read-only; its output is summarised in section 7 |
| `scripts/packing_mutants.py` | built; **22 of 22 mutants caught** (section 8) |
| `test_packing.py`, `test_packing_replay.py` | 85 and 13 tests, all pass (measured, section 8) |
| Registration patch | regenerated 2026-12-24 as a held-to-shadow promotion; `git apply --check` passes at `d0fe8b74`; **not applied** (section 9) |
| Seam, wiring, per-session outcome collection | none (sections 9 and 10) |

## 1. Bottom line

The spec could not be built as written, and the part that can be built is small. Of the three template
dimensions it names, **order and whitespace are not free** (section 3), and breakpoint placement already belongs
to `hoist` and `delta`. What is free is cache metadata, and the only metadata field this layer owns is the **TTL of
breakpoints the client already set**, on Anthropic. For every other family the template table holds the identity
template only, and says why.

The selector cannot select from history yet. **No logged row records which layout produced it**, so every
historical row is one arm ("as sent"). The replay (section 7) confirms it: asked week by week what it would
send, the selector answers "fallback, thin metrics" every time. What history does allow is a **simulation** of the
other TTL from each call's own provider-reported usage, and that is reported separately and labelled as an
estimate. It never changes a request.

Shipped: a pure library (`packing.py`), a read-only replay (`scripts/packing_replay.py`), a mutation runner
(`scripts/packing_mutants.py`), tests, this document, and a registration patch. **Not wired**: nothing calls the
layer, `app.py` and `router.py` are untouched, and no seam patch is offered (section 9 says why).

## 2. Premises that failed (each with its evidence)

1. **"Select the template that historically produced the highest cache-hit rate."** Nothing records the layout.
   `decisions` has no template column (`metrics.py:495` onward); the event store has none. On this Mac
   (read-only census, counts only, heavy-run `--local`): 645,014 raw lines fold to 180,903 calls; 136,963 are
   Anthropic-named Claude Code calls with provider-reported usage; 43,148 are Codex calls whose usage is
   **estimated** (usable for nothing here); the gateway ledger holds 94 rows and **none** has
   `usage_source = body`. Every one of those rows is the client's own layout. A rolling window over them compares
   nothing with nothing.
2. **"Reorder system, tools, history and user."** Not a client dimension and not neutral. Anthropic fixes the
   prefix order as tools, system, messages and says a hit needs identical segments; changing tool definitions
   invalidates the whole cache (prompt-caching page, read). OpenAI's page says to preserve tool definitions,
   ordering and schemas (read). Reordering turns changes what the model reads. Nothing here can prove otherwise,
   so these dimensions are `not_free` in `DIMS` and no template touches them.
3. **"Normalise whitespace."** Any text edit makes a different prompt: the cache needs byte-identical segments,
   and "the model reads the same thing" is unproven for code, tables and logs. `not_free`.
4. **"Place cache breakpoints."** Already built: `hoist` and `delta` (`cache_prefix.py`) place them, share the
   4-breakpoint budget with the client (`cache_prefix.py:44`, `count_breakpoints` at `:134`) and stand down when
   the client set any. A second placer would collide with them, so this layer places none.
5. **"Per-vendor templates."** The vendor docs support less than the spec assumes. OpenAI's cache controls
   (`prompt_cache_key`, retention, explicit breakpoints) are documented for the Responses API; nobody verified
   them on the chat-completions wire this gateway forwards, so they are `unverified` and never applied. Google's
   implicit caching is automatic and its explicit cache is a separate resource with storage billing (new
   infrastructure). Every other family's cache docs were not read: identity template only.
6. **"The vendor's cache fields are in the log."** Only for Anthropic. The 779 Gemini-named and 13 GPT-named
   provider-reported rows come from the Claude Code harness, which writes its own usage shape; the gateway's own
   reader takes OpenAI cached tokens from `prompt_tokens_details.cached_tokens` and has no OpenAI write field
   (`app.py:1192` onward). So a cache figure on a non-Anthropic row is not read as that vendor's cache semantics.
7. **"Registering the layer is a one-line edit of `layer_kit.LAYERS`."** It is two edits: `test_features.py:53`
   requires every feature with a `shadow` state to be a `LAYERS` name and every `LAYERS` name to have a feature,
   so the name needs a `Feature` row in `features.py`, which is not mine to land. Read, not run on a bare
   `LAYERS` edit. `mode()` in `packing.py` honours the kill switch with or without the registration.
8. **A seam is not justified yet** (section 9).

## 3. What is free, per vendor family (observed in the docs; the table is `packing.DIMS`)

| Family | Dimension | State | Why |
|---|---|---|---|
| anthropic | segment order | not free | the API fixes tools, system, messages |
| anthropic | tool order, history order | not free | changes what the model reads; unproven neutral |
| anthropic | whitespace | not free | a hit needs identical segments; unproven neutral |
| anthropic | breakpoint placement | free, **owned by hoist and delta** | "no effect on output"; 4-breakpoint budget shared with the client |
| anthropic | **TTL (5m or 1h)** | **conditional: this layer** | no effect on output; writes 1.25x or 2x, reads 0.1x; 1h entries must precede 5m ones; a top-level `ttl` that differs from the last block's is a 400 |
| anthropic | `tool_use` key order | conditional, **not built** | JSON objects are unordered and the docs name unstable key order as a cache breaker; measuring it needs request bodies, which no log holds |
| openai | order, tool order | not free | preserve definitions, ordering, schemas |
| openai | `prompt_cache_key`, retention, explicit breakpoints | unverified | Responses-API parameters; chat-completions wire not verified |
| google | implicit caching | free, nothing to choose | automatic |
| google | explicit `cachedContent` | not free | a separate resource with storage billing |
| google | tool order | not free | **relayed** by a fetch agent (the page was not read by this session): treat as a lead |
| xai, deepseek, qwen, moonshot, meta, mistral, microsoft | all | unverified | docs not read; identity only |

Both the Anthropic and OpenAI pages state that caching does not change the model's output tokens (read), which is
what makes metadata the free part. A test pins it for every template: with all `cache_control` keys removed by an
independent stripper, the output must equal the input as JSON text, key order included, and a `cache_control` key
inside user data (`tool_use.input`) must survive untouched.

## 4. What was built

- `packing.py` (pure; imports `cache_prefix`, `layer_kit`, `pricing`; no file, no network): the proof table
  `DIMS`; templates per family (`as_sent`, and for Anthropic `ttl_1h` and `ttl_1h_slow`, which retags only when
  the session's last gap was at least 240 s); `retag_ttl` (one TTL on every marker the client already set,
  uniform so neither the ordering rule nor the top-level mismatch can bite; only the path to a changed block is
  copied; nothing is added or removed); `mode()`; `Policy`; `Window` (per arm, per session, bounded); `compare`,
  `select`, `recommend`; `EntrySim` and `simulate` (the counterfactual); `PackingLayer` with `pre_forward` and
  `post_usage` in the shape hoist and delta use.
- `scripts/packing_replay.py`: read-only replay over the real store (census, TTL and gap census, calibration,
  estimate, week-by-week selector).
- `scripts/packing_mutants.py`: 22 single-line mutants run in a scratch copy.
- Tests: `test_packing.py`, `test_packing_replay.py`.

## 5. The selector, and the bounded policy for exploring a worse layout

Exploring a worse layout costs real money, so the policy is bounded in four places.

- **What is compared.** Per session, the effective input price ratio (EIPR): the call's input cost divided by what
  the same tokens would cost all fresh at that model's own input rate. 1.0 is no caching; lower is better. It folds
  the hit rate and the write premium into one number, so a layout that reads more but writes dearer is not credited
  for the reads alone. The unit is the **session**, not the call: calls inside a session are not independent, and
  one long session must not outvote twenty short ones (a test pins it).
- **When a challenger may win.** Both arms need `min_sessions` 20 and `min_calls` 300 inside a 14-day window, and
  the lower bound of a 95 percent interval on the difference must beat control by a margin of 0.01 of a fresh
  price. A challenger whose interval lies wholly the other way is `worse` and is not explored again until its rows
  age out of the window (stateless: no timer to forget to reset). Both sides are pinned by a test (section 8): a
  difference over the margin whose interval still reaches past it decides nothing, for `better` and for `worse`.
- **Observed and estimated never mix.** `select()` reads observed rows only: an `Outcome` for a template that was
  actually sent. `recommend()` reads estimated rows only (the simulator's) and its answer is a report. A test
  fills the window with estimates that strongly favour a challenger and shows the request is unchanged; a mutant
  that lets estimates into `select()` turns it red.
- **Exploration is off, session-sticky and capped.** `CHEAPER_PACKING_EXPLORE` defaults to 0 (shadow only). The
  owner may set a fraction; the code clamps it to `MAX_EXPLORE` = 0.10 and reads a bad value as 0. A session is
  explored or not by a hash of its id, so a session never flips arm mid-way and the explored and control groups are
  split by the hash, not by who happened to be slow. Outcomes are credited to the template **assigned** to the
  session (intent to treat), so a gate that stayed closed does not move a session into the control arm.

**Money at risk if the owner turns exploration on.** The worst case for the 1h template is that every 5-minute
write is repriced at the 1-hour rate and nothing more is ever read. On the maintainer's store (section 7) that bound is 0.01539 of total spend on the main thread and 0.05686 across all streams; it is a ceiling, not a forecast. The expected extra spend is that
figure times the explored fraction, and the window stops it when the explored arm shows `worse`.

## 6. The decision log (shape)

One `LayerEvent` per request before the call and one when usage arrives, both with `layer = "packing"`.

| Event | `action` | Carries |
|---|---|---|
| before the call | `apply`, `shadow` or `skip:<reason>` | `detail` has every key of `DECISION_FIELDS`: family, model, template, policy (`fallback`, `control`, `exploit`, `explore`), selector_reason, gate, gap_s, markers, retagged, the arm sizes and the verdict |
| on usage | `observe` | `observed` = the provider's own counts; `detail.cache_status` = `hit`, `partial`, `write`, `none` or `unknown`; `detail.shadow_estimates` = per challenger the estimated tokens and dollars against as-sent, with `shadow_basis`; `est_tokens_avoided` and `est_basis` only for a template the selector actually picked |

Tokens are fresh-input-token equivalents and dollars are catalog dollars, in separate fields, never blended with
routing savings. A count the provider did not report makes the status `unknown` and adds nothing to the window.
No prompt text is logged (a test searches the serialised events for a sentinel).

## 7. Replay result

Measured 2026-12-23 at `origin/dev` `bddcae4e`: `python3 scripts/packing_replay.py --summary` through heavy-run, read-only, over the maintainer's local event store as it stood then (the store changes, so a rerun will differ). Basis of every estimate below: a simulator of prefix residency, **not a measurement**. Dollar amounts are omitted (public repository); counts and shares are kept.

- **Census.** 142,392 calls in 484 streams (475 with two or more calls) across 306 sessions. Usable rows by family, harness and usage source: anthropic, claude-code, provider-reported body usage 142,392 of 142,392; google, claude-code, body 779 of 779; openai, claude-code, body 13 of 13; openai, codex, estimated usage 43,148 rows, **0 usable**. Only Anthropic has enough rows to select from.
- **Calibration** (does the simulator reproduce what the provider reported?). Simulated reads over observed reads 0.9904; calls within 2% of the observed extent 0.9161; cold restarts also cold 1.0 (of 303); warm also warm 0.9817 (of 139,549). Main thread only: 0.998 and 0.9888 (of 71,003 calls). That is close enough for the estimates below to be about this traffic and not about an uncalibrated model.
- **Estimate** (`delta` = the template's simulated input cost minus the simulated as-sent cost, so **a positive delta means the template would cost more**). Main thread only: `ttl_1h_slow` +0.00165 of input spend (0.00149 of total), `ttl_1h` +0.00917 of input (0.00829 of total). All streams: `ttl_1h_slow` +0.00753 of input (0.00673 of total), `ttl_1h` +0.09607 of input (0.0859 of total).
- **Bounds.** The worst-case exposure of the 1h premium (every 5-minute write repriced, nothing more read) is 0.01539 of total spend on the main thread and 0.05686 across all streams. The most a 1h TTL could rescue (a cold rewrite after a gap a 1h entry would have survived, turned wholly into a read) is about 0.35 of that exposure on the main thread (19 cold calls) and about 0.13 across all streams (157 cold calls).
- **Selection.** `select` (observed outcomes only) answered `as_sent:thin_metrics` for all 51 weekly windows, because every historical row is one arm. `recommend` (estimated, report only) answered `as_sent:thin_metrics` for 42 windows and `as_sent:no_better_template` for 9.
- **Reading (inferred).** On this history neither TTL template is estimated to save money: both cost more than leaving the client's markers alone, and the rescue ceiling is below the exposure. The estimate does not support turning exploration on (section 10, item 2; the owner decides). It is one maintainer's traffic; for any other it is `unverified`.

## 8. Tests and mutation check

Measured 2026-12-24 at `origin/dev` `d0fe8b74` (the tests are `394f5cfc`), explicit paths, Python 3.11.0, pytest 9.0.2. The figures below come from a run on a second machine (`fmp-2022-1`, through heavy-run; this Mac's pytest was put on `PYTHONPATH` inside a throwaway copy of the commit and nothing was installed there). The `heavy-run --local` run on this Mac **did not run**: it waited in line under memory pressure level 2 and ended with exit 75, so these figures have no local confirmation. Re-run at the landed `918c778c` on `fmp-2022-1` with its own framework Python 3.11 and pytest (no `PYTHONPATH` copy): the two packing files 98 passed, mutation check 22 of 22 caught.

- `tests/test_packing.py` and `tests/test_packing_replay.py`: **98 passed**, nothing deselected (85 and 13). The two latency tests ran; a separate p95 figure was not taken (`unverified`).
- Mutation check (`scripts/packing_mutants.py`; control 96 passed with the 2 latency tests deselected): **22 of 22 mutants caught.** Each names the test that goes red.
- **The two former survivors were fixture gaps, not equivalent mutants:**
  - `reorders_tools`: no body in the corpus carried more than one tool, so reversing the list changed nothing a test could see. Now a corpus body with three named tools (the last one marked), covered by the neutrality test for both templates, plus a direct assertion on the order.
  - `overconfident_comparison`: the fixtures had almost no spread between sessions, so the lower bound cleared the margin whenever the point estimate did. Now a `compare()` test with hand-built arms: the difference (0.02) is over the 0.01 margin but the lower bound is under it, and `no_difference` is required; the precondition is asserted inside the test so the fixture cannot drift into the easy region. Tight-interval arms are still decided.
  - `overconfident_worse_verdict` (added with that test): the mirror rule, `worse` rests on the upper bound.
- **Control on the old tests (red).** The same three mutants against `test_packing.py` as of `394f5cfc^` (before the new tests), same `packing.py`: all three **SURVIVED** (91 passed each). With the new tests they are caught (green control first, then red on the mutant), so the new tests are what turn them red.
- Instrument check: the mutation control is green before any mutant runs; both files collected and ran; 22 mutants turned a named test red.

## 9. Wiring: why no seam patch, and what the registration patch is

**No `app.py` or `more_layers.py` seam patch is offered.** A seam would add one stage to `more_layers.apply_more`
(after `run_cache_layers`, so a single TTL covers the markers `hoist` and `delta` add) and one `post_usage` call in
`on_complete`. It is about a dozen lines. It is not justified yet, for three reasons that need work first:

1. With no outcome label the selector can only answer "fallback", so a wired layer would change no request.
2. The only thing a wired shadow layer would add is metric collection, and nothing keeps it. `_Sink` counts events
   and writes ledger rows only for `delta` and `hoist`; the packing `Window` lives in memory and empties at every
   gateway restart. Without persistence the window never reaches the 20 sessions it needs.
3. The estimate is a simulation. Its calibration against what the provider reported (section 7) decides whether it
   may be shown to anyone.

When the owner decides to collect, the order is: persist per-session aggregates (the `layer_events` detail or a
small table), then the `apply_more` stage, then shadow on, then read the replay again.

**Registration patch** (`docs/infra-savings/2026-12-21-packing-registration.patch`, **not applied**). Regenerated 2026-12-24 against `origin/dev` `d0fe8b74`, where `git apply --check` passes. The old patch failed there as it had on `bddcae4e` (`features.py:145`, `layer_kit.py:51`). It touches `features.py`, so it waits for the owner's word; dev moves fast, so run `git apply --check` again first.

**It is a promotion, not a first registration.** `packing` already has a Features row: `layer_catalog.HELD_ROWS` lists it `off`/`on`, not live and not wired, because "it edits cache_control lifetimes, whose order against hoist and delta those layers own". That is the shape `external_memory` has. (`structured_output` is no longer a like-for-like precedent: it is now wired through `ADOPTED_DIRECT`.) The patch makes the layer shadow-capable and keeps it unwired:
- `layer_kit.LAYERS` gains `"packing"` and `features.py` gains a `Feature` row (`off/shadow/on`, `live=True`, `wired=False`), which `test_features.py` requires as a pair;
- the held row is removed, because `test_layer_held_rows.py` requires every held id to be `off`/`on` and not live, and that test's floor of 13 rows becomes 12.

**It changes no behaviour.** `mode()` already honours the kill switch without it and no seam calls the layer, so switching it does nothing (the row's proof text says so). `layer_class.py` (orchestrator-owned) is not touched: an unclassified layer is allowed. When it is applied, the held lists in `2026-12-21-adoption-table.md` (lines 126 and 152) need `packing` taken out.

**Proof of the patch**, applied only to a throwaway copy, never to the checkout: 21 explicit test files covering `LAYERS`, the Features registry, held rows, attribution classes, profiles and packing, run unpatched and patched on `fmp-2022-1`. Control 1 failed and 2,340 passed; patched 1 failed and 2,344 passed; **no failure id appears only with the patch**. The one failure (`test_attribution_classes.py::test_every_listed_reason_names_the_line_that_emits_it`) is in both, and also before this lane's commits: the skip-reason list names `dead_code.py:402`, which no longer holds that line. Unrelated to packing. Not run: the JS tests and CI.

## 10. Decisions for the owner, and what still needs metric collection

1. **Collect or stop.** Everything past the replay needs a way to keep outcomes (section 9) and a seam. Say whether
   to build them.
2. **Exploration.** Keep it at 0 (shadow only), or allow up to 0.10 of sessions. The exposure bound is in section 5.
3. **Retagging the client's markers.** The layer rewrites the TTL on breakpoints a client set. That is a change to
   the client's own cache settings, with a documented cost (1h writes cost 2x). Approve it for shadow only, or not
   at all.
4. **OpenAI and Google.** Verify the cache fields on the chat-completions wire and decide whether Google's explicit
   cache (a stored resource with billing) is in scope. Neither is built.
5. **Metrics needed, by family.** A request-side record of the layout sent (a template id on the row); provider
   cache read and write counts for every vendor the gateway proxies, from the gateway itself and not from a
   harness transcript; the gap between calls; and, for the `tool_use` key-order idea, the request bodies' key
   order between consecutive calls.

## 11. Not verified

- Any real provider call, a real 400 from a mixed or retagged TTL, and CI.
- That a client such as Claude Code accepts an upstream rewrite of its own `cache_control` (the layer changes only
  the gateway-to-provider body; the client never sees it).
- That the simulator's assumptions hold (append-only prompt, breakpoint at the same extent under every policy);
  section 7 reports how far it reproduces the provider's own numbers.
- The Gemini page was **relayed** by a fetch agent whose hand-back was blocked by the board gate; its claims are
  leads. The OpenAI page's "Request parameters" and "Cache lifetime" tabs were not expanded.
- Cache documentation for xai, deepseek, qwen, moonshot, meta, mistral and microsoft was not read.

## 12. Task-support lock-step status

Application code, so the full lock-step applies.

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | sections 1 and 2 |
| backlog-groomer | done | section 10 and the board row |
| sprint-planner | done | the stage order and the seam constraint in section 9 |
| dev-implementer | done | the files in section 4 |
| reviewer | **not run** | the author plus one advisor read of the transcript; not an independent review |
| qa-runner | partial: 98 tests pass, 22 of 22 mutants caught, no independent QA | section 8 |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | nothing is wired, deployed or user-visible; the layer is off by default |
| auditor | partial | section 11 lists what was not verified; no separate audit pass |
| sprint-reporter | this table | the record that the lock-step ran, including what did not |

Not run: the account team's manifesto and the two AI plan sub-agents (requirements, teams). That is a skipped
phase, not a completed one.

**Follow-up lane, 2026-12-24** (the two open items; side session of `local_aab056c2`). issue-reporter: the items
named in sections 8 and 9. backlog-groomer: the board row. sprint-planner: tests, then patch, then doc.
dev-implementer: two tests, one mutant, the regenerated patch. reviewer: **not run** (one advisor read of the
transcript, not an independent review). qa-runner: section 8 and section 9. reviewer-qa: **not run**.
uat-releaser: N/A, nothing wired, deployed or user-visible. auditor: section 11 and the not-run list in section 9.
sprint-reporter: this paragraph. The AI plan sub-agents and team manifestos were not run.
