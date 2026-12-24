# mirostat_eta_adapt

Written 2026-12-21. Kind `plan`, group Sampling, catalog row `mirostat_eta_adapt`. Spec: lstrip 3, section C of `2026-12-21-owner-layer-specs-digest.md`. Engine: `2026-12-21-sampling-plan-engine.md`.

## What it does

For a deterministic request (a code fence, a JSON-schema ask, an explicit exact word or a structured output format, from `temp_adapt.deterministic_signals`) it records lowering mirostat_eta by 0.1 to no lower than 0.01. Open-ended requests keep the original value.

The planned value is `would_set`; the caller's own value always wins (`skip:client_value`), a value already at the owner bound is `skip:at_bound`, and `code_fix`/`code_gen` requests are withheld (`critical_class`) as in every other layer. `mirostat_eta` has no field on the Messages API, so it is **never written**. In the live gateway `on` behaves as `shadow`: nothing passes `allow_write`, so `write_blocked` reads `write_disabled` (`no_api_field` appears only when a caller does pass it).

## Guardrails as built

- Defaults, verbatim from the owner: step -0.1, bound 0.01. Each is overridable with `CHEAPER_MIROSTAT_ETA_ADAPT_STEP` and `CHEAPER_MIROSTAT_ETA_ADAPT_FLOOR`; the floor override can only raise the floor (a value under 0.01 is dropped). Since 2026-12-24 a `FLOOR` override can only raise the floor and a `STEP` of the opposite sign is ignored (engine doc).
- Baseline when the caller sent none: 0.1 (assumed engine default (llama.cpp); the Messages API documents none). When it is "never assume" the layer records `skip:no_baseline` until the operator gives `CHEAPER_MIROSTAT_ETA_ADAPT_BASELINE`.
- `from` and `to` are on every event (`to` is null unless the body was changed) and the original body is kept on the context (`retry_body`).
- Counts and values only in events; no prompt text. `est_tokens_avoided` is None: a sampling change has no measurable token counterfactual.

## Kill switch

`CHEAPER_LAYER_MIROSTAT_ETA_ADAPT` = off (default) | shadow | on; header `x-cheaper-layers-off: mirostat_eta_adapt`; `CHEAPER_LAYERS_DISABLE=1`.

## Honest numbers

None measured. Nothing here is a saving claim; The module has a `post_usage` that records provider-reported output tokens, but **the gateway does not call it** for this layer (gap G3 below).

## Tests

`cli/assets/gateway/tests/test_sampling_plan_layers.py` (shared): the qualifying request gets the adjusted value and the non-qualifying one does not, floor/cap hold, shadow/on/off through `pre_forward`, the explicit client value wins.

## What it touches

`cli/assets/gateway/app/mirostat_eta_adapt.py`, one catalog row in `layer_catalog.py`. No routing, fingerprint, effort or `app.py` change.

## Spec conformance (2026-12-24)

Spec: sections 3 and 8 of `2026-12-21-lstrip-set-spec.md`. Read at `origin/dev` `482efbc7` (ids are those after the 2026-12-24 history rewrite). **Verdicts are by reading and by the provider pages named; the test run and red checks are recorded after landing.** Tests: `tests/test_mirostat_eta_adapt_spec.py` and `tests/test_sampling_plan_layers.py`.

| Promise | Verdict | Evidence |
|---|---|---|
| 3.2 classifies deterministic requests with existing heuristics | holds | `sampling_plan.facts_of` calls `temp_adapt.deterministic_signals` and `task_class.classify`; no second classifier |
| 3.2 lowers mirostat_eta for a deterministic request | **fails as written** (G1) | the value is planned (`would_set`) and never put on a request |
| 3.2 default reduction 0.1 | holds, with a note | `step=-0.1` from an assumed baseline 0.1 lands on the floor, so the effective move is 0.1 to 0.01 |
| 3.2 open-ended requests keep the original value | holds | `skip:not_deterministic`; the body is never changed |
| 3.3 never below 0.01 | failed, **fixed 2026-12-24** | `CHEAPER_MIROSTAT_ETA_ADAPT_FLOOR=0` planned 0.0: the engine's `_numeric` takes any finite override. `mirostat_eta_adapt._floored` drops one under 0.01. Defaults unchanged. The shared engine has clamped it too since `4be8adb0`, so the module guard is now a second one |
| 3.3 test: deterministic reduced, open-ended not | holds | shared tests (planned value) plus the live-stage tests |
| 3.3 all adjustments are logged | **partly** (G2) | live path: a counter `mirostat_eta_adapt.<action>` and the per-call attribution outcome; the values are not kept |
| 7 tokens and dollars avoided distinct from routing | holds (nothing to attribute) | `est_tokens_avoided` is None and no `layer_events` row is written, so no dollars either |
| 8 no routing, fingerprint or effort code | holds | the module imports `layer_kit` and `sampling_plan` only; `git show --stat 92d2da28` names no router, fingerprint, effort or `app.py` path |
| 8 kill switch | holds | off by default; `CHEAPER_LAYERS_DISABLE`; header by name or `all`; tested through `apply_more` |
| 8 p95 added under 200 ms | holds | 40 calls on an about 1 MB body through `layer_kit.timed` |
| no prompt text stored | holds | tested with a sentinel in the system prompt and every turn. The shared test's `SECRET` assertion was vacuous for this: no body there contains it |

### Which upstreams accept the field

| Upstream | Accepts `mirostat_eta`? | Source (read 2026-12-24) |
|---|---|---|
| Anthropic Messages API | no | platform.claude.com `/docs/en/api/messages/create`: 0 matches for `mirostat`, `temperature`, `top_p`, `top_k`; control `max_tokens` 12 |
| llama.cpp server | yes | `ggml-org/llama.cpp` `5f859592`, `tools/server/README.md`: `mirostat` on `/completion` and `/v1/chat/completions`; its `/v1/messages` takes llama.cpp parameters inside `extra_params` |
| Ollama | not found in current source | `ollama/ollama` `e26e8ad7`, `api/types.go`: no `mirostat` match (control: `top_k` matches) |
| OpenAI, DeepSeek, Kimi, Grok, Qwen, Mistral, Gemini, Meta paths | **unverified** | not reachable by this layer: `apply_more` has one caller, the Anthropic `messages()` handler |

An operator can point `ANTHROPIC_UPSTREAM_URL` at llama.cpp. The gateway cannot tell that from the request, so it still writes nothing.

### Premise

llama.cpp documents `--mirostat` as **0 (disabled) by default**, eta as the learning rate and tau as the separate target entropy. With Mirostat off, eta has no effect, and the planner does not read the mode. That lowering eta shortens output is unmeasured.

### Open gaps

| # | Gap | Why not fixed here | Owner |
|---|---|---|---|
| G1 | eta is never lowered on a real request | no field on the only API this path serves; writing it would be rejected. Phase two: a llama.cpp-aware upstream that sends `extra_params` and checks the Mirostat mode | owner |
| G2 | `from`, `to` and `would_set` are dropped on the live path | `more_layers._Sink` is shared by every layer | catalog owner |
| G3 | `post_usage` is never called for catalog planner layers, so there is no output-token comparison | `_apply_more` keeps a context only for `ADOPTED` names; shared code, affects all planners | catalog owner |
| G4 | a deterministic `code_fix` or `code_gen` request is withheld (`critical_class`) | a repo-wide stance that narrows the spec; kept and now pinned | owner |
| G5 | a caller's own `mirostat_eta` value is echoed into the event's `current` and `from`, whatever its type | a request parameter, not prompt text; held in memory only on the live path | none |

### Test run (2026-12-24, after landing)

On `origin/dev` `57385194`, FMP, `/usr/local/bin/python3.11` (3.11.0, pytest 9.0.2), through heavy-run `--remote-only`.

- Twelve files naming this layer, the planner engine or the catalog: **1950 passed**.
- `test_mirostat_eta_adapt_spec.py`: 19 passed. Break-it check on a scratch copy: 11 of 12 mutants caught. The one that survived disables only this module's floor guard; the engine clamp added in `4be8adb0` covers it, so that guard is now redundant. At `4f33468e`, with `test_sampling_plan_floor.py` added (thirteen files): **1957 passed**, and **12 of 12 mutants caught** with the floor mutant disabling both guards.
- An earlier run on `e41749a1` had one failure, `test_attribution_classes.py::test_every_listed_reason_names_the_line_that_emits_it`, present without this change too; it was observed passing at `57385194`.
- Not run: the whole gateway suite, CI for this commit, any live provider or llama.cpp server.
