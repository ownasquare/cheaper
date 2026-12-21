# `length_prior` (layer 3 of the dict-norm set): boundary doc, no layer built

Written 2026-12-21 by the `length_prior` sub-thread, phase one-b. Spec: section 3 of
`docs/infra-savings/2026-12-21-dict-norm-set-spec.md` (owner text). Survey: `...-survey.md`, sections 1, 1b, 3, 4 and 5.
Labels: **observed** means I read it or ran it this session and can name the source; **inferred** follows from
something observed; **unverified** means I did not check it.

## 0. Verdict

**No layer is built. No module, no `LAYERS` name, no `features.py` row, no seam patch.** What ships is this doc and one
read-only measurement script with its tests (`scripts/length_prior_measure.py`), **neither of which has run locally yet** (section 5). Five reasons, each sourced below:

1. **The "short system note" cannot be built as written.** Caches are built `tools`, `system`, `messages`, and a change
   at one level "invalidate[s] that level and all subsequent levels" (section 3). The shipped `budget` layer already
   puts its one-line hint on the last user turn for this reason, so a second sentence there would double-hint.
2. **No store on this Mac can give a per-class median, so the spec's gate cannot be evaluated** (section 4). The gateway
   ledger has one table, 94 rows, no class and no usage source; the event store has no task class and no `tools` field.
3. **The mechanism is owned, and now built.** `budget` writes the note; its `plan_budget` already takes `budgets=` and
   `hint_classes=`, so a learned target needs no request-side code. The per-class rolling percentile of completion
   lengths is `max_tokens_adapt`'s (constprop spec 2.2) and it has LANDED on `origin/dev` (`74a6381`, `c3f43cc`):
   `Estimator` keeps up to 500 per-call samples per task class, nearest rank, 30 samples before a class is known
   (`max_tokens_adapt.py:98-143`). `Estimator(percentile=50)` is this spec's median with no new code, and its doc
   (section 8, decision 2) already proposes feeding `budget`'s hint target from it, from the unhinted group only.
4. **The ceiling is small and the gate points at the wrong end.** A note can only remove tokens the model would have
   written beyond it. Gating on a median under 120 selects exactly the calls with the least to remove (section 5).
5. **Dollars cannot be recorded honestly.** `record_layer_event` prices every class but `cache_read` at the fresh-INPUT
   rate (`metrics.py:787`), and output costs five times input on these models (section 6).

What would turn this into a go is in section 7. Nothing here claims a saving: nothing was run with a note applied.

## 1. What I read

| Source | What it gave me |
|---|---|
| spec section 3, survey sections 1, 1b, 3, 4, 5 | the premises, the collision rules, "the earlier spec owns the mechanism" |
| `output_budget.py` (all 275 lines), `output_budgets.json`, `more-layers-budget.md` | the shipped hint, its gates, its overrides, its counters |
| `more_layers.py` (all), `layer_kit.py` (all), `task_class.py` (all) | the seam shape, the mode switch, the class vocabulary |
| `metrics.py:744-830`, the `decisions` DDL | how a layer saving is priced and what the ledger holds |
| `store.py:714-723`, `cli/src/peek/emit.js` | which fields the event store keeps |
| `traffic_analysis.py` (all), step-one report (all) | the real-traffic numbers and the loader this reuses |
| `constprop`, `array-trunc`, `multiline`, `import-prune`, `layers-c` specs; `constprop` survey; `stop_opt` doc | the sibling output-shaping layers; after the merge also `max_tokens_adapt.py` in full, its doc and the header of `max_tokens_output_shape.py` |
| Claude Platform docs: "Prompt caching" and "Optimizing for cost and intelligence" | the invalidation order and the only published brevity number |
| board rows 56, 85, 90, 93 | who owns what |

## 2. Boundary with the siblings (observed in the docs and the code on `origin/dev`)

None of the six dict-norm module names is on `origin/dev`: `git grep -l -i length_prior origin/dev` matched only the
board and this set's spec and survey (positive control: `output_budget` matched 21 files). In this output-shaping family
`budget` is the only shipped layer that changes a request, and `max_tokens_adapt` landed while I worked, as a shadow
estimator that never writes (`74a6381` 23:01 PT, `c3f43cc` 23:13 PT). `short_answer`, `stop_extend` and `topp_adapt` had
worktrees with 0 commits ahead of `origin/dev` and a clean tree when I looked (read-only); `freq_adapt` has since
landed a boundary doc, still no code.

| Sibling | What it owns | Where `length_prior` sits |
|---|---|---|
| shipped `budget` (`output_budget.py`) | one brevity sentence on the LAST user turn, per task class, default off; `plan_budget` takes `budgets=` and `hint_classes=` per call (`:134`, `:205`); target floor `MIN_TARGET = 50` (`:60`); `MIN_GROUP = 30` (`:62`) | **the same mechanism.** A "typical length" note is a second hint on the same turn: `_HINT_STEM` (`:165`) would not see it, so both would apply. A learned target is a `budgets=` value, not a layer |
| constprop `max_tokens_adapt` (spec 2.2) | "a rolling percentile of actual completion lengths per task class" | **the learned table, now landed.** Its spec landed four minutes before this set's (`d2b7609`, 22:25 PT; `e006a12`, 22:29 PT) and its code is on `origin/dev`: `Estimator` (`max_tokens_adapt.py:98-143`), a per-class deque of up to 500 completion lengths, nearest-rank percentile, 30 samples to be known, in memory only; `report()` already counts the reach (`has_tools_share`, `default_class_share`). Unwired: nothing in `more_layers.py` or `app.py` calls it. I write no second estimator |
| layers-c `short_answer` (spec 5) | "status checks, simple lookups, yes/no": ultra-short grammars or stop sequences | the classes that really are short (title, label, yes/no) are its, and a grammar does what a note only asks for |
| array-trunc `stop_extend`, import-prune `stop_opt` (no-go doc on `origin/dev`) | stop sequences per class or vendor | a request field, not a note; `stop_opt`'s section 2 already bounds output at 9.82% of spend |
| multiline `topp_adapt`, fragment `temp_adapt`, setnorm/dict-update presence, list-expand `freq_adapt` | sampling parameters | not length. They need ONE sampling-field writer; I write none |
| third wave `structured_output` | forced output shape | disjoint by class; shares the stop field, not mine |

**Rule applied: the earlier spec owns the mechanism.** `budget` owns the note, `max_tokens_adapt` owns the
percentile table. The slice this spec could add, "learned median per class, note only under 120", is a gate
and a consumer of those two (`Estimator(percentile=50).percentile_value(cls) < 120`, then `budgets=`), and sections 4
and 5 show there is no measured population for the gate to open on.

## 3. The "short system note" (spec 3.2): not built, and why `budget`'s place is the only safe one

Observed, from the Claude Platform "Prompt caching" page (read 2026-12-21, tool-fetched): "Cache prefixes are created in
the following order: `tools`, `system`, then `messages`", and "Changes at each level invalidate that level and all
subsequent levels". For a system edit the page says the same in one line: "edit the system prompt or tools, which
invalidates the cache from that level on". On the real traffic cache reads are 98.19% of input tokens and 76.33% of input
spend (step-one report, section 3.2), so a per-class system note that differs from one request to the next would turn
reads into writes, once per change. The spec's own non-negotiable is that no layer may cost more than it saves.

`budget` avoids this by appending to the last user turn (`output_budget.py:172-194`: earlier messages, `system`, `tools`
and `max_tokens` stay the same objects). The last turn is in the uncached tail. I would put a note in the same place, and
that is the second hint on one turn described in section 2: both `_HINT_STEM` checks pass, so both sentences go out.
There is no honest way to build the spec's note as a separate layer. The only thing left is its CONTENT: whether a
sentence that states a typical length ("answers like this run about 80 tokens") does better than `budget`'s ceiling
("aim for no more than about 400 tokens"). Nothing here can say. It needs the `on` and `shadow` groups `budget` already
records, and a second wording would need its own group.

The provider's own measurement of brevity is not evidence for a length note either. The "39% fewer output tokens, about
13% less cost" figure (the same page family: "Optimizing for cost and intelligence", footnote 26, read 2026-12-21) is ONE
20-issue triage job on Claude Sonnet 5, three runs per variant, going from a final answer of "exactly two lines" to
"exactly one line in this form: DECISION | LABEL | REASON ... Output nothing after that line", with thinking tokens counted
in about half the responses. That is an answer-FORMAT change on an answer that was already two lines, not a hint about
length. `more-layers-budget.md` quotes it as "ask for shorter answers"; I do not use it as a reduction. The measurement
script prints 0.39 once, labelled illustrative, so the reader can see how far it sits from the only real ceiling.

## 4. The class median (spec 3.2): no store here can give one

**Gateway ledger, `~/.cheaper/metrics.db` on this Mac (observed, read-only, counts only).** One table, `decisions`, 94
rows from 2026-08-06 to 2026-08-07. Its columns are `ts, tier, model, original_model, requested_tier, reason, source,
in_tokens, out_tokens, status, requested_effort, session, cache_read, cache_create_5m, cache_create_1h, request_id,
message_id, usage_source, tzo`: no task class, no tools flag, no stop reason. `usage_source` is NULL on all 94 rows, so
none carries provider-reported usage. Its `out_tokens` has a minimum of 0, a median of 0 and a maximum of 900,000, with
90 of the 94 rows under 120: not a distribution of answers. There is no `layer_events` table at all (the installed
gateway predates it), so `budget`'s outcome counters have never been written here.

**Event store, `~/.cheaper/events` (observed, `store.py:714-723`, `emit.js`).** The folded row keeps `in, out, cr, c5,
c1, cu`, `harness, sub, ctier, cver`, and `served, speed, svc, status, pday`. It has no task class, no `tools` field and no
stop field. `ctier` is the router's content verdict (haiku, sonnet or opus), frozen when the row was written. It says how
hard the router judged the text, not what kind of work it was, and it is not `task_class`. `out` is the provider's output
count, which includes thinking tokens (the cost page, footnote 26: "its tokens are counted in the output tokens").

So the answer to "does any task class have a median under 120 tokens in the real ledger" is: **it cannot be computed.**
Task class is derived by `task_class.classify` from the last user turn at request time (`task_class.py:87`) and written
nowhere. What a measurement of the store could add, and why it did not run, is in section 5.

## 5. The ceiling, and why the spec's gate points at the wrong end

**The hard ceiling for any layer that shortens answers is the whole output bill.** On the one real population (137,749
Claude Code calls, 264 sessions, provider-reported usage; step-one report, sections 2 and 3.2) output is **9.82% of total
spend**, with a mean of 876 tokens per call. Even a note on every call that removed every output token cannot exceed
that. What a real note saves is that figure times `f`, the share of output it removes, times `a`, the share of output in
calls it can reach. Arithmetic, not measurement (`f` and `a` are both unmeasured):

| `f` | `a` = 1.0 (every call reachable) | `a` = 0.1 |
|---|---|---|
| 5% | 0.49% of spend | 0.05% |
| 10% | 0.98% | 0.10% |
| 25% | 2.46% | 0.25% |

**`f` is small where the spec points.** A note removes tokens the model would have written past its target, and the
target cannot go below `MIN_TARGET = 50` (`output_budget.py:60`). A class whose median is under 120 has a typical answer
of under 120 tokens, so at the floor target the most a typical call can shed is about 70 tokens, against a mean call of 876.
The gate selects the calls with the least to remove. The classes that do carry output (`explain` 800, `review` 600,
`summarize` 400 in `output_budgets.json`) are exactly the ones the gate excludes.

**`a` is bounded by `budget`'s own gates, and nobody has counted it.** `plan_budget` refuses any request with `tools`, any
last turn that carries a `tool_result`, a critical class and any class outside `hint_classes` (`output_budget.py:137-163`),
and its docstring says why: "a request with `tools` (every agent call: the turn is a step in a loop and a shortened answer
can truncate a tool call's reasoning)". The class comes from the last user turn's TEXT (`task_class.py:87`,
`layer_kit.py:230-241`: `tool_result` blocks contribute nothing), so a tool-result turn classifies as `default` and is
never hinted. In the measured traffic half the calls are sub-agent calls (50.06%), so the reach is probably small. The
store keeps no `tools` field, so this is inferred. Only the counters in section 7 can settle it. Also, `apply_more` is
called once, from `messages()` (`app.py:1084`), so none of this reaches the OpenAI-compatible route.

**What I could not measure.** `scripts/length_prior_measure.py` prints the per-call output distribution, the share of
output tokens in calls under 120, and a split by main thread or sub-agent, served family and the router's content tier.
**It has NOT run on the real store.** Heavy-run answered `NOT RUN ... Report this rather than retrying` (exit 75) after
30 minutes: swap stayed at 8.5 to 16 GB against its 8 GB start limit. The same wrapper held the new tests and a mutation
check, so those have not run locally either (section 9). The `max_tokens_adapt` thread's
`scripts/max_tokens_output_shape.py` measures the same population at fixed thresholds and is queued behind the same gate;
its percentiles and mine should agree when both run. To run mine later:

```bash
HEAVY_RUN_STATE=/Volumes/Harness-Cache/harness/heavy-run python3 /Users/fortunevieyra/Documents/Github/harness-config/common/hooks/heavy-run.py --local --reason lp-measure -- /Library/Frameworks/Python.framework/Versions/3.11/bin/python3 scripts/length_prior_measure.py --since 2026-08-01
```

Read its output with three limits in mind. `out` counts thinking tokens, so a short call is often a tool-call turn and not a
short answer. Calls under 120 bound the SHORT CALLS, not the long calls inside a class whose median is short. And no
number from it is a class median, because no class is stored (section 4).

## 6. Dollars: no honest `layer_events` row exists for this layer

Observed, `metrics.py:787`: `kw = {"cache_read": avoided} if token_class == "cache_read" else {"in_tok": avoided}`. A layer
passes tokens and a `token_class`, and any class but `cache_read` is valued at the served model's fresh-INPUT rate.
There is no output class. Output costs five times input on the current models (the "Optimizing for cost and intelligence"
page: Haiku 5.5, Sonnet 5.5, Opus 5.5, Fable 5.2 and 5.1; the catalog agrees: `claude-opus-4-5` 5 in, 25 out;
`claude-haiku-4-5` 1 in, 5 out), so output tokens avoided and recorded as `in_tok` would be valued at a fifth of their
price. The `stop_opt` doc found the same line. `metrics.py` is not this thread's, and a new class is a schema-adjacent
change on the ledger writer.

Second, there is nothing to record. `output_budget.py`'s docstring states the rule: "No per-request saving is claimed, because the
counterfactual (what the model would have written) does not exist". A tokens-avoided figure for one request would be
invented. The honest figure is the population difference between the hinted (`on`) and unhinted (`shadow`) groups,
which `compare_groups` returns only after 30 calls each. So this thread records no `layer_events` row, and the spec's
"tokens avoided and dollars avoided as distinct categories" is met by `budget`'s counters until those two facts change.

## 7. What would turn this into a go (none of it done here)

1. **Data.** Run `budget` in `shadow` on traffic that really passes its gates, then read `GET /api/v1/layers`: the
   counters `budget.skip:has_tools` against `budget.shadow` give the share of calls a note could ever reach (the number
   section 5 could not get), and `budget.out_n.shadow.<class>` with `budget.out_sum.shadow.<class>` give a MEAN per class.
   A median needs per-call samples: `max_tokens_adapt.Estimator` keeps them, but nothing calls it yet, so
   nothing keeps them at runtime. This Mac's installed gateway has no `layer_events` table, so it has produced none.
2. **A population.** One class with at least 30 unhinted samples (`MIN_GROUP`) and a median under 120 on tool-free
   traffic. Without it the spec's gate never opens.
3. **Then a function, not a layer.** `Estimator(percentile=50)` already returns the median per class
   (`percentile_value`: nearest rank, 30 samples, task classes only). A consumer is a gate over it that returns
   `(budgets, hint_classes)` for the existing `output_budget.pre_forward(..., budgets=, hint_classes=)` call at
   `more_layers.py:136`. Rules, so nobody has to re-derive them: a strict `< 120` gate; never a critical class
   (`task_class.CRITICAL`); never below `MIN_TARGET = 50`; propose only, never write `output_budgets.json`; and learn
   only from the unhinted (`shadow`) group, because learning from hinted calls ratchets the target down each cycle.
   **That last rule is not met today:** `max_tokens_adapt.plan()` (`max_tokens_adapt.py:174-202`) never reads
   `budget`'s mode, so with `budget` `on` its estimator would learn from hinted completions. Its doc proposes the same
   feed (section 8, decision 2) and leaves it to the owner. The wiring is a patch and a cover note for `more_layers.py`,
   not an edit from this thread.
4. **A quality signal.** None exists on the gateway: `on_complete(usage)` carries counts and no `stop_reason`
   (`more_layers.py:157` calls `post_usage` without it), so a truncated answer and a finished one look the same.

## 8. Unverified

- That the new tests pass, and fail where they should. Heavy-run exited 75, so nothing ran locally (section 5); the PR's
  Linux CI is the first run, and the 11-mutant check is unrun.
- Whether any task class on real traffic has a median under 120 tokens. No store holds a class (section 4).
- What share of real requests pass `budget`'s gates (tool-free, no `tool_result` turn, a hinted class). The event store
  keeps no `tools` field. "Every agent call carries `tools`" is the `output_budget.py` docstring's statement, not a
  count of mine.
- Whether a "typical length" sentence changes output at all, in either direction, and on which task. Nothing was run.
- The quality effect of any shorter answer. No outcome label exists on the gateway.
- That the content-tier split (`ctier`) says anything about task class. It is the router's verdict on how hard a request
  was, frozen when the row was written (classifier version in `cver`), and it is absent on rows the gateway wrote.
- Every provider fact I did not read: only the prompt-caching and cost pages were read, and only for the lines quoted.
- That `max_tokens_adapt` is wired and runs. It is landed and unwired (no call in `more_layers.py` or `app.py`), and
  its own tests and store measurement are also unrun (its doc, sections 6 and 7: heavy-run `NOT RUN`).

## 9. Files, kill switches and process

- New: `scripts/length_prior_measure.py`, `cli/assets/gateway/tests/test_length_prior_measure.py`, this doc, and my
  own board row. No file under `cli/assets/gateway/app/` changed, no `LAYERS` name, no `features.py` row, no patch.
- **No kill switch is added, because there is no layer to switch.** A `CHEAPER_LAYER_LENGTH_PRIOR` that nothing reads
  would be a dead `LAYERS` entry, and appending to that tuple breaks `test_layer_kit.py:30-31`, `test_features.py:53`
  and `test_layers_endpoint.py:61` for every sibling. The existing switches (`CHEAPER_LAYER_BUDGET`,
  `CHEAPER_LAYERS_DISABLE=1`, `x-cheaper-layers-off`) already govern the only note there is.
- Tests: `test_length_prior_measure.py` (known answers computed by hand and from the catalog's own rates, an exclusion
  fixture, the strict `< 120` boundary, an empty store, a read-only check, a privacy check, and a subprocess run with
  no `PYTHONPATH`). **Not run locally:** heavy-run exited 75 (section 5), so the tests, the real-store measurement and the mutation check
  (11 mutants, driver kept in the shared notes folder) are unrun.
- Lock-step phases: the selector ran and the ten phases are recorded in the board's Process-deviation row. The
  independent `reviewer`, `reviewer-qa`, `uat-releaser` and `auditor` phases did not run; one advisor read of the
  transcript stood in for review. Each skipped phase is N/A, not done.
- Think-ahead was not armed for the measurement job: it is a read-only run I waited on, with nothing for a
  commit-and-push chain to carry. Commits are by hand, per `immediate-commit-to-dev.md`.
