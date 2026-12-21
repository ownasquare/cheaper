# Cost-aware prompt-template selection (second-wave layer 5, `template_select`)

Date: 2026-12-21. Branch: `claude/layer-template-select-6b9b8b`. Module `cli/assets/gateway/app/template_select.py`.

Labels: **observed** = read in this repo or measured by a command named here. **inferred** = follows from observed
facts, no control run. **unverified** = not checked.

## 0. Status

- **Built:** a pure library. It is **not wired**: no file in `app/` calls it, and nothing was deployed. With the flag unset
  (the default), or with an empty registry, it changes nothing.
- **Tests (observed, heavy-run `--local`, Python 3.11, explicit paths):** 349 passed across the seven new test files, the
  measurement script's test, and `test_layer_kit`, `test_features`, `test_traffic_analysis`, `test_output_budget`,
  `test_cascade`.
- **Mutation check (observed):** 43 single-guard mutants, each in a scratch copy with its anchor asserted to occur once and
  the new text asserted present; control green first. **43 of 43** turned a named test red. The first run caught 41: one
  guard (a longer tail variant accepted at load) and one swap (full counts swapped in a snapshot) had no test that could
  tell, and two tests were added for them.
- **Latency (observed):** head plus tail on a request of about 842 KB (301 tools, 2 system blocks, a hint), 400 requests:
  p95 **0.80 ms**, p99 1.46 ms, max 2.7 ms. Flag off: 0.0005 ms at p95. The budget is 200 ms.
- **Not run:** `reviewer` and `reviewer-qa` as independent sessions, the rest of the gateway suite, CI, any real provider
  call, any real traffic. Lock-step table in section 10.

## 1. Bottom line

The spec could not be built as written. Six premises fail (section 2). What the repo can truthfully support is built:

1. **A registry of human-approved variants** (a local JSON file, none by default), keyed by the sha256 of each block's text
   so a harness release that changes one character falls back to full.
2. **The selection state machine**: start on full, eligible after 20 observed successes, one rung at a time, retirement at
   once, sticky, a holdout kept on full, the user's force-full, critical and default classes never shortened.
3. **Two slots with different rules.** A *tail* slot (text Cheaper itself appends to the last user turn) is chosen per
   request and per class. A *head* slot (a system block or a tool description) is chosen once at a conversation's first
   call and **frozen for the session**, because changing a head rewrites the provider's cached prefix.
4. **The ledger**: avoided tokens as an **estimate with a stated basis**, valued at the cache-read rate for a head and the
   fresh rate for a tail, in `layer_events` under this layer's own name; a forced switch recorded as `tokens_spent`.
5. **An injected outcome feed.** The gateway has no success label (section 2.3), so the module takes outcomes through
   `Selector.record_outcome(ticket, success)`. **Without a feed no cell leaves `full`, so wiring the module alone changes
   no request.** Live outcome collection is phase two.

**The sign of the saving (section 3, measured on the real store):** positive, small, and only if the session is pinned to
the shorter head from its first call; negative for a typical mid-session switch.

## 2. Premises that fail

| # | The premise | What is true (observed) |
|---|---|---|
| 1 | "System prompts and tool descriptions are Cheaper's to shorten" | The harness writes `system` and `tools`; the gateway parses, sets `model`, re-serialises and forwards (`app.py:1087`, `new_raw = json.dumps(up_body).encode()`). Rewriting them changes meaning, and it moves the cached prefix. **Cheaper authors about 200 tokens of text in all:** the budget hint (`output_budget.py:68`, 64 chars at a target of 800, about 16 tokens), `cascade.CONFIDENCE_INSTRUCTION` (`cascade.py:60`, 177 chars, 44), `ESCALATION_PREAMBLE` (`cascade.py:63`, 162, 40), `decompose.MERGE_PREAMBLE` (`decompose.py:69`, 171, 42) and the triage prompt (`app.py:597`, 227 chars, 56, only when `MODE == "triage"`). Each is used only on a non-default path. Tokens at 4 chars per token. |
| 2 | "Saving = tokens removed x price" | Cache reads are 98.2% of input tokens and 76.3% of input spend (`2026-12-21-step-one-traffic-measurement.md` section 3.2). A head token is worth the cache-read rate, about a tenth of a fresh one. Section 3. |
| 3 | "A success rate can be observed" | `_record(u)` in `messages()` receives counts only: `input_tokens`, `cache_read`, `cache_create_*`, `output_tokens`, `status`, `request_id`, `message_id`, `usage_source`. No stop reason, no text. `learning_store` keeps `sim_next`, a re-ask similarity, off unless `ROUTER_LEARNING=record`, with a threshold its own design calls unvalidated (`learning_store.py` docstring; design section 8); `ls ~/.cheaper` on this machine shows no `learning.db`. **A status 200 is not a success**, and a seam that treated it as one would make every variant "succeed" and the shortest win everywhere. |
| 4 | "Pick a variant per task class" | Task class is read from the last user turn (`task_class.classify`) and changes every turn. For a head that flips the cached prefix at the cost in section 3 each time. The class gates **who may be pinned**, once, and nothing after. |
| 5 | "Twenty successes, then within 5%" | Twenty observations cannot resolve five points: with both arms near 95% the standard error of the difference is about 7 points at n = 20. The spec also does not say whether "5%" is points or a ratio, whether the baseline keeps getting traffic, or how many observations a rung needs before it is trusted. Each is a named constant in `Policy` and an owner decision (section 7). |
| 6 | "Append the name to `LAYERS`: a one-line edit" | It breaks five pinned assertions: `test_layer_kit.py:30-31` (the exact tuple and `== 6`), `test_layer_kit.py:89` (the exact list left on after a kill header), `test_layers_endpoint.py:61` (`len(modes) == 6`), `test_features.py:53` (every `LAYERS` name needs a `features.py` entry) and `test_features.py:58` (the set of unwired features). `features.py` is PR territory, so the registration is a patch (section 8) and `template_select.mode()` behaves the same before and after it. |

## 3. The sign of the saving, measured

**Population (observed).** The local event store through the product's own reader: 137,749 Claude Code calls with
provider-reported usage, in 264 sessions, from 2026-08-01, priced with the catalog (the population of the step-one
report). Read-only, aggregates only: no id, path or text is printed, and absolute dollars are not reported.

```bash
python3 scripts/template_select_sign.py --since 2026-08-01
```

**The model.** A prompt is tools, then system, then messages. The provider's usage splits it front to back: the first
`cache_read` tokens matched a cached prefix, the next `cache_create` tokens were written, the rest is fresh. A head `D`
tokens shorter removes D tokens from the front of that split, at the rate each call really paid for them. Switching the
head at call k changes the very start of the prompt, so the whole cached prefix at k is re-billed from read to write.

| Head tokens removed | 1,000 | 2,000 | 5,000 | 10,000 |
|---|---|---|---|---|
| Saving if every call runs the shorter head from its first call, share of spend | 0.216% | 0.432% | 1.08% | 2.16% |
| What a count at the fresh input rate would claim | 2.09% | 4.18% | 10.46% | 20.92% |
| That count overstates by | 9.69x | 9.69x | 9.69x | 9.69x |
| Break-even for a switch part-way through a session (calls that must follow it) | 3,969 | 1,985 | 794 | 397 |
| Share of switch points that pay back before the session ends (call-weighted) | 18.2% | 30.8% | 49.0% | 62.9% |

Other facts from the same run (observed): a switch at a call re-bills its cached prefix at **8.57 calls' worth of spend**
on average; 0.6% of later calls read no cache at all, and a switch there costs nothing extra; sessions have a median of
204 calls (p75 559, p90 1,201, p99 4,110); the prompt of a session's first logged call is never small (p1 67,254 tokens,
p5 78,299, median 194,008), and 87 of 264 sessions' first call read nothing.

**Reading, in three parts.**

1. **Positive only when the session is pinned to the shorter head from its first call.** That row is an upper bound: the
   same output and the same success, every call shortened, one variant across all sessions. 177 of 264 sessions' first
   calls already read a cache that other sessions wrote, so several live variants would each pay their own head write
   (not modelled).
2. **About 0.22% of spend per 1,000 head tokens removed, 9.7 times less than a full-price count.** Cache reads are 98.2%
   of input tokens and a read costs about a tenth of a fresh token, so a count of tokens at the input price is the wrong
   unit. (inferred: the saving is linear in the tokens removed.)
3. **Negative for a typical mid-session switch.** Break-even is 397 to 3,969 further calls against a median session of
   204. The call-weighted share that pays back is dominated by a few very long sessions: at 5,000 tokens it is a coin
   flip. This is why a head variant is chosen once and frozen, and why per-request, per-class selection of a head is
   refused.

**What this cannot say.** The store holds no content, so the real size of a head is unmeasured: no session's first logged
call is under 67,254 tokens, which bounds it from above and nothing else. If a human approved a 30% shorter head on a 67k
head, `D` would be about 20,000 and the sticky row about 4.3% of spend (inferred, linear): the ceiling of the whole idea
on this traffic, and it assumes a harness's prompt can be rewritten without losing quality, which nothing here measures.
**No variant exists**, so every number above is for a hypothetical `D`. Cheaper's own text is the other end: about 200
tokens in all (section 2, row 1), against a mean prompt of 339,466 tokens per call. Whether harnesses send
`x-session-id`, which a head slot needs, is unverified.

## 4. What was built

### 4.1 The state machine

One cell per (template, task class). A class outside summarize, explain and review (critical or default) has no cell.

```
full ──20 successes on full──> trial
trial: rungs are tried ONE AT A TIME, medium then short
candidate ──enough evidence, within 5 points──> adopted     (the next rung becomes the candidate)
candidate | adopted ──more than 5 points below full──> retired   (sticky; every deeper rung locks)
```

| Transition or rule | Test (`cli/assets/gateway/tests/test_template_select_*.py`) |
|---|---|
| a new cell serves full; 19 successes stay in `full`, the 20th opens the trial; only successes count; the threshold is the policy's | `machine`: `test_a_new_cell_starts_on_full_and_needs_twenty_successes`, `test_only_successes_count_toward_the_twenty`, `test_the_threshold_is_the_policys_not_a_literal_twenty` |
| a trial cell: 10% holdout on full, 20% explore on the candidate, the rest on the shortest adopted rung; the real hash gives those shares | `machine`: `test_a_trial_cell_routes_by_its_arm_slice`, `test_the_real_arm_splits_traffic_by_the_policys_shares_and_is_deterministic` |
| adoption needs evidence (52 of 52 against a 100 of 100 baseline, not 51) and a sample floor; the next rung then unlocks | `machine`: `test_a_rung_is_adopted_only_on_enough_evidence_and_the_next_rung_unlocks`, `test_adoption_has_a_sample_floor_even_on_point_estimates`, `test_the_spec_literal_policy_adopts_on_the_first_success` |
| the shortest adopted rung is served; rungs go one at a time | `machine`: `test_the_shortest_adopted_rung_is_served`, `test_rungs_are_tried_one_at_a_time`, `test_a_registry_with_one_rung_tries_that_rung_first` |
| a drop of exactly 5 points is kept, one more is retired (an exact `Fraction`) | `machine`: `test_a_drop_of_exactly_the_tolerance_is_kept_and_more_than_it_is_retired` |
| retirement waits for `retire_min_n`; one failure retires under `spec_literal()` | `machine`: `test_retirement_waits_for_retire_min_n_observations_by_default`, `test_under_the_spec_literal_policy_one_failure_retires_at_once` |
| retirement is sticky and locks the deeper rung; an adopted rung that degrades falls back to full; a full outcome can retire a rung | `machine`: `test_retirement_is_sticky_and_locks_the_deeper_rung`, `test_an_adopted_rung_that_degrades_is_retired_and_traffic_falls_back_to_full`, `test_a_full_outcome_can_retire_a_rung_too` |
| the user forces full: per request (header or env), per cell; a forced request gets no ticket | `machine`: `test_forced_full_serves_full_without_a_ticket_or_a_cell`, `test_a_cell_can_be_forced_to_full_and_released`; `apply`: `test_the_users_force_full_header_and_env_win_over_an_adopted_variant` |
| critical, default and unknown classes are never shortened and get no cell; no policy can change that | `machine`: `test_critical_default_and_unknown_classes_are_never_shortened_and_get_no_cell`, `test_a_policy_can_never_make_a_critical_class_eligible` |
| a draft (unapproved) variant is never served | `machine`: `test_a_draft_variant_is_never_served_and_a_template_without_approved_rungs_is_a_noop` |
| a head is chosen at the conversation start and frozen for the session; a session first seen mid-conversation stays full; a later critical turn keeps the pin; a retired pin swaps to full at once unless thinking blocks are present; shadow never pins; pins are bounded | `head` (12 tests) |
| counts belong to one wording: an edited variant, and every rung below it, starts over; a vanished rung is never served | `reconcile` (8 tests) |
| outcomes: a ticket closes once, censored is counted apart, an unknown cell is ignored; the report gives per-variant deltas | `registry` |

### 4.2 The registry

A local JSON file named by `CHEAPER_TEMPLATE_VARIANTS`, read once at start (an edit takes a restart, which is what an
approval should cost). Nothing is approved by default, so nothing is served by default. A variant is served only with a
non-empty `approved_by`. The module never writes a shorter text itself.

```json
{"version": 1,
 "tail":   [{"template": "budget_hint",
             "variants": {"short": {"text": "Brief: about {target} tokens.", "approved_by": "<who>"}}}],
 "system": [{"full_sha256": "<sha256 of one system block's text>",
             "variants": {"medium": {"text": "<the approved shorter block>", "approved_by": "<who>"}}}],
 "tool":   [{"name": "<tool name>", "full_sha256": "<sha256 of that tool's description>",
             "variants": {"short": {"text": "<the approved shorter description>", "approved_by": "<who>"}}}]}
```

Guards at load, each tested: a tail variant must keep every `{field}` and add none (the target number survives) and be
shorter than the full text; a bad entry is named in `registry.rejected` (never its text) and never costs the good ones; a
missing or broken file is an empty registry. A head variant's length cannot be checked at load (the registry holds a
hash), so it is checked at apply: one that is not shorter is not served and its ticket is closed as censored.

### 4.3 Slots, and what is never touched

| | Tail slot | Head slot |
|---|---|---|
| What | the budget hint (and `cascade_confidence`) Cheaper appends to the last user turn | one `system` block, or one tool `description` |
| When chosen | every request, per class (that region is never cached) | once, at a conversation of one message; **frozen for the session** |
| Never touched | everything before the anchor; the anchor must END the last text block | tool `name`, `input_schema`, `cache_control`; other blocks (the same objects) |
| First seen mid-conversation | n/a | pinned to full for good |
| No session id | n/a | never changed |

### 4.4 Kill switches and the ledger

`CHEAPER_LAYER_TEMPLATE_SELECT=off|shadow|on` (default off), `CHEAPER_LAYERS_DISABLE=1`,
`x-cheaper-layers-off: template_select|all`, the user's `x-cheaper-template: full` per request and
`CHEAPER_TEMPLATE_FORCE_FULL=1`. `shadow` serves full and records what it would have served. Every fault, unknown hash or
unapproved variant resolves to full. `template_select.mode()` is `layer_kit.layer_mode` once the name is in `LAYERS`, and
the same rules in the same order before that; a test runs a table of environments and headers through both.

The ledger writes **one row per request, only from provider-reported usage** (`usage_source == "body"`, status 200), in
`layer_events` under `template_select`, never blended into routing savings:

- `tokens_avoided` is an **estimate**: characters removed / 4. That is fewer tokens than the 3.5 chars per token the kit
  uses for size gates, on purpose: over-counting a saving is the unsafe direction.
- a head is valued at the cache-read rate (`token_class` `cache_read`, `basis` `est_chars_div4_cache_read`); a tail at the
  fresh rate (`in_tok`, `est_chars_div4_fresh`). `layer_events` keeps one row per (request, layer), so a request that
  served both is valued on its head and the tail tokens are named in `detail.tail_not_in_row`.
- a forced switch back to full is `tokens_spent`, estimated from the observed write tokens: 1.15 per 5-minute write token
  and 1.9 per 1-hour one, the premium over a read.
- dollars are valued by `record_layer_event` on the served model's rate, not here. A test binds its signature.

## 5. Evidence

### 5.1 Tests (observed)

Heavy-run `--local`, Python 3.11, explicit paths, `CHEAPER_FEATURES_FILE` pointed at an absent file (one existing test
reads the real override file): **349 passed** over `test_template_select_{machine,registry,head,reconcile,apply,ledger,sign}.py`,
`test_layer_kit.py`, `test_features.py`, `test_traffic_analysis.py`, `test_output_budget.py` and `test_cascade.py`. The
last four are the importers and pinned neighbours: the module reads `layer_kit`, `layers`, `cache_prefix` and `task_class`,
pins the wording of `output_budget` and `cascade` against drift, and the sign script reuses `traffic_analysis`. Nothing in
`app/` imports `template_select`, so there are no importers beyond its own tests. The module never writes to a request it
did not change: every apply test compares the caller's body, deep-copied, before and after.

Per file: `machine` 22, `registry` 20, `head` 12, `reconcile` 8, `apply` 21 (25 cases), `ledger` 11, `sign` 9.

### 5.2 Mutation check (observed)

43 single-guard mutants, each in a scratch copy with the anchor asserted to occur once and the new text asserted present;
the control (149 tests in the six behaviour files) green first; **43 of 43 turned a named test red**. Groups:
thresholds (tolerance 5 to 10 points, 20 successes to 19, retire at the boundary, `retire_min_n`, the adoption floor, the
Wilson bound taken from the wrong side); the ladder (retirement not sticky, a deeper rung not locked, two candidates at
once, the shallowest adopted rung served); arms (holdout and explore dropped); policy (a critical class made eligible,
the class gate removed, the user's force ignored); pins (not frozen, mid-conversation not held on full, a retired pin never
swapped, the thinking guard removed); outcomes (a ticket closing twice, a censored outcome counted as a failure, a 400
treated as censored, a re-ask at the threshold read as a success); reconcile (an edited wording keeping old counts, a
vanished rung served); registry (a tail variant dropping a field, a longer variant accepted at load, the anchor not at the
end); apply (a longer variant applied, `cache_control` dropped on a tool or a system block, a tool matched by hash alone);
ledger (estimated usage written as a saving, the token classes swapped, a 3.5-chars estimate, the switch cost dropped);
switches (off still applying, the force header and env ignored, another family served); persistence (full counts swapped
in a snapshot, a world-readable state file).

The first run caught 41 of 43. The two survivors were real gaps in the tests, not in the module: no case made a longer
variant keep its `{target}` placeholder, and the round-trip test used a baseline whose successes equalled its observations,
so a swap could not show. Both are now tests. This checks the tests, not the layer's value.

### 5.3 Latency (observed)

The whole path (`begin`, `head`, `tail`) on a request of about 842 KB: 301 tools whose descriptions are each hashed, two
system blocks (one 20 KB), one hint, a new session per request so every call pins. Over 400 requests: **p50 0.51 ms, p95
0.80 ms, p99 1.46 ms, max 2.70 ms**. With the flag unset: p95 0.0005 ms (one environment read and a shared no-op handle).
The spec's budget is 200 ms at p95 (`layer_kit.LATENCY_BUDGET_MS`); a test asserts it on the same shape of request. The
machine was at load 13 to 15 with other runs going, so these are not best-case figures. Nothing here is on the upstream
call's path: the swap happens before the request is serialised.

### 5.4 What none of this covers

- Any real provider call, real traffic, or the gateway suite beyond the files above. CI was not consulted.
- Whether a provider accepts a changed `system` or `tools` mid-conversation when thinking blocks are in the history:
  unverified, which is why a retired pin waits while they are present (section 4.1).
- The `app.py` seam: the patch is verified in a scratch copy (section 8), not on `dev`.

## 6. Phase two: what needs new infrastructure

| Item | Why it is not here |
|---|---|
| **Live outcome collection** | A ticket per served choice (the handle's `tickets`) has to reach a success label. That needs (a) the variant served recorded per turn, keyed like `learning_store` turns (`conv`, `turn_idx`), and kept across the gap until the next human turn arrives; (b) a label the learning loop has validated (its gate, design section 8, is open). `outcome_from_learning_row` is a stand-in mapping, called by nothing. |
| **The `app.py` seam** | Board hard rule 1: the callers of `decide` have one owner. Patch and cover note only (section 8). |
| **Saving the counts** | `Selector.save` and `load` exist and are tested; nothing calls `save` on a schedule. `CHEAPER_TEMPLATE_STATE` is read at start only. |
| **A read surface** | `Selector.report()` is not on `/api/v1/layers` or the dashboard. |
| **The triage prompt and the decompose merge preamble** | Both are Cheaper's text, but neither is in the seam: triage is inside the decide path in `app.py`, decompose is a library with no caller. Together they are about 100 tokens. |
| **A tool's `input_schema`** | Never touched: a changed schema can invalidate a tool call. Only descriptions. |
| **Drift** | Counts are cumulative. A model update that changes how a variant performs is seen only when the retirement test trips; there is no decay. |

## 7. Decisions for the owner

1. **"Within 5%": points or a ratio?** Built as absolute points, exact (`Policy.tolerance = Fraction(1, 20)`). At a 95%
   baseline a ratio is 4.75 points, at 50% it is 2.5.
2. **How much evidence before a rung is trusted, and how much before it is dropped.** The spec gives none. Built:
   adoption needs the Wilson lower bound of the rung to reach the baseline's upper bound minus 5 points and at least 20
   observations (52 of 52 at best); retirement is on the point estimate once a rung has 5 observations
   (`retire_min_n`), because a false retirement costs a missed saving and a false adoption serves a worse prompt.
   `Policy.spec_literal()` is the bare reading: one success adopts, one failure retires.
3. **A control that stays on full.** Built: 10% holdout, 20% explore. Without a holdout the baseline goes stale; with one,
   10% of a cell never gets the saving.
4. **A pinned session meets a critical turn.** Built: the pin is frozen. Releasing it for that one turn costs two cache
   rewrites (section 3); keeping it serves a shorter head to a code-fix turn. The cell's success rate includes those turns.
5. **Who approves a variant, and whether a harness prompt may be rewritten at all.** `approved_by` is free text in a local
   file. A harness's own system prompt and tool descriptions change meaning when shortened, and change on every harness
   release (a hash that no longer matches simply stops applying). Tail text that Cheaper wrote is a different question
   from a harness's prompt; the library treats them alike.
6. **Which success label to wire first**, and who validates it. Nothing here chooses one.
7. **Registration.** One commit for the five sibling layers' `LAYERS` names, with the pins relaxed once (section 8).
8. **Whether to land the seam at all.** Expected benefit is small (section 3): the layer's honest scope is a few hundred
   tokens of Cheaper's own text plus any head the owner approves.

## 8. The two patches

Both are in `docs/infra-savings/`, **not applied**, with their cover note
`2026-12-21-template-select-seam-for-the-decide-path-owner.md`:

- `2026-12-21-template-select-seam.patch`: four hunks and 12 added lines in `app.py`, plus a 6-test route file.
- `2026-12-21-template-select-registration.patch`: `LAYERS`, `features.py`, and the five pinned assertions it breaks.

Each was applied to a clean scratch copy of `cli/assets/gateway` (`git apply`) and tested there, then both together.
Results are in the cover note.

## 9. Overlaps

| With | Overlap | What this layer does |
|---|---|---|
| `hoist.py`, `delta_context.py`, `cache_prefix.py` | they hash every tool and system block (`cache_control` stripped) and mark a breakpoint at the head's end when it repeats | a head frozen per session keeps what they digest stable; the one forced switch is one ordinary `head_changed` call. The swap keeps `cache_control`, so a breakpoint they placed stays on the same block. The seam runs the head swap first. |
| `layers.py` (trim) | `context_management` clears old tool results and breaks the cached prefix | independent; `more_layers` already stands the cache layers down while a trim edit is on the body |
| `output_budget.py` | appends the hint this layer may shorten | the tail swap runs after it; budget's `already_hinted` check reads the caller's body, never ours; the wording is pinned to the live constant by a test |
| `cascade.py` | its confidence instruction is a registered tail template | cascade is not in the seam: phase two |
| `learning_store.py` | the only source of anything like an outcome | read-only mapping, called by nothing; the learning loop's validation gate is open |
| `layer-toolsubset`, `prune` (other sets) | they also rewrite `tools` | cover note decision 3: one head-edit policy |

## 10. Not verified, and the lock-step

- Any real provider; whether a provider accepts a changed `system` or `tools` mid-conversation under thinking blocks;
  whether harnesses send `x-session-id`.
- CI, and the gateway suite beyond the files named in section 5.1.
- That a harness's prompt hash stays stable between its releases (a hash that stops matching simply stops applying).
- Whether the 2,248 identities the product's fold quarantines skew the shares in section 3 (inherited from step one).
- The first-logged-call figure as a bound on a head: it bounds from above and nothing else.

| Phase | State | Evidence or reason |
|---|---|---|
| issue-reporter | done | section 2 |
| backlog-groomer | done | the board row; section 6 |
| sprint-planner | done | scope fixed to the library, with the seam and registration as patches |
| dev-implementer | done | module, 8 test files, the sign script, two patches |
| reviewer | **not run** | author and an advisor consult only; the decide-path owner's review of the seam is the open gate |
| qa-runner | done, scoped | section 5 |
| reviewer-qa | **not run** | no independent review of the test selection or the mutants |
| uat-releaser | N/A | nothing wired, deployed or user-visible; off by default |
| auditor | partial | documentation lane only |
| sprint-reporter | this table | the only record that the lock-step ran, including what did not |
