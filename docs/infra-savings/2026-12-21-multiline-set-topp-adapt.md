# topp_adapt (multi-line set, layer 3): feasibility, boundary and decision for the owner

Written 2026-12-21 against `origin/dev` `bc97b1f`. Spec: section 3 of `2026-12-21-multiline-set-spec.md`. Survey and
rules: `2026-12-21-multiline-set-survey.md` (sections 1, 3, 4 and 5). **observed** = I read or ran it this session;
**snippet** = a docs search result showed the sentence but I did not open the page; **relayed** = a sibling doc says
so; **inferred** = not checked. "My grep did not match" is never written as "there is no X".

## 1. Verdict

**No output saving can be shown, and the write is legal in one small corner the gateway's own tier map does not
serve.** Five findings, each enough alone to stop a wired layer:

1. **A 400 almost everywhere.** `top_p` is rejected on API version `2026-10-21` for every model, and on API
   `2023-06-01` it accepts one value (0.99) on Claude 4.7 and later (section 2).
2. **The legal corner is four models.** Opus 4.6, Sonnet 4.6, Opus 4.5 and Haiku 4.5, with thinking off, API version
   `2023-06-01`, and no `temperature` in the request. With thinking on, the band is 0.95 to 1, so the spec's lowered
   value (section 5) is a 400, not a clamp (section 2).
3. **The gateway does not serve those four.** `router._catalog_models()` resolves the tiers to `claude-haiku-5-5`,
   `claude-sonnet-5-5` and `claude-opus-5-5` (run in this worktree; the same as `_FALLBACK_MODELS`). A legacy model
   can still reach `apply_more` by three routes: a passthrough that keeps the caller's own model (`router.py:795` and
   `:886` return `model=body["model"]` with `tier=None`), a `ROUTER_MODEL_HAIKU`, `_SONNET` or `_OPUS` pin an operator
   sets to a legacy id (`app.py:151`), or the account model map from `/v1/models` (`_account_model_map`, unread).
   The `freq_adapt` writer rules forbid a write on a passthrough (rule 4), which removes the first route.
4. **A second cost on exactly those models.** The Text watermark page's "Sampling settings" section lists Opus 4.6,
   Sonnet 4.6, Opus 4.5, Haiku 4.5 (and Sonnet 4.5, Opus 3) and says a non-default `top_p` might leave the output
   without the watermark.
5. **Nothing ties `top_p` to output length.** No page I read says a lower `top_p` shortens a reply; the lever the
   docs name for cost is `effort`. With no write there is no `on` group, so the `budget` comparison
   (`out_n`, `out_sum` per group) is empty by construction. The only measurement left is a census of skip reasons.

So this lane ends where the survey allows: this doc, a pure classifier and a shadow-only library. Nothing is wired.

## 2. Provider facts (step zero, read 2026-12-21 on platform.claude.com; not recalled)

| Question | Answer | How read | Page, section |
|---|---|---|---|
| Accepted on which models? | API `2023-06-01`, Claude 4.7 and later and Mythos Preview: only 0.99. Opus 4.6, Sonnet 4.6, Opus 4.5, Haiku 4.5: 0 to 1 with thinking off, 0.95 to 1 with thinking on. Any other value is a 400. A `top_p` of 1 is a 400 on 4.7 and later. | observed, page opened in full | Thinking configuration, "Sampling parameters" |
| API `2026-10-21`? | `top_p` None on all models: a request that sends it is a 400, even at the default. | table observed; prose snippet | same; API versions; Migrating to API version 2026-10-21, "Sampling parameters are removed" |
| With `temperature`? | A 400 on every model in the table, even at the defaults. `top_k` combines with either. | observed | Thinking configuration, "Sampling parameters" |
| Extended or adaptive thinking? | The older four: 0.95 to 1 (above). Models that think by default (5.5 family): `top_p` is not accepted. The older four default to thinking off. | observed | same; "Thinking types by model" |
| Current models? | Sonnet 5.5: setting `top_p` is a 400. Haiku 5.5 and Fable 5.2: omit it. Opus 5.5 migration: omit it. | snippet | the model overview pages; Opus 5.5 migration guide |
| Default when omitted? | 0.99 (changed from 0.999 for all models; set 0.999 to revert). The release note's date and the parameter's own reference text were not opened. | snippet | Release notes, Claude Platform |
| Removal | The model deprecations page lists `temperature`, `top_p`, `top_k` as removed in `2026-10-21`. | snippet | Model deprecations |

Unverified: the Messages reference text for `top_p` (the `freq_adapt` doc relays that the schema served by the docs
server has no match for the name, 4,819 lines); the release note's date; whether Bedrock or Vertex routes differ (the
gateway forwards to `ANTHROPIC_MSG_URL`); which `anthropic-version` real clients send (no traffic read).

## 3. Gateway facts (observed at `bc97b1f`)

- No gateway source under `app/` reads or writes `top_p` or `temperature`. The only `top_p` matches under
  `cli/assets/gateway` are two lines in `test_router_meta_parity.py`, both the substring of `top_provider`.
  Four other tests mention `temperature` (Gemini, Meta, Qwen wiring). Control: `layer_kit` matched in the app files.
- `messages()` writes `body["model"] = decision.model` at `app.py:1066`, then `layers.apply_request` (`:1075`) and
  `more_layers.apply_more` (`:1084`). So a stage sees the SERVED model, which is what a writer must test.
- `apply_more` acts for `family == "anthropic"` only, never raises, returns `(body, headers, on_complete)`, and its
  `on_complete` carries five counts (no stop reason). `x-cheaper-layers-off` is read from `req_headers`.
- `layer_kit.has_thinking` treats any `thinking` object whose type is not `disabled` as on, which matches the older
  four (thinking off unless sent). `task_class` has no "deterministic" class (classes: summarize, explain, review,
  code_fix, code_gen, default).

## 4. Boundary with the siblings (survey section 1)

| Sibling | State | Verdict |
|---|---|---|
| `temp_adapt` (fragment set, spec 3) | Open PR 30 (`wt/fragment-temp-adapt`): `temp_adapt.py`, 34 tests, doc. Not on `origin/dev`. It plans only, never writes, same four-model allowlist, same stand-downs. Recommends no write. | Same family, same corner. I do not copy from an unmerged branch (survey section 1). |
| `typicalp_adapt` (split-collapse set) | Open PR 42: boundary doc, no code (title and diff stat only; I did not read it). | Another field. |
| `freq_adapt` (list-expand set) | Landed boundary doc. Counts at least six sampling layers needing one field writer and gives five writer rules. | The rules apply. Rule 4 (never on a passthrough) removes the caller-named-model route of finding 3, so a write could only reach the `ROUTER_MODEL_*` pins and the account model map; this library does not test `decision.tier`, because nothing is wired. |
| `max_tokens_adapt`, `budget`, `output_budget`, `task_class` | other fields or hint text | No overlap; the classes are imported, not copied. |
| `presence_adapt`, `presence_anneal`, `complexity_temp` | spec only on `origin/dev` | Other fields. |

Of 125 worktrees carrying `layer_kit.py` (the control), only `fragment-temp-adapt` carries `temp_adapt.py`; none
carries `topp_adapt.py`. No module of mine existed on `origin/dev` at the start.

**The classifier.** The spec says to use "the same heuristics as the temperature adapter", which is not on
`origin/dev`. I wrote the three cues once as a small pure function, `deterministic_cues`, from the fragment spec's
own wording (code fences, a JSON schema, an explicit "exact" word) plus a structured `output_config.format`. The
planner takes it as a parameter so `temp_adapt` can adopt it, or this one can be swapped for PR 30's, without a test
changing. Two implementations exist until the owner settles decision 1; the one that lands first owns the cue list.

## 5. What the library does, and the spec's numbers

`cli/assets/gateway/app/topp_adapt.py`: `deterministic_cues`, `plan_topp` (decide, never write), `apply_topp` (a
copy with one key, reachable only with `allow_write=True`, which nothing passes), `mode_for`, `pre_forward`,
`post_usage` and `summarize` (the skip-reason census). It imports `layer_kit` and `task_class` only.

- **Target** = 0.99 less the spec's 0.15 = **0.84** for a request that sent none. The spec's floor of 0.5 cannot
  bind in v1, because a caller's own value is never touched. The provider floor under thinking (0.95) is higher than
  the spec's, so thinking stands the layer down (`thinking_on`) rather than clamping.
- **Stand-downs, in order:** provider not anthropic; not a Messages body; no user turn; `anthropic-version` not
  exactly `2023-06-01` (absent counts); served model not one of the four (a dated id matches); thinking on;
  `top_p` present, including null (the caller's value always wins); `temperature` present, or the temperature
  stage has claimed the request (both together is a 400); no deterministic cue; critical class unless allowed.
- **Honest numbers:** `est_tokens_avoided` is always `None`. There is no counterfactual, so no `est_basis` is
  invented. `post_usage` records provider-reported `output_tokens` for a request the layer would have changed, in
  the `shadow` arm only; `summarize` reports counts and sums, never text.

## 6. The owner decision this needs

**Who owns sampling parameters?** `temperature` and `top_p` cannot both be sent (a 400 on every model), so two
independent stages cannot both be correct on the same request: each planner skips when the other's field is in the
body, but when neither is, both would plan the same request.

- **A. One shared "sampling" stage** with one allowlist, one classifier and one writer, choosing at most one of
  `temperature` or `top_p` per request. This is what the `freq_adapt` rules and the dict-update survey point to.
- **B. Only `temp_adapt` survives**, and `topp_adapt` closes at this doc. The docs treat the two fields alike and give
  no reason to prefer `top_p`; `temp_adapt` already has a planner in PR 30.
- **C. Neither ever writes**; at most a shadow census runs, to measure how many requests could be touched.

My recommendation: C for the write (findings 1 to 5), and, if the owner wants the census, A with `temperature` as the
one field, so `topp_adapt` is folded in and no second stage exists. The census answers the one open question, the
share of requests on a legacy model with a deterministic cue. The wiring is not done here.

## 7. Not verified

Any live provider call, so whether a lowered `top_p` changes output length or moves the prompt cache. Whether real
traffic carries `top_p` or a legacy model, or which `anthropic-version` it sends (no bodies are stored). The
account model map from `/v1/models`. Answer quality, which the gateway cannot measure (there is no retry-rate loop).
Every item marked snippet in section 2.

## 8. Status of the build and validation

| Check | Result |
|---|---|
| Files | `cli/assets/gateway/app/topp_adapt.py`; `cli/assets/gateway/tests/test_topp_adapt.py` (30 test functions, parametrized); this doc. `topp_adapt` is registered in `layer_kit.LAYERS` with one `Feature` row, `wired=False` (the 2026-12-20 owner rule: an admin control for every net-new layer; switching it changes nothing). Not touched: `router.py`, `fingerprints_*`, `app.py`, `more_layers.py`, `tagline.js`, `dashboard.html`, the store and metrics schema. |
| Pinned assertions, as merged with `dev` | Three one-line additions in this diff: `topp_adapt` is asserted in `LAYERS` (`test_layer_kit`), in the unwired features (`test_features`) and in the endpoint's modes (`test_layers_endpoint`, one existing line extended). `dev` had meanwhile replaced the exact-six and exact-unwired assertions with prefix and subset ones; my first edits to those lines were superseded by the merge and the registry lines were merged by hand, keeping every lane's name. `git diff --numstat origin/dev...HEAD` shows `layer_kit.py` at +1 and the board at +2, and one removed line (the `tool_subset` assert I extended). |
| Board row | It lives only in PR 66, so the dispatcher will not see it on `origin/dev` until the PR merges. The board file conflicts on every merge with `dev` (every lane adds rows at the same place): resolve by keeping both sides. |
| p95 overhead | **Measured 0.011 ms** (p50 0.008, max 0.028) for `pre_forward`, 300 calls each in `shadow` and `on`, on an 801-turn body of 1.2 million characters, via `layer_kit.timed` (plain script, not pytest). Budget 200 ms. The suite asserts under 20 ms. |
| Kill switches | `CHEAPER_LAYER_TOPP_ADAPT` (off, a typo, shadow, on), `CHEAPER_LAYERS_DISABLE=1` and the `x-cheaper-layers-off` header (`all`, this name, another name, empty, a header object) are each a test, and each is in the mutation list below. |
| Unit tests | **72 passed in 0.07 s** (`test_topp_adapt.py`: 30 functions, 72 cases with parametrization), plain pytest through heavy-run `--local`, tree `5a7dd4f`, exit 0. |
| Mutation check | **25 mutants, 25 killed by the test named for them.** Baseline 72 passed before and 72 after the restore. Each anchor occurs exactly once in the module and each mutant was applied to a scratch copy. Mutated: the model list and its end anchor, the API-version, thinking, `top_p`, `temperature` and `temperature_planned` stand-downs, both halves of `apply_topp`'s guard, the write gate (and shadow writing), the reduction and the floor, the critical stance, three `mode_for` rules, an estimate, prompt text in an event, exception swallowing, a bool counted as tokens in `post_usage` and in `summarize`, and the three cues. A mutant on `mode_for` replaced the registered-layer call, since that is the line the kill-switch tests read. |
| Five shared files against `origin/dev` | `test_layer_kit`, `test_features`, `test_features_api`, `test_layers_endpoint`, `test_more_layers_seam`, run by `claude-baseline.py --control origin/dev`: exit 0 and "no failures in either tree", but the tool could not parse a test total (`unknown` on both sides), so the counts were not read. pytest exits 0 only when it collected tests, so this is weaker than a printed count and no more. The 13-file importer run below prints them. |
| Importers of `layer_kit`, `features` and `more_layers` (13 files), this tree (`18698d2`) against a sparse `origin/dev` control (`a294c45`; its `layer_kit.py` has 0 matches for `topp_adapt`) | **This tree 21 failed and 750 passed; the control 21 failed and 746 passed. The 21 failing ids are identical by name (the two sorted lists compared equal), none introduced, none fixed.** The totals differ by 4: the `topp_adapt` cases of the two tests parametrized over `LAYERS` (`test_default_is_off_for_every_layer` once, `test_env_selects_the_mode` once per mode). 17 of the 21 are in `test_max_tokens_adapt`; the other four are `test_features::test_every_doc_path_in_the_registry_exists`, `test_layers_endpoint::test_the_body_shape_and_defaults` and two in `test_more_layers_seam`. The reasons for the last three were not read, and the body-shape test holds my edit to the modes count, so this run does not prove that edit. The doc-path test fails on both sides because the sparse trees lack the `docs/model-catalog` and `docs/meta-routing` folders (observed: two Feature doc paths missing); the `topp_adapt` path exists. The clean-HOME rerun in the next row covers them. |
| Four shared files in a clean HOME with the whole `docs/` tree (`test_features`, `test_layers_endpoint`, `test_more_layers_seam`, `test_layer_kit`), this tree (`c27079c`) against `origin/dev` (`0a06d7b`) | **133 passed on each side, 0 failing ids on each side, none introduced.** `HOME` was a fresh temporary folder, so there was no `~/.cheaper/features.json`, and `PYTHONUSERBASE` pointed at the Python 3.11 user site so pytest was found. This is the run that exercises my edits to the pinned assertions in `test_layer_kit`, `test_layers_endpoint` and `test_features`, and they pass. The totals are equal for a reason: this tree registers `topp_adapt` and the control registers `branch_prune`, each worth 4 parametrized cases (the two `LAYERS` lists differ by exactly those two names, compared by script). So the four failures of the previous row outside `test_max_tokens_adapt` went away by intervention (a clean HOME and the full `docs/` tree): they were environmental, the two `test_more_layers_seam` ids included, whose reason I never read. The 17 `test_max_tokens_adapt` ids were not rerun in a clean HOME: they are identical on both sides and otherwise unexplained here. |
| CI on PR 66, tree `c27079c` (run 50789247741) | Observed: the Node "CLI test suite" step passes, the Windows job passes (run 50789247605), and the "Gateway pytest suite" step runs and ends **17 failed, 4939 passed, 1 skipped, 2 xfailed**. The 17 failing ids are all in `test_max_tokens_adapt.py` and are **identical by name** to the 17 of `dev`'s latest completed CI run (50788467131 at `6d2e760`: 17 failed, 4862 passed); none is a `topp_adapt` test and none is introduced here. This is the run without a leaked home file or a sparse cone. An earlier run on `47a275f` had failed the Node test `not ok 462` (`thread-watchdog.js` spawning `python3`) on this PR and on `dev` alike, which skipped the pytest step; `dev` has since fixed it. |
