# temp_adapt (fragment set, layer 3): feasibility, classifier cues and shadow counters

Written 2026-12-21 against `origin/dev` `523cc00` (branch base `3edc980`). Spec (owner text): section 3 of
`2026-12-21-fragment-set-spec.md`. Survey and binding rules: `2026-12-21-fragment-set-survey.md` (sections 3 to 5).
**observed** = I read it in this session (a docs page, a file, a command's output); **inferred** = not checked;
**unverified** = named so you do not rely on it. "My grep did not match" is never written as "there is no X".

## 1. Verdict

**No output saving can be shown, and the premise does not survive the provider's own docs.** Three independent
findings, each observed:

1. **The write is a 400 almost everywhere.** `temperature` is rejected on API version `2026-10-21` for every model,
   accepts only the value 1 on Claude 4.7 and later (and with thinking on the older four), and accepts a lowered
   value only on Opus 4.6, Sonnet 4.6, Opus 4.5 and Haiku 4.5 with thinking off on `2023-06-01` (section 3).
   Writing it elsewhere fails the caller's request.
2. **No doc ties temperature to output length.** The docs call it a consistency setting and name `effort` as the
   cost lever (section 3). "Lower temperature shortens output" is a hypothesis with no source and no measurement
   here; `tokens_avoided` is therefore unknown, never an estimate.
3. **The provider is removing the parameter**, and the current SDK majors no longer carry it (section 3). Any
   saving would shrink as clients upgrade.

So this lane ends where the survey says it may: a feasibility doc, a classifier (cue list), and shadow counters.
`cli/assets/gateway/app/temp_adapt.py` plans and records; **it never writes `temperature` unless a caller passes
`allow_write=True`, and nothing does.** It is not wired into `apply_more`, `LAYERS` or `features.py` (section 7).

## 2. Files

| File | What it is |
|---|---|
| `cli/assets/gateway/app/temp_adapt.py` | `plan_temp` (decide, never write), `apply_temp` (pure copy with one key), `pre_forward` / `post_usage` (events, shadow-first), `compare_groups`, `summarize` (the shadow counters), `deterministic_signals` (the cue list). Imports only `layer_kit` and `task_class`. |
| `cli/assets/gateway/tests/test_temp_adapt.py` | 34 test functions (parametrized, so more cases). Every stand-down reason has a case that goes red if its line is removed (section 8). |
| this doc | the evidence and the decisions the owner owns. |

Not touched: `router.py`, `fingerprints_*`, `app.py`, `more_layers.py`, `layer_kit.py`, `features.py`, `tagline.js`,
`dashboard.html`, `output_budget.py`, `task_class.py`.

## 3. Step zero (a): what the provider's docs say (read 2026-12-21 on platform.claude.com, not recalled)

| Question | Answer (observed) | Page |
|---|---|---|
| Which models accept a lowered value? | On API `2023-06-01`: Opus 4.6, Sonnet 4.6, Opus 4.5 and Haiku 4.5 **without thinking**, range 0 to 1. | Thinking configuration, "Sampling parameters" |
| Claude 4.7 and later, Mythos Preview? | Only the value 1; any other value is a 400. Sonnet 5.5's own overview says setting it is a 400. | same; Sonnet 5.5 overview |
| With thinking on? | Only 1, on the older four as well. The default `thinking` on those four is off. | same; "Thinking types by model" |
| API version `2026-10-21`? | All models: the three sampling parameters are removed and a request that sends one is a 400, even at the default. | API versions; Migrating to 2026-10-21 |
| Together with `top_p`? | A 400 on every model in the table, even at the defaults. `top_k` combines with either. | Sampling parameters |
| Default when omitted? | 1.0. | Migrating to 2026-10-21 |
| Is it part of the prompt-cache key? | Not listed. The invalidation table names tools, system, tool choice, images, speed, thinking and effort; the page has no occurrence of "temperature" (count 0; positive control `tool_choice` 4). Absence from a page, not a wire measurement. | Prompt caching, "What invalidates the cache" |
| What is it for? | The migration page describes lowering it as a way to get more consistent output. It says nothing about shorter output. The thinking page's lever for cost or latency is lower `effort`. | Migration; Thinking configuration |
| Newer SDKs? | The page says the latest major versions of the SDKs and the CLI no longer expose the three parameters. | Migrating to 2026-10-21 |

**Unverified:** the parameter's own description in the Messages reference (my search for its wording did not
match, so I do not quote it); every model not named in the sampling table, including Sonnet 4.5, Opus 4.1 and the
3.x models the catalog prices (`model_prices.json`), which this layer therefore treats as unsupported.

## 4. Step zero (b): the effect on billed output, and why it is unknown

**What exists.** The measurement is `output_budget`'s shape: `pre_forward` plans for every request and `post_usage`
records the provider-reported `output_tokens` of each call that WOULD have been changed, in two groups (`on` =
`temperature` written, `shadow` = the control) and per task class. `compare_groups` returns `n`, `out_sum` and the
mean per group and class, and withholds `delta_mean_out` until both groups hold 30 measured calls. Counts and sums
only; no prompt text is kept. `est_tokens_avoided` is `None` on every event (a test asserts it).

**What is missing, observed.**
- **No data exists.** The gateway reads and writes `temperature` nowhere: `git grep -l -i temperature` on `origin/dev`
  under `cli/assets/gateway/app` matched 0 files (positive control `cache_control`: 5 files; the first run of this
  grep failed on a zsh glob and printed a false 0, so it was re-run quoted). Four test files under `cli` mention it
  (Gemini, Meta and Qwen wiring, `test_meta_gateway.py`). The ledger stores no request bodies, so whether real
  harness traffic sends it is unmeasured.
- **The local ledger cannot size a ceiling.** `~/.cheaper/metrics.db` holds 94 `decisions` rows from 2026-08-05 to
  2026-08-07 with round token totals (for example 900,000 output tokens over 31 Haiku 4.5 calls). I treat it as not
  evidence and quote no share from it. It has no `layer_events` table.
- **An experiment needs an API spend and a decision.** I did not run live calls: spending is not mine to authorize.
- **The two groups are two periods, not a randomized split**, so any difference is confounded by whatever else
  changed between them (model mix, task mix, other layers). A stable per-session hash split inside `on` would remove
  that; it is not built, because the first question (is any write acceptable) is the owner's.

**Result:** the ceiling is unmeasured and the effect is unmeasured. `tokens_avoided` is unknown.

**The one measurement worth taking, cheaply:** wire `pre_forward` in `shadow` only (section 7) and read `summarize`:
its `skips` say how many requests carry their own `temperature`, are on an unsupported model, or are on a
disqualifying API version, and `would_apply_by_class` says how many could ever be touched. If that count is near
zero, which sections 1 and 3 predict for current models and SDKs (inferred), the layer is closed.

## 5. The survey's checks, one by one (survey section 4, item 3, plus "everywhere")

| Check | Result |
|---|---|
| 3(a) premise: lower temperature shortens output | Unproven and unmeasured; no doc supports it (sections 3, 4). |
| 3(b) provider facts | Section 3. A lowered value is legal on four models, thinking off, API `2023-06-01`, no `top_p`. |
| 3(c) whose value | The caller's `temperature` always wins, including 0, 1 and null (tested). With none sent, the target is the provider default less 0.3, so **0.7**, floored at 0.0 (tested). Whether 1.0 is what a harness expects is unverified. "Restore the original" has no meaning on a stateless request, so an open-ended request is simply not touched: no key is added. |
| 3(d) correctness classes | **Recorded default: `code_fix` and `code_gen` are left alone**, the stance every other layer takes, via `task_class.CRITICAL`. `allow_critical=True` lifts it, and the spec's own "code generation gets a reduced temperature" test runs with it. `summarize` reports `critical_withheld`, so the owner sees what the stance costs. Owner decision, section 6. |
| 3(e) shared classifier | `task_class.classify` is imported, not copied. `max_tokens_adapt` had no module on `origin/dev` at `523cc00` when this was written, and has landed since (`app/max_tokens_adapt.py`, 317 lines at `9d1e5f2`): it imports `task_class as tc` and calls `tc.classify(body)` (observed), exactly as this module does, so there is one classifier. It never mentions `temperature` (0 matches; the positive control `tc.classify` matched). The only new code is the cue list (code fence, JSON-schema ask, an "exact" word, structured `output_config.format`), which neither sibling has. |
| exact-match edit hazard | N/A: the layer changes one scalar field and no content; `messages`, `system` and `tools` are the caller's own objects (tested by identity). |
| prefix stability | `temperature` is not in the invalidation table (section 3), and the prefix objects are untouched. Unverified on the wire: no live call was made. |
| net accounting | Nothing is claimed: no `tokens_avoided`, no `tokens_spent`, no `layer_events` row (the module never calls `record_event`). |
| no prompt text on disk | Events carry the class name, cue names, the target and a bool. No text, no hash of text. |
| kill switch and latency | Global disable, `x-cheaper-layers-off` (name or `all`) and a typo in the env value all give off (tested). p95 of `pre_forward` on an 801-turn conversation is asserted under 20 ms in the suite; the measured figure is in section 8. |
| boundary with siblings | `budget` (hint text, not a parameter), `max_tokens_adapt`, `stop_opt`, `midstream_cap`, `short_answer`: other output-length levers, none touches `temperature`. No module of those but `budget` is on `origin/dev`. The earlier spec owns nothing here, so the mechanism is mine, and it ends at planning only. |

## 6. Defaults shipped, and the decisions that stay with the owner

Defaults (module constants, each tested): reduction 0.3 from a provider default of 1.0; floor 0.0; API version
`2023-06-01` only; the four-model allowlist; no write; critical classes withheld; `default` class eligible when a cue
is present (the cue is the evidence, since the class says nothing).

1. **Is any `temperature` write ever acceptable?** Recommendation: no. A mismatch is a 400 for the caller, the
   provider is removing the parameter, and no saving exists to trade against that risk.
2. **If yes, are `code_fix` and `code_gen` in scope?** Randomness is not content, but the same stance protects them
   everywhere else. The default withholds them.
3. **Spend on an experiment?** Only the four models can take part, and only with a randomized per-session split.
4. **Wire `pre_forward` in `shadow` for the census** (section 4)? Cheap, changes no request, ends the question with data.

## 6b. The shared sampling-field writer

The dict-update survey (its `presence_anneal` row: "one family, at least nine layers, one field writer") says whoever lands a writer
first owns it, and the `freq_adapt` boundary doc (`2026-12-21-list-expand-set-freq-adapt.md`, section 4) gives rules
for it. Both were read after this module was written, from the merged tree at `1113ef6`; they agree with it. This PR
lands a writer, for `temperature` only, so by that rule it owns it:

- `apply_temp` is the only function that sets a sampling field, and nothing calls it with writing enabled
  (`allow_write` defaults to False). Rule 1, default deny: the four-model allowlist comes from the docs table, not
  from a live probe per served model, so the write stays off until one is run.
- Rule 2: the caller's value is never touched, stricter than the rule (any caller value, not only those below 0 or at
  or above 1.0). Rule 3: an absent field means the provider default, 1.0, so a write adds a field the caller never
  sent; it is recorded on the layer event (`write_enabled`, target). The response header the rule asks for is not built.
- Rules 4 and 5: classes come from `task_class.classify`; shadow first; the kill switches are the standard three.
- `complexity_temp` (dict-update layer 5) is the same field with different defaults (0.2, floor 0.1): it should add
  its schedule or target to `plan_temp` and not a second writer. `presence_adapt`, `freq_adapt` and `topp_adapt` are
  other fields, and I did not generalize into a `set_field(body, field, value)`: range, accepted families and the
  400 behaviour differ per field (the `freq_adapt` support matrix), and one shared allowlist would hide that.

## 7. Wiring, not done (its own small PR, only if decision 4 is yes)

No handler change is needed, so there is no `git apply` patch: the stage lives in `more_layers.apply_more`, which
is a gateway module, not `app.py` or `_forward`.

1. `layer_kit.LAYERS`: add `temp_adapt` on its own line. That breaks three pinned assertions, observed in the
   worktree: `test_six_layers_exactly` in `test_layer_kit.py`, the "every layer layer_kit knows has a switch" check
   in `test_features.py`, and `len(j["modes"]) == 6` in `test_layers_endpoint.py`. The other five lanes of the
   fragment set add their own names too (inferred from the survey), so keep everyone's names on conflict. Add one `Feature(...)` row with `wired=False` (owner rule 2026-12-20:
   an admin on/off control for every net-new layer).
2. `apply_more`: add `temp_adapt` to the modes read, and a stage right after `budget`:
   `temp_adapt.pre_forward(cur, provider=family, headers=req_headers, session=session, sink=sink, env=env)`, with its
   `ctx` passed to `temp_adapt.post_usage(ctx, norm, sink=sink)` in `on_complete`. Never pass `allow_write`.
3. `_Sink.record`: bump `temp_adapt.out_n.<arm>.<class>` and `out_sum` like the `budget` branch does (counts and sums
   only), so `/api/v1/layers` can show the two means. Until step 1 lands, `temp_adapt.mode_for` applies the same
   switch rules itself, so the stage would work without the registry, but the admin control would not exist.
4. Tagline and dashboard: nothing. There is no saving to render, and dollars come from `Metrics.record_layer_event`
   from tokens the layer would have to claim first.

## 8. Validation

| Check | Result |
|---|---|
| Unit tests (`test_temp_adapt.py`, 34 functions, 73 cases) | **73 passed, 0 failed** at head `35b8bae`, one heavy-run `--local` job (Python 3.11.0, pytest 9.0.2). The Linux CI Gateway pytest step also passed at the first commit `32bedb9` (2298 passed, 2 xfailed, run 50747560837); that log is quiet and does not name my file. |
| Mutation check, 16 mutants (model allowlist, dated ids, API-version gate, thinking gate, caller value, `apply_temp` overwrite, `top_p` gate, critical stance, write gate both ways, zero floor, head and tail bound, kill header, bool as tokens, group withholding, critical flag) | **0 of 16 survived.** The unmutated scratch copy passed 73; every mutant turned between 1 and 17 named tests red (for example the allowlist 17, caller value 5, critical stance 3, each write gate 1). Anchors: each of the 16 old-text anchors occurs exactly once in the module. The runner copies `app` and `tests` to a scratch directory, so the worktree is never mutated. |
| p95 latency | **Measured 0.29 ms** (p50 0.26 ms, max 0.54 ms) for `pre_forward` over 300 calls in each of `shadow` and `on`, on an 801-turn body of about 1.25 million characters, via `layer_kit.timed`. Taken while the Mac was under pressure 2, so it is not a best case. Budget: 200 ms. |
| Planner smoke test | A Haiku 4.5 request on `2023-06-01` with a JSON cue plans `apply=True`, target 0.7, class `summarize`; the same request on Sonnet 5.5 plans `model_unsupported`; with no version header, `api_version` (observed, before the suite was written). |
| Syntax | The module and the test file parse; no sentinel text left in either (observed). |

## 8b. The red CI run on this PR, compared by name

**Claim, written before the check:** the 16 failures in CI run 50747851183 (head `94a75d0`) are not caused by this PR.

| | Observed |
|---|---|
| The red | Linux "Gateway pytest suite": `16 failed, 2716 passed, 2 xfailed`. The job log (156597667876) holds 16 distinct `FAILED` ids, all `test_max_tokens_adapt.py::test_layer_mode_agrees_with_layer_kit_for_every_switch_combination[budget-<disable>-<env>]`, none in any other file. The same job passed at the first commit `32bedb9` (2298 passed). |
| The control | A detached sparse worktree at `9d1e5f2`, the exact `origin/dev` commit my head merged. `git diff --name-status 9d1e5f2 HEAD` lists only `temp_adapt.py`, `test_temp_adapt.py`, the doc and the board; the control holds no `temp_adapt` file (0). |
| The experiment | Same interpreter, flags and explicit paths in both trees, one job: `test_max_tokens_adapt.py`, `test_layer_kit.py`, `test_task_class.py`, `test_output_budget.py`. |
| The result | Head: `17 failed, 545 passed`. Control: `17 failed, 545 passed`. **The 17 failing ids are identical by name: 0 only at head, 0 only at control.** They are the 16 above plus `test_the_cap_is_fixed_when_the_request_is_planned_and_the_turn_is_learned_afterwards`. |

So the failures are **pre-existing at `9d1e5f2`** (control run, by name), and none comes from a file this PR adds.
Differences I did not explain: CI showed 16 and the local run 17 in both trees (the extra one is in the control too,
so it is not mine), and CI's base was the older dev merge `1113ef6`. The cause of the 16 is **inferred** from
reading the test: it hands the kill header `budget` unchanged to `max_tokens_adapt.layer_mode` while rewriting it for
the reference, so the two disagree when the header names `budget`. That predicts exactly the 4 disable values by 4
enabled env values the ids show (16), which held. It is that file's owner's to fix; I did not touch it.

**CI at the merged head `35b8bae`** (Linux run 50774972785, Windows 50774973173, push 50774968864) is red for a
different, earlier reason, compared by name against `dev` at `9d1e5f2` (Linux 50774479478, Windows 50774479579):

| | My head `35b8bae` | `dev` at `9d1e5f2` |
|---|---|---|
| Linux failing step | CLI test suite | CLI test suite |
| Linux failing test | `not ok 462 - no script spawns a LITERAL interpreter name` | the same, the only `not ok` |
| Its error text | `thread-watchdog.js spawns a hardcoded interpreter (spawnSync('python3) ...` | the same line |
| Windows failing step and test | Launcher-contract tests, `not ok 2`, same name | the same |
| Gateway pytest suite step | skipped | skipped |

Identical failures at `dev` and at my head, by step and test name and error text, and the file named in the error is
`thread-watchdog.js`, which this PR does not touch. So CI gives no gateway result at this head, and the local A/B
above is the evidence for the gateway suite.

## 8c. Landed on `origin/dev`, and the proof at the landed commit

On the dispatcher's relayed owner rule (2026-12-21: land on `origin/dev` first, run proof only at the landed commit,
raise no PR before landing) the branch was merged with `origin/dev` and pushed as `git push origin
wt/fragment-temp-adapt:dev`. The first push was rejected as non-fast-forward (`dev` moved); a second merge and push
landed it, `500ee4f..b547d4f`.

- **Read back from `origin/dev`:** the merge `b547d4f`; my commits `32bedb9`, `9e9c463`, `7901cab` and `73cca73` are
  all contained in it; `temp_adapt.py`, `test_temp_adapt.py` and this doc are byte-identical blobs on `origin/dev`
  (`afc95d6`, `77d7465`, `077e8c5`). GitHub closed PR #30 as merged.
- **Proof run after landing, at exactly `b547d4f`** (one heavy-run `--local` job): my suite **73 passed, 0 failed**;
  mutation check **0 of 16 survived** (control copy 73 passed); the four sibling suites **17 failed, 549 passed**, and
  the 17 failing ids are identical by name to the 17 recorded at the pre-landing head (0 only now, 0 only before).
- I did not find the owner rule written in the board (my search used guessed phrases, so that is "did not match"), but
  sibling lanes of this set landed merges on `dev` the same way (for example `d498654` for `fragment-cache`).

## 9. Not verified

- Any live provider call: whether a lowered `temperature` changes output length on the four models, and whether
  it moves the prompt cache.
- Whether real traffic carries `temperature` at all, on which models, or at which API version (the ledger holds no
  bodies; section 4).
- The parameter's own reference text, and every model outside the sampling table.
- A green CI for this change (PR #30 is merged). At the head before landing the CLI step fails on a test that fails identically on `dev` (section
  8b), and the Gateway pytest step is skipped behind it, so it stays red and silent about the gateway until
  `thread-watchdog.js` is fixed. The earlier gateway red (`test_max_tokens_adapt`) is the next one behind it.
- That the wiring in section 7 passes the three pinned layer tests once the name is registered; not tried.
